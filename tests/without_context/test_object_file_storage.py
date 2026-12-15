import hashlib
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
import json

from simstack.models.files import FileStack
from simstack.models.file_instance import FileInstance
from simstack.models.parameters import Resource
from simstack.util.object_transfer import upload_object, download_object, ObjectFileClient
from simstack.util.file_transfer_client import FileTransferClient, FileTransferError


@pytest.fixture
def object_http():
    received = {}

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            received["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            received["authorization"] = self.headers.get("Authorization")
            self.send_response(200)
            self.end_headers()

        def do_GET(self):
            received["gets"] = received.get("gets", 0) + 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(received["body"])))
            self.end_headers()
            self.wfile.write(received["body"])

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield f"http://127.0.0.1:{server.server_port}/bucket/key?signature=test", received
    server.shutdown()
    worker.join()


@pytest.mark.parametrize("size", [0, 33, 8 * 1024 * 1024 + 9])
def test_direct_streaming_put_get_checksums_without_api_token(tmp_path, object_http, size):
    url, received = object_http
    source = tmp_path / "source"
    source.write_bytes(b"x" * size)
    checksum = hashlib.sha256(source.read_bytes()).hexdigest()
    upload_object(url, source, {"x-amz-meta-sha256": checksum})
    result = download_object({"download_url": url, "size_bytes": size, "checksum_sha256": checksum}, tmp_path / "target")
    assert result.path.read_bytes() == source.read_bytes()
    assert received["authorization"] is None


def test_repeated_download_checks_local_bytes_before_fetching(tmp_path, object_http):
    url, storage = object_http
    storage["body"] = b"snapshot"
    metadata = {"download_url": url, "size_bytes": 8, "checksum_sha256": hashlib.sha256(b"snapshot").hexdigest()}
    target = tmp_path / "data.bin"
    first = download_object(metadata, target)
    assert download_object(metadata, target) == first
    assert storage["gets"] == 1

    target.write_bytes(b"modified")
    with pytest.raises(FileExistsError):
        download_object(metadata, target)
    assert storage["gets"] == 1
    assert target.read_bytes() == b"modified"


def test_corrupt_download_never_publishes_cache_file(tmp_path, object_http):
    url, received = object_http
    received["body"] = b"wrong"
    with pytest.raises(FileTransferError, match="checksum mismatch"):
        download_object({"download_url": url, "size_bytes": 5, "checksum_sha256": "0" * 64}, tmp_path / "target")
    assert list(tmp_path.iterdir()) == []


def configure_context(tmp_path, monkeypatch):
    monkeypatch.setattr("simstack.core.context.context",
        SimpleNamespace(config=SimpleNamespace(workdir=tmp_path, resource=Resource(value="local")),
                        server=SimpleNamespace(requests=SimpleNamespace(authorization="runner"))))


