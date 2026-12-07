import asyncio
import logging
import os
import platform
import re
import shlex
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, urlunparse

from simstack.core.context import context
from simstack.core.definitions import TaskStatus
from simstack.core.run_node_protocol import RESULT_PREFIX, parse_run_node_result
from simstack.models import NodeRegistry
from simstack.util.output_permissions import docker_harmonize_command, output_owner_ids
from simstack.util.sanitized_output import (
    redact_connection_string,
    sanitized_command,
    sanitized_tail,
)

logger = logging.getLogger("DockerRunner")

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_DOCKER_HUB_LIBRARY_PREFIX = "docker.io/library/"
_pull_locks: dict[str, asyncio.Lock] = {}
# In-container alias for the host resource workdir (not scratch). Must already
# exist in typical images. Nested /tmp/simstack is hidden by Apptainer's default
# host-/tmp bind; do not overlay container /tmp.
CONTAINER_WORKDIR = "/mnt"
# Images built before CONTAINER_WORKDIR moved still initialize --in-docker at
# /tmp/simstack. Bind the host workdir there too; --no-mount tmp keeps the
# image mkdir visible.
LEGACY_CONTAINER_WORKDIR = "/tmp/simstack"
_DOCKER_CIDFILE_NAME = ".docker_cid"
_SIGKILL_RC = 137
_SIGSEGV_RC = 139
_SLURM_MEMORY_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)\s*([MGmg])B?$")


@dataclass(frozen=True)
class DockerRunResult:
    success: bool
    return_kind: str
    error: str | None = None


async def _reload_registry_after_container(
    registry_entry: NodeRegistry,
) -> NodeRegistry:
    loader = getattr(context.db, "load_task_by_id", None)
    if not callable(loader):
        return registry_entry
    try:
        updated = await loader(registry_entry.id)
    except Exception:
        return registry_entry
    return updated or registry_entry


async def _persist_post_launch_failure(
    registry_entry: NodeRegistry, error: str
) -> None:
    """Update only failure fields so child-persisted metadata remains intact."""
    registry_entry.status = TaskStatus.FAILED
    registry_entry.error = error
    get_collection = getattr(context.db, "get_collection", None)
    if callable(get_collection):
        collection = get_collection(NodeRegistry)
        await collection.update_one(
            {"_id": registry_entry.id},
            {
                "$set": {
                    "status": TaskStatus.FAILED.value,
                    "error": error,
                }
            },
        )
        return
    await context.db.save(registry_entry)


def launcher_owner_ids() -> tuple[int, int]:
    """Uid and gid of the shared workdir, never the container's root user."""
    workdir = getattr(getattr(context, "config", None), "workdir", None)
    if not workdir:
        raise ValueError("workdir is required to harmonize task output")
    return output_owner_ids(workdir)


def docker_harmonize_image(resource_config: object) -> str:
    """A local Docker image that can run the ownership helper as root."""
    if resource_config is None:
        raise ValueError("docker image is required to harmonize task output")
    resource = getattr(resource_config, "_resource", None)
    section_fn = getattr(resource_config, "_resource_section", None)
    if not isinstance(resource, str) or not resource or not callable(section_fn):
        raise ValueError("docker image is required to harmonize task output")
    section = section_fn(resource)
    programs = section.get("program") if isinstance(section, dict) else None
    if not isinstance(programs, dict):
        raise ValueError("docker image is required to harmonize task output")
    for program in programs.values():
        if not isinstance(program, dict):
            continue
        image = program.get("docker_image")
        command = program.get("docker_cmd", "docker")
        if command != "docker":
            continue
        if not isinstance(image, str) or not image.strip():
            continue
        if image.endswith(".sif") or image.startswith("docker://"):
            continue
        return image
    raise ValueError("docker image is required to harmonize task output")


