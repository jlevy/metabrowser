"""An ordered page of children of an addressed JSON or YAML node, with original byte ranges."""

from __future__ import annotations

import codecs
import io
import json
import math
import re
from array import array
from collections import deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from itertools import islice
from typing import Any, Literal, Protocol

from ruamel.yaml import YAML
from ruamel.yaml.composer import MaxDepthExceededError
from ruamel.yaml.constructor import SafeConstructor
from ruamel.yaml.error import MarkedYAMLError, YAMLError
from ruamel.yaml.events import (
    AliasEvent,
    CollectionEndEvent,
    CollectionStartEvent,
    MappingStartEvent,
    ScalarEvent,
    SequenceStartEvent,
)
from ruamel.yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from ruamel.yaml.resolver import VersionedResolver

from metabrowser.diff.structured_projection import (
    _MAX_NODES,
    JSONC_MAX_BYTES,
    SLOW_PARSE_MAX_BYTES,
    STRUCTURED_DIFF_MAX_BYTES,
)
from metabrowser.diff.structured_projection import (
    _MAX_YAML_NODES as STRUCTURED_YAML_MAX_NODES,
)
from metabrowser.frontmatter_yaml import (
    YAML_MAX_DEPTH,
    _Composer,
    _NodeBudgetError,
    json_safe_scalar,
)

type Format = Literal["json", "yaml"]
type Segment = str | int

PAGE_MAX = 100
INLINE_DEPTH_MAX = 4
# Envelopes like `{response: {data: {items: [...]}}}` place record tables three
# mappings deep; keep discovery bounded by WRAPPED_TABLE_MAX_SCAN_KEYS and
# WRAPPED_TABLE_MAX_TABLES so scanning stays sub-millisecond.
WRAPPED_TABLE_MAX_DEPTH = 3
WRAPPED_TABLE_MAX_TABLES = 64
WRAPPED_TABLE_MAX_SCAN_KEYS = 1024
WRAPPED_TABLE_PREVIEW_COLUMNS = 5
WRAPPED_TABLE_COLUMN_SAMPLE_ROWS = 32
# Bounds for Tier B canonical `copy=row` serialization over the shared native
# `_PAYLOAD_CACHE` parse. Measured 2027-01-02 on Apple Silicon macOS, CPython 3.14.7,
# ruamel.yaml 0.19.1 (4-field record arrays):
# - JSON (`json.dumps(..., indent=2)`): 20k nodes -> 352 KiB in 2.2 ms; 40k -> 707 KiB in 4.5 ms.
# - YAML (`YAML(typ="safe", pure=True)`): 5k nodes -> 65 KiB in 141 ms; 10k -> 132 KiB in 281 ms;
#   20k -> 266 KiB in 570 ms; 40k -> 535 KiB in 1,162 ms.
# Pre-checking node and raw-character budgets before serialization guarantees clicking
# Copy on a multi-MiB root refuses in < 1 ms instead of stalling the server or clipboard.
NATIVE_COPY_MAX_BYTES = 512 * 1024
NATIVE_COPY_JSON_MAX_NODES = 65_536
NATIVE_COPY_YAML_MAX_NODES = 16_384
_JSON_SPACE = re.compile(r"[ \t\r\n]*")
_NUMERIC = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_PREFIX = "tag:yaml.org,2002:"
# The inline Values label fits a single row. Stop visiting nodes and slicing scalar
# tokens as soon as this many code points and one lookahead establish its prefix.
_PREVIEW_CHARS = 80
_YAML_FLOW_PUNCTUATION = re.compile(r"[][{},]|:\s|\s#")
_NATIVE_CONTAINERS = (Mapping, list, tuple, set, frozenset)
_NATIVE_FAST_SCALARS = (str, int, float, bool, type(None))


class _NodeView(Protocol):
    """Minimal node interface shared by Tier A ``_Value`` and Tier B ``_NativeNode``."""

    @property
    def kind(self) -> str: ...

    @property
    def value(self) -> str | bool | None: ...

    @property
    def is_container(self) -> bool: ...

    @property
    def child_count(self) -> int: ...

    @property
    def partial(self) -> bool: ...

    def source_range(self, offsets: _Offsets) -> dict[str, int] | None: ...

    def iter_children(
        self, offset: int = 0, limit: int | None = None
    ) -> Iterator[tuple[Segment, _NodeView, bool]]: ...

    def iter_raw_mapping_entries(self) -> Iterator[tuple[Any, _NodeView]]: ...

    def is_wrapped_record_array(self) -> bool: ...

    def leading_columns(self, max_columns: int = WRAPPED_TABLE_PREVIEW_COLUMNS) -> list[str]: ...


def _is_valid_utf8_key(key: Any) -> bool:
    if type(key) is not str:
        return False
    if key.isascii():
        return True
    try:
        key.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _safe_text(text: str) -> str:
    if text.isascii():
        return text
    coerced = json_safe_scalar(text)
    return coerced if isinstance(coerced, str) else str(coerced)


def _fast_json_safe_scalar(value: Any) -> Any:
    vtype = type(value)
    if vtype is str:
        return value if value.isascii() else json_safe_scalar(value)
    if vtype is bool or value is None:
        return value
    if vtype is int:
        return value if value.bit_length() < 12_000 else json_safe_scalar(value)
    if vtype is float:
        return value if math.isfinite(value) else json_safe_scalar(value)
    return json_safe_scalar(value)


def _native_key(key: Any) -> str:
    if type(key) is str:
        return _safe_text(key)
    if isinstance(key, str):
        return _safe_text(str(key))
    if isinstance(key, _NATIVE_CONTAINERS):
        return json.dumps(_native_json_safe(key), ensure_ascii=False, sort_keys=True)
    coerced = json_safe_scalar(key)
    return coerced if isinstance(coerced, str) else json.dumps(coerced)


