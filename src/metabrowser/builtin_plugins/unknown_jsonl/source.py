"""The generic JSONL / NDJSON table source: a ``.jsonl`` or ``.ndjson`` stream as one table.

Each non-blank line is parsed independently with :func:`json.loads` from a bounded window
read through :meth:`~metabrowser.plugin_api.TableHandle.read_window`, so local files,
compressed ``.jsonl.gz`` / ``.ndjson.gz`` streams, and Git pins all run through one path:

- Blank lines and a leading UTF-8 BOM are skipped. If the read stops at
  ``JSONL_PARSE_MAX_BYTES`` (``has_more`` is true) and the final line has no trailing
  newline, that potentially truncated trailing line is dropped and the table reports
  ``truncated: true`` and ``complete: false``.
- Fields are the JSON objects' keys in the order each first appears, up to
  ``JSONL_MAX_FIELDS``. An empty key becomes ``field_<n>``, and a repeated name gains
  ``_<n>``.
- A field's type is inferred from its non-null values in the first
  ``JSONL_TYPE_SAMPLE_ROWS`` valid object rows: integers promote to ``real`` alongside
  reals, ISO-8601 date/datetime strings refine ``text`` to ``date``/``datetime``,
  homogeneous arrays of scalars infer ``list=True`` with their element type (so inline
  tag chips render and filter cleanly), nested mappings or heterogeneous/nested arrays
  infer ``json``, and mixed types infer ``unknown``. Later values that contradict a
  known type render as ``{value, stored}`` cells.
- Malformed JSON lines and non-object JSON lines (scalars, arrays, null) are handled
  honestly:
  - If no line in the stream parses as a JSON object, every table route refuses the file
    with ``source_unreadable`` (cached per generation).
  - If valid JSON objects are mixed with malformed or non-object lines, every bad line is
    kept at its row position with synthetic ``$parse_error`` and ``$raw`` fields (absent
    on clean files) and row-level ``TableRecord.diagnostics`` in the record view.
- ``NaN`` is treated as null in ``is_null``, ``text``, and ``sort_key`` (while keeping
  ``{real: "nan"}`` in its cell), and ``±Infinity`` sorts at numeric extremes.
- Rows have no key and are named by their 1-based position (``@<n>``); the generation is
  :func:`~metabrowser.plugin_api.content_generation`.

The table answers through :mod:`metabrowser.builtin_plugins.table.memory`, and parsed
tables (or refusals) sit in ``JSONL_CACHE`` bounded in entries and estimated bytes.
"""

from __future__ import annotations

import json
import math
import re
import sys
import threading
from array import array
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from json.encoder import encode_basestring
from typing import Any

from metabrowser.builtin_plugins.table import memory
from metabrowser.builtin_plugins.table.memory import (
    NULL_KEY,
    MemoryCache,
    SortKey,
    index_bytes,
)
from metabrowser.frontmatter_yaml import YAML_MAX_DEPTH
from metabrowser.plugin_api import (
    TABLE_CARD_MAX_FIELDS,
    TABLE_CELL_PREVIEW_CHARS,
    TABLE_RECORD_VALUE_BYTES,
    Budget,
    Cell,
    FieldType,
    SourceUnreadableError,
    TableCard,
    TableField,
    TableHandle,
    TableInfo,
    TableNotFoundError,
    TablePage,
    TableQuery,
    TableRecord,
    TableSchema,
    coerce_filter_value,
    content_generation,
    integer_cell,
    is_object_array,
    real_cell,
    register_root_callback,
    stored_cell,
    subtable_columns_from_items,
    subtable_from_items,
    text_cell,
)

# ── Bounds ─────────────────────────────────────────────────────
#
# Measured on Apple Silicon macOS (arm64 Darwin, Python 3.14, 2026-12-30) over synthetic
# JSONL shapes built in memory at the 16 MiB byte cap:
#   - 12 fields (mixed scalars, dates, scalar tag list, nested object; 71,347 rows):
#     parsed in 0.32 s, held 124.9 MB (137.1 MB estimated), first sort index 0.18 s
#     (0.3 MB), filtered+sorted page 0.06 s, search 0.31 s, 1,000-row page 0.29 MB in 25 ms.
#   - 1 field of 1 character (cut at JSONL_MAX_ROWS = 500,000):
#     parsed in 0.98 s, held 96.2 MB (180.6 MB estimated), first sort 1.79 s (2.0 MB),
#     filtered+sorted page 1.65 s, search 0.96 s.
#   - 1 field of integer IDs (cut at JSONL_MAX_ROWS = 500,000):
#     parsed in 2.37 s, held 133.7 MB (180.6 MB estimated), first sort 0.73 s (2.0 MB),
#     filtered+sorted page 0.63 s, search 0.51 s.
#   - 6 fields of 2-digit integers (cut at JSONL_MAX_CELLS = 2,000,000 after 333,333 rows):
#     parsed in 0.85 s, held 93.6 MB (207.3 MB estimated), first sort 0.35 s (1.3 MB),
#     filtered+sorted page 0.26 s, search 1.24 s.
#   - 1,024 fields of datetimes (547 rows at JSONL_MAX_FIELDS):
#     parsed in 0.76 s, held 73.6 MB (118.6 MB estimated), schema 0.42 MB of JSON in 3 ms,
#     page carried 11 rows (TABLE_PAGE_CELLS_MAX) as 0.37 MB in 26 ms.

# Maximum logical bytes read per JSONL/NDJSON file (matches DELIMITED_PARSE_MAX_BYTES;
# holds 71,347 rows of the 12-field shape above, parsed in 0.32 s and 124.9 MB).
JSONL_PARSE_MAX_BYTES = 16 * 1024 * 1024

# Maximum rows retained from one stream (matches DELIMITED_MAX_ROWS / RECORDS_MAX_ROWS;
# caps 1-field shapes at 96.2-133.7 MB held and 0.73-1.79 s first sort).
JSONL_MAX_ROWS = 500_000

