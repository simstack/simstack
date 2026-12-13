import logging
from types import SimpleNamespace

from odmantic import ObjectId

from simstack.models.file_instance import FileInstance
from simstack.models.parameters import Resource
from simstack.util.file_transfer_client import resolve_instance_path


def test_scratch_file_is_copied_into_workdir_without_error(
    tmp_path, monkeypatch, caplog
):
    workdir = tmp_path / "simstack"
    workdir.mkdir()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    source = scratch / "control"
    content = b"$coord\n"
    source.write_bytes(content)
    monkeypatch.setattr(
        "simstack.core.context.context",
        SimpleNamespace(
            config=SimpleNamespace(workdir=workdir, resource=Resource(value="local"))
        ),
    )
    monkeypatch.setattr("getpass.getuser", lambda: "ka_pr7831")

    with caplog.at_level(logging.DEBUG, logger="file_instance"):
        instance = FileInstance.from_local_file(
            source,
            ObjectId(),
            tasks_id="6b101b2027fbae5a2c84ae1c",
        )

    assert not any(record.levelno >= logging.ERROR for record in caplog.records)
    copied = resolve_instance_path(instance.path, workdir)
    assert copied.is_file()
    assert copied.name == "control"
    assert copied.read_bytes() == content
    assert "6b101b2027fbae5a2c84ae1c" in caplog.text
