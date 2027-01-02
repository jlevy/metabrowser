"""Standard-library-first ``mb-backend/v1`` server and path helpers.

Has zero dependency on ``metabrowser`` or any third-party package. Runs either
as an ASGI application (for plugins already using Starlette/Uvicorn) or via the
built-in threaded loopback HTTP/1.1 server.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import hmac
import inspect
import json
import mimetypes
import os
import secrets
import sys
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final
from urllib.parse import parse_qs, unquote, urlsplit

BACKEND_PROTOCOL_VERSION: Final[str] = "mb-backend/v1"
_MAX_ARTIFACT_READ_BYTES: Final[int] = 16 * 1024 * 1024
_DEFAULT_SESSION_TTL_S: Final[float] = 300.0
_DEFAULT_MAX_SESSIONS: Final[int] = 64


class PathContainmentError(ValueError):
    """Raised when a requested path escapes the served root directory."""


def resolve_path(root: Path, relative: str) -> Path:
    """Resolve *relative* under *root*, rejecting symlinks or traversal outside *root*."""
    canonical_root = root.resolve()
    cleaned = relative.lstrip("/")
    if not cleaned:
        raise PathContainmentError("path must be non-empty")
    candidate = (canonical_root / cleaned).resolve()
    try:
        candidate.relative_to(canonical_root)
    except ValueError as exc:
        raise PathContainmentError(f"path {relative!r} escapes served root") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"file not found: {relative}")
    return candidate


def resolve_directory(root: Path, relative: str = "") -> Path:
    """Resolve a directory under *root*, rejecting escapes outside *root*."""
    canonical_root = root.resolve()
    cleaned = relative.strip("/")
    candidate = canonical_root if not cleaned else (canonical_root / cleaned).resolve()
    try:
        candidate.relative_to(canonical_root)
    except ValueError as exc:
        raise PathContainmentError(f"directory {relative!r} escapes served root") from exc
    if not candidate.is_dir():
        raise FileNotFoundError(f"directory not found: {relative or '.'}")
    return candidate


def relativize_path(root: Path, target: Path) -> str:
    """Return *target* as a POSIX path relative to *root*."""
    canonical_root = root.resolve()
    canonical_target = target.resolve()
    try:
        return canonical_target.relative_to(canonical_root).as_posix()
    except ValueError as exc:
        raise PathContainmentError(f"{target} is outside {root}") from exc


def read_artifact_bytes(
    path: Path,
    *,
    max_bytes: int = _MAX_ARTIFACT_READ_BYTES,
) -> bytes:
    """Read raw or ``.gz``-compressed file bytes under a strict output byte cap."""
    if path.suffix.lower() == ".gz":
        with gzip.open(path, "rb") as fh:
            data = fh.read(max_bytes + 1)
    else:
        with path.open("rb") as fh:
            data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"artifact {path.name} exceeded read limit of {max_bytes} bytes")
    return data


@dataclass(frozen=True, slots=True)
class BackendRequest:
    """Normalized request passed to ``@app.hook`` handlers."""

    method: str
    path: str
    query: Mapping[str, str]
    query_multi: Mapping[str, list[str]]
    headers: Mapping[str, str]
    body: bytes
    root: Path

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8")) if self.body else {}


@dataclass(frozen=True, slots=True)
class BackendResponse:
    """Explicit response object returned by handlers when custom status/headers are needed."""

    status: int = 200
    body: bytes = b""
    content_type: str = "application/json; charset=utf-8"
    headers: Mapping[str, str] | None = None

    @classmethod
    def json_response(cls, payload: Any, *, status: int = 200) -> BackendResponse:
        return cls(
            status=status,
            body=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            content_type="application/json; charset=utf-8",
        )


@dataclass(slots=True)
class _PluginBundle:
    name: str
    directory: Path
    manifest_toml: str
    assets: dict[str, tuple[Path, str, int]]


@dataclass(slots=True)
class _LogSession:
    parser: Any
    last_seq: int
    last_used: float


class BackendApp:
    """Minimal ``mb-backend/v1`` server supporting ASGI and stdlib loopback HTTP."""

    def __init__(
        self,
        backend_id: str,
        *,
        plugins_dir: Path | None = None,
        plugin_dirs: Sequence[Path] = (),
        token: str | None = None,
        root: Path | None = None,
        instance_id: str | None = None,
        session_ttl_s: float = _DEFAULT_SESSION_TTL_S,
        max_sessions: int = _DEFAULT_MAX_SESSIONS,
    ) -> None:
        self.backend_id = backend_id
        self.instance_id = instance_id or secrets.token_urlsafe(18)
        self._token = token
        self._default_root = (root or Path.cwd()).resolve()
        self._plugins: dict[str, _PluginBundle] = {}
        self._hooks: dict[
            tuple[str, str], tuple[frozenset[str], Callable[[BackendRequest], Any]]
        ] = {}
        self._log_adapters: dict[tuple[str, str], Callable[[], Any]] = {}
        self._table_sources: dict[tuple[str, str], Callable[[str, BackendRequest], Any]] = {}
        self._sessions: dict[str, _LogSession] = {}
        self._sessions_lock = threading.Lock()
        self._session_ttl_s = session_ttl_s
        self._max_sessions = max_sessions

        dirs: list[Path] = []
        if plugins_dir is not None:
            resolved = plugins_dir.resolve()
            if (resolved / "manifest.toml").is_file():
                dirs.append(resolved)
            elif resolved.is_dir():
                for child in sorted(resolved.iterdir()):
                    if child.is_dir() and (child / "manifest.toml").is_file():
                        dirs.append(child)
        for item in plugin_dirs:
            dirs.append(item.resolve())
        for directory in dirs:
            self.register_plugin_dir(directory)

    def set_token(self, token: str) -> None:
        self._token = token

    def set_root(self, root: Path) -> None:
        self._default_root = root.resolve()

    def register_plugin_dir(self, directory: Path) -> None:
        resolved = directory.resolve()
        manifest_path = resolved / "manifest.toml"
        manifest_toml = manifest_path.read_text(encoding="utf-8")
        parsed = tomllib.loads(manifest_toml)
        plugin_name = str(parsed["plugin"]["name"])
        assets: dict[str, tuple[Path, str, int]] = {}
        for file_path in sorted(resolved.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(resolved).as_posix()
            if rel == "manifest.toml" or rel.endswith(".py") or "__pycache__" in rel.split("/"):
                continue
            raw = file_path.read_bytes()
            assets[rel] = (file_path, hashlib.sha256(raw).hexdigest(), len(raw))
        self._plugins[plugin_name] = _PluginBundle(
            name=plugin_name,
            directory=resolved,
            manifest_toml=manifest_toml,
            assets=assets,
        )

    def hook(
        self,
        plugin: str,
        route: str,
        *,
        methods: Sequence[str] = ("GET",),
    ) -> Callable[[Callable[[BackendRequest], Any]], Callable[[BackendRequest], Any]]:
        allowed = frozenset(m.upper() for m in methods)

        def decorator(fn: Callable[[BackendRequest], Any]) -> Callable[[BackendRequest], Any]:
            self._hooks[(plugin, route)] = (allowed, fn)
            return fn

        return decorator

    def log_adapter(
        self,
        plugin: str,
        adapter: str,
        *,
        parser_factory: Callable[[], Any],
    ) -> None:
        self._log_adapters[(plugin, adapter)] = parser_factory

    def table_source(
        self,
        plugin: str,
        kind: str,
        *,
        handler: Callable[[str, BackendRequest], Any],
    ) -> None:
        self._table_sources[(plugin, kind)] = handler

    @property
    def capabilities(self) -> list[str]:
        caps: list[str] = []
        if self._log_adapters:
            caps.append("log_adapter")
        if self._table_sources:
            caps.append("table_source")
        return caps

    def _check_auth(self, headers: Mapping[str, str]) -> bool:
        if not self._token:
            return False
        auth = headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return False
        supplied = auth[7:].strip()
        return hmac.compare_digest(supplied, self._token)

    def _manifest_generation(self) -> str:
        hasher = hashlib.sha256()
        for name in sorted(self._plugins):
            bundle = self._plugins[name]
            hasher.update(name.encode("utf-8"))
            hasher.update(bundle.manifest_toml.encode("utf-8"))
            for rel in sorted(bundle.assets):
                _, digest, size = bundle.assets[rel]
                hasher.update(f"{rel}:{digest}:{size}".encode())
        return hasher.hexdigest()[:24]

    def _handle_log_adapter(
        self, plugin: str, adapter: str, req: BackendRequest
    ) -> BackendResponse:
        factory = self._log_adapters.get((plugin, adapter))
        if factory is None:
            return BackendResponse.json_response({"error": "unknown log adapter"}, status=404)
        payload = req.json()
        lines = payload.get("lines", [])
        flush = bool(payload.get("flush", False))
        close = bool(payload.get("close", False))
        session_id = payload.get("session_id")
        seq = payload.get("seq")
        now = time.monotonic()

        with self._sessions_lock:
            # Prune expired idle sessions.
            expired = [
                sid
                for sid, sess in self._sessions.items()
                if now - sess.last_used > self._session_ttl_s
            ]
            for sid in expired:
                self._sessions.pop(sid, None)

            if session_id is None:
                parser = factory()
                events: list[Any] = []
                for line in lines:
                    events.extend(parser.parse_line(line))
                if flush and hasattr(parser, "flush"):
                    flushed = parser.flush()
                    if flushed:
                        events.extend(flushed)
                return BackendResponse.json_response({"events": events})

            session_key = f"{plugin}:{adapter}:{session_id}"
            sess = self._sessions.get(session_key)
            if sess is None:
                if seq is not None and seq != 0:
                    return BackendResponse.json_response({"error": "session_not_found"}, status=410)
                if len(self._sessions) >= self._max_sessions:
                    oldest = min(self._sessions, key=lambda key: self._sessions[key].last_used)
                    self._sessions.pop(oldest, None)
                sess = _LogSession(parser=factory(), last_seq=-1, last_used=now)
                self._sessions[session_key] = sess

            if seq is not None and seq != sess.last_seq + 1:
                self._sessions.pop(session_key, None)
                return BackendResponse.json_response({"error": "session_out_of_order"}, status=410)

            events = []
            for line in lines:
                events.extend(sess.parser.parse_line(line))
            if flush and hasattr(sess.parser, "flush"):
                flushed = sess.parser.flush()
                if flushed:
                    events.extend(flushed)
            sess.last_seq = (sess.last_seq + 1) if seq is None else int(seq)
            sess.last_used = now
            if close:
                self._sessions.pop(session_key, None)
            return BackendResponse.json_response({"events": events})

    def dispatch_sync(
        self,
        *,
        method: str,
        raw_target: str,
        headers: Mapping[str, str],
        body: bytes,
    ) -> BackendResponse:
        lowered_headers = {k.lower(): v for k, v in headers.items()}
        if not self._check_auth(lowered_headers):
            return BackendResponse.json_response({"error": "unauthorized"}, status=401)

        parts = urlsplit(raw_target)
        path = parts.path
        query_multi = parse_qs(parts.query, keep_blank_values=True)
        query = {k: v[-1] for k, v in query_multi.items() if v}
        root_hdr = lowered_headers.get("x-metabrowser-root")
        root = Path(root_hdr).resolve() if root_hdr else self._default_root
        req = BackendRequest(
            method=method.upper(),
            path=path,
            query=query,
            query_multi=query_multi,
            headers=lowered_headers,
            body=body,
            root=root,
        )

        if path == "/_mb/health" and req.method == "GET":
            return BackendResponse.json_response(
                {
                    "protocol": BACKEND_PROTOCOL_VERSION,
                    "backend_id": self.backend_id,
                    "instance_id": self.instance_id,
                    "status": "ok",
                    "plugins": sorted(self._plugins),
                    "capabilities": self.capabilities,
                }
            )

        if path == "/_mb/manifest" and req.method == "GET":
            plugins_payload = []
            for name in sorted(self._plugins):
                bundle = self._plugins[name]
                plugins_payload.append(
                    {
                        "name": bundle.name,
                        "manifest_toml": bundle.manifest_toml,
                        "assets": [
                            {"path": rel, "sha256": digest, "bytes": size}
                            for rel, (_, digest, size) in sorted(bundle.assets.items())
                        ],
                    }
                )
            return BackendResponse.json_response(
                {
                    "protocol": BACKEND_PROTOCOL_VERSION,
                    "generation": self._manifest_generation(),
                    "plugins": plugins_payload,
                }
            )

        if path.startswith("/_mb/static/") and req.method == "GET":
            rest = path[len("/_mb/static/") :]
            if "/" not in rest:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            plugin_seg, rel_encoded = rest.split("/", 1)
            plugin_name = unquote(plugin_seg)
            rel = unquote(rel_encoded)
            if ".." in rel.split("/") or rel.startswith("/") or "\\" in rel:
                return BackendResponse.json_response({"error": "forbidden"}, status=403)
            bundle = self._plugins.get(plugin_name)
            if bundle is None or rel not in bundle.assets:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            file_path, _, _ = bundle.assets[rel]
            media_type, _ = mimetypes.guess_type(str(file_path))
            return BackendResponse(
                status=200,
                body=file_path.read_bytes(),
                content_type=media_type or "application/octet-stream",
            )

        if path.startswith("/_mb/hook/"):
            rest = path[len("/_mb/hook/") :]
            if "/" not in rest:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            plugin_seg, route_seg = rest.split("/", 1)
            entry = self._hooks.get((unquote(plugin_seg), unquote(route_seg)))
            if entry is None:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            allowed_methods, handler = entry
            if req.method not in allowed_methods:
                return BackendResponse.json_response({"error": "method not allowed"}, status=405)
            return self._normalize_result(handler(req))

        if (
            path.startswith("/_mb/log-adapter/")
            and path.endswith("/parse")
            and req.method == "POST"
        ):
            inner = path[len("/_mb/log-adapter/") : -len("/parse")]
            if "/" not in inner:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            plugin_seg, adapter_seg = inner.split("/", 1)
            return self._handle_log_adapter(unquote(plugin_seg), unquote(adapter_seg), req)

        if path.startswith("/_mb/table/") and req.method == "GET":
            segments = path[len("/_mb/table/") :].split("/")
            if len(segments) != 3:
                return BackendResponse.json_response({"error": "not found"}, status=404)
            plugin_name, kind, action = (unquote(seg) for seg in segments)
            table_handler = self._table_sources.get((plugin_name, kind))
            if table_handler is None or action not in (
                "tables",
                "schema",
                "rows",
                "record",
                "card",
            ):
                return BackendResponse.json_response({"error": "not found"}, status=404)
            return self._normalize_result(table_handler(action, req))

        return BackendResponse.json_response({"error": "not found"}, status=404)

    def _normalize_result(self, result: Any) -> BackendResponse:
        if isinstance(result, BackendResponse):
            return result
        return BackendResponse.json_response(result)

    async def __call__(self, scope: Mapping[str, Any], receive: Any, send: Any) -> None:
        """Minimal ASGI 3.0 entry point (compatible with Uvicorn)."""
        if scope["type"] != "http":
            return
        chunks: list[bytes] = []
        while True:
            message = await receive()
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", ())
        }
        raw_qs = scope.get("query_string", b"").decode("latin-1")
        raw_target = f"{scope['path']}?{raw_qs}" if raw_qs else str(scope["path"])
        resp = self.dispatch_sync(
            method=str(scope["method"]),
            raw_target=raw_target,
            headers=headers,
            body=body,
        )
        if inspect.isawaitable(resp):
            resp = await resp
        out_headers: list[tuple[bytes, bytes]] = [
            (b"content-type", resp.content_type.encode("latin-1")),
            (b"content-length", str(len(resp.body)).encode("latin-1")),
            (b"x-content-type-options", b"nosniff"),
        ]
        if resp.headers:
            for name, value in resp.headers.items():
                out_headers.append((name.lower().encode("latin-1"), value.encode("latin-1")))
        await send({"type": "http.response.start", "status": resp.status, "headers": out_headers})
        await send({"type": "http.response.body", "body": resp.body})

    def make_http_server(self, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
        """Create a stdlib threaded loopback HTTP/1.1 server bound to *host*:*port*."""
        app = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _serve(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or "0")
                body = self.rfile.read(length) if length > 0 else b""
                req_headers = dict(self.headers.items())
                try:
                    resp = app.dispatch_sync(
                        method=self.command,
                        raw_target=self.path,
                        headers=req_headers,
                        body=body,
                    )
                except PathContainmentError as exc:
                    resp = BackendResponse.json_response({"error": str(exc)}, status=400)
                except FileNotFoundError as exc:
                    resp = BackendResponse.json_response({"error": str(exc)}, status=404)
                except Exception as exc:
                    resp = BackendResponse.json_response(
                        {"error": f"{type(exc).__name__}: {exc}"}, status=500
                    )
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.content_type)
                self.send_header("Content-Length", str(len(resp.body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                if resp.headers:
                    for name, value in resp.headers.items():
                        self.send_header(name, value)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(resp.body)

            def do_GET(self) -> None:
                self._serve()

            def do_POST(self) -> None:
                self._serve()

            def do_HEAD(self) -> None:
                self._serve()

        return ThreadingHTTPServer((host, port), _Handler)


def _write_ready_file(path: Path, *, port: int, instance_id: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"port": port, "instance_id": instance_id}, separators=(",", ":"))
    fd, tmp_name = tempfile.mkstemp(prefix=".mb-ready-", dir=str(path.parent))
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _start_stdin_eof_watcher(server: ThreadingHTTPServer) -> None:
    def _watch() -> None:
        try:
            while sys.stdin.buffer.read(4096):
                pass
        except OSError:
            pass
        server.shutdown()

    thread = threading.Thread(target=_watch, name="mb-backend-stdin-lifeline", daemon=True)
    thread.start()


def run_backend_cli(app: BackendApp, argv: Sequence[str] | None = None) -> int:
    """Run *app* over authenticated loopback HTTP with ``--ready-file`` and ``--exit-on-eof``."""
    parser = argparse.ArgumentParser(prog=f"metabrowser-backend ({app.backend_id})")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--ready-file", type=Path, default=None)
    parser.add_argument("--token-env", default="METABROWSER_BACKEND_TOKEN")
    parser.add_argument("--token-file", type=Path, default=None)
    parser.add_argument("--exit-on-eof", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.token_file is not None:
        token = args.token_file.read_text(encoding="utf-8").strip()
    else:
        token = os.environ.get(args.token_env, "").strip()
    if not token:
        print(
            f"Error: bearer token required via --token-file or env {args.token_env}",
            file=sys.stderr,
        )
        return 2

    app.set_root(args.root)
    app.set_token(token)
    server = app.make_http_server(host=args.host, port=args.port)
    bound_port = int(server.server_address[1])
    if args.ready_file is not None:
        _write_ready_file(args.ready_file, port=bound_port, instance_id=app.instance_id)
    if args.exit_on_eof:
        _start_stdin_eof_watcher(server)
    try:
        server.serve_forever(poll_interval=0.1)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