# Maximum top-level key-value entries retained across all rows (matches DELIMITED_MAX_CELLS
# / RECORDS_MAX_CELLS; caps 6-field integers at 333,333 rows, 0.85 s parse, 93.6 MB held).
JSONL_MAX_CELLS = 2_000_000

# Maximum distinct object keys retained in the schema (matches DELIMITED_MAX_COLUMNS /
# RECORDS_MAX_FIELDS; 1,024 datetime fields encoded schema in 3 ms as 0.42 MB of JSON).
JSONL_MAX_FIELDS = 1024

# Leading valid object rows inspected to infer each column's type (matches
# DELIMITED_TYPE_SAMPLE_ROWS / RECORDS_TYPE_SAMPLE_ROWS).
JSONL_TYPE_SAMPLE_ROWS = 1000

# Maximum characters materialized from a nested JSON value or list during filter/search/sort
# (matches RECORDS_NESTED_READ_CHARS so scans match what the record view shows).
JSONL_NESTED_READ_CHARS = TABLE_RECORD_VALUE_BYTES

# How often scans and sort-index builds check the request budget, in rows (matches
# RECORDS_BUDGET_CHECK_ROWS since rows may carry nested JSON values).
JSONL_BUDGET_CHECK_ROWS = 16

# Maximum container nesting depth inside one JSONL object row (matches
# structured/parser.py STRUCTURED_MAX_DEPTH and frontmatter_yaml.YAML_MAX_DEPTH).
JSONL_MAX_DEPTH = YAML_MAX_DEPTH

# Maximum total nested containers + nested scalar values retained across a JSONL file
# (matches STRUCTURED_JSON_MAX_NODES; prevents 16 MiB dense empty-list payloads from
# retaining >340 MiB of live Python containers in JSONL_CACHE).
JSONL_MAX_NESTED_NODES = 2_500_000

# Maximum elements in a scalar array that infers/conforms as `list=True` inline chips;
# larger arrays stay `"json"` so page formatting never iterates millions of elements.
JSONL_LIST_MAX_ITEMS = 1_000

# Maximum total array elements inspected across sampled rows when inferring a list column.
JSONL_TYPE_SAMPLE_LIST_ELEMENTS = 10_000

# Maximum nested nodes walked by `_json_length` once a value's length already exceeds the
# caller's cell bound (keeps cell sizing bounded under ~25 ms even on dense nested arrays).
_JSON_LENGTH_MAX_NODES = 65_536

# Maximum raw characters stored per malformed/non-object line for the synthetic `$raw` field.
JSONL_RAW_ERROR_MAX_CHARS = 4096

# Parse cache capacity in entries and estimated held bytes (including built sort indexes).
# Every shape at the bounds above fits with room to spare (118.6-207.3 MB estimated).
JSONL_CACHE_MAX_ENTRIES = 8
JSONL_CACHE_MAX_BYTES = 256 * 1024 * 1024

# Upper-fit memory estimate coefficients verified against tracemalloc across flat and
# nested shapes (accounting both top-level cells and retained nested containers/scalars).
_HELD_BYTES_PER_SOURCE_BYTE = 6
_HELD_BYTES_PER_ROW = 128
_HELD_BYTES_PER_CELL = 32
_HELD_BYTES_PER_NESTED_CONTAINER = 72
_HELD_BYTES_PER_NESTED_SCALAR = 24

_BOM = b"\xef\xbb\xbf"
_LINE_SPLIT = re.compile(rb"\r\n|\n|\r")
_ABSENT = object()
_PARSE_ERROR_KEY = object()
_RAW_KEY = object()
_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_CONTAINERS = (Mapping, list)
_END: Any = object()
_COUNTED_ONCE_CHARS = 64

_DATE_SORT_NOTE = (
    "sorted as text: a value's date and time as written, not its instant, so values "
    "that mix separators or offsets sort by their spelling"
)
_UNKNOWN_SORT_NOTE = (
    "values of several types: nulls first, then numbers, then text, then nested values;"
    " a filter value that reads as a number matches numbers only"
)
_JSON_SORT_NOTE = "a nested mapping or list has no order"
_LIST_SORT_NOTE = "a list of values has no order"


# ── Type inference & value helpers ─────────────────────────────


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)


def _value_type(value: Any) -> FieldType | None:
    """The table field type of one decoded JSON value, or None for null."""

    if value is None:
        return None
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "real"
    if isinstance(value, (Mapping, list)):
        return "json"
    return "text"


def _is_date_text(value: str) -> bool:
    if len(value) != 10:
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_datetime_text(value: str) -> bool:
    if len(value) < 16 or value[10] not in "T ":
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _infer_scalar_or_mixed(values: Sequence[Any]) -> FieldType:
    """Infer a field type from sampled non-container or mixed JSON values."""

    types: set[FieldType] = {kind for kind in map(_value_type, values) if kind is not None}
    if not types:
        return "text"
    if types <= {"integer", "real"}:
        return "real" if "real" in types else "integer"
    if len(types) > 1:
        return "unknown"
    (only,) = types
    if only == "text":
        texts = [value for value in values if isinstance(value, str)]
        if texts and all(_is_date_text(value) for value in texts):
            return "date"
        if texts and all(_is_datetime_text(value) for value in texts):
            return "datetime"
    return only


def _infer_field(values: Sequence[Any]) -> tuple[FieldType, bool]:
    """Infer ``(field_type, is_list)`` from a field's sampled values.

    When every non-null sampled value is a bounded JSON array holding only homogeneous
    scalars (with at least one non-null element and at most ``JSONL_LIST_MAX_ITEMS``
    items), infer ``(elem_type, True)`` so scalar arrays render as inline chips and
    support ``contains:`` filtering and search. Empty-only, oversized, nested, or
    heterogeneous arrays stay ``("json", False)``.
    """

    present = [value for value in values if value is not None]
    if not present:
        return "text", False
    if all(isinstance(value, list) for value in present):
        elements: list[Any] = []
        inspected = 0
        for item in present:
            if len(item) > JSONL_LIST_MAX_ITEMS:
                return "json", False
            for elem in item:
                if isinstance(elem, _CONTAINERS):
                    return "json", False
                if elem is not None:
                    elements.append(elem)
                inspected += 1
                if inspected >= JSONL_TYPE_SAMPLE_LIST_ELEMENTS:
                    break
            if inspected >= JSONL_TYPE_SAMPLE_LIST_ELEMENTS:
                break
        if not elements:
            return "json", False
        elem_type = _infer_scalar_or_mixed(elements)
        if elem_type in ("integer", "real", "boolean", "date", "datetime", "text"):
            return elem_type, True
        return "json", False
    return _infer_scalar_or_mixed(present), False


