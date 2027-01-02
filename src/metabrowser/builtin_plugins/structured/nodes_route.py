"""Serve a page of immediate children from the shared structured-data model."""

from __future__ import annotations

import asyncio
import json
import math
import re
import sys
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse, Response

from metabrowser.builtin_plugins.structured import parser as _structured_parser
from metabrowser.builtin_plugins.structured.offer import offers_table
from metabrowser.builtin_plugins.structured.parser import STRUCTURED_PARSE_MAX_BYTES
from metabrowser.frontmatter_yaml import (
    FRONTMATTER_MAX_BYTES,
    YAML_MAX_DEPTH,
    json_safe_scalar,
    yaml_parser_mode,
)
from metabrowser.gz_io import COMPRESSED_SUFFIXES
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.paths_safe import register_root_callback
from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ContentReadError,
    ContentRef,
    read_content_window,
    resolve_content,
)
from metabrowser.source import SubjectNotOpenError, get_source_session
from metabrowser.structured_nodes import (
    Format,
    ParsedStructured,
    parse_structured,
    slice_native_structured,
    slice_structured,
)
from metabrowser.structured_text import collapse_yaml_documents

if TYPE_CHECKING:
    from starlette.requests import Request

_INITIAL_PARSE_MAX_BYTES: Final = STRUCTURED_PARSE_MAX_BYTES


def _parse_max_bytes() -> int:
    if STRUCTURED_PARSE_MAX_BYTES != _INITIAL_PARSE_MAX_BYTES:
        return STRUCTURED_PARSE_MAX_BYTES
    structured_mod = sys.modules.get("metabrowser.builtin_plugins.structured")
    if structured_mod is not None:
        mod_limit = getattr(structured_mod, "STRUCTURED_PARSE_MAX_BYTES", _INITIAL_PARSE_MAX_BYTES)
        if mod_limit != _INITIAL_PARSE_MAX_BYTES:
            return int(mod_limit)
    return _structured_parser.STRUCTURED_PARSE_MAX_BYTES


def _is_compressed_ref(ref: ContentRef) -> bool:
    lowered = ref.identity.lower()
    return any(lowered.endswith(suffix) for suffix in COMPRESSED_SUFFIXES)


def _is_uncompressed_oversized(ref: ContentRef, parse_limit: int) -> bool:
    if ref.stored_size is None or ref.stored_size <= parse_limit:
        return False
    return not _is_compressed_ref(ref)


def _format_byte_limit(limit: int) -> str:
    if limit >= 1024 * 1024 and limit % (1024 * 1024) == 0:
        return f"{limit // (1024 * 1024)} MiB"
    if limit >= 1024 * 1024:
        return f"{limit / (1024 * 1024):g} MiB"
    if limit >= 1024 and limit % 1024 == 0:
        return f"{limit // 1024} KiB"
    return f"{limit:,} B"


def _too_large_diagnostic(parse_limit: int) -> str:
    return f"This file exceeds the {_format_byte_limit(parse_limit)} structured parsing limit."


def _clean_parse_diagnostic(parse_error: str) -> str:
    """Strip internal exception class prefix from budget diagnostics shown to readers."""
    safe = str(json_safe_scalar(parse_error))
    for prefix in (
        "BoundedYamlError: ",
        "StructuredDepthError: ",
        "StructuredBudgetError: ",
    ):
        if safe.startswith(prefix):
            return safe.removeprefix(prefix)
    return safe


_MARKDOWN_METADATA_FENCE = re.compile(rb"^---[^\S\r\n]*(?:\r\n|\n|\r)")

