import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

import os
import stat

from simstack.core.run_docker import (
    CONTAINER_WORKDIR,
    LEGACY_CONTAINER_WORKDIR,
    DockerRunResult,
    container_resource_args,
    docker_cidfile_path,
    docker_cpu_limit,
    docker_harmonize_image,
    docker_memory_limit,
    ensure_host_task_workdir,
    format_container_failure_error,
    inspect_docker_oomkilled,
    node_directories_to_harmonize,
    prepare_docker_cidfile,
    run_docker,
    run_docker_with_outcome,
    task_directory,
    _docker_program_config,
)
from simstack.core.definitions import TaskStatus
from simstack.core.run_node_protocol import RunNodeResult, encode_run_node_result
from simstack.util.resource_config import ResourceConfig


_SUCCESS_PROTOCOL = encode_run_node_result(RunNodeResult(True, "bool")).encode()


@pytest.fixture(autouse=True)
def _runner_owner_ids(monkeypatch):
    monkeypatch.setattr(
        "simstack.core.run_docker.launcher_owner_ids",
        lambda: (1000, 1000),
    )


def test_node_directories_to_harmonize_includes_every_foreign_node(tmp_path: Path, monkeypatch):
    foreign = tmp_path / "pyscf_hessian"
    mixed = tmp_path / "psi4_calculator"
    clean = tmp_path / "crest"
    foreign.mkdir()
    (mixed / "fresh").mkdir(parents=True)
    (mixed / "old").mkdir()
    (clean / "task").mkdir(parents=True)
    (tmp_path / "notes.txt").write_text("skip")
    owned = (clean / "task").lstat()
    foreign_uid = owned.st_uid + 1

    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):
        text = os.fspath(path)
        if text.endswith("pyscf_hessian") or text.endswith(os.sep + "old") or text.endswith("/old"):
            return os.stat_result(
                (stat.S_IFDIR | 0o700, 0, 0, 1, foreign_uid, owned.st_gid, 0, 0, 0, 0)
            )
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", lstat)
    names = sorted(
        path.name
        for path in node_directories_to_harmonize(tmp_path, owned.st_uid, owned.st_gid)
    )
    assert names == ["psi4_calculator", "pyscf_hessian"]


def test_task_directory_rejects_a_path_outside_the_workdir(tmp_path: Path):
    with pytest.raises(ValueError, match="outside workdir"):
        task_directory(tmp_path.parent / "other.txt", tmp_path)


def test_docker_harmonize_image_skips_apptainer(tmp_path: Path):
    config = SimpleNamespace(
        _resource="big2",
        _resource_section=lambda resource: {
            "program": {
                "pyscf_hessian": {"docker_image": "molecular-qm-psi4:latest"},
                "orca": {"docker_cmd": "apptainer", "docker_image": "orca.sif"},
            }
        },
    )
    assert docker_harmonize_image(config) == "molecular-qm-psi4:latest"
    with pytest.raises(ValueError, match="docker image is required"):
        docker_harmonize_image(
            SimpleNamespace(
                _resource="justus",
                _resource_section=lambda resource: {
                    "program": {
                        "pyscf_hessian": {
                            "docker_cmd": "apptainer",
                            "docker_image": "molecular_qm_psi4.sif",
                        }
                    }
                },
            )
        )


def test_ensure_host_task_workdir_creates_node_and_task_dirs(tmp_path: Path):
    task_dir = ensure_host_task_workdir(tmp_path, "psi4_calculator", "abc123")

    assert task_dir == tmp_path / "psi4_calculator" / "abc123"
    assert task_dir.is_dir()
    assert task_dir.parent.is_dir()


def test_ensure_host_task_workdir_is_idempotent(tmp_path: Path):
    first = ensure_host_task_workdir(tmp_path, "psi4_calculator", "abc123")
    second = ensure_host_task_workdir(tmp_path, "psi4_calculator", "abc123")

    assert first == second
    assert second.is_dir()


def test_docker_cpu_limit_is_cpus_per_task_times_tasks():
    slurm = SimpleNamespace(cpus_per_task=4, tasks=2, tasks_per_node=None)
    assert docker_cpu_limit(slurm) == 8


