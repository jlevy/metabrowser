"""Serve a page of immediate children from the shared structured-data model."""

from __future__ import annotations

import asyncio
import json
import math
import re
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse

from metabrowser.builtin_plugins.structured.offer import offers_table
from metabrowser.builtin_plugins.structured.parser import STRUCTURED_PARSE_MAX_BYTES
from metabrowser.frontmatter_yaml import FRONTMATTER_MAX_BYTES, YAML_MAX_DEPTH
from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ContentReadError,
    ContentRef,
    read_content_window,
    resolve_content,
)

if TYPE_CHECKING:
    from metabrowser.structured_nodes import Format

_MARKDOWN_METADATA_FENCE = re.compile(rb"^---[^\S\r\n]*(?:\r\n|\n|\r)")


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


def _frontmatter_projection(
    data: bytes, selection: _Selection, *, truncated: bool, show_source: bool
) -> dict[str, Any]:
    from frontmatter_format import FmFormatError, fmf_split_frontmatter

    from metabrowser.structured_nodes import projection_byte_limit

    opening = _MARKDOWN_METADATA_FENCE.match(data)
    if opening is None:
        return {"status": "missing"}
    try:
        metadata, _, _ = fmf_split_frontmatter(data.decode("utf-8", "surrogateescape"))
    except FmFormatError:
        return {
            "status": "too_large" if truncated else "invalid",
            "diagnostic": "Unclosed frontmatter",
        }
    if metadata is None:
        return {"status": "missing"}
    excerpt = metadata.encode("utf-8", "surrogateescape")
    grammar: Format = "yaml"
    if (
        (show_source or selection.values)
        and len(excerpt) <= projection_byte_limit("yaml")
        and excerpt.lstrip().startswith(b"{")
    ):
        # Source and Values select the same display grammar from the entire block.
        # Continue using the YAML parser for its original frontmatter and copy ranges.
        try:
            json.loads(excerpt)
        except (ValueError, RecursionError):
            pass
        else:
            grammar = "json"
    response = _excerpt_projection(
        excerpt, "yaml", opening.end(), 2, selection, show_source=show_source, grammar=grammar
    )
    if show_source and grammar == "json" and response.get("status") == "ready":
        response["format"] = grammar
    return response


def _fence_projection(
    data: bytes, line: int, selection: _Selection, *, show_source: bool
) -> dict[str, Any]:
    from metabrowser.markdown_fences import structured_fences

    fence = next((f for f in structured_fences(data) if f.opening_line == line), None)
    if fence is None:
        return {"status": "missing"}
    response = _excerpt_projection(
        data[fence.start_byte : fence.end_byte],
        fence.format,
        fence.start_byte,
        fence.opening_line + 1,
        selection,
        show_source=show_source,
    )
    response["format"] = fence.format
    return response


def _excerpt_projection(
    excerpt: bytes,
    format: Format,
    start: int,
    first_line: int,
    selection: _Selection,
    *,
    show_source: bool,
    grammar: Format | None = None,
) -> dict[str, Any]:
    from metabrowser.structured_nodes import project_structured

    response = project_structured(
        excerpt,
        format,
        document=selection.document,
        path=selection.path,
        offset=selection.offset,
        limit=selection.limit,
        depth=selection.depth,
        copy_row=selection.copy_row,
        tree=selection.tree,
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


async def read_projection(ref: ContentRef, query: QueryParams) -> JSONResponse:
    from metabrowser.structured_nodes import project_structured, projection_byte_limit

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
    if max_bytes < 0:
        return JSONResponse({**address, "status": "too_large"})
    try:
        window = await read_content_window(ref, max_bytes=max_bytes)
    except ArtifactDecompressionLimitError:
        return JSONResponse({**address, "status": "too_large"})
    except ArtifactCompressionError as exc:
        return JSONResponse({**address, "status": "invalid", "diagnostic": str(exc)})
    except ContentReadError as exc:
        if exc.http_status == 413:
            return JSONResponse({**address, "status": "too_large"})
        raise
    # A filesystem ref captures its fingerprint before its reader opens the path.
    # Refuse a replacement during that read before publishing ranges or copy text.
    after = await resolve_content(ref.identity)
    if after is None or after.fingerprint != ref.fingerprint:
        return JSONResponse({**address, "status": "changed"}, status_code=409)
    if fence_line is not None:
        if window.has_more:
            return JSONResponse({**address, "status": "too_large"})
        projection = await asyncio.to_thread(
            _fence_projection,
            window.data,
            fence_line,
            selection,
            show_source=query.get("source") == "1",
        )
        return JSONResponse({**address, **projection})
    if frontmatter:
        projection = await asyncio.to_thread(
            _frontmatter_projection,
            window.data,
            selection,
            truncated=window.has_more,
            show_source=query.get("source") == "1",
        )
        return JSONResponse({**address, **projection})
    # Beyond the exact-range parser's budget, keep the existing record grid when
    # its bounded prefix offer found a record list.
    if window.has_more:
        record_table = not selection.path and await asyncio.to_thread(
            offers_table, window.data, ref.logical_ext
        )
        if record_table or format != "yaml":
            return JSONResponse({**address, "status": "too_large", "record_table": record_table})
    projection = await asyncio.to_thread(
        project_structured,
        window.data,
        format,
        document=selection.document,
        path=selection.path,
        offset=selection.offset,
        limit=selection.limit,
        depth=selection.depth,
        copy_row=selection.copy_row,
        tree=selection.tree,
        truncated_yaml=window.has_more,
        expanded_yaml=expanded,
        presentation=format if selection.values else None,
    )
    if projection.get("preview"):
        projection["window_bytes"] = len(window.data)
        if (
            window.has_more
            and not expanded
            and max_bytes
            < min(STRUCTURED_PARSE_MAX_BYTES, projection_byte_limit("yaml", expanded_yaml=True))
        ):
            projection["can_load_more"] = True
    error_byte = projection.get("error_byte")
    if (
        not window.has_more
        and projection["status"] == "invalid"
        and len(window.data) <= projection_byte_limit(format)
        and isinstance(error_byte, int)
        and not selection.path
        and selection.document == selection.offset == 0
        and not selection.copy_row
        and not selection.tree
        and query.get("source") != "1"
        and await asyncio.to_thread(_fallback_grid, window.data, ref.logical_ext, error_byte)
    ):
        projection["record_table"] = True
    return JSONResponse({**address, **projection})
