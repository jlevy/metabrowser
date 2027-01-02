"""Separate loopback admin control listener and ``0600`` instance descriptor.

Each trusted local ``metab serve`` process binds an isolated ``127.0.0.1:0``
control HTTP/1.1 listener authenticated by a random 256-bit bearer token stored
exclusively in an owner-only ``0600`` JSON descriptor inside ``0700``
``state_directory()/run/server-<instance_id>.json``.

Separating the control port and bearer token from the browser-facing origin
keeps out-of-DOM admin mutations (``metab backends attach``, ``detach``, and
live revocation broadcasts) unreachable from rendered content and browser scripts
without requiring Unix domain sockets.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import hmac
import json
import logging
import os
import secrets
import stat
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from metabrowser.backends.client import send_loopback_http
from metabrowser.backends.protocol import (
    BackendEndpoint,
    BackendError,
)
from metabrowser.home import state_directory
from metabrowser.plugin_loader.runtime import BackendManager

LOG = logging.getLogger(__name__)

DESCRIPTOR_SCHEMA_VERSION: Final[int] = 1
MAX_CONTROL_BODY_BYTES: Final[int] = 256 * 1024
DEFAULT_CONTROL_TIMEOUT_S: Final[float] = 15.0

ControlHandler = Callable[[dict[str, Any]], Awaitable[tuple[int, dict[str, Any]]]]


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_directory(state_dir: Path | None = None) -> Path:
    """Return the owner-only ``run/`` directory under Metabrowser's state home."""
    base = state_dir if state_dir is not None else state_directory()
    run_dir = base / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(run_dir, 0o700)
    return run_dir


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _write_json_atomic_0600(path: Path, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, encoded)
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    os.close(fd)
    os.replace(tmp, path)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


@dataclass(frozen=True, slots=True)
class ServerDescriptor:
    """Owner-only descriptor for one running trusted ``metab serve`` instance."""

    instance_id: str
    pid: int
    root: Path
    url: str
    control_url: str
    control_token: str
    started_at: str
    descriptor_path: Path

    def public_dict(self) -> dict[str, Any]:
        """Safe summary with ``control_token`` omitted."""
        return {
            "instance_id": self.instance_id,
            "pid": self.pid,
            "root": str(self.root),
            "url": self.url,
            "control_url": self.control_url,
            "started_at": self.started_at,
        }


def _read_descriptor(path: Path) -> ServerDescriptor | None:
    try:
        st = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    if os.name == "posix" and (st.st_mode & 0o077):
        LOG.warning("ignoring server descriptor with unsafe permissions: %s", path)
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or raw.get("schema_version") != DESCRIPTOR_SCHEMA_VERSION:
        return None
    try:
        instance_id = str(raw["instance_id"])
        pid = int(raw["pid"])
        root = Path(str(raw["root"])).resolve()
        url = str(raw["url"])
        control_url = str(raw["control_url"])
        control_token = str(raw["control_token"])
        started_at = str(raw.get("started_at", ""))
    except (KeyError, TypeError, ValueError):
        return None
    if not instance_id or not control_token:
        return None
    return ServerDescriptor(
        instance_id=instance_id,
        pid=pid,
        root=root,
        url=url,
        control_url=control_url,
        control_token=control_token,
        started_at=started_at,
        descriptor_path=path,
    )


def sweep_stale_descriptors(state_dir: Path | None = None) -> int:
    """Delete descriptors whose recorded PIDs are no longer alive."""
    removed = 0
    base = state_dir if state_dir is not None else state_directory()
    run_dir = base / "run"
    if not run_dir.is_dir():
        return 0
    for path in sorted(run_dir.glob("server-*.json")):
        desc = _read_descriptor(path)
        if desc is None or not _pid_is_alive(desc.pid):
            with contextlib.suppress(OSError):
                path.unlink()
                removed += 1
    return removed