def test_docker_cpu_limit_falls_back_to_tasks_per_node():
    slurm = SimpleNamespace(cpus_per_task=3, tasks=None, tasks_per_node=2)
    assert docker_cpu_limit(slurm) == 6


def test_docker_cpu_limit_omitted_when_unset():
    assert docker_cpu_limit(None) is None
    assert docker_cpu_limit(SimpleNamespace()) is None


def test_docker_memory_limit_uses_mem_and_mem_per_cpu():
    assert docker_memory_limit(SimpleNamespace(mem="8G")) == "8g"
    assert docker_memory_limit(SimpleNamespace(mem="8G"), uppercase=True) == "8G"
    assert (
        docker_memory_limit(SimpleNamespace(mem_per_cpu="2G", cpus_per_task=4, tasks=2))
        == "16g"
    )


def test_container_resource_args_for_docker():
    slurm = SimpleNamespace(cpus_per_task=4, tasks=2, mem="8G")
    assert container_resource_args("docker", slurm) == ["--cpus", "8", "--memory", "8g"]
    assert container_resource_args("docker", None) == []


def _registry_entry(
    name: str = "psi4_calculator",
    resource: str = "local",
    slurm_parameters=None,
):
    return SimpleNamespace(
        id="abc123",
        name=name,
        parameters=SimpleNamespace(resource=resource, slurm_parameters=slurm_parameters),
        status=None,
        error=None,
    )


def _mock_context(tmp_path: Path, resource_config: ResourceConfig):
    (tmp_path / "simstack.toml").write_text("", encoding="utf-8")
    return SimpleNamespace(
        resource_config=resource_config,
        config=SimpleNamespace(
            resource="local",
            workdir=tmp_path,
            project_root=tmp_path,
            connection_string="mongodb://localhost:27017",
            db_name="test_db",
        ),
        db=SimpleNamespace(
            save=AsyncMock(),
            get_collection=lambda model: SimpleNamespace(update_one=AsyncMock()),
        ),
    )


def test_docker_program_config_maps_self_to_current_resource(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        '[cluster.program.psi4_calculator]\ndocker_image = "cluster-image"\n'
    )
    resource_config = ResourceConfig(tmp_path, "cluster")
    mock_context = _mock_context(tmp_path, resource_config)
    mock_context.config.resource = "cluster"

    with patch("simstack.core.run_docker.context", mock_context):
        program, resource = _docker_program_config(
            _registry_entry(resource="self")
        )

    assert resource == "cluster"
    assert program["docker_image"] == "cluster-image"


def test_docker_program_config_does_not_fallback_for_explicit_resource(
    tmp_path: Path,
):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)

    with patch("simstack.core.run_docker.context", mock_context):
        program, resource = _docker_program_config(
            _registry_entry(resource="remote")
        )

    assert resource == "remote"
    assert program == {}


@pytest.mark.asyncio
async def test_run_docker_does_not_fallback_to_context_registry(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        '[local]\ndocker_registry = "local.registry"\n'
        '[remote.program.psi4_calculator]\ndocker_image = "remote-image"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry(resource="remote")
    proc = AsyncMock(pid=4242)
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "simstack.core.run_docker.pull_docker_image", AsyncMock()
        ) as mock_pull,
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
    ):
        assert await run_docker(registry_entry) is True

    mock_pull.assert_awaited_once_with("remote-image", None)


@pytest.mark.asyncio
async def test_run_docker_reloads_config_before_image_lookup(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text("[local.program.psi4_calculator]\nrun_command = \"psi4\"\n")
    resource_config = ResourceConfig(tmp_path, "local")
    assert "docker_image" not in resource_config.get_program("psi4_calculator")

    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
    )

    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    proc = AsyncMock(pid=4242)
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec,
    ):
        result = await run_docker(registry_entry)

    assert result is True
    cmd = mock_exec.await_args_list[0].args
    assert "molecular-qm-psi4:latest" in cmd
    assert "--cpus" not in cmd
    assert "--memory" not in cmd
    assert resource_config.get_program("psi4_calculator")["docker_image"] == (
        "molecular-qm-psi4:latest"
    )


