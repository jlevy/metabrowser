"""Parse + re-serialize JSON / YAML for the structured plugin.

The plugin's ``/api/plugin/structured/parsed`` handler reads bounded bytes
through the content reader and delegates the parse here. We parse once, cache
the ``(parsed, pretty_yaml)`` pair on a small LRU keyed by the content's own
identity and fingerprint, and ship the result to the client which renders it
as a virtualized YAML-styled tree.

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
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from cachetools import LRUCache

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
# A four-field YAML record grid of 7,281 rows (393,174 bytes, 65,530 nodes)
# composed, measured and constructed in 1.48 s on 2026-11-28 (Python 3.14).
# The legacy grid reads the whole list to sort it; this bounds that initial parse.
STRUCTURED_NATIVE_YAML_MAX_NODES = 65_536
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
    # False for a parse made without `pretty_yaml` (`serialize=False`), which
    # `serialize_structured_payload` writes when the Tree view first asks for it.
    serialized: bool = True


def _count_nodes_and_depth(value: Any, depth: int = 0) -> tuple[int, int]:
    """Walk the parsed tree once. Returns (node_count, max_depth).

    Node count = every container (dict, list) plus every leaf value.
    Depth = deepest nesting level reached (0 for a single primitive).
    """
    if isinstance(value, dict):
        if not value:
            return 1, depth
        total = 1
        max_d = depth
        for v in value.values():
            n, d = _count_nodes_and_depth(v, depth + 1)
            total += n
            if d > max_d:
                max_d = d
        return total, max_d
    if isinstance(value, list):
        if not value:
            return 1, depth
        total = 1
        max_d = depth
        for v in value:
            n, d = _count_nodes_and_depth(v, depth + 1)
            total += n
            if d > max_d:
                max_d = d
        return total, max_d
    # Leaf: primitive value.
    return 1, depth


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

        yaml = YAML()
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


def _parse_text(text: str, ext: str) -> Any:
    """Parse JSON or YAML text into a JSON-safe Python value.

    Raises whatever the underlying parser raises on malformed input.
    The caller turns that into a ``parse_error`` field rather than a
    5xx response.
    """
    if ext == ".json":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # JSONC dialect (tsconfig.json, .vscode/*.json, ...): comments
            # and trailing commas. Strict ``json`` stays the fast path for
            # normal JSON of any size; only files that fail it fall through
            # to ``json5``, and those are tiny config files, so json5's
            # pure-Python speed never touches the hot path.
            import json5  # type: ignore[import-not-found]

            return json5.loads(text)
    from metabrowser.frontmatter_yaml import (
        FRONTMATTER_MAX_EXPANDED_SIZE,
        load_bounded_native_yaml_documents,
    )

    # The Tree serializer, node count and record grid all walk an expanded value.
    # Share the measured expansion budget across the stream before any of them run.
    docs = load_bounded_native_yaml_documents(
        text,
        max_expanded_size=FRONTMATTER_MAX_EXPANDED_SIZE,
        max_nodes=STRUCTURED_NATIVE_YAML_MAX_NODES,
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


def truncated_payload() -> StructuredPayload:
    return StructuredPayload(
        parsed=None,
        pretty_yaml="",
        node_count=0,
        max_depth=0,
        parse_error=None,
        truncated=True,
    )


def _pretty_yaml(parsed: Any, label: str) -> str:
    try:
        return _serialize_to_yaml(parsed)
    except Exception as exc:
        # Parsing succeeded but serialization failed — uncommon (the
        # output is just structured data the YAML serializer should
        # handle), so log loudly and ship the parsed tree with an
        # empty pretty_yaml. The client still gets the tree view.
        LOG.warning("structured: failed to serialize %s to YAML: %s", label, exc, exc_info=True)
        return ""


def _payload_from_parsed(
    parsed: Any, *, label: str, source_bytes: int, serialize: bool
) -> StructuredPayload:
    pretty_yaml = _pretty_yaml(parsed, label) if serialize else ""
    node_count, max_depth = _count_nodes_and_depth(parsed)
    return StructuredPayload(
        parsed=parsed,
        pretty_yaml=pretty_yaml,
        node_count=node_count,
        max_depth=max_depth,
        parse_error=None,
        truncated=False,
        source_bytes=source_bytes,
        serialized=serialize,
    )


def serialize_structured_payload(payload: StructuredPayload) -> StructuredPayload:
    """*payload* with its canonical YAML written, from its own parse."""

    if payload.serialized:
        return payload
    return dataclasses.replace(
        payload, pretty_yaml=_pretty_yaml(payload.parsed, "cached parse"), serialized=True
    )


def error_payload(exc: Exception) -> StructuredPayload:
    """Content that could not be read as a tree, with the reason the client shows."""

    return StructuredPayload(
        parsed=None,
        pretty_yaml="",
        node_count=0,
        max_depth=0,
        parse_error=f"{type(exc).__name__}: {exc}",
        truncated=False,
    )


def parse_structured_bytes(data: bytes, ext: str, *, serialize: bool = True) -> StructuredPayload:
    """Parse JSON/YAML bytes. The only parse entry point; bounds are the caller's.

    ``serialize=False`` leaves ``pretty_yaml`` empty: the canonical YAML is the Tree
    view's, and writing it is most of a large file's cost, so the record-list table
    source, which never draws it, asks for the parse alone (``load_structured_payload``).

    The caller reads through the bounded content reader, so the bytes that
    arrive here are already capped. The length check keeps that a fact rather
    than an assumption for a caller that read from somewhere else.
    """

    if len(data) > STRUCTURED_PARSE_MAX_BYTES:
        return truncated_payload()
    try:
        parsed = _parse_text(decode_text(data), ext)
    except Exception as exc:
        return error_payload(exc)
    return _payload_from_parsed(parsed, label="bytes", source_bytes=len(data), serialize=serialize)
