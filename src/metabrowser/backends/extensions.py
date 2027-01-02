"""Federated ``mb-backend/v1`` extension adapters: log adapters and wire-backed table sources.

- **Log adapters (``[[log_adapter]]``):**
  - Core sniffs built-in adapters first and evaluates declarative ``match_head``
    predicates locally over the first 20 non-empty JSONL lines (zero backend RPC
    during sniff).
  - ``/api/file`` parses matching files statelessly over
    ``POST /_mb/log-adapter/<plugin>/<adapter>/parse``, caching healthy results
    under ``variant=overlay_digest`` and never caching degraded fallbacks.
  - ``/api/stream`` maintains a per-reader stateful ``(session_id, seq)`` cursor
    with bounded prefix priming and abandon-and-re-prime recovery on ``410 Gone``
    or lost reply, sending best-effort ``{"close": true}`` on disconnect.

- **Table sources (``[[table_source]] wire = true``):**
  - Dispatches ``/api/plugin/table/{tables,schema,rows,record,card}`` to
    ``GET /_mb/table/<plugin>/<kind>/{tables,schema,rows,record,card}`` ONLY
    when the request's ``PluginRuntimeSnapshot`` has remote table sources (i.e.
    trusted local worktrees; pinned Git revisions, mirrors, and untrusted
    sessions receive ``base_snapshot`` and make zero remote backend calls).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import secrets
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final, Literal
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import JSONResponse

from metabrowser.backends.client import BackendClient
from metabrowser.backends.protocol import BackendError, redact_secrets
from metabrowser.content_sniff import SNIFF_PREFIX_BYTES, classify_prefix
from metabrowser.file_kinds import FileContext, classify_file_kind
from metabrowser.gz_io import ArtifactPath
from metabrowser.jsonl_view import (
    _JSONL_PARSE_MAX_BYTES,
    _LARGE_FILE_BYTES,
    _LARGE_FILE_PER_EVENT_RAW,
    _LARGE_FILE_RAW_CAP,
    _MAX_LINE_LEN,
    JsonlParseLimitError,
)
from metabrowser.logutil.parsing import detect_adapter
from metabrowser.paths_safe import _safe_path
from metabrowser.plugin_loader.runtime import (
    BackendManager,
    PluginRuntimeSnapshot,
    RemoteLogAdapterTarget,
)
from metabrowser.projections import _PARSE_CACHE, parse_jsonl_file_cached
from metabrowser.table_source import (
    TableQueryError,
    error_wire,
    parse_table_query,
)

LOG = logging.getLogger(__name__)

LOG_BATCH_LINES: Final[int] = 250
MAX_CONTAINER_ANCESTOR_DEPTH: Final[int] = 8
TableAction = Literal["tables", "schema", "rows", "record", "card"]


def detect_effective_log_adapter(
    sample_lines: Sequence[str],
    runtime: PluginRuntimeSnapshot | None,
) -> tuple[str, RemoteLogAdapterTarget | None]:
    """Return ``(adapter_id, remote_target_or_none)`` with built-ins taking precedence."""
    window = list(sample_lines[:20])
    builtin = detect_adapter(window)
    if builtin != "unknown" or runtime is None:
        return builtin, None
    remote_target = runtime.match_remote_log_adapter(window)
    if remote_target is not None:
        return remote_target.adapter_id, remote_target
    return "unknown", None


def _normalize_remote_events(
    raw_events: Any,
    *,
    adapter_id: str,
    max_per_event_raw: int | None,
) -> list[dict[str, Any]]:
    if not isinstance(raw_events, list):
        raise ValueError("remote log adapter response 'events' must be a list")
    normalized: list[dict[str, Any]] = []
    for item in raw_events:
        if not isinstance(item, dict):
            continue
        raw_val = item.get("raw")
        if isinstance(raw_val, str):
            if max_per_event_raw is not None and len(raw_val) > max_per_event_raw:
                raw_val = raw_val[:max_per_event_raw] + "\n... (truncated)"
            raw_out: Any = {"_text": raw_val}
        elif isinstance(raw_val, dict):
            if max_per_event_raw is not None:
                preview = json.dumps(raw_val)
                if len(preview) > max_per_event_raw:
                    raw_out = {
                        "_truncated": True,
                        "_text": preview[:max_per_event_raw] + "...",
                    }
                else:
                    raw_out = raw_val
            else:
                raw_out = raw_val
        else:
            raw_out = {}
        normalized.append(
            {
                "kind": str(item.get("kind", "system")),
                "summary": str(item.get("summary", "")),
                "adapter": str(item.get("adapter") or adapter_id),
                "ts": item.get("ts"),
                "role": item.get("role"),
                "tool_name": item.get("tool_name"),
                "is_error": bool(item.get("is_error", False)),
                "is_done": bool(item.get("is_done", False)),
                "cost_usd": item.get("cost_usd"),
                "duration_s": item.get("duration_s"),
                "raw": raw_out,
            }
        )
    return normalized


def _read_jsonl_lines_bounded(
    filepath: Path,
) -> tuple[list[str], int, int, int, bool, str, dict[str, int] | None]:
    """Read a JSONL (or ``.jsonl.gz``) file once under the parser byte ceiling."""
    artifact = ArtifactPath(filepath)
    file_size = artifact.disk_size if artifact.is_compressed else artifact.logical_size
    if not artifact.is_compressed and file_size > _JSONL_PARSE_MAX_BYTES:
        raise JsonlParseLimitError(
            f"JSONL content exceeds {_JSONL_PARSE_MAX_BYTES} decompressed bytes"
        )
    large_file = not artifact.is_compressed and file_size > _LARGE_FILE_BYTES
    max_raw_total = _LARGE_FILE_RAW_CAP if artifact.is_compressed or large_file else None

    valid_lines: list[str] = []
    lines_total = 0
    lines_skipped = 0
    raw_parts: list[str] = []
    raw_bytes = 0
    raw_capped = False
    logical_bytes = 0

    with artifact.open_text(errors="replace", max_output_bytes=_JSONL_PARSE_MAX_BYTES) as fh:
        for raw_line in fh:
            logical_bytes += len(raw_line.encode("utf-8", errors="replace"))
            if logical_bytes > _JSONL_PARSE_MAX_BYTES:
                raise JsonlParseLimitError(
                    f"JSONL content exceeds {_JSONL_PARSE_MAX_BYTES} decompressed bytes"
                )
            lines_total += 1
            stripped = raw_line.strip()
            if not stripped:
                continue
            if len(stripped) > _MAX_LINE_LEN:
                lines_skipped += 1
                continue
            valid_lines.append(stripped)
            if not raw_capped:
                try:
                    part = json.dumps(json.loads(stripped), indent=2)
                except (ValueError, RecursionError):
                    part = stripped
                raw_bytes += len(part)
                if max_raw_total is not None and raw_bytes > max_raw_total:
                    raw_capped = True
                else:
                    raw_parts.append(part)

    effective_size = logical_bytes if artifact.is_compressed else file_size
    raw_truncation: dict[str, int] | None = None
    if raw_capped:
        raw_truncation = {
            "cap_bytes": max_raw_total or 0,
            "file_bytes": effective_size,
            "lines_total": lines_total,
            "lines_skipped": lines_skipped,
        }
    return (
        valid_lines,
        effective_size,
        lines_total,
        lines_skipped,
        artifact.is_compressed,
        "\n".join(raw_parts),
        raw_truncation,
    )


async def parse_jsonl_with_remote_adapter_async(
    filepath: Path,
    runtime: PluginRuntimeSnapshot,
    *,
    manager: BackendManager | None = None,
) -> dict[str, Any]:
    """Parse *filepath* via a matching remote ``[[log_adapter]]`` or fall back to built-ins.

    Healthy remote parses are cached in ``_PARSE_CACHE`` under
    ``variant=runtime.overlay_digest``. Degraded fallback parses when a remote
    backend fails are returned with ``degraded=True`` and **never cached**.
    """
    variant = "" if runtime.overlay_digest == "base" else runtime.overlay_digest
    cached = _PARSE_CACHE.read(filepath, variant=variant)
    if cached.hit and cached.value is not None:
        return cached.value
    if cached.absent:
        return {"events": [], "summary": {"total_events": 0}}

    (
        valid_lines,
        effective_size,
        lines_total,
        lines_skipped,
        _is_compressed,
        raw_text,
        raw_truncation,
    ) = await asyncio.to_thread(_read_jsonl_lines_bounded, filepath)

    adapter_id, remote_target = detect_effective_log_adapter(valid_lines[:20], runtime)
    if remote_target is None:
        return await asyncio.to_thread(
            parse_jsonl_file_cached,
            filepath,
            overlay_digest=runtime.overlay_digest,
        )

    client = runtime.backend_clients.get(remote_target.backend_id)
    if client is None:
        fallback = await asyncio.to_thread(
            parse_jsonl_file_cached,
            filepath,
            overlay_digest=runtime.overlay_digest,
            cacheable=False,
        )
        fallback = dict(fallback)
        summary = dict(fallback.get("summary") or {})
        summary["warning"] = (
            f"Remote log adapter '{remote_target.adapter_id}' (backend "
            f"'{remote_target.backend_id}') is unavailable; showing generic JSONL fallback."
        )
        fallback["summary"] = summary
        fallback["degraded"] = True
        return fallback

    large_file = effective_size > _LARGE_FILE_BYTES
    max_per_event_raw = _LARGE_FILE_PER_EVENT_RAW if large_file else None
    target_path = (
        f"/_mb/log-adapter/{quote(remote_target.plugin_name, safe='')}"
        f"/{quote(remote_target.adapter_id, safe='')}/parse"
    )

    all_events: list[dict[str, Any]] = []
    try:
        # Send all lines in one stateless call when small, or chunked with a
        # transient stateless session so multi-batch parsers preserve state across
        # chunks without leaking a session afterward.
        if len(valid_lines) <= LOG_BATCH_LINES:
            status, payload = await client.call_json_extension(
                method="POST",
                target=target_path,
                json_body={"lines": valid_lines, "flush": True},
            )
            if status != 200:
                raise BackendError(f"remote log adapter returned HTTP {status}")
            all_events.extend(
                _normalize_remote_events(
                    payload.get("events"),
                    adapter_id=adapter_id,
                    max_per_event_raw=max_per_event_raw,
                )
            )
        else:
            sid = f"oneshot-{secrets.token_hex(8)}"
            for seq, start in enumerate(range(0, len(valid_lines), LOG_BATCH_LINES)):
                chunk = valid_lines[start : start + LOG_BATCH_LINES]
                is_last = start + LOG_BATCH_LINES >= len(valid_lines)
                status, payload = await client.call_json_extension(
                    method="POST",
                    target=target_path,
                    json_body={
                        "session_id": sid,
                        "seq": seq,
                        "lines": chunk,
                        "flush": is_last,
                        "close": is_last,
                    },
                )
                if status != 200:
                    raise BackendError(f"remote log adapter returned HTTP {status}")
                all_events.extend(
                    _normalize_remote_events(
                        payload.get("events"),
                        adapter_id=adapter_id,
                        max_per_event_raw=max_per_event_raw,
                    )
                )
        if manager is not None:
            manager.record_runtime_success(remote_target.backend_id)
    except (BackendError, ValueError) as exc:
        if manager is not None and isinstance(exc, BackendError):
            manager.record_runtime_error(remote_target.backend_id, exc)
        safe_detail = redact_secrets(f"{type(exc).__name__}: {exc}", ())
        LOG.warning(
            "remote log adapter %s/%s failed for %s: %s",
            remote_target.plugin_name,
            remote_target.adapter_id,
            filepath.name,
            safe_detail,
        )
        # Degraded fallback: compute generic JSONL without caching!
        fallback = await asyncio.to_thread(
            parse_jsonl_file_cached,
            filepath,
            overlay_digest=runtime.overlay_digest,
            cacheable=False,
        )
        fallback = dict(fallback)
        summary = dict(fallback.get("summary") or {})
        summary["warning"] = (
            f"Remote log adapter '{remote_target.adapter_id}' failed ({safe_detail}); "
            "showing generic JSONL fallback."
        )
        fallback["summary"] = summary
        fallback["degraded"] = True
        return fallback

    tool_calls = sum(1 for e in all_events if e["kind"] == "tool_call")
    errors = sum(1 for e in all_events if e["is_error"])
    result_event = next((e for e in reversed(all_events) if e["kind"] == "result"), None)
    summary = {
        "adapter": adapter_id,
        "total_events": len(all_events),
        "tool_calls": tool_calls,
        "errors": errors,
        "cost_usd": result_event["cost_usd"] if result_event else None,
        "duration_s": result_event["duration_s"] if result_event else None,
        "is_done": bool(result_event["is_done"]) if result_event else False,
        "is_error": bool(result_event["is_error"]) if result_event else False,
    }
    if lines_skipped:
        summary["lines_skipped"] = lines_skipped
        summary["lines_total"] = lines_total
    for e in all_events:
        if e["kind"] == "init" and isinstance(e.get("raw"), dict):
            summary["model"] = e["raw"].get("model")
            break

    envelope: dict[str, Any] = {
        "summary": summary,
        "events": all_events,
        "raw_text": raw_text,
        "raw_truncation": raw_truncation,
        "bytes_read": effective_size,
    }
    _PARSE_CACHE.update(filepath, envelope, variant=variant)
    return envelope


# ── Stateful /api/stream remote log session ───────────────────────────────────────────


def _read_prefix_lines(filepath: Path, up_to_cursor: int) -> list[str]:
    if up_to_cursor <= 0:
        return []
    lines: list[str] = []
    with filepath.open("rb") as fh:
        while fh.tell() < up_to_cursor:
            raw_line = fh.readline()
            if not raw_line:
                break
            stripped = raw_line.decode(errors="replace").strip()
            if stripped and len(stripped) <= _MAX_LINE_LEN:
                lines.append(stripped)
    return lines


class RemoteLogStreamSession:
    """Per-SSE-reader stateful remote log adapter cursor with abandon-and-re-prime recovery."""

    def __init__(
        self,
        target: RemoteLogAdapterTarget,
        client: BackendClient,
    ) -> None:
        self.target = target
        self._client = client
        self._endpoint_path = (
            f"/_mb/log-adapter/{quote(target.plugin_name, safe='')}"
            f"/{quote(target.adapter_id, safe='')}/parse"
        )
        self.session_id: str = f"stream-{secrets.token_hex(12)}"
        self.seq: int = 0
        self.reprime_count: int = 0
        self._closed: bool = False

    def _mint_new_session(self) -> None:
        self.session_id = f"stream-{secrets.token_hex(12)}"
        self.seq = 0

    async def prime(
        self,
        filepath: Path,
        up_to_cursor: int,
        *,
        emit_events: bool = False,
    ) -> list[dict[str, Any]]:
        """Prime a fresh backend session with prefix bytes ``[0, up_to_cursor)``."""
        self._mint_new_session()
        prefix_lines = await asyncio.to_thread(_read_prefix_lines, filepath, up_to_cursor)
        if not prefix_lines:
            return []
        collected: list[dict[str, Any]] = []
        for start in range(0, len(prefix_lines), LOG_BATCH_LINES):
            chunk = prefix_lines[start : start + LOG_BATCH_LINES]
            status, payload = await self._client.call_json_extension(
                method="POST",
                target=self._endpoint_path,
                json_body={
                    "session_id": self.session_id,
                    "seq": self.seq,
                    "lines": chunk,
                    "flush": False,
                },
            )
            if status != 200:
                raise BackendError(f"remote log prime returned HTTP {status}")
            self.seq += 1
            if emit_events:
                collected.extend(
                    _normalize_remote_events(
                        payload.get("events"),
                        adapter_id=self.target.adapter_id,
                        max_per_event_raw=None,
                    )
                )
        return collected

    async def parse_lines(
        self,
        lines: list[str],
        *,
        filepath: Path,
        prev_acknowledged_cursor: int,
    ) -> list[dict[str, Any]]:
        """Send *lines* under ``(session_id, seq)``; abandon and re-prime once on 410 or lost reply."""
        if not lines:
            return []
        for attempt in range(2):
            try:
                status, payload = await self._client.call_json_extension(
                    method="POST",
                    target=self._endpoint_path,
                    json_body={
                        "session_id": self.session_id,
                        "seq": self.seq,
                        "lines": lines,
                        "flush": False,
                    },
                )
                if status == 410:
                    raise _SessionExpiredError("backend returned 410 Gone")
                if status != 200:
                    raise BackendError(f"remote log stream returned HTTP {status}")
                self.seq += 1
                return _normalize_remote_events(
                    payload.get("events"),
                    adapter_id=self.target.adapter_id,
                    max_per_event_raw=None,
                )
            except (_SessionExpiredError, BackendError):
                if attempt == 1:
                    raise
                # Abandon old session_id, mint fresh session, re-prime exact
                # acknowledged prefix up to prev_acknowledged_cursor, then retry batch!
                self.reprime_count += 1
                await self.prime(filepath, prev_acknowledged_cursor, emit_events=False)
        raise AssertionError("unreachable")

    async def aclose(self) -> None:
        """Best-effort session close on SSE disconnect so backend frees parser memory promptly."""
        if self._closed or self.seq == 0:
            self._closed = True
            return
        self._closed = True
        with contextlib.suppress(Exception):
            await self._client.call_json_extension(
                method="POST",
                target=self._endpoint_path,
                json_body={
                    "session_id": self.session_id,
                    "seq": self.seq,
                    "lines": [],
                    "close": True,
                },
                timeout_s=1.0,
            )


class _SessionExpiredError(Exception):
    """Internal signal that the remote session returned HTTP 410 Gone."""


# ── Wire-backed [[table_source]] dispatcher ───────────────────────────────────────────


def _classify_worktree_file_with_runtime(
    filepath: Path,
    runtime: PluginRuntimeSnapshot,
) -> str:
    artifact = ArtifactPath(filepath)
    ext = artifact.logical_ext
    prefix: bytes | None = None
    is_bin = False
    try:
        with artifact.open_binary(max_output_bytes=SNIFF_PREFIX_BYTES) as fh:
            prefix = fh.read(SNIFF_PREFIX_BYTES)
        is_bin = classify_prefix(prefix) == "binary"
    except OSError:
        pass

    if is_bin:
        magic = runtime.magic_kind(prefix)
        if magic is not None:
            return magic
        ctx = FileContext(filepath, ext, None)
        claimed = runtime.classify_binary(ctx)
        return claimed or "binary"

    adapter: str | None = None
    if ext in (".jsonl", ".ndjson"):
        try:
            head: list[str] = []
            with artifact.open_text(errors="replace", max_output_bytes=64 * 1024) as fh:
                for line in fh:
                    stripped = line.strip()
                    if stripped:
                        head.append(stripped)
                        if len(head) >= 20:
                            break
            adapter, _ = detect_effective_log_adapter(head, runtime)
        except OSError:
            adapter = None
    ctx = FileContext(filepath, ext, adapter)
    claimed = runtime.classify(ctx)
    return claimed or classify_file_kind(filepath, ext, adapter)


def _resolve_remote_table_target(
    subpath: str,
    runtime: PluginRuntimeSnapshot,
) -> tuple[str, str, str, bool] | None:
    """Resolve *subpath* to ``(backend_id, plugin_name, kind, is_container)`` if remote-owned."""
    if not runtime.remote_table_sources or not subpath:
        return None
    target = _safe_path(subpath)
    if target is not None and target.is_file():
        kind = _classify_worktree_file_with_runtime(target, runtime)
        owner = runtime.remote_table_sources.get(kind)
        if owner is None:
            return None
        backend_id, plugin_name = owner
        return backend_id, plugin_name, kind, kind in runtime.container_kinds

    # Container child path: `<container-file>/<table-segment>`
    parts = subpath.split("/")
    if len(parts) < 2:
        return None
    for cut in range(len(parts) - 1, 0, -1):
        if len(parts) - cut > MAX_CONTAINER_ANCESTOR_DEPTH:
            continue
        prefix = "/".join(parts[:cut])
        ancestor = _safe_path(prefix)
        if ancestor is None:
            continue
        if ancestor.is_dir():
            return None
        if not ancestor.is_file():
            continue
        kind = _classify_worktree_file_with_runtime(ancestor, runtime)
        owner = runtime.remote_table_sources.get(kind)
        if owner is None or kind not in runtime.container_kinds:
            return None
        backend_id, plugin_name = owner
        return backend_id, plugin_name, kind, True
    return None


async def try_proxy_remote_table_request(
    request: Request,
    action: TableAction,
    runtime: PluginRuntimeSnapshot,
    *,
    manager: BackendManager | None = None,
) -> JSONResponse | None:
    """Proxy a table route to a remote ``mb-backend/v1`` table source if *request* targets one.

    Returns ``None`` when the path belongs to a built-in/local table source or when
    *runtime* carries no remote table sources (e.g., pinned Git revisions, mirrors,
    or untrusted sessions).
    """
    if not runtime.remote_table_sources:
        return None
    subpath = request.query_params.get("path", "")
    resolved = await asyncio.to_thread(_resolve_remote_table_target, subpath, runtime)
    if resolved is None:
        return None

    backend_id, plugin_name, kind, is_container = resolved

    # Validate standard table query parameters up front so malformed requests fail
    # identically with 400 `bad_query` before contacting the remote backend.
    try:
        selected = request.query_params.getlist("table")
        if len(selected) > 1 or (selected and not selected[0]):
            raise TableQueryError("table must name one table", param="table")
        if selected and is_container:
            raise TableQueryError(
                "table is addressed in the path for this container source",
                param="table",
            )
        waiting = request.query_params.getlist("wait")
        if waiting:
            raise TableQueryError("wait is only accepted for a folder table source", param="wait")
        if action == "rows":
            parse_table_query(request.query_params.multi_items())
        elif action in ("record", "card") and not request.query_params.get("key", ""):
            raise TableQueryError("key is required", param="key")
    except TableQueryError as exc:
        return JSONResponse(error_wire(subpath, exc), status_code=exc.http_status)

    client = runtime.backend_clients.get(backend_id)
    if client is None:
        return JSONResponse(
            {
                "type": "table_error",
                "path": subpath,
                "code": "backend_unavailable",
                "error": f"plugin backend '{backend_id}' is not connected",
            },
            status_code=502,
            headers={"Cache-Control": "no-store"},
        )

    qs = request.url.query
    target_path = f"/_mb/table/{quote(plugin_name, safe='')}/{quote(kind, safe='')}/{action}" + (
        f"?{qs}" if qs else ""
    )
    try:
        status, payload = await client.call_json_extension(
            method="GET",
            target=target_path,
        )
    except BackendError as exc:
        if manager is not None:
            manager.record_runtime_error(backend_id, exc)
        safe_detail = redact_secrets(f"{type(exc).__name__}: {exc}", ())
        return JSONResponse(
            {
                "type": "table_error",
                "path": subpath,
                "code": "backend_error",
                "error": f"remote table source '{plugin_name}/{kind}' failed: {safe_detail}",
            },
            status_code=502,
            headers={"Cache-Control": "no-store"},
        )

    if manager is not None:
        manager.record_runtime_success(backend_id)
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": "no-store"})


__all__ = [
    "LOG_BATCH_LINES",
    "RemoteLogStreamSession",
    "TableAction",
    "detect_effective_log_adapter",
    "parse_jsonl_with_remote_adapter_async",
    "try_proxy_remote_table_request",
]