@pytest.mark.asyncio
async def test_run_docker_applies_slurm_cpu_and_memory_limits(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry(
        slurm_parameters=SimpleNamespace(cpus_per_task=4, tasks=2, mem="8G")
    )

    proc = AsyncMock(pid=4242)
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec,
    ):
        result = await run_docker(registry_entry)

    assert result is True
    cmd = list(mock_exec.await_args_list[0].args)
    image_index = cmd.index("molecular-qm-psi4:latest")
    assert cmd[:image_index][cmd[:image_index].index("--cpus") + 1] == "8"
    assert cmd[:image_index][cmd[:image_index].index("--memory") + 1] == "8g"
    assert cmd.index("--cpus") < image_index
    assert cmd.index("--memory") < image_index


@pytest.mark.asyncio
@pytest.mark.parametrize("slurm_job_id", [None, "12345"], ids=["direct", "slurm"])
async def test_run_docker_apptainer_cpu_and_memory_limits(tmp_path: Path, monkeypatch, slurm_job_id):
    if slurm_job_id is None:
        monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    else:
        monkeypatch.setenv("SLURM_JOB_ID", slurm_job_id)
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
        'docker_cmd = "apptainer"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry(
        slurm_parameters=SimpleNamespace(cpus_per_task=4, tasks=2, mem="8G")
    )

    proc = AsyncMock(pid=4242)
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec,
    ):
        result = await run_docker(registry_entry)

    assert result is True
    command = list(mock_exec.await_args.args)
    assert command[:2] == ["apptainer", "run"]
    if slurm_job_id is None:
        assert command[2:6] == ["--cpus", "8", "--memory", "8G"]
    else:
        assert "--cpus" not in command
        assert "--memory" not in command


@pytest.mark.asyncio
async def test_run_docker_fails_when_reloaded_config_has_no_image(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")

    config_file.write_text("[local.program.psi4_calculator]\nrun_command = \"psi4\"\n")

    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with patch("simstack.core.run_docker.context", mock_context):
        result = await run_docker(registry_entry)

    assert result is False
    assert registry_entry.status == TaskStatus.FAILED
    mock_context.db.save.assert_awaited()
    assert "docker_image" not in resource_config.get_program("psi4_calculator")


def test_format_container_failure_error_oomkilled():
    msg = format_container_failure_error(137, oom_killed=True)
    assert "exit 137" in msg
    assert "OOMKilled=true" in msg
    assert "out of memory" in msg.lower()
    assert "mem/mem_per_cpu unset" in msg


def test_format_container_failure_error_sigkill_without_oom_flag():
    msg = format_container_failure_error(137, oom_killed=False)
    assert "exit 137" in msg
    assert "OOMKilled=false" in msg
    assert "Likely OOM / SIGKILL" in msg


def test_format_container_failure_error_generic_exit():
    msg = format_container_failure_error(1)
    assert "exit 1" in msg
    assert "out of memory" not in msg.lower()
    assert "Likely OOM" not in msg
    assert "SIGKILL" not in msg


def test_format_container_failure_error_includes_memory_limit():
    msg = format_container_failure_error(137, oom_killed=True, memory_limit="8g")
    assert "docker --memory was 8g" in msg
    assert "unset" not in msg


def test_prepare_docker_cidfile_deletes_existing_file(tmp_path: Path):
    cidfile = docker_cidfile_path(tmp_path)
    cidfile.write_text("stale\n", encoding="utf-8")
    prepared = prepare_docker_cidfile(tmp_path)
    assert prepared == cidfile
    assert not prepared.exists()


def _psi4_image_config(tmp_path: Path) -> ResourceConfig:
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
    )
    return ResourceConfig(tmp_path, "local")


def _fake_docker_exec(*, returncode: int = 0, cid: str = "cid123"):
    async def _exec(*cmd, **kwargs):
        cmd_list = list(cmd)
        if "--cidfile" in cmd_list:
            cidfile = Path(cmd_list[cmd_list.index("--cidfile") + 1])
            cidfile.parent.mkdir(parents=True, exist_ok=True)
            cidfile.write_text(cid + "\n", encoding="utf-8")
        proc = AsyncMock(pid=4242)
        proc.returncode = returncode
        stdout = _SUCCESS_PROTOCOL if returncode == 0 else b""
        proc.communicate = AsyncMock(return_value=(stdout, b""))
        return proc

    return _exec


