"""Provisional Python helpers for installed Metabrowser plugin sidekicks.

Plugin data hooks run inside the Metabrowser server process. They need the
same served-root containment, transparent artifact reads, log-adapter
detection, and cache lifecycle as built-in handlers. This module exposes that
small 0.x contract without requiring plugins to import private implementation
names. Names can evolve before 1.0, with release notes documenting changes.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from metabrowser import jsonl_view
from metabrowser.directory_content import (
    DirectoryEntry,
    DirectoryListing,
    DirectoryRef,
    resolve_content_directory,
)
from metabrowser.events import PLUGIN_EVENT_MAX_BYTES
from metabrowser.follow_file import (
    ANCHOR_BYTES as FOLLOW_ANCHOR_BYTES,
)
from metabrowser.follow_file import (
    PAGE_BYTES as FOLLOW_PAGE_BYTES,
)
from metabrowser.follow_file import (
    FollowChangedError,
    FollowLine,
    FollowPage,
    open_follow_file,
    read_live_file,
)
from metabrowser.gz_io import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
)
from metabrowser.inventory_engine.contract import canonical_inventory_path
from metabrowser.jsonl_view import JsonlParseLimitError
from metabrowser.logutil.parsing import (
    LogEvent,
    LogParser,
    create_parser,
    detect_adapter,
    register_log_adapter,
    registered_log_adapters,
)
from metabrowser.paths_safe import (
    _relativize,
    _safe_path,
    _safe_path_from_identity,
    register_root_callback,
)
from metabrowser.plugin_loader.availability import PluginAvailability
from metabrowser.plugin_sqlite import (
    DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES,
    PluginSqliteStore,
    open_plugin_sqlite,
    scan_plugin_sqlite_versions,
)
from metabrowser.plugin_subprocess import (
    BoundedToolResult,
    ToolErrorCode,
    ToolExecutionError,
    run_bounded_tool,
    stream_bounded_tool_lines,
)
from metabrowser.projections import extract_agent_charts_cached
from metabrowser.source import (
    MAX_CONTAINER_INNER_DEPTH,
    ContentReadError,
    ContentRef,
    ContentStat,
    ContentUnavailableError,
    ContentWindow,
    SourceCapabilities,
    UnsupportedSourceCapabilityError,
    open_content,
    read_content_window,
    require_filesystem_hooks,
    require_source_capability,
    resolve_content,
    resolve_content_container,
    source_capabilities,
    stat_content,
)
from metabrowser.storage_lease import bound_cache_worker
from metabrowser.table_source import (
    MAX_SAFE_INTEGER,
    TABLE_CARD_MAX_FIELDS,
    TABLE_CELL_PREVIEW_CHARS,
    TABLE_PAGE_CELLS_MAX,
    TABLE_PAGE_ROWS_DEFAULT,
    TABLE_PAGE_ROWS_MAX,
    TABLE_RECORD_VALUE_BYTES,
    TABLE_REQUEST_DEADLINE_SECONDS,
    TABLE_TOKEN_MAX_CHARS,
    BackrefCount,
    Budget,
    Cell,
    FieldRef,
    FieldType,
    Filter,
    FilterOp,
    FolderTableHandle,
    FolderTableSourceAdapter,
    Order,
    PageReason,
    RecordNotFoundError,
    RefFilter,
    SourceUnreadableError,
    TableCard,
    TableField,
    TableGroup,
    TableHandle,
    TableInfo,
    TableNotFoundError,
    TablePage,
    TableQuery,
    TableQueryError,
    TableRecord,
    TableRow,
    TableSchema,
    TableSource,
    TableSourceAdapter,
    TableSourceError,
    blob_cell,
    coerce_filter_value,
    content_generation,
    cut_utf8,
    decode_cursor,
    decode_key,
    encode_cursor,
    encode_key,
    integer_cell,
    page_columns,
    page_row_limit,
    parse_position_key,
    parse_positional_cursor,
    position_key,
    positional_cursor,
    real_cell,
    stat_generation,
    stat_result_generation,
    stored_cell,
    text_cell,
)
from metabrowser.tool_install import Remedy

if TYPE_CHECKING:
    from starlette.applications import Starlette
    from starlette.requests import Request


class GuestSqliteError(Exception):
    """A read against an external SQLite database through the isolated reader pool failed."""

    def __init__(self, state: str, message: str, *, detail: str = "") -> None:
        super().__init__(message)
        self.state = state
        self.detail = detail


@dataclass(frozen=True, slots=True)
class GuestSqliteStatement:
    """One bounded read-only SQL statement executed inside an isolated guest reader process."""

    sql: str
    params: tuple[object, ...] = ()
    max_rows: int | None = None
    continue_on_error: bool = False


@dataclass(frozen=True, slots=True)
class GuestSqliteResult:
    """Result of one statement from :func:`query_guest_sqlite`."""

    ok: bool
    rows: tuple[tuple[object, ...], ...] = ()
    truncated: bool = False
    state: str | None = None
    error: str | None = None


def query_guest_sqlite(
    path: Path,
    statements: Sequence[GuestSqliteStatement],
    *,
    timeout_seconds: float = 15.0,
    value_max_bytes: int | None = None,
    opcodes: int | None = None,
    subject: str | None = None,
) -> tuple[GuestSqliteResult, ...]:
    """Execute read-only SQL *statements* on external SQLite file *path* in a reader subprocess.

    Runs through :mod:`metabrowser.sqlite_readers` so the server process never holds a
    SQLite connection or POSIX lock on another application's database. Refuses symlinks
    on *path* and its sidecars, applies read-only authorizer and memory/opcode/deadline
    bounds, and raises :class:`GuestSqliteError` on refusal, damage, or timeout.
    """
    from metabrowser import sqlite_access, sqlite_readers

    if not statements:
        return ()
    pool = sqlite_readers.reader_pool()
    if subject is None:
        try:
            subject = str(served_root())
        except (RuntimeError, UnsupportedSourceCapabilityError):
            subject = str(path.parent)
    deadline = time.monotonic() + max(0.1, float(timeout_seconds))
    effective_value_max = (
        sqlite_access.GUEST_QUERY_VALUE_MAX_BYTES if value_max_bytes is None else value_max_bytes
    )
    effective_opcodes = sqlite_access.GUEST_QUERY_OPCODE_BUDGET if opcodes is None else opcodes
    payload = [
        {
            "sql": stmt.sql,
            "params": list(stmt.params),
            "max_rows": (
                sqlite_access.GUEST_QUERY_MAX_ROWS if stmt.max_rows is None else stmt.max_rows
            ),
            "continue_on_error": stmt.continue_on_error,
        }
        for stmt in statements
    ]
    try:
        with pool.scratch() as scratch:
            raw = pool.call(
                "readonly_query",
                {
                    "path": str(path),
                    "scratch": str(scratch),
                    "statements": payload,
                    "value_max_bytes": effective_value_max,
                    "opcodes": effective_opcodes,
                },
                deadline=deadline,
                subject=subject,
            )
    except sqlite_access.SqliteAccessError as exc:
        raise GuestSqliteError(exc.state, str(exc), detail=exc.detail) from exc
    if not isinstance(raw, list) or len(raw) != len(statements):
        raise GuestSqliteError("reader_stopped", "The database reader returned an invalid reply.")
    out: list[GuestSqliteResult] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise GuestSqliteError("reader_stopped", "The database reader returned an invalid row.")
        ok = bool(entry.get("ok"))
        rows_raw = entry.get("rows") or []
        rows = tuple(tuple(row) for row in rows_raw if isinstance(row, list))
        out.append(
            GuestSqliteResult(
                ok=ok,
                rows=rows,
                truncated=bool(entry.get("truncated")),
                state=str(entry["state"]) if isinstance(entry.get("state"), str) else None,
                error=str(entry["error"]) if isinstance(entry.get("error"), str) else None,
            )
        )
    return tuple(out)


def publish_plugin_event(
    plugin: str,
    topic: str,
    payload: Mapping[str, object],
    *,
    app: Starlette | None = None,
) -> bool:
    """Publish a compact coalesced plugin invalidation onto the shared ``/api/events`` bus.

    Safe to call from worker threads or request handlers. Returns ``True`` when queued
    for delivery to at least one connected browser and ``False`` when no event bus or
    client connection is active. Raises ``ValueError`` for an invalid plugin name, topic,
    or oversized/non-JSON payload (bounded by :data:`PLUGIN_EVENT_MAX_BYTES`).
    """
    from metabrowser.events_route import publish_plugin_event as _publish

    return _publish(plugin, topic, payload, app=app)


def prewarm_markdown_worker() -> None:
    """Start the shared inert-Markdown child ahead of fragment renders when serving pages.

    Non-blocking and safe to call from synchronous plugin data-hook threads. A no-op
    outside ``metab serve`` so one-shot ``metab api`` commands never spawn the child.
    """
    from metabrowser.diff.markdown_projection_worker import start_for_pages

    start_for_pages()


def build_scoped_etag(identity: str) -> str:
    """Build a strong RFC 7232 ETag scoped to this build and *identity*."""
    from metabrowser.http_caching import build_scoped_etag as _build

    return _build(identity)


def etag_headers(etag: str) -> dict[str, str]:
    """Return ``ETag`` and ``Cache-Control: no-cache`` headers for *etag*."""
    from metabrowser.http_caching import etag_headers as _headers

    return _headers(etag)


def matches_if_none_match(request: Request, etag: str) -> bool:
    """Return True when *request*'s ``If-None-Match`` header matches *etag*."""
    from metabrowser.http_caching import matches_if_none_match as _matches

    return _matches(request, etag)