def _conforms_scalar(field_type: FieldType, value: Any) -> bool:
    if field_type == "unknown":
        return True
    kind = _value_type(value)
    if kind == field_type:
        return True
    if field_type == "real" and kind == "integer":
        return True
    if isinstance(value, str) and field_type == "date":
        return _is_date_text(value)
    if isinstance(value, str) and field_type == "datetime":
        return _is_datetime_text(value)
    return False


def _conforms_field(field_type: FieldType, is_list: bool, value: Any) -> bool:
    if not is_list:
        return _conforms_scalar(field_type, value)
    if not isinstance(value, list) or len(value) > JSONL_LIST_MAX_ITEMS:
        return False
    for elem in value:
        if elem is None:
            continue
        if isinstance(elem, _CONTAINERS):
            return False
        if not _conforms_scalar(field_type, elem):
            return False
    return True


def _valid_text(text: str) -> str:
    """Replace lone surrogates (which JSON escapes can produce) with U+FFFD."""

    if text.isascii():
        return text
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return _LONE_SURROGATE.sub("\ufffd", text)
    return text


def _int_text(value: int) -> str:
    """Format *value* as decimal text, falling back to hex past Python's str-digit limit."""

    limit = sys.get_int_max_str_digits()
    if limit and value.bit_length() // 3 + 1 > limit:
        try:
            return str(value)
        except ValueError:
            return hex(value)
    return str(value)


def _json_safe_int(value: int) -> int | str:
    limit = sys.get_int_max_str_digits()
    if limit and value.bit_length() // 3 + 1 > limit:
        try:
            str(value)
        except ValueError:
            return hex(value)
    return value


