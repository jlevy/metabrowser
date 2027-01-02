"""Manifest-driven file-kind classifier.

At server startup, the discovery layer collects every loaded plugin's
``[[kind]]`` rules. ``build_classifier`` compiles them into a single
function that takes a ``FileContext`` and returns the winning kind id
(or None if nothing matched).

Rule evaluation order:

1. Higher ``priority`` wins. Built-in kinds use 0; domain plugins should
   use 100+.
2. Within the same priority, rules are evaluated in the order they were
   discovered (built-in plugins first, then entry-point plugins, then
   local plugins). Stable.

The ``FileContext`` is a thin wrapper around the file's path, extension,
adapter sniff (for JSONL), and a lazily-loaded YAML frontmatter dict.
The wrapper is shared with the imperative fallback detector chain in
``file_kinds.py``.
Declarative manifest rules are the supported plugin classification surface.
``classify_identity`` is the Git-blob subset: extension, basename, sniffed
adapter, and optional JSON/YAML/frontmatter mappings parsed from blob bytes.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import pathspec

from metabrowser.file_kinds import FileContext
from metabrowser.frontmatter_yaml import (
    FRONTMATTER_MAX_BYTES,
    BoundedYamlError,
    FrontmatterError,
    load_bounded_yaml,
    load_frontmatter_yaml,
    unclosed_frontmatter_error,
)
from metabrowser.gz_io import ArtifactPath
from metabrowser.paths_safe import _relativize
from metabrowser.plugin_loader.manifest import KindMatch, KindRule

LOG = logging.getLogger(__name__)


KindClassifier = Callable[[FileContext], "str | None"]


# Caps for content-based classification. These predicates run while inventory
# entries are being classified, so they must never turn a large artifact into
# an unbounded parse. JSON matching accepts only complete documents within its
# cap; YAML matching intentionally parses a small prefix.
_JSON_CLASSIFICATION_MAX_BYTES = 256 * 1024

# Cap for the bounded YAML prefix read used by `yaml_has_key` matching.
# 16 KiB comfortably covers any reasonable schema-versioned header (`spec:
# Foo/0.1`-style fields land in the first dozen lines) while keeping the
# classifier's per-file cost negligible even on multi-MB YAML files.
_YAML_PREFIX_BYTES = 16 * 1024

# The prefix's budget written out without its aliases, at the same ratio to its bytes as
# `FRONTMATTER_MAX_EXPANDED_SIZE` has to `FRONTMATTER_MAX_BYTES` (`frontmatter_yaml.py`,
# which records why four times refuses no alias-free YAML), so merge keys and aliases in
# a `.yaml` file cannot turn this prefix into an unbounded build.
_YAML_PREFIX_MAX_EXPANDED_SIZE = 4 * _YAML_PREFIX_BYTES

# The most bytes any content predicate reads: one past it gives every predicate the
# answer the whole file would. A Git blob's predicates read a prefix of this length.
CONTENT_PREDICATE_MAX_BYTES = max(
    _JSON_CLASSIFICATION_MAX_BYTES, _YAML_PREFIX_BYTES, FRONTMATTER_MAX_BYTES
)


def _json_top_level(
    path: Path, byte_limit: int = _JSON_CLASSIFICATION_MAX_BYTES
) -> dict[str, Any] | None:
    """Return a small JSON document's top-level mapping.

    Content predicates are classification hints, not a reason to parse an
    arbitrarily large artifact. Read one byte beyond the declared cap so an
    oversized document is rejected even when its matching key appears near the
    beginning. ``ArtifactPath`` applies the same bound while decompressing.
    """
    try:
        with ArtifactPath(path).open_binary(max_output_bytes=byte_limit + 1) as source:
            payload = source.read(byte_limit + 1)
    except OSError:
        return None
    return json_mapping_from_bytes(payload, byte_limit)


def json_mapping_from_bytes(
    data: bytes, byte_limit: int = _JSON_CLASSIFICATION_MAX_BYTES
) -> dict[str, Any] | None:
    """Return a small JSON document's top-level mapping from bytes."""

    if len(data) > byte_limit:
        return None
    try:
        parsed = json.loads(data)
    except (UnicodeError, json.JSONDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def yaml_mapping_from_bytes(
    data: bytes, byte_limit: int = _YAML_PREFIX_BYTES
) -> dict[str, Any] | None:
    """Parse a bounded YAML prefix and return its top-level mapping.

    The prefix goes through the bounded loader front matter uses
    (:func:`metabrowser.frontmatter_yaml.load_bounded_yaml`), so its keys are the same
    text: a YAML ``1:`` key matches ``"1"``. A key that appears twice keeps its last
    value, as most YAML tools do: a classification hint has no reason to refuse it.
    Returns None for a prefix that is not UTF-8 (one that ends inside a character
    included), does not parse, is refused by the loader, or is not a mapping.
    """

    try:
        text = data[:byte_limit].decode("utf-8")
    except UnicodeDecodeError:
        return None
    try:
        parsed = load_bounded_yaml(
            text, max_expanded_size=_YAML_PREFIX_MAX_EXPANDED_SIZE, keep_last_duplicate=True
        )
    except BoundedYamlError:
        return None
    return cast("dict[str, Any]", parsed) if isinstance(parsed, dict) else None


def parse_frontmatter_bytes(
    data: bytes, byte_limit: int = FRONTMATTER_MAX_BYTES
) -> tuple[dict[str, Any] | None, str | None]:
    """Parse YAML frontmatter from Markdown bytes.

    Returns ``(mapping, None)`` on success, ``(None, None)`` if the opening
    fence is absent, and ``(None, reason)`` when the fence is present but
    unparsable or refused by :func:`metabrowser.frontmatter_yaml.load_frontmatter_yaml`.
    Classification still treats a parse failure as no mapping. *data* longer than
    *byte_limit* is a prefix of something longer, so a fence it does not close is
    reported as not closed within the limit.
    """

    from frontmatter_format import FmStyle

    text = data[:byte_limit].decode("utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip() != FmStyle.yaml.start:
        return None, None
    metadata_lines: list[str] = []
    for line in lines[1:]:
        if line.rstrip() == FmStyle.yaml.end:
            metadata_text = "".join(metadata_lines)
            if not metadata_text:
                return None, None
            try:
                parsed = load_frontmatter_yaml(metadata_text)
            except FrontmatterError as exc:
                return None, str(exc)
            if not isinstance(parsed, dict):
                return None, None
            return cast("dict[str, Any]", parsed), None
        metadata_lines.append(line)
    if len(data) > byte_limit:
        return None, str(unclosed_frontmatter_error(byte_limit))
    return None, f"Delimiter `{FmStyle.yaml.end}` for end of frontmatter not found"


def frontmatter_from_bytes(
    data: bytes, byte_limit: int = FRONTMATTER_MAX_BYTES
) -> dict[str, Any] | None:
    """Parse YAML frontmatter from Markdown bytes. None if absent or unparsable."""

    mapping, _error = parse_frontmatter_bytes(data, byte_limit)
    return mapping


def _yaml_top_level(path: Path, byte_limit: int = _YAML_PREFIX_BYTES) -> dict[str, Any] | None:
    """Parse the top of a YAML file and return its top-level mapping.

    Reads at most ``byte_limit`` bytes, then runs the bounded loader. If the
    prefix happens to truncate mid-document, the parse usually fails; we swallow
    the error and return None so the classifier falls through to lower-priority
    rules. Returns None when the file is unreadable, the parse fails, or the
    top-level value is not a mapping.
    """
    try:
        with ArtifactPath(path).open_binary(max_output_bytes=byte_limit) as f:
            prefix = f.read(byte_limit)
    except OSError:
        return None
    return yaml_mapping_from_bytes(prefix, byte_limit)


# Compiled pathspec cache, keyed by the raw glob string. The classifier
# rules are immutable post-load, so the cache lives for the process lifetime
# and never grows past the count of distinct `path_glob` values declared by
# loaded plugins.
class _PathMatcher(Protocol):
    """Version-neutral subset of the PathSpec API used by the classifier."""

    def match_file(self, file: str) -> bool:
        """Return whether *file* matches the compiled specification."""
        ...


_PATH_GLOB_CACHE: dict[str, _PathMatcher] = {}


def _path_spec(glob: str) -> _PathMatcher:
    spec = _PATH_GLOB_CACHE.get(glob)
    if spec is None:
        spec = pathspec.PathSpec.from_lines("gitignore", [glob])
        _PATH_GLOB_CACHE[glob] = spec
    return spec


def _match_path_glob(path: Path, glob: str) -> bool:
    """Match *path* against a gitignore-style glob. Uses the served-root-relative
    path when one is available; otherwise the absolute path."""
    rel = _relativize(str(path))
    candidate = rel if rel is not None else str(path)
    return _path_spec(glob).match_file(candidate)


def collect_folder_markers(rules: list[CompiledKindRule]) -> set[str]:
    """Return the set of `folder_marker` basenames declared by any loaded plugin.

    Used by the tree renderer to badge folders whose direct children include a
    known marker file. Stays in sync with the classifier: every marker spelled
    here is also a `basename`-equivalent classifier match.
    """
    markers: set[str] = set()
    for compiled in rules:
        m = compiled.rule.match.folder_marker
        if m is not None:
            markers.add(m)
    return markers


@dataclass(frozen=True, slots=True)
class CompiledKindRule:
    """A KindRule paired with a stable sort key for deterministic eval order."""

    rule: KindRule
    plugin_name: str
    discovery_index: int

    @property
    def sort_key(self) -> tuple[int, int]:
        # Descending priority (higher first); ascending discovery index.
        return (-self.rule.priority, self.discovery_index)


def _match_one(rule: KindMatch, ctx: FileContext) -> bool:
    """Evaluate a single declarative match predicate against a FileContext.

    A ``magic`` rule claims a file that would otherwise be ``binary`` through
    :func:`classify_magic`, whatever its name. Here, for a file that sniffs as text, it
    matches only with ``ext`` or ``exts``: a file with one of those extensions whose
    leading bytes hold the magic, so an ASCII PDF named ``.pdf`` is a PDF and a text file
    named ``.pdf`` is not.
    """
    if rule.magic is not None:
        # Guard extension matching BEFORE touching `ctx.head` so unrelated text
        # files (`.py`, `.md`, `.json`, etc.) never open or decompress a prefix
        # solely to fail an extension check.
        if rule.ext is None and rule.exts is None:
            return False
        if rule.ext is not None and ctx.ext != rule.ext:
            return False
        if rule.exts is not None and ctx.ext not in rule.exts:
            return False
        return text_magic_matches(rule, ctx.ext, ctx.head)
    artifact = ArtifactPath(ctx.path)
    logical_path = ctx.path.with_name(artifact.logical_name)
    if rule.ext is not None and ctx.ext != rule.ext:
        return False
    if rule.exts is not None and ctx.ext not in rule.exts:
        return False
    if rule.basename is not None and logical_path.name != rule.basename:
        return False
    # folder_marker is semantically identical to basename at file-classification
    # time; the difference is that it also feeds the tree-row badge
    # (see collect_folder_markers + tree.set_folder_markers).
    if rule.folder_marker is not None and logical_path.name != rule.folder_marker:
        return False
    if rule.path_glob is not None and not _match_path_glob(logical_path, rule.path_glob):
        return False
    if rule.adapter is not None and ctx.adapter != rule.adapter:
        return False
    if rule.frontmatter_has_key is not None:
        fm = ctx.frontmatter
        if fm is None or rule.frontmatter_has_key not in fm:
            return False
    if rule.frontmatter_schema_prefix is not None:
        fm = ctx.frontmatter
        if fm is None:
            return False
        schema = fm.get("schema")
        if not isinstance(schema, str) or not schema.startswith(rule.frontmatter_schema_prefix):
            return False
    if rule.json_has_key is not None or rule.json_value_prefix is not None:
        if ctx.ext != ".json":
            return False
        raw = ctx.json_top_level
        if not isinstance(raw, dict):
            return False
        if rule.json_has_key is not None and rule.json_has_key not in raw:
            return False
        if rule.json_value_prefix is not None:
            # Used in tandem with json_has_key: the value of that key must
            # be a string starting with the prefix. If json_has_key is None
            # but json_value_prefix is set, the manifest validator rejects
            # the rule, so we don't need to handle that case here.
            if rule.json_has_key is None:
                return False
            value = raw.get(rule.json_has_key)
            if not isinstance(value, str) or not value.startswith(rule.json_value_prefix):
                return False
    if rule.yaml_has_key is not None or rule.yaml_value_prefix is not None:
        if ctx.ext not in {".yaml", ".yml"}:
            return False
        parsed = ctx.yaml_top_level
        if parsed is None:
            return False
        if rule.yaml_has_key is not None and rule.yaml_has_key not in parsed:
            return False
        if rule.yaml_value_prefix is not None:
            # Manifest validator requires yaml_has_key when yaml_value_prefix
            # is set, so this branch is reachable only when both are set.
            if rule.yaml_has_key is None:
                return False
            value = parsed.get(rule.yaml_has_key)
            if not isinstance(value, str) or not value.startswith(rule.yaml_value_prefix):
                return False
    return True


_IDENTITY_ONLY_SKIP_FIELDS: tuple[str, ...] = ("path_glob",)


def text_magic_matches(rule: KindMatch, ext: str, prefix: bytes | None) -> bool:
    """Whether a ``magic`` rule claims a file that sniffs as text: it names the file's
    extension in ``ext`` or ``exts``, and *prefix*, the file's leading bytes, holds the
    magic. False for a rule with no extension, which claims only binary files, and for
    no prefix."""

    magic = rule.magic
    if magic is None or prefix is None:
        return False
    if rule.ext is None and rule.exts is None:
        return False
    if rule.ext is not None and ext != rule.ext:
        return False
    if rule.exts is not None and ext not in rule.exts:
        return False
    return magic.matches(prefix)


def classify_identity(
    rules: list[CompiledKindRule],
    *,
    ext: str,
    basename: str,
    adapter: str | None = None,
    json_top_level: dict[str, Any] | None = None,
    yaml_top_level: dict[str, Any] | None = None,
    frontmatter: dict[str, Any] | None = None,
    prefix: bytes | None = None,
) -> str | None:
    """Match plugin kinds from Git blob identity and optional parsed bytes.

    *prefix* is a text blob's leading bytes, for a ``magic`` rule that names its
    extension (:func:`text_magic_matches`); with none, magic rules are skipped.

    ``path_glob`` rules stay filesystem-only: a Git blob has no served-root
    path. JSON, YAML, and frontmatter predicates match only when the caller
    supplies the parsed mapping.
    """

    for compiled in sorted(rules, key=lambda item: item.sort_key):
        match = compiled.rule.match
        if match.magic is not None:
            if text_magic_matches(match, ext, prefix):
                return compiled.rule.id
            continue
        if any(getattr(match, field) is not None for field in _IDENTITY_ONLY_SKIP_FIELDS):
            continue
        if match.ext is not None and ext != match.ext:
            continue
        if match.exts is not None and ext not in match.exts:
            continue
        if match.basename is not None and basename != match.basename:
            continue
        if match.folder_marker is not None and basename != match.folder_marker:
            continue
        if match.adapter is not None and adapter != match.adapter:
            continue
        if match.frontmatter_has_key is not None and (
            frontmatter is None or match.frontmatter_has_key not in frontmatter
        ):
            continue
        if match.frontmatter_schema_prefix is not None:
            if frontmatter is None:
                continue
            schema = frontmatter.get("schema")
            if not isinstance(schema, str) or not schema.startswith(
                match.frontmatter_schema_prefix
            ):
                continue
        if match.json_has_key is not None or match.json_value_prefix is not None:
            if ext != ".json" or not isinstance(json_top_level, dict):
                continue
            if match.json_has_key is not None and match.json_has_key not in json_top_level:
                continue
            if match.json_value_prefix is not None:
                if match.json_has_key is None:
                    continue
                value = json_top_level.get(match.json_has_key)
                if not isinstance(value, str) or not value.startswith(match.json_value_prefix):
                    continue
        if match.yaml_has_key is not None or match.yaml_value_prefix is not None:
            if ext not in {".yaml", ".yml"} or yaml_top_level is None:
                continue
            if match.yaml_has_key is not None and match.yaml_has_key not in yaml_top_level:
                continue
            if match.yaml_value_prefix is not None:
                if match.yaml_has_key is None:
                    continue
                value = yaml_top_level.get(match.yaml_has_key)
                if not isinstance(value, str) or not value.startswith(match.yaml_value_prefix):
                    continue
        if (
            match.ext is None
            and match.exts is None
            and match.basename is None
            and match.folder_marker is None
            and match.adapter is None
            and match.frontmatter_has_key is None
            and match.frontmatter_schema_prefix is None
            and match.json_has_key is None
            and match.json_value_prefix is None
            and match.yaml_has_key is None
            and match.yaml_value_prefix is None
        ):
            continue
        return compiled.rule.id
    return None


def classify_magic(rules: list[CompiledKindRule], prefix: bytes) -> str | None:
    """The kind whose ``magic`` bytes *prefix* holds, or None.

    *prefix* is the leading logical bytes of a file that every other rule left
    to the ``binary`` fallback: the sniff prefix the caller already read
    (``SNIFF_PREFIX_BYTES``). Single-file compressed artifacts (such as
    ``report.pdf.zst`` or ``app.sqlite.zst``) pass their bounded decompressed
    logical prefix, while opaque container archives (``.tar.gz``) pass raw disk
    bytes and stay ``binary``. Every magic rule is checked whatever the file's
    name; its ``ext`` or ``exts`` decide only the tree's chevron. Higher
    priority wins, then discovery order.
    """

    for compiled in sorted(rules, key=lambda item: item.sort_key):
        magic = compiled.rule.match.magic
        if magic is not None and magic.matches(prefix):
            return compiled.rule.id
    return None


def build_classifier(rules: list[CompiledKindRule]) -> KindClassifier:
    """Build a single classifier function from a sorted list of compiled rules.

    Rules should already be sorted by ``sort_key``; the function returned
    here just walks them in order.
    """
    sorted_rules = sorted(rules, key=lambda r: r.sort_key)

    def classify(ctx: FileContext) -> str | None:
        for compiled in sorted_rules:
            if _match_one(compiled.rule.match, ctx):
                return compiled.rule.id
        return None

    return classify