@pytest.mark.asyncio
async def test_run_docker_passes_cidfile(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_fake_docker_exec(),
        ) as mock_exec,
    ):
        result = await run_docker(registry_entry)

    assert result is True
    cmd = list(mock_exec.await_args_list[0].args)
    assert "--cidfile" in cmd
    cidfile = Path(cmd[cmd.index("--cidfile") + 1])
    expected = tmp_path / "psi4_calculator" / "abc123" / ".docker_cid"
    assert cidfile == expected
    assert f"{tmp_path}:{CONTAINER_WORKDIR}" in cmd
    assert f"{tmp_path}:{LEGACY_CONTAINER_WORKDIR}" in cmd
    assert CONTAINER_WORKDIR == "/mnt"
    assert LEGACY_CONTAINER_WORKDIR == "/tmp/simstack"
    assert not CONTAINER_WORKDIR.startswith("/tmp")
    assert not CONTAINER_WORKDIR.startswith("/root/")


@pytest.mark.asyncio
async def test_run_docker_oomkilled_sets_error(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_fake_docker_exec(returncode=137),
        ),
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=True),
    ):
        result = await run_docker(registry_entry)

    assert result is False
    assert registry_entry.status == TaskStatus.FAILED
    assert registry_entry.error is not None
    assert "exit 137" in registry_entry.error
    assert "OOMKilled=true" in registry_entry.error
    assert "out of memory" in registry_entry.error.lower()
    assert "mem/mem_per_cpu unset" in registry_entry.error


@pytest.mark.asyncio
async def test_run_docker_sigkill_without_oomkilled_sets_error(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_fake_docker_exec(returncode=137),
        ),
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=False),
    ):
        result = await run_docker(registry_entry)

    assert result is False
    assert registry_entry.status == TaskStatus.FAILED
    assert registry_entry.error is not None
    assert "exit 137" in registry_entry.error
    assert "OOMKilled=false" in registry_entry.error
    assert "Likely OOM / SIGKILL" in registry_entry.error


@pytest.mark.asyncio
async def test_run_docker_generic_failure_is_not_oom(tmp_path: Path, caplog):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_fake_docker_exec(returncode=1),
        ),
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=False),
        caplog.at_level(logging.ERROR, logger="DockerRunner"),
    ):
        result = await run_docker(registry_entry)

    assert result is False
    assert registry_entry.status == TaskStatus.FAILED
    assert registry_entry.error is not None
    assert "exit 1" in registry_entry.error
    assert "out of memory" not in registry_entry.error.lower()
    assert "Likely OOM" not in registry_entry.error
    assert "SIGKILL" not in registry_entry.error
    assert "task_id: abc123" in caplog.text
    assert "task_id=abc123" not in caplog.text


def test_inspect_docker_oomkilled_parses_true_false():
    with patch("simstack.core.run_docker.subprocess.run") as mock_run:
        mock_run.return_value = SimpleNamespace(returncode=0, stdout="true\n")
        assert inspect_docker_oomkilled("cid") is True
        mock_run.return_value = SimpleNamespace(returncode=0, stdout="false\n")
        assert inspect_docker_oomkilled("cid") is False
        mock_run.return_value = SimpleNamespace(returncode=1, stdout="")
        assert inspect_docker_oomkilled("cid") is None


def _bind_targets(command: list[str]) -> list[str]:
    return [command[index + 1] for index, arg in enumerate(command[:-1]) if arg == "--bind"]


@pytest.mark.asyncio
async def test_run_docker_apptainer_binds_job_scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    scratch = tmp_path / "job-scratch"
    scratch.mkdir()
    monkeypatch.setenv("SCRATCH", str(scratch))
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
        'docker_cmd = "apptainer"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()
    proc = AsyncMock()
    proc.pid = 4242
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec,
    ):
        result = await run_docker(registry_entry)

    assert result is True
    targets = _bind_targets(list(mock_exec.await_args.args))
    assert f"{scratch}:{scratch}" in targets
    assert f"{tmp_path}:{CONTAINER_WORKDIR}" in targets