def list_running_servers(
    *,
    root: Path | None = None,
    state_dir: Path | None = None,
) -> list[ServerDescriptor]:
    """List live trusted ``metab serve`` instances, pruning dead PID descriptors."""
    base = state_dir if state_dir is not None else state_directory()
    run_dir = base / "run"
    if not run_dir.is_dir():
        return []
    target_root = root.expanduser().resolve() if root is not None else None
    found: list[ServerDescriptor] = []
    for path in sorted(run_dir.glob("server-*.json")):
        desc = _read_descriptor(path)
        if desc is None or not _pid_is_alive(desc.pid):
            with contextlib.suppress(OSError):
                path.unlink()
            continue
        if target_root is not None and desc.root != target_root:
            continue
        found.append(desc)
    found.sort(key=lambda item: (str(item.root), item.instance_id))
    return found


def resolve_target_server(
    *,
    root: Path | None = None,
    instance_id: str | None = None,
    state_dir: Path | None = None,
) -> ServerDescriptor:
    """Resolve one running server unambiguously, failing clearly if zero or multiple match."""
    servers = list_running_servers(root=None if instance_id else root, state_dir=state_dir)
    if instance_id is not None:
        matches = [srv for srv in servers if srv.instance_id == instance_id]
        if not matches:
            raise LookupError(
                f"no running Metabrowser server found with instance id '{instance_id}'"
            )
        return matches[0]
    if not servers:
        scope = f" for {root.expanduser().resolve()}" if root is not None else ""
        raise LookupError(f"no running Metabrowser server found{scope}")
    if len(servers) > 1:
        listing = ", ".join(f"{srv.instance_id} (pid {srv.pid}, {srv.url})" for srv in servers)
        raise ValueError(
            f"multiple running Metabrowser servers match ({listing}); pass --instance <id>"
        )
    return servers[0]