# Bounded by measured CPython retained heap (`ParsedStructured.retained_bytes`), not
# raw input bytes. Measured 2026-12-30 with tracemalloc after replacing boxed
# `list[int]` offsets with ASCII `None` / non-ASCII `array("I")`:
#   90 KiB ASCII JSON (7,502 nodes)       -> 2.23 MiB actual (2.38 MiB accounted)
#   91.5 KiB UTF-8 JSON (7,502 nodes)     -> 2.60 MiB actual (2.72 MiB accounted)
#   60 KiB YAML keep_source=False (2,500) -> 0.76 MiB actual (0.79 MiB accounted)
#   60 KiB YAML keep_source=True  (2,500) -> 3.16 MiB actual (3.26 MiB accounted)
_NODES_PARSE_CACHE_MAX_ENTRIES: Final = 16
_NODES_PARSE_CACHE_MAX_BYTES: Final = 16 * 1024 * 1024
_NODES_PARSE_CACHE_MAX_ENTRY_BYTES: Final = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class _CachedStandalone:
    parsed: ParsedStructured | None
    window_bytes: int
    has_more: bool
    offers_table: bool
    fallback_grid: bool
    weight: int


@dataclass(frozen=True, slots=True)
class _CachedFrontmatter:
    status_override: dict[str, Any] | None
    excerpt: bytes
    start: int
    first_line: int
    is_json_grammar: bool
    parsed: ParsedStructured | None
    weight: int


@dataclass(frozen=True, slots=True)
class _CachedFence:
    missing: bool
    excerpt: bytes
    format: Format
    start: int
    first_line: int
    parsed: ParsedStructured | None
    weight: int


type _CacheEntry = _CachedStandalone | _CachedFrontmatter | _CachedFence


class _NodesParseCache:
    """Bounded LRU cache for parsed structured-node trees keyed by content fingerprint."""

    def __init__(
        self,
        *,
        max_entries: int = _NODES_PARSE_CACHE_MAX_ENTRIES,
        max_bytes: int = _NODES_PARSE_CACHE_MAX_BYTES,
        max_entry_bytes: int = _NODES_PARSE_CACHE_MAX_ENTRY_BYTES,
    ) -> None:
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._max_entry_bytes = max_entry_bytes
        self._items: OrderedDict[tuple[object, ...], _CacheEntry] = OrderedDict()
        self._bytes = 0

    def get(self, key: tuple[object, ...]) -> _CacheEntry | None:
        entry = self._items.get(key)
        if entry is not None:
            self._items.move_to_end(key)
        return entry

    def delete(self, key: tuple[object, ...]) -> None:
        removed = self._items.pop(key, None)
        if removed is not None:
            self._bytes -= max(1, removed.weight)

    def put(self, key: tuple[object, ...], entry: _CacheEntry) -> None:
        weight = max(1, entry.weight)
        replaced = self._items.pop(key, None)
        if replaced is not None:
            self._bytes -= max(1, replaced.weight)
        if weight > self._max_entry_bytes:
            return
        self._items[key] = entry
        self._bytes += weight
        while len(self._items) > self._max_entries or self._bytes > self._max_bytes:
            _, dropped = self._items.popitem(last=False)
            self._bytes -= max(1, dropped.weight)

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0


_NODES_PARSE_CACHE = _NodesParseCache()
register_root_callback(_NODES_PARSE_CACHE.clear)


def structured_ref_scope(ref: ContentRef) -> str:
    """Scope a structured cache key or ETag to the active subject and file inode."""
    try:
        subject_identity = get_source_session().subject.identity
    except SubjectNotOpenError:
        subject_identity = ""
    return f"{subject_identity}\0{ref.storage_tag}"


def _slice_parsed_document(
    parsed: ParsedStructured,
    selection: _Selection,
    *,
    presentation: Format | None = None,
    allow_record_tables: bool = True,
) -> dict[str, Any]:
    """Project one addressed node page from an already-parsed ``ParsedStructured``."""
    return slice_structured(
        parsed,
        document=selection.document,
        path=selection.path,
        offset=selection.offset,
        limit=selection.limit,
        depth=selection.depth,
        copy_row=selection.copy_row,
        tree=selection.tree,
        presentation=presentation,
        allow_record_tables=allow_record_tables,
    )