def resolve_path(requested: str) -> Path | None:
    """Resolve a canonical inventory path without allowing traversal.

    An empty string returns the served root. A successful result may be a file
    or directory; use :func:`resolve_directory` when a directory is required.
    Filesystem-only: a non-filesystem subject raises
    :class:`UnsupportedSourceCapabilityError`.
    """
    require_filesystem_hooks()
    return _safe_path_from_identity(requested)


def resolve_directory(requested: str) -> Path | None:
    """Resolve a served-root-relative directory without allowing traversal."""
    target = resolve_path(requested)
    return target if target is not None and target.is_dir() else None


def relativize_path(raw: str | None) -> str | None:
    """Convert an absolute path under the served root to its client path."""
    relative = _relativize(raw)
    return canonical_inventory_path(relative) if relative else relative


def served_root() -> Path:
    """The folder this server is serving.

    Hooks that reason about the tree as a whole — a repository, an
    archive — need the root itself, which ``resolve_path("")`` also
    returns; this name says why the caller wants it.
    Filesystem-only: a non-filesystem subject raises
    :class:`UnsupportedSourceCapabilityError`.
    """
    require_filesystem_hooks()
    root = _safe_path("")
    if root is None:  # pragma: no cover - the served root always resolves
        raise RuntimeError("served root is unavailable")
    return root


