"""Serve a page of immediate children from the shared structured-data model."""

from __future__ import annotations

import asyncio
import codecs
import json
import math
import re
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass
from itertools import islice
from typing import TYPE_CHECKING, Any, Final

from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse, Response

from metabrowser.builtin_plugins.structured.offer import offers_table
from metabrowser.builtin_plugins.structured.parser import STRUCTURED_PARSE_MAX_BYTES
from metabrowser.frontmatter_yaml import FRONTMATTER_MAX_BYTES, YAML_MAX_DEPTH
from metabrowser.http_caching import build_scoped_etag, etag_headers, matches_if_none_match
from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ContentReadError,
    ContentRef,
    read_content_window,
    resolve_content,
)

if TYPE_CHECKING:
    from starlette.requests import Request

    from metabrowser.structured_nodes import Format, _Value

_MARKDOWN_METADATA_FENCE = re.compile(rb"^---[^\S\r\n]*(?:\r\n|\n|\r)")

_NODES_PARSE_CACHE_MAX_ENTRIES: Final = 16
_NODES_PARSE_CACHE_MAX_BYTES: Final = 4 * 1024 * 1024
_NODES_PARSE_CACHE_MAX_ENTRY_BYTES: Final = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class _ParsedDocument:
    """One parsed JSON/YAML document tree, reusable across node expansions."""

    invalid_result: dict[str, Any] | None = None
    text: str = ""
    offsets: list[int] | None = None
    docs: list[_Value] | None = None
    truncated_yaml: bool = False
    partial_collection: str | None = None
    weight: int = 0


@dataclass(frozen=True, slots=True)
class _CachedStandalone:
    parsed: _ParsedDocument | None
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
    parsed: _ParsedDocument | None
    weight: int


@dataclass(frozen=True, slots=True)
class _CachedFence:
    missing: bool
    excerpt: bytes
    format: Format
    start: int
    first_line: int
    parsed: _ParsedDocument | None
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

    def put(self, key: tuple[object, ...], entry: _CacheEntry) -> None:
        weight = max(1, entry.weight)
        if weight > self._max_entry_bytes:
            return
        replaced = self._items.pop(key, None)
        if replaced is not None:
            self._bytes -= max(1, replaced.weight)
        self._items[key] = entry
        self._bytes += weight
        while len(self._items) > self._max_entries or self._bytes > self._max_bytes:
            _, dropped = self._items.popitem(last=False)
            self._bytes -= max(1, dropped.weight)

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0


_NODES_PARSE_CACHE = _NodesParseCache()


def _parse_document(
    data: bytes,
    format: Format,
    *,
    truncated_yaml: bool = False,
    expanded_yaml: bool = False,
    keep_source: bool = False,
) -> _ParsedDocument:
    """Run the decode + offset-table + parse prefix of ``project_structured`` once."""
    from ruamel.yaml.composer import MaxDepthExceededError
    from ruamel.yaml.error import MarkedYAMLError, YAMLError

    from metabrowser.frontmatter_yaml import _NodeBudgetError
    from metabrowser.structured_nodes import (
        _json,
        _Refusal,
        _yaml,
        _yaml_preview_boundary,
        projection_byte_limit,
    )

    if len(data) > projection_byte_limit(format, expanded_yaml=expanded_yaml):
        return _ParsedDocument(
            invalid_result={
                "status": "too_large",
                "diagnostic": "Projection input exceeds its budget",
            },
            weight=len(data),
        )
    unavailable = {"status": "too_large", "preview": True, "record_table": False}
    partial_collection = None
    try:
        text = codecs.getincrementaldecoder("utf-8")().decode(data, final=not truncated_yaml)
        if truncated_yaml:
            boundary = _yaml_preview_boundary(text) if format == "yaml" else None
            if boundary is None:
                return _ParsedDocument(invalid_result=unavailable, weight=len(data))
            cut, partial_collection = boundary
            text = text[:cut]
    except UnicodeDecodeError as exc:
        return _ParsedDocument(
            invalid_result={
                "status": "invalid",
                "diagnostic": "Invalid UTF-8",
                "error_byte": exc.start,
            },
            weight=len(data),
        )
    except (YAMLError, AssertionError, ValueError, RecursionError):
        return _ParsedDocument(invalid_result=unavailable, weight=len(data))

    offsets = [0]
    for char in text:
        offsets.append(offsets[-1] + len(char.encode("utf-8")))
    try:
        docs = (
            [_json(text, len(data))] if format == "json" else _yaml(text, keep_source=keep_source)
        )
    except _Refusal as exc:
        return _ParsedDocument(
            invalid_result={
                "status": "too_large" if exc.budget else "invalid",
                "diagnostic": str(exc),
                "error_byte": offsets[exc.position],
            },
            weight=len(data),
        )
    except (_NodeBudgetError, MaxDepthExceededError, RecursionError):
        if expanded_yaml and not truncated_yaml and format == "yaml":
            return _parse_document(
                data,
                format,
                truncated_yaml=True,
                expanded_yaml=True,
                keep_source=keep_source,
            )
        return _ParsedDocument(
            invalid_result={
                "status": "too_large",
                "diagnostic": "Projection exceeds its node or depth budget",
            },
            weight=len(data),
        )
    except json.JSONDecodeError as exc:
        return _ParsedDocument(
            invalid_result={
                "status": "invalid",
                "diagnostic": exc.msg,
                "error_byte": offsets[exc.pos],
            },
            weight=len(data),
        )
    except MarkedYAMLError as exc:
        invalid_payload: dict[str, Any] = {"status": "invalid", "diagnostic": "Invalid YAML"}
        if exc.problem_mark is not None:
            invalid_payload["error_byte"] = offsets[min(exc.problem_mark.index, len(text))]
        return _ParsedDocument(invalid_result=invalid_payload, weight=len(data))
    except (YAMLError, AssertionError, ValueError, OverflowError):
        return _ParsedDocument(
            invalid_result={"status": "invalid", "diagnostic": "Invalid structured document"},
            weight=len(data),
        )

    if truncated_yaml and docs:
        root = docs[0]
        root.partial = True
        if partial_collection is not None and root.children and partial_collection in root.children:
            root.children[partial_collection].partial = True

    return _ParsedDocument(
        text=text,
        offsets=offsets,
        docs=docs,
        truncated_yaml=truncated_yaml,
        partial_collection=partial_collection,
        weight=len(data),
    )


