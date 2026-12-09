import logging
from types import SimpleNamespace

import pytest

from simstack.core.task_id import clear_task_id, set_task_id
from simstack.models.document import ObjectId
from simstack.models.file_instance import FileInstance
from simstack.models.files import FileStack
from simstack.models.parameters import Resource
from simstack.server_api.log_upload import APILogHandler
from simstack.util.file_transfer_client import resolve_instance_path


def test_external_file_instance_resolves_to_copied_file(tmp_path, monkeypatch, caplog):
    workdir = tmp_path / "work"
    workdir.mkdir()
    source = tmp_path / "final_geometry.xyz"
    content = b"1\ngeometry\nH 0 0 0\n"
    source.write_bytes(content)
    monkeypatch.setattr(
        "simstack.core.context.context",
        SimpleNamespace(
            config=SimpleNamespace(workdir=workdir, resource=Resource(value="local"))
        ),
    )
    monkeypatch.setattr("getpass.getuser", lambda: "test-user")

    task_id = str(ObjectId())
    with caplog.at_level(logging.DEBUG, logger="file_instance"):
        instance = FileInstance.from_local_file(source, ObjectId(), tasks_id=task_id)
    source.unlink()

    copied_file = resolve_instance_path(instance.path, workdir)
    assert copied_file.is_file()
    assert copied_file.name == source.name
    assert copied_file.read_bytes() == content
    messages = [record for record in caplog.records if record.name == "file_instance"]
    assert all(record.levelno == logging.DEBUG for record in messages)
    assert any("Copied" in record.getMessage() and task_id in record.getMessage()
               for record in messages)


@pytest.mark.parametrize(
    ("constructor", "in_memory", "failure", "operation"),
    [
        (FileInstance.from_local_file, False, "shutil.copyfile", "copy"),
        (FileInstance.from_local_file, False, "simstack.models.file_instance.hash_file", "read"),
        (FileStack.from_local_file, True, "shutil.copyfile", "copy"),
        (FileStack.from_local_file, True, "simstack.models.files.hash_file", "read"),
        (FileStack.from_local_file, False, "shutil.copyfile", "copy"),
    ],
)
def test_file_staging_errors_are_attached_to_the_task(
    tmp_path, monkeypatch, caplog, constructor, in_memory, failure, operation
):
    workdir = tmp_path / "work"
    workdir.mkdir()
    source = (tmp_path if operation == "copy" else workdir) / "result.txt"
    source.write_text("result")
    monkeypatch.setattr(
        "simstack.core.context.context",
        SimpleNamespace(
            config=SimpleNamespace(workdir=workdir, resource=Resource(value="local"))
        ),
    )

    def fail(*args, **kwargs):
        raise OSError("test I/O failure")

    monkeypatch.setattr(failure, fail)
    active_task_id = ObjectId()
    explicit_task_id = str(ObjectId())
    if constructor.__self__ is FileInstance:
        kwargs = {"file_stack_id": ObjectId()}
        expected_task_id = str(active_task_id)
    else:
        kwargs = {"in_memory": in_memory, "task_id": explicit_task_id}
        expected_task_id = explicit_task_id

    set_task_id(active_task_id)
    try:
        with pytest.raises(OSError, match="test I/O failure"):
            constructor(source, **kwargs)
    finally:
        clear_task_id()

    entries = [APILogHandler(None).create_log_entry(record) for record in caplog.records
               if record.levelno >= logging.ERROR]
    assert len(entries) == 1
    assert entries[0]["task_id"] == expected_task_id
    assert f"Failed to {operation}" in entries[0]["message"]
    assert "test I/O failure" in entries[0]["message"]