def task_directory(path: Path | str, workdir: Path | str) -> tuple[Path, Path]:
    """Return ``(task_dir, node_dir)`` for an output path under the workdir."""
    resolved = Path(path).resolve()
    root = Path(workdir).resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(
            f"transfer path {resolved} is outside workdir {root}"
        ) from exc
    if len(relative.parts) < 2:
        raise ValueError(
            f"transfer path {resolved} is not inside a node task directory under {root}"
        )
    node_dir = root / relative.parts[0]
    task_dir = node_dir / relative.parts[1]
    if not task_dir.is_dir():
        raise ValueError(f"task directory does not exist: {task_dir}")
    return task_dir, node_dir


def node_directories_to_harmonize(workdir: Path | str, uid: int, gid: int) -> list[Path]:
    """Node directories whose owner is not the workdir owner, including every child."""
    pending: list[Path] = []
    for node_dir in Path(workdir).iterdir():
        if node_dir.name.startswith("."):
            continue
        try:
            node_stat = os.lstat(node_dir)
        except OSError:
            pending.append(node_dir)
            continue
        if stat.S_ISLNK(node_stat.st_mode) or not stat.S_ISDIR(node_stat.st_mode):
            continue
        if node_stat.st_uid != uid or node_stat.st_gid != gid:
            pending.append(node_dir)
            continue
        try:
            children = list(node_dir.iterdir())
        except OSError:
            pending.append(node_dir)
            continue
        for child in children:
            try:
                child_stat = os.lstat(child)
            except OSError:
                pending.append(node_dir)
                break
            if stat.S_ISLNK(child_stat.st_mode):
                continue
            if child_stat.st_uid != uid or child_stat.st_gid != gid:
                pending.append(node_dir)
                break
    return pending


def harmonize_directory_blocking(
    image: str,
    task_dir: Path | str,
    uid: int,
    gid: int,
    parent_dir: Path | str | None = None,
) -> None:
    command = docker_harmonize_command(
        image=image,
        task_dir=task_dir,
        uid=uid,
        gid=gid,
        parent_dir=parent_dir,
    )
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(
            f"harmonize task directory {task_dir} failed rc={completed.returncode}: {detail}"
        )


async def _harmonize_docker_task_dir(
    image: str,
    task_dir: Path,
    uid: int,
    gid: int,
    parent_dir: Path | None = None,
) -> None:
    command = docker_harmonize_command(
        image=image,
        task_dir=task_dir,
        uid=uid,
        gid=gid,
        parent_dir=parent_dir,
    )
    logger.info(
        "harmonizing task directory %s to %s:%s",
        task_dir,
        uid,
        gid,
    )
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_b, stderr_b = await process.communicate()
    if process.returncode != 0:
        detail = (stderr_b or stdout_b or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"harmonize task directory {task_dir} failed rc={process.returncode}: {detail}"
        )


async def repair_root_owned_directories(
    workdir: Path | str, resource_config: object
) -> None:
    """Give the workdir owner every node directory a root container left behind."""
    if platform.system() != "Linux":
        return
    if not workdir:
        raise ValueError("workdir is required to harmonize task output")
    workdir = Path(workdir)
    try:
        uid, gid = output_owner_ids(workdir)
        pending = node_directories_to_harmonize(workdir, uid, gid)
        if not pending:
            return
        image = docker_harmonize_image(resource_config)
    except (OSError, ValueError) as exc:
        logger.info("Skipping root-owned output repair: %s", exc)
        return
    logger.info(
        "Repairing %s root-owned node directories under %s",
        len(pending),
        workdir,
    )
    for node_dir in pending:
        try:
            await _harmonize_docker_task_dir(image, node_dir, uid, gid)
        except Exception:
            logger.exception("Failed to harmonize %s", node_dir)


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 1 else None


def _slurm_task_count(slurm: object) -> int:
    tasks = _positive_int(getattr(slurm, "tasks", None))
    if tasks is not None:
        return tasks
    tasks_per_node = _positive_int(getattr(slurm, "tasks_per_node", None))
    if tasks_per_node is not None:
        return tasks_per_node
    return 1