def jsonl_parse_max_bytes() -> int:
    """The decompressed-byte ceiling of one JSONL parse.

    ``parse_jsonl_bytes`` and the chart extractors raise :class:`JsonlParseLimitError`
    past it, so a hook reading a log reads at most this many bytes. Read at call time,
    because the limit is a module constant tests lower.
    """
    return jsonl_view._JSONL_PARSE_MAX_BYTES


def extract_agent_charts_bytes(data: bytes) -> dict[str, Any]:
    """The agent-log chart projection of JSONL bytes, as the Charts view draws it.

    Raises :class:`JsonlParseLimitError` past :func:`jsonl_parse_max_bytes`. Blocking:
    call it off the event loop.
    """
    from metabrowser import charts

    return charts.extract_agent_charts_bytes(data)


def lookup_agent_charts(identity: str, fingerprint: str) -> dict[str, Any] | None:
    """A chart projection remembered for *identity* at *fingerprint*, or ``None``.

    *fingerprint* is the one :func:`resolve_content` reports, which changes exactly
    when the content can have, so a hook may consult this before reading the content.
    """
    from metabrowser import charts

    return charts.lookup_agent_charts(identity, fingerprint)


def remember_agent_charts(identity: str, fingerprint: str, payload: dict[str, Any]) -> None:
    """Remember a chart projection for :func:`lookup_agent_charts`."""
    from metabrowser import charts

    charts.remember_agent_charts(identity, fingerprint, payload)


class PluginCacheUnavailableError(Exception):
    """No owner-only plugin cache directory can be made. ``str()`` names no path."""


# The manifest's ``name`` pattern (``PluginManifest.name`` in plugin_loader/manifest.py),
# so a cache directory's name is always a plugin name and never a path.
_PLUGIN_NAME = re.compile(r"[a-z][a-z0-9_-]*")


def plugin_cache_directory(plugin_name: str) -> Path:
    """Create or verify the owner-only cache directory of one plugin, and return it.

    The directory is ``plugins/<plugin_name>`` under the application cache root
    (``METABROWSER_CACHE_DIR``, ``XDG_CACHE_HOME/metabrowser``, or
    ``~/.cache/metabrowser``). A plugin keys what it stores by what it was computed
    from, so a stale or missing entry is recomputed. The runtime retains the shared
    cache lease after this call, including while the plugin is idle. Raises
    ``ValueError`` for a name that is not a plugin name, and
    :class:`PluginCacheUnavailableError` when no cache root is configured or it cannot
    be kept owner-only. Blocking: call it off the event loop.
    """
    if not _PLUGIN_NAME.fullmatch(plugin_name):
        raise ValueError(f"not a plugin name: {plugin_name!r}")
    # Imported here: a bare ``import metabrowser`` does not otherwise load the storage
    # helpers, and the CLI's startup-import tests hold it to that.
    from metabrowser.cache.layout import FutureLayoutFormatError, LayoutError, open_plugin_cache
    from metabrowser.home import (
        PrivateStorageError,
        StorageDirectoryError,
        application_cache,
        ensure_private_directory,
    )

    try:
        home = application_cache()
        open_plugin_cache(home)
        return ensure_private_directory(home, f"plugins/{plugin_name}")
    except (
        FutureLayoutFormatError,
        LayoutError,
        PrivateStorageError,
        StorageDirectoryError,
    ) as exc:
        raise PluginCacheUnavailableError(str(exc)) from exc
    except OSError as exc:
        raise PluginCacheUnavailableError("could not open the plugin cache directory") from exc


