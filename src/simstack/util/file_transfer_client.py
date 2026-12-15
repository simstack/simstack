from __future__ import annotations

import http.client
import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, cast
from urllib.parse import urlparse


class FileTransferError(RuntimeError):
    """Raised when the SimStack file transfer API cannot satisfy a request."""


@dataclass
class DownloadResult:
    path: Path
    size_bytes: int
    checksum_sha256: str


class FileTransferClient:
    """Coordinate resource transfers; file bytes travel directly to object storage."""

    def __init__(
        self,
        *,
        server_url: str,
        runner_token: str,
        timeout_seconds: int = 60,
        rotate_credentials: bool = True,
        account_id: str | None = None,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self._runner_token = runner_token
        self.timeout_seconds = timeout_seconds
        self.rotate_credentials = rotate_credentials
        self.account_id = account_id
        parsed = urlparse(self.server_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(f"Invalid SIMSTACK_SERVER_URL: {server_url!r}")
        self._parsed = parsed

    @classmethod
    def from_context(cls, *, required: bool = True) -> "FileTransferClient | None":
        """
        Build a client from environment variables or context config attributes.

        Environment variables are preferred because runner tokens are machine
        credentials and should not be stored in FileStack/FileInstance objects.
        """
        try:
            from simstack.core.context import context

            config = getattr(context, "config", None)
        except Exception:
            config = None

        server_url = (
            os.environ.get("SIMSTACK_SERVER_URL")
            or getattr(config, "server_url", None)
        )
        runner_token = (
            os.environ.get("SIMSTACK_RUNNER_TOKEN")
            or os.environ.get("SIMSTACK_SERVER_TOKEN")
            or getattr(config, "server_token", None)
        )
        timeout_seconds = int(
            os.environ.get("SIMSTACK_FILE_TRANSFER_REQUEST_TIMEOUT_SECONDS", "60")
        )

        if not server_url or not runner_token:
            if required:
                raise FileTransferError(
                    "Remote FileStack transfer requires SIMSTACK_SERVER_URL and "
                    "SIMSTACK_RUNNER_TOKEN in the runner environment."
                )
            return None

        return cls(
            server_url=str(server_url),
            runner_token=str(runner_token),
            timeout_seconds=timeout_seconds,
            account_id=os.environ.get("SIMSTACK_EXECUTION_ACCOUNT_ID") or getattr(config, "account_id", None),
        )

    def create_transfer(
        self,
        *,
        file_stack_id: str,
        source_object_key: str,
        target_resource_name: str,
    ) -> Dict[str, Any]:
        """Request access to the exact published snapshot on this Runner."""
        if not source_object_key:
            raise FileTransferError("Runner downloads require an S3 object key")
        return self._json_request(
            "POST",
            "/api/file-transfers",
            {
                "file_stack_id": file_stack_id,
                "source_object_key": source_object_key,
                "target_resource_name": target_resource_name,
            },
        )

    def fail_transfer(
        self, transfer_id: str, *, error_message: str, error_code: str | None = None
    ) -> Dict[str, Any]:
        return self._json_request(
            "POST",
            f"/api/file-transfers/{transfer_id}/fail",
            {"error_message": error_message, "error_code": error_code},
        )

    def download_file(self, transfer_id: str, target_path: Path) -> DownloadResult:
        from simstack.util.object_transfer import download_object

        for attempt in range(2):
            metadata = self._json_request("GET", f"/api/file-transfers/{transfer_id}/download-url")
            try:
                return download_object(metadata, target_path, self.timeout_seconds)
            except FileTransferError as exc:
                if attempt or "HTTP 403" not in str(exc):
                    raise
        raise FileTransferError("Object download URL could not be refreshed")

    def complete_transfer(
        self,
        *,
        transfer_id: str,
        target_resource_name: str,
        target_path: str,
        size_bytes: int,
        checksum_sha256: str,
    ) -> Dict[str, Any]:
        return self._json_request(
            "POST",
            f"/api/file-transfers/{transfer_id}/complete",
            {
                "target_resource_name": target_resource_name,
                "target_path": target_path,
                "size_bytes": size_bytes,
                "checksum_sha256": checksum_sha256,
            },
        )

    def _json_request(
        self, method: str, path: str, payload: Dict[str, Any] | None = None, *, timeout_seconds: int | None = None
    ) -> Dict[str, Any]:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = self._auth_headers()
        if body is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(2):
            conn = self._connection() if timeout_seconds is None else self._connection(timeout_seconds)
            try:
                conn.request(method, self._path(path), body=body, headers=headers)
                response = conn.getresponse()
                if response.status == 401 and not attempt and self.rotate_credentials:
                    from simstack.runner_runtime.runner_credentials import refreshed_token
                    replacement = refreshed_token(self.server_url, headers["Authorization"][7:])
                    if replacement is not None:
                        response.read()
                        headers["Authorization"] = "Bearer " + replacement
                        continue
                return self._parse_response(response)
            finally:
                conn.close()

    def _connection(self, timeout_seconds: int | None = None) -> http.client.HTTPConnection:
        connection_cls = (
            http.client.HTTPSConnection
            if self._parsed.scheme == "https"
            else http.client.HTTPConnection
        )
        return connection_cls(self._parsed.netloc, timeout=self.timeout_seconds if timeout_seconds is None else timeout_seconds)

    def _path(self, path: str) -> str:
        base_path = self._parsed.path.rstrip("/")
        if path.startswith("http://") or path.startswith("https://"):
            parsed = urlparse(path)
            return parsed.path + (f"?{parsed.query}" if parsed.query else "")
        if not path.startswith("/"):
            path = f"/{path}"
        return f"{base_path}{path}" if base_path else path

    @property
    def runner_token(self):
        if not self.rotate_credentials:
            return self._runner_token
        from simstack.runner_runtime.runner_credentials import current_token
        return current_token(self.server_url, self._runner_token)

    def _auth_headers(self) -> Dict[str, str]:
        headers = {"Authorization": f"Bearer {self.runner_token}"}
        if self.account_id is not None:
            headers["X-SimStack-Account"] = self.account_id
        return headers

    def _parse_response(self, response: http.client.HTTPResponse) -> Dict[str, Any]:
        if response.status >= 400:
            self._raise_response(response)
        payload = response.read()
        if not payload:
            return {}
        content_type = response.getheader("Content-Type") or ""
        if "application/json" not in content_type:
            return {"raw": payload.decode("utf-8", errors="replace")}
        parsed = json.loads(payload.decode("utf-8"))
        return cast(Dict[str, Any], parsed)

    def _raise_response(self, response: http.client.HTTPResponse) -> None:
        payload = response.read()
        detail = (
            payload.decode("utf-8", errors="replace") if payload else response.reason
        )
        raise FileTransferError(
            f"File transfer API returned HTTP {response.status}: {detail}"
        )


def path_for_file_instance(path: Path, workdir: Path) -> str:
    resolved_path = Path(path).resolve()
    resolved_workdir = Path(workdir).resolve()
    try:
        return str(resolved_path.relative_to(resolved_workdir))
    except ValueError:
        return str(resolved_path)


def resolve_instance_path(raw_path: str, workdir: Path) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    return Path(workdir) / path


def resource_name(value: Any) -> str:
    raw = getattr(value, "__dict__", {}).get("value")
    if raw is not None:
        return str(raw)
    return str(value)


def _configured_runner_token() -> str | None:
    token = os.environ.get("SIMSTACK_RUNNER_TOKEN")
    if token:
        return token
    try:
        from simstack.core.context import context

        config = getattr(context, "config", None)
    except Exception:
        return None
    return cast(
        str | None,
        getattr(config, "server_token", None)
        or getattr(config, "simstack_runner_token", None),
    )


def _resource_from_runner_token(token: str | None) -> str | None:
    if not token:
        return None
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload = parts[1]
    payload += "=" * (-len(payload) % 4)
    try:
        decoded = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
    except Exception:
        return None
    resource = decoded.get("res")
    return str(resource) if resource else None


def transfer_resource_name(value: Any) -> str:
    """
    Return the concrete resource name used by file transfer endpoints.

    SimStack uses the symbolic resource "self" for nodes that run on the
    current resource. The server transfer API cannot authorize "self" because
    runner tokens are scoped to concrete resources such as "local" or
    "int-nano". When possible, resolve "self" through the configured runner
    token resource before sending transfer requests or storing file instances.
    """
    name = resource_name(value)
    if name != "self":
        return name

    token_resource = _resource_from_runner_token(_configured_runner_token())
    if token_resource:
        return token_resource
    # TODO: Artem we get here only when resource is self and no runner token is configured. We should probably raise an error here.
    return name