def docker_cpu_limit(slurm: object | None) -> int | None:
    """Docker/Apptainer CPU count: cpus_per_task * tasks (or tasks_per_node)."""
    if slurm is None:
        return None

    cpus_per_task = _positive_int(getattr(slurm, "cpus_per_task", None))
    tasks = _positive_int(getattr(slurm, "tasks", None))
    tasks_per_node = _positive_int(getattr(slurm, "tasks_per_node", None))
    if cpus_per_task is None and tasks is None and tasks_per_node is None:
        return None

    return (cpus_per_task or 1) * _slurm_task_count(slurm)


def _parse_slurm_memory(value: object) -> tuple[float, str] | None:
    if not isinstance(value, str):
        return None
    match = _SLURM_MEMORY_PATTERN.fullmatch(value.strip())
    if match is None:
        return None
    return float(match.group(1)), match.group(2).lower()


def _format_container_memory(amount: float, unit: str, *, uppercase: bool) -> str:
    formatted_amount = str(int(amount)) if amount == int(amount) else str(amount)
    formatted_unit = unit.upper() if uppercase else unit.lower()
    return f"{formatted_amount}{formatted_unit}"


def docker_memory_limit(slurm: object | None, *, uppercase: bool = False) -> str | None:
    """Container memory from Slurm ``mem``, or ``mem_per_cpu`` times CPU count."""
    if slurm is None:
        return None

    mem = _parse_slurm_memory(getattr(slurm, "mem", None))
    if mem is not None:
        amount, unit = mem
        return _format_container_memory(amount, unit, uppercase=uppercase)

    mem_per_cpu = _parse_slurm_memory(getattr(slurm, "mem_per_cpu", None))
    if mem_per_cpu is None:
        return None

    cpu_count = docker_cpu_limit(slurm) or 1
    amount, unit = mem_per_cpu
    return _format_container_memory(amount * cpu_count, unit, uppercase=uppercase)


def container_resource_args(docker_cmd: str, slurm: object | None) -> list[str]:
    """CPU and memory flags for Docker and direct Apptainer runs.

    Inside a Slurm job, Apptainer inherits the limits applied by the scheduler.
    A direct launch uses the configured runtime limits.
    """
    if docker_cmd == "apptainer" and os.environ.get("SLURM_JOB_ID"):
        return []

    args: list[str] = []
    cpu_limit = docker_cpu_limit(slurm)
    if cpu_limit is not None:
        args.extend(["--cpus", str(cpu_limit)])

    memory_limit = docker_memory_limit(slurm, uppercase=docker_cmd == "apptainer")
    if memory_limit is not None:
        args.extend(["--memory", memory_limit])
    return args


def docker_cidfile_path(task_dir: Path | str) -> Path:
    return Path(task_dir) / _DOCKER_CIDFILE_NAME


def prepare_docker_cidfile(task_dir: Path | str) -> Path:
    """Return a cidfile path Docker can create. Docker errors if the file already exists."""
    cidfile = docker_cidfile_path(task_dir)
    cidfile.unlink(missing_ok=True)
    return cidfile


def read_container_id(cidfile: Path | str) -> str | None:
    try:
        container_id = Path(cidfile).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return container_id or None


def inspect_docker_oomkilled(container_id: str) -> bool | None:
    """Return Docker ``State.OOMKilled``, or None if inspect fails."""
    try:
        result = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.OOMKilled}}", container_id],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip().lower()
    if value == "true":
        return True
    if value == "false":
        return False
    return None


