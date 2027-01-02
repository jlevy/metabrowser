"""Parse + on-demand YAML re-serialization for the structured plugin.

The plugin's ``/api/plugin/structured/parsed`` handler reads bounded bytes
through the content reader and delegates the parse here. We parse once, cache
the payload on a small LRU keyed by the content's own identity and fingerprint,
and ship the parsed tree to the client without eager YAML serialization.
Canonical YAML is serialized on demand (``?projection=yaml``) from the cached
parse when the reader clicks "Copy as YAML" in Tree view.

Comments are dropped in v1 (lossy round-trip). The on-the-wire payload
flags ``comments_supported = False`` so v2 can flip the flag without a
renderer rewrite when ``ruamel.yaml`` round-trip-with-comments lands.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from cachetools import LRUCache

from metabrowser.diff.structured_projection import JSONC_MAX_BYTES
from metabrowser.frontmatter_yaml import (
    YAML_MAX_DEPTH,
    BoundedYamlError,
    json_safe_scalar,
    yaml_parser_mode,
)
from metabrowser.paths_safe import register_root_callback
from metabrowser.source import SubjectNotOpenError, get_source_session
from metabrowser.structured_text import collapse_yaml_documents, decode_text

LOG = logging.getLogger(__name__)


# Hard cap on parse size. Files above this short-circuit to the
# truncated branch and the Tree view falls back to Source. The cap
# is generous (8 MB matches metabrowser's existing
# _TEXT_PREVIEW_MAX_CHUNK_BYTES) but bounded so a 1 GB JSON dump
# doesn't OOM the server.
STRUCTURED_PARSE_MAX_BYTES = int(os.environ.get("STRUCTURED_PARSE_MAX_BYTES", str(8 * 1024 * 1024)))
# Composed-node ceiling for guarded C-first YAML loads (`yaml._yaml.CParser` raw event
# stream in `frontmatter_yaml.py`). Measured 2027-01-02 on Apple Silicon macOS, CPython
# 3.14.7, pyyaml 6.0.3 (best of 3 `time.process_time()`, separate `tracemalloc` peak):
# - 8-field nested record YAML:
#   - 0.87 MiB ( 4,000 rows, ~ 68k composed nodes):  94.2 ms CPU,  4.5 MiB peak
#   - 2.17 MiB (10,000 rows, ~170k composed nodes): 229.8 ms CPU, 11.3 MiB peak
#   - 4.35 MiB (20,000 rows, ~340k composed nodes): 463.2 ms CPU, 22.7 MiB peak
#   - 7.63 MiB (35,000 rows, ~595k composed nodes): 870.9 ms CPU, 39.7 MiB peak
# - Dense flow integer sequences:
#   - 100k items (0.37 MiB): 109.0 ms CPU, 1.1 MiB peak
#   - 300k items (1.12 MiB): 313.2 ms CPU, 3.6 MiB peak
#   - 600k items (2.23 MiB): 625.2 ms CPU, 7.3 MiB peak
# - #542 adversarial 1 MiB 61-deep flow plateau (524k nodes): 681.2 ms CPU.
# 600,000 admits realistic 7-8 MiB YAML datasets under ~0.9 s CPU and ~40 MiB peak.
STRUCTURED_NATIVE_YAML_MAX_NODES = 600_000
# Composed-node ceiling retained whenever pure-Python `ruamel.yaml` runs
# (`METABROWSER_PURE_YAML=1`, libyaml unavailable, or `_load_c_fast` fallback on aliases,
# merge keys, explicit tags, directives, or tabs). Measured 2026-11-28 (7,281 four-field
# rows, 393 KiB, 65,530 nodes: 1.48 s) and 2027-01-02 (tab-in-comment 300k-item dense
# fallback refused at 65,536 nodes in 1.23 s; alias-7 bomb refused at 1 MiB in 3.12 ms).
STRUCTURED_NATIVE_YAML_PURE_MAX_NODES = 65_536
# Expansion-size ceiling for guarded C-first YAML loads (`4 * STRUCTURED_PARSE_MAX_BYTES`,
# 32 MiB at the default 8 MiB file cap). Alias-free native YAML expands at most ~2x its
# input byte count, so 4x refuses no valid alias-free document up to the parse cap while
# pure-Python fallback keeps `FRONTMATTER_MAX_EXPANDED_SIZE` (1 MiB) to bound alias bombs.
STRUCTURED_NATIVE_YAML_MAX_EXPANDED_SIZE = 4 * STRUCTURED_PARSE_MAX_BYTES
_INITIAL_NATIVE_YAML_MAX_EXPANDED_SIZE: Final = STRUCTURED_NATIVE_YAML_MAX_EXPANDED_SIZE
# Maximum node count for on-demand canonical YAML re-serialization
# (`?projection=yaml` Copy-as-YAML buffer). Pure-Python `ruamel.yaml.YAML(pure=True).dump()`
# scales linearly at ~85 us/node on expanded YAML alias DAGs and ~24-50 us/node on plain
# JSON (measured 2026-12-30: 34,569 alias-DAG nodes took 3.09 s; 100k JSON scalars took
# 2.36 s). Default `/parsed` loads run with `serialize=False` so Tree view never pays
# this cost eagerly; capping on-demand YAML copy at 16,384 nodes keeps click-to-copy
# bounded under ~1 s while Tree still renders `parsed` directly above this threshold.
STRUCTURED_PRETTY_YAML_MAX_NODES: Final = 16_384
# Maximum container nesting depth for parsed JSON/JSONC/YAML trees. Matches
# frontmatter_yaml.YAML_MAX_DEPTH and structured_nodes.py so deeply nested
# inputs fail cleanly without exhausting Python's call stack.
STRUCTURED_MAX_DEPTH: Final = YAML_MAX_DEPTH
# Maximum node count for parsed JSON/JSONC trees. Accommodates record lists up
# to RECORDS_MAX_ROWS (500k) + RECORDS_MAX_CELLS (2M) under the 8 MiB byte cap
# while refusing ultra-dense scalar arrays (up to ~4M nodes in 8 MiB).
STRUCTURED_JSON_MAX_NODES: Final = 2_500_000


class StructuredDepthError(ValueError):
    """Raised when a structured document nests past STRUCTURED_MAX_DEPTH."""


class StructuredBudgetError(ValueError):
    """Raised when a structured document exceeds a node or JSONC input budget."""


# Cache entries are bounded by both count and estimated retained heap. Measured
# 2026-12-30 with tracemalloc on parse_structured_bytes: a 1,000-row (64 KiB, 5,001
# nodes) JSON list retained 267 KiB unserialized / 525 KiB serialized (estimated 833 /
# 897 KiB), and a 5,000-row (268 KiB, 30,001 nodes) JSON list retained 1.76 / 2.24 MiB
# (estimated 4.06 / 4.37 MiB). The 8 bytes/source-byte + 64 bytes/node + YAML string fit
# stays an upper bound across ASCII and Unicode shapes, preventing 64 large files from
# retaining gigabytes in memory.
STRUCTURED_CACHE_SIZE = int(os.environ.get("STRUCTURED_CACHE_SIZE", "64"))
STRUCTURED_CACHE_MAX_BYTES = int(
    os.environ.get("STRUCTURED_CACHE_MAX_BYTES", str(64 * 1024 * 1024))
)
_HELD_BYTES_PER_SOURCE_BYTE = 8
_HELD_BYTES_PER_NODE = 64


@dataclass(frozen=True)
class StructuredPayload:
    """The data we cache per (path, mtime_hash) and ship to the client.

    All fields are JSON-serializable; the handler wraps them in a
    JSON envelope with the file's path and ext.
    """

    parsed: Any
    pretty_yaml: str
    node_count: int
    max_depth: int
    parse_error: str | None
    truncated: bool
    # The bytes the parse read, which the record-list table source counts what a parse
    # holds by (records.py); 0 when nothing was parsed.
    source_bytes: int = 0
    # False for a parse made without `pretty_yaml` (`serialize=False`, the default),
    # which `serialize_structured_payload` populates on demand for `?projection=yaml`.
    serialized: bool = True
    # True when parsing was refused specifically for exceeding nesting depth.
    depth_exceeded: bool = False
    # True when parsing was refused because a depth, node, expansion, or JSONC budget
    # was exceeded (as opposed to malformed syntax), so Tier B Values answers `too_large`.
    over_budget: bool = False
    # Active byte cap when truncation was decided, so runtime cap changes invalidate
    # cached truncated entries cleanly.
    parse_limit: int | None = None
    # Active YAML parser mode ("c-first" or "pure") for YAML parses so runtime toggles of
    # `METABROWSER_PURE_YAML` invalidate cached YAML parses cleanly.
    yaml_mode: str | None = None


_FAST_SCALAR_TYPES: Final = (str, int, float, bool, type(None))


def _count_nodes_and_depth(
    value: Any,
    depth: int = 0,
    *,
    max_depth: int | None = None,
    max_nodes: int | None = None,
) -> tuple[int, int]:
    """Walk the parsed tree iteratively. Returns (node_count, max_depth).

    Node count = every container (mapping, sequence, set) plus every leaf value.
    Depth = deepest nesting level reached (0 for a single primitive).
    When *max_depth* or *max_nodes* is provided, raises
    :class:`StructuredDepthError` or :class:`StructuredBudgetError` as soon as
    the limit is exceeded.
    """
    if max_depth is not None and depth > max_depth:
        raise StructuredDepthError(f"Document nests past {max_depth} levels")
    total = 1
    if max_nodes is not None and total > max_nodes:
        raise StructuredBudgetError(f"Document holds more than {max_nodes:,} values")
    if type(value) in _FAST_SCALAR_TYPES:
        return total, depth
    deepest = depth
    stack: list[tuple[Any, int]] = [(value, depth)]
    while stack:
        current, level = stack.pop()
        cur_type = type(current)
        if cur_type is dict:
            children: Any = current.values()
            count = len(current)
        elif cur_type is list or cur_type is tuple or cur_type is set or cur_type is frozenset:
            children = current
            count = len(current)
        elif isinstance(current, Mapping):
            children = current.values()
            count = len(current)
        elif isinstance(current, (list, tuple, set, frozenset)):
            children = current
            count = len(current)
        else:
            continue
        if not count:
            continue
        next_level = level + 1
        if next_level > deepest:
            deepest = next_level
        if max_depth is not None and next_level > max_depth:
            raise StructuredDepthError(f"Document nests past {max_depth} levels")
        total += count
        if max_nodes is not None and total > max_nodes:
            raise StructuredBudgetError(f"Document holds more than {max_nodes:,} values")
        for child in children:
            if type(child) not in _FAST_SCALAR_TYPES:
                stack.append((child, next_level))
    return total, deepest


_CONTAINERS = (Mapping, list, tuple, set, frozenset)


def _fast_json_safe_scalar(value: Any) -> Any:
    """Fast path for common JSON-native scalars before falling back to json_safe_scalar."""
    vtype = type(value)
    if vtype is str:
        return value if value.isascii() else json_safe_scalar(value)
    if vtype is bool or value is None:
        return value
    if vtype is int:
        # 10**4300 has ~14,285 bits; skip bit_length/str checks for ordinary ints.
        if value.bit_length() < 12_000:
            return value
        return json_safe_scalar(value)
    if vtype is float:
        return (
            value
            if value == value and value != float("inf") and value != float("-inf")
            else json_safe_scalar(value)
        )
    return json_safe_scalar(value)


def _json_safe_key(key: Any) -> str:
    """Coerce any YAML/JSON mapping key into a valid UTF-8 JSON object key."""
    if type(key) is str:
        return key if key.isascii() else str(json_safe_scalar(key))
    if isinstance(key, str):
        return str(json_safe_scalar(key))
    if isinstance(key, _CONTAINERS):
        return json.dumps(json_safe_tree(key), ensure_ascii=False, sort_keys=True)
    coerced = json_safe_scalar(key)
    return coerced if isinstance(coerced, str) else json.dumps(coerced)


def json_safe_tree(value: Any) -> Any:
    """Iteratively coerce a parsed Python value into a strictly JSON-safe tree.

    Dates, datetimes, times, binary bytes, sets, non-finite floats, huge
    integers, lone surrogates, and non-string mapping keys are converted using
    :func:`~metabrowser.frontmatter_yaml.json_safe_scalar` so Starlette's
    strict JSON encoder never fails with 500 while cached ``StructuredPayload``
    objects retain native Python types for ``RecordListSource``.
    """
    if type(value) in _FAST_SCALAR_TYPES:
        return _fast_json_safe_scalar(value)
    if not isinstance(value, _CONTAINERS):
        return json_safe_scalar(value)

    root_holder: list[Any] = [None]
    sets_to_sort: list[list[Any]] = []
    # Stack entries: (source_container, target_container, target_slot)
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
                    raw_key
                    if type(raw_key) is str and raw_key.isascii()
                    else _json_safe_key(raw_key)
                )
                val_type = type(raw_val)
                if val_type in _FAST_SCALAR_TYPES:
                    pending_map.pop(safe_key, None)
                    out_map[safe_key] = _fast_json_safe_scalar(raw_val)
                elif val_type is dict or val_type is list or isinstance(raw_val, _CONTAINERS):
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
                if item_type in _FAST_SCALAR_TYPES:
                    out_list[idx] = _fast_json_safe_scalar(item)
                elif item_type is dict or item_type is list or isinstance(item, _CONTAINERS):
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
                if type(member) not in _FAST_SCALAR_TYPES and isinstance(member, _CONTAINERS):
                    stack.append((member, out_set, idx))
                else:
                    out_set[idx] = _fast_json_safe_scalar(member)
        else:
            seq = list(current)
            out_seq: list[Any] = [None] * len(seq)
            parent[slot] = out_seq
            for idx in range(len(seq) - 1, -1, -1):
                item = seq[idx]
                if type(item) not in _FAST_SCALAR_TYPES and isinstance(item, _CONTAINERS):
                    stack.append((item, out_seq, idx))
                else:
                    out_seq[idx] = _fast_json_safe_scalar(item)

    for unsorted in reversed(sets_to_sort):
        unsorted.sort(key=lambda member: json.dumps(member, sort_keys=True, ensure_ascii=False))
    return root_holder[0]


def _serialize_to_yaml(value: Any) -> str:
    """Serialize a JSON-safe value to a YAML string matching the
    metabrowser YAML aesthetic (indent=2, no wrap, double-quoted
    strings, plain keys, single blank line between blocks).

    Prefers ``ruamel.yaml`` (round-trip-capable, unlocks v2 comment
    preservation); falls back to ``pyyaml`` if ruamel isn't installed
    in this environment. Either produces output that the renderer's
    line-classification works on.
    """
    try:
        from ruamel.yaml import (
            YAML,  # type: ignore[import-not-found]
        )
        from ruamel.yaml.compat import (
            StringIO,  # type: ignore[import-not-found]
        )

        # Pin pure=True so YAML emission stays deterministic regardless of whether
        # optional `ruamel.yaml.clib` is installed (`yaml-accelerator` extra).
        yaml = YAML(pure=True)
        yaml.indent(mapping=2, sequence=4, offset=2)
        yaml.width = 4096  # effectively no wrap
        yaml.default_flow_style = False
        yaml.allow_unicode = True
        # Match YamlViewer's QUOTE_DOUBLE preference for strings.
        yaml.default_style = None  # let ruamel pick per value; we post-process
        buf = StringIO()
        yaml.dump(value, buf)
        text = buf.getvalue()
    except ImportError:
        import yaml as pyyaml  # type: ignore[import-not-found]

        text = pyyaml.safe_dump(
            value,
            default_flow_style=False,
            indent=2,
            width=4096,
            allow_unicode=True,
            sort_keys=False,
        )

    return re.sub(r"\n{3,}", "\n\n", text)


def _looks_like_jsonc(text: str, pos: int) -> bool:
    """Whether a strict JSON syntax failure at *pos* plausibly reflects JSONC/JSON5 syntax."""
    if text[pos : pos + 2] in ("//", "/*"):
        return True
    if pos < len(text):
        ch = text[pos]
        if ch == "'":
            return True
        if ch in ("]", "}"):
            before = text[max(0, pos - 64) : pos].rstrip()
            if before.endswith(","):
                return True
    stripped = text.lstrip()
    return stripped.startswith(("//", "/*"))


def _parse_text(text: str, ext: str, *, source_bytes: int | None = None) -> Any:
    """Parse JSON or YAML text into a Python value.

    Raises whatever the underlying parser raises on malformed input.
    The caller turns that into a ``parse_error`` field rather than a
    5xx response.
    """
    if ext == ".json":
        strict_text = text.removeprefix("\ufeff")
        try:
            return json.loads(strict_text)
        except RecursionError as exc:
            raise StructuredDepthError(f"JSON nests past {STRUCTURED_MAX_DEPTH} levels") from exc
        except json.JSONDecodeError as exc:
            # JSONC dialect (tsconfig.json, .vscode/*.json, ...): comments
            # and trailing commas. Strict ``json`` stays the fast path for
            # normal JSON of any size; only small files that fail it fall
            # through to pure-Python ``json5``, bounded by JSONC_MAX_BYTES.
            byte_len = len(strict_text.encode("utf-8")) if source_bytes is None else source_bytes
            if byte_len > JSONC_MAX_BYTES:
                if _looks_like_jsonc(strict_text, exc.pos):
                    raise StructuredBudgetError(
                        f"JSONC input exceeds {JSONC_MAX_BYTES:,} byte limit"
                    ) from exc
                raise
            import json5  # type: ignore[import-not-found]

            try:
                return json5.loads(strict_text)
            except RecursionError as exc2:
                raise StructuredDepthError(
                    f"JSONC nests past {STRUCTURED_MAX_DEPTH} levels"
                ) from exc2
    from metabrowser import frontmatter_yaml

    # The Tree serializer, node count, Values Tier B adapter, and record grid all walk
    # the parsed value. Under guarded C-first (`yaml._yaml.CParser`), lift the 1 MiB /
    # 65,536-node ceiling to cover files up to STRUCTURED_PARSE_MAX_BYTES (8 MiB), while
    # keeping the tighter pure-Python bounds whenever pure ruamel runs (forced
    # `METABROWSER_PURE_YAML=1`, unavailable CParser, or fallback on aliases/merges/tabs).
    pure_expanded = frontmatter_yaml.FRONTMATTER_MAX_EXPANDED_SIZE
    pure_nodes = min(STRUCTURED_NATIVE_YAML_MAX_NODES, STRUCTURED_NATIVE_YAML_PURE_MAX_NODES)
    if yaml_parser_mode() == "c-first":
        c_expanded = (
            STRUCTURED_NATIVE_YAML_MAX_EXPANDED_SIZE
            if STRUCTURED_NATIVE_YAML_MAX_EXPANDED_SIZE != _INITIAL_NATIVE_YAML_MAX_EXPANDED_SIZE
            else 4 * STRUCTURED_PARSE_MAX_BYTES
        )
        max_expanded = max(pure_expanded, c_expanded)
        max_nodes = STRUCTURED_NATIVE_YAML_MAX_NODES
    else:
        max_expanded = pure_expanded
        max_nodes = pure_nodes
    docs = frontmatter_yaml.load_bounded_native_yaml_documents(
        text,
        max_expanded_size=max_expanded,
        max_nodes=max_nodes,
        pure_max_expanded_size=min(max_expanded, pure_expanded),
        pure_max_nodes=min(max_nodes, pure_nodes),
    )
    return collapse_yaml_documents(docs)


def _estimated_bytes(payload: StructuredPayload) -> int:
    """Upper-bound estimate of the heap bytes retained by one cached payload."""

    return max(
        1,
        payload.source_bytes * _HELD_BYTES_PER_SOURCE_BYTE
        + min(payload.node_count, payload.source_bytes) * _HELD_BYTES_PER_NODE
        + sys.getsizeof(payload.pretty_yaml)
        + len(payload.parse_error or ""),
    )


def _subject_scope() -> str:
    """Active subject identity so cached entries never collide across roots or pins."""

    try:
        return get_source_session().subject.identity
    except SubjectNotOpenError:
        return ""


CacheKey = tuple[str, str, str, str]


class _PayloadCache:
    """Thread-safe LRU cache bounded by entry count and estimated retained bytes."""

    def __init__(self, *, maxsize: int, max_bytes: Callable[[], int]) -> None:
        self.maxsize = maxsize
        self._max_bytes = max_bytes
        self._cache: LRUCache[CacheKey, tuple[StructuredPayload, int]] = LRUCache(
            maxsize=max(0, maxsize)
        )
        self._bytes = 0
        self._lock = threading.Lock()

    @property
    def currbytes(self) -> int:
        with self._lock:
            return self._bytes

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)

    def get(self, key: CacheKey) -> StructuredPayload | None:
        with self._lock:
            found = self._cache.get(key)
            return None if found is None else found[0]

    def __setitem__(self, key: CacheKey, payload: StructuredPayload) -> None:
        max_bytes = self._max_bytes()
        if self.maxsize < 1 or max_bytes < 1:
            return
        weight = _estimated_bytes(payload)
        with self._lock:
            current = self._cache.get(key)
            if (
                current is not None
                and current[0].serialized
                and not payload.serialized
                and not current[0].truncated
                and current[0].parse_error is None
                and not payload.truncated
                and payload.parse_error is None
            ):
                # Never downgrade an already-serialized valid entry when a concurrent
                # serialize=False load finishes later for the same key.
                return
            existing = self._cache.pop(key, None)
            if existing is not None:
                self._bytes -= existing[1]
            while len(self._cache) >= self.maxsize:
                _, (_, dropped) = self._cache.popitem()
                self._bytes -= dropped
            self._cache[key] = (payload, weight)
            self._bytes += weight
            while len(self._cache) > 1 and self._bytes > max_bytes:
                _, (_, dropped) = self._cache.popitem()
                self._bytes -= dropped

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._bytes = 0


_PAYLOAD_CACHE = _PayloadCache(
    maxsize=STRUCTURED_CACHE_SIZE, max_bytes=lambda: STRUCTURED_CACHE_MAX_BYTES
)


def _clear_payload_cache() -> None:
    _PAYLOAD_CACHE.clear()


register_root_callback(_clear_payload_cache)


def lookup_structured_payload(
    identity: str, ext: str, fingerprint: str, *, scope: str | None = None
) -> StructuredPayload | None:
    """A payload parsed earlier for content that has not changed since.

    Keyed by the captured subject/storage scope and the content reader's own fingerprint
    -- an mtime hash under an attached folder, a blob object id on a pinned revision -- so
    one cache serves both source kinds and a hit costs no read.
    """

    resolved_scope = _subject_scope() if scope is None else scope
    return _PAYLOAD_CACHE.get((resolved_scope, identity, ext, fingerprint))


def remember_structured_payload(
    identity: str,
    ext: str,
    fingerprint: str,
    payload: StructuredPayload,
    *,
    scope: str | None = None,
) -> None:
    """Keep *payload* for the next request, when the cache holds anything at all.

    ``STRUCTURED_CACHE_SIZE`` of zero or less means cache nothing and parse every
    request, which is how ``functools.lru_cache`` read it through 0.11.0. A
    cachetools cache of that size refuses every store instead, so it is not asked.
    """

    if _PAYLOAD_CACHE.maxsize < 1:
        return
    resolved_scope = _subject_scope() if scope is None else scope
    _PAYLOAD_CACHE[(resolved_scope, identity, ext, fingerprint)] = payload


def truncated_payload(*, parse_limit: int | None = None) -> StructuredPayload:
    return StructuredPayload(
        parsed=None,
        pretty_yaml="",
        node_count=0,
        max_depth=0,
        parse_error=None,
        truncated=True,
        parse_limit=parse_limit,
    )


def _pretty_yaml(parsed: Any, label: str, *, node_count: int | None = None) -> str:
    if node_count is not None and node_count > STRUCTURED_PRETTY_YAML_MAX_NODES:
        return ""
    try:
        return _serialize_to_yaml(parsed)
    except Exception:
        try:
            return _serialize_to_yaml(json_safe_tree(parsed))
        except Exception as exc:
            # Parsing succeeded but serialization failed — uncommon (the
            # output is just structured data the YAML serializer should
            # handle), so log loudly and ship the parsed tree with an
            # empty pretty_yaml. The client still gets the tree view.
            LOG.warning("structured: failed to serialize %s to YAML: %s", label, exc, exc_info=True)
            return ""


def _payload_from_parsed(
    parsed: Any,
    *,
    label: str,
    source_bytes: int,
    serialize: bool,
    yaml_mode: str | None = None,
) -> StructuredPayload:
    node_count, max_depth = _count_nodes_and_depth(
        parsed,
        max_depth=STRUCTURED_MAX_DEPTH,
        max_nodes=STRUCTURED_JSON_MAX_NODES,
    )
    did_serialize = serialize and node_count <= STRUCTURED_PRETTY_YAML_MAX_NODES
    pretty_yaml = _pretty_yaml(parsed, label, node_count=node_count) if did_serialize else ""
    return StructuredPayload(
        parsed=parsed,
        pretty_yaml=pretty_yaml,
        node_count=node_count,
        max_depth=max_depth,
        parse_error=None,
        truncated=False,
        source_bytes=source_bytes,
        serialized=did_serialize,
        yaml_mode=yaml_mode,
    )


def yaml_copy_available(payload: StructuredPayload) -> bool:
    """Whether on-demand canonical YAML copy is available within the node budget."""

    return (
        not payload.truncated
        and payload.parse_error is None
        and payload.node_count <= STRUCTURED_PRETTY_YAML_MAX_NODES
    )


def serialize_structured_payload(payload: StructuredPayload) -> StructuredPayload:
    """*payload* with its canonical YAML written, from its own parse."""

    if payload.serialized or not yaml_copy_available(payload):
        return payload
    return dataclasses.replace(
        payload,
        pretty_yaml=_pretty_yaml(payload.parsed, "cached parse", node_count=payload.node_count),
        serialized=True,
    )


def error_payload(
    exc: Exception, *, source_bytes: int = 0, yaml_mode: str | None = None
) -> StructuredPayload:
    """Content that could not be read as a tree, with the reason the client shows."""

    depth_exceeded = isinstance(exc, (StructuredDepthError, RecursionError))
    over_budget = (
        depth_exceeded
        or isinstance(exc, StructuredBudgetError)
        or (isinstance(exc, BoundedYamlError) and exc.over_budget)
    )
    return StructuredPayload(
        parsed=None,
        pretty_yaml="",
        node_count=0,
        max_depth=0,
        parse_error=f"{type(exc).__name__}: {exc}",
        truncated=False,
        source_bytes=source_bytes,
        depth_exceeded=depth_exceeded,
        over_budget=over_budget,
        yaml_mode=yaml_mode,
    )


def parse_structured_bytes(data: bytes, ext: str, *, serialize: bool = False) -> StructuredPayload:
    """Parse JSON/YAML bytes. The only parse entry point; bounds are the caller's.

    ``serialize=False`` (the default) skips canonical YAML emission: writing
    ``pretty_yaml`` with pure-Python ``ruamel.yaml`` is >99% of mid-sized JSON load CPU,
    so default Tree-view, Values Tier B, and record-list table loads parse alone and
    ``serialize_structured_payload`` materializes YAML on demand for ``?projection=yaml``.

    The caller reads through the bounded content reader, so the bytes that
    arrive here are already capped. The length check keeps that a fact rather
    than an assumption for a caller that read from somewhere else.
    """

    yaml_mode = yaml_parser_mode() if ext in (".yaml", ".yml") else None
    if len(data) > STRUCTURED_PARSE_MAX_BYTES:
        return truncated_payload(parse_limit=STRUCTURED_PARSE_MAX_BYTES)
    try:
        parsed = _parse_text(decode_text(data), ext, source_bytes=len(data))
        return _payload_from_parsed(
            parsed,
            label="bytes",
            source_bytes=len(data),
            serialize=serialize,
            yaml_mode=yaml_mode,
        )
    except Exception as exc:
        return error_payload(exc, source_bytes=len(data), yaml_mode=yaml_mode)