def _excerpt_from_parsed(
    excerpt: bytes,
    parsed: ParsedStructured,
    format: Format,
    start: int,
    first_line: int,
    selection: _Selection,
    *,
    show_source: bool,
    grammar: Format | None = None,
) -> dict[str, Any]:
    response = _slice_parsed_document(
        parsed,
        selection,
        presentation=(grammar or format) if selection.values else None,
        allow_record_tables=False,
    )
    response["record_table"] = False
    response["excerpt"] = {"start_byte": start, "end_byte": start + len(excerpt)}
    summary = response.get("node", {})
    if show_source:
        selected_node = bool(selection.path) or response.get("document_count", 0) > 1
        source_range = summary.get("source_range") if selected_node else None
        source_start = source_range["start_byte"] if source_range else 0
        source_end = source_range["end_byte"] if source_range else len(excerpt)
        if source_range is not None or (not selected_node and response.get("status") != "missing"):
            raw = excerpt[source_start:source_end]
            with suppress(UnicodeDecodeError):
                response["source_text"] = raw.decode("utf-8")
            prefix = excerpt[:source_start]
            response["source_start_line"] = len(re.findall(rb"\r\n|\r|\n", prefix)) + first_line
    nodes = [summary, *(child["node"] for child in response.get("children", []))]
    while nodes:
        node = nodes.pop()
        if source_range := node.get("source_range"):
            source_range["start_byte"] += start
            source_range["end_byte"] += start
        nodes.extend(child["node"] for child in node.get("children", []))
    if "error_byte" in response:
        response["error_byte"] += start
    return response


def _build_frontmatter_cache_entry(
    data: bytes, *, truncated: bool, keep_source: bool
) -> _CachedFrontmatter:
    from frontmatter_format import FmFormatError, fmf_split_frontmatter

    from metabrowser.structured_nodes import projection_byte_limit

    opening = _MARKDOWN_METADATA_FENCE.match(data)
    if opening is None:
        return _CachedFrontmatter(
            status_override={"status": "missing"},
            excerpt=b"",
            start=0,
            first_line=2,
            is_json_grammar=False,
            parsed=None,
            weight=len(data),
        )
    try:
        metadata, _, _ = fmf_split_frontmatter(data.decode("utf-8", "surrogateescape"))
    except FmFormatError:
        return _CachedFrontmatter(
            status_override={
                "status": "too_large" if truncated else "invalid",
                "diagnostic": "Unclosed frontmatter",
            },
            excerpt=b"",
            start=0,
            first_line=2,
            is_json_grammar=False,
            parsed=None,
            weight=len(data),
        )
    if metadata is None:
        return _CachedFrontmatter(
            status_override={"status": "missing"},
            excerpt=b"",
            start=0,
            first_line=2,
            is_json_grammar=False,
            parsed=None,
            weight=len(data),
        )
    excerpt = metadata.encode("utf-8", "surrogateescape")
    is_json_grammar = False
    if len(excerpt) <= projection_byte_limit("yaml") and excerpt.lstrip().startswith(b"{"):
        try:
            json.loads(excerpt)
        except (ValueError, RecursionError):
            pass
        else:
            is_json_grammar = True
    parsed = parse_structured(excerpt, "yaml", keep_source=keep_source)
    return _CachedFrontmatter(
        status_override=None,
        excerpt=excerpt,
        start=opening.end(),
        first_line=2,
        is_json_grammar=is_json_grammar,
        parsed=parsed,
        weight=parsed.retained_bytes + len(excerpt),
    )


def _build_fence_cache_entry(data: bytes, line: int, *, keep_source: bool) -> _CachedFence:
    from metabrowser.markdown_fences import structured_fences

    fence = next((f for f in structured_fences(data) if f.opening_line == line), None)
    if fence is None:
        return _CachedFence(
            missing=True,
            excerpt=b"",
            format="yaml",
            start=0,
            first_line=1,
            parsed=None,
            weight=256,
        )
    excerpt = data[fence.start_byte : fence.end_byte]
    parsed = parse_structured(
        excerpt,
        fence.format,
        keep_source=keep_source and fence.format == "yaml",
    )
    return _CachedFence(
        missing=False,
        excerpt=excerpt,
        format=fence.format,
        start=fence.start_byte,
        first_line=fence.opening_line + 1,
        parsed=parsed,
        weight=parsed.retained_bytes + len(excerpt),
    )