def format_container_failure_error(
    returncode: int | None,
    *,
    oom_killed: bool | None = None,
    memory_limit: str | None = None,
    docker_cmd: str = "docker",
) -> str:
    """Human-readable task error for a dead docker/apptainer container."""
    rc = "unknown" if returncode is None else returncode
    oom_suffix = ""
    if oom_killed is True:
        oom_suffix = ", OOMKilled=true"
    elif oom_killed is False:
        oom_suffix = ", OOMKilled=false"

    if memory_limit:
        mem_hint = f"{docker_cmd} --memory was {memory_limit}."
    else:
        mem_hint = (
            f"{docker_cmd} --memory was not set (Slurm mem/mem_per_cpu unset). "
            "Increase mem or mem_per_cpu on the job."
        )

    if oom_killed is True:
        return (
            f"Container killed (exit {rc}{oom_suffix}). Likely out of memory. {mem_hint}"
        )
    if returncode in (_SIGKILL_RC, _SIGSEGV_RC):
        return (
            f"Container killed (exit {rc}{oom_suffix}). Likely OOM / SIGKILL. {mem_hint}"
        )
    extra = f" {docker_cmd} --memory was {memory_limit}." if memory_limit else ""
    return f"Container failed (exit {rc}{oom_suffix}).{extra}".rstrip()


def _container_oom_killed(
    docker_cmd: str, cidfile: Path | None
) -> bool | None:
    if docker_cmd != "docker" or cidfile is None:
        return None
    container_id = read_container_id(cidfile)
    if not container_id:
        return None
    return inspect_docker_oomkilled(container_id)


def _image_has_registry_host(image: str) -> bool:
    """True if the first path component looks like a registry (host:port or host.tld)."""
    if "/" not in image:
        return False
    first = image.split("/", 1)[0]
    return ":" in first or "." in first


def resolve_docker_pull_ref(image: str, docker_registry: str | None) -> str | None:
    """Registry ref to ``docker pull``, or None to skip (local / Hub library alias)."""
    if not image or image.endswith(".sif") or image.startswith("docker://"):
        return None

    name = image
    if name.startswith(_DOCKER_HUB_LIBRARY_PREFIX):
        name = name[len(_DOCKER_HUB_LIBRARY_PREFIX) :]
    elif name.startswith("docker.io/"):
        name = name[len("docker.io/") :]

    if _image_has_registry_host(name):
        return name

    if docker_registry:
        return f"{docker_registry.rstrip('/')}/{name}"
    return None


def _pull_lock(pull_ref: str) -> asyncio.Lock:
    lock = _pull_locks.get(pull_ref)
    if lock is None:
        lock = asyncio.Lock()
        _pull_locks[pull_ref] = lock
    return lock


