"""Project one immutable SoftSchema snapshot onto the shared table protocol."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import stat
import sys
import threading
from array import array
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from datetime import date, datetime
from json.encoder import encode_basestring
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, cast

from metabrowser.builtin_plugins.table import memory
from metabrowser.plugin_api import (
    TABLE_CARD_MAX_FIELDS,
    TABLE_CELL_PREVIEW_CHARS,
    TABLE_RECORD_VALUE_BYTES,
    BackrefCount,
    Budget,
    Cell,
    DirectoryRef,
    FieldRef,
    FieldType,
    RecordNotFoundError,
    SourceUnreadableError,
    TableCard,
    TableField,
    TableInfo,
    TableNotFoundError,
    TablePage,
    TableQuery,
    TableRecord,
    TableRow,
    TableSchema,
    coerce_filter_value,
    cut_utf8,
    integer_cell,
    is_nonempty_object_array,
    is_object_array,
    parse_position_key,
    real_cell,
    register_root_callback,
    stored_cell,
    subtable_columns_from_items,
    subtable_from_items,
    text_cell,
)
from metabrowser.structured_nodes import encode_json_pointer

from .indexer import INDEX_WAIT_SECONDS, CollectionVersion, index_for
from .offer import (
    POINTER_BYTES,
    collection_scope,
    is_valid_external_markdown_path,
    offers_collection,
)
from .schema_meta import ResolvedFieldMeta, resolve_top_level_fields, schema_root_metadata

if TYPE_CHECKING:
    from softschema.collection import CollectionRecord, CollectionScan, CollectionSchema

_PROBLEMS: Final = "$problems"
_PAGE_COLUMNS: Final = 12
_MAX_TITLE_LABEL_CHARS: Final = 40
_BODY_MARKDOWN_MAX_BYTES: Final = 256 * 1024
# Bounded disk read cap for externalized Markdown record bodies (`body_external = 1`).
# Accommodates frontmatter up to `POINTER_BYTES` (64 KiB) plus full `_BODY_MARKDOWN_MAX_BYTES`
# (256 KiB) and matches `softschema.collection`'s 1 MiB `max_file_bytes` ceiling.
_EXTERNAL_BODY_READ_MAX_BYTES: Final = 1024 * 1024
_JSON_CELL_MAX_NODES: Final = 10_000
_REF_SCAN_MAX_DEPTH: Final = 4
_REF_SCAN_MAX_NODES: Final = 256
_LIST_PAGE_MAX_ITEMS: Final = 32
_LIST_RECORD_MAX_ITEMS: Final = 500
_LABEL_FIELD_NAMES: Final = (
    "name",
    "title",
    "label",
    "short_name",
    "company_name",
    "display_name",
)
_ID_SUFFIXES: Final = ("_id", "_ids", "_ref", "_refs", "_key", "_keys")
_TIER_RANKS: Final[Mapping[str, int]] = {
    "core": -1,
    "primary": -1,
    "headline": -1,
    "summary": -1,
    "secondary": 1,
    "detail": 1,
    "optional": 1,
    "provenance": 2,
    "audit": 2,
    "metadata": 2,
    "internal": 2,
}


def record_key_for_path(path: str) -> str:
    """Stable opaque row key for one collection-relative record *path*."""
    return "r." + hashlib.sha256(path.encode("utf-8")).hexdigest()


def _strip_frontmatter(text: str) -> str | None:
    """Return the body after a complete YAML ``---`` frontmatter block, or ``None``."""
    if not text:
        return None
    first_nl = text.find("\n")
    first_end = len(text) if first_nl == -1 else first_nl
    first_line = text[:first_end]
    if first_line.endswith("\r"):
        first_line = first_line[:-1]
    if first_line.rstrip(" \t") != "---":
        return None
    if first_nl == -1:
        return None
    meta_start = first_nl + 1
    cursor = meta_start
    while cursor < len(text):
        nl = text.find("\n", cursor)
        line_end = len(text) if nl == -1 else nl
        next_pos = len(text) if nl == -1 else nl + 1
        line = text[cursor:line_end]
        if line.endswith("\r"):
            line = line[:-1]
        if line.rstrip(" \t") == "---":
            if not text[meta_start:cursor].strip(" \t\r\n"):
                return None
            return text[next_pos:]
        cursor = next_pos
    return None


def _read_external_markdown_body(
    collection_root: Path,
    served_root: Path,
    rel_path: str,
    max_body_bytes: int,
) -> str | None:
    """Read an externalized Markdown record body safely from its authoritative file on disk.

    Walks every directory segment via ``dir_fd`` with ``O_DIRECTORY | O_NOFOLLOW`` and opens
    the final ``.md`` leaf with ``O_NOFOLLOW | O_NONBLOCK`` so neither intermediate directory
    symlinks nor leaf symlinks can escape ``collection_root`` or ``served_root``.
    """
    if not is_valid_external_markdown_path(rel_path):
        return None
    parts = rel_path.split("/")
    try:
        resolved_root = collection_root.resolve(strict=True)
        resolved_served = served_root.resolve(strict=True)
        if not resolved_root.is_relative_to(resolved_served):
            return None
        dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_CLOEXEC", 0)
        step_dir_flags = dir_flags | getattr(os, "O_NOFOLLOW", 0)
        leaf_flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_CLOEXEC", 0)
        )
        cur_fd = os.open(resolved_root, dir_flags)
        leaf_fd = -1
        try:
            for segment in parts[:-1]:
                next_fd = os.open(segment, step_dir_flags, dir_fd=cur_fd)
                os.close(cur_fd)
                cur_fd = next_fd
            leaf_fd = os.open(parts[-1], leaf_flags, dir_fd=cur_fd)
        finally:
            os.close(cur_fd)
    except (OSError, ValueError):
        return None
    try:
        with os.fdopen(leaf_fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                return None
            read_limit = max(_EXTERNAL_BODY_READ_MAX_BYTES, max_body_bytes + POINTER_BYTES + 4096)
            raw = stream.read(read_limit)
    except OSError:
        return None
    text = raw.decode("utf-8-sig", errors="replace")
    body = _strip_frontmatter(text)
    if body is None or not body.strip():
        return None
    return cut_utf8(body, max_body_bytes)


def _is_nan(value: object) -> bool:
    return isinstance(value, float) and math.isnan(value)


def _safe_int_text(value: int) -> str:
    limit = sys.get_int_max_str_digits()
    if limit and value.bit_length() // 3 + 1 > limit:
        try:
            return str(value)
        except ValueError:
            return hex(value)
    return str(value)


def _type(value: object) -> FieldType:
    if isinstance(value, str):
        return "text"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "real"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, date):
        return "date"
    return "json"


def _is_scalar(value: object) -> bool:
    return isinstance(value, (str, bool, int, float, date, datetime))


def _scalar_text(value: object) -> str | None:
    if value is None or _is_nan(value):
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        return repr(value)
    if isinstance(value, int):
        return _safe_int_text(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return None


def _key_str(value: object) -> str | None:
    if isinstance(value, str):
        stripped = value.strip()
        return value if stripped else None
    if type(value) is int:
        return _safe_int_text(value)
    return None


def _sanitize_scalar(item: object) -> Any:
    if item is None or isinstance(item, bool):
        return item
    if isinstance(item, int):
        text = _safe_int_text(item)
        return text if text.startswith(("0x", "-0x")) else item
    if isinstance(item, float):
        if math.isfinite(item):
            return item
        if math.isnan(item):
            return "NaN"
        return "Infinity" if item > 0 else "-Infinity"
    if isinstance(item, str):
        return item
    if isinstance(item, (date, datetime)):
        return item.isoformat()
    if isinstance(item, (bytes, bytearray)):
        return bytes(item[:256]).hex()
    return str(item)


def _json_safe(value: object, *, max_nodes: int = _JSON_CELL_MAX_NODES) -> tuple[Any, bool]:
    """Iteratively sanitize *value* for strict JSON serialization within *max_nodes*."""
    nodes = 0
    truncated = False

    if not isinstance(value, (Mapping, list)):
        return _sanitize_scalar(value), False

    holder: list[Any] = [None]
    stack: list[tuple[Any, Any, Any]] = [(value, holder, 0)]
    while stack:
        current, parent, slot = stack.pop()
        nodes += 1
        if nodes > max_nodes:
            parent[slot] = "…"
            truncated = True
            continue
        if isinstance(current, Mapping):
            out_map: dict[str, Any] = {}
            parent[slot] = out_map
            pending: list[tuple[str, Any]] = []
            mapping: Mapping[Any, Any] = current
            for k, v in mapping.items():
                key_name = k if isinstance(k, str) else str(_sanitize_scalar(k))
                if isinstance(v, (Mapping, list)):
                    nodes += 1
                    if nodes > max_nodes:
                        out_map[key_name] = "…"
                        truncated = True
                        break
                    out_map[key_name] = None
                    pending.append((key_name, v))
                else:
                    nodes += 1
                    if nodes > max_nodes:
                        out_map[key_name] = "…"
                        truncated = True
                        break
                    out_map[key_name] = _sanitize_scalar(v)
            for key_name, child in reversed(pending):
                stack.append((child, out_map, key_name))
        else:
            items: list[Any] = current
            out_list: list[Any] = []
            parent[slot] = out_list
            pending_list: list[tuple[int, Any]] = []
            for idx, item in enumerate(items):
                if isinstance(item, (Mapping, list)):
                    nodes += 1
                    if nodes > max_nodes:
                        out_list.append("…")
                        truncated = True
                        break
                    out_list.append(None)
                    pending_list.append((idx, item))
                else:
                    nodes += 1
                    if nodes > max_nodes:
                        out_list.append("…")
                        truncated = True
                        break
                    out_list.append(_sanitize_scalar(item))
            for idx, child in reversed(pending_list):
                stack.append((child, out_list, idx))
    return holder[0], truncated


_PREVIEW_END: Final[Any] = object()


def _json_preview_string(text: str, limit: int) -> str:
    return encode_basestring(text if len(text) <= limit else text[: limit + 1])


def _json_preview_scalar(item: object, remaining: int) -> str:
    if item is None:
        return "null"
    if isinstance(item, bool):
        return "true" if item else "false"
    if isinstance(item, int):
        text = _safe_int_text(item)
        return _json_preview_string(text, remaining) if text.startswith(("0x", "-0x")) else text
    if isinstance(item, float):
        if math.isfinite(item):
            return float.__repr__(item)
        if math.isnan(item):
            return '"NaN"'
        return '"Infinity"' if item > 0 else '"-Infinity"'
    if isinstance(item, str):
        return _json_preview_string(item, remaining)
    if isinstance(item, (date, datetime)):
        return encode_basestring(item.isoformat())
    if isinstance(item, (bytes, bytearray)):
        return encode_basestring(bytes(item[:256]).hex())
    return _json_preview_string(str(item), remaining)


def _json_preview_text(value: object, limit: int) -> str:
    """Serialize *value* as compact JSON, stopping once output exceeds *limit* characters.

    Returns the complete JSON text when it fits within *limit*, or the first ``limit + 1``
    characters otherwise so grid previews stay strictly ``O(limit)`` regardless of nested
    container size.
    """
    parts: list[str] = []
    written = 0
    members: list[Iterator[Any]] = []
    mappings: list[bool] = []
    firsts: list[bool] = []
    closes: list[str] = []
    item: Any = value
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
            piece = _json_preview_scalar(item, max(limit - written, 0))
        parts.append(piece)
        written += len(piece)
        while members:
            if written > limit:
                return "".join(parts)[: limit + 1]
            member = next(members[-1], _PREVIEW_END)
            if member is _PREVIEW_END:
                members.pop()
                mappings.pop()
                firsts.pop()
                parts.append(closes.pop())
                written += 1
                continue
            before = "" if firsts[-1] else ","
            firsts[-1] = False
            if mappings[-1]:
                raw_key, item = member
                key_name = raw_key if isinstance(raw_key, str) else str(_sanitize_scalar(raw_key))
                before += _json_preview_string(key_name, max(limit - written, 0)) + ":"
            else:
                item = member
            if before:
                parts.append(before)
                written += len(before)
                if written > limit:
                    return "".join(parts)[: limit + 1]
            break
        else:
            return "".join(parts)[: limit + 1]


def _json_value(value: object, *, max_nodes: int = _JSON_CELL_MAX_NODES) -> tuple[str, Any, bool]:
    wire, truncated = _json_safe(value, max_nodes=max_nodes)
    try:
        encoded = json.dumps(wire, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return encoded, wire, truncated
    except (TypeError, ValueError):
        text = str(value)
        return json.dumps(text, ensure_ascii=False), text, True


def _sort(value: object) -> memory.SortKey:
    if value is None or _is_nan(value):
        return memory.NULL_KEY
    if isinstance(value, (bool, int, float)):
        return (1, value)
    if isinstance(value, str):
        return (2, value.casefold())
    if isinstance(value, (date, datetime)):
        return (2, value.isoformat().casefold())
    return (3, _json_preview_text(value, TABLE_CELL_PREVIEW_CHARS)[:TABLE_CELL_PREVIEW_CHARS])


def _number_operand(raw: str) -> int | float | None:
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        parsed = float(raw)
    except ValueError:
        return None
    return None if math.isnan(parsed) else parsed


@dataclass(frozen=True, slots=True)
class _Row:
    path: str
    values: dict[str, Any]
    record: CollectionRecord | None = None
    key: str = dc_field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", record_key_for_path(self.path))


@dataclass(frozen=True, slots=True)
class _Location:
    table: str
    row: _Row


def _label(row: _Row, key_field: str | None = None) -> str:
    candidates = (*_LABEL_FIELD_NAMES, *((key_field,) if key_field else ()), "id")
    for name in dict.fromkeys(candidates):
        value = row.values.get(name)
        if isinstance(value, str) and value.strip():
            return value[:TABLE_CELL_PREVIEW_CHARS]
    return row.path


_STRUCTURED_RECORD_EXTS: Final = (".json", ".yaml", ".yml")


def _is_valid_utf8_key(key: str) -> bool:
    if key.isascii():
        return True
    try:
        key.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _record_subtable_pointer(row: _Row, field_name: str) -> str | None:
    """JSON Pointer for a nested object-array field in a JSON/YAML SoftSchema record.

    Returns ``None`` for Markdown frontmatter records (which have no standalone wrapped
    table view and render inline in Record Detail) and for invalid UTF-8 keys.
    """
    rec = row.record
    if rec is None or not row.path.lower().endswith(_STRUCTURED_RECORD_EXTS):
        return None
    if not _is_valid_utf8_key(field_name):
        return None
    if rec.envelope:
        if not _is_valid_utf8_key(rec.envelope):
            return None
        return encode_json_pointer((rec.envelope, field_name))
    return encode_json_pointer((field_name,))


def _infer_object_array_columns(
    values: Sequence[Any],
    *,
    schema_object_array: bool,
) -> tuple[str, ...] | None:
    """Return fallback subtable columns when *values* represent an object-array column."""
    non_null = [v for v in values if v is not None and not _is_nan(v)]
    sample_items: list[Mapping[Any, Any]] = []
    observed_object_array = False
    if non_null and all(isinstance(v, list) for v in non_null):
        all_compatible = True
        for lst in non_null:
            if not lst:
                continue
            if not is_object_array(lst):
                all_compatible = False
                break
            observed_object_array = True
            if len(sample_items) < 32:
                for item in lst:
                    if isinstance(item, Mapping):
                        sample_items.append(item)
                        if len(sample_items) >= 32:
                            break
        if not all_compatible:
            observed_object_array = False
            sample_items = []
    if not (schema_object_array or observed_object_array):
        return None
    if not sample_items and schema_object_array:
        for v in non_null:
            if is_object_array(v):
                for item in v:
                    if isinstance(item, Mapping):
                        sample_items.append(item)
                        if len(sample_items) >= 32:
                            break
            if len(sample_items) >= 32:
                break
    return subtable_columns_from_items(sample_items) if sample_items else ()


class _Memory:
    def __init__(
        self,
        schema: TableSchema,
        rows: tuple[_Row, ...],
        *,
        locations: Mapping[str, _Location],
        table_keys: Mapping[tuple[str, str], _Row],
        key_fields: Mapping[str, str | None],
        ref_index: Mapping[tuple[str, str, str], tuple[int, ...]],
        state_column: str,
        generation: str,
        complete: bool,
        object_array_cols: Mapping[str, tuple[str, ...]] | None = None,
    ) -> None:
        self._schema = schema
        self.rows = rows
        self.locations = locations
        self.table_keys = table_keys
        self.key_fields = key_fields
        self.ref_index = ref_index
        self.state_column = state_column
        self.generation = generation
        self.object_array_cols: Mapping[str, tuple[str, ...]] = (
            dict(object_array_cols) if object_array_cols else {}
        )
        self.rows_cut = self.truncated = not complete
        self.sort_indexes: dict[str, array[int]] = {}
        self.lock = threading.Lock()
        self.fields = {item.name: item for item in schema.fields}
        self._rows_by_key = {row.key: row for row in rows}
        counts: Counter[str] = Counter()
        for row in rows:
            st = row.values.get(state_column)
            if isinstance(st, str) and st:
                counts[st] += 1
        self.state_counts: dict[str, int] = dict(sorted(counts.items()))

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def columns(self) -> tuple[TableField, ...]:
        return self._schema.fields

    @property
    def budget_check_rows(self) -> int:
        return memory.BUDGET_CHECK_ROWS

    def schema(self) -> TableSchema:
        return self._schema

    def row_by_key(self, key: str) -> _Row | None:
        return self._rows_by_key.get(key)

    def _value(self, index: int, column: int) -> Any:
        return self.rows[index].values.get(self.columns[column].name)

    def is_null(self, index: int, column: int) -> bool:
        value = self._value(index, column)
        return value is None or _is_nan(value)

    def sort_key(self, index: int, column: int) -> memory.SortKey:
        return _sort(self._value(index, column))

    def list_keys(self, index: int, column: int) -> tuple[memory.SortKey, ...] | None:
        value = self._value(index, column)
        if not isinstance(value, list):
            return None
        return tuple(_sort(item) for item in value if item is not None and not _is_nan(item))

    def text(self, index: int, column: int) -> str | None:
        value = self._value(index, column)
        if value is None:
            return None
        if isinstance(value, list) and self.columns[column].list:
            parts = [text for item in value if (text := _scalar_text(item)) is not None]
            return ", ".join(parts)
        return _scalar_text(value)

    def operand_key(self, column: int, raw: str) -> memory.SortKey:
        col = self.columns[column]
        if col.type == "unknown":
            number = _number_operand(raw)
            if number is not None:
                return (1, number)
            return (2, raw.casefold())
        return _sort(coerce_filter_value(col, raw))

    def cursor_key(self, column: int, rank: int, value: Any) -> memory.SortKey | None:
        if rank == 0:
            return memory.NULL_KEY
        if rank == 1:
            if type(value) is bool:
                return (1, value)
            number = memory.cursor_number(value)
            if number is None or (isinstance(number, float) and math.isnan(number)):
                return None
            return (1, number)
        if rank in (2, 3) and type(value) is str:
            return (rank, value)
        return None

    def cells_per_row(self, names: Sequence[str]) -> int:
        return len(names)

    def _resolve_target(self, target_table: str, key_value: str) -> _Row | None:
        found = self.table_keys.get((target_table, key_value))
        if found is not None:
            return found
        location = self.locations.get(key_value)
        if location is not None and location.table == target_table:
            return location.row
        return None

    def _scalar_cell(self, value: Any, *, max_chars: int | None, max_bytes: int | None) -> Cell:
        if value is None:
            return None
        if isinstance(value, str):
            return text_cell(value, max_chars=max_chars, max_bytes=max_bytes)
        if isinstance(value, bool):
            return value
        if type(value) is int:
            return integer_cell(value)
        if isinstance(value, float):
            return real_cell(value)
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        return text_cell(str(value), max_chars=max_chars, max_bytes=max_bytes)

    def cells(
        self,
        index: int,
        names: Sequence[str],
        *,
        max_chars: int | None = None,
        max_bytes: int | None = None,
    ) -> dict[str, Cell]:
        return self.cells_for(self.rows[index], names, max_chars=max_chars, max_bytes=max_bytes)

    def cells_for(
        self,
        row: _Row,
        names: Sequence[str],
        *,
        max_chars: int | None,
        max_bytes: int | None,
        source_wire: Callable[[str], str] | None = None,
    ) -> dict[str, Cell]:
        cells: dict[str, Cell] = {}
        for name in names:
            if name not in row.values:
                continue
            value = row.values[name]
            field = self.fields[name]
            if value is None:
                cells[name] = None
                continue

            # First-class scalar list cells (including lists of references such as related_term_ids).
            if field.list and isinstance(value, list):
                item_cap = _LIST_PAGE_MAX_ITEMS if max_chars is not None else _LIST_RECORD_MAX_ITEMS
                window = value[:item_cap]
                if all(item is None or _is_scalar(item) for item in window):
                    remaining_bytes = max_bytes
                    rendered_items: list[Cell] = []
                    list_truncated = len(value) > item_cap
                    for item in window:
                        if field.ref is not None and (key_val := _key_str(item)) is not None:
                            target_row = self._resolve_target(field.ref.table, key_val)
                            if target_row is not None:
                                elem: Cell = {
                                    "ref": {
                                        "table": field.ref.table,
                                        "key": target_row.key,
                                        "label": _label(
                                            target_row, self.key_fields.get(field.ref.table)
                                        ),
                                    }
                                }
                            else:
                                elem = {
                                    "ref": {
                                        "table": field.ref.table,
                                        "key": None,
                                        "label": key_val,
                                        "missing": True,
                                    }
                                }
                        else:
                            elem = self._scalar_cell(
                                item, max_chars=max_chars, max_bytes=remaining_bytes
                            )
                        if remaining_bytes is not None:
                            cost = (
                                len(elem.encode("utf-8"))
                                if isinstance(elem, str)
                                else len(json.dumps(elem, ensure_ascii=False).encode("utf-8"))
                            ) + 2
                            if cost > remaining_bytes and rendered_items:
                                list_truncated = True
                                break
                            remaining_bytes = max(0, remaining_bytes - cost)
                        rendered_items.append(elem)
                    if list_truncated and field.ref is None:
                        sample_texts = [
                            text
                            for item in value[: min(len(value), 2048)]
                            if (text := _scalar_text(item)) is not None
                        ]
                        joined = ", ".join(sample_texts)
                        total_chars = len(joined)
                        if len(value) > 2048:
                            joined += ", …"
                            total_chars = max(total_chars, len(joined) + (len(value) - 2048) * 4)
                        preview_text = joined
                        if max_chars is not None and len(preview_text) > max_chars:
                            preview_text = preview_text[:max_chars]
                        if max_bytes is not None:
                            preview_text = cut_utf8(preview_text, max_bytes)
                        if len(preview_text) >= total_chars:
                            total_chars = len(preview_text) + 1
                        cells[name] = {"text": preview_text, "length": total_chars}
                    else:
                        cells[name] = rendered_items
                    continue

            # Scalar reference cell.
            if (
                field.ref is not None
                and not field.list
                and (key_val := _key_str(value)) is not None
            ):
                target_row = self._resolve_target(field.ref.table, key_val)
                if target_row is not None:
                    cells[name] = {
                        "ref": {
                            "table": field.ref.table,
                            "key": target_row.key,
                            "label": _label(target_row, self.key_fields.get(field.ref.table)),
                        }
                    }
                    continue
                cells[name] = {
                    "ref": {
                        "table": field.ref.table,
                        "key": None,
                        "label": key_val,
                        "missing": True,
                    }
                }
                continue

            if isinstance(value, (dict, list)):
                if (
                    not field.list
                    and field.type in ("json", "unknown")
                    and isinstance(value, list)
                    and (is_object_array(value) or (not value and name in self.object_array_cols))
                ):
                    pointer = (
                        _record_subtable_pointer(row, name)
                        if is_nonempty_object_array(value)
                        else None
                    )
                    target_path = (
                        (source_wire(row.path) if source_wire is not None else row.path)
                        if pointer is not None
                        else None
                    )
                    sub = subtable_from_items(
                        value,
                        include_preview=(max_chars is None),
                        target_path=target_path,
                        target_table=pointer if target_path is not None else None,
                        label=field.title if field.title and field.title != field.name else None,
                        fallback_columns=self.object_array_cols.get(name, ()),
                    )
                    if sub is not None:
                        cells[name] = sub
                        continue
                if max_chars is not None:
                    encoded = _json_preview_text(value, max_chars)
                    if len(encoded) > max_chars:
                        shown = encoded[:max_chars]
                        if max_bytes is not None:
                            shown = cut_utf8(shown, max_bytes)
                        cell: Cell = {"text": shown, "truncated": True}
                    elif max_bytes is not None and len(encoded.encode("utf-8")) > max_bytes:
                        cell = text_cell(encoded, max_chars=max_chars, max_bytes=max_bytes)
                    else:
                        wire, truncated = _json_safe(value)
                        # `encoded` is the complete JSON string (within `max_chars` and
                        # `max_bytes`); if only the structured `json` tree hit the node cap,
                        # return bare untruncated text instead of flagging `truncated: True`.
                        cell = encoded if truncated else {"json": wire, "preview": encoded}
                else:
                    encoded, wire, truncated = _json_value(value)
                    preview = text_cell(encoded, max_chars=max_chars, max_bytes=max_bytes)
                    if isinstance(preview, str) and not truncated:
                        cell = {"json": wire, "preview": encoded}
                    elif isinstance(preview, str) and truncated:
                        cell = {"text": preview, "truncated": True}
                    elif truncated and isinstance(preview, dict):
                        cell = {"text": preview["text"], "truncated": True}
                    else:
                        cell = preview
            else:
                cell = self._scalar_cell(value, max_chars=max_chars, max_bytes=max_bytes)

            stored = _type(value)
            if (
                field.type not in ("json", "unknown")
                and stored != field.type
                and (stored, field.type)
                not in {("integer", "real"), ("text", "date"), ("text", "datetime")}
            ):
                cell = stored_cell(cell, stored)
            cells[name] = cell
        return cells

    def page_cells(
        self, indexes: Sequence[int], names: Sequence[str], *, max_chars: int
    ) -> list[dict[str, Cell]]:
        return [self.cells(index, names, max_chars=max_chars) for index in indexes]


def _extract_entry_field(entry: Mapping[str, Any], known_fields: Collection[str]) -> str | None:
    raw_field = entry.get("field")
    if isinstance(raw_field, str) and raw_field:
        return raw_field
    raw_property = entry.get("property")
    if isinstance(raw_property, str) and raw_property:
        return raw_property
    raw_pointer = entry.get("pointer")
    if isinstance(raw_pointer, str) and raw_pointer:
        segments = [seg for seg in raw_pointer.strip("/").split("/") if seg]
        if segments and segments[0] == "properties" and len(segments) > 1:
            return segments[1]
        if segments:
            return segments[0]
    raw_path = entry.get("path")
    if isinstance(raw_path, str) and raw_path:
        clean = raw_path.lstrip("/").split("/")[0].split(".")[0]
        if clean:
            return clean
    elif isinstance(raw_path, (list, tuple)) and raw_path:
        for part in raw_path:
            if isinstance(part, str) and part in known_fields:
                return part
        if isinstance(raw_path[0], str) and raw_path[0]:
            return raw_path[0]
    raw_loc = entry.get("loc")
    if isinstance(raw_loc, (list, tuple)) and raw_loc:
        for part in raw_loc:
            if isinstance(part, str) and part in known_fields:
                return part
        for part in raw_loc:
            if isinstance(part, str) and part:
                return part
    return None


def _entry_message(entry: Mapping[str, Any], *, is_repair: bool = False) -> str:
    text = str(
        entry.get("message")
        or entry.get("reason")
        or entry.get("code")
        or entry.get("kind")
        or ("Value repaired" if is_repair else "Record requires review")
    )
    if is_repair and not text.lower().startswith("repair"):
        text = f"Repaired: {text}"
    return text[:TABLE_CELL_PREVIEW_CHARS]


def _diagnostics(row: _Row) -> tuple[str, ...]:
    if row.record is None:
        return ()
    out: list[str] = []
    for entry in row.record.errors[:12]:
        out.append(_entry_message(entry, is_repair=False))
    for entry in row.record.repairs[:12]:
        out.append(_entry_message(entry, is_repair=True))
    return tuple(dict.fromkeys(out))[:16]


def _field_diagnostics(row: _Row, known_fields: Collection[str]) -> dict[str, tuple[str, ...]]:
    if row.record is None:
        return {}
    by_field: dict[str, list[str]] = defaultdict(list)
    for is_repair, entries in ((False, row.record.errors), (True, row.record.repairs)):
        for entry in entries:
            target = _extract_entry_field(entry, known_fields)
            if not target:
                continue
            msg = _entry_message(entry, is_repair=is_repair)
            bucket = by_field[target]
            if msg not in bucket and len(bucket) < 8:
                bucket.append(msg)
    return {name: tuple(messages) for name, messages in by_field.items()}


def _reserved(names: set[str], preferred: str) -> str:
    while preferred in names:
        preferred += "_"
    return preferred


def _schema_declared_key(schemas: Sequence[CollectionSchema]) -> str | None:
    for definition in schemas:
        root_meta = schema_root_metadata(definition.document)
        softmeta = root_meta.get("softmeta")
        if isinstance(softmeta, Mapping):
            for key_name in ("key", "primary_key", "id_field"):
                candidate = softmeta.get(key_name)
                if isinstance(candidate, str) and candidate:
                    return candidate
        resolved = resolve_top_level_fields(definition.document)
        for field_name, meta in resolved.items():
            if (
                meta.softmeta.get("key") is True
                or meta.softmeta.get("primary_key") is True
                or meta.softmeta.get("role") in ("id", "key")
            ):
                return field_name
    return None


def _schemas_for_contract(
    snapshot: CollectionScan,
    name: str,
    records: Sequence[CollectionRecord],
) -> tuple[CollectionSchema, ...]:
    """Return schemas bound to *records*, or a unique contract-matching fallback schema."""
    by_path = {definition.path: definition for definition in snapshot.schemas}
    bound_paths = sorted(
        {
            record.schema
            for record in records
            if record.schema is not None and record.schema in by_path
        }
    )
    if bound_paths:
        return tuple(by_path[path] for path in bound_paths)
    # Unique-contract fallback when records declare `contract` without a resolvable pointer.
    has_missing_or_unbound = any(
        record.schema is None
        and record.metadata is not None
        and record.metadata.contract_id == name
        for record in records
    )
    if has_missing_or_unbound:
        matching = [definition for definition in snapshot.schemas if definition.contract == name]
        unique_digests = {definition.digest: definition for definition in matching}
        if len(unique_digests) == 1:
            return (next(iter(unique_digests.values())),)
    return ()


def _group(
    snapshot: CollectionScan,
) -> tuple[dict[str, tuple[_Row, ...]], dict[str, tuple[CollectionSchema, ...]], dict[str, str]]:
    """Group records by contract (with ``$problems`` strictly last), and track state column names."""
    by_table: dict[str, list[CollectionRecord]] = defaultdict(list)
    problems: dict[str, list[str]] = defaultdict(list)
    source_records: dict[str, CollectionRecord] = {}

    for record in snapshot.records:
        source_records[record.path] = record
        if record.metadata is not None and record.values is not None:
            by_table[record.metadata.contract_id].append(record)
        # Treat `unbound` records (valid SoftSchema metadata + values, no bound schema in
        # this collection root) as informational rather than `$problems` errors.
        if record.state != "unbound":
            for error in record.errors:
                problems[record.path].append(
                    str(error.get("code") or error.get("kind") or "invalid")
                )
            if not record.errors and record.state in ("invalid", "malformed", "unreadable"):
                problems[record.path].append(record.state)

    for issue in snapshot.problems:
        problems[issue["path"]].append(issue["code"])

    schemas_by_table: dict[str, tuple[CollectionSchema, ...]] = {}
    for contract_id, group in by_table.items():
        schemas_by_table[contract_id] = _schemas_for_contract(snapshot, contract_id, group)
        explicit_key = _schema_declared_key(schemas_by_table[contract_id])
        key_to_check = explicit_key or "id"
        seen_ids: dict[str, list[str]] = defaultdict(list)
        for record in group:
            identity = _key_str((record.values or {}).get(key_to_check))
            if identity is not None:
                seen_ids[identity].append(record.path)
        for duplicates in seen_ids.values():
            if len(duplicates) > 1:
                for path in duplicates:
                    problems[path].append("duplicate_id")

    groups: dict[str, tuple[_Row, ...]] = {}
    state_columns: dict[str, str] = {}
    for contract_id in sorted(by_table):
        group = by_table[contract_id]
        names = {field_name for record in group for field_name in (record.values or {})}
        path_name = _reserved(names, "$path")
        state_name = _reserved(names, "$state")
        state_columns[contract_id] = state_name
        groups[contract_id] = tuple(
            _Row(
                record.path,
                {**(record.values or {}), path_name: record.path, state_name: record.state},
                record,
            )
            for record in group
        )

    # Sort `$problems` strictly AFTER all contract tables.
    if problems:
        problem_rows: list[_Row] = []
        for path, issues in sorted(problems.items()):
            record = source_records.get(path)
            values: dict[str, Any] = {"path": path, "problem": "; ".join(dict.fromkeys(issues))}
            if record is not None:
                values["state"] = record.state
            problem_rows.append(_Row(path, values, record))
        groups[_PROBLEMS] = tuple(problem_rows)
        state_columns[_PROBLEMS] = "state"

    return groups, schemas_by_table, state_columns


def _authored_key_order(rows: Sequence[_Row]) -> list[str]:
    seen: dict[str, None] = {}
    for row in rows:
        for name in row.values:
            if not name.startswith("$"):
                seen.setdefault(name, None)
    return list(seen)


def _detect_key_field(
    table: str,
    rows: Sequence[_Row],
    schemas: Sequence[CollectionSchema],
) -> tuple[str | None, bool, bool]:
    """Return ``(key_field, is_explicit_or_id, has_stem_match)`` for *table*.

    - Explicit ``x-softschema`` keys win unconditionally.
    - ``id`` is used whenever at least one unique non-null value exists so a single invalid
      or duplicate row never drops all incoming references to valid rows in the table.
    - Heuristic ``*_id`` primary keys require either ``len(rows) >= 2`` or contract stem /
      ``record_id`` agreement so 1-row child tables do not promote foreign keys to PKs.
    """
    if table == _PROBLEMS or not rows:
        return None, False, False
    authored = _authored_key_order(rows)
    authored_index = {name: idx for idx, name in enumerate(authored)}

    def is_unique_all(field_name: str) -> bool:
        seen: set[str] = set()
        for row in rows:
            val = _key_str(row.values.get(field_name))
            if val is None or val in seen:
                return False
            seen.add(val)
        return True

    def has_any_unique(field_name: str) -> bool:
        counts: Counter[str] = Counter()
        for row in rows:
            val = _key_str(row.values.get(field_name))
            if val is not None:
                counts[val] += 1
        return any(cnt == 1 for cnt in counts.values())

    explicit = _schema_declared_key(schemas)
    if explicit and explicit in authored_index:
        return explicit, True, True

    if "id" in authored_index and has_any_unique("id"):
        return "id", True, True

    short_name = (table.partition(":")[2] or table).partition("/")[0].lower()

    def matches_stem(name: str) -> bool:
        stem = name.removesuffix("_id").replace("_", "").lower()
        return name == "record_id" or bool(stem and stem in short_name)

    candidates = [
        name
        for name in authored
        if name.endswith("_id")
        and not name.endswith("_ids")
        and is_unique_all(name)
        and (len(rows) >= 2 or matches_stem(name))
    ]
    if not candidates:
        return None, False, False
    if len(candidates) == 1:
        chosen = candidates[0]
        return chosen, False, matches_stem(chosen)

    def rank(name: str) -> tuple[int, int, int]:
        stem = name.removesuffix("_id").replace("_", "").lower()
        matches_contract = 0 if (stem and stem in short_name) else 1
        is_record_id = 0 if name == "record_id" else 1
        return (matches_contract, is_record_id, authored_index[name])

    chosen = min(candidates, key=rank)
    return chosen, False, matches_stem(chosen)


def _resolve_key_fields(
    groups: Mapping[str, tuple[_Row, ...]],
    schemas_by_table: Mapping[str, Sequence[CollectionSchema]],
) -> dict[str, str | None]:
    """Detect primary keys across tables and demote heuristic FKs whose values match another PK."""
    detected = {
        name: _detect_key_field(name, rows, schemas_by_table.get(name, ()))
        for name, rows in groups.items()
    }
    strong_values: dict[str, set[str]] = {}
    for table, (field_name, is_strong, has_stem) in detected.items():
        if field_name is None or not (is_strong or has_stem):
            continue
        vals = {
            v for row in groups[table] if (v := _key_str(row.values.get(field_name))) is not None
        }
        if vals:
            strong_values[table] = vals

    resolved: dict[str, str | None] = {}
    for table, (field_name, is_strong, has_stem) in detected.items():
        if field_name is None or is_strong or has_stem:
            resolved[table] = field_name
            continue
        # Heuristic `*_id` without stem agreement: if all its values already belong to
        # another table's strong primary key, treat it as a foreign key instead of a PK.
        own_vals = {
            v for row in groups[table] if (v := _key_str(row.values.get(field_name))) is not None
        }
        if own_vals and any(
            other != table and own_vals <= other_vals for other, other_vals in strong_values.items()
        ):
            resolved[table] = None
        else:
            resolved[table] = field_name
    return resolved


def _build_key_maps(
    groups: Mapping[str, tuple[_Row, ...]],
    key_fields: Mapping[str, str | None],
) -> tuple[dict[tuple[str, str], _Row], dict[str, _Location]]:
    table_keys: dict[tuple[str, str], _Row] = {}
    table_dups: set[tuple[str, str]] = set()
    global_keys: dict[str, _Location] = {}
    global_ambiguous: set[str] = set()

    for table, rows in groups.items():
        if table == _PROBLEMS:
            continue
        key_field = key_fields.get(table)
        if key_field is None:
            continue
        for row in rows:
            identity = _key_str(row.values.get(key_field))
            if identity is None:
                continue
            pair = (table, identity)
            if pair in table_keys:
                table_dups.add(pair)
            else:
                table_keys[pair] = row
            if identity in global_keys:
                global_ambiguous.add(identity)
            else:
                global_keys[identity] = _Location(table, row)

    for pair in table_dups:
        table_keys.pop(pair, None)
    clean_global = {
        identity: loc
        for identity, loc in global_keys.items()
        if identity not in global_ambiguous and (loc.table, identity) not in table_dups
    }
    return table_keys, clean_global


def _iter_nested_ref_candidates(
    value: object,
    *,
    max_depth: int = _REF_SCAN_MAX_DEPTH,
    max_nodes: int = _REF_SCAN_MAX_NODES,
) -> Iterator[tuple[str | None, str]]:
    """Yield ``(dict_key, scalar_key_value)`` from nested dicts/lists within strict bounds."""
    visited = 0
    stack: list[tuple[object, int, str | None]] = [(value, 0, None)]
    while stack:
        current, depth, parent_key = stack.pop()
        visited += 1
        if visited > max_nodes:
            return
        if isinstance(current, Mapping):
            if depth >= max_depth:
                continue
            mapping: Mapping[Any, Any] = current
            for k, v in mapping.items():
                visited += 1
                if visited > max_nodes:
                    return
                key_name = k if isinstance(k, str) else None
                if isinstance(v, (Mapping, list)):
                    stack.append((v, depth + 1, key_name))
                elif (candidate := _key_str(v)) is not None:
                    yield key_name, candidate
        elif isinstance(current, list):
            if depth >= max_depth:
                continue
            for item in current:
                visited += 1
                if visited > max_nodes:
                    return
                if isinstance(item, (Mapping, list)):
                    stack.append((item, depth + 1, parent_key))
                elif (candidate := _key_str(item)) is not None:
                    yield parent_key, candidate


def _infer_unbound_field(values: Sequence[Any]) -> tuple[FieldType, bool]:
    """Infer ``(FieldType, is_scalar_list)`` for a field with no schema metadata."""
    non_null = [value for value in values if value is not None and not _is_nan(value)]
    if not non_null:
        return "unknown", False

    if all(isinstance(value, list) for value in non_null):
        elements = [
            item for lst in non_null for item in lst if item is not None and not _is_nan(item)
        ]
        if elements and all(_is_scalar(item) for item in elements):
            elem_kinds: set[FieldType] = {_type(item) for item in elements}
            if len(elem_kinds) == 1:
                return next(iter(elem_kinds)), True
            if elem_kinds == {"integer", "real"}:
                return "real", True
            return "unknown", True
        return "json", False

    kinds: set[FieldType] = {_type(value) for value in non_null}
    if len(kinds) == 1:
        return next(iter(kinds)), False
    if kinds == {"integer", "real"}:
        return "real", False
    return "unknown", False


def _infer_field_ref(
    table: str,
    field_name: str,
    own_key: str | None,
    rows: Sequence[_Row],
    *,
    field_type: FieldType,
    is_list: bool,
    global_keys: Mapping[str, _Location],
    key_fields: Mapping[str, str | None],
) -> FieldRef | None:
    if field_name == own_key or field_name.startswith("$"):
        return None
    if not is_list and field_type in ("boolean", "real", "date", "datetime"):
        return None
    non_null_pairs = [
        (row, value) for row in rows if (value := row.values.get(field_name)) is not None
    ]
    if not non_null_pairs:
        return None

    # 1. Scalar field references.
    if not is_list and not any(isinstance(v, (dict, list)) for _, v in non_null_pairs):
        total = 0
        matched: Counter[str] = Counter()
        cross_row_self_hits = 0
        for row, value in non_null_pairs:
            key_val = _key_str(value)
            if key_val is None:
                continue
            total += 1
            loc = global_keys.get(key_val)
            if loc is not None:
                matched[loc.table] += 1
                if loc.table == table and loc.row.key != row.key:
                    cross_row_self_hits += 1
        if len(matched) == 1:
            target_table, hits = next(iter(matched.items()))
            if target_table == table and cross_row_self_hits == 0:
                return None
            target_key = key_fields.get(target_table)
            if target_key is not None and (
                hits >= max(1, (total + 1) // 2)
                or field_name == target_key
                or field_name.endswith(_ID_SUFFIXES)
            ):
                return FieldRef(target_table, (field_name,), (target_key,))
        return None

    # 2. Scalar-list field references (e.g. `related_term_ids: ["term_a", "term_b"]`).
    if is_list or all(
        isinstance(v, list) and all(item is None or _is_scalar(item) for item in v)
        for _, v in non_null_pairs
    ):
        total = 0
        matched = Counter()
        cross_row_self_hits = 0
        for row, value in non_null_pairs:
            if not isinstance(value, list):
                continue
            for item in value:
                key_val = _key_str(item)
                if key_val is None:
                    continue
                total += 1
                loc = global_keys.get(key_val)
                if loc is not None:
                    matched[loc.table] += 1
                    if loc.table == table and loc.row.key != row.key:
                        cross_row_self_hits += 1
        if len(matched) == 1:
            target_table, hits = next(iter(matched.items()))
            if target_table == table and cross_row_self_hits == 0:
                return None
            target_key = key_fields.get(target_table)
            if target_key is not None and (
                hits >= max(1, (total + 1) // 2) or field_name.endswith(_ID_SUFFIXES)
            ):
                return FieldRef(target_table, (field_name,), (target_key,))
        return None

    # 3. Depth-bounded nested dict / list-of-dict references.
    nested_matched: Counter[str] = Counter()
    cross_row_self_hits = 0
    for row, value in non_null_pairs:
        if not isinstance(value, (Mapping, list)):
            continue
        for nested_key, candidate in _iter_nested_ref_candidates(value):
            loc = global_keys.get(candidate)
            if loc is None:
                continue
            target_key = key_fields.get(loc.table)
            if nested_key is not None and (
                nested_key == target_key or nested_key == "id" or nested_key.endswith(_ID_SUFFIXES)
            ):
                nested_matched[loc.table] += 1
                if loc.table == table and loc.row.key != row.key:
                    cross_row_self_hits += 1
    if len(nested_matched) == 1:
        target_table = next(iter(nested_matched))
        if target_table == table and cross_row_self_hits == 0:
            return None
        target_key = key_fields.get(target_table)
        if target_key is not None:
            return FieldRef(target_table, (field_name,), (target_key,))
    return None


def _row_referenced_keys(
    value: Any,
    relation: FieldRef,
    *,
    is_list: bool,
    table_keys: Mapping[tuple[str, str], _Row],
    global_keys: Mapping[str, _Location],
) -> set[str]:
    """Return all target row keys referenced by *value* under *relation*."""
    if value is None:
        return set()
    target_table = relation.table
    target_key_name = relation.to[0] if relation.to else None

    def resolve(key_val: str) -> str | None:
        found = table_keys.get((target_table, key_val))
        if found is not None:
            return found.key
        loc = global_keys.get(key_val)
        if loc is not None and loc.table == target_table:
            return loc.row.key
        return None

    hits: set[str] = set()
    if (scalar := _key_str(value)) is not None:
        if (target := resolve(scalar)) is not None:
            hits.add(target)
        return hits

    if is_list and isinstance(value, list):
        for item in value:
            if (scalar := _key_str(item)) is not None and (target := resolve(scalar)) is not None:
                hits.add(target)
        return hits

    if isinstance(value, (Mapping, list)):
        for nested_key, candidate in _iter_nested_ref_candidates(value):
            if (
                nested_key is None
                or nested_key == target_key_name
                or nested_key == "id"
                or nested_key.endswith(_ID_SUFFIXES)
            ) and (target := resolve(candidate)) is not None:
                hits.add(target)
    return hits


def _tier_rank(meta: ResolvedFieldMeta | None) -> int:
    if meta is None:
        return 0
    tier = meta.softmeta.get("tier")
    if isinstance(tier, int) and not isinstance(tier, bool):
        return tier
    if isinstance(tier, str):
        return _TIER_RANKS.get(tier.lower(), 0)
    return 0


def _build_schema(
    name: str,
    rows: tuple[_Row, ...],
    schemas: Sequence[CollectionSchema],
    *,
    key_field: str | None,
    state_column: str,
    global_keys: Mapping[str, _Location],
    key_fields: Mapping[str, str | None],
) -> tuple[TableSchema, dict[str, ResolvedFieldMeta], dict[str, tuple[str, ...]]]:
    if name == _PROBLEMS:
        observed_names = list(dict.fromkeys(k for row in rows for k in row.values))
        ordered_names = [
            *[n for n in ("path", "problem", "state") if n in observed_names],
            *[n for n in observed_names if n not in ("path", "problem", "state")],
        ]
        problem_fields = tuple(
            TableField(
                field_name,
                "text",
                sortable=True,
                filterable=True,
                numeric=False,
            )
            for field_name in ordered_names
        )
        return (
            TableSchema(name, problem_fields, (), tuple(ordered_names[:_PAGE_COLUMNS])),
            {},
            {},
        )

    # Resolve `$defs`/`$ref` top-level metadata across all bound schemas.
    descriptions: dict[str, ResolvedFieldMeta] = {}
    for definition in schemas:
        for field_name, meta in resolve_top_level_fields(definition.document).items():
            descriptions.setdefault(field_name, meta)

    values_by_field: dict[str, list[Any]] = defaultdict(list)
    non_null_counts: Counter[str] = Counter()
    authored_order: list[str] = []
    seen_authored: set[str] = set()
    synthetic_names: list[str] = []
    seen_synthetic: set[str] = set()

    for row in rows:
        for field_name, value in row.values.items():
            values_by_field[field_name].append(value)
            if value is not None and not _is_nan(value):
                non_null_counts[field_name] += 1
            if field_name.startswith("$"):
                if field_name not in seen_synthetic:
                    seen_synthetic.add(field_name)
                    synthetic_names.append(field_name)
            elif field_name not in seen_authored:
                seen_authored.add(field_name)
                authored_order.append(field_name)

    authored_index = {field_name: idx for idx, field_name in enumerate(authored_order)}
    schema_only = [field_name for field_name in descriptions if field_name not in seen_authored]
    schema_index = {field_name: idx for idx, field_name in enumerate(schema_only)}

    # Identity & label fields first.
    identity_label_order: list[str] = []
    for candidate in (
        *((key_field,) if key_field else ()),
        "id",
        *_LABEL_FIELD_NAMES,
    ):
        if (
            candidate in seen_authored or candidate in descriptions
        ) and candidate not in identity_label_order:
            identity_label_order.append(candidate)
    identity_set = set(identity_label_order)

    remaining_authored = [f for f in authored_order if f not in identity_set]
    remaining_authored.sort(key=lambda f: (_tier_rank(descriptions.get(f)), authored_index[f]))

    remaining_schema = [f for f in schema_only if f not in identity_set]
    remaining_schema.sort(
        key=lambda f: (
            _tier_rank(descriptions.get(f)),
            not (descriptions[f].required if f in descriptions else False),
            schema_index[f],
        )
    )

    ordered_synthetic = [
        *[n for n in (state_column,) if n in seen_synthetic],
        *[n for n in synthetic_names if n != state_column],
    ]
    ordered_field_names = [
        *identity_label_order,
        *remaining_authored,
        *remaining_schema,
        *ordered_synthetic,
    ]

    fields: list[TableField] = []
    references: list[FieldRef] = []
    object_array_cols: dict[str, tuple[str, ...]] = {}
    for field_name in ordered_field_names:
        meta = descriptions.get(field_name)
        observed_vals = values_by_field.get(field_name, ())
        is_list = False
        kind: FieldType
        if field_name.startswith("$"):
            kind = "text"
        elif meta is not None:
            mapped, is_list = meta.table_field_type()
            if meta.json_type == "array" and meta.item_type is None:
                kind, is_list = _infer_unbound_field(observed_vals)
            elif mapped is not None:
                kind = mapped
            else:
                kind, is_list = _infer_unbound_field(observed_vals)
        else:
            kind, is_list = _infer_unbound_field(observed_vals)

        if not field_name.startswith("$") and not is_list and kind in ("json", "unknown"):
            schema_obj_arr = bool(
                meta is not None and meta.json_type == "array" and meta.item_type == "object"
            )
            sub_cols = _infer_object_array_columns(
                observed_vals, schema_object_array=schema_obj_arr
            )
            if sub_cols is not None:
                object_array_cols[field_name] = sub_cols

        link = _infer_field_ref(
            name,
            field_name,
            key_field,
            rows,
            field_type=kind,
            is_list=is_list,
            global_keys=global_keys,
            key_fields=key_fields,
        )
        if link is not None:
            references.append(link)

        enum_values = (
            meta.item_enum
            if (is_list and meta is not None and meta.item_enum is not None)
            else (meta.enum if meta is not None else None)
        )
        field_format = (
            meta.item_format
            if (is_list and meta is not None and meta.item_format is not None)
            else (meta.format if meta is not None else None)
        )
        fields.append(
            TableField(
                name=field_name,
                type=kind,
                title=meta.title if meta is not None else None,
                nullable=meta.nullable if meta is not None else None,
                key=(field_name == key_field),
                list=is_list,
                enum=enum_values,
                format=field_format,
                ref=link,
                sortable=(not is_list and kind != "json"),
                filterable=(is_list or kind != "json"),
                numeric=(not is_list and kind in ("integer", "real")),
                description=(
                    meta.description[:TABLE_CELL_PREVIEW_CHARS]
                    if meta is not None and isinstance(meta.description, str)
                    else None
                ),
            )
        )

    # Smart default columns: omit `$path`; omit `$state` when 100% of rows are `valid`;
    # prioritize identity/label fields, then well-populated scalar/list fields in authored order.
    total_rows = max(1, len(rows))
    all_valid = bool(rows) and all(row.values.get(state_column) == "valid" for row in rows)
    fields_by_name = {item.name: item for item in fields}
    path_cols = {f.name for f in fields if f.name.startswith("$path")}
    eligible = [
        f.name
        for f in fields
        if f.name not in path_cols and not (all_valid and f.name == state_column)
    ]

    default_list: list[str] = []

    def add_default(col: str) -> None:
        if col in eligible and col not in default_list and len(default_list) < _PAGE_COLUMNS:
            default_list.append(col)

    # 1. Identity & label columns (populated ones first).
    for col in identity_label_order:
        if non_null_counts.get(col, 0) > 0:
            add_default(col)

    # 2. Surface `$state` near the front whenever ANY row is not `"valid"`.
    if not all_valid and state_column in eligible:
        add_default(state_column)

    # 3. Well-populated (>= 50%) scalar/list and object-array columns in authored order.
    for col in eligible:
        f = fields_by_name[col]
        if col in default_list or col == state_column:
            continue
        if f.type == "json" and col not in object_array_cols:
            continue
        if non_null_counts.get(col, 0) * 2 >= total_rows:
            add_default(col)

    # 4. Remaining populated (> 0%) scalar/list columns by descending coverage, then authored order.
    sparse_scalars = [
        col
        for col in eligible
        if col not in default_list
        and col != state_column
        and fields_by_name[col].type != "json"
        and non_null_counts.get(col, 0) > 0
    ]
    sparse_scalars.sort(key=lambda col: -non_null_counts.get(col, 0))
    for col in sparse_scalars:
        add_default(col)

    # 5. Fallback: any remaining eligible columns (sparse json / all-null).
    for col in eligible:
        add_default(col)

    key_tuple = (key_field,) if key_field else ()
    return (
        TableSchema(name, tuple(fields), key_tuple, tuple(default_list), tuple(references)),
        descriptions,
        object_array_cols,
    )


def _short_contract_label(name: str) -> str:
    if name == _PROBLEMS:
        return "Problems"
    return name.partition(":")[2] or name


def _compute_table_labels(
    table_names: Sequence[str],
    schemas_by_table: Mapping[str, Sequence[CollectionSchema]],
) -> dict[str, str]:
    """Prefer concise unambiguous schema ``title``, falling back to contract short name."""
    preferred: dict[str, str] = {}
    for name in table_names:
        if name == _PROBLEMS:
            preferred[name] = "Problems"
            continue
        title: str | None = None
        for definition in schemas_by_table.get(name, ()):
            raw_title = definition.document.get("title")
            if (
                isinstance(raw_title, str)
                and raw_title.strip()
                and "\n" not in raw_title
                and len(raw_title.strip()) <= _MAX_TITLE_LABEL_CHARS
            ):
                title = raw_title.strip()
                break
        preferred[name] = title if title is not None else _short_contract_label(name)

    counts = Counter(preferred.values())
    fallback_step: dict[str, str] = {
        name: (preferred[name] if counts[preferred[name]] == 1 else _short_contract_label(name))
        for name in table_names
    }
    final_counts = Counter(fallback_step.values())
    return {
        name: (fallback_step[name] if final_counts[fallback_step[name]] == 1 else name)
        for name in table_names
    }


_SUBFOLDER_SLICE_LIMIT: Final = 16


def _table_held_bytes(table: _Memory) -> int:
    row_bytes = sum(512 + 72 * len(row.values) for row in table.rows)
    row_key_bytes = 72 * len(table._rows_by_key)
    ref_bytes = 80 * len(table.ref_index) + 16 * sum(
        len(indices) for indices in table.ref_index.values()
    )
    return memory.index_bytes(table) + row_bytes + row_key_bytes + ref_bytes


@dataclass(frozen=True, slots=True)
class _Projection:
    generation: str
    tables: dict[str, _Memory]
    labels: dict[str, str]
    incoming_refs: dict[tuple[str, str], tuple[BackrefCount, ...]]
    schemas_by_table: dict[str, tuple[CollectionSchema, ...]]
    field_meta: dict[str, dict[str, ResolvedFieldMeta]]
    state_columns: dict[str, str]
    locations_count: int
    table_keys_count: int
    _slice_lock: threading.Lock = dc_field(
        default_factory=threading.Lock, repr=False, compare=False
    )
    _slices: OrderedDict[str, dict[str, _Memory]] = dc_field(
        default_factory=OrderedDict, repr=False, compare=False
    )

    def tables_for(self, prefix: str) -> dict[str, _Memory]:
        """Return tables scoped to *prefix* (``""`` for the whole collection) cheaply."""
        if not prefix:
            return self.tables
        with self._slice_lock:
            cached = self._slices.get(prefix)
            if cached is not None:
                self._slices.move_to_end(prefix)
                return cached
        needle = prefix + "/"
        sliced: dict[str, _Memory] = {}
        for name, full in self.tables.items():
            kept_indices = [idx for idx, row in enumerate(full.rows) if row.path.startswith(needle)]
            if not kept_indices:
                continue
            if len(kept_indices) == len(full.rows):
                sliced[name] = full
                continue
            old_to_new = {old_i: new_i for new_i, old_i in enumerate(kept_indices)}
            sub_ref_index: dict[tuple[str, str, str], tuple[int, ...]] = {}
            if full.ref_index:
                for edge, indices in full.ref_index.items():
                    remapped = tuple(old_to_new[idx] for idx in indices if idx in old_to_new)
                    if remapped:
                        sub_ref_index[edge] = remapped
            sliced[name] = _Memory(
                full.schema(),
                tuple(full.rows[idx] for idx in kept_indices),
                locations=full.locations,
                table_keys=full.table_keys,
                key_fields=full.key_fields,
                ref_index=sub_ref_index,
                state_column=full.state_column,
                generation=full.generation,
                complete=not full.truncated,
                object_array_cols=full.object_array_cols,
            )
        with self._slice_lock:
            existing = self._slices.get(prefix)
            if existing is not None:
                self._slices.move_to_end(prefix)
                return existing
            self._slices[prefix] = sliced
            if len(self._slices) > _SUBFOLDER_SLICE_LIMIT:
                self._slices.popitem(last=False)
        return sliced

    @property
    def held_bytes(self) -> int:
        # Accounts for table rows, `_rows_by_key`, `ref_index`, `incoming_refs`, key maps,
        # sort indexes, and cached subfolder slices. Measured 2026-12-31 with tracemalloc on
        # a 500-node x 100-link graph (50k edges): net retained 0.75 MiB vs ~1.05 MiB
        # reported (conservative upper bound, avoiding the 1.79x undercount before).
        base = sum(_table_held_bytes(table) for table in self.tables.values())
        incoming = 96 * len(self.incoming_refs) + 64 * sum(
            len(counts) for counts in self.incoming_refs.values()
        )
        key_maps = 72 * (self.locations_count + self.table_keys_count)
        with self._slice_lock:
            slices = list(self._slices.values())
        slice_bytes = sum(
            memory.index_bytes(sub)
            + 72 * len(sub._rows_by_key)
            + 80 * len(sub.ref_index)
            + 16 * sum(len(indices) for indices in sub.ref_index.values())
            for mapping in slices
            for name, sub in mapping.items()
            if sub is not self.tables.get(name)
        )
        return base + incoming + key_maps + slice_bytes


_PROJECTIONS = memory.MemoryCache[_Projection](
    max_entries=lambda: 16, max_bytes=lambda: 32 * 1024 * 1024
)
register_root_callback(_PROJECTIONS.clear)


def _build_ref_index(
    schema: TableSchema,
    rows: Sequence[_Row],
    *,
    table_keys: Mapping[tuple[str, str], _Row],
    global_keys: Mapping[str, _Location],
) -> dict[tuple[str, str, str], tuple[int, ...]]:
    if not schema.references or not rows:
        return {}
    fields_by_name = {f.name: f for f in schema.fields}
    raw_index: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for row_idx, row in enumerate(rows):
        for relation in schema.references:
            src_field = relation.fields[0]
            field = fields_by_name.get(src_field)
            value = row.values.get(src_field)
            target_keys = _row_referenced_keys(
                value,
                relation,
                is_list=bool(field and field.list),
                table_keys=table_keys,
                global_keys=global_keys,
            )
            for target_key in target_keys:
                raw_index[(relation.table, src_field, target_key)].append(row_idx)
    return {edge: tuple(indices) for edge, indices in raw_index.items()}


class CollectionSource:
    def __init__(
        self,
        version: CollectionVersion,
        *,
        identity: tuple[str, ...],
        root_wire: str,
        folder_prefix: str,
        source_wire: Callable[[str], str],
        body_reader: Callable[[str, int], str | None] | None = None,
    ) -> None:
        self.version = version
        self.identity = identity
        self.root_wire = root_wire
        self.folder_prefix = folder_prefix
        self.source_wire = source_wire
        self.body_reader = body_reader

    def _projection(self) -> _Projection:
        """Build or reuse ONE collection-wide projection shared across root and all subfolders."""
        version = self.version
        snapshot = version.snapshot
        if snapshot is None:
            reason = (
                "The collection index could not be built."
                if version.failed
                else "The collection index is building."
            )
            raise SourceUnreadableError(reason)

        def build() -> _Projection:
            groups, schemas_by_table, state_columns = _group(snapshot)
            key_fields = _resolve_key_fields(groups, schemas_by_table)
            table_keys, global_keys = _build_key_maps(groups, key_fields)

            raw_schemas: dict[str, TableSchema] = {}
            field_meta: dict[str, dict[str, ResolvedFieldMeta]] = {}
            object_array_by_table: dict[str, dict[str, tuple[str, ...]]] = {}
            for name, all_rows in groups.items():
                schema, meta, obj_arr_cols = _build_schema(
                    name,
                    all_rows,
                    schemas_by_table.get(name, ()),
                    key_field=key_fields.get(name),
                    state_column=state_columns.get(name, "$state"),
                    global_keys=global_keys,
                    key_fields=key_fields,
                )
                raw_schemas[name] = schema
                field_meta[name] = meta
                object_array_by_table[name] = obj_arr_cols

            incoming_edges: dict[str, list[FieldRef]] = defaultdict(list)
            for src_name, src_schema in raw_schemas.items():
                for relation in src_schema.references:
                    incoming_edges[relation.table].append(
                        FieldRef(src_name, relation.fields, relation.to)
                    )
            final_schemas: dict[str, TableSchema] = {
                name: (
                    replace(schema, referenced_by=tuple(incoming_edges.get(name, ())))
                    if incoming_edges.get(name)
                    else schema
                )
                for name, schema in raw_schemas.items()
            }

            labels = _compute_table_labels(list(groups), schemas_by_table)

            tables: dict[str, _Memory] = {}
            incoming_by_target: dict[tuple[str, str], list[BackrefCount]] = defaultdict(list)
            for name, all_rows in groups.items():
                if not all_rows:
                    continue
                schema = final_schemas[name]
                ref_index = _build_ref_index(
                    schema, all_rows, table_keys=table_keys, global_keys=global_keys
                )
                state_col = state_columns.get(name, "$state")
                tables[name] = _Memory(
                    schema,
                    all_rows,
                    locations=global_keys,
                    table_keys=table_keys,
                    key_fields=key_fields,
                    ref_index=ref_index,
                    state_column=state_col,
                    generation=version.generation,
                    complete=snapshot.complete,
                    object_array_cols=object_array_by_table.get(name),
                )
                if ref_index:
                    rel_by_pair = {(rel.table, rel.fields[0]): rel for rel in schema.references}
                    for (
                        target_table,
                        src_field,
                        target_row_key,
                    ), matching_indices in ref_index.items():
                        rel = rel_by_pair.get((target_table, src_field))
                        if rel is not None and matching_indices:
                            incoming_by_target[(target_table, target_row_key)].append(
                                BackrefCount(
                                    FieldRef(name, rel.fields, rel.to),
                                    len(matching_indices),
                                    snapshot.complete,
                                    table_label=labels.get(name, _short_contract_label(name)),
                                )
                            )

            incoming_frozen = {
                target: tuple(counts) for target, counts in incoming_by_target.items()
            }
            return _Projection(
                generation=version.generation,
                tables=tables,
                labels=labels,
                incoming_refs=incoming_frozen,
                schemas_by_table=schemas_by_table,
                field_meta=field_meta,
                state_columns=state_columns,
                locations_count=len(global_keys),
                table_keys_count=len(table_keys),
            )

        return _PROJECTIONS.load(self.identity, version.generation, build)

    def _scoped_tables(self) -> tuple[_Projection, dict[str, _Memory]]:
        projection = self._projection()
        return projection, projection.tables_for(self.folder_prefix)

    def generation(self) -> str:
        return self.version.generation

    def tables(self) -> Sequence[TableInfo]:
        if self.version.snapshot is None:
            return ()
        projection, tables = self._scoped_tables()
        return tuple(
            TableInfo(
                name,
                projection.labels.get(name, _short_contract_label(name)),
                "tables",
                True,
                len(table.rows),
            )
            for name, table in tables.items()
        )

    def table_summaries(self) -> list[dict[str, Any]]:
        """Summary entries for `/api/plugin/softschema/collection`."""
        if self.version.snapshot is None:
            return []
        projection, tables = self._scoped_tables()
        out: list[dict[str, Any]] = []
        for name, table in tables.items():
            bound = projection.schemas_by_table.get(name, ())
            schema_path = self.source_wire(bound[0].path) if bound else None
            out.append(
                {
                    "id": name,
                    "label": projection.labels.get(name, _short_contract_label(name)),
                    "count": len(table.rows),
                    "state_counts": dict(table.state_counts),
                    "schema_path": schema_path,
                }
            )
        return out

    def _describe_fields(
        self,
        table_name: str,
        schema: TableSchema,
        meta_map: Mapping[str, ResolvedFieldMeta],
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for field in schema.fields:
            if field.name.startswith("$"):
                continue
            meta = meta_map.get(field.name)
            out.append(
                {
                    "name": field.name,
                    "type": field.type,
                    "list": field.list,
                    "required": meta.required if meta is not None else False,
                    "title": field.title,
                    "description": field.description,
                    "enum": list(field.enum) if field.enum is not None else None,
                    "format": field.format,
                    "pattern": (
                        meta.item_pattern
                        if (field.list and meta is not None and meta.item_pattern is not None)
                        else (meta.pattern if meta is not None else None)
                    ),
                    "item_type": meta.item_type if meta is not None else None,
                    "key": field.key,
                    "ref_table": field.ref.table if field.ref is not None else None,
                }
            )
        return out

    def describe_folder(
        self,
        path: str,
        *,
        table_id: str | None = None,
        record_key: str | None = None,
    ) -> dict[str, Any]:
        """Rich folder overview (plus optional record detail) for `/describe`."""
        version = self.version
        snapshot = version.snapshot
        state = "failed" if version.failed else "indexing" if version.indexing else "ready"
        complete = (
            (snapshot.complete and not version.provisional) if snapshot is not None else False
        )
        payload: dict[str, Any] = {
            "type": "softschema_describe",
            "scope": "folder",
            "path": path,
            "root": self.root_wire,
            "generation": version.generation,
            "state": state,
            "complete": complete,
            "cache_available": version.cache_available,
            "ignore_scope": version.ignore_scope,
            "summary": None,
            "tables": [],
            "problems": [],
        }
        if snapshot is None:
            return payload

        projection, tables = self._scoped_tables()
        total_records = 0
        total_states: Counter[str] = Counter()
        described_tables: list[dict[str, Any]] = []
        problems_list: list[dict[str, Any]] = []

        for name, model in tables.items():
            if name == _PROBLEMS:
                for row in model.rows[:200]:
                    raw_problem = str(row.values.get("problem") or "")
                    codes = [c.strip() for c in raw_problem.split(";") if c.strip()]
                    problems_list.append(
                        {
                            "path": row.path,
                            "source_path": self.source_wire(row.path)
                            if row.record is not None
                            else None,
                            "state": row.values.get("state"),
                            "codes": codes,
                            "message": raw_problem,
                        }
                    )
                continue

            total_records += len(model.rows)
            for row_state, count in model.state_counts.items():
                total_states[row_state] += count

            bound = projection.schemas_by_table.get(name, ())
            root_meta = schema_root_metadata(bound[0].document) if bound else {}
            schema = model.schema()
            described_tables.append(
                {
                    "id": name,
                    "label": projection.labels.get(name, _short_contract_label(name)),
                    "count": len(model.rows),
                    "schema_path": self.source_wire(bound[0].path) if bound else None,
                    "schema_title": root_meta.get("title"),
                    "schema_description": root_meta.get("description"),
                    "key_fields": list(schema.key),
                    "state_counts": dict(model.state_counts),
                    "fields": self._describe_fields(
                        name, schema, projection.field_meta.get(name, {})
                    ),
                }
            )

        problems_model = tables.get(_PROBLEMS)
        problem_count = len(problems_model.rows) if problems_model is not None else 0
        payload["summary"] = {
            "total_records": total_records,
            "states": dict(sorted(total_states.items())),
            "schemas": len(snapshot.schemas),
            "problem_count": problem_count,
        }
        payload["tables"] = described_tables
        payload["problems"] = problems_list

        if table_id and record_key:
            model = self._table(table_id)
            selected = model.row_by_key(record_key)
            if selected is None and model.schema().key:
                pk_name = model.schema().key[0]
                selected = next(
                    (row for row in model.rows if _key_str(row.values.get(pk_name)) == record_key),
                    None,
                )
            if selected is None:
                raise RecordNotFoundError(
                    f"{record_key!r} is not a record of this table", key=record_key
                )
            rec = selected.record
            schema = model.schema()
            pk_val = _key_str(selected.values.get(schema.key[0])) if schema.key else None
            field_list = self._describe_fields(
                table_id, schema, projection.field_meta.get(table_id, {})
            )
            payload["record"] = {
                "table": table_id,
                "table_label": projection.labels.get(table_id, _short_contract_label(table_id)),
                "key": selected.key,
                "record_key": pk_val or selected.key,
                "path": selected.path,
                "source_path": self.source_wire(selected.path) if rec is not None else None,
                "state": rec.state if rec is not None else None,
                "schema_path": self.source_wire(rec.schema)
                if rec is not None and rec.schema
                else None,
                "envelope": rec.envelope if rec is not None else None,
                "has_body": bool(
                    rec is not None
                    and (
                        selected.path in version.external_body_paths
                        or (rec.body and rec.body.strip())
                    )
                ),
                "errors": [dict(e) for e in rec.errors] if rec is not None else [],
                "repairs": [dict(r) for r in rec.repairs] if rec is not None else [],
                "field_meta": {item["name"]: item for item in field_list},
            }

        return payload

    def _table(self, table: str) -> _Memory:
        _, tables = self._scoped_tables()
        found = tables.get(table)
        if found is None:
            raise TableNotFoundError(f"{table!r} is not a collection table", table=table)
        return found

    def schema(self, table: str) -> TableSchema:
        return self._table(table).schema()

    def rows(self, table: str, query: TableQuery, budget: Budget) -> TablePage:
        model = self._table(table)
        ref = query.ref
        subset: Sequence[int] | None = None
        if ref is not None:
            matching_relations = [
                relation for relation in model.schema().references if ref.matches(relation)
            ]
            if len(matching_relations) == 1:
                src_field = matching_relations[0].fields[0]
                subset = model.ref_index.get((ref.table, src_field, ref.key), ())
            else:
                index_set: set[int] = set()
                for relation in matching_relations:
                    src_field = relation.fields[0]
                    index_set.update(model.ref_index.get((ref.table, src_field, ref.key), ()))
                subset = tuple(sorted(index_set))
        result = memory.page(model, query, budget, row_subset=subset)
        if query.sort is not None:
            _PROJECTIONS.trim()

        def _wire_row(table_row: TableRow) -> TableRow:
            row_obj = model.rows[cast(int, parse_position_key(table_row.key)) - 1]
            raw_cells = table_row.cells
            updated: dict[str, Cell] | None = None
            for col_name, cell_val in raw_cells.items():
                if not isinstance(cell_val, Mapping):
                    continue
                sub = cell_val.get("subtable")
                if not isinstance(sub, Mapping):
                    continue
                target = sub.get("target")
                if isinstance(target, Mapping) and isinstance(target.get("path"), str):
                    if updated is None:
                        updated = dict(raw_cells)
                    new_target = dict(target)
                    new_target["path"] = self.source_wire(new_target["path"])
                    new_sub = dict(sub)
                    new_sub["target"] = new_target
                    updated[col_name] = {"subtable": new_sub}
            return replace(
                table_row,
                key=row_obj.key,
                cells=updated if updated is not None else raw_cells,
            )

        return replace(
            result,
            rows=tuple(_wire_row(row) for row in result.rows),
        )

    def _record(self, table: str, key: str) -> tuple[_Memory, _Row]:
        model = self._table(table)
        selected = model.row_by_key(key)
        if selected is None:
            raise RecordNotFoundError(f"{key!r} is not a record of this table", key=key)
        return model, selected

    def record(self, table: str, key: str, budget: Budget) -> TableRecord:
        model, selected = self._record(table, key)
        incoming = self._projection().incoming_refs.get((table, selected.key), ())
        cells = model.cells_for(
            selected,
            tuple(model.fields),
            max_chars=None,
            max_bytes=TABLE_RECORD_VALUE_BYTES,
            source_wire=self.source_wire,
        )
        body_markdown: str | None = None
        if selected.record is not None:
            if selected.record.body and selected.record.body.strip():
                body_markdown = cut_utf8(selected.record.body, _BODY_MARKDOWN_MAX_BYTES)
            elif selected.path in self.version.external_body_paths and self.body_reader is not None:
                loaded_body = self.body_reader(selected.path, _BODY_MARKDOWN_MAX_BYTES)
                if loaded_body and loaded_body.strip():
                    body_markdown = loaded_body
        key_field = model.schema().key[0] if model.schema().key else None
        return TableRecord(
            key,
            cells,
            self.generation(),
            False,
            incoming,
            label=_label(selected, key_field),
            source_path=self.source_wire(selected.path) if selected.record is not None else None,
            diagnostics=_diagnostics(selected),
            body_markdown=body_markdown,
            field_diagnostics=_field_diagnostics(selected, model.fields),
        )

    def card(self, table: str, key: str, budget: Budget) -> TableCard:
        model, selected = self._record(table, key)
        names = model.schema().default_columns[:TABLE_CARD_MAX_FIELDS]
        cells = model.cells_for(
            selected,
            names,
            max_chars=TABLE_CELL_PREVIEW_CHARS,
            max_bytes=None,
            source_wire=self.source_wire,
        )
        key_field = model.schema().key[0] if model.schema().key else None
        return TableCard(key, _label(selected, key_field), cells, self.generation())


async def offers_directory(directory: DirectoryRef) -> bool:
    path = directory.filesystem_path
    if path is not None:
        return await asyncio.to_thread(offers_collection, path, directory.filesystem_root)
    from .pinned_index import offers_pinned

    return await offers_pinned(directory)


async def open_directory(directory: DirectoryRef, wait: bool) -> CollectionSource:
    path, root = directory.filesystem_path, directory.filesystem_root
    if path is not None and root is not None:
        return await asyncio.to_thread(_open_local, directory, path, root, wait)
    from .pinned_index import open_pinned

    return await open_pinned(directory, wait)


def _open_local(
    directory: DirectoryRef, folder: Path, served_root: Path, wait: bool
) -> CollectionSource:
    resolved_folder = folder.resolve()
    resolved_served = served_root.resolve()
    scan_root, scoped_subdir = collection_scope(resolved_folder, resolved_served)
    display_root = (scan_root / scoped_subdir) if scoped_subdir else scan_root
    folder_prefix = (
        resolved_folder.relative_to(scan_root).as_posix() if resolved_folder != scan_root else ""
    )
    index = index_for(scan_root, resolved_served, scoped_subdir=scoped_subdir)
    version = index.request(
        wait=INDEX_WAIT_SECONDS if wait else None,
        focus_prefix="" if scoped_subdir else folder_prefix,
    )
    prefix = "../" * len(directory.parts)
    scan_root_path = (
        "" if scan_root == resolved_served else scan_root.relative_to(resolved_served).as_posix()
    )
    display_root_path = (
        ""
        if display_root == resolved_served
        else display_root.relative_to(resolved_served).as_posix()
    )

    def identity_at_root(path: str) -> str:
        identity = directory.relative_identity(os.fsencode(prefix + path))
        if identity is None:
            raise ValueError("collection path leaves its source")
        return identity

    return CollectionSource(
        version,
        identity=("filesystem", str(resolved_served), str(scan_root), scoped_subdir),
        root_wire=identity_at_root(display_root_path),
        folder_prefix=folder_prefix,
        source_wire=lambda path: identity_at_root(
            f"{scan_root_path}/{path}" if scan_root_path else path
        ),
        body_reader=lambda rel, max_bytes: _read_external_markdown_body(
            scan_root, resolved_served, rel, max_bytes
        ),
    )