def _build_standalone_cache_entry(
    data: bytes,
    ext: str,
    format: Format,
    *,
    has_more: bool,
    expanded: bool,
    keep_source: bool,
    need_parse: bool,
    allow_table_offer: bool = True,
) -> _CachedStandalone:
    from metabrowser.structured_nodes import projection_byte_limit

    table_offered = offers_table(data, ext) if (has_more and allow_table_offer) else False
    parsed: ParsedStructured | None = None
    fallback_grid = False
    if need_parse or not has_more or (format == "yaml" and not table_offered):
        parsed = parse_structured(
            data,
            format,
            truncated_yaml=has_more,
            expanded_yaml=expanded,
            keep_source=keep_source and format == "yaml",
        )
        error_byte = (
            parsed.invalid_result.get("error_byte") if parsed.invalid_result is not None else None
        )
        if (
            not has_more
            and parsed.invalid_result is not None
            and parsed.invalid_result.get("status") == "invalid"
            and len(data) <= projection_byte_limit(format)
            and isinstance(error_byte, int)
        ):
            fallback_grid = _fallback_grid(data, ext, error_byte)
    return _CachedStandalone(
        parsed=parsed,
        window_bytes=len(data),
        has_more=has_more,
        offers_table=table_offered,
        fallback_grid=fallback_grid,
        weight=parsed.retained_bytes if parsed is not None else 256,
    )


@dataclass(frozen=True)
class _Selection:
    document: int
    path: tuple[str | int, ...]
    offset: int
    limit: int
    depth: int
    copy_row: bool
    tree: bool
    values: bool


def _parse_selection(query: QueryParams) -> _Selection:
    path = json.loads(query.get("node", "[]"))
    if not isinstance(path, list) or any(type(segment) not in (str, int) for segment in path):
        raise ValueError("node must be a JSON array of object keys or array indexes")
    return _Selection(
        document=int(query.get("document", "0")),
        path=tuple(path),
        offset=int(query.get("offset", "0")),
        limit=int(query.get("limit", "50")),
        depth=int(query.get("depth", "1")),
        copy_row=query.get("copy") == "row",
        tree=query.get("tree") == "1",
        values=query.get("presentation") == "values",
    )


def _grid_value(value: object, depth: int = 0) -> bool:
    """Accept ordinary JSON values, excluding type conversions from the typed YAML loader."""
    if depth > YAML_MAX_DEPTH:
        return False
    if type(value) is dict:
        return all(
            type(key) is str and _grid_value(key, depth + 1) and _grid_value(child, depth + 1)
            for key, child in value.items()
        )
    if type(value) is list:
        return all(_grid_value(child, depth + 1) for child in value)
    if type(value) is str:
        value.encode("utf-8")  # The JSON5 reader can return unpaired Unicode surrogates.
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) is int:
        limit = sys.get_int_max_str_digits()
        if limit and value.bit_length() // 3 + 1 > limit:
            try:
                str(value)
            except ValueError:
                return False
        return True
    return value is None or type(value) is bool


def _fallback_grid(data: bytes, ext: str, error_byte: int) -> bool:
    """The existing record grid can display a value without claiming exact row source."""
    from metabrowser.diff.structured_projection import JSONC_MAX_BYTES, SLOW_PARSE_MAX_BYTES
    from metabrowser.frontmatter_yaml import load_bounded_yaml_documents
    from metabrowser.structured_nodes import STRUCTURED_YAML_MAX_NODES

    if not offers_table(data, ext):
        return False
    try:
        if ext == ".json":
            if len(data) > JSONC_MAX_BYTES:
                return False
            import json5

            value: object = json5.loads(data.decode("utf-8"), allow_duplicate_keys=False)
        else:
            # The exact parser stops at the alias token: it cannot use the anchor's
            # source span for this occurrence. Validate expansion and duplicates
            # before offering the value-only grid.
            if data[error_byte : error_byte + 1] != b"*":
                return False
            docs = load_bounded_yaml_documents(
                data.decode("utf-8"),
                max_expanded_size=4 * SLOW_PARSE_MAX_BYTES,
                max_nodes=STRUCTURED_YAML_MAX_NODES,
                typed=True,
            )
            value = collapse_yaml_documents(docs)
        return (
            type(value) is list
            and bool(value)
            and all(type(row) is dict for row in value)
            and _grid_value(value)
        )
    except (ValueError, OverflowError, RecursionError):
        return False