async def pull_docker_image(image: str, docker_registry: str | None) -> None:
    """Pull ``image`` when a registry is known. Failure is logged; run still proceeds."""
    connection_string = getattr(context.config, "connection_string", None)
    safe_image = sanitized_tail(image, connection_string, limit=512)
    pull_ref = resolve_docker_pull_ref(image, docker_registry)
    if pull_ref is None:
        logger.debug(
            "Skipping docker pull for %s (no docker_registry / local tag)", safe_image
        )
        return

    safe_pull_ref = sanitized_tail(pull_ref, connection_string, limit=512)

    async with _pull_lock(pull_ref):
        logger.info("docker pull %s", safe_pull_ref)
        try:
            process = await asyncio.create_subprocess_exec(
                "docker",
                "pull",
                pull_ref,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, stderr_b = await process.communicate()
        except OSError as exc:
            logger.warning(
                "docker pull %s failed to start: %s",
                safe_pull_ref,
                sanitized_tail(str(exc), connection_string),
            )
            return

        stdout = sanitized_tail(stdout_b, connection_string)
        stderr = sanitized_tail(stderr_b, connection_string)
        if process.returncode != 0:
            logger.warning(
                "docker pull %s failed rc=%s stderr=%s stdout=%s; using local image if present",
                safe_pull_ref,
                process.returncode,
                stderr,
                stdout,
            )
            return
        if stdout:
            logger.info("docker pull %s: %s", safe_pull_ref, stdout.splitlines()[-1])

        if pull_ref != image:
            try:
                tag_process = await asyncio.create_subprocess_exec(
                    "docker",
                    "tag",
                    pull_ref,
                    image,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            except OSError as exc:
                logger.warning(
                    "docker tag %s -> %s failed to start: %s",
                    safe_pull_ref,
                    safe_image,
                    sanitized_tail(str(exc), connection_string),
                )
                return
            _, tag_err = await tag_process.communicate()
            if tag_process.returncode != 0:
                logger.warning(
                    "docker tag %s -> %s failed rc=%s stderr=%s",
                    safe_pull_ref,
                    safe_image,
                    tag_process.returncode,
                    sanitized_tail(tag_err, connection_string),
                )
            else:
                logger.info("docker tag %s -> %s", safe_pull_ref, safe_image)


def host_project_file_mounts(project_root: Path | str) -> list[tuple[Path, str]]:
    """Host project files bind-mounted at ``/app`` inside the container.

    Images do not COPY ``config.toml`` (it is host-specific). Nested docker
    dispatch looks up ``docker_image`` from that file via ResourceConfig.
    """
    root = Path(project_root)
    mounts: list[tuple[Path, str]] = []
    for name in ("simstack.toml", "config.toml"):
        path = root / name
        if path.is_file():
            mounts.append((path, f"/app/{name}"))
        else:
            logger.warning("Not mounting %s into container; file missing: %s", name, path)
    return mounts


def ensure_host_task_workdir(workdir: Path | str, node_name: str, node_id: str) -> Path:
    """Create the task directory as the host user before Docker/Apptainer runs.

    Containers default to root. If they mkdir ``{workdir}/{node_name}/{id}`` on a
    bind-mounted volume, the node-type directory becomes root-owned mode 755 and
    the runner user can no longer create later task dirs.
    """
    path = Path(workdir) / node_name / str(node_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _mongo_host_is_loopback(connection_string: str | None) -> bool:
    if not connection_string:
        return False
    host = (urlparse(connection_string).hostname or "").lower()
    return host in _LOCAL_HOSTS


def _rewrite_mongo_host(connection_string: str, new_host: str) -> str:
    """Replace the Mongo URI host while preserving userinfo, port, path, and query."""
    parsed = urlparse(connection_string)
    userinfo = ""
    if parsed.username is not None:
        userinfo = parsed.username
        if parsed.password is not None:
            userinfo += f":{parsed.password}"
        userinfo += "@"
    port = parsed.port
    hostport = new_host if port is None else f"{new_host}:{port}"
    return urlunparse(
        (parsed.scheme, f"{userinfo}{hostport}", parsed.path, parsed.params, parsed.query, parsed.fragment)
    )


def _docker_loopback_mongo_args(connection_string: str) -> tuple[str, list[str]]:
    """
    Make loopback Mongo reachable from inside `docker run`.

    On Linux, mongod often binds 127.0.0.1 only, so bridge networking cannot
    reach it — use host networking. On Docker Desktop (Windows/macOS), rewrite
    to host.docker.internal instead.
    """
    if platform.system() == "Linux":
        logger.info("Mongo URI uses loopback; using --network host for docker run")
        return connection_string, ["--network", "host"]

    rewritten = _rewrite_mongo_host(connection_string, "host.docker.internal")
    logger.info(
        "Mongo URI uses loopback; rewriting host to host.docker.internal for docker run"
    )
    return rewritten, ["--add-host", "host.docker.internal:host-gateway"]


def _reload_resource_config() -> None:
    """Re-read config.toml so docker_image assignments from git pull are visible."""
    resource_config = context.resource_config
    if resource_config is None:
        return
    resource_config.reload()
    logger.info("Reloaded resource config from %s", resource_config._config_path)


def _docker_program_config(registry_entry: NodeRegistry) -> tuple[dict, str]:
    """Look up ``[resource.program.<node>]`` after config.toml has been reloaded.

    ``self`` means the resource on which this runner is currently executing.
    """
    task_resource = str(registry_entry.parameters.resource)
    lookup_resource = (
        str(context.config.resource) if task_resource == "self" else task_resource
    )
    try:
        program_config = context.resource_config.get_program(
            registry_entry.name, resource=lookup_resource
        )
    except ValueError:
        program_config = {}
    return program_config, lookup_resource


async def run_docker_with_outcome(registry_entry: NodeRegistry) -> DockerRunResult:
    _reload_resource_config()
    program_config, lookup_resource = _docker_program_config(registry_entry)

    image = program_config.get("docker_image", None)
    if image is None:
        logger.error(f"Docker image for {registry_entry.name} not found for task_id: {registry_entry.id} (looked up resource={lookup_resource})")
        registry_entry.status = TaskStatus.FAILED
        registry_entry.error = f"Docker image for {registry_entry.name} not found (resource={lookup_resource})"
        await context.db.save(registry_entry)
        return DockerRunResult(False, "none", registry_entry.error)
    docker_cmd = program_config.get("docker_cmd", None)
    if docker_cmd is None:
        docker_cmd = "docker"

    if docker_cmd == "apptainer":
        if not image.endswith(".sif") and not image.startswith("docker://"):
             image += ".sif"

    workdir = context.config.workdir
    task_dir = ensure_host_task_workdir(workdir, registry_entry.name, str(registry_entry.id))
    cidfile: Path | None = None
    if docker_cmd == "docker":
        cidfile = prepare_docker_cidfile(task_dir)
    project_file_mounts = host_project_file_mounts(context.config.project_root)
    configured_connection_string = context.config.connection_string
    connection_string = configured_connection_string
    docker_net_args: list[str] = []

    if docker_cmd == "docker" and _mongo_host_is_loopback(connection_string):
        connection_string, docker_net_args = _docker_loopback_mongo_args(connection_string)

    slurm_parameters = getattr(registry_entry.parameters, "slurm_parameters", None)
    resource_args = container_resource_args(docker_cmd, slurm_parameters)
    if resource_args:
        logger.info(
            "task_id: %s applying container resource limits from slurm_parameters: %s",
            registry_entry.id,
            shlex.join(resource_args),
        )
    elif docker_cmd == "apptainer" and (
        docker_cpu_limit(slurm_parameters) is not None
        or docker_memory_limit(slurm_parameters) is not None
    ):
        logger.info(
            "task_id: %s omitting apptainer --cpus/--memory (need cgroups v2); "
            "Slurm already limits the job",
            registry_entry.id,
        )

    # Prefer the task resource inside the container (self -> local for image/workdir lookups).
    container_resource = lookup_resource
    if docker_cmd == "docker":
        docker_registry = None
        if context.resource_config is not None:
            docker_registry = context.resource_config.get_docker_registry(lookup_resource)
        await pull_docker_image(image, docker_registry)
        if cidfile is None:
            raise RuntimeError("docker cidfile was not prepared")
        project_mount_args: list[str] = []
        for host_path, dest in project_file_mounts:
            project_mount_args.extend(["-v", f"{host_path}:{dest}"])
        cmd = [
            "docker", "run",
            "--cidfile", str(cidfile),
            *docker_net_args,
            *resource_args,
            "-e", f"SIMSTACK_DB_DATABASE={context.config.db_name}",
            "-e", f"SIMSTACK_DB_TEST_DATABASE={context.config.db_name}",
            "-e", f"SIMSTACK_DB_CONNECTION_STRING={connection_string}",
            "-v", f"{workdir}:{CONTAINER_WORKDIR}",
            "-v", f"{workdir}:{LEGACY_CONTAINER_WORKDIR}",
            *project_mount_args,
            image,
            "--node-id", str(registry_entry.id),
            "--resource", container_resource,
            "--project-root", "/app",
            "--in-docker",
        ]
    elif docker_cmd == "apptainer":
        bind_args = [
            "--no-mount", "tmp",
            "--bind", f"{workdir}:{CONTAINER_WORKDIR}",
            "--bind", f"{workdir}:{LEGACY_CONTAINER_WORKDIR}",
        ]
        scratch = os.environ.get("SCRATCH", "").strip()
        if scratch:
            scratch_path = Path(scratch)
            scratch_root = scratch_path.resolve()
            mount_roots = {
                Path(root).resolve() for root in ("/tmp", "/scratch", "/ramdisk")
            }
            if scratch_root not in mount_roots and scratch_path.is_dir():
                bind_args.extend(["--bind", f"{scratch_path}:{scratch_path}"])
        for host_path, dest in project_file_mounts:
            bind_args.extend(["--bind", f"{host_path}:{dest}"])
        cmd = [
            "apptainer", "run",
            *resource_args,
            "--env", f"SIMSTACK_DB_DATABASE={context.config.db_name}",
            "--env", f"SIMSTACK_DB_TEST_DATABASE={context.config.db_name}",
            "--env", f"SIMSTACK_DB_CONNECTION_STRING={connection_string}",
            *bind_args,
            image,
            "--node-id", str(registry_entry.id),
            "--resource", container_resource,
            "--project-root", "/app",
            "--in-docker",
        ]
    else:
        registry_entry.error = f"Unsupported command {docker_cmd}"
        logger.error("%s for task_id: %s", registry_entry.error, registry_entry.id)
        registry_entry.status = TaskStatus.FAILED
        await context.db.save(registry_entry)
        return DockerRunResult(False, "none", registry_entry.error)

    # Mark queued just before launch so the UI / pollers see the handoff.
    registry_entry.status = TaskStatus.SLURM_QUEUED
    await context.db.save(registry_entry)
    logger.info(
        "task_id: %s status set to %s before docker launch",
        registry_entry.id,
        TaskStatus.SLURM_QUEUED,
    )

    sanitized_cmd = sanitized_command(cmd, configured_connection_string)
    sanitized_cmd = sanitized_command(sanitized_cmd, connection_string)

    logger.info(
        "starting docker for task_id: %s full docker command: %s",
        registry_entry.id,
        shlex.join(sanitized_cmd),
    )

    # DETACHED_PROCESS opens a console on Windows. CREATE_NO_WINDOW hides it.
    creationflags = 0
    if platform.system() == "Windows":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(
            subprocess, "CREATE_NO_WINDOW", 0x08000000
        )

    process_started = False
    outcome: DockerRunResult | None = None
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
            start_new_session=True if platform.system() != "Windows" else False
        )
        process_started = True
        from simstack.core.services.task_termination import record_process_id

        await record_process_id(registry_entry, process.pid, context.db)

        stdout_b, stderr_b = await process.communicate()
        registry_entry = await _reload_registry_after_container(registry_entry)

        stdout = redact_connection_string(
            sanitized_tail(stdout_b, configured_connection_string), connection_string
        )
        stderr = redact_connection_string(
            sanitized_tail(stderr_b, configured_connection_string), connection_string
        )
        child_outcome = parse_run_node_result(stdout)

        if process.returncode != 0:
            oom_killed = _container_oom_killed(docker_cmd, cidfile)
            memory_limit = (
                docker_memory_limit(slurm_parameters)
                if docker_cmd != "apptainer"
                else None
            )
            base_error = format_container_failure_error(
                process.returncode,
                oom_killed=oom_killed,
                memory_limit=memory_limit,
                docker_cmd=docker_cmd,
            )
            visible_stdout = "\n".join(
                line
                for line in stdout.splitlines()
                if not line.startswith(RESULT_PREFIX)
            ).strip()
            details = []
            if child_outcome is not None and child_outcome.error:
                details.append(child_outcome.error)
            if visible_stdout:
                details.append(f"stdout:\n{visible_stdout}")
            if stderr:
                details.append(f"stderr:\n{stderr}")
            detail_limit = max(4096 - len(base_error) - 1, 0)
            detail_tail = sanitized_tail(
                "\n".join(details),
                configured_connection_string,
                limit=detail_limit,
            )
            registry_entry.error = (
                f"{base_error}\n{detail_tail}" if detail_tail else base_error
            )
            logger.error(
                "docker run failed for task_id: %s rc=%s oom_killed=%s error=%s stderr=%s stdout=%s cmd=%s",
                registry_entry.id,
                process.returncode,
                oom_killed,
                registry_entry.error,
                stderr,
                stdout,
                shlex.join(sanitized_cmd),
            )
            await _persist_post_launch_failure(
                registry_entry, registry_entry.error
            )
            outcome = DockerRunResult(
                False,
                child_outcome.return_kind if child_outcome is not None else "exception",
                registry_entry.error,
            )
        elif child_outcome is None or not child_outcome.success:
            base_error = (
                child_outcome.error
                if child_outcome is not None and child_outcome.error
                else "Docker child did not emit a valid successful run_node result"
            )
            registry_entry.error = sanitized_tail(
                "\n".join(
                    part
                    for part in [base_error, f"stdout:\n{stdout}" if stdout else "", f"stderr:\n{stderr}" if stderr else ""]
                    if part
                ),
                configured_connection_string,
            )
            await _persist_post_launch_failure(
                registry_entry, registry_entry.error
            )
            outcome = DockerRunResult(
                False,
                child_outcome.return_kind if child_outcome is not None else "none",
                registry_entry.error,
            )
        else:
            if stdout:
                # For `docker run` without -d, stdout is the actual output of the command
                logger.info("Docker container output for task_id: %s: %s", registry_entry.id, stdout)
            else:
                logger.info("Docker container spawned for task_id: %s", registry_entry.id)
            if stderr:
                # Some Docker setups warn on stderr even on success
                logger.warning("docker run stderr for task_id: %s: %s", registry_entry.id, stderr)

            outcome = DockerRunResult(True, child_outcome.return_kind)
    except Exception as e:
        if process_started:
            registry_entry = await _reload_registry_after_container(registry_entry)
        clean_error = redact_connection_string(
            sanitized_tail(str(e), configured_connection_string),
            connection_string,
        )
        logger.error(
            "fatal error in running docker task_id: %s %s",
            registry_entry.id,
            clean_error,
        )
        if not getattr(registry_entry, "error", None):
            registry_entry.error = f"Failed to run {docker_cmd}: {clean_error}"
        if process_started:
            await _persist_post_launch_failure(
                registry_entry, registry_entry.error
            )
        else:
            registry_entry.status = TaskStatus.FAILED
            await context.db.save(registry_entry)
        outcome = DockerRunResult(False, "exception", registry_entry.error)

    if process_started and docker_cmd == "docker" and platform.system() != "Windows":
        try:
            owner_uid, owner_gid = launcher_owner_ids()
            parent_dir = task_dir.parent
            if parent_dir.resolve() == Path(workdir).resolve():
                parent_dir = None
            await _harmonize_docker_task_dir(
                image, task_dir, owner_uid, owner_gid, parent_dir
            )
        except Exception as exc:
            clean_error = redact_connection_string(
                sanitized_tail(str(exc), configured_connection_string),
                connection_string,
            )
            logger.error(
                "task_id: %s failed to harmonize %s: %s",
                registry_entry.id,
                task_dir,
                clean_error,
            )
            if outcome.success:
                message = f"Failed to harmonize task directory ownership: {clean_error}"
                await _persist_post_launch_failure(registry_entry, message)
                outcome = DockerRunResult(False, "exception", message)
    return outcome


async def run_docker(registry_entry: NodeRegistry) -> bool:
    """Run a container while preserving the existing boolean API."""
    return (await run_docker_with_outcome(registry_entry)).success