@pytest.mark.asyncio
@pytest.mark.parametrize("scratch_root", ["/tmp", "/scratch", "/ramdisk"])
async def test_run_docker_apptainer_does_not_bind_scratch_mount_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scratch_root: str
):
    monkeypatch.setenv("SCRATCH", scratch_root)
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
        'docker_cmd = "apptainer"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()
    proc = AsyncMock()
    proc.pid = 4242
    proc.returncode = 0
    proc.communicate = AsyncMock(return_value=(_SUCCESS_PROTOCOL, b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)) as mock_exec,
        patch.object(Path, "is_dir", return_value=True),
    ):
        result = await run_docker(registry_entry)

    assert result is True
    scratch_path = Path(scratch_root)
    assert f"{scratch_path}:{scratch_path}" not in _bind_targets(list(mock_exec.await_args.args))


@pytest.mark.asyncio
async def test_run_docker_apptainer_sigkill_uses_exit_code_heuristic(tmp_path: Path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        "[local.program.psi4_calculator]\n"
        'docker_image = "molecular-qm-psi4:latest"\n'
        'docker_cmd = "apptainer"\n'
    )
    resource_config = ResourceConfig(tmp_path, "local")
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    proc = AsyncMock(pid=4242)
    proc.returncode = 137
    proc.communicate = AsyncMock(return_value=(b"", b""))

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec", AsyncMock(return_value=proc)
        ) as mock_exec,
        patch("simstack.core.run_docker.inspect_docker_oomkilled") as mock_inspect,
    ):
        result = await run_docker(registry_entry)

    assert result is False
    mock_inspect.assert_not_called()
    assert registry_entry.error is not None
    assert "exit 137" in registry_entry.error
    assert "Likely OOM / SIGKILL" in registry_entry.error
    assert "OOMKilled" not in registry_entry.error
    command = list(mock_exec.await_args.args)
    assert f"{tmp_path}:{CONTAINER_WORKDIR}" in command
    assert f"{tmp_path}:{LEGACY_CONTAINER_WORKDIR}" in command
    assert CONTAINER_WORKDIR == "/mnt"
    assert command[command.index("--no-mount") + 1] == "tmp"
    assert f"{tmp_path}:/tmp" not in command
    assert not any("site-packages/simstack" in argument for argument in command)


@pytest.mark.asyncio
async def test_run_docker_redacts_and_bounds_database_uri_in_child_errors(
    tmp_path: Path, caplog
):
    secret = "mongodb://docker-user:docker-password@db.internal:27017/simstack"
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    mock_context.config.connection_string = secret
    registry_entry = _registry_entry()

    proc = AsyncMock(pid=4242)
    proc.returncode = 1
    proc.communicate = AsyncMock(
        return_value=(
            ("x" * 5000 + secret).encode(),
            ("y" * 5000 + secret).encode(),
        )
    )

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=False),
    ):
        result = await run_docker(registry_entry)

    assert result is False
    assert secret not in caplog.text
    assert "docker-user" not in caplog.text
    assert "docker-password" not in caplog.text
    assert secret not in (registry_entry.error or "")
    assert len(registry_entry.error or "") <= 4096


@pytest.mark.asyncio
async def test_run_docker_preserves_child_return_kind(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()
    proc = AsyncMock(pid=4242)
    proc.returncode = 0
    proc.communicate = AsyncMock(
        return_value=(
            encode_run_node_result(RunNodeResult(True, "multiple")).encode(),
            b"",
        )
    )

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
    ):
        result = await run_docker_with_outcome(registry_entry)

    assert result == DockerRunResult(True, "multiple")


@pytest.mark.asyncio
async def test_run_docker_failure_preserves_child_persisted_metadata(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()
    child_entry = SimpleNamespace(
        id=registry_entry.id,
        status=TaskStatus.FAILED,
        error="child error",
        info_files=["child-log"],
        return_kind="exception",
        message="child message",
    )
    update_one = AsyncMock()
    mock_context.db.load_task_by_id = AsyncMock(return_value=child_entry)
    mock_context.db.get_collection = lambda model: SimpleNamespace(
        update_one=update_one
    )
    proc = AsyncMock(pid=4242)
    proc.returncode = 1
    proc.communicate = AsyncMock(
        return_value=(
            encode_run_node_result(
                RunNodeResult(False, "exception", "child error")
            ).encode(),
            b"container stderr",
        )
    )

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=False),
    ):
        result = await run_docker_with_outcome(registry_entry)

    assert result.success is False
    assert child_entry.info_files == ["child-log"]
    assert child_entry.return_kind == "exception"
    assert child_entry.message == "child message"
    assert mock_context.db.save.await_count == 1
    update = update_one.await_args.args[1]["$set"]
    assert set(update) == {"status", "error"}