def _slice_parsed_document(
    parsed: _ParsedDocument,
    selection: _Selection,
    *,
    presentation: Format | None = None,
) -> dict[str, Any]:
    """Project one addressed node page from an already-parsed ``_ParsedDocument``."""
    from metabrowser.structured_nodes import (
        INLINE_DEPTH_MAX,
        PAGE_MAX,
        _copy_row,
        _inline_rows,
        _summary,
        _tree_value,
        _ValuesPreview,
    )

    if (
        selection.document < 0
        or selection.offset < 0
        or not 1 <= selection.limit <= PAGE_MAX
        or type(selection.depth) is not int
        or not 1 <= selection.depth <= INLINE_DEPTH_MAX
    ):
        return {"status": "invalid", "diagnostic": "Invalid projection parameters"}
    if len(selection.path) > YAML_MAX_DEPTH:
        return {"status": "too_large", "diagnostic": "Projection input exceeds its budget"}
    if parsed.invalid_result is not None:
        return dict(parsed.invalid_result)
    assert parsed.docs is not None and parsed.offsets is not None
    unavailable = {"status": "too_large", "preview": True, "record_table": False}
    if parsed.truncated_yaml:
        if selection.document:
            return unavailable
        partial_node = not selection.path or (
            len(selection.path) == 1 and selection.path[0] == parsed.partial_collection
        )
        if partial_node and (selection.copy_row or selection.tree):
            return unavailable

    docs = parsed.docs
    offsets = parsed.offsets
    missing = {"status": "missing", "document_count": len(docs)}
    if selection.document >= len(docs):
        return missing
    node = docs[selection.document]
    parent = None
    for part in selection.path:
        if type(part) not in (str, int) or node.children is None or part not in node.children:
            return unavailable if parsed.truncated_yaml else missing
        parent, node = node, node.children[part]
    children = node.children or {}
    page = islice(
        children.items(),
        min(selection.offset, len(children)),
        min(selection.offset + selection.limit, len(children)),
    )
    values = _ValuesPreview(presentation) if presentation else None
    summary = _summary(node, offsets, values)
    rows = _inline_rows(page, offsets, selection.depth, values)
    return {
        **(
            {
                "copy_text": _copy_row(
                    parsed.text,
                    node,
                    selection.path[-1] if selection.path else None,
                    parent,
                )
            }
            if selection.copy_row
            else {}
        ),
        **({"tree_value": _tree_value(node)} if selection.tree else {}),
        "status": "ready",
        **({"format": presentation, "page_limit": PAGE_MAX} if presentation else {}),
        **({"preview": True} if parsed.truncated_yaml else {"document_count": len(docs)}),
        "record_table": (
            len(docs) == 1
            and not selection.path
            and node.kind == "array"
            and bool(children)
            and all(child.kind == "object" for child in children.values())
        ),
        "node": summary,
        "children": rows,
        "next_offset": (
            selection.offset + selection.limit
            if selection.offset + selection.limit < len(children)
            else None
        ),
    }