def _native_json_safe(value: Any, *, preserve_large_ints: bool = False) -> Any:
    """Iteratively convert a native parsed Python value into a strictly JSON-safe tree."""
    if type(value) in _NATIVE_FAST_SCALARS:
        coerced = _fast_json_safe_scalar(value)
        if preserve_large_ints and type(coerced) is int and abs(coerced) > 2**53 - 1:
            return str(coerced)
        return coerced
    if not isinstance(value, _NATIVE_CONTAINERS):
        return json_safe_scalar(value)

    root_holder: list[Any] = [None]
    sets_to_sort: list[list[Any]] = []
    stack: list[tuple[Any, Any, Any]] = [(value, root_holder, 0)]
    while stack:
        current, parent, slot = stack.pop()
        cur_type = type(current)
        if cur_type is dict or isinstance(current, Mapping):
            out_map: dict[str, Any] = {}
            parent[slot] = out_map
            pending_map: dict[str, Any] = {}
            for raw_key, raw_val in current.items():
                safe_key = (
                    raw_key if type(raw_key) is str and raw_key.isascii() else _native_key(raw_key)
                )
                val_type = type(raw_val)
                if val_type in _NATIVE_FAST_SCALARS:
                    pending_map.pop(safe_key, None)
                    scalar = _fast_json_safe_scalar(raw_val)
                    if preserve_large_ints and type(scalar) is int and abs(scalar) > 2**53 - 1:
                        scalar = str(scalar)
                    out_map[safe_key] = scalar
                elif (
                    val_type is dict or val_type is list or isinstance(raw_val, _NATIVE_CONTAINERS)
                ):
                    out_map[safe_key] = None
                    pending_map[safe_key] = raw_val
                else:
                    pending_map.pop(safe_key, None)
                    out_map[safe_key] = json_safe_scalar(raw_val)
            for safe_key, child_val in reversed(list(pending_map.items())):
                stack.append((child_val, out_map, safe_key))
        elif cur_type is list:
            out_list: list[Any] = [None] * len(current)
            parent[slot] = out_list
            for idx in range(len(current) - 1, -1, -1):
                item = current[idx]
                item_type = type(item)
                if item_type in _NATIVE_FAST_SCALARS:
                    scalar = _fast_json_safe_scalar(item)
                    if preserve_large_ints and type(scalar) is int and abs(scalar) > 2**53 - 1:
                        scalar = str(scalar)
                    out_list[idx] = scalar
                elif item_type is dict or item_type is list or isinstance(item, _NATIVE_CONTAINERS):
                    stack.append((item, out_list, idx))
                else:
                    out_list[idx] = json_safe_scalar(item)
        elif cur_type is set or cur_type is frozenset or isinstance(current, (set, frozenset)):
            members = list(current)
            out_set: list[Any] = [None] * len(members)
            parent[slot] = out_set
            sets_to_sort.append(out_set)
            for idx in range(len(members) - 1, -1, -1):
                member = members[idx]
                if type(member) not in _NATIVE_FAST_SCALARS and isinstance(
                    member, _NATIVE_CONTAINERS
                ):
                    stack.append((member, out_set, idx))
                else:
                    scalar = _fast_json_safe_scalar(member)
                    if preserve_large_ints and type(scalar) is int and abs(scalar) > 2**53 - 1:
                        scalar = str(scalar)
                    out_set[idx] = scalar
        else:
            seq = list(current)
            out_seq: list[Any] = [None] * len(seq)
            parent[slot] = out_seq
            for idx in range(len(seq) - 1, -1, -1):
                item = seq[idx]
                if type(item) not in _NATIVE_FAST_SCALARS and isinstance(item, _NATIVE_CONTAINERS):
                    stack.append((item, out_seq, idx))
                else:
                    scalar = _fast_json_safe_scalar(item)
                    if preserve_large_ints and type(scalar) is int and abs(scalar) > 2**53 - 1:
                        scalar = str(scalar)
                    out_seq[idx] = scalar

    for unsorted in reversed(sets_to_sort):
        unsorted.sort(key=lambda member: json.dumps(member, sort_keys=True, ensure_ascii=False))
    return root_holder[0]


def _classify_native(raw: Any) -> tuple[str, str | bool | None]:
    rtype = type(raw)
    if raw is None:
        return "null", None
    if rtype is bool:
        return "boolean", raw
    if rtype is str:
        return "string", _safe_text(raw)
    if rtype is int:
        if raw.bit_length() < 12_000:
            return "number", str(raw)
        coerced = json_safe_scalar(raw)
        return ("number", str(coerced)) if type(coerced) is int else ("string", str(coerced))
    if rtype is float:
        return (
            ("number", repr(raw)) if math.isfinite(raw) else ("string", str(json_safe_scalar(raw)))
        )
    if rtype is dict:
        return "object", None
    if rtype is list:
        return "array", None
    if isinstance(raw, bool):
        return "boolean", bool(raw)
    if isinstance(raw, int):
        if raw.bit_length() < 12_000:
            return "number", str(int(raw))
        coerced = json_safe_scalar(int(raw))
        return ("number", str(coerced)) if type(coerced) is int else ("string", str(coerced))
    if isinstance(raw, float):
        fval = float(raw)
        return (
            ("number", repr(fval))
            if math.isfinite(fval)
            else ("string", str(json_safe_scalar(fval)))
        )
    if isinstance(raw, str):
        return "string", _safe_text(str(raw))
    if isinstance(raw, Mapping):
        return "object", None
    if isinstance(raw, (list, tuple, set, frozenset)):
        return "array", None
    return "string", str(json_safe_scalar(raw))


def _sorted_set_items(raw: set[Any] | frozenset[Any]) -> list[Any]:
    return sorted(
        raw,
        key=lambda member: json.dumps(
            _native_json_safe(member), sort_keys=True, ensure_ascii=False
        ),
    )


@dataclass(slots=True)
class _NativeNode:
    """Zero-copy lazy adapter projecting one native parsed Python value for Tier B."""

    raw: Any
    kind: str
    value: str | bool | None

    @property
    def is_container(self) -> bool:
        return self.kind in ("object", "array")

    @property
    def child_count(self) -> int:
        if not self.is_container:
            return 0
        return len(self.raw)

    @property
    def partial(self) -> bool:
        return False

    def source_range(self, offsets: _Offsets) -> dict[str, int] | None:
        return None

    def iter_children(
        self, offset: int = 0, limit: int | None = None
    ) -> Iterator[tuple[Segment, _NodeView, bool]]:
        if not self.is_container:
            return
        raw = self.raw
        size = len(raw)
        start = min(offset, size)
        stop = size if limit is None else min(start + limit, size)
        if self.kind == "object":
            for raw_key, child in islice(raw.items(), start, stop):
                valid = _is_valid_utf8_key(raw_key)
                safe_key = raw_key if valid else _native_key(raw_key)
                yield safe_key, _wrap_native(child), valid
            return
        if type(raw) is list or isinstance(raw, (list, tuple)):
            for idx in range(start, stop):
                yield idx, _wrap_native(raw[idx]), False
            return
        ordered = _sorted_set_items(raw)
        for idx in range(start, stop):
            yield idx, _wrap_native(ordered[idx]), False

    def iter_raw_mapping_entries(self) -> Iterator[tuple[Any, _NodeView]]:
        if self.kind != "object":
            return
        for raw_key, child in self.raw.items():
            yield raw_key, _wrap_native(child)

    def get_child(self, segment: Segment) -> tuple[_NativeNode, bool] | None:
        if not self.is_container:
            return None
        raw = self.raw
        if self.kind == "object":
            if type(segment) is not str:
                return None
            if segment in raw:
                return _wrap_native(raw[segment]), _is_valid_utf8_key(segment)
            matched: Any = None
            found = False
            for raw_key, child in raw.items():
                if type(raw_key) is str and raw_key.isascii():
                    continue
                if _native_key(raw_key) == segment:
                    matched = child
                    found = True
            return (_wrap_native(matched), False) if found else None
        if type(segment) is not int or segment < 0 or segment >= len(raw):
            return None
        if type(raw) is list or isinstance(raw, (list, tuple)):
            return _wrap_native(raw[segment]), False
        ordered = _sorted_set_items(raw)
        return _wrap_native(ordered[segment]), False

    def is_wrapped_record_array(self) -> bool:
        raw = self.raw
        if type(raw) is not list and not isinstance(raw, list):
            return False
        if not raw:
            return False
        for item in raw:
            if type(item) is dict:
                if not item:
                    return False
            elif not isinstance(item, Mapping) or len(item) < 1:
                return False
        return True

    def leading_columns(self, max_columns: int = WRAPPED_TABLE_PREVIEW_COLUMNS) -> list[str]:
        raw = self.raw
        if not isinstance(raw, list) or not raw:
            return []
        columns: list[str] = []
        seen: set[str] = set()
        for item in islice(raw, WRAPPED_TABLE_COLUMN_SAMPLE_ROWS):
            if not isinstance(item, Mapping):
                continue
            for key in item:
                if isinstance(key, str):
                    safe = _safe_text(key)
                    if safe not in seen:
                        seen.add(safe)
                        columns.append(safe)
                        if len(columns) >= max_columns:
                            return columns
        return columns