__all__ = [
    "ArtifactCompressionError",
    "ArtifactDecompressionLimitError",
    "ArtifactDecompressionTimeoutError",
    "ArtifactPath",
    "BackrefCount",
    "BoundedToolResult",
    "Budget",
    "Cell",
    "ContentReadError",
    "ContentRef",
    "DirectoryEntry",
    "DirectoryListing",
    "DirectoryRef",
    "ContentStat",
    "ContentUnavailableError",
    "ContentWindow",
    "DEFAULT_PLUGIN_SQLITE_VALUE_MAX_BYTES",
    "FieldRef",
    "FieldType",
    "Filter",
    "FilterOp",
    "FolderTableHandle",
    "FolderTableSourceAdapter",
    "FOLLOW_ANCHOR_BYTES",
    "FOLLOW_PAGE_BYTES",
    "FollowChangedError",
    "FollowLine",
    "FollowPage",
    "GuestSqliteError",
    "GuestSqliteResult",
    "GuestSqliteStatement",
    "JsonlParseLimitError",
    "PLUGIN_EVENT_MAX_BYTES",
    "PluginAvailability",
    "PluginCacheUnavailableError",
    "PluginSqliteStore",
    "LogEvent",
    "LogParser",
    "MAX_CONTAINER_INNER_DEPTH",
    "MAX_SAFE_INTEGER",
    "Order",
    "PageReason",
    "RecordNotFoundError",
    "RefFilter",
    "Remedy",
    "SourceCapabilities",
    "SourceUnreadableError",
    "TABLE_CARD_MAX_FIELDS",
    "TABLE_CELL_PREVIEW_CHARS",
    "TABLE_PAGE_CELLS_MAX",
    "TABLE_PAGE_ROWS_DEFAULT",
    "TABLE_PAGE_ROWS_MAX",
    "TABLE_RECORD_VALUE_BYTES",
    "TABLE_REQUEST_DEADLINE_SECONDS",
    "TABLE_TOKEN_MAX_CHARS",
    "TableCard",
    "TableField",
    "TableGroup",
    "TableHandle",
    "TableInfo",
    "TableNotFoundError",
    "TablePage",
    "TableQuery",
    "TableQueryError",
    "TableRecord",
    "TableRow",
    "TableSchema",
    "TableSource",
    "TableSourceAdapter",
    "TableSourceError",
    "ToolErrorCode",
    "ToolExecutionError",
    "UnsupportedSourceCapabilityError",
    "blob_cell",
    "bound_cache_worker",
    "build_scoped_etag",
    "coerce_filter_value",
    "content_generation",
    "create_parser",
    "cut_utf8",
    "decode_cursor",
    "decode_key",
    "detect_adapter",
    "encode_cursor",
    "encode_key",
    "etag_headers",
    "extract_agent_charts_cached",
    "integer_cell",
    "matches_if_none_match",
    "open_content",
    "open_follow_file",
    "open_plugin_sqlite",
    "scan_plugin_sqlite_versions",
    "page_columns",
    "page_row_limit",
    "parse_position_key",
    "parse_positional_cursor",
    "position_key",
    "positional_cursor",
    "extract_agent_charts_bytes",
    "jsonl_parse_max_bytes",
    "lookup_agent_charts",
    "plugin_cache_directory",
    "prewarm_markdown_worker",
    "publish_plugin_event",
    "query_guest_sqlite",
    "read_content_window",
    "read_live_file",
    "real_cell",
    "register_log_adapter",
    "registered_log_adapters",
    "remember_agent_charts",
    "require_source_capability",
    "register_root_callback",
    "relativize_path",
    "resolve_content",
    "resolve_content_directory",
    "resolve_content_container",
    "resolve_directory",
    "resolve_path",
    "run_bounded_tool",
    "served_root",
    "source_capabilities",
    "stat_content",
    "stat_generation",
    "stat_result_generation",
    "stored_cell",
    "stream_bounded_tool_lines",
    "text_cell",
]