def _excerpt_from_parsed(
    excerpt: bytes,
    parsed: _ParsedDocument,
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
    parsed = _parse_document(excerpt, "yaml", keep_source=keep_source)
    return _CachedFrontmatter(
        status_override=None,
        excerpt=excerpt,
        start=opening.end(),
        first_line=2,
        is_json_grammar=is_json_grammar,
        parsed=parsed,
        weight=len(excerpt),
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
            weight=len(data),
        )
    excerpt = data[fence.start_byte : fence.end_byte]
    parsed = _parse_document(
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
        weight=len(excerpt),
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
) -> _CachedStandalone:
    from metabrowser.structured_nodes import projection_byte_limit

    table_offered = offers_table(data, ext) if has_more else False
    parsed: _ParsedDocument | None = None
    fallback_grid = False
    if need_parse or not has_more or (format == "yaml" and not table_offered):
        parsed = _parse_document(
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
        weight=len(data),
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
    return value is None or type(value) in (int, bool)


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
            if len(docs) != 1:
                return False
            value = docs[0]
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
    max_bytes = (
        FRONTMATTER_MAX_BYTES
        if frontmatter
        else min(STRUCTURED_PARSE_MAX_BYTES, projection_byte_limit(format, expanded_yaml=expanded))
    )
    if fence_line is not None:
        from metabrowser.markdown_limits import MARKDOWN_DIFF_MAX_BYTES

        max_bytes = MARKDOWN_DIFF_MAX_BYTES
    show_source = query.get("source") == "1"
    etag = build_scoped_etag(
        "\0".join(
            (
                "structured-nodes",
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
            )
        )
    )
    headers = etag_headers(etag)
    if request is not None and matches_if_none_match(request, etag, wildcard=False):
        if ref.lease is not None:
            ref.lease.require_held()
        return Response(status_code=304, headers=headers)

    if max_bytes < 0:
        return JSONResponse({**address, "status": "too_large"}, headers=headers)

    reader_id = id(read_content_window)
    want_source = selection.copy_row and (frontmatter or fence_line is not None or format == "yaml")

    def _lookup_key(keep_source: bool) -> tuple[object, ...]:
        if fence_line is not None:
            return (
                "fence",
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
                ref.identity,
                ref.fingerprint,
                max_bytes,
                keep_source,
                reader_id,
            )
        return (
            "file",
            ref.identity,
            ref.logical_ext,
            ref.fingerprint,
            expanded,
            max_bytes,
            keep_source,
            reader_id,
        )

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
            _NODES_PARSE_CACHE.put(cache_key, fence_entry)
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
            _NODES_PARSE_CACHE.put(cache_key, fm_entry)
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
        return JSONResponse({**address, **projection}, headers=headers)

    standalone = cached if isinstance(cached, _CachedStandalone) else None
    if standalone is None or (
        standalone.parsed is None and standalone.has_more and format == "yaml" and selection.path
    ):
        loaded = await _read_verified_window()
        if isinstance(loaded, JSONResponse):
            return loaded
        data, has_more = loaded
        standalone = await asyncio.to_thread(
            _build_standalone_cache_entry,
            data,
            ref.logical_ext,
            format,
            has_more=has_more,
            expanded=expanded,
            keep_source=want_source,
            need_parse=bool(selection.path) and format == "yaml",
        )
        _NODES_PARSE_CACHE.put(cache_key, standalone)
    elif ref.lease is not None:
        ref.lease.require_held()

    # Beyond the exact-range parser's budget, keep the existing record grid when
    # its bounded prefix offer found a record list.
    if standalone.has_more:
        record_table = (not selection.path) and standalone.offers_table
        if record_table or format != "yaml":
            return JSONResponse(
                {**address, "status": "too_large", "record_table": record_table},
                headers=headers,
            )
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
            and max_bytes
            < min(STRUCTURED_PARSE_MAX_BYTES, projection_byte_limit("yaml", expanded_yaml=True))
        ):
            projection["can_load_more"] = True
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
    return JSONResponse({**address, **projection}, headers=headers)
