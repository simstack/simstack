from __future__ import annotations

import logging
import builtins
import os
import threading
import weakref
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union, Dict, Any

from simstack.models.document import Model, Field, ObjectId, Reference
from simstack.models.document.schema import scientific_field_names
from pydantic import AliasChoices, AliasPath, model_validator

from simstack.models import simstack_model
from simstack.models.file_instance import FileInstance
from simstack.models.parameters import Resource
from simstack.util.file_transfer_client import (
    FileTransferClient,
    FileTransferTimeout,
    first_available_remote_location,
    path_for_file_instance,
    transfer_resource_name,
)
from simstack.util.file_hashing import hash_file

logger = logging.getLogger(__name__)
_upload_locks = weakref.WeakValueDictionary()
_upload_locks_guard = threading.Lock()

# MongoDB has a 16MB document size limit
MONGODB_MAX_DOCUMENT_SIZE = 16 * 1024 * 1024  # 16 MB in bytes

# TODO: its a mystery to me why we should have files with no name or unknown size, both values are actually used in __str__

@simstack_model
class FileStack(Model):
    model_config = {"json_schema_extra": {"x-simstack-file": True}}

    @classmethod
    def __get_pydantic_json_schema__(cls, core_schema, handler):
        # Storage policy is inherited even when a workflow customizes its schema.
        schema = super().__get_pydantic_json_schema__(core_schema, handler)
        schema["x-simstack-file"] = True
        def field_paths(name):
            field = cls.model_fields[name]
            paths = [[name]]
            def add(alias):
                if isinstance(alias, AliasChoices):
                    for choice in alias.choices:
                        add(choice)
                elif isinstance(alias, AliasPath):
                    paths.append(alias.path)
                elif isinstance(alias, str):
                    paths.append([alias])
            for alias in (field.alias, field.validation_alias, field.serialization_alias):
                add(alias)
            return list(dict.fromkeys(tuple(path) for path in paths))
        schema["x-simstack-file-fields"] = {
            name: field_paths(name) for name in ("content", "in_memory")
        }
        wire_names = scientific_field_names(cls)
        schema["x-simstack-file-storage-fields"] = {
            name: wire_names[name]
            for name in ("id", "name", "size", "is_hashable", "hash", "in_memory", "content", "locations")
        }
        return schema

    name: Optional[builtins.str] = Field(description="Name of the file", default=None)
    size: Optional[int] = Field(description="Size of the file in bytes", default=None)
    is_hashable: bool = Field(
        default=False, description="Whether the file stack is hashable"
    )
    hash: Optional[builtins.str] = Field(
        default=None, description="Hash of the file stack content"
    )
    in_memory: bool = Field(
        default=False, description="Whether the file stack is in memory"
    )
    content: Optional[bytes] = Field(
        description="Compressed file content", default=None
    )

    locations: List[FileInstance] = Field(
        default_factory=list, description="List of file locations"
    )

    @model_validator(mode="after")
    def require_external_file_content(self):
        if self.content is not None or self.in_memory:
            raise ValueError("FileStack bytes must be stored in S3; use from_string or from_local_file")
        return self

    def __str__(self) -> str:
        return f"FileStack(name={self.name}, size={self.size}, is_hashable={self.is_hashable}, in_memory={self.in_memory}, locations={self.locations})"

    def __repr__(self) -> str:
        return f"FileStack(name={self.name}, size={self.size}, is_hashable={self.is_hashable}, in_memory={self.in_memory}, locations={self.locations})"

    async def custom_model_dump(self, **kwargs: Any) -> Dict[str, Any]:
        dumped_data: Dict[str, Any] = self.model_dump()
        del dumped_data["content"]  # Exclude content from the dumped data
        return dumped_data

    @classmethod
    def ui_base_schema(cls, **kwargs: Any) -> Dict[str, Any]:
        # TODO get the model programatically
        return {
            "ui:field": "FileField",
            "ui:options": {
                "model": "simstack.models.files.FileStack",
            },
        }

    @classmethod
    def from_string(cls, data_string: str, file_name: str) -> FileStack:
        import tempfile

        # A pure constructor: import-time/default values need no initialized
        # context or credentials. File bytes are staged on disk until saved.
        try:
            from simstack.core.context import context
            parent = Path(context.config.workdir) / "file-staging"
            parent.mkdir(parents=True, exist_ok=True)
        except (RuntimeError, AttributeError):
            parent = None
        directory = tempfile.mkdtemp(prefix="simstack-file-", dir=parent)
        import atexit
        import shutil
        atexit.register(shutil.rmtree, directory, ignore_errors=True)
        path = Path(directory) / (Path(file_name).name or "file")
        path.write_text(data_string, encoding="utf-8")
        value = cls.from_local_file(path, is_hashable=True, in_memory=False, secure_source=True)
        value.name = file_name
        object.__setattr__(value, "_staging_directory", directory)
        value.locations[0].path = str(path.resolve())
        value.locations[0].resource = Resource(value="__pending__")
        return value

    @classmethod
    def from_local_file(
        cls,
        path: Union[Path, str],
        is_hashable: bool = True,
        in_memory: bool = True,
        secure_source: bool = False,
        task_id: str = "",
    ) -> FileStack:
        """
        Creates a FileStack object from a local file path.

        :param task_id: task_id of the task that created the file stack, used for logging and tracking
        :type task_id: str
        :param secure_source: specifies if the source is secure (already in a directory generated within Simstack II)
        :type secure_source: bool
        :param path: The path to the local file. Can be provided as a string or Path object.
        :type path: Union[Path, str]
        :param is_hashable: A flag indicating whether the file hash needs to be calculated.
        :type is_hashable: bool
        :param in_memory: Capture a local snapshot until publication; persistent bytes are stored in S3.
        :type in_memory: bool

        :return: A FileStack object containing FileInstances for the file.
        :rtype: FileStack
        """
        from simstack.core.task_id import get_task_id

        # TODO make a second version where a unique directory is already there
        source_path = path if isinstance(path, Path) else Path(path)
        active_task_id = task_id or get_task_id()
        task_prefix = f"task_id: {active_task_id} " if active_task_id else ""

        try:
            if not source_path.exists():
                raise FileNotFoundError(f"Source file not found: {source_path}")
            if not source_path.is_file():
                raise ValueError(f"Source file is not a file: {path}")
            if not os.access(source_path, os.R_OK):
                raise ValueError(f"No read permission for file: {path}")
        except (OSError, ValueError) as exc:
            logger.error("%sFailed to read %s: %s", task_prefix, source_path, exc)
            raise

        try:
            from simstack.core.context import context
            config = context.config
        except (RuntimeError, AttributeError):
            config = None
        workdir = getattr(config, "workdir", None)
        staging_directory = None
        if in_memory:
            import atexit
            import shutil
            import tempfile

            parent = Path(workdir) / "file-staging" if workdir is not None else None
            try:
                if parent is not None:
                    parent.mkdir(parents=True, exist_ok=True)
                staging_directory = tempfile.mkdtemp(prefix="simstack-file-", dir=parent)
                snapshot = Path(staging_directory) / source_path.name
                shutil.copyfile(source_path, snapshot)
            except OSError as exc:
                if staging_directory is not None:
                    shutil.rmtree(staging_directory, ignore_errors=True)
                logger.error("%sFailed to copy %s into staging: %s", task_prefix, source_path, exc)
                raise
            atexit.register(shutil.rmtree, staging_directory, ignore_errors=True)
            logger.debug("%sStaged %s as %s", task_prefix, source_path, snapshot)
            source_path = snapshot

        use_local_instance = staging_directory is None and workdir is not None
        try:
            size_bytes = source_path.stat().st_size
            checksum = hash_file(source_path) if is_hashable or not use_local_instance else None
        except OSError as exc:
            logger.error("%sFailed to read %s: %s", task_prefix, source_path, exc)
            raise

        file_stack = cls(
            name=source_path.name,
            in_memory=False,
            content=None,
            is_hashable=is_hashable,
            size=size_bytes,
            hash=checksum if is_hashable else None,
        )
        if staging_directory is not None:
            object.__setattr__(file_stack, "_staging_directory", staging_directory)
        if use_local_instance:
            location = FileInstance.from_local_file(
                path=source_path, file_stack_id=file_stack.id,
                make_copy=not secure_source, tasks_id=task_id)
        else:
            location = FileInstance(
                path=str(source_path.resolve()), resource="__pending__",
                created_at=datetime.now(), size_bytes=file_stack.size,
                checksum_sha256=checksum)
        file_stack.locations.append(location)
        return file_stack

    def _publication_lock(self):
        """Serialize operations that consume or copy disposable staged bytes."""
        with _upload_locks_guard:
            return _upload_locks.setdefault(id(self), threading.RLock())

    def ensure_uploaded(self, *, client=None):
        """Publish staged bytes before persistence; constructors remain local."""
        with self._publication_lock():
            return self._ensure_uploaded(client=client)

    def _ensure_uploaded(self, *, client=None):
        copy_source = getattr(self, "_copy_source_file_id", None)
        if copy_source is not None:
            from simstack.util.object_transfer import ObjectFileClient
            if client is None:
                client = ObjectFileClient.from_context()
            uploaded = client.copy_file(self, copy_source)
            self.locations = [FileInstance.model_validate(uploaded)]
            object.__delattr__(self, "_copy_source_file_id")
            return
        if any(location.location_type == "s3" and location.status == "available"
               for location in self.locations):
            return
        from simstack.core.context import context
        from simstack.util.object_transfer import ObjectFileClient
        if client is None:
            client = ObjectFileClient.from_context()
        runner_upload = client.object_api_prefix == "/runner/objects"
        resource = Resource(value=transfer_resource_name(context.config.resource)) if runner_upload else None
        for location in self.locations:
            if location.location_type != "local_path":
                continue
            path = Path(location.path)
            if not path.is_absolute():
                path = Path(context.config.workdir) / path
            if not path.is_file():
                continue
            # API metadata + direct S3 transfer; no content enters a DB write.
            uploaded = client.publish(self, path)
            if runner_upload and transfer_resource_name(location.resource) == "__pending__":
                location.resource = resource
            self.locations.append(FileInstance.model_validate(uploaded))
            if not runner_upload:
                self.locations = [value for value in self.locations if value.location_type == "s3"]
            staged = getattr(self, "_staging_directory", None)
            if staged:
                import shutil
                shutil.rmtree(staged, ignore_errors=True)
                self.locations = [value for value in self.locations if value.location_type == "s3"]
                object.__setattr__(self, "_staging_directory", None)
            return
        raise FileNotFoundError(f"No local source exists to publish FileStack {self.id}")

    def complex_hash(self) -> str:
        if self.is_hashable:
            if self.hash:
                return self.hash
            else:
                raise ValueError("FileStack is hashable but hash is not set.")
            # elif self.in_memory and self.content:
            #    # If the content is in memory, hash the compressed content
            #    return complex_hash_function(zlib.decompress(self.content))
            # else:
            #    temp_dir = Path(tempfile.mkdtemp())
            #    local_file = self.get(None, local_dir=temp_dir)
            #    return complex_hash_function(local_file.read_bytes())
        else:
            logger.warning(
                f"FileStack {self.id} is not hashable, returning unique hash."
            )
            return str(ObjectId())

    def append(self, file_instance: FileInstance) -> None:
        """
        Appends a FileInstance to the file stack.

        :param file_instance: The FileInstance to append.
        :type file_instance: FileInstance
        """
        self.locations.append(file_instance)

    def get(self, local_dir: Path | None = None) -> Path:
        """
        Copies the file stack to a local directory. This is the version to be used in applications

        :param local_dir: The local directory to copy the file stack to.
        :type local_dir: Path
        """
        pending = any(transfer_resource_name(value.resource) == "__pending__"
            for value in self.locations)
        if pending:
            return self.get_raw(Resource(value="__pending__"), local_dir)
        from simstack.core.context import context
        return self.get_raw(context.config.resource, local_dir)

    def get_raw(self, local_resource: Resource, local_dir: Path | None = None, *,
                copy_local_source: bool = False) -> Path:
        """
        Copies the file stack to a local directory, assumes no context.

        :param local_resource: the local resource to copy the file stack to. Defaults to the current resource.
        :param local_dir: The local directory to copy the file stack to.
        :type local_dir: Path
        :param copy_local_source: Also stage an unpublished local source in the requested directory.
        """

        # select the best instance
        # first search for an instance with "in_memory" set to True

        explicit_destination = local_dir is not None
        if local_dir is None:
            local_dir = Path.cwd()

        with self._publication_lock():
            pending = next((value for value in self.locations
                if transfer_resource_name(value.resource) == "__pending__"
                and Path(value.path).is_file()), None)
            if pending is not None:
                local_dir.mkdir(parents=True, exist_ok=True)
                target = local_dir / (Path(self.name).name if self.name else Path(pending.path).name)
                if target.exists():
                    raise FileExistsError(f"File {target} already exists.")
                import shutil
                shutil.copyfile(pending.path, target)
                return target

        from simstack.core.context import context
        requests = getattr(self, "_object_requests", None)
        if requests is None:
            try:
                requests = context.server.requests
            except RuntimeError:
                requests = None
        if requests is not None and requests.authorization in {"user", "local"}:
            from simstack.util.object_transfer import ObjectFileClient
            target = local_dir / (Path(self.name).name if self.name else str(self.id))
            snapshot = next((value for value in self.locations
                if value.location_type == "s3" and value.status == "available"), None)
            return ObjectFileClient.for_api(requests).materialize_user_file(
                getattr(self, "_copy_source_file_id", self.id), target,
                object_key=snapshot.object_key if snapshot else None)

        local_resource_name = transfer_resource_name(local_resource)
        local_transfer_resource = Resource(value=local_resource_name)
        snapshot = next((value for value in self.locations
            if value.location_type == "s3" and value.status == "available"), None)

        # If in-memory instance not found or decompression failed, try finding instance on same resource
        for instance in self.locations:
            if (instance.location_type != "local_path"
                    or transfer_resource_name(instance.resource) != local_resource_name
                    or instance.status != "available"):
                continue
            from simstack.core.context import context
            path = Path(instance.path)
            if not path.is_absolute():
                path = Path(context.config.workdir) / path
            if path.is_file():
                if instance.is_cached:
                    from simstack.runner_runtime.file_cache import pin_cached_file
                    if not pin_cached_file(path, workdir=context.config.workdir):
                        continue
                if snapshot is None and not instance.is_cached and not copy_local_source:
                    # Explicit local sources retain their original path until
                    # publication turns them into immutable snapshots.
                    instance.last_accessed_at = datetime.now()
                    return path
                # A materialized working file may have been edited by science.
                # Only reuse bytes belonging to the published snapshot, and
                # honor staging's requested destination even on a cache hit.
                checksum = ((snapshot.checksum_sha256 or self.hash) if snapshot
                            else instance.checksum_sha256)
                if snapshot is not None and not checksum:
                    continue
                target = local_dir / (Path(self.name).name if self.name else path.name)
                if not explicit_destination or target.resolve() == path.resolve():
                    if checksum and hash_file(path) != checksum:
                        continue
                else:
                    import shutil
                    from simstack.util.object_transfer import existing_snapshot_file
                    local_dir.mkdir(parents=True, exist_ok=True)
                    size = snapshot.size_bytes if snapshot else instance.size_bytes
                    if checksum and existing_snapshot_file(target, size, checksum):
                        instance.last_accessed_at = datetime.now()
                        return target
                    with path.open("rb") as source:
                        destination = target.open("xb")
                        try:
                            with destination:
                                shutil.copyfileobj(source, destination)
                        except OSError:
                            target.unlink(missing_ok=True)
                            raise
                    if checksum and hash_file(target) != checksum:
                        target.unlink()
                        continue
                    path = target
                instance.last_accessed_at = datetime.now()
                return path

        remote_instance = next((location for location in self.locations
            if location.location_type == "s3" and location.status == "available"), None)
        if remote_instance is None:
            remote_instance = first_available_remote_location(self.locations, local_transfer_resource)
        if remote_instance is None:
            logger.error("No suitable file instance found for copying.")
            raise ValueError(
                f"FileStack {self.id} {self.name} is unavailable: no accessible file instance for resource {local_transfer_resource}."
            )

        local_dir.mkdir(parents=True, exist_ok=True)
        return self._get_via_server_transfer(
            remote_instance, local_transfer_resource, local_dir
        )

    def _get_via_server_transfer(
        self,
        remote_instance: FileInstance,
        local_resource: Resource,
        local_dir: Path,
    ) -> Path:
        from simstack.core.context import context

        client = FileTransferClient.from_context(required=True)
        assert client is not None

        transfer = client.create_transfer(
            file_stack_id=str(getattr(self, "_copy_source_file_id", self.id)),
            source_file_instance_id=getattr(remote_instance, "id", None),
            source_resource_name=transfer_resource_name(remote_instance.resource),
            target_resource_name=transfer_resource_name(local_resource),
            **({"source_object_key": remote_instance.object_key}
               if remote_instance.location_type == "s3" else {}),
        )
        transfer_id = str(transfer["transfer_id"])
        logger.info(
            "Created FileStack transfer %s for file_stack=%s from resource=%s to resource=%s",
            transfer_id,
            self.id,
            transfer_resource_name(remote_instance.resource),
            transfer_resource_name(local_resource),
        )

        try:
            client.wait_until_uploaded(transfer_id)
        except FileTransferTimeout as exc:
            try:
                client.fail_transfer(
                    transfer_id,
                    error_message=str(exc),
                    error_code="SOURCE_RUNNER_UNAVAILABLE",
                )
            except Exception:
                logger.warning(
                    "Failed to report failed FileStack transfer %s", transfer_id
                )
            raise
        target_path = local_dir / (self.name or Path(str(remote_instance.path)).name)
        if target_path.is_symlink():
            raise FileExistsError(f"File {target_path} already exists.")
        from simstack.runner_runtime.file_cache import pin_cached_file
        if not pin_cached_file(target_path, workdir=context.config.workdir, allow_missing=True):
            raise FileNotFoundError(f"Could not reserve cache path {target_path}")
        try:
            downloaded = client.download_file(transfer_id, target_path)
        except Exception as exc:
            try:
                client.fail_transfer(transfer_id, error_message=str(exc), error_code="TARGET_DOWNLOAD_FAILED")
            except Exception:
                logger.warning("Failed to report download failure for transfer %s", transfer_id)
            raise
        instance_path = path_for_file_instance(downloaded.path, context.config.workdir)
        completed = client.complete_transfer(
            transfer_id=transfer_id,
            target_resource_name=transfer_resource_name(local_resource),
            target_path=instance_path,
            size_bytes=downloaded.size_bytes,
            checksum_sha256=downloaded.checksum_sha256,
        )

        file_instance_id = completed.get("file_instance_id")
        existing = next(
            (
                location
                for location in self.locations
                if getattr(location, "id", None) == file_instance_id
            ),
            None,
        )
        if existing is None:
            self.locations.append(
                FileInstance(
                    id=str(file_instance_id) if file_instance_id else None,
                    path=instance_path,
                    resource=local_resource,
                    created_at=datetime.now(),
                    size_bytes=downloaded.size_bytes,
                    checksum_sha256=downloaded.checksum_sha256,
                    location_type="local_path",
                    is_cached=True,
                    status="available",
                )
            )

        return downloaded.path

    def str(self) -> str:
        return f"FileStack(name={self.name}, size={self.size}, is_hashable={self.is_hashable}, in_memory={self.in_memory}, locations={self.locations})"


class FileGetterArgs(Model):
    file_stack: FileStack = Reference()
    local_resource: Resource
    local_dir: Path


async def main() -> None:
    from simstack.core.context import context

    await context.initialize()

    # write a file test.txt
    with open("test.txt", "w") as f:
        f.write("Hello World")
    file_stack = FileStack.from_local_file("test.txt", is_hashable=True, in_memory=True)
    print(file_stack)
    await context.server.values.publish_value(file_stack)
    local_dir = Path(context.config.workdir) / "samira" / str(file_stack.id)
    retrieved = file_stack.get(local_dir=local_dir)
    print("Retrieved file path:", retrieved)


if __name__ == "__main__":
    import asyncio

    logging.basicConfig(level=logging.DEBUG)
    asyncio.run(main())
