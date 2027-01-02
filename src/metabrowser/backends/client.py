"""Stdlib ``asyncio`` authenticated loopback HTTP/1.1 client for ``mb-backend/v1``.

Uses Python's standard library ``asyncio.open_connection`` with zero external
runtime dependencies. Enforces:

- Mandatory ``Authorization: Bearer <token>`` on every request and pre-mount
  unauthenticated ``401`` verification.
- Peer identity binding on ``(backend_id, instance_id)`` so port reuse after a
  backend restart fails closed with :class:`BackendPeerChangedError`.
- Outbound header allowlisting and single-shot ``X-Metabrowser-*`` context
  injection.
- Strict refusal of ``3xx`` redirects and forbidden response headers
  (``Set-Cookie``, ``Location``, ``Access-Control-*``, ``X-Metabrowser-*``).
- Incremental bounded response reading (both ``Content-Length`` and
  ``Transfer-Encoding: chunked``), per-backend concurrency + queue caps, and a
  circuit breaker.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from pydantic import ValidationError

from metabrowser.backends.protocol import (
    BACKEND_PROTOCOL_VERSION,
    DEFAULT_CIRCUIT_BREAKER_COOLDOWN_S,
    DEFAULT_CIRCUIT_BREAKER_FAILURES,
    DEFAULT_HEALTH_TIMEOUT_S,
    DEFAULT_HOOK_TIMEOUT_S,
    DEFAULT_MANIFEST_TIMEOUT_S,
    DEFAULT_MAX_CONCURRENT_REQUESTS,
    DEFAULT_MAX_QUEUED_REQUESTS,
    DEFAULT_STATIC_TIMEOUT_S,
    HOP_BY_HOP_HEADERS,
    INBOUND_ALLOWED_HOOK_HEADERS,
    MAX_HEADER_BLOCK_BYTES,
    MAX_HEALTH_BYTES,
    MAX_HOOK_RESPONSE_BYTES,
    MAX_MANIFEST_BYTES,
    MAX_REQUEST_BODY_BYTES,
    MAX_STATIC_ASSET_BYTES,
    OUTBOUND_ALLOWED_HEADERS,
    BackendAssetEntry,
    BackendAssetMismatchError,
    BackendAuthError,
    BackendEndpoint,
    BackendError,
    BackendHealth,
    BackendManifestResponse,
    BackendOversizeError,
    BackendPeerChangedError,
    BackendProtocolError,
    BackendSaturatedError,
    BackendTimeoutError,
    BackendUnavailableError,
    is_forbidden_response_header,
    validate_relative_asset_path,
)


@dataclass(frozen=True, slots=True)
class RawHttpResponse:
    """Buffered HTTP/1.1 response returned by the stdlib loopback transport."""

    status: int
    reason: str
    headers: tuple[tuple[str, str], ...]
    body: bytes

    def header_map(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for name, value in self.headers:
            lowered = name.lower()
            if lowered in result:
                result[lowered] = f"{result[lowered]}, {value}"
            else:
                result[lowered] = value
        return result


def _validate_header_token(name: str, value: str) -> None:
    if any(ch in name for ch in ("\r", "\n", ":", " ", "\t")):
        raise BackendProtocolError(f"invalid outbound header name: {name!r}")
    if any(ch in value for ch in ("\r", "\n")):
        raise BackendProtocolError(f"invalid outbound header value for {name!r}")


async def _read_line_bounded(reader: asyncio.StreamReader, max_bytes: int) -> bytes:
    """Read one CRLF-terminated line up to *max_bytes*."""
    chunks = bytearray()
    while True:
        try:
            chunk = await reader.readuntil(b"\n")
        except asyncio.IncompleteReadError as exc:
            raise BackendUnavailableError("backend closed connection mid-header") from exc
        except asyncio.LimitOverrunError as exc:
            raise BackendProtocolError("backend HTTP line exceeded reader buffer") from exc
        chunks.extend(chunk)
        if len(chunks) > max_bytes:
            raise BackendProtocolError("backend HTTP header block exceeded limit")
        return bytes(chunks)


async def _read_chunked_body(reader: asyncio.StreamReader, max_bytes: int) -> bytes:
    """Decode ``Transfer-Encoding: chunked`` incrementally under *max_bytes*."""
    out = bytearray()
    while True:
        size_line = await _read_line_bounded(reader, 1024)
        size_token = size_line.split(b";", 1)[0].strip()
        try:
            chunk_size = int(size_token, 16)
        except ValueError as exc:
            raise BackendProtocolError(f"malformed chunk size {size_token!r}") from exc
        if chunk_size < 0:
            raise BackendProtocolError("negative chunk size")
        if chunk_size == 0:
            # Consume optional trailer lines through empty CRLF.
            while True:
                trailer = await _read_line_bounded(reader, MAX_HEADER_BLOCK_BYTES)
                if trailer in (b"\r\n", b"\n"):
                    return bytes(out)
        if len(out) + chunk_size > max_bytes:
            raise BackendOversizeError(
                f"backend response exceeded limit of {max_bytes} bytes while streaming chunk"
            )
        try:
            data = await reader.readexactly(chunk_size)
            crlf = await reader.readexactly(2)
        except asyncio.IncompleteReadError as exc:
            raise BackendUnavailableError("backend disconnected mid-chunk") from exc
        if crlf != b"\r\n":
            raise BackendProtocolError("malformed chunk terminator")
        out.extend(data)


async def _read_http_response(
    reader: asyncio.StreamReader,
    *,
    method: str,
    max_body_bytes: int,
) -> RawHttpResponse:
    status_line = await _read_line_bounded(reader, MAX_HEADER_BLOCK_BYTES)
    try:
        decoded_status = status_line.decode("latin-1").rstrip("\r\n")
    except UnicodeDecodeError as exc:
        raise BackendProtocolError("invalid HTTP status line encoding") from exc
    parts = decoded_status.split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/1."):
        raise BackendProtocolError(f"invalid HTTP status line: {decoded_status!r}")
    try:
        status = int(parts[1])
    except ValueError as exc:
        raise BackendProtocolError(f"invalid HTTP status code: {parts[1]!r}") from exc
    reason = parts[2] if len(parts) > 2 else ""

    headers: list[tuple[str, str]] = []
    header_bytes = len(status_line)
    while True:
        line = await _read_line_bounded(reader, MAX_HEADER_BLOCK_BYTES)
        header_bytes += len(line)
        if header_bytes > MAX_HEADER_BLOCK_BYTES:
            raise BackendProtocolError("backend HTTP response headers exceeded limit")
        if line in (b"\r\n", b"\n"):
            break
        decoded = line.decode("latin-1").rstrip("\r\n")
        if ":" not in decoded:
            raise BackendProtocolError(f"malformed response header line: {decoded!r}")
        name, value = decoded.split(":", 1)
        headers.append((name.strip(), value.strip()))

    header_lookup: dict[str, list[str]] = {}
    for name, value in headers:
        header_lookup.setdefault(name.lower(), []).append(value)

    if method == "HEAD" or status in (204, 304) or (100 <= status < 200):
        body = b""
    elif any("chunked" in val.lower() for val in header_lookup.get("transfer-encoding", ())):
        if "content-length" in header_lookup:
            raise BackendProtocolError(
                "backend sent both Transfer-Encoding: chunked and Content-Length"
            )
        body = await _read_chunked_body(reader, max_body_bytes)
    elif "content-length" in header_lookup:
        cl_values = header_lookup["content-length"]
        if len(set(cl_values)) != 1:
            raise BackendProtocolError("backend sent conflicting Content-Length headers")
        try:
            length = int(cl_values[0])
        except ValueError as exc:
            raise BackendProtocolError(f"invalid Content-Length: {cl_values[0]!r}") from exc
        if length < 0:
            raise BackendProtocolError("negative Content-Length")
        if length > max_body_bytes:
            raise BackendOversizeError(
                f"backend response Content-Length {length} exceeds limit of {max_body_bytes} bytes"
            )
        try:
            body = await reader.readexactly(length)
        except asyncio.IncompleteReadError as exc:
            raise BackendUnavailableError(
                f"backend disconnected mid-body after {len(exc.partial)} of {length} bytes"
            ) from exc
    else:
        # Read until EOF up to max_body_bytes + 1 so oversize bodies fail cleanly.
        chunks = bytearray()
        while True:
            piece = await reader.read(65536)
            if not piece:
                break
            chunks.extend(piece)
            if len(chunks) > max_body_bytes:
                raise BackendOversizeError(
                    f"backend response exceeded limit of {max_body_bytes} bytes"
                )
        body = bytes(chunks)

    return RawHttpResponse(status=status, reason=reason, headers=tuple(headers), body=body)


async def send_loopback_http(
    endpoint: BackendEndpoint,
    *,
    method: str,
    target: str,
    headers: Mapping[str, str],
    body: bytes = b"",
    timeout_s: float,
    max_response_bytes: int,
) -> RawHttpResponse:
    """Send one HTTP/1.1 request over loopback and return the bounded response."""
    if not target.startswith("/"):
        raise BackendProtocolError(f"request target must start with '/': {target!r}")
    if any(ch in target for ch in ("\r", "\n", " ")):
        raise BackendProtocolError(f"invalid characters in request target: {target!r}")
    if len(body) > MAX_REQUEST_BODY_BYTES:
        raise BackendOversizeError(
            f"request body ({len(body)} bytes) exceeds limit of {MAX_REQUEST_BODY_BYTES} bytes"
        )

    lines = [
        f"{method} {target} HTTP/1.1",
        f"Host: {endpoint.host_header}",
        "Connection: close",
    ]
    if body or method in ("POST", "PUT", "PATCH"):
        lines.append(f"Content-Length: {len(body)}")
    for name, value in headers.items():
        _validate_header_token(name, value)
        lines.append(f"{name}: {value}")
    raw_request = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body

    writer: asyncio.StreamWriter | None = None
    try:
        async with asyncio.timeout(timeout_s):
            reader, writer = await asyncio.open_connection(endpoint.host, endpoint.port)
            writer.write(raw_request)
            await writer.drain()
            return await _read_http_response(
                reader,
                method=method,
                max_body_bytes=max_response_bytes,
            )
    except TimeoutError as exc:
        raise BackendTimeoutError(
            f"backend '{endpoint.backend_id}' timed out after {timeout_s:.2f}s on {method} {target}"
        ) from exc
    except OSError as exc:
        raise BackendUnavailableError(
            f"backend '{endpoint.backend_id}' is unreachable at {endpoint.base_url}"
        ) from exc
    finally:
        if writer is not None:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()


@dataclass(frozen=True, slots=True)
class HookProxyResult:
    """Validated, policy-filtered hook response ready for core to emit."""

    status: int
    headers: dict[str, str]
    body: bytes


@dataclass(frozen=True, slots=True)
class StaticAssetResult:
    """Digest-verified static asset payload ready for ``/plugin-static/``."""

    content_type: str
    body: bytes
    sha256: str


class BackendClient:
    """Authenticated, bounded, peer-verified HTTP client for one ``mb-backend/v1`` server."""

    def __init__(
        self,
        endpoint: BackendEndpoint,
        *,
        token: str,
        served_root: Path,
        expected_instance_id: str | None = None,
        max_concurrent: int = DEFAULT_MAX_CONCURRENT_REQUESTS,
        max_queued: int = DEFAULT_MAX_QUEUED_REQUESTS,
        breaker_failures: int = DEFAULT_CIRCUIT_BREAKER_FAILURES,
        breaker_cooldown_s: float = DEFAULT_CIRCUIT_BREAKER_COOLDOWN_S,
        hook_timeout_s: float = DEFAULT_HOOK_TIMEOUT_S,
        static_timeout_s: float = DEFAULT_STATIC_TIMEOUT_S,
        max_hook_response_bytes: int = MAX_HOOK_RESPONSE_BYTES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not token or any(ch in token for ch in ("\r", "\n")):
            raise BackendAuthError("backend client requires a valid non-empty bearer token")
        self.endpoint = endpoint
        self._token = token
        self.served_root = served_root.resolve()
        self._expected_instance_id = expected_instance_id
        self._bound_instance_id: str | None = expected_instance_id
        self._bound_manifest_generation: str | None = None
        self._max_concurrent = max(1, max_concurrent)
        self._max_queued = max(0, max_queued)
        self._semaphore = asyncio.Semaphore(self._max_concurrent)
        self._waiting = 0
        self._breaker_failures_limit = max(1, breaker_failures)
        self._breaker_cooldown_s = max(0.0, breaker_cooldown_s)
        self._consecutive_failures = 0
        self._breaker_open_until: float = 0.0
        self._hook_timeout_s = hook_timeout_s
        self._static_timeout_s = static_timeout_s
        self._max_hook_response_bytes = max_hook_response_bytes
        self._clock = clock
        self._peer_changed = False
        self._closed = False
        self._last_error: str | None = None

    @property
    def backend_id(self) -> str:
        return self.endpoint.backend_id

    @property
    def bound_instance_id(self) -> str | None:
        return self._bound_instance_id

    @property
    def bound_manifest_generation(self) -> str | None:
        return self._bound_manifest_generation

    @property
    def peer_changed(self) -> bool:
        return self._peer_changed

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def breaker_open(self) -> bool:
        return self._clock() < self._breaker_open_until

    def reset_circuit_breaker(self) -> None:
        self._consecutive_failures = 0
        self._breaker_open_until = 0.0
        self._last_error = None

    def close(self) -> None:
        self._closed = True

    def _record_success(self) -> None:
        self._consecutive_failures = 0
        self._breaker_open_until = 0.0
        self._last_error = None

    def _record_failure(self, exc: Exception) -> None:
        self._last_error = str(exc)
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._breaker_failures_limit:
            self._breaker_open_until = self._clock() + self._breaker_cooldown_s

    def _ensure_callable(self) -> None:
        if self._closed:
            raise BackendUnavailableError(f"backend '{self.backend_id}' client is closed")
        if self._peer_changed:
            raise BackendPeerChangedError(
                f"backend '{self.backend_id}' peer identity changed; explicit re-attach required"
            )
        if self.breaker_open:
            raise BackendUnavailableError(f"backend '{self.backend_id}' circuit breaker is open")

    def _build_outbound_headers(
        self,
        *,
        incoming_headers: Mapping[str, str] | None,
        timeout_s: float,
        request_id: str | None = None,
        include_auth: bool = True,
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        if incoming_headers is not None:
            for name, value in incoming_headers.items():
                lowered = name.lower()
                if lowered in OUTBOUND_ALLOWED_HEADERS:
                    headers[name] = value
        if include_auth:
            headers["Authorization"] = f"Bearer {self._token}"
        headers["X-Metabrowser-Protocol"] = BACKEND_PROTOCOL_VERSION
        headers["X-Metabrowser-Root"] = str(self.served_root)
        headers["X-Metabrowser-Subject"] = "worktree"
        headers["X-Metabrowser-Deadline-Ms"] = str(max(1, int(timeout_s * 1000)))
        headers["X-Metabrowser-Request-Id"] = request_id or uuid.uuid4().hex[:16]
        return headers

    def _enforce_inbound_policy(self, response: RawHttpResponse) -> dict[str, str]:
        if 300 <= response.status < 400:
            raise BackendProtocolError(
                f"backend '{self.backend_id}' attempted prohibited redirect ({response.status})"
            )
        filtered: dict[str, str] = {}
        for name, value in response.headers:
            lowered = name.lower()
            if is_forbidden_response_header(lowered):
                raise BackendProtocolError(
                    f"backend '{self.backend_id}' returned forbidden response header {name!r}"
                )
            if lowered in HOP_BY_HOP_HEADERS:
                continue
            filtered[lowered] = value
        return filtered

    async def verify_auth_required(self, *, timeout_s: float = DEFAULT_HEALTH_TIMEOUT_S) -> None:
        """Refuse any backend listener that answers without bearer authentication."""
        headers = self._build_outbound_headers(
            incoming_headers=None,
            timeout_s=timeout_s,
            include_auth=False,
        )
        response = await send_loopback_http(
            self.endpoint,
            method="GET",
            target="/_mb/health",
            headers=headers,
            timeout_s=timeout_s,
            max_response_bytes=MAX_HEALTH_BYTES,
        )
        self._enforce_inbound_policy(response)
        if response.status != 401:
            raise BackendAuthError(
                f"backend '{self.backend_id}' did not reject unauthenticated /_mb/health "
                f"(expected 401, got {response.status})"
            )

    async def health(
        self,
        *,
        timeout_s: float = DEFAULT_HEALTH_TIMEOUT_S,
        check_peer: bool = True,
    ) -> BackendHealth:
        """Call ``GET /_mb/health`` and verify protocol and peer identity."""
        headers = self._build_outbound_headers(incoming_headers=None, timeout_s=timeout_s)
        response = await send_loopback_http(
            self.endpoint,
            method="GET",
            target="/_mb/health",
            headers=headers,
            timeout_s=timeout_s,
            max_response_bytes=MAX_HEALTH_BYTES,
        )
        self._enforce_inbound_policy(response)
        if response.status in (401, 403):
            raise BackendAuthError(
                f"backend '{self.backend_id}' rejected bearer token on /_mb/health ({response.status})"
            )
        if response.status != 200:
            raise BackendProtocolError(
                f"backend '{self.backend_id}' /_mb/health returned HTTP {response.status}"
            )
        try:
            payload = json.loads(response.body.decode("utf-8"))
            health = BackendHealth.model_validate(payload)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
            raise BackendProtocolError(
                f"backend '{self.backend_id}' returned malformed /_mb/health JSON"
            ) from exc

        if health.backend_id != self.backend_id:
            self._peer_changed = True
            raise BackendPeerChangedError(
                f"expected backend_id {self.backend_id!r}, got {health.backend_id!r}"
            )
        if check_peer:
            if self._bound_instance_id is None:
                self._bound_instance_id = health.instance_id
            elif health.instance_id != self._bound_instance_id:
                self._peer_changed = True
                raise BackendPeerChangedError(
                    f"backend '{self.backend_id}' instance_id changed from "
                    f"{self._bound_instance_id!r} to {health.instance_id!r}"
                )
        return health

    async def fetch_manifest(
        self,
        *,
        timeout_s: float = DEFAULT_MANIFEST_TIMEOUT_S,
    ) -> BackendManifestResponse:
        """Call ``GET /_mb/manifest`` and validate the manifest response envelope."""
        headers = self._build_outbound_headers(incoming_headers=None, timeout_s=timeout_s)
        response = await send_loopback_http(
            self.endpoint,
            method="GET",
            target="/_mb/manifest",
            headers=headers,
            timeout_s=timeout_s,
            max_response_bytes=MAX_MANIFEST_BYTES,
        )
        self._enforce_inbound_policy(response)
        if response.status in (401, 403):
            raise BackendAuthError(
                f"backend '{self.backend_id}' rejected bearer token on /_mb/manifest ({response.status})"
            )
        if response.status != 200:
            raise BackendProtocolError(
                f"backend '{self.backend_id}' /_mb/manifest returned HTTP {response.status}"
            )
        try:
            payload = json.loads(response.body.decode("utf-8"))
            manifest = BackendManifestResponse.model_validate(payload)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
            raise BackendProtocolError(
                f"backend '{self.backend_id}' returned malformed /_mb/manifest JSON"
            ) from exc
        self._bound_manifest_generation = manifest.generation
        return manifest

    async def handshake(
        self,
        *,
        health_timeout_s: float = DEFAULT_HEALTH_TIMEOUT_S,
        manifest_timeout_s: float = DEFAULT_MANIFEST_TIMEOUT_S,
    ) -> tuple[BackendHealth, BackendManifestResponse]:
        """Run the full pre-mount handshake: 401 auth check, health, and manifest."""
        await self.verify_auth_required(timeout_s=health_timeout_s)
        health = await self.health(timeout_s=health_timeout_s, check_peer=True)
        manifest = await self.fetch_manifest(timeout_s=manifest_timeout_s)
        self._record_success()
        return health, manifest

    async def _run_bounded(
        self, coro_factory: Callable[[], asyncio.Future[RawHttpResponse] | object]
    ) -> RawHttpResponse:
        self._ensure_callable()
        if self._semaphore.locked() and self._waiting >= self._max_queued:
            raise BackendSaturatedError(
                f"backend '{self.backend_id}' exceeded concurrency/queue budget "
                f"({self._max_concurrent} active, {self._max_queued} queued)"
            )
        self._waiting += 1
        try:
            await self._semaphore.acquire()
        finally:
            self._waiting -= 1
        try:
            self._ensure_callable()
            coro = coro_factory()
            assert asyncio.iscoroutine(coro)
            response: RawHttpResponse = await coro
            return response
        finally:
            self._semaphore.release()

    async def fetch_static_asset(
        self,
        plugin_name: str,
        asset_entry: BackendAssetEntry,
        *,
        timeout_s: float | None = None,
        request_id: str | None = None,
    ) -> StaticAssetResult:
        """Fetch one manifest-declared static asset and verify exact length + SHA-256."""
        safe_rel = validate_relative_asset_path(asset_entry.path)
        effective_timeout = self._static_timeout_s if timeout_s is None else timeout_s
        encoded_rel = "/".join(quote(part, safe="") for part in safe_rel.split("/"))
        target = f"/_mb/static/{quote(plugin_name, safe='')}/{encoded_rel}"
        headers = self._build_outbound_headers(
            incoming_headers=None,
            timeout_s=effective_timeout,
            request_id=request_id,
        )
        try:
            response = await self._run_bounded(
                lambda: send_loopback_http(
                    self.endpoint,
                    method="GET",
                    target=target,
                    headers=headers,
                    timeout_s=effective_timeout,
                    max_response_bytes=min(MAX_STATIC_ASSET_BYTES, asset_entry.bytes + 1),
                )
            )
            filtered = self._enforce_inbound_policy(response)
        except BackendOversizeError as exc:
            raise BackendAssetMismatchError(
                f"asset {plugin_name}/{safe_rel} exceeded declared size {asset_entry.bytes}"
            ) from exc
        except BackendError as exc:
            self._record_failure(exc)
            raise

        if response.status != 200:
            raise BackendAssetMismatchError(
                f"asset {plugin_name}/{safe_rel} returned HTTP {response.status}"
            )
        if len(response.body) != asset_entry.bytes:
            raise BackendAssetMismatchError(
                f"asset {plugin_name}/{safe_rel} length mismatch: "
                f"expected {asset_entry.bytes}, got {len(response.body)}"
            )
        actual_sha256 = hashlib.sha256(response.body).hexdigest()
        if actual_sha256 != asset_entry.sha256:
            raise BackendAssetMismatchError(
                f"asset {plugin_name}/{safe_rel} SHA-256 mismatch: "
                f"expected {asset_entry.sha256}, got {actual_sha256}"
            )
        self._record_success()
        content_type = filtered.get("content-type", "application/octet-stream")
        return StaticAssetResult(
            content_type=content_type,
            body=response.body,
            sha256=actual_sha256,
        )

    async def call_hook(
        self,
        plugin_name: str,
        route: str,
        *,
        method: str,
        allowed_methods: tuple[str, ...],
        query_string: str = "",
        incoming_headers: Mapping[str, str] | None = None,
        body: bytes = b"",
        timeout_s: float | None = None,
        request_id: str | None = None,
    ) -> HookProxyResult:
        """Forward one buffered ``[[data_hook]]`` call under strict policy bounds."""
        upper_method = method.upper()
        if upper_method not in allowed_methods:
            raise BackendProtocolError(
                f"method {upper_method} is not declared for hook {plugin_name}/{route}"
            )
        effective_timeout = self._hook_timeout_s if timeout_s is None else timeout_s
        target = f"/_mb/hook/{quote(plugin_name, safe='')}/{quote(route, safe='')}"
        if query_string:
            target = f"{target}?{query_string}"
        headers = self._build_outbound_headers(
            incoming_headers=incoming_headers,
            timeout_s=effective_timeout,
            request_id=request_id,
        )
        try:
            response = await self._run_bounded(
                lambda: send_loopback_http(
                    self.endpoint,
                    method=upper_method,
                    target=target,
                    headers=headers,
                    body=body,
                    timeout_s=effective_timeout,
                    max_response_bytes=self._max_hook_response_bytes,
                )
            )
            filtered = self._enforce_inbound_policy(response)
        except BackendSaturatedError:
            # Saturation rejects immediately without tripping the circuit breaker.
            raise
        except BackendError as exc:
            self._record_failure(exc)
            raise

        if response.status in (401, 403):
            err = BackendAuthError(
                f"backend '{self.backend_id}' rejected bearer auth on hook {plugin_name}/{route}"
            )
            self._record_failure(err)
            raise err
        if response.status >= 500:
            err = BackendProtocolError(
                f"backend '{self.backend_id}' hook {plugin_name}/{route} returned HTTP {response.status}"
            )
            self._record_failure(err)
            raise err

        self._record_success()
        out_headers = {k: v for k, v in filtered.items() if k in INBOUND_ALLOWED_HOOK_HEADERS}
        out_headers["x-content-type-options"] = "nosniff"
        return HookProxyResult(status=response.status, headers=out_headers, body=response.body)

    async def call_json_extension(
        self,
        *,
        method: str,
        target: str,
        json_body: Mapping[str, object] | None = None,
        timeout_s: float | None = None,
        max_response_bytes: int | None = None,
        request_id: str | None = None,
    ) -> tuple[int, dict[str, object]]:
        """Call an optional ``/_mb/log-adapter/*`` or ``/_mb/table/*`` JSON endpoint."""
        effective_timeout = self._hook_timeout_s if timeout_s is None else timeout_s
        effective_max = (
            self._max_hook_response_bytes if max_response_bytes is None else max_response_bytes
        )
        encoded = (
            json.dumps(json_body, separators=(",", ":")).encode("utf-8")
            if json_body is not None
            else b""
        )
        incoming = {"Content-Type": "application/json"} if json_body is not None else None
        headers = self._build_outbound_headers(
            incoming_headers=incoming,
            timeout_s=effective_timeout,
            request_id=request_id,
        )
        try:
            response = await self._run_bounded(
                lambda: send_loopback_http(
                    self.endpoint,
                    method=method.upper(),
                    target=target,
                    headers=headers,
                    body=encoded,
                    timeout_s=effective_timeout,
                    max_response_bytes=effective_max,
                )
            )
            self._enforce_inbound_policy(response)
        except BackendError as exc:
            self._record_failure(exc)
            raise

        if response.status in (401, 403):
            err = BackendAuthError(f"backend '{self.backend_id}' rejected bearer auth on {target}")
            self._record_failure(err)
            raise err
        if response.status >= 500:
            err = BackendProtocolError(
                f"backend '{self.backend_id}' returned HTTP {response.status} on {target}"
            )
            self._record_failure(err)
            raise err
        try:
            parsed = json.loads(response.body.decode("utf-8")) if response.body else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            err = BackendProtocolError(
                f"backend '{self.backend_id}' returned malformed JSON on {target}"
            )
            self._record_failure(err)
            raise err from exc
        if not isinstance(parsed, dict):
            err = BackendProtocolError(
                f"backend '{self.backend_id}' returned non-object JSON on {target}"
            )
            self._record_failure(err)
            raise err
        self._record_success()
        return response.status, parsed
