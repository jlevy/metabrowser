"""Top-level JSON Schema field resolution for SoftSchema tables and describe routes.

Walks each compiled schema's top-level ``properties``, resolving local ``$ref`` pointers
(``#/$defs/...`` and ``#/definitions/...``) and unwrapping nullable ``anyOf``/``oneOf``
and type-list unions with cycle protection—without flattening nested object properties
into top-level columns.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any, Final

from metabrowser.plugin_api import FieldType

_X_SOFTSCHEMA: Final = "x-softschema"
_MAX_UNWRAP_DEPTH: Final = 32
_MAX_UNWRAP_STEPS: Final = 64

SCALAR_JSON_TYPES: Final[Mapping[str, FieldType]] = {
    "string": "text",
    "integer": "integer",
    "number": "real",
    "boolean": "boolean",
}

JSON_FIELD_TYPES: Final[Mapping[str, FieldType]] = {
    **SCALAR_JSON_TYPES,
    "object": "json",
    "array": "json",
}


@dataclass(frozen=True, slots=True)
class ResolvedFieldMeta:
    """Resolved metadata for one top-level property of a JSON Schema document."""

    name: str
    json_type: str | None = None
    enum: tuple[str, ...] | None = None
    required: bool = False
    nullable: bool | None = None
    title: str | None = None
    description: str | None = None
    format: str | None = None
    pattern: str | None = None
    item_type: str | None = None
    item_format: str | None = None
    item_pattern: str | None = None
    item_enum: tuple[str, ...] | None = None
    definition: str | None = None
    softmeta: Mapping[str, Any] = dc_field(default_factory=dict[str, Any])

    def table_field_type(self) -> tuple[FieldType | None, bool]:
        """Map resolved JSON Schema metadata to ``(FieldType | None, is_scalar_list)``."""
        if self.json_type == "array" and self.item_type in SCALAR_JSON_TYPES:
            item_kind = SCALAR_JSON_TYPES[self.item_type]
            if item_kind == "text":
                if self.item_format == "date":
                    item_kind = "date"
                elif self.item_format == "date-time":
                    item_kind = "datetime"
            return item_kind, True
        kind = JSON_FIELD_TYPES.get(self.json_type or "")
        if kind == "text":
            if self.format == "date":
                kind = "date"
            elif self.format == "date-time":
                kind = "datetime"
        return kind, False


def _unescape_pointer(segment: str) -> str:
    return segment.replace("~1", "/").replace("~0", "~")


def _resolve_local_ref(root: Mapping[str, Any], ref: str) -> Mapping[str, Any] | None:
    if not ref.startswith("#/"):
        return None
    cursor: Any = root
    for raw_segment in ref[2:].split("/"):
        segment = _unescape_pointer(raw_segment)
        if isinstance(cursor, Mapping) and segment in cursor:
            cursor = cursor[segment]
        else:
            return None
    return cursor if isinstance(cursor, Mapping) else None


def _definition_name(ref: str | None) -> str | None:
    if not ref or not ref.startswith("#/"):
        return None
    parts = ref.split("/")
    if len(parts) == 3 and parts[1] in ("$defs", "definitions"):
        return _unescape_pointer(parts[2])
    return None


def _text(node: Mapping[str, Any], key: str) -> str | None:
    value = node.get(key)
    return value if isinstance(value, str) else None


def _merge_softmeta(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for source in (base, override):
        meta = source.get(_X_SOFTSCHEMA)
        if isinstance(meta, Mapping):
            merged.update(meta)
    return merged


def _extract_string_enum(node: Mapping[str, Any]) -> tuple[str, ...] | None:
    raw = node.get("enum")
    if isinstance(raw, list):
        non_null = [item for item in raw if item is not None]
        if non_null and all(isinstance(item, str) for item in non_null):
            return tuple(non_null)
    return None


def _nullable_union_branch(node: Mapping[str, Any]) -> tuple[Mapping[str, Any] | None, bool]:
    for keyword in ("anyOf", "oneOf"):
        branches = node.get(keyword)
        if not isinstance(branches, list) or len(branches) < 2:
            continue
        null_branches = [
            entry
            for entry in branches
            if isinstance(entry, Mapping) and entry.get("type") == "null"
        ]
        other_branches = [
            entry
            for entry in branches
            if isinstance(entry, Mapping) and entry.get("type") != "null"
        ]
        if null_branches and len(other_branches) == 1:
            return other_branches[0], True
    return None, False


def _finalize_node_nullability(node: dict[str, Any], nullable: bool | None) -> bool | None:
    raw_type = node.get("type")
    if isinstance(raw_type, list):
        non_null = [item for item in raw_type if isinstance(item, str) and item != "null"]
        if "null" in raw_type:
            nullable = True
        if len(non_null) == 1:
            node["type"] = non_null[0]

    raw_enum = node.get("enum")
    if isinstance(raw_enum, list) and any(item is None for item in raw_enum):
        nullable = True
    return nullable


def _unwrap_node(
    root: Mapping[str, Any],
    raw: Mapping[str, Any],
    seen: frozenset[str] = frozenset(),
    *,
    ref_cache: dict[str, tuple[dict[str, Any], bool | None, str | None]] | None = None,
) -> tuple[dict[str, Any], bool | None, str | None]:
    """Iteratively resolve ``$ref`` and nullable ``anyOf``/``oneOf`` unions with strict bounds.

    Uses an explicit frame stack (zero Python recursion), enforces ``_MAX_UNWRAP_DEPTH`` and
    a per-property ``_MAX_UNWRAP_STEPS`` step budget, propagates ``$ref`` cycle sets across
    subsequent union unwraps, and optionally memoizes resolved ``$ref`` targets per schema.
    """
    node: dict[str, Any] = dict(raw)
    nullable: bool | None = None
    definition: str | None = None
    active_seen: frozenset[str] = seen
    steps = 0
    cycled = False
    # Frame: (kind, ref, overlay, def_name, outer_nullable, outer_seen)
    frames: list[
        tuple[str, str | None, dict[str, Any], str | None, bool | None, frozenset[str]]
    ] = []

    while True:
        # 1. Resolve local $ref when within step/depth bounds and not cyclic.
        ref = _text(node, "$ref")
        if ref is not None and ref in active_seen:
            cycled = True
        elif ref is not None:
            def_here = _definition_name(ref)
            if steps < _MAX_UNWRAP_STEPS and len(frames) < _MAX_UNWRAP_DEPTH:
                cached = ref_cache.get(ref) if ref_cache is not None else None
                if cached is not None:
                    steps += 1
                    resolved_target, target_nullable, target_def = cached
                    merged_softmeta = _merge_softmeta(resolved_target, node)
                    overlay = {k: v for k, v in node.items() if k != "$ref"}
                    node = {**resolved_target, **overlay}
                    if merged_softmeta:
                        node[_X_SOFTSCHEMA] = merged_softmeta
                    if target_nullable is True:
                        nullable = True
                    definition = definition or def_here or target_def
                    active_seen = active_seen | {ref}
                    continue
                target = _resolve_local_ref(root, ref)
                if target is not None:
                    steps += 1
                    overlay = {k: v for k, v in node.items() if k != "$ref"}
                    frames.append(
                        ("ref", ref, overlay, definition or def_here, nullable, active_seen)
                    )
                    node = dict(target)
                    nullable = None
                    definition = None
                    active_seen = active_seen | {ref}
                    continue
            elif def_here and definition is None:
                definition = def_here

        # 2. Unwrap nullable anyOf / oneOf union branch.
        branch, union_nullable = _nullable_union_branch(node)
        if union_nullable:
            nullable = True
        if branch is not None and steps < _MAX_UNWRAP_STEPS and len(frames) < _MAX_UNWRAP_DEPTH:
            steps += 1
            overlay = {k: v for k, v in node.items() if k not in ("anyOf", "oneOf")}
            frames.append(("union", None, overlay, definition, nullable, active_seen))
            node = dict(branch)
            nullable = None
            definition = None
            continue

        # 3. Leaf reached: finalize type-list / enum nullability and fold parent frame.
        nullable = _finalize_node_nullability(node, nullable)
        if not frames:
            return node, nullable, definition

        kind, frame_ref, overlay, outer_def, outer_nullable, outer_seen = frames.pop()
        if (
            kind == "ref"
            and frame_ref is not None
            and ref_cache is not None
            and frame_ref not in ref_cache
            and not cycled
            and steps < _MAX_UNWRAP_STEPS
        ):
            ref_cache[frame_ref] = (dict(node), nullable, definition)

        merged_softmeta = _merge_softmeta(node, overlay)
        node = {**node, **overlay}
        if merged_softmeta:
            node[_X_SOFTSCHEMA] = merged_softmeta
        nullable = True if (outer_nullable is True or nullable is True) else None
        definition = outer_def or definition
        if kind == "ref" and frame_ref is not None:
            # Keep `frame_ref` in `active_seen` so any outer anyOf/oneOf cannot re-enter it.
            active_seen = outer_seen | {frame_ref}
        else:
            active_seen = outer_seen


def resolve_top_level_fields(schema_doc: Mapping[str, Any]) -> dict[str, ResolvedFieldMeta]:
    """Return resolved metadata for each top-level property of *schema_doc*."""
    properties = schema_doc.get("properties")
    if not isinstance(properties, Mapping):
        return {}
    raw_required = schema_doc.get("required")
    required_set = (
        {item for item in raw_required if isinstance(item, str)}
        if isinstance(raw_required, list)
        else set()
    )
    ref_cache: dict[str, tuple[dict[str, Any], bool | None, str | None]] = {}
    resolved: dict[str, ResolvedFieldMeta] = {}
    for name, raw_prop in properties.items():
        if not isinstance(name, str) or not isinstance(raw_prop, Mapping):
            continue
        node, nullable, definition = _unwrap_node(schema_doc, raw_prop, ref_cache=ref_cache)
        json_type = _text(node, "type")
        enum = _extract_string_enum(node)
        if json_type is None and enum is not None:
            json_type = "string"

        item_type: str | None = None
        item_format: str | None = None
        item_pattern: str | None = None
        item_enum: tuple[str, ...] | None = None
        raw_items = node.get("items")
        if isinstance(raw_items, Mapping):
            item_node, _, item_def = _unwrap_node(schema_doc, raw_items, ref_cache=ref_cache)
            item_type = _text(item_node, "type")
            item_format = _text(item_node, "format")
            item_pattern = _text(item_node, "pattern")
            item_enum = _extract_string_enum(item_node)
            if item_type is None and item_enum is not None:
                item_type = "string"
            if item_type is None and isinstance(item_node.get("properties"), Mapping):
                item_type = "object"
            definition = definition or item_def

        raw_softmeta = node.get(_X_SOFTSCHEMA)
        softmeta: dict[str, Any] = dict(raw_softmeta) if isinstance(raw_softmeta, Mapping) else {}
        resolved[name] = ResolvedFieldMeta(
            name=name,
            json_type=json_type,
            enum=enum,
            required=name in required_set,
            nullable=nullable,
            title=_text(node, "title"),
            description=_text(node, "description"),
            format=_text(node, "format"),
            pattern=_text(node, "pattern"),
            item_type=item_type,
            item_format=item_format,
            item_pattern=item_pattern,
            item_enum=item_enum,
            definition=definition,
            softmeta=softmeta,
        )
    return resolved


def schema_defs_names(schema_doc: Mapping[str, Any]) -> list[str]:
    """Return sorted ``$defs`` / ``definitions`` names declared in *schema_doc*."""
    names: set[str] = set()
    for key in ("$defs", "definitions"):
        block = schema_doc.get(key)
        if isinstance(block, Mapping):
            names.update(name for name in block if isinstance(name, str))
    return sorted(names)


def schema_root_metadata(schema_doc: Mapping[str, Any]) -> dict[str, Any]:
    """Extract root title, description, schema_id, contract, and softmeta."""
    raw_softmeta = schema_doc.get(_X_SOFTSCHEMA)
    softmeta: dict[str, Any] = dict(raw_softmeta) if isinstance(raw_softmeta, Mapping) else {}
    contract = softmeta.get("contract")
    return {
        "contract": contract if isinstance(contract, str) else None,
        "schema_id": _text(schema_doc, "$id"),
        "title": _text(schema_doc, "title"),
        "description": _text(schema_doc, "description"),
        "softmeta": softmeta,
    }