def test_existing_local_file_never_requests_api(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "file"
    source.write_text("cached")
    value = FileStack(name="file", locations=[FileInstance(path="file", resource="local", created_at=datetime.now())])
    monkeypatch.setattr(value.__class__, "_get_via_server_transfer", lambda *args: pytest.fail("API called for local file"))
    assert value.get_raw(Resource(value="local")) == source


@pytest.mark.parametrize("location", ["local", "s3"])
def test_get_file_node_materializes_requested_location(tmp_path, monkeypatch, location):
    from simstack.methods.get_file import get_file
    from simstack.models.files import FileGetterArgs
    from tests.object_storage_fakes import OBJECTS

    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "sample.bin"
    data = b"scientific input"
    if location == "local":
        source.write_bytes(data)
        instance = FileInstance(path=source.name, resource="local", created_at=datetime.now())
    else:
        OBJECTS["sample"] = data
        instance = FileInstance(path="sample", resource="__s3__", location_type="s3",
                                object_key="sample", size_bytes=len(data), created_at=datetime.now())
    value = FileStack(name=source.name, locations=[instance])
    target_dir = tmp_path / "requested"
    args = FileGetterArgs(file_stack=value, local_resource=Resource(value="local"), local_dir=target_dir)

    result = get_file.__wrapped__(args)

    assert result.id == value.id
    assert (target_dir / source.name).read_bytes() == data
    assert sum(loc.resource.value == "local" and tmp_path / loc.path == target_dir / source.name
               for loc in result.locations) == 1


def test_get_file_node_requires_the_target_runner(tmp_path, monkeypatch):
    from simstack.methods.get_file import get_file
    from simstack.models.files import FileGetterArgs

    configure_context(tmp_path, monkeypatch)
    args = FileGetterArgs(file_stack=FileStack(name="sample.bin"),
                          local_resource=Resource(value="other"), local_dir=tmp_path)
    with pytest.raises(ValueError, match="other.*local"):
        get_file.__wrapped__(args)


def test_interrupted_local_materialization_can_be_retried(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "data.bin"
    source.write_bytes(b"complete data")
    target_dir = tmp_path / "work"
    value = FileStack(name=source.name, locations=[
        FileInstance(path=source.name, resource="local", created_at=datetime.now())
    ])
    resource = Resource(value="local")

    def interrupted(source, destination):
        destination.write(source.read(1))
        raise OSError("disk full")

    with monkeypatch.context() as scoped:
        scoped.setattr("shutil.copyfileobj", interrupted)
        with pytest.raises(OSError, match="disk full"):
            value.get_raw(resource, target_dir, copy_local_source=True)
    assert value.get_raw(resource, target_dir, copy_local_source=True).read_bytes() == b"complete data"


def test_runner_reuses_verified_snapshot_in_requested_directory(tmp_path, monkeypatch, object_http):
    configure_context(tmp_path, monkeypatch)
    url, storage = object_http
    storage["body"] = b"snapshot"
    checksum = hashlib.sha256(storage["body"]).hexdigest()
    ticket = {"download_url": url, "size_bytes": 8, "checksum_sha256": checksum}
    snapshot = FileInstance(path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
                            bucket="bucket", object_key="key", size_bytes=8, checksum_sha256=checksum)
    value = FileStack(name="sample.bin", locations=[snapshot])
    fresh = value.model_copy(deep=True)
    client = SimpleNamespace(create_transfer=lambda **kw: {"transfer_id": "t"},
                             download_file=lambda identity, path: download_object(ticket, path),
                             complete_transfer=lambda **kw: {"file_instance_id": "cached"})
    monkeypatch.setattr("simstack.models.files.FileTransferClient.from_context", lambda **kw: client)

    target = value.get(tmp_path / "first")
    assert fresh.get(target.parent) == target
    copied = value.get(tmp_path / "second")
    assert value.get(copied.parent) == copied
    assert copied.read_bytes() == target.read_bytes() == storage["body"]
    assert storage["gets"] == 1


def test_file_schema_exposes_all_location_paths_for_server_validation():
    from pydantic import AliasChoices, AliasPath, Field

    class AliasedFile(FileStack):
        locations: list[FileInstance] = Field(
            default_factory=list,
            validation_alias=AliasChoices("copies", AliasPath("storage", "items")),
            serialization_alias="instances",
        )

    schema = AliasedFile.model_json_schema()
    assert {tuple(path) for path in schema["x-simstack-file-fields"]["locations"]} == {
        ("locations",), ("copies",), ("storage", "items"), ("instances",),
    }


@pytest.mark.parametrize("kind", ["remote", "unavailable", "missing_key"])
def test_runner_cannot_request_upload_of_another_runners_file(tmp_path, monkeypatch, kind):
    configure_context(tmp_path, monkeypatch)
    locations = [FileInstance(path="file", resource="other", created_at=datetime.now())]
    if kind != "remote":
        locations.append(FileInstance(
            path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
            object_key=None if kind == "missing_key" else "key",
            status="deleted" if kind == "unavailable" else "available",
        ))
    value = FileStack(name="file", locations=locations)
    monkeypatch.setattr(FileTransferClient, "from_context",
                        lambda **kw: pytest.fail("A missing snapshot must not trigger a transfer"))
    with pytest.raises(ValueError, match="no available S3 object"):
        value.get(tmp_path / "target")


@pytest.mark.parametrize("resource,cached,status", [
    ("other", False, "available"), ("local", True, "available"), ("local", False, "deleted"),
])
def test_publication_never_uses_a_remote_path_or_cache_as_source(tmp_path, monkeypatch, resource, cached, status):
    configure_context(tmp_path, monkeypatch)
    (tmp_path / "result").write_bytes(b"unrelated file at same path")
    value = FileStack(name="result", locations=[
        FileInstance(path="result", resource=resource, created_at=datetime.now(), status=status, is_cached=cached)
    ])
    client = SimpleNamespace(object_api_prefix="/runner/objects",
                             publish=lambda *_: pytest.fail("Invalid publication source"))
    with pytest.raises(FileNotFoundError, match="No local source"):
        value.ensure_uploaded(client=client)


def test_failed_registration_preserves_the_local_staging_file(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    value = FileStack.from_string("keep me", "file")
    client = SimpleNamespace(object_api_prefix="/runner/objects",
                             publish=lambda *_: value.locations[0].model_dump())
    with pytest.raises(FileTransferError, match="available S3 object"):
        value.ensure_uploaded(client=client)
    assert value.get(tmp_path / "retry").read_text() == "keep me"


def test_runner_download_calls_only_target_routes(tmp_path, monkeypatch, object_http):
    configure_context(tmp_path, monkeypatch)
    url, storage = object_http
    storage["body"] = b"published"
    checksum = hashlib.sha256(storage["body"]).hexdigest()
    value = FileStack(name="result", locations=[
        FileInstance(path="task/result", resource="other", created_at=datetime.now()),
        FileInstance(path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
                     bucket="bucket", object_key="key", size_bytes=9, checksum_sha256=checksum),
    ])
    calls = []
    client = FileTransferClient(server_url="https://api.test", runner_token="private")

    def request(method, path, payload=None):
        calls.append((method, path, payload))
        return {
            ("POST", "/api/file-transfers"): {"transfer_id": "t"},
            ("GET", "/api/file-transfers/t/download-url"): {
                "download_url": url, "size_bytes": 9, "checksum_sha256": checksum,
            },
            ("POST", "/api/file-transfers/t/complete"): {"file_instance_id": "cached"},
        }[method, path]

    monkeypatch.setattr(client, "_json_request", request)
    monkeypatch.setattr(FileTransferClient, "from_context", lambda **kw: client)
    assert value.get(tmp_path).read_bytes() == storage["body"]
    assert calls == [
        ("POST", "/api/file-transfers", {
            "file_stack_id": str(value.id), "source_object_key": "key", "target_resource_name": "local",
        }),
        ("GET", "/api/file-transfers/t/download-url", None),
        ("POST", "/api/file-transfers/t/complete", {
            "target_resource_name": "local", "target_path": "result", "size_bytes": 9, "checksum_sha256": checksum,
        }),
    ]
    assert value.locations[-1].is_cached


def test_missing_local_file_falls_back_to_s3(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    value = FileStack(name="file", locations=[
        FileInstance(path="gone", resource="local", created_at=datetime.now()),
        FileInstance(path="key", resource="__s3__", created_at=datetime.now(), location_type="s3", bucket="bucket", object_key="key")])
    called = []
    monkeypatch.setattr(FileStack, "_get_via_server_transfer", lambda self, source, *args: called.append(source.location_type) or tmp_path / "downloaded")
    assert value.get_raw(Resource(value="local")).name == "downloaded"
    assert called == ["s3"]


def test_file_constructors_preserve_workflow_api_without_bson_payload(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    checksum = hashlib.sha256(b"data").hexdigest()
    class Client:
        object_api_prefix = "/runner/objects"

        def publish(self, file_stack, path):
            assert path.read_bytes() == b"data"
            return FileInstance(path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
                                bucket="bucket", object_key="key", checksum_sha256=checksum, size_bytes=4).model_dump()
    monkeypatch.setattr(ObjectFileClient, "from_context", lambda **kwargs: Client())
    value = FileStack.from_string("data", "input.txt")
    assert all(location.location_type == "local_path" for location in value.locations)
    value.ensure_uploaded()
    assert value.name == "input.txt"
    assert value.hash == checksum
    assert value.content is None and value.in_memory is False
    assert all(location.location_type == "s3" for location in value.locations)
    document = json.dumps(value.model_dump_doc()).encode()
    assert b"data" not in document
    assert all(location.checksum_sha256 == checksum for location in value.locations)


@pytest.mark.parametrize("secure_source", [False, True])
@pytest.mark.parametrize("source_change", ["overwrite", "remove"])
def test_local_file_snapshot_survives_source_changes_until_publication(tmp_path, monkeypatch, secure_source, source_change):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "output.txt"
    source.write_bytes(b"first result")
    value = FileStack.from_local_file(source, secure_source=secure_source)
    staged = Path(value._staging_directory)
    if source_change == "overwrite":
        source.write_bytes(b"second result")
    else:
        source.unlink()
    checksum = hashlib.sha256(b"first result").hexdigest()

    class Client:
        object_api_prefix = "/runner/objects"

        def publish(self, file_stack, path):
            assert path.read_bytes() == b"first result"
            assert file_stack.hash == checksum and file_stack.size == len(b"first result")
            return FileInstance(path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
                bucket="bucket", object_key="key", checksum_sha256=checksum, size_bytes=len(b"first result")).model_dump()

    value.ensure_uploaded(client=Client())
    assert not staged.exists()
    assert all(location.location_type == "s3" for location in value.locations)
    assert value.content is None and value.in_memory is False


@pytest.mark.parametrize("in_memory", [False, True])
def test_staged_scratch_file_can_be_published_and_retrieved_after_source_removal(
    tmp_path, monkeypatch, object_http, in_memory
):
    workdir = tmp_path / "work"
    workdir.mkdir()
    configure_context(workdir, monkeypatch)
    from simstack.core.context import context

    context.server.requests.authorization = "user"
    source = tmp_path / "control"
    data = b"$coord\n"
    source.write_bytes(data)
    value = FileStack.from_local_file(source, in_memory=in_memory)
    staged_path = workdir / value.locations[0].path
    assert staged_path.name == source.name
    assert staged_path.read_bytes() == data
    source.unlink()

    url, received = object_http
    client = ObjectFileClient(
        server_url="https://api.test", runner_token="test", object_api_prefix="/files/objects"
    )
    snapshot = FileInstance(
        path="key", resource="__s3__", created_at=datetime.now(), location_type="s3",
        bucket="bucket", object_key="key", size_bytes=len(data),
        checksum_sha256=hashlib.sha256(data).hexdigest(),
    )

    def request(method, endpoint, payload=None, **kwargs):
        if (method, endpoint) == ("POST", "/files/objects/prepare"):
            assert payload["name"] == source.name
            assert payload["checksum_sha256"] == snapshot.checksum_sha256
            return {"upload_id": "upload", "upload_url": url, "upload_headers": {}}
        if (method, endpoint) == ("POST", "/files/objects/upload/complete"):
            return {"locations": [snapshot.model_dump()]}
        assert (method, endpoint) == ("GET", f"/files/objects/{value.id}/download?object_key=key")
        return {"download_url": url, "size_bytes": len(data), "checksum_sha256": snapshot.checksum_sha256}

    monkeypatch.setattr(client, "_json_request", request)
    monkeypatch.setattr(ObjectFileClient, "for_api", lambda requests: client)
    value.ensure_uploaded(client=client)
    assert received["body"] == data
    assert [location.location_type for location in value.locations] == ["s3"]
    staged_path.unlink(missing_ok=True)
    target = value.get(tmp_path / "retrieved")
    assert target.name == source.name
    assert target.read_bytes() == data
    assert received["gets"] == 1


@pytest.mark.parametrize("constructor", ["default_local", "secure_local", "string"])
def test_snapshot_materializes_independent_copy_in_requested_directory(tmp_path, monkeypatch, constructor):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "input.txt"
    source.write_text("original input")
    value = (FileStack.from_string("original input", source.name) if constructor == "string"
             else FileStack.from_local_file(source, secure_source=constructor == "secure_local"))
    source.unlink()
    target = tmp_path / "materialized"
    downloaded = value.get_raw(Resource(value="local"), target)
    assert downloaded == target / "input.txt"
    assert downloaded.read_text() == "original input"
    downloaded.write_text("modified by application")
    assert value.get(tmp_path / "second").read_text() == "original input"


@pytest.mark.parametrize("constructor", ["default_local", "secure_local", "string"])
def test_node_runner_stages_actual_snapshot_into_scratch(tmp_path, monkeypatch, constructor):
    from simstack.core.node_runner import NodeRunner
    from simstack.util.resource_config import ResourceConfig

    configure_context(tmp_path, monkeypatch)
    from simstack.core.context import context
    config_file = tmp_path / "config.toml"
    config_file.write_text(f'[local.setup]\ntmp_base_dir = "{(tmp_path / "scratch").as_posix()}"\n')
    context.initialized = True
    context.resource_config = ResourceConfig(config_file, "local")
    source = tmp_path / "input.txt"
    source.write_text("original input")
    value = (FileStack.from_string("original input", source.name) if constructor == "string"
             else FileStack.from_local_file(source, secure_source=constructor == "secure_local"))
    source.unlink()
    runner = NodeRunner("program", "task")
    scratch = runner.stage(input_files=[value])
    assert (scratch / "input.txt").read_text() == "original input"
    (scratch / "input.txt").write_text("modified in scratch")
    assert value.get(tmp_path / "second").read_text() == "original input"


def test_explicit_local_source_keeps_existing_path_contract(tmp_path, monkeypatch):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "permanent.txt"
    source.write_text("permanent input")
    value = FileStack.from_local_file(source, in_memory=False, secure_source=True)
    requested = tmp_path / "unused"
    assert value.get_raw(Resource(value="local"), requested) == source
    assert not requested.exists()
    assert getattr(value, "_staging_directory", None) is None


@pytest.mark.parametrize("constructor", ["local", "string"])
def test_failed_publication_keeps_snapshot_copy_and_hash_unchanged(tmp_path, monkeypatch, constructor):
    configure_context(tmp_path, monkeypatch)
    source = tmp_path / "input.txt"
    source.write_text("original input")
    value = (FileStack.from_string("original input", source.name) if constructor == "string"
             else FileStack.from_local_file(source))
    original_hash = value.hash

    class Unavailable:
        object_api_prefix = "/runner/objects"

        def publish(self, file_stack, path):
            raise FileTransferError("Object API returned HTTP 503")

    with pytest.raises(FileTransferError, match="503"):
        value.ensure_uploaded(client=Unavailable())
    target = value.get(tmp_path / "scratch")
    assert target == tmp_path / "scratch" / source.name
    target.write_text("application modified its input")
    assert value.get(tmp_path / "second").read_text() == "original input"
    assert value.hash == original_hash


@pytest.mark.parametrize("payload", [{"content": b"x"}, {"in_memory": True}])
def test_manual_embedded_bytes_are_rejected(payload):
    with pytest.raises(ValueError, match="S3"):
        FileStack(name="unsafe", **payload)


def test_expired_download_url_is_refreshed(tmp_path, monkeypatch):
    import simstack.util.object_transfer as transfers
    client = FileTransferClient(server_url="https://api.test", runner_token="private")
    requested = []
    def metadata(*args):
        requested.append(args)
        return {"download_url": "expired" if len(requested) == 1 else "fresh"}
    monkeypatch.setattr(client, "_json_request", metadata)
    def download(value, *args):
        if value["download_url"] == "expired":
            raise FileTransferError("Object download returned HTTP 403")
        return "downloaded"
    monkeypatch.setattr(transfers, "download_object", download)
    assert client.download_file("transfer", tmp_path / "out") == "downloaded"
    assert len(requested) == 2


def test_expired_upload_url_is_refreshed(tmp_path, monkeypatch):
    import simstack.util.object_transfer as transfers
    path = tmp_path / "source"
    path.write_bytes(b"data")
    client = ObjectFileClient(server_url="https://api.test", runner_token="private")
    prepared = []
    def request(method, endpoint, payload, **kwargs):
        if endpoint.endswith("/prepare"):
            prepared.append(endpoint)
            return {"upload_id": "id", "upload_url": "expired" if len(prepared) == 1 else "fresh", "upload_headers": {}}
        return {"locations": [{"location_type": "s3", "object_key": "key"}]}
    monkeypatch.setattr(client, "_json_request", request)
    def upload(url, *args):
        if url == "expired":
            raise FileTransferError("Object upload returned HTTP 403")
    monkeypatch.setattr(transfers, "upload_object", upload)
    value = FileStack(name="source", locations=[FileInstance(path="source", resource="local", created_at=datetime.now())])
    assert client.publish(value, path)["object_key"] == "key"
    assert len(prepared) == 2


def test_string_constructor_get_and_pickle_work_without_initialized_context(tmp_path, monkeypatch):
    import cloudpickle
    monkeypatch.setattr("simstack.core.context.context", SimpleNamespace())
    monkeypatch.setattr(ObjectFileClient, "from_context",
        lambda **kwargs: pytest.fail("Pure constructor attempted a server request"))
    value = FileStack.from_string("import-time default", "default.txt")
    assert value.content is None and value.in_memory is False
    assert value.get(tmp_path / "first").read_text() == "import-time default"
    restored = cloudpickle.loads(cloudpickle.dumps(value))
    assert restored.get(tmp_path / "second").read_text() == "import-time default"
    assert b"import-time default" not in json.dumps(value.model_dump_doc()).encode()


def test_multipart_streams_ranges_and_retries_only_failed_part(tmp_path, monkeypatch):
    import simstack.util.object_transfer as transfers
    path = tmp_path / "source"
    path.write_bytes(b"abcdefghijk")
    client = ObjectFileClient(server_url="https://api.test", runner_token="private")
    requests = []
    def request(method, endpoint, payload):
        requests.append(payload)
        return {"upload_url": str(payload["part_number"]), "upload_headers": {}}
    monkeypatch.setattr(client, "_json_request", request)
    uploads = []
    def upload(url, source, headers, timeout, offset, length):
        uploads.append((int(url), offset, length, source.read_bytes()[offset:offset + length]))
        if url == "1" and sum(number == 1 for number, *_ in uploads) == 1:
            raise FileTransferError("Object upload returned HTTP 503")
    monkeypatch.setattr(transfers, "upload_object", upload)
    digest = client._publish_parts({"upload_id": "u", "multipart": {"part_size": 8, "part_count": 2}}, path)
    assert sorted(part["part_number"] for part in requests) == [1, 1, 2]
    assert sorted(uploads) == [(1, 0, 8, b"abcdefgh"), (1, 0, 8, b"abcdefgh"), (2, 8, 3, b"ijk")]
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()


def test_mutated_multipart_source_is_not_published(tmp_path, monkeypatch):
    path = tmp_path / "source"; path.write_bytes(b"original")
    client = ObjectFileClient(server_url="https://api.test", runner_token="private")
    calls = []
    def request(method, endpoint, payload):
        calls.append(endpoint)
        return {"upload_id": "u", "multipart": {"part_size": 8, "part_count": 1}}
    monkeypatch.setattr(client, "_json_request", request)
    monkeypatch.setattr(client, "_publish_parts", lambda *args: hashlib.sha256(b"changed").hexdigest())
    value = FileStack(name="source", locations=[FileInstance(path=str(path), resource="local", created_at=datetime.now())])
    with pytest.raises(FileTransferError, match="Source changed"):
        client.publish(value, path)
    assert all(not endpoint.endswith("/complete") for endpoint in calls)


@pytest.mark.parametrize("copy_source", [False, True])
def test_concurrent_publication_consumes_staging_or_copy_only_once(tmp_path, monkeypatch, copy_source):
    from concurrent.futures import ThreadPoolExecutor
    import time

    configure_context(tmp_path, monkeypatch)
    value = FileStack.from_string("shared input", "input.txt")
    if copy_source:
        object.__setattr__(value, "_copy_source_file_id", "source-id")
    calls = []

    class Client:
        object_api_prefix = "/runner/objects"

        def publish(self, file_stack, path):
            calls.append("upload")
            time.sleep(0.03)
            assert path.read_bytes() == b"shared input"
            return self.location()

        def copy_file(self, file_stack, source):
            calls.append(source)
            time.sleep(0.03)
            return self.location()

        def location(self):
            return FileInstance(path="key", resource="__s3__", created_at=datetime.now(),
                location_type="s3", bucket="files", object_key="key").model_dump()

    barrier = threading.Barrier(2)
    def publish():
        barrier.wait()
        value.ensure_uploaded(client=Client())
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: publish(), range(2)))
    assert calls == (["source-id"] if copy_source else ["upload"])
    assert len([item for item in value.locations if item.location_type == "s3"]) == 1

def test_multipart_overlaps_transfers_with_bounded_concurrency(tmp_path, monkeypatch):
    import time
    from simstack.util import object_transfer
    path = tmp_path / "source"
    path.write_bytes(bytes(range(20)))
    client = ObjectFileClient(server_url="https://api.test", runner_token="test")
    monkeypatch.setattr(client, "_json_request", lambda *args: {"upload_url": "part", "upload_headers": {}})
    active = peak = 0
    guard = threading.Lock()
    def transfer(*args, **kwargs):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(active, peak)
        time.sleep(0.015)
        with guard:
            active -= 1
    monkeypatch.setattr(object_transfer, "upload_object", transfer)
    digest = client._publish_parts({"upload_id": "u", "multipart": {"part_size": 2, "part_count": 10}}, path)
    assert digest == hashlib.sha256(path.read_bytes()).hexdigest()
    assert 1 < peak <= 4


@pytest.mark.asyncio
async def test_scientific_publication_overlaps_independent_files(monkeypatch):
    import time
    from simstack.server_api.scientific_values import ScientificValuesAPI
    api = ScientificValuesAPI(SimpleNamespace())
    guard = threading.Lock()
    active = peak = 0
    def upload(self, *, client):
        nonlocal active, peak
        with guard:
            active += 1
            peak = max(active, peak)
        time.sleep(0.015)
        with guard:
            active -= 1
    monkeypatch.setattr(ObjectFileClient, "for_api", lambda *_: None)
    monkeypatch.setattr(FileStack, "ensure_uploaded", upload)
    files = [FileStack(name=f"file-{i}") for i in range(12)]
    assert await api._prepare_values(files) == files
    assert 1 < peak <= 4