@pytest.mark.asyncio
async def test_run_docker_redacts_database_uri_from_spawn_exception(
    tmp_path: Path, caplog
):
    secret = "mongodb://docker-user:docker-password@db.internal:27017/simstack"
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    mock_context.config.connection_string = secret
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch(
            "asyncio.create_subprocess_exec",
            AsyncMock(side_effect=OSError(f"spawn failed with {secret}")),
        ),
    ):
        result = await run_docker(registry_entry)

    assert result is False
    assert secret not in caplog.text
    assert "docker-user" not in caplog.text
    assert "docker-password" not in caplog.text
    assert secret not in (registry_entry.error or "")


def _harmonize_aware_exec(*, job_returncode: int):
    async def _exec(*cmd, **kwargs):
        cmd_list = list(cmd)
        if "--user" in cmd_list and "0:0" in cmd_list:
            proc = AsyncMock()
            proc.returncode = 0
            proc.communicate = AsyncMock(return_value=(b"", b""))
            return proc
        return await _fake_docker_exec(returncode=job_returncode)(*cmd, **kwargs)

    return _exec


def _harmonize_command(mock_exec) -> list[str]:
    commands = [list(call.args) for call in mock_exec.await_args_list]
    harmonize = [cmd for cmd in commands if "--user" in cmd and "0:0" in cmd]
    assert len(harmonize) == 1
    return harmonize[0]


@pytest.mark.asyncio
async def test_run_docker_harmonizes_task_dir_after_success(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        "simstack.core.run_docker.launcher_owner_ids",
        lambda: (4242, 4243),
    )
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("simstack.core.run_docker.platform.system", return_value="Linux"),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_harmonize_aware_exec(job_returncode=0),
        ) as mock_exec,
    ):
        result = await run_docker_with_outcome(registry_entry)

    assert result.success is True
    command = _harmonize_command(mock_exec)
    task_dir = tmp_path / "psi4_calculator" / "abc123"
    assert command[:8] == [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "--entrypoint",
    ]
    assert command[8] == "python"
    assert f"{task_dir.resolve()}:/work" in command
    assert f"{task_dir.parent.resolve()}:/parent" in command
    assert f"{tmp_path.resolve()}:/parent" not in command
    assert f"{tmp_path.resolve()}:/work" not in command
    assert "molecular-qm-psi4:latest" in command
    assert command[-4:] == ["4242", "4243", "/work", "/parent"]
    assert "0o664" in command[command.index("-c") + 1]
    assert "0o775" in command[command.index("-c") + 1]


@pytest.mark.asyncio
async def test_run_docker_harmonizes_task_dir_after_nonzero_exit(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("simstack.core.run_docker.platform.system", return_value="Linux"),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_harmonize_aware_exec(job_returncode=1),
        ) as mock_exec,
        patch("simstack.core.run_docker.inspect_docker_oomkilled", return_value=False),
    ):
        result = await run_docker_with_outcome(registry_entry)

    assert result.success is False
    assert registry_entry.error is not None
    assert "exit 1" in registry_entry.error
    command = _harmonize_command(mock_exec)
    assert command[-4:] == ["1000", "1000", "/work", "/parent"]
    assert "--user" in command
    assert "0:0" in command


@pytest.mark.asyncio
async def test_run_docker_skips_harmonize_on_windows(tmp_path: Path):
    resource_config = _psi4_image_config(tmp_path)
    mock_context = _mock_context(tmp_path, resource_config)
    registry_entry = _registry_entry()

    with (
        patch("simstack.core.run_docker.context", mock_context),
        patch("simstack.core.run_docker.platform.system", return_value="Windows"),
        patch("simstack.core.run_docker.launcher_owner_ids", side_effect=AssertionError("should not be called")),
        patch(
            "asyncio.create_subprocess_exec",
            side_effect=_fake_docker_exec(returncode=0),
        ) as mock_exec,
    ):
        result = await run_docker_with_outcome(registry_entry)

    assert result.success is True
    commands = [list(call.args) for call in mock_exec.await_args_list]
    assert not any("--network" in cmd for cmd in commands)