def _wrap_native(raw: Any) -> _NativeNode:
    kind, value = _classify_native(raw)
    return _NativeNode(raw=raw, kind=kind, value=value)


@dataclass(slots=True)
class _Value:
    kind: str
    value: str | bool | None
    start: int = field(compare=False)
    end: int = field(compare=False)
    children: dict[Segment, _Value] | None = None
    key_start: int | None = field(default=None, compare=False)
    yaml_node: Node | None = field(default=None, compare=False, repr=False)
    partial: bool = field(default=False, compare=False)

    @property
    def is_container(self) -> bool:
        return self.children is not None

    @property
    def child_count(self) -> int:
        return len(self.children) if self.children is not None else 0

    def source_range(self, offsets: _Offsets) -> dict[str, int] | None:
        if self.partial:
            return None
        return {
            "start_byte": _offset_at(offsets, self.start),
            "end_byte": _offset_at(offsets, self.end),
        }

    def iter_children(
        self, offset: int = 0, limit: int | None = None
    ) -> Iterator[tuple[Segment, _NodeView, bool]]:
        if self.children is None:
            return
        size = len(self.children)
        start = min(offset, size)
        stop = size if limit is None else min(start + limit, size)
        for segment, child in islice(self.children.items(), start, stop):
            yield segment, child, isinstance(segment, str)

    def iter_raw_mapping_entries(self) -> Iterator[tuple[Any, _NodeView]]:
        if self.kind != "object" or self.children is None:
            return
        yield from self.children.items()

    def is_wrapped_record_array(self) -> bool:
        return (
            not self.partial
            and self.kind == "array"
            and bool(self.children)
            and all(
                child.kind == "object" and bool(child.children) for child in self.children.values()
            )
        )

    def leading_columns(self, max_columns: int = WRAPPED_TABLE_PREVIEW_COLUMNS) -> list[str]:
        if not self.children:
            return []
        columns: list[str] = []
        seen: set[str] = set()
        for item in islice(self.children.values(), WRAPPED_TABLE_COLUMN_SAMPLE_ROWS):
            if not item.children:
                continue
            for key in item.children:
                if isinstance(key, str) and key not in seen:
                    seen.add(key)
                    columns.append(key)
                    if len(columns) >= max_columns:
                        return columns
        return columns


class _Refusal(ValueError):
    def __init__(self, reason: str, position: int = 0, *, budget: bool = False) -> None:
        super().__init__(reason)
        self.position = position
        self.budget = budget


def projection_byte_limit(format: Format, *, expanded_yaml: bool = False) -> int:
    """Reuse the measured input bounds of the structured diff's parsers."""
    if expanded_yaml and format == "yaml":
        # Explicit Values expansion on a 12 MB block mapping: 48/96/192 KiB
        # yielded 319/636/1270 entries in 59/103/241 ms. Copy took up to
        # 209 ms; cumulative process peak was 50.7 MiB with the same node cap.
        return 192 * 1024
    return STRUCTURED_DIFF_MAX_BYTES if format == "json" else SLOW_PARSE_MAX_BYTES


def _mask_jsonc(text: str) -> str:
    """Mask extensions with one space per code point, keeping marks in original text."""
    decoder = json.JSONDecoder()
    masked = list(text)
    pos = 0
    previous = ""
    comma = None
    while pos < len(text):
        char = text[pos]
        if char in " \t\r\n":
            pos += 1
            continue
        if text.startswith(("//", "/*"), pos):
            if text[pos + 1] == "/":
                stop = pos + 2
                while stop < len(text) and text[stop] not in "\r\n":
                    stop += 1
            else:
                close = text.find("*/", pos + 2)
                if close < 0:
                    raise _Refusal("Unterminated JSON block comment", pos)
                stop = close + 2
            masked[pos:stop] = re.sub(r"[^\r\n]", " ", text[pos:stop])
            pos = stop
            continue
        if char in "]}" and comma is not None:
            masked[comma] = " "
        # A trailing comma must follow a value. Strict JSON validates everything
        # else, including the delimiter type and the syntax of that value.
        comma = pos if char == "," and previous and previous in '"0123456789el}]' else None
        previous = char
        if char == '"':
            _, pos = decoder.raw_decode(text, pos)
        else:
            pos += 1
    return "".join(masked)


def _json(text: str, byte_count: int) -> _Value:
    # Validate punctuation and closing delimiters with the standard decoder. Then walk
    # the same grammar retaining offsets and number tokens; no numeric coercion at either pass.
    decoder = json.JSONDecoder(parse_int=str, parse_float=str)
    try:
        decoder.decode(text)
    except json.JSONDecodeError as exc:
        if byte_count > JSONC_MAX_BYTES:
            raise _Refusal("JSONC retry exceeds its byte budget", exc.pos, budget=True) from exc
        text = _mask_jsonc(text)
        decoder.decode(text)
    nodes = 0

    def read(start: int, depth: int) -> _Value:
        nonlocal nodes
        nodes += 1
        if depth > YAML_MAX_DEPTH or nodes > _MAX_NODES:
            raise _Refusal("JSON exceeds the projection budget", start, budget=True)
        token = text[start]
        if token not in "[{":
            scalar, end = decoder.raw_decode(text, start)
            if token in "-0123456789":
                if text[start:end] == "-Infinity":
                    raise _Refusal("Non-finite JSON number", start)
                return _Value("number", text[start:end], start, end)
            if token == '"':
                return _Value("string", _unicode(scalar, start), start, end)
            if isinstance(scalar, float):
                raise _Refusal("Non-finite JSON number", start)
            return _Value("null" if scalar is None else "boolean", scalar, start, end)
        children: dict[Segment, _Value] = {}
        pos = _skip(text, start + 1)
        while text[pos] not in "]}":
            key_start = pos if token == "{" else None
            segment: Segment = len(children)
            if token == "{":
                name, end = decoder.raw_decode(text, pos)
                segment = _unicode(name, pos)
                if segment in children:
                    raise _Refusal("Duplicate mapping key", pos)
                pos = _skip(text, _skip(text, end) + 1)
            child = read(pos, depth + 1)
            child.key_start = key_start
            children[segment] = child
            pos = _skip(text, child.end)
            if text[pos] == ",":
                pos = _skip(text, pos + 1)
        return _Value("array" if token == "[" else "object", None, start, pos + 1, children)

    return read(_skip(text, 0), 0)


def _skip(text: str, start: int) -> int:
    match = _JSON_SPACE.match(text, start)
    assert match is not None
    return match.end()


def _unicode(value: str, pos: int) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise _Refusal("Unpaired Unicode surrogate", pos) from exc
    return value