async def read_projection(
    ref: ContentRef, query: QueryParams, *, request: Request | None = None
) -> Response:
    from metabrowser.structured_nodes import projection_byte_limit

    address = {
        "type": "structured_nodes",
        "path": ref.identity,
        "ext": ref.logical_ext,
        "mtime_hash": ref.fingerprint,
        "size": ref.stored_size,
    }
    expected_revision = query.get("mtime_hash")
    if expected_revision is not None and expected_revision != ref.fingerprint:
        return JSONResponse({**address, "status": "changed"}, status_code=409)
    try:
        selection = _parse_selection(query)
        expanded = "values_window" in query
        if expanded and (
            query.getlist("values_window") != ["expanded"]
            or ref.logical_ext not in {".yml", ".yaml"}
            or "frontmatter" in query
            or "fence_line" in query
        ):
            raise ValueError("values_window=expanded selects a standalone YAML file")
        fence_line = int(query["fence_line"]) if "fence_line" in query else None
        if fence_line is not None and (
            ref.logical_ext != ".md" or fence_line < 1 or query.get("frontmatter") == "1"
        ):
            raise ValueError("fence_line selects a positive line in a Markdown body")
    except (ValueError, RecursionError) as exc:
        return JSONResponse(
            {
                **address,
                "status": "bad_request",
                "error": "Could not open this structured selection.",
                "detail": str(exc),
            },
            status_code=400,
        )

    frontmatter = ref.logical_ext == ".md"
    format: Format = "json" if ref.logical_ext == ".json" else "yaml"
    parse_limit = _parse_max_bytes()
    yaml_mode = yaml_parser_mode()
    allow_table_offer = not _is_uncompressed_oversized(ref, parse_limit)
    base_projection_limit = projection_byte_limit(format)
    tier_b_eligible = (
        not frontmatter
        and fence_line is None
        and parse_limit >= 0
        and (format == "json" or yaml_mode == "c-first")
    )
    max_bytes = (
        FRONTMATTER_MAX_BYTES
        if frontmatter
        else min(parse_limit, projection_byte_limit(format, expanded_yaml=expanded))
    )
    if fence_line is not None:
        from metabrowser.markdown_limits import MARKDOWN_DIFF_MAX_BYTES

        max_bytes = MARKDOWN_DIFF_MAX_BYTES
    show_source = query.get("source") == "1"
    scope_tag = structured_ref_scope(ref)
    etag = build_scoped_etag(
        "\0".join(
            (
                "structured-nodes",
                scope_tag,
                ref.identity,
                ref.logical_ext,
                ref.fingerprint,
                str(ref.stored_size),
                json.dumps(list(selection.path), separators=(",", ":")),
                str(selection.document),
                str(selection.offset),
                str(selection.limit),
                str(selection.depth),
                "1" if selection.copy_row else "0",
                "1" if selection.tree else "0",
                "1" if selection.values else "0",
                "1" if expanded else "0",
                "" if fence_line is None else str(fence_line),
                "1" if show_source else "0",
                str(max_bytes),
                str(parse_limit),
                yaml_mode if format == "yaml" else "",
            )
        )
    )
    headers = etag_headers(etag)
    if request is not None and matches_if_none_match(request, etag, wildcard=False):
        if ref.lease is not None:
            ref.lease.require_held()
        return Response(status_code=304, headers=headers)

    if max_bytes < 0:
        if ref.lease is not None:
            ref.lease.require_held()
        return JSONResponse(
            {**address, "status": "too_large", "record_table": False},
            headers=headers,
        )

    reader_id = id(read_content_window)
    want_source = selection.copy_row and (frontmatter or fence_line is not None or format == "yaml")

    def _lookup_key(keep_source: bool) -> tuple[object, ...]:
        if fence_line is not None:
            return (
                "fence",
                scope_tag,
                ref.identity,
                ref.fingerprint,
                fence_line,
                max_bytes,
                keep_source,
                reader_id,
            )
        if frontmatter:
            return (
                "frontmatter",
                scope_tag,
                ref.identity,
                ref.fingerprint,
                max_bytes,
                keep_source,
                reader_id,
            )
        return (
            "file",
            scope_tag,
            ref.identity,
            ref.logical_ext,
            ref.fingerprint,
            expanded,
            max_bytes,
            allow_table_offer,
            keep_source,
            reader_id,
        )

    def _store_cached(entry: _CacheEntry) -> None:
        if want_source:
            # A keep_source=True entry subsumes keep_source=False for the same document.
            _NODES_PARSE_CACHE.delete(_lookup_key(False))
        _NODES_PARSE_CACHE.put(cache_key, entry)

    cache_key = _lookup_key(want_source)
    cached = _NODES_PARSE_CACHE.get(cache_key)
    if cached is None and not want_source:
        # A keep_source=True entry (from an earlier copy=row) also serves normal reads.
        cached = _NODES_PARSE_CACHE.get(_lookup_key(True))

    async def _read_verified_window() -> tuple[bytes, bool] | JSONResponse:
        try:
            window = await read_content_window(ref, max_bytes=max_bytes)
        except ArtifactDecompressionLimitError:
            return JSONResponse({**address, "status": "too_large"}, headers=headers)
        except ArtifactCompressionError as exc:
            return JSONResponse(
                {**address, "status": "invalid", "diagnostic": str(exc)}, headers=headers
            )
        except ContentReadError as exc:
            if exc.http_status == 413:
                return JSONResponse({**address, "status": "too_large"}, headers=headers)
            raise
        if ref.lease is not None:
            ref.lease.require_held()
        else:
            # A filesystem ref captures its fingerprint before its reader opens the path.
            # Refuse a replacement during that read before publishing ranges or copy text.
            after = await resolve_content(ref.identity)
            if after is None or after.fingerprint != ref.fingerprint:
                return JSONResponse({**address, "status": "changed"}, status_code=409)
        return window.data, window.has_more

    if fence_line is not None:
        fence_entry = cached if isinstance(cached, _CachedFence) else None
        if fence_entry is None:
            loaded = await _read_verified_window()
            if isinstance(loaded, JSONResponse):
                return loaded
            data, has_more = loaded
            if has_more:
                return JSONResponse({**address, "status": "too_large"}, headers=headers)
            fence_entry = await asyncio.to_thread(
                _build_fence_cache_entry, data, fence_line, keep_source=want_source
            )
            _store_cached(fence_entry)
        elif ref.lease is not None:
            ref.lease.require_held()
        if fence_entry.missing or fence_entry.parsed is None:
            return JSONResponse({**address, "status": "missing"}, headers=headers)
        projection = await asyncio.to_thread(
            _excerpt_from_parsed,
            fence_entry.excerpt,
            fence_entry.parsed,
            fence_entry.format,
            fence_entry.start,
            fence_entry.first_line,
            selection,
            show_source=show_source,
        )
        projection["format"] = fence_entry.format
        if ref.lease is not None:
            ref.lease.require_held()
        return JSONResponse({**address, **projection}, headers=headers)

    if frontmatter:
        fm_entry = cached if isinstance(cached, _CachedFrontmatter) else None
        if fm_entry is None:
            loaded = await _read_verified_window()
            if isinstance(loaded, JSONResponse):
                return loaded
            data, has_more = loaded
            fm_entry = await asyncio.to_thread(
                _build_frontmatter_cache_entry,
                data,
                truncated=has_more,
                keep_source=want_source,
            )
            _store_cached(fm_entry)
        elif ref.lease is not None:
            ref.lease.require_held()
        if fm_entry.status_override is not None or fm_entry.parsed is None:
            return JSONResponse(
                {**address, **(fm_entry.status_override or {"status": "missing"})},
                headers=headers,
            )
        grammar: Format = (
            "json" if ((show_source or selection.values) and fm_entry.is_json_grammar) else "yaml"
        )
        projection = await asyncio.to_thread(
            _excerpt_from_parsed,
            fm_entry.excerpt,
            fm_entry.parsed,
            "yaml",
            fm_entry.start,
            fm_entry.first_line,
            selection,
            show_source=show_source,
            grammar=grammar,
        )
        if show_source and grammar == "json" and projection.get("status") == "ready":
            projection["format"] = grammar
        if ref.lease is not None:
            ref.lease.require_held()
        return JSONResponse({**address, **projection}, headers=headers)

    tier_b_fallback_diagnostic: str | None = None
    tier_b_failed_budget = False

    async def _serve_tier_b() -> JSONResponse | None:
        """Serve standalone files past Tier A via the shared ``_PAYLOAD_CACHE`` lazy adapter.

        Returns ``None`` only for YAML files that exceeded full-file bounds so the caller
        can fall back to Tier A's bounded prefix-window preview (with ``values_window=expanded``).
        """
        nonlocal tier_b_fallback_diagnostic, tier_b_failed_budget
        from metabrowser.builtin_plugins import structured as _structured_pkg

        explicit_limit = parse_limit if parse_limit != _structured_pkg._parse_max_bytes() else None
        try:
            payload = await _structured_pkg.load_structured_payload(
                ref, serialize=False, parse_limit=explicit_limit
            )
        except _structured_pkg._ContentChangedError:
            return JSONResponse({**address, "status": "changed"}, status_code=409)
        if payload.truncated:
            tier_b_failed_budget = True
            tier_b_fallback_diagnostic = _too_large_diagnostic(parse_limit)
            if format == "yaml":
                return None
            if ref.lease is not None:
                ref.lease.require_held()
            return JSONResponse(
                {
                    **address,
                    "status": "too_large",
                    "record_table": False,
                    "diagnostic": tier_b_fallback_diagnostic,
                },
                headers=headers,
            )
        if payload.parse_error is not None:
            if payload.over_budget:
                tier_b_failed_budget = True
                tier_b_fallback_diagnostic = _clean_parse_diagnostic(payload.parse_error)
                if format == "yaml":
                    return None
                if ref.lease is not None:
                    ref.lease.require_held()
                return JSONResponse(
                    {
                        **address,
                        "status": "too_large",
                        "record_table": False,
                        "diagnostic": tier_b_fallback_diagnostic,
                    },
                    headers=headers,
                )
            if ref.lease is not None:
                ref.lease.require_held()
            return JSONResponse(
                {
                    **address,
                    "status": "invalid",
                    "diagnostic": str(json_safe_scalar(payload.parse_error)),
                },
                headers=headers,
            )
        projection = await asyncio.to_thread(
            slice_native_structured,
            payload.parsed,
            format,
            document=selection.document,
            path=selection.path,
            offset=selection.offset,
            limit=selection.limit,
            depth=selection.depth,
            copy_row=selection.copy_row,
            tree=selection.tree,
            presentation=format if selection.values else None,
        )
        if ref.lease is not None:
            ref.lease.require_held()
        return JSONResponse({**address, **projection}, headers=headers)

    # Uncompressed standalone files past Tier A's exact-span limit:
    # - JSON above `parse_limit` (8 MiB): refuse cleanly without reading disk.
    # - JSON or C-first YAML in (Tier A, parse_limit]: serve directly via Tier B
    #   (`load_structured_payload` shared `_PAYLOAD_CACHE`) with zero duplicate read/parse.
    is_compressed = _is_compressed_ref(ref)
    if not is_compressed and ref.stored_size is not None:
        if ref.stored_size > parse_limit and format == "json":
            if ref.lease is not None:
                ref.lease.require_held()
            return JSONResponse(
                {
                    **address,
                    "status": "too_large",
                    "record_table": False,
                    "diagnostic": _too_large_diagnostic(parse_limit),
                },
                headers=headers,
            )
        if tier_b_eligible and base_projection_limit < ref.stored_size <= parse_limit:
            tier_b_response = await _serve_tier_b()
            if tier_b_response is not None:
                return tier_b_response
    elif tier_b_eligible and cached is None:
        # Compressed (or unknown-size) file: reuse an existing Tier B payload cache hit
        # without re-reading disk when the previously parsed content was past Tier A.
        existing_payload = _structured_parser.lookup_structured_payload(
            ref.identity, ref.logical_ext, ref.fingerprint, scope=scope_tag
        )
        if (
            existing_payload is not None
            and not existing_payload.truncated
            and existing_payload.source_bytes > base_projection_limit
            and existing_payload.source_bytes <= parse_limit
            and (
                format != "yaml"
                or existing_payload.yaml_mode is None
                or existing_payload.yaml_mode == yaml_mode
            )
        ):
            tier_b_response = await _serve_tier_b()
            if tier_b_response is not None:
                return tier_b_response

    effective_allow_table_offer = allow_table_offer and not tier_b_failed_budget
    standalone = cached if isinstance(cached, _CachedStandalone) else None
    preloaded_window: tuple[bytes, bool] | None = None
    if standalone is None or (
        standalone.parsed is None and standalone.has_more and format == "yaml" and selection.path
    ):
        loaded = await _read_verified_window()
        if isinstance(loaded, JSONResponse):
            return loaded
        data, has_more = loaded
        # Compressed (or unknown-size) file whose decompressed payload exceeded Tier A:
        # try Tier B up to `parse_limit` before falling back to partial YAML preview.
        if has_more and tier_b_eligible and (is_compressed or ref.stored_size is None):
            tier_b_response = await _serve_tier_b()
            if tier_b_response is not None:
                return tier_b_response
            effective_allow_table_offer = allow_table_offer and not tier_b_failed_budget
            preloaded_window = (data, has_more)
        standalone = await asyncio.to_thread(
            _build_standalone_cache_entry,
            preloaded_window[0] if preloaded_window is not None else data,
            ref.logical_ext,
            format,
            has_more=preloaded_window[1] if preloaded_window is not None else has_more,
            expanded=expanded,
            keep_source=want_source,
            need_parse=bool(selection.path) and format == "yaml",
            allow_table_offer=effective_allow_table_offer,
        )
        if not tier_b_failed_budget:
            _store_cached(standalone)
    elif ref.lease is not None:
        ref.lease.require_held()

    # Beyond the exact-range parser's budget (e.g. forced METABROWSER_PURE_YAML=1 or
    # files above parse_limit), keep the record grid offer when the bounded prefix found
    # a record list and the full file fits the parse cap.
    if standalone.has_more:
        record_table = (
            (not selection.path) and standalone.offers_table and effective_allow_table_offer
        )
        if record_table or format != "yaml":
            body: dict[str, Any] = {
                **address,
                "status": "too_large",
                "record_table": record_table,
            }
            if not record_table:
                if tier_b_fallback_diagnostic is not None:
                    body["diagnostic"] = tier_b_fallback_diagnostic
                elif not allow_table_offer:
                    body["diagnostic"] = _too_large_diagnostic(parse_limit)
            return JSONResponse(body, headers=headers)
    assert standalone.parsed is not None
    projection = await asyncio.to_thread(
        _slice_parsed_document,
        standalone.parsed,
        selection,
        presentation=format if selection.values else None,
    )
    if projection.get("preview"):
        projection["window_bytes"] = standalone.window_bytes
        if (
            standalone.has_more
            and not expanded
            and max_bytes < min(parse_limit, projection_byte_limit("yaml", expanded_yaml=True))
        ):
            projection["can_load_more"] = True
    if projection.get("status") == "too_large" and "diagnostic" not in projection:
        if tier_b_fallback_diagnostic is not None:
            projection["diagnostic"] = tier_b_fallback_diagnostic
        elif not allow_table_offer:
            projection["diagnostic"] = _too_large_diagnostic(parse_limit)
    if (
        standalone.fallback_grid
        and projection["status"] == "invalid"
        and not selection.path
        and selection.document == selection.offset == 0
        and not selection.copy_row
        and not selection.tree
        and not show_source
    ):
        projection["record_table"] = True
    if ref.lease is not None:
        ref.lease.require_held()
    return JSONResponse({**address, **projection}, headers=headers)