def _json_safe_scalar(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return _json_safe_int(value)
    if isinstance(value, str):
        return _valid_text(value)
    if isinstance(value, float):
        return value if math.isfinite(value) else _text_of(value)
    return _valid_text(_text_of(value))


def _json_safe(value: Any) -> Any:
    """Iteratively convert a parsed value so every nested key/string is valid UTF-8 and finite JSON."""

    if not isinstance(value, _CONTAINERS):
        return _json_safe_scalar(value)
    root_holder: list[Any] = [None]
    stack: list[tuple[Any, Any, Any]] = [(value, root_holder, 0)]
    while stack:
        current, parent, slot = stack.pop()
        if isinstance(current, Mapping):
            out_map: dict[str, Any] = {}
            parent[slot] = out_map
            pending: dict[str, Any] = {}
            mapping: Mapping[Any, Any] = current
            for key, item in mapping.items():
                safe_key = _valid_text(str(key))
                if isinstance(item, _CONTAINERS):
                    out_map[safe_key] = None
                    pending[safe_key] = item
                else:
                    pending.pop(safe_key, None)
                    out_map[safe_key] = _json_safe_scalar(item)
            for safe_key, child in reversed(list(pending.items())):
                stack.append((child, out_map, safe_key))
        else:
            items: list[Any] = current
            out_list: list[Any] = [None] * len(items)
            parent[slot] = out_list
            for idx in range(len(items) - 1, -1, -1):
                item = items[idx]
                if isinstance(item, _CONTAINERS):
                    stack.append((item, out_list, idx))
                else:
                    out_list[idx] = _json_safe_scalar(item)
    return root_holder[0]


def _json_string(text: str, limit: int | None = None) -> str:
    return encode_basestring(text if limit is None else text[: limit + 1])


def _scalar_json(value: Any, limit: int | None = None) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        text = _int_text(value)
        return _json_string(text, limit) if text.startswith(("0x", "-0x")) else text
    if isinstance(value, float) and math.isfinite(value):
        return float.__repr__(value)
    if isinstance(value, str):
        return _json_string(value, limit)
    return _json_string(_text_of(value), limit)


def _json_text(value: Any, limit: int) -> str:
    """Serialize *value* as compact JSON up to *limit + 1* characters, iteratively."""

    parts: list[str] = []
    written = 0
    members: list[Iterator[Any]] = []
    mappings: list[bool] = []
    firsts: list[bool] = []
    closes: list[str] = []
    item = value
    while True:
        if isinstance(item, Mapping):
            mapping: Mapping[Any, Any] = item
            members.append(iter(mapping.items()))
            mappings.append(True)
            firsts.append(True)
            closes.append("}")
            piece = "{"
        elif isinstance(item, list):
            items: list[Any] = item
            members.append(iter(items))
            mappings.append(False)
            firsts.append(True)
            closes.append("]")
            piece = "["
        else:
            piece = _scalar_json(item, max(limit - written, 0))
        parts.append(piece)
        written += len(piece)
        while members:
            if written > limit:
                return "".join(parts)[: limit + 1]
            member = next(members[-1], _END)
            if member is _END:
                members.pop()
                mappings.pop()
                firsts.pop()
                parts.append(closes.pop())
                written += 1
                continue
            before = "" if firsts[-1] else ","
            firsts[-1] = False
            if mappings[-1]:
                key, item = member
                before += _json_string(str(key), limit) + ":"
            else:
                item = member
            if before:
                parts.append(before)
                written += len(before)
            break
        else:
            return "".join(parts)[: limit + 1]


def _scalar_length(value: Any, known: dict[int, int]) -> int:
    if isinstance(value, str) and len(value) > _COUNTED_ONCE_CHARS:
        found = known.get(id(value))
        if found is None:
            found = known[id(value)] = len(_json_string(value))
        return found
    return len(_scalar_json(value))


def _json_length(value: Any, known: dict[int, int], *, max_len: int | None = None) -> int | None:
    """Count the compact JSON length of *value* iteratively without building the string.

    When *max_len* is set and the walk has already exceeded both *max_len* characters and
    ``_JSON_LENGTH_MAX_NODES`` visited nodes, stops early and returns ``None``.
    """

    vtype = type(value)
    if vtype is not dict and vtype is not list and not isinstance(value, _CONTAINERS):
        return _scalar_length(value, known)
    found = known.get(id(value))
    if found is not None:
        return found
    nodes: list[Any] = []
    members: list[Iterator[Any]] = []
    mappings: list[bool] = []
    totals: list[int] = []
    visited = 0
    grand_total = 0
    item = value
    while True:
        container: Mapping[Any, Any] | list[Any] = item
        nodes.append(container)
        if type(container) is dict or isinstance(container, Mapping):
            members.append(iter(container.items()))
            mappings.append(True)
        else:
            members.append(iter(container))
            mappings.append(False)
        overhead = 2 + max(len(container) - 1, 0)
        totals.append(overhead)
        grand_total += overhead
        visited += 1
        if max_len is not None and visited >= _JSON_LENGTH_MAX_NODES and grand_total > max_len:
            return None
        while True:
            member = next(members[-1], _END)
            if member is _END:
                node = nodes.pop()
                members.pop()
                mappings.pop()
                total = totals.pop()
                known[id(node)] = total
                if not nodes:
                    return total
                totals[-1] += total
                continue
            if mappings[-1]:
                key, child = member
                key_len = len(_json_string(str(key))) + 1
                totals[-1] += key_len
                grand_total += key_len
            else:
                child = member
            child_type = type(child)
            if (
                child_type is not dict
                and child_type is not list
                and not isinstance(child, _CONTAINERS)
            ):
                scalar_len = _scalar_length(child, known)
                totals[-1] += scalar_len
                grand_total += scalar_len
                visited += 1
                if (
                    max_len is not None
                    and visited >= _JSON_LENGTH_MAX_NODES
                    and grand_total > max_len
                ):
                    return None
                continue
            found = known.get(id(child))
            if found is None:
                item = child
                break
            totals[-1] += found
            grand_total += found
            visited += 1
            if max_len is not None and visited >= _JSON_LENGTH_MAX_NODES and grand_total > max_len:
                return None


def _nested_text(value: Any) -> str:
    return _json_text(value, JSONL_NESTED_READ_CHARS)[:JSONL_NESTED_READ_CHARS]


def _list_text(items: Sequence[Any]) -> str:
    """Render a scalar list as bounded comma-separated text for ``contains`` and search."""

    parts: list[str] = []
    total = 0
    limit = JSONL_NESTED_READ_CHARS
    for idx, item in enumerate(items):
        piece = "null" if item is None else _text_of(item)
        sep = 2 if idx > 0 else 0
        if total + sep >= limit:
            break
        remaining = limit - total - sep
        if len(piece) > remaining:
            parts.append(piece[:remaining])
            break
        parts.append(piece)
        total += sep + len(piece)
    return ", ".join(parts)


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return repr(value)
    if isinstance(value, int):
        return _int_text(value)
    if isinstance(value, _CONTAINERS):
        return _nested_text(value)
    return str(value)


def _describe(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    if isinstance(value, Mapping):
        return "an object"
    return "a value"


def _number(raw: str) -> int | float | None:
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        number = float(raw)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _bound(max_chars: int | None, max_bytes: int | None) -> int | None:
    bounds = [bound for bound in (max_chars, max_bytes) if bound is not None]
    return min(bounds) if bounds else None


def _shown(
    text: str,
    *,
    max_chars: int | None,
    max_bytes: int | None,
    length: int | None = None,
    omit_length: bool = False,
) -> Cell:
    whole = len(text) if length is None else length
    bound = _bound(max_chars, max_bytes)
    start = text if bound is None else text[: bound + 1]
    valid = _valid_text(start)
    cell = text_cell(valid, max_chars=max_chars, max_bytes=max_bytes)
    shown: str = cell if isinstance(cell, str) else cell["text"]
    if valid is start and len(shown) == whole and not omit_length:
        return shown
    envelope: dict[str, Any] = {"text": shown}
    if not omit_length and len(shown) != whole:
        envelope["length"] = whole
    if valid is not start:
        envelope["invalid_utf8"] = True
    return envelope


def _nested_cell(
    value: Any, *, max_chars: int | None, max_bytes: int | None, known: dict[int, int]
) -> Cell:
    bound = _bound(max_chars, max_bytes)
    length = _json_length(value, known, max_len=bound)
    fits = length is not None and (bound is None or length <= bound)
    if fits and length is not None and max_bytes is not None and 4 * length > max_bytes:
        text = _json_text(value, length)
        fits = len(text.encode("utf-8", errors="surrogatepass")) <= max_bytes
    if fits:
        return {"json": _json_safe(value)}
    limit = (
        bound if bound is not None else (length if length is not None else JSONL_NESTED_READ_CHARS)
    )
    return _shown(
        _json_text(value, limit),
        max_chars=max_chars,
        max_bytes=max_bytes,
        length=length,
        omit_length=length is None,
    )


def _scalar_list_item(item: Any) -> Cell:
    if item is None or isinstance(item, bool):
        return item
    if isinstance(item, int):
        return integer_cell(item)
    if isinstance(item, float):
        return real_cell(item)
    if isinstance(item, str):
        return _shown(item, max_chars=None, max_bytes=None)
    return _shown(_text_of(item), max_chars=None, max_bytes=None)


def _scalar_list_cell(
    value: Sequence[Any],
    *,
    max_chars: int | None,
    max_bytes: int | None,
    known: dict[int, int],
) -> Cell:
    """Emit a conforming scalar list as a plain JSON array when it fits the cell bound."""

    bound = _bound(max_chars, max_bytes)
    length = _json_length(value, known, max_len=bound)
    fits = length is not None and (bound is None or length <= bound)
    if fits and length is not None and max_bytes is not None and 4 * length > max_bytes:
        text = _json_text(value, length)
        fits = len(text.encode("utf-8", errors="surrogatepass")) <= max_bytes
    if fits:
        return [_scalar_list_item(item) for item in value]
    limit = (
        bound if bound is not None else (length if length is not None else JSONL_NESTED_READ_CHARS)
    )
    return _shown(
        _json_text(value, limit),
        max_chars=max_chars,
        max_bytes=max_bytes,
        length=length,
        omit_length=length is None,
    )


def _value_cell(
    value: Any, *, max_chars: int | None, max_bytes: int | None, known: dict[int, int]
) -> Cell:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return integer_cell(value)
    if isinstance(value, float):
        return real_cell(value)
    if isinstance(value, _CONTAINERS):
        return _nested_cell(value, max_chars=max_chars, max_bytes=max_bytes, known=known)
    return _shown(_text_of(value), max_chars=max_chars, max_bytes=max_bytes)


def _infer_subtable_columns(values: Sequence[Any]) -> tuple[str, ...] | None:
    present = [v for v in values if v is not None and not _is_nan(v)]
    if not present or not all(isinstance(v, list) for v in present):
        return None
    sample_items: list[Mapping[Any, Any]] = []
    found_nonempty = False
    for lst in present:
        if not lst:
            continue
        if not is_object_array(lst):
            return None
        found_nonempty = True
        if len(sample_items) < 32:
            for item in lst:
                if isinstance(item, Mapping):
                    sample_items.append(item)
                    if len(sample_items) >= 32:
                        break
    if not found_nonempty:
        return None
    return subtable_columns_from_items(sample_items)


def _cell(
    field_type: FieldType,
    is_list: bool,
    value: Any,
    *,
    max_chars: int | None,
    max_bytes: int | None,
    known: dict[int, int],
    subtable_columns: tuple[str, ...] | None = None,
) -> Cell:
    if value is None:
        return None
    if is_list:
        if _conforms_field(field_type, True, value):
            return _scalar_list_cell(value, max_chars=max_chars, max_bytes=max_bytes, known=known)
        cell = _value_cell(value, max_chars=max_chars, max_bytes=max_bytes, known=known)
        stored = _value_type(value)
        return stored_cell(cell, stored if stored is not None else "unknown")
    if (
        field_type in ("json", "unknown")
        and isinstance(value, list)
        and (is_object_array(value) or (not value and subtable_columns is not None))
    ):
        sub = subtable_from_items(
            value,
            include_preview=(max_chars is None),
            fallback_columns=subtable_columns or (),
        )
        if sub is not None:
            return sub
    cell = _value_cell(value, max_chars=max_chars, max_bytes=max_bytes, known=known)
    if _conforms_scalar(field_type, value):
        return cell
    stored = _value_type(value)
    return stored_cell(cell, stored if stored is not None else "unknown")


def _field_names(raw_names: Sequence[str]) -> list[str]:
    """Produce unique non-empty column names in linear time."""

    names: list[str] = []
    taken: set[str] = set()
    next_use: dict[str, int] = {}
    for number, raw in enumerate(raw_names, start=1):
        base = _valid_text(raw) or f"field_{number}"
        name = base
        if name in taken:
            uses = next_use.get(base, 2)
            name = f"{base}_{uses}"
            while name in taken:
                uses += 1
                name = f"{base}_{uses}"
            next_use[base] = uses + 1
        taken.add(name)
        names.append(name)
    return names


# ── Table model ────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _BadLine:
    """One malformed or non-object JSONL line preserved honestly as a diagnostic row."""

    line_no: int
    error: str
    raw: str
    raw_length: int

    @property
    def diagnostic(self) -> str:
        return f"Line {self.line_no}: {self.error}"


_RowData = dict[str, Any] | _BadLine


@dataclass(frozen=True, slots=True)
class _Field:
    name: str
    key: Any
    type: FieldType
    is_list: bool = False
    subtable_columns: tuple[str, ...] | None = None


@dataclass
class _JsonlTable:
    """One generation of one JSONL/NDJSON stream parsed as a :class:`MemoryTable`."""

    generation: str
    columns: tuple[_Field, ...]
    rows: list[_RowData]
    rows_cut: bool
    fields_cut: bool
    parsed_bytes: int
    sort_indexes: dict[str, array[int]] = field(default_factory=dict[str, array[int]])
    lock: threading.Lock = field(default_factory=threading.Lock)
    _schema: TableSchema | None = None
    _positions: dict[str, int] | None = None

    @property
    def truncated(self) -> bool:
        return self.rows_cut or self.fields_cut

    @property
    def held_bytes(self) -> int:
        return self.parsed_bytes + index_bytes(self)

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def budget_check_rows(self) -> int:
        return JSONL_BUDGET_CHECK_ROWS

    def raw(self, index: int, column: int) -> Any:
        row = self.rows[index]
        key = self.columns[column].key
        if isinstance(row, _BadLine):
            if key is _PARSE_ERROR_KEY:
                return row.error
            if key is _RAW_KEY:
                return row
            return _ABSENT
        if key is _PARSE_ERROR_KEY or key is _RAW_KEY:
            return _ABSENT
        return row.get(key, _ABSENT)

    def schema(self) -> TableSchema:
        if self._schema is None:
            self._schema = _schema(self)
        return self._schema

    def is_null(self, index: int, column: int) -> bool:
        value = self.raw(index, column)
        return value is _ABSENT or value is None or _is_nan(value)

    def sort_key(self, index: int, column: int) -> SortKey:
        value = self.raw(index, column)
        if value is _ABSENT or value is None or _is_nan(value):
            return NULL_KEY
        if isinstance(value, _BadLine):
            return (2, value.raw)
        if isinstance(value, (bool, int, float)):
            return (1, value)
        if self.columns[column].is_list and isinstance(value, list):
            return (3, _list_text(value))
        if isinstance(value, _CONTAINERS):
            return (3, _nested_text(value))
        return (2, _text_of(value))

    def text(self, index: int, column: int) -> str | None:
        value = self.raw(index, column)
        if value is _ABSENT or value is None or _is_nan(value):
            return None
        if isinstance(value, _BadLine):
            return value.raw
        if self.columns[column].is_list and isinstance(value, list):
            return _list_text(value)
        return _text_of(value)

    def operand_key(self, column: int, raw: str) -> SortKey:
        found = self.columns[column]
        if found.is_list:
            return (3, raw)
        if found.type in ("integer", "real", "boolean"):
            return (1, coerce_filter_value(TableField(name=found.name, type=found.type), raw))
        if found.type == "json":
            return (3, raw)
        if found.type == "unknown":
            number = _number(raw)
            if number is not None:
                return (1, number)
        return (2, raw)

    def cursor_key(self, column: int, rank: int, value: Any) -> SortKey | None:
        found = self.columns[column]
        if found.is_list:
            return (3, value) if rank == 3 and type(value) is str else None
        if rank == 1:
            if type(value) is bool:
                return (1, value)
            number = memory.cursor_number(value)
            return None if number is None else (1, number)
        if rank in (2, 3) and type(value) is str:
            return (rank, value)
        return None

    def position(self, name: str) -> int | None:
        if self._positions is None:
            self._positions = {column.name: number for number, column in enumerate(self.columns)}
        return self._positions.get(name)

    def cells_per_row(self, names: Sequence[str]) -> int:
        return len(names)

    def cells(
        self,
        index: int,
        names: Sequence[str],
        *,
        max_chars: int | None = None,
        max_bytes: int | None = None,
        known: dict[int, int] | None = None,
    ) -> dict[str, Cell]:
        known = {} if known is None else known
        cells: dict[str, Cell] = {}
        for name in names:
            number = self.position(name)
            if number is None:
                continue
            value = self.raw(index, number)
            if value is _ABSENT:
                continue
            if isinstance(value, _BadLine):
                cells[name] = _shown(
                    value.raw,
                    max_chars=max_chars,
                    max_bytes=max_bytes,
                    length=value.raw_length,
                )
                continue
            column = self.columns[number]
            cells[name] = _cell(
                column.type,
                column.is_list,
                value,
                max_chars=max_chars,
                max_bytes=max_bytes,
                known=known,
                subtable_columns=column.subtable_columns,
            )
        return cells

    def page_cells(
        self, indexes: Sequence[int], names: Sequence[str], *, max_chars: int
    ) -> list[dict[str, Cell]]:
        known: dict[int, int] = {}
        return [self.cells(index, names, max_chars=max_chars, known=known) for index in indexes]


def _schema(table: _JsonlTable) -> TableSchema:
    fields: list[TableField] = []
    for column in table.columns:
        sort_note: str | None = None
        if column.is_list:
            sort_note = _LIST_SORT_NOTE
        elif column.type in ("date", "datetime"):
            sort_note = _DATE_SORT_NOTE
        elif column.type == "unknown":
            sort_note = _UNKNOWN_SORT_NOTE
        elif column.type == "json":
            sort_note = _JSON_SORT_NOTE
        fields.append(
            TableField(
                name=column.name,
                type=column.type,
                list=column.is_list,
                sortable=(not column.is_list and column.type != "json"),
                sort_note=sort_note,
                filterable=True,
                numeric=(not column.is_list and column.type in ("integer", "real")),
            )
        )
    return TableSchema(
        table="",
        fields=tuple(fields),
        key=(),
        default_columns=tuple(column.name for column in table.columns),
    )


# ── Streaming parser ───────────────────────────────────────────


def _iter_jsonl_lines(data: bytes) -> Iterator[tuple[bytes, bool]]:
    """Yield ``(line_without_terminator, complete)`` splitting only on CRLF, LF, or CR.

    A final chunk with no line terminator — or ending in a bare trailing ``\\r`` at EOF
    where a bounded window may have split ``\\r\\n`` — is marked ``complete=False``.
    """

    pos = 0
    end = len(data)
    for match in _LINE_SPLIT.finditer(data):
        line = data[pos : match.start()]
        term = match.group(0)
        pos = match.end()
        complete = not (term == b"\r" and pos == end)
        yield line, complete
    if pos < end:
        yield data[pos:], False


def _inspect_nested(
    obj: dict[str, Any], *, max_depth: int, remaining_nodes: int
) -> tuple[int, int] | str:
    """Check container nesting depth and count nested containers/scalars inside *obj*.

    Returns ``(nested_containers, nested_scalars)``, ``"depth"`` if nesting exceeds
    *max_depth*, or ``"budget"`` if nested nodes exceed *remaining_nodes*.
    """

    stack: list[tuple[Any, int]] = []
    nested_containers = 0
    nested_scalars = 0
    for val in obj.values():
        vtype = type(val)
        if vtype is dict or vtype is list:
            nested_containers += 1
            if nested_containers > remaining_nodes:
                return "budget"
            stack.append((val, 1))
    if not stack:
        return 0, 0
    while stack:
        current, level = stack.pop()
        if level > max_depth:
            return "depth"
        children: Any = current.values() if type(current) is dict else current
        if not children:
            continue
        next_level = level + 1
        if next_level > max_depth:
            return "depth"
        for child in children:
            ctype = type(child)
            if ctype is dict or ctype is list:
                nested_containers += 1
                if nested_containers + nested_scalars > remaining_nodes:
                    return "budget"
                stack.append((child, next_level))
            else:
                nested_scalars += 1
                if nested_containers + nested_scalars > remaining_nodes:
                    return "budget"
    return nested_containers, nested_scalars


def _retain_row_keys(
    obj: dict[str, Any], keys: dict[str, None]
) -> tuple[dict[str, Any], list[str], bool]:
    """Select retained fields for *obj* without mutating *keys* or scanning past the cap.

    Returns ``(stored_obj, new_keys_to_add, row_fields_cut)``.
    """

    if len(keys) >= JSONL_MAX_FIELDS:
        if len(obj) > len(keys):
            return {k: obj[k] for k in keys if k in obj}, [], True
        extra = False
        for key in obj:
            if key not in keys:
                extra = True
                break
        if extra:
            return {k: v for k, v in obj.items() if k in keys}, [], True
        return obj, [], False

    room = JSONL_MAX_FIELDS - len(keys)
    new_keys: list[str] = []
    cut = False
    for key in obj:
        if key not in keys:
            if len(new_keys) >= room:
                cut = True
                break
            new_keys.append(key)
    if not cut:
        return obj, new_keys, False
    retained = set(new_keys)
    pruned = {k: obj[k] for k in keys if k in obj}
    for k in retained:
        pruned[k] = obj[k]
    return pruned, new_keys, True


def parse_jsonl_table(data: bytes, *, has_more: bool, generation: str) -> _JsonlTable:
    """Parse one bounded read of a JSONL/NDJSON file into a :class:`_JsonlTable`.

    ``has_more`` says the read stopped at ``JSONL_PARSE_MAX_BYTES``, so a final line
    without a trailing newline may be cut mid-record and is dropped.
    """

    source_bytes = len(data)
    if data.startswith(_BOM):
        data = data[len(_BOM) :]

    rows: list[_RowData] = []
    sample_objects: list[dict[str, Any]] = []
    keys: dict[str, None] = {}
    cells = 0
    nested_containers = 0
    nested_scalars = 0
    rows_cut = has_more
    fields_cut = False
    valid_objects = 0
    has_bad_lines = False
    first_bad_detail: str | None = None

    line_no = 0
    for stripped, complete in _iter_jsonl_lines(data):
        line_no += 1
        if has_more and not complete:
            # The window ended mid-line at the byte bound; drop the incomplete trailing line.
            rows_cut = True
            break
        if not stripped.strip():
            continue

        bad_reason: str | None = None
        raw_preview: str = ""
        raw_length = 0
        line_text: str = ""
        parsed: Any = None
        try:
            line_text = stripped.decode("utf-8")
        except UnicodeDecodeError as exc:
            bad_reason = f"invalid UTF-8 at byte {exc.start}: {exc.reason}"
            decoded = stripped.decode("utf-8", errors="replace")
            raw_length = len(decoded)
            raw_preview = decoded[:JSONL_RAW_ERROR_MAX_CHARS]
        else:
            try:
                parsed = json.loads(line_text)
            except (json.JSONDecodeError, ValueError) as exc:
                detail = exc.msg if isinstance(exc, json.JSONDecodeError) else str(exc)
                bad_reason = f"invalid JSON: {detail}"
                raw_length = len(line_text)
                raw_preview = line_text[:JSONL_RAW_ERROR_MAX_CHARS]
            except RecursionError:
                bad_reason = "JSON nesting exceeds maximum depth"
                raw_length = len(line_text)
                raw_preview = line_text[:JSONL_RAW_ERROR_MAX_CHARS]
            else:
                if not isinstance(parsed, dict):
                    bad_reason = f"expected a JSON object, got {_describe(parsed)}"
                    raw_length = len(line_text)
                    raw_preview = line_text[:JSONL_RAW_ERROR_MAX_CHARS]

        if bad_reason is None:
            obj: dict[str, Any] = parsed
            stored_obj, new_keys, row_fields_cut = _retain_row_keys(obj, keys)
            remaining_nested = JSONL_MAX_NESTED_NODES - (nested_containers + nested_scalars)
            nested = _inspect_nested(
                stored_obj, max_depth=JSONL_MAX_DEPTH, remaining_nodes=remaining_nested
            )
            if isinstance(nested, tuple):
                row_containers, row_scalars = nested
                row_cells = len(stored_obj)
                if len(rows) >= JSONL_MAX_ROWS or cells + row_cells > JSONL_MAX_CELLS:
                    rows_cut = True
                    break
                for key in new_keys:
                    keys[key] = None
                if row_fields_cut:
                    fields_cut = True
                rows.append(stored_obj)
                valid_objects += 1
                cells += row_cells
                nested_containers += row_containers
                nested_scalars += row_scalars
                if len(sample_objects) < JSONL_TYPE_SAMPLE_ROWS:
                    sample_objects.append(stored_obj)
                continue
            if nested == "depth":
                bad_reason = "JSON nesting exceeds maximum depth"
                raw_length = len(line_text)
                raw_preview = line_text[:JSONL_RAW_ERROR_MAX_CHARS]
            else:
                if valid_objects == 0:
                    bad_reason = "JSON object exceeds maximum nested value limit"
                    raw_length = len(line_text)
                    raw_preview = line_text[:JSONL_RAW_ERROR_MAX_CHARS]
                else:
                    rows_cut = True
                    break

        if first_bad_detail is None:
            first_bad_detail = f"Line {line_no}: {bad_reason}"
        if len(rows) >= JSONL_MAX_ROWS or cells + 2 > JSONL_MAX_CELLS:
            rows_cut = True
            break
        rows.append(
            _BadLine(
                line_no=line_no,
                error=bad_reason,
                raw=raw_preview,
                raw_length=raw_length,
            )
        )
        cells += 2
        has_bad_lines = True

    if valid_objects == 0:
        if first_bad_detail is not None:
            raise SourceUnreadableError(
                "This JSONL file does not hold JSON objects to show as a table.",
                detail=first_bad_detail,
            )
        if has_more:
            detail_msg = (
                f"No JSON objects appeared within the {JSONL_PARSE_MAX_BYTES / 2**20:g} MiB read limit."
                if line_no > 1
                else f"The first line exceeds the {JSONL_PARSE_MAX_BYTES / 2**20:g} MiB read limit."
            )
            raise SourceUnreadableError(
                "This JSONL file does not hold JSON objects to show as a table.",
                detail=detail_msg,
            )
        # Truly empty or whitespace-only file: empty table with no columns.
        return _JsonlTable(
            generation=generation,
            columns=(),
            rows=[],
            rows_cut=False,
            fields_cut=False,
            parsed_bytes=source_bytes,
        )

    ordered_keys = list(keys)
    raw_names = list(ordered_keys)
    if has_bad_lines:
        raw_names.extend(("$parse_error", "$raw"))
    names = _field_names(raw_names)

    columns: list[_Field] = []
    for key, name in zip(ordered_keys, names[: len(ordered_keys)], strict=True):
        sampled_values = [row[key] for row in sample_objects if key in row]
        field_type, is_list = _infer_field(sampled_values)
        sub_cols = (
            _infer_subtable_columns(sampled_values)
            if (not is_list and field_type in ("json", "unknown"))
            else None
        )
        columns.append(
            _Field(
                name=name,
                key=key,
                type=field_type,
                is_list=is_list,
                subtable_columns=sub_cols,
            )
        )
    if has_bad_lines:
        err_name, raw_name = names[-2], names[-1]
        columns.append(_Field(name=err_name, key=_PARSE_ERROR_KEY, type="text", is_list=False))
        columns.append(_Field(name=raw_name, key=_RAW_KEY, type="text", is_list=False))

    parsed_bytes = (
        source_bytes * _HELD_BYTES_PER_SOURCE_BYTE
        + len(rows) * _HELD_BYTES_PER_ROW
        + cells * _HELD_BYTES_PER_CELL
        + nested_containers * _HELD_BYTES_PER_NESTED_CONTAINER
        + nested_scalars * _HELD_BYTES_PER_NESTED_SCALAR
    )
    return _JsonlTable(
        generation=generation,
        columns=tuple(columns),
        rows=rows,
        rows_cut=rows_cut,
        fields_cut=fields_cut,
        parsed_bytes=parsed_bytes,
    )


# ── Refusal cache & TableSource ────────────────────────────────


@dataclass(frozen=True, slots=True)
class _Refusal:
    """A cached refusal for one generation of a JSONL file that holds no JSON objects."""

    generation: str
    reason: str
    detail: str = ""

    @property
    def held_bytes(self) -> int:
        return len(self.reason) + len(self.detail)


JSONL_CACHE: MemoryCache[_JsonlTable | _Refusal] = MemoryCache(
    max_entries=lambda: JSONL_CACHE_MAX_ENTRIES,
    max_bytes=lambda: JSONL_CACHE_MAX_BYTES,
)
register_root_callback(JSONL_CACHE.clear)


class JsonlSource:
    """The table source for one generic ``.jsonl`` or ``.ndjson`` file."""

    def __init__(self, handle: TableHandle) -> None:
        self._handle = handle

    def generation(self) -> str:
        return content_generation(self._handle)

    def _build(self, generation: str) -> _JsonlTable | _Refusal:
        window = self._handle.read_window(max_bytes=JSONL_PARSE_MAX_BYTES)
        try:
            return parse_jsonl_table(window.data, has_more=window.has_more, generation=generation)
        except SourceUnreadableError as exc:
            detail = exc.details.get("detail")
            return _Refusal(
                generation=generation,
                reason=str(exc),
                detail=detail if isinstance(detail, str) else "",
            )

    def _table(self) -> _JsonlTable:
        generation = self.generation()
        found = JSONL_CACHE.load(
            self._handle.ref.identity, generation, lambda: self._build(generation)
        )
        if isinstance(found, _Refusal):
            raise SourceUnreadableError(
                found.reason, **({"detail": found.detail} if found.detail else {})
            )
        return found

    @staticmethod
    def _require_table(table: str) -> None:
        if table:
            raise TableNotFoundError(
                f"a JSONL file is one table and has no table {table!r}", table=table
            )

    def tables(self) -> Sequence[TableInfo]:
        return (TableInfo(id="", label=self._handle.name, group="tables", keyed=False),)

    def schema(self, table: str) -> TableSchema:
        self._require_table(table)
        return self._table().schema()

    def rows(self, table: str, query: TableQuery, budget: Budget) -> TablePage:
        self._require_table(table)
        parsed = self._table()
        indexes = len(parsed.sort_indexes)
        page = memory.page(parsed, query, budget)
        if len(parsed.sort_indexes) != indexes:
            JSONL_CACHE.trim()
        return page

    def record(self, table: str, key: str, budget: Budget) -> TableRecord:
        self._require_table(table)
        parsed = self._table()
        index = memory.row_index(parsed, key)
        row = parsed.rows[index]
        diagnostics = (row.diagnostic,) if isinstance(row, _BadLine) else ()
        return TableRecord(
            key=key,
            cells=parsed.cells(
                index, parsed.schema().default_columns, max_bytes=TABLE_RECORD_VALUE_BYTES
            ),
            generation=parsed.generation,
            positional=True,
            diagnostics=diagnostics,
        )

    def card(self, table: str, key: str, budget: Budget) -> TableCard:
        self._require_table(table)
        parsed = self._table()
        index = memory.row_index(parsed, key)
        names = parsed.schema().default_columns[: TABLE_CARD_MAX_FIELDS + 1]
        cells = parsed.cells(index, names, max_chars=TABLE_CELL_PREVIEW_CHARS)
        label = cells.pop(names[0], None) if names else None
        row = parsed.rows[index]
        if label is None and isinstance(row, _BadLine):
            label = _shown(row.diagnostic, max_chars=TABLE_CELL_PREVIEW_CHARS, max_bytes=None)
        return TableCard(key=key, label=label, cells=cells, generation=parsed.generation)


def adapter(handle: TableHandle) -> JsonlSource:
    """The ``[[table_source]]`` adapter for the ``unknown-jsonl`` kind."""

    return JsonlSource(handle)


__all__ = [
    "JSONL_BUDGET_CHECK_ROWS",
    "JSONL_CACHE",
    "JSONL_CACHE_MAX_BYTES",
    "JSONL_CACHE_MAX_ENTRIES",
    "JSONL_MAX_CELLS",
    "JSONL_MAX_FIELDS",
    "JSONL_MAX_ROWS",
    "JSONL_NESTED_READ_CHARS",
    "JSONL_PARSE_MAX_BYTES",
    "JSONL_RAW_ERROR_MAX_CHARS",
    "JSONL_TYPE_SAMPLE_ROWS",
    "JsonlSource",
    "adapter",
    "parse_jsonl_table",
]