class _SourceComposer(_Composer):
    """An alias has its own token range but aliases resolve to the anchor's composed node."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.parser.check_event(AliasEvent):
            mark = self.parser.peek_event().start_mark
            raise _Refusal("YAML aliases are unavailable in the ordered projection", mark.index)
        return super().compose_node(parent, index)


def _yaml(text: str, *, keep_source: bool = False) -> list[_Value]:
    # Compose without constructor dispatch. Only the known safe timestamp method
    # validates a scalar below; an explicit tag never selects a constructor.
    yaml = YAML(typ="safe", pure=True)
    yaml.Composer = _SourceComposer
    yaml.max_depth = YAML_MAX_DEPTH
    yaml.composer.nodes_left = STRUCTURED_YAML_MAX_NODES

    def read(node: Node) -> _Value:
        value = build(node)
        if keep_source:
            value.yaml_node = node
        return value

    def build(node: Node) -> _Value:
        start, end = node.start_mark.index, node.end_mark.index
        tag = node.tag.removeprefix(_PREFIX) if node.tag.startswith(_PREFIX) else ""
        children: dict[Segment, _Value] = {}
        if isinstance(node, MappingNode) and tag == "map":
            for key, child in node.value:
                field = read(key)
                if (
                    key.tag != _PREFIX + "str"
                    or field.kind != "string"
                    or not isinstance(field.value, str)
                ):
                    raise _Refusal("Mapping keys must be strings", field.start)
                if field.value in children:
                    raise _Refusal("Duplicate mapping key", field.start)
                value = read(child)
                value.key_start = field.start
                children[field.value] = value
            return _Value("object", None, start, end, children)
        if isinstance(node, SequenceNode) and tag == "seq":
            return _Value("array", None, start, end, {i: read(v) for i, v in enumerate(node.value)})
        if isinstance(node, ScalarNode):
            value = node.value
            if tag == "str":
                return _Value("string", _unicode(value, start), start, end)
            if tag == "timestamp":
                try:
                    SafeConstructor.construct_yaml_timestamp(yaml.constructor, node)
                except (MarkedYAMLError, ValueError, OverflowError) as exc:
                    raise _Refusal("Invalid YAML timestamp", start) from exc
                return _Value("string", _unicode(value, start), start, end)
            if tag == "null" and value.lower() in {"null", "~", ""}:
                return _Value("null", None, start, end)
            if tag == "bool" and value.lower() in {"true", "false"}:
                return _Value("boolean", value.lower() == "true", start, end)
            if (tag == "int" and re.fullmatch(r"[-+]?[0-9]+", value)) or (
                tag == "float" and _NUMERIC.fullmatch(value)
            ):
                return _Value("number", value, start, end)
        raise _Refusal("Unsupported YAML tag or scalar spelling", start)

    docs: list[_Value] = []
    for root in yaml.compose_all(text):
        if yaml.resolver.processing_version != (1, 2):
            raise _Refusal("Only YAML 1.2 is supported", root.start_mark.index)
        docs.append(read(root))
    return docs


def _copy_row(text: str, node: _Value, key: Segment | None, parent: _Value | None) -> str:
    """Copy a complete value or a single-field mapping, preserving authored syntax where possible."""
    start = node.key_start if node.key_start is not None else node.start
    fragment = text[start : node.end]
    member = isinstance(key, str)
    if node.yaml_node is None:
        return "{" + fragment + "}" if member else fragment

    if not member and node.kind == "null" and not fragment:
        return "null"
    expected = _Value("object", None, 0, 0, {key: node}) if isinstance(key, str) else node
    if (
        member
        and parent
        and isinstance(parent.yaml_node, MappingNode)
        and parent.yaml_node.flow_style
    ):
        fragment = "{" + fragment + "}"
    elif "\n" in fragment or "\r" in fragment:
        # Restore the first token's column. Further lines already have their original
        # indentation, including indentation that contributes to a block scalar's value.
        line_start = max(text.rfind("\n", 0, start), text.rfind("\r", 0, start)) + 1
        fragment = " " * (start - line_start) + fragment
    try:
        if _yaml(fragment) == [expected]:
            return fragment
    except (YAMLError, AssertionError, ValueError, OverflowError, RecursionError, _NodeBudgetError):
        # Context can be essential, e.g. an explicit mapping key or empty scalar in a list.
        pass
    # The original composed nodes retain scalar tags and full-precision numeric tokens.
    # Let the YAML emitter choose indentation and quoting for their new standalone context.
    source = node.yaml_node
    if isinstance(key, str):
        source = MappingNode(_PREFIX + "map", [(ScalarNode(_PREFIX + "str", key), source)])
    out = io.StringIO()
    YAML(typ="safe", pure=True).serialize(source, out)
    return out.getvalue()


def _tree_value(node: _Value) -> object:
    """The legacy Tree accepts native JSON values. Keep inexact browser numbers as text."""
    if node.children is not None:
        if node.kind == "array":
            return [_tree_value(child) for child in node.children.values()]
        return {key: _tree_value(child) for key, child in node.children.items()}
    if node.kind != "number" or not isinstance(node.value, str):
        return node.value
    try:
        decimal = Decimal(node.value)
        value = float(decimal)
        if decimal == decimal.to_integral_value():
            return node.value if decimal.copy_abs() > 2**53 - 1 else int(decimal)
        if Decimal(str(value)) == decimal:
            return value
    except (InvalidOperation, OverflowError):
        pass
    return node.value


type _PreviewKind = Literal["key", "string", "number", "boolean", "null", "punct", "summary"]
# Text, balancing delimiters, and the corresponding Structured Tree token kind.
type _PreviewPart = tuple[str, str, _PreviewKind]
type _PreviewToken = tuple[int, int, _PreviewKind]


class _ValuesPreview:
    def __init__(self, format: Format) -> None:
        self.format = format
        # ruamel initializes the resolver table lazily. Keep it within this projection.
        self.resolver = VersionedResolver(version=(1, 2)) if format == "yaml" else None

    def yaml_needs_quotes(self, value: str) -> bool:
        """A plain string must survive both flow delimiters and implicit tag resolution."""
        return self.resolver is not None and (
            not value
            or value[0] in "?:#&*!|>'\"%@`"
            or value in {"...", "---", "-"}
            or value.startswith("- ")
            or value[0].isspace()
            or value[-1].isspace()
            or value.endswith(":")
            or not value.isprintable()
            or _YAML_FLOW_PUNCTUATION.search(value) is not None
            or self.resolver.resolve(ScalarNode, value, (True, False)) != _PREFIX + "str"
        )

    def _string_parts(
        self, value: str, closing: str, kind: Literal["key", "string"]
    ) -> Iterator[_PreviewPart]:
        sample = value[: _PREVIEW_CHARS + 1]
        if self.format == "yaml" and not self.yaml_needs_quotes(sample):
            for char in sample:
                yield char, closing, kind
            return
        quoted = '"' + closing
        yield '"', quoted, kind
        for char in sample:
            if char.isprintable() and char not in '\\"':
                yield char, quoted, kind
            elif self.format == "yaml" and ord(char) > 0xFFFF:
                yield f"\\U{ord(char):08x}", quoted, kind
            else:
                yield json.dumps(char)[1:-1], quoted, kind
        yield '"', closing, kind

    def _parts(self, node: _NodeView, closing: str) -> Iterator[_PreviewPart]:
        """Yield indivisible parts. Visit only the visible prefix."""
        if not node.is_container:
            if isinstance(node.value, str) and node.kind == "string":
                yield from self._string_parts(node.value, closing, "string")
            elif isinstance(node.value, str):
                for char in node.value[: _PREVIEW_CHARS + 1]:
                    yield char, closing, "number"
            else:
                yield json.dumps(node.value), closing, "null" if node.value is None else "boolean"
            return
        opening, end = ("{", "}") if node.kind == "object" else ("[", "]")
        nested = end + closing
        yield opening, nested, "punct"
        for i, (key, child, _valid) in enumerate(node.iter_children()):
            if i:
                yield ", ", nested, "punct"
            if isinstance(key, str):
                yield from self._string_parts(key, nested, "key")
                yield ": ", nested, "punct"
            yield from self._parts(child, nested)
        if node.partial:
            yield ", …" if node.child_count else "…", nested, "summary"
        yield end, closing, "punct"

    def branch(self, node: _NodeView) -> tuple[str, list[_PreviewToken]]:
        """Return the label and its token ranges in Unicode code points."""
        text = closing = ""
        keep = 0
        quote_kind = None
        tokens: list[_PreviewToken] = []
        for part, suffix, kind in self._parts(node, ""):
            start = len(text)
            text += part
            if len(text) > _PREVIEW_CHARS:
                tokens = [
                    (first, min(last, keep), token) for first, last, token in tokens if first < keep
                ]
                tokens.append((keep, keep + 1, "summary"))
                suffix_start = keep + 1
                if quote_kind is not None:
                    tokens.append((suffix_start, suffix_start + 1, quote_kind))
                    suffix_start += 1
                if suffix_start < keep + 1 + len(closing):
                    tokens.append((suffix_start, keep + 1 + len(closing), "punct"))
                return text[:keep] + "…" + closing, tokens
            if kind == "summary" and len(part) > 1:
                # Keep the separator and omission marker indivisible for shortening.
                tokens.append((start, len(text) - 1, "punct"))
                start = len(text) - 1
            if tokens and tokens[-1][2] == kind:
                tokens[-1] = (tokens[-1][0], len(text), kind)
            else:
                tokens.append((start, len(text), kind))
            if len(text) + len(suffix) < _PREVIEW_CHARS:
                keep, closing = len(text), suffix
                quote_kind = kind if suffix.startswith('"') else None
        return text, tokens


type _Offsets = array[int] | None


def _offset_at(offsets: _Offsets, position: int) -> int:
    return position if offsets is None else offsets[position]


def _build_offsets(text: str) -> _Offsets:
    """UTF-8 byte offset table, or ``None`` for ASCII where code-point index == byte offset."""
    if text.isascii():
        return None
    offsets = array("I", [0])
    total = 0
    for char in text:
        total += len(char.encode("utf-8"))
        offsets.append(total)
    return offsets


def _count_nodes(docs: Sequence[_Value]) -> int:
    total = 0
    stack = list(docs)
    while stack:
        node = stack.pop()
        total += 1
        if node.children:
            stack.extend(node.children.values())
    return total


def encode_json_pointer(segments: Sequence[str]) -> str:
    """Encode *segments* as an RFC 6901 JSON Pointer (``~`` -> ``~0``, ``/`` -> ``~1``)."""
    return "".join("/" + segment.replace("~", "~0").replace("/", "~1") for segment in segments)


def _is_wrapped_record_array(node: _NodeView) -> bool:
    """True for a complete, non-empty array whose elements are all non-empty mappings."""
    return node.is_wrapped_record_array()


def _leading_columns(
    node: _NodeView, *, max_columns: int = WRAPPED_TABLE_PREVIEW_COLUMNS
) -> list[str]:
    """Collect up to *max_columns* leading field names across the opening rows."""
    return node.leading_columns(max_columns)


def _wrapped_table_label(segments: Sequence[str]) -> str:
    return " / ".join(segment if segment else '""' for segment in segments)


def _discover_wrapped_tables(root: _NodeView) -> list[dict[str, Any]]:
    """Discover homogeneous arrays of non-empty mappings nested up to WRAPPED_TABLE_MAX_DEPTH."""
    if root.partial or root.kind != "object" or root.child_count == 0:
        return []
    found: list[dict[str, Any]] = []
    scanned = 0

    def walk(current: _NodeView, prefix: tuple[str, ...]) -> None:
        nonlocal scanned
        depth = len(prefix) + 1
        for raw_key, child in current.iter_raw_mapping_entries():
            if scanned >= WRAPPED_TABLE_MAX_SCAN_KEYS or len(found) >= WRAPPED_TABLE_MAX_TABLES:
                return
            scanned += 1
            if not _is_valid_utf8_key(raw_key):
                continue
            segments = (*prefix, raw_key)
            if _is_wrapped_record_array(child):
                found.append(
                    {
                        "pointer": encode_json_pointer(segments),
                        "label": _wrapped_table_label(segments),
                        "row_count": child.child_count,
                        "columns": _leading_columns(child),
                    }
                )
                continue
            if (
                depth < WRAPPED_TABLE_MAX_DEPTH
                and not child.partial
                and child.kind == "object"
                and child.child_count > 0
            ):
                walk(child, segments)

    walk(root, ())
    return found


def _is_native_record_table(
    raw: Any,
    *,
    document: int,
    path: Sequence[Segment],
) -> bool:
    if path or document != 0:
        return False
    if type(raw) is not list and not isinstance(raw, list):
        return False
    if not raw:
        return False
    return all(type(item) is dict or isinstance(item, Mapping) for item in raw)


def _is_record_table(
    docs: Sequence[_Value],
    *,
    document: int,
    path: Sequence[Segment],
    truncated_yaml: bool,
) -> bool:
    """Whether the projected stream collapses to a top-level list of record mappings."""
    if truncated_yaml or path or document != 0:
        return False
    meaningful = [doc for doc in docs if doc.kind != "null"]
    if len(meaningful) == 1:
        root = meaningful[0]
        return (
            root.kind == "array"
            and bool(root.children)
            and all(child.kind == "object" for child in root.children.values())
        )
    return len(meaningful) > 1 and all(doc.kind == "object" for doc in meaningful)


def _summary(
    node: _NodeView,
    offsets: _Offsets,
    presentation: _ValuesPreview | None,
    *,
    node_path: Sequence[Segment] = (),
    allow_wrapped: bool = False,
    valid_pointer_path: bool = True,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "kind": node.kind,
        "child_count": node.child_count,
    }
    if node.partial:
        result["partial"] = True
    elif (span := node.source_range(offsets)) is not None:
        result["source_range"] = span
    if not node.is_container:
        result["value"] = node.value
        if (
            presentation
            and node.kind == "string"
            and isinstance(node.value, str)
            and presentation.yaml_needs_quotes(node.value)
        ):
            result["quoted"] = True
    elif presentation and node.child_count:
        result["preview"], result["preview_tokens"] = presentation.branch(node)
    if (
        allow_wrapped
        and valid_pointer_path
        and 1 <= len(node_path) <= WRAPPED_TABLE_MAX_DEPTH
        and all(isinstance(part, str) for part in node_path)
        and _is_wrapped_record_array(node)
    ):
        segments = tuple(part for part in node_path if isinstance(part, str))
        result["record_table_pointer"] = encode_json_pointer(segments)
        result["record_table_columns"] = _leading_columns(node)
    return result


type _Branch = tuple[
    dict[str, Any], tuple[Segment, ...], bool, Iterator[tuple[Segment, _NodeView, bool]]
]


def _inline_rows(
    page: Iterable[tuple[Segment, _NodeView, bool]],
    offsets: _Offsets,
    depth: int,
    presentation: _ValuesPreview | None,
    *,
    parent_path: Sequence[Segment] = (),
    allow_wrapped: bool = False,
    parent_valid_pointer: bool = True,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    level: deque[_Branch] = deque()
    base = tuple(parent_path)
    for segment, value, seg_valid in page:
        child_path = (*base, segment)
        child_valid = parent_valid_pointer and seg_valid
        node = _summary(
            value,
            offsets,
            presentation,
            node_path=child_path,
            allow_wrapped=allow_wrapped,
            valid_pointer_path=child_valid,
        )
        rows.append({"segment": segment, "node": node})
        if depth > 1 and value.child_count:
            level.append((node, child_path, child_valid, value.iter_children()))

    # Reserve the full root page before sharing its remaining row budget. At each
    # depth a branch draws one row per turn, so a wide first branch cannot crowd
    # its siblings out. Each branch's own rows stay in source order.
    remaining = PAGE_MAX - len(rows)
    for layer in range(2, depth + 1):
        next_level: deque[_Branch] = deque()
        while level and remaining:
            parent, branch_path, branch_valid, entries = level.popleft()
            entry = next(entries, None)
            if entry is None:
                continue
            segment, value, seg_valid = entry
            child_path = (*branch_path, segment)
            child_valid = branch_valid and seg_valid
            node = _summary(
                value,
                offsets,
                presentation,
                node_path=child_path,
                allow_wrapped=allow_wrapped,
                valid_pointer_path=child_valid,
            )
            parent.setdefault("children", []).append({"segment": segment, "node": node})
            remaining -= 1
            level.append((parent, branch_path, branch_valid, entries))
            if layer < depth and value.child_count:
                next_level.append((node, child_path, child_valid, value.iter_children()))
        level = next_level
    return rows


def _fits_copy_budget(value: Any, *, max_nodes: int, max_chars: int) -> bool:
    """Iteratively verify *value* fits *max_nodes* and *max_chars* before serializing."""
    nodes = 0
    chars = 0
    stack: list[Any] = [value]
    while stack:
        current = stack.pop()
        nodes += 1
        if nodes > max_nodes:
            return False
        ctype = type(current)
        if ctype is str:
            chars += len(current)
        elif ctype is dict:
            chars += 2 + max(len(current) - 1, 0)
            for k, v in current.items():
                chars += (len(k) if type(k) is str else 16) + 3
                if chars > max_chars:
                    return False
                stack.append(v)
        elif ctype is list:
            chars += 2 + max(len(current) - 1, 0)
            if chars > max_chars:
                return False
            stack.extend(current)
        elif ctype is int:
            chars += current.bit_length() // 3 + 1
        elif ctype is float or ctype is bool or current is None:
            chars += 8
        elif isinstance(current, Mapping):
            chars += 2 + max(len(current) - 1, 0)
            for k, v in current.items():
                chars += (len(k) if isinstance(k, str) else 16) + 3
                if chars > max_chars:
                    return False
                stack.append(v)
        elif isinstance(current, (list, tuple, set, frozenset)):
            chars += 2 + max(len(current) - 1, 0)
            if chars > max_chars:
                return False
            stack.extend(current)
        elif isinstance(current, (bytes, bytearray)):
            chars += 4 * (len(current) // 3 + 1)
        elif isinstance(current, str):
            chars += len(current)
        else:
            chars += 24
        if chars > max_chars:
            return False
    return True


def _native_copy_row(raw: Any, format: Format, key: Segment | None) -> str | None:
    """Canonically serialize one addressed Tier B node, or return ``None`` past copy bounds."""
    target: Any = {key: raw} if isinstance(key, str) else raw
    max_nodes = NATIVE_COPY_YAML_MAX_NODES if format == "yaml" else NATIVE_COPY_JSON_MAX_NODES
    if not _fits_copy_budget(target, max_nodes=max_nodes, max_chars=NATIVE_COPY_MAX_BYTES):
        return None
    safe_target = _native_json_safe(target)
    if format == "json":
        rendered = json.dumps(safe_target, ensure_ascii=False, indent=2)
    else:
        yaml = YAML(typ="safe", pure=True)
        yaml.indent(mapping=2, sequence=4, offset=2)
        yaml.width = 4096
        yaml.default_flow_style = False
        yaml.allow_unicode = True
        buf = io.StringIO()
        yaml.dump(safe_target, buf)
        rendered = re.sub(r"\n{3,}", "\n\n", buf.getvalue())
    if len(rendered.encode("utf-8")) > NATIVE_COPY_MAX_BYTES:
        return None
    return rendered


def _yaml_preview_boundary(text: str) -> tuple[int, str | None] | None:
    """Find a proven sibling boundary, never a close synthesized at prefix EOF."""
    depth = nodes = item_count = 0
    key: str | None = None
    sequence: str | None = None
    mapping: str | None = None
    mapping_needs_key = True
    nested_keys: set[str] = set()
    seen: set[str] = set()
    boundary = None
    try:
        for event in YAML(typ="safe", pure=True).parse(text):
            if isinstance(event, CollectionEndEvent):
                depth -= 1
                if depth == 0:
                    break
                if depth == 1:
                    sequence = None
                    mapping = None
                continue
            if isinstance(event, AliasEvent):
                return None
            if not isinstance(event, (CollectionStartEvent, ScalarEvent)):
                continue
            nodes += 1
            if nodes > STRUCTURED_YAML_MAX_NODES or depth >= YAML_MAX_DEPTH:
                break
            mark = event.start_mark
            if depth == 0:
                if not isinstance(event, MappingStartEvent) or event.flow_style:
                    return None
            elif depth == 1:
                if key is None:
                    if (
                        not isinstance(event, ScalarEvent)
                        or not isinstance(event.value, str)
                        or mark.column
                        or event.value in seen
                    ):
                        return None
                    key = event.value
                    # Require the actual mapping delimiter inside the window.
                    end = event.end_mark.index
                    if text[end : end + 1] != ":" or end + 1 >= len(text):
                        break
                    if seen:
                        boundary = (mark.index, None)
                    seen.add(key)
                else:
                    if isinstance(event, SequenceStartEvent) and not event.flow_style:
                        sequence, item_count = key, 0
                    elif isinstance(event, MappingStartEvent) and not event.flow_style:
                        mapping, mapping_needs_key = key, True
                        nested_keys.clear()
                    key = None
            elif depth == 2 and mapping is not None:
                if mapping_needs_key:
                    if (
                        not isinstance(event, ScalarEvent)
                        or not isinstance(event.value, str)
                        or event.value in nested_keys
                    ):
                        return None
                    end = event.end_mark.index
                    if (
                        text[mark.index - mark.column : mark.index].strip(" ")
                        or text[end : end + 1] != ":"
                        or end + 1 >= len(text)
                    ):
                        break
                    if nested_keys:
                        boundary = (mark.index, mapping)
                    nested_keys.add(event.value)
                mapping_needs_key = not mapping_needs_key
            elif depth == 2 and sequence is not None:
                # The parser identifies a direct child. Locate its own block-entry
                # indicator on that line; a dash inside a scalar cannot arrive here.
                line = mark.index - mark.column
                leader = text[line : mark.index]
                dash = leader.find("-")
                if (
                    item_count
                    and dash >= 0
                    and not leader[:dash].strip(" ")
                    and leader[dash + 1 :]
                    and not leader[dash + 1 :].strip(" \t")
                ):
                    boundary = (line + dash, sequence)
                item_count += 1
            if isinstance(event, CollectionStartEvent):
                depth += 1
    except MarkedYAMLError as exc:
        if exc.problem_mark is None or exc.problem_mark.index < len(text):
            return None
    return boundary


# Approximate CPython retained heap bytes per parsed `_Value` node, measured with
# tracemalloc on 90 KiB ASCII/UTF-8 JSON (7,502 nodes: 300-352 B/node) and 60 KiB
# YAML (2,500 nodes: 294 B/node keep_source=False, 1,301 B/node keep_source=True).
_ESTIMATED_BYTES_PER_NODE = 320
_ESTIMATED_BYTES_PER_YAML_SOURCE_NODE = 1350


@dataclass(frozen=True, slots=True)
class ParsedStructured:
    """One parsed JSON or YAML document tree, reusable across addressed node slices."""

    invalid_result: dict[str, Any] | None = None
    text: str = ""
    offsets: _Offsets = None
    docs: list[_Value] | None = None
    truncated_yaml: bool = False
    partial_collection: str | None = None
    node_count: int = 0
    keep_source: bool = False
    retained_bytes: int = 0


def _estimate_retained_bytes(
    *,
    text: str,
    offsets: _Offsets,
    node_count: int,
    keep_source: bool,
    input_bytes: int,
) -> int:
    text_bytes = len(text.encode("utf-8")) if text else input_bytes
    offsets_bytes = 0 if offsets is None else len(offsets) * offsets.itemsize
    per_node = _ESTIMATED_BYTES_PER_YAML_SOURCE_NODE if keep_source else _ESTIMATED_BYTES_PER_NODE
    return max(input_bytes, text_bytes + offsets_bytes + node_count * per_node)


def parse_structured(
    data: bytes,
    format: Format,
    *,
    truncated_yaml: bool = False,
    expanded_yaml: bool = False,
    keep_source: bool = False,
) -> ParsedStructured:
    """Decode and parse *data* once for repeated calls to :func:`slice_structured`."""
    if format not in ("json", "yaml"):
        return ParsedStructured(
            invalid_result={"status": "invalid", "diagnostic": "Invalid projection parameters"},
            retained_bytes=256,
        )
    if len(data) > projection_byte_limit(format, expanded_yaml=expanded_yaml):
        return ParsedStructured(
            invalid_result={
                "status": "too_large",
                "diagnostic": "Projection input exceeds its budget",
            },
            retained_bytes=256,
        )
    unavailable = {"status": "too_large", "preview": True, "record_table": False}
    partial_collection = None
    try:
        text = codecs.getincrementaldecoder("utf-8")().decode(data, final=not truncated_yaml)
        if truncated_yaml:
            boundary = _yaml_preview_boundary(text) if format == "yaml" else None
            if boundary is None:
                return ParsedStructured(invalid_result=unavailable, retained_bytes=256)
            cut, partial_collection = boundary
            text = text[:cut]
    except UnicodeDecodeError as exc:
        return ParsedStructured(
            invalid_result={
                "status": "invalid",
                "diagnostic": "Invalid UTF-8",
                "error_byte": exc.start,
            },
            retained_bytes=256,
        )
    except (YAMLError, AssertionError, ValueError, RecursionError):
        return ParsedStructured(invalid_result=unavailable, retained_bytes=256)

    offsets = _build_offsets(text)
    retain_yaml_nodes = keep_source and format == "yaml"
    try:
        docs = (
            [_json(text, len(data))]
            if format == "json"
            else _yaml(text, keep_source=retain_yaml_nodes)
        )
    except _Refusal as exc:
        return ParsedStructured(
            invalid_result={
                "status": "too_large" if exc.budget else "invalid",
                "diagnostic": str(exc),
                "error_byte": _offset_at(offsets, exc.position),
            },
            retained_bytes=256,
        )
    except (_NodeBudgetError, MaxDepthExceededError, RecursionError):
        if expanded_yaml and not truncated_yaml and format == "yaml":
            # All bytes arrived but the full composition exhausted its budget.
            # Keep the same completed-sibling guarantees for the partial tree.
            return parse_structured(
                data,
                format,
                truncated_yaml=True,
                expanded_yaml=True,
                keep_source=keep_source,
            )
        return ParsedStructured(
            invalid_result={
                "status": "too_large",
                "diagnostic": "Projection exceeds its node or depth budget",
            },
            retained_bytes=256,
        )
    except json.JSONDecodeError as exc:
        return ParsedStructured(
            invalid_result={
                "status": "invalid",
                "diagnostic": exc.msg,
                "error_byte": _offset_at(offsets, exc.pos),
            },
            retained_bytes=256,
        )
    except MarkedYAMLError as exc:
        error: dict[str, Any] = {"status": "invalid", "diagnostic": "Invalid YAML"}
        if exc.problem_mark is not None:
            error["error_byte"] = _offset_at(offsets, min(exc.problem_mark.index, len(text)))
        return ParsedStructured(invalid_result=error, retained_bytes=256)
    except (YAMLError, AssertionError, ValueError, OverflowError):
        # ruamel also raises AssertionError and ValueError for malformed directives.
        return ParsedStructured(
            invalid_result={"status": "invalid", "diagnostic": "Invalid structured document"},
            retained_bytes=256,
        )

    if truncated_yaml and docs:
        root = docs[0]
        root.partial = True
        if partial_collection is not None and root.children and partial_collection in root.children:
            root.children[partial_collection].partial = True

    node_count = _count_nodes(docs)
    retained_bytes = _estimate_retained_bytes(
        text=text,
        offsets=offsets,
        node_count=node_count,
        keep_source=retain_yaml_nodes,
        input_bytes=len(data),
    )
    return ParsedStructured(
        text=text,
        offsets=offsets,
        docs=docs,
        truncated_yaml=truncated_yaml,
        partial_collection=partial_collection,
        node_count=node_count,
        keep_source=retain_yaml_nodes,
        retained_bytes=retained_bytes,
    )


def slice_structured(
    parsed: ParsedStructured,
    *,
    document: int = 0,
    path: Sequence[Segment] = (),
    offset: int = 0,
    limit: int = 50,
    depth: int = 1,
    copy_row: bool = False,
    tree: bool = False,
    presentation: Format | None = None,
    allow_record_tables: bool = True,
) -> dict[str, Any]:
    """Project one addressed node and page of children from a :class:`ParsedStructured`."""
    if (
        document < 0
        or offset < 0
        or not 1 <= limit <= PAGE_MAX
        or type(depth) is not int
        or not 1 <= depth <= INLINE_DEPTH_MAX
    ):
        return {"status": "invalid", "diagnostic": "Invalid projection parameters"}
    if len(path) > YAML_MAX_DEPTH:
        return {"status": "too_large", "diagnostic": "Projection input exceeds its budget"}
    if parsed.invalid_result is not None:
        return dict(parsed.invalid_result)
    assert parsed.docs is not None
    unavailable = {"status": "too_large", "preview": True, "record_table": False}
    if parsed.truncated_yaml:
        if document:
            return unavailable
        partial_node = not path or (len(path) == 1 and path[0] == parsed.partial_collection)
        if partial_node and (copy_row or tree):
            return unavailable

    docs = parsed.docs
    offsets = parsed.offsets
    missing = {"status": "missing", "document_count": len(docs)}
    if document >= len(docs):
        return missing
    node = docs[document]
    parent = None
    for part in path:
        if type(part) not in (str, int) or node.children is None or part not in node.children:
            return unavailable if parsed.truncated_yaml else missing
        parent, node = node, node.children[part]
    page = node.iter_children(offset, limit)
    values = _ValuesPreview(presentation) if presentation else None
    meaningful_docs = [doc for doc in docs if doc.kind != "null"]
    allow_wrapped = (
        allow_record_tables
        and not parsed.truncated_yaml
        and len(meaningful_docs) == 1
        and docs[document] is meaningful_docs[0]
        and meaningful_docs[0].kind == "object"
    )
    record_table = allow_record_tables and _is_record_table(
        docs, document=document, path=path, truncated_yaml=parsed.truncated_yaml
    )
    wrapped_tables = (
        _discover_wrapped_tables(node) if allow_wrapped and not path and not record_table else []
    )
    summary = _summary(node, offsets, values, node_path=path, allow_wrapped=allow_wrapped)
    rows = _inline_rows(page, offsets, depth, values, parent_path=path, allow_wrapped=allow_wrapped)
    return {
        **(
            {"copy_text": _copy_row(parsed.text, node, path[-1] if path else None, parent)}
            if copy_row
            else {}
        ),
        **({"tree_value": _tree_value(node)} if tree else {}),
        "status": "ready",
        **({"format": presentation, "page_limit": PAGE_MAX} if presentation else {}),
        **({"preview": True} if parsed.truncated_yaml else {"document_count": len(docs)}),
        "record_table": record_table,
        **({"record_tables": wrapped_tables} if wrapped_tables else {}),
        "node": summary,
        "children": rows,
        "next_offset": offset + limit if offset + limit < node.child_count else None,
    }


def slice_native_structured(
    parsed_value: Any,
    format: Format,
    *,
    document: int = 0,
    path: Sequence[Segment] = (),
    offset: int = 0,
    limit: int = 50,
    depth: int = 1,
    copy_row: bool = False,
    tree: bool = False,
    presentation: Format | None = None,
    allow_record_tables: bool = True,
) -> dict[str, Any]:
    """Project one addressed node and O(page) children from a cached native Python parse.

    Tier B counterpart to :func:`slice_structured`: reads the shared
    ``structured/parser.py`` native parse directly without constructing a byte-span
    ``_Value`` AST. Nodes omit ``source_range``, ``copy_row`` serializes canonically
    within :data:`NATIVE_COPY_MAX_BYTES`, and previews, inline expansion, and wrapped
    record-table discovery share the exact Tier A helpers.
    """
    if (
        format not in ("json", "yaml")
        or document < 0
        or offset < 0
        or not 1 <= limit <= PAGE_MAX
        or type(depth) is not int
        or not 1 <= depth <= INLINE_DEPTH_MAX
    ):
        return {"status": "invalid", "diagnostic": "Invalid projection parameters"}
    if len(path) > YAML_MAX_DEPTH:
        return {"status": "too_large", "diagnostic": "Projection input exceeds its budget"}
    missing = {"status": "missing", "document_count": 1}
    if document != 0:
        return missing

    root = _wrap_native(parsed_value)
    node = root
    valid_pointer_path = True
    for part in path:
        if type(part) not in (str, int):
            return missing
        resolved = node.get_child(part)
        if resolved is None:
            return missing
        node, seg_valid = resolved
        valid_pointer_path = valid_pointer_path and seg_valid

    copy_text: str | None = None
    if copy_row:
        copy_text = _native_copy_row(node.raw, format, path[-1] if path else None)
        if copy_text is None:
            return {
                "status": "too_large",
                "diagnostic": (
                    f"Selected value exceeds the {NATIVE_COPY_MAX_BYTES // 1024} KiB copy limit."
                ),
            }

    page = node.iter_children(offset, limit)
    values = _ValuesPreview(presentation) if presentation else None
    allow_wrapped = allow_record_tables and root.kind == "object"
    record_table = allow_record_tables and _is_native_record_table(
        parsed_value, document=document, path=path
    )
    wrapped_tables = (
        _discover_wrapped_tables(node) if allow_wrapped and not path and not record_table else []
    )
    summary = _summary(
        node,
        None,
        values,
        node_path=path,
        allow_wrapped=allow_wrapped,
        valid_pointer_path=valid_pointer_path,
    )
    rows = _inline_rows(
        page,
        None,
        depth,
        values,
        parent_path=path,
        allow_wrapped=allow_wrapped,
        parent_valid_pointer=valid_pointer_path,
    )
    return {
        **({"copy_text": copy_text} if copy_row and copy_text is not None else {}),
        **({"tree_value": _native_json_safe(node.raw, preserve_large_ints=True)} if tree else {}),
        "status": "ready",
        **({"format": presentation, "page_limit": PAGE_MAX} if presentation else {}),
        "document_count": 1,
        "record_table": record_table,
        **({"record_tables": wrapped_tables} if wrapped_tables else {}),
        "node": summary,
        "children": rows,
        "next_offset": offset + limit if offset + limit < node.child_count else None,
    }


def project_structured(
    data: bytes,
    format: Format,
    *,
    document: int = 0,
    path: Sequence[Segment] = (),
    offset: int = 0,
    limit: int = 50,
    depth: int = 1,
    copy_row: bool = False,
    tree: bool = False,
    truncated_yaml: bool = False,
    expanded_yaml: bool = False,
    presentation: Format | None = None,
) -> dict[str, Any]:
    """Return one node and a page of immediate children. Ranges are half-open UTF-8 bytes.

    The number value is its decimal token as text, including its precision and exponent.
    Source reads use the exact bytes from the same revision. Empty YAML documents in a
    stream occupy their own index, including a trailing explicit empty document.
    A presentation format adds branch labels and YAML string quoting hints for Values.
    """
    if (
        format not in ("json", "yaml")
        or document < 0
        or offset < 0
        or not 1 <= limit <= PAGE_MAX
        or type(depth) is not int
        or not 1 <= depth <= INLINE_DEPTH_MAX
    ):
        return {"status": "invalid", "diagnostic": "Invalid projection parameters"}
    if len(path) > YAML_MAX_DEPTH or len(data) > projection_byte_limit(
        format, expanded_yaml=expanded_yaml
    ):
        return {"status": "too_large", "diagnostic": "Projection input exceeds its budget"}
    parsed = parse_structured(
        data,
        format,
        truncated_yaml=truncated_yaml,
        expanded_yaml=expanded_yaml,
        keep_source=copy_row,
    )
    return slice_structured(
        parsed,
        document=document,
        path=path,
        offset=offset,
        limit=limit,
        depth=depth,
        copy_row=copy_row,
        tree=tree,
        presentation=presentation,
    )