async def send_control_request(
    descriptor: ServerDescriptor,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    timeout_s: float = DEFAULT_CONTROL_TIMEOUT_S,
) -> tuple[int, dict[str, Any]]:
    """Send one authenticated loopback HTTP/1.1 request to *descriptor*'s control listener."""
    endpoint = BackendEndpoint.from_url("control", descriptor.control_url)
    encoded = json.dumps(body, separators=(",", ":")).encode("utf-8") if body is not None else b""
    headers = {
        "Authorization": f"Bearer {descriptor.control_token}",
        "Accept": "application/json",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    response = await send_loopback_http(
        endpoint,
        method=method.upper(),
        target=path,
        headers=headers,
        body=encoded,
        timeout_s=timeout_s,
        max_response_bytes=MAX_CONTROL_BODY_BYTES,
    )
    if not response.body:
        return response.status, {}
    try:
        parsed = json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackendError("control listener returned invalid JSON") from exc
    if not isinstance(parsed, dict):
        raise BackendError("control listener returned non-object JSON")
    return response.status, parsed


class ControlServer:
    """Loopback-only authenticated HTTP/1.1 admin control server for one ``metab serve``."""

    def __init__(
        self,
        manager: BackendManager,
        *,
        root: Path,
        server_url: str,
        state_dir: Path | None = None,
        extra_post_handlers: dict[str, ControlHandler] | None = None,
    ) -> None:
        self._manager = manager
        self._root = root.expanduser().resolve()
        self._server_url = server_url
        self._state_dir = state_dir
        self._extra_post_handlers: dict[str, ControlHandler] = dict(extra_post_handlers or {})
        self._token = secrets.token_hex(32)
        self._server: asyncio.Server | None = None
        self._port: int = 0
        self._descriptor_path: Path | None = None
        self._atexit_registered = False

    @property
    def control_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def descriptor_path(self) -> Path | None:
        return self._descriptor_path

    @property
    def token(self) -> str:
        return self._token

    def register_post_handler(self, path: str, handler: ControlHandler) -> None:
        self._extra_post_handlers[path] = handler

    def _cleanup_descriptor(self) -> None:
        if self._descriptor_path is not None:
            with contextlib.suppress(OSError):
                self._descriptor_path.unlink()

    async def start(self) -> ServerDescriptor:
        sweep_stale_descriptors(self._state_dir)
        self._server = await asyncio.start_server(
            self._handle_connection,
            host="127.0.0.1",
            port=0,
        )
        sockets = self._server.sockets
        if not sockets:
            raise RuntimeError("control server failed to bind loopback port")
        self._port = int(sockets[0].getsockname()[1])

        run_dir = run_directory(self._state_dir)
        descriptor_path = run_dir / f"server-{self._manager.server_instance_id}.json"
        started_at = _utc_now_iso()
        payload = {
            "schema_version": DESCRIPTOR_SCHEMA_VERSION,
            "instance_id": self._manager.server_instance_id,
            "pid": os.getpid(),
            "root": str(self._root),
            "url": self._server_url,
            "control_url": self.control_url,
            "control_token": self._token,
            "started_at": started_at,
        }
        _write_json_atomic_0600(descriptor_path, payload)
        self._descriptor_path = descriptor_path
        if not self._atexit_registered:
            atexit.register(self._cleanup_descriptor)
            self._atexit_registered = True

        return ServerDescriptor(
            instance_id=self._manager.server_instance_id,
            pid=os.getpid(),
            root=self._root,
            url=self._server_url,
            control_url=self.control_url,
            control_token=self._token,
            started_at=started_at,
            descriptor_path=descriptor_path,
        )

    async def aclose(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            server.close()
            with contextlib.suppress(Exception):
                await server.wait_closed()
        self._cleanup_descriptor()

    async def _send_json(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        payload: dict[str, Any],
    ) -> None:
        reason = {
            200: "OK",
            400: "Bad Request",
            401: "Unauthorized",
            403: "Forbidden",
            404: "Not Found",
            405: "Method Not Allowed",
            413: "Payload Too Large",
            500: "Internal Server Error",
            502: "Bad Gateway",
        }.get(status, "Error")
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        response = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Cache-Control: no-store\r\n"
            f"X-Content-Type-Options: nosniff\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + body
        writer.write(response)
        await writer.drain()

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            peer = writer.get_extra_info("peername")
            peer_host = str(peer[0]) if isinstance(peer, tuple) and peer else ""
            if peer_host not in ("127.0.0.1", "::1"):
                await self._send_json(writer, 403, {"error": "loopback peer required"})
                return

            try:
                request_line = await asyncio.wait_for(reader.readuntil(b"\n"), timeout=5.0)
            except (asyncio.IncompleteReadError, TimeoutError, asyncio.LimitOverrunError):
                return
            parts = request_line.decode("iso-8859-1").strip().split(" ")
            if len(parts) < 2:
                await self._send_json(writer, 400, {"error": "malformed request line"})
                return
            method, target = parts[0].upper(), parts[1].split("?", 1)[0]

            headers: dict[str, str] = {}
            header_bytes = len(request_line)
            while True:
                try:
                    line = await asyncio.wait_for(reader.readuntil(b"\n"), timeout=5.0)
                except (asyncio.IncompleteReadError, TimeoutError, asyncio.LimitOverrunError):
                    return
                header_bytes += len(line)
                if header_bytes > 32 * 1024:
                    await self._send_json(writer, 413, {"error": "headers too large"})
                    return
                if line in (b"\r\n", b"\n"):
                    break
                decoded = line.decode("iso-8859-1").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            auth = headers.get("authorization", "")
            expected = f"Bearer {self._token}"
            if not hmac.compare_digest(auth, expected):
                await self._send_json(writer, 401, {"error": "missing or invalid control token"})
                return

            content_length = 0
            if "content-length" in headers:
                try:
                    content_length = int(headers["content-length"])
                except ValueError:
                    await self._send_json(writer, 400, {"error": "invalid Content-Length"})
                    return
                if content_length < 0 or content_length > MAX_CONTROL_BODY_BYTES:
                    await self._send_json(writer, 413, {"error": "control body too large"})
                    return

            raw_body = b""
            if content_length > 0:
                try:
                    raw_body = await asyncio.wait_for(
                        reader.readexactly(content_length), timeout=5.0
                    )
                except (asyncio.IncompleteReadError, TimeoutError):
                    await self._send_json(writer, 400, {"error": "truncated body"})
                    return

            body_obj: dict[str, Any] = {}
            if raw_body:
                try:
                    parsed = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    await self._send_json(
                        writer,
                        400,
                        {"error": "Control request body is not valid JSON.", "detail": str(exc)},
                    )
                    return
                if not isinstance(parsed, dict):
                    await self._send_json(writer, 400, {"error": "JSON object required"})
                    return
                body_obj = parsed

            status, response_payload = await self._dispatch(method, target, body_obj)
            await self._send_json(writer, status, response_payload)
        except Exception as exc:
            LOG.exception("control listener handler error")
            with contextlib.suppress(Exception):
                await self._send_json(
                    writer,
                    500,
                    {"error": "Control request failed unexpectedly.", "detail": str(exc)},
                )
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _dispatch(
        self,
        method: str,
        path: str,
        body: dict[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        if method == "GET" and path == "/_control/info":
            return 200, {
                "instance_id": self._manager.server_instance_id,
                "pid": os.getpid(),
                "root": str(self._root),
                "url": self._server_url,
                **self._manager.backends_payload(),
            }
        if method == "POST" and path == "/_control/attach":
            backend_id = body.get("backend_id")
            url = body.get("url")
            token = body.get("token")
            if (
                not isinstance(backend_id, str)
                or not isinstance(url, str)
                or not isinstance(token, str)
            ):
                return 400, {"error": "backend_id, url, and token strings are required"}
            try:
                endpoint: BackendEndpoint = BackendEndpoint.from_url(backend_id, url)
            except (BackendError, ValueError) as exc:
                return 400, {
                    "error": "Backend endpoint URL or identifier is invalid.",
                    "detail": str(exc),
                }
            try:
                entry = await self._manager.attach_external(
                    backend_id,
                    endpoint,
                    token=token,
                    served_root=self._root,
                )
            except (BackendError, ValueError) as exc:
                return 502, {
                    "error": "Could not attach plugin backend.",
                    "detail": str(exc),
                }
            return 200, {
                "backend": entry,
                "generation": self._manager.generation,
                "overlay_digest": self._manager.worktree_snapshot.overlay_digest,
            }
        if method == "POST" and path == "/_control/detach":
            backend_id = body.get("backend_id")
            if not isinstance(backend_id, str):
                return 400, {"error": "backend_id string is required"}
            try:
                detached = await self._manager.detach(backend_id)
            except ValueError as exc:
                return 400, {
                    "error": "Backend identifier is invalid.",
                    "detail": str(exc),
                }
            if not detached:
                return 404, {"error": f"backend '{backend_id}' is not attached"}
            return 200, {
                "detached": backend_id,
                "generation": self._manager.generation,
                "overlay_digest": self._manager.worktree_snapshot.overlay_digest,
            }
        if method == "POST" and path in self._extra_post_handlers:
            return await self._extra_post_handlers[path](body)
        if path in ("/_control/info", "/_control/attach", "/_control/detach") or (
            path in self._extra_post_handlers
        ):
            return 405, {"error": f"method {method} not allowed for {path}"}
        return 404, {"error": f"unknown control path '{path}'"}


__all__ = [
    "DEFAULT_CONTROL_TIMEOUT_S",
    "DESCRIPTOR_SCHEMA_VERSION",
    "MAX_CONTROL_BODY_BYTES",
    "ControlHandler",
    "ControlServer",
    "ServerDescriptor",
    "list_running_servers",
    "resolve_target_server",
    "run_directory",
    "send_control_request",
    "sweep_stale_descriptors",
]
