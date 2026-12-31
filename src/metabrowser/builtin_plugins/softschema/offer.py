"""Bounded, zero-interference discovery for SoftSchema collections and artifacts.

This module runs on every folder and text-file view check, so it must stay strictly
bounded and NEVER import ``softschema``, ``jsonschema``, or ``ruamel.yaml``.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any, Final

import yaml

from metabrowser.ignore_filter import IgnoreFilter, IgnoreMode, make_ignore_filter

# Two-tier bounded directory sampling for `offers_collection()` and pinned `_scope()`.
# Measured over 30 warm-filesystem reads (Python 3.14, arm64 macOS, 2026-12-30) on
# synthetic fixtures (with zero `softschema`/`jsonschema`/`ruamel` imports):
#   - ordinary folder (40 plain Markdown files + 5 subdirs): median 1.00 ms
#   - sharded folder (120 entity subdirs x 12 records each): median 0.72 ms
#   - empty folder: median 0.10 ms
# Capping direct entries, sampled child dirs, per-dir entries, depth, and total file
# reads guarantees sub-millisecond offers while still discovering sharded collections
# whose subdirectories outnumber the direct-entry cap.
OFFER_DIRECT_ENTRY_LIMIT: Final = 64
OFFER_CHILD_DIR_SAMPLE: Final = 8
OFFER_PER_DIR_ENTRY_LIMIT: Final = 16
OFFER_MAX_DEPTH: Final = 2
OFFER_TOTAL_READ_LIMIT: Final = 24

SNIFF_BYTES: Final = 4096
# Cap on sampled records used to resolve a folder's collection root.
POINTER_SAMPLE_LIMIT: Final = 6
POINTER_BYTES: Final = 64 * 1024

_DATA_SUFFIXES: Final = (".md", ".json", ".yaml", ".yml")
_SCHEMA_SUFFIXES: Final = (".schema.yaml", ".schema.yml", ".schema.json")
_SCHEMA_FOLDERS: Final = ("_schemas", "schemas")
# Noise and schema directories skipped when sampling child directories during offer.
OFFER_SKIP_DIRS: Final = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        "venv",
        "_schemas",
        "schemas",
    }
)
# Always-noise directories skipped inside explicitly opened gitignored subtrees too.
_SCOPED_NOISE_DIRS: Final = frozenset({"__pycache__", "node_modules", ".git", ".venv"})
# Dot-directories that are never SoftSchema schema roots (used to avoid pre-scanning
# records for hidden schema pointers when only standard tool directories are present).
IGNORED_DOT_DIRS: Final = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        ".vscode",
        ".idea",
        ".github",
        ".gitlab",
        ".astro",
        ".next",
        ".nuxt",
        ".cache",
        ".turbo",
    }
)

_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_JSON_SPACE: Final = frozenset(b" \t\r\n")
_HIDDEN_SEGMENT_RE: Final = re.compile(rb'(?:^|[/"\'\s])\.(?!\.)[^/\s"\']+')


def is_schema_filename(name: str) -> bool:
    """True when *name* is a compiled schema filename (``*.schema.{yaml,yml,json}``)."""
    lower = name.lower()
    return any(lower.endswith(suffix) and lower != suffix for suffix in _SCHEMA_SUFFIXES)


def is_data_filename(name: str) -> bool:
    """True when *name* can hold a SoftSchema artifact record (never a schema file)."""
    lower = name.lower()
    if any(lower.endswith(suffix) and lower != suffix for suffix in _SCHEMA_SUFFIXES):
        return False
    return any(lower.endswith(suffix) and lower != suffix for suffix in _DATA_SUFFIXES)


def _schema_folder(folder: Path) -> bool:
    return any(
        candidate.is_dir() and not candidate.is_symlink()
        for candidate in (folder / name for name in _SCHEMA_FOLDERS)
    )


def _read(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        return stream.read(limit).removeprefix(b"\xef\xbb\xbf")


def _sniff(path: Path) -> bool:
    try:
        prefix = _read(path, SNIFF_BYTES)
    except OSError:
        return False
    return has_schema_marker(path.suffix, prefix)


def _is_top_level_yaml_key(line: bytes, key: bytes) -> bool:
    """True when *line* defines a zero-indent YAML mapping key equal to *key*."""
    if not line or line[0] in (0x20, 0x09):
        return False
    if line.startswith(key):
        rest = line[len(key) :].lstrip(b" \t")
        if not rest.startswith(b":"):
            return False
        after = rest[1:]
        return not after or after[0] in (0x20, 0x09, 0x0D)
    for quote in (b'"', b"'"):
        quoted = quote + key + quote
        if line.startswith(quoted):
            rest = line[len(quoted) :].lstrip(b" \t")
            return rest.startswith(b":")
    return False


def _skip_json_string(data: bytes, start: int) -> int:
    """Return index of the closing quote starting after an opening ``"``, or ``len(data)``."""
    n = len(data)
    i = start
    while i < n:
        byte = data[i]
        if byte == 0x5C:  # backslash escape
            i += 2
            continue
        if byte == 0x22:  # closing double quote
            return i
        i += 1
    return n


def _json_top_level_keys(
    prefix: bytes, targets: frozenset[bytes], *, stop_on_any: bool = False
) -> set[bytes]:
    """Scan *prefix* for root-object (depth-1) JSON keys present in *targets*."""
    data = prefix.removeprefix(b"\xef\xbb\xbf")
    n = len(data)
    i = 0
    while i < n and data[i] in _JSON_SPACE:
        i += 1
    if i >= n or data[i] != 0x7B:  # '{'
        return set()
    i += 1
    depth = 1
    expect_key = True
    found: set[bytes] = set()
    while i < n:
        if depth == 1:
            while i < n and data[i] in _JSON_SPACE:
                i += 1
            if i >= n:
                break
            byte = data[i]
            if byte == 0x7D:  # '}'
                break
            if expect_key:
                if byte != 0x22:  # '"'
                    break
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    break
                raw_key = data[i + 1 : end]
                key_bytes = raw_key
                if b"\\" in raw_key and len(raw_key) <= 256:
                    try:
                        decoded = json.loads(data[i : end + 1].decode("utf-8"))
                        if isinstance(decoded, str):
                            key_bytes = decoded.encode("utf-8")
                    except (UnicodeDecodeError, ValueError):
                        pass
                i = end + 1
                while i < n and data[i] in _JSON_SPACE:
                    i += 1
                if i >= n or data[i] != 0x3A:  # ':'
                    break
                i += 1
                if key_bytes in targets:
                    found.add(key_bytes)
                    if stop_on_any or len(found) == len(targets):
                        return found
                expect_key = False
                continue
            if byte == 0x22:
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    break
                i = end + 1
            elif byte in (0x7B, 0x5B):  # '{' or '['
                depth += 1
                i += 1
            elif byte == 0x2C:  # ','
                expect_key = True
                i += 1
            else:
                i += 1
        else:
            byte = data[i]
            if byte == 0x22:
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    break
                i = end + 1
            elif byte in (0x7B, 0x5B):
                depth += 1
                i += 1
            elif byte in (0x7D, 0x5D):  # '}' or ']'
                depth -= 1
                i += 1
            else:
                i += 1
    return found


def _yaml_top_level_keys(prefix: bytes, targets: frozenset[bytes]) -> set[bytes]:
    """Scan zero-indent YAML lines in *prefix* for any keys in *targets*."""
    data = prefix.removeprefix(b"\xef\xbb\xbf")
    found: set[bytes] = set()
    first_content = True
    for line in data.splitlines():
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith(b"#")
            or stripped == b"---"
            or stripped.startswith(b"%")
        ):
            continue
        if stripped == b"...":
            break
        if first_content:
            first_content = False
            if line[0] in (0x2D, 0x5B):  # '-' or '[': top-level sequence, not a mapping
                return set()
        for target in targets:
            if _is_top_level_yaml_key(line, target):
                found.add(target)
                if len(found) == len(targets):
                    return found
    return found


def has_schema_marker(suffix: str, prefix: bytes) -> bool:
    """True when *prefix* has a strict top-level ``softschema`` mapping key."""
    ext = suffix.lower()
    data = prefix.removeprefix(b"\xef\xbb\xbf")
    if ext == ".md":
        parts = data.splitlines()
        if not parts or parts[0].strip() != b"---":
            return False
        for line in parts[1:]:
            if line.strip() in (b"---", b"..."):
                return False
            if _is_top_level_yaml_key(line, b"softschema"):
                return True
        return False
    if ext in (".yaml", ".yml"):
        return bool(_yaml_top_level_keys(data, frozenset({b"softschema"})))
    if ext == ".json":
        return bool(_json_top_level_keys(data, frozenset({b"softschema"}), stop_on_any=True))
    return False


def offers_record_file(prefix: bytes, ext: str) -> bool:
    """File-view offer predicate for standalone SoftSchema record files."""
    lower = ext.lower()
    if lower not in _DATA_SUFFIXES:
        return False
    return has_schema_marker(lower, prefix)


_SCHEMA_KEYS: Final = frozenset({b"$schema", b"x-softschema", b"properties", b"$defs"})


def offers_schema_file(prefix: bytes, ext: str) -> bool:
    """File-view offer predicate for JSON Schema / SoftSchema schema definitions."""
    lower = ext.lower()
    if lower not in (".yaml", ".yml", ".json"):
        return False
    if has_schema_marker(lower, prefix):
        return False
    if lower == ".json":
        keys = _json_top_level_keys(prefix, _SCHEMA_KEYS)
    else:
        keys = _yaml_top_level_keys(prefix, _SCHEMA_KEYS)
    return b"x-softschema" in keys or (
        b"$schema" in keys
        and (b"properties" in keys or b"$defs" in keys or b"json-schema.org" in prefix[:1024])
    )


def pointer_has_hidden_segment(ref: str) -> bool:
    """True when a relative schema pointer traverses a dot-prefixed path segment."""
    return any(part.startswith(".") and part not in (".", "..") for part in ref.split("/"))


def prefix_may_have_hidden_schema_pointer(prefix: bytes) -> bool:
    """Cheap prefilter before parsing YAML/JSON to find hidden schema pointers."""
    if b"softschema" not in prefix or b"schema" not in prefix:
        return False
    return _HIDDEN_SEGMENT_RE.search(prefix) is not None


def make_collection_ignore_filter(scope: Path, served_root: Path) -> tuple[IgnoreFilter, str]:
    """Build one unified scope-relative ignore filter for discovery and scanning.

    Every path passed to the returned filter is relative to *scope*. When *scope* (or an
    ancestor between *served_root* and *scope*) is already ignored by *served_root*'s
    default ``.gitignore`` rules (for instance, when the user explicitly opens a gitignored
    output subtree), the ignore filter is re-anchored at *scope* with
    ``ignore_id == "scoped-default"`` so nested ``.gitignore`` rules and noise directories
    still apply while the explicitly opened subtree's own records and schemas are not
    silently dropped.
    """
    resolved_scope = scope.resolve()
    resolved_root = served_root.resolve()
    root_filter = make_ignore_filter(resolved_root, IgnoreMode.default)
    if resolved_scope == resolved_root or not resolved_scope.is_relative_to(resolved_root):

        def _root_relative(path: str | Path, *, is_dir: bool = False) -> bool:
            if any(part in _SCOPED_NOISE_DIRS for part in Path(path).parts):
                return True
            return root_filter(path, is_dir=is_dir)

        return _root_relative, "default"

    scope_rel = resolved_scope.relative_to(resolved_root)
    if root_filter(scope_rel, is_dir=True):
        scoped_filter = make_ignore_filter(resolved_scope, IgnoreMode.default)

        def _scoped_relative(path: str | Path, *, is_dir: bool = False) -> bool:
            if any(part in _SCOPED_NOISE_DIRS for part in Path(path).parts):
                return True
            return scoped_filter(path, is_dir=is_dir)

        return _scoped_relative, "scoped-default"

    def _prefixed(path: str | Path, *, is_dir: bool = False) -> bool:
        if any(part in _SCOPED_NOISE_DIRS for part in Path(path).parts):
            return True
        return root_filter(scope_rel / path, is_dir=is_dir)

    return _prefixed, "default"


def _samples(folder: Path, ignore: IgnoreFilter | None = None) -> Iterator[Path]:
    """Two-tier bounded probe for SoftSchema records under *folder*."""
    reads_left = OFFER_TOTAL_READ_LIMIT
    child_dirs: list[tuple[Path, str, int]] = []
    # Tier 1: direct entries of `folder` (depth 0).
    try:
        with os.scandir(folder) as entries:
            scanned = 0
            for entry in entries:
                if scanned >= OFFER_DIRECT_ENTRY_LIMIT:
                    break
                scanned += 1
                name = entry.name
                if name.startswith(".") or entry.is_symlink():
                    continue
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if ignore is not None and ignore(name, is_dir=is_dir):
                    continue
                if is_dir:
                    if name not in OFFER_SKIP_DIRS and len(child_dirs) < OFFER_CHILD_DIR_SAMPLE:
                        child_dirs.append((Path(entry.path), name, 1))
                elif is_data_filename(name) and entry.is_file(follow_symlinks=False):
                    if reads_left <= 0:
                        return
                    reads_left -= 1
                    candidate = Path(entry.path)
                    if _sniff(candidate):
                        yield candidate
    except OSError:
        return

    # Tier 2: bounded breadth-first sample into child directories up to OFFER_MAX_DEPTH.
    queue = list(child_dirs)
    queued_at_depth2 = 0
    while queue and reads_left > 0:
        dir_path, rel_prefix, depth = queue.pop(0)
        try:
            with os.scandir(dir_path) as entries:
                scanned = 0
                for entry in entries:
                    if scanned >= OFFER_PER_DIR_ENTRY_LIMIT:
                        break
                    scanned += 1
                    name = entry.name
                    if name.startswith(".") or entry.is_symlink():
                        continue
                    rel_path = f"{rel_prefix}/{name}"
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if ignore is not None and ignore(rel_path, is_dir=is_dir):
                        continue
                    if is_dir:
                        if (
                            depth < OFFER_MAX_DEPTH
                            and name not in OFFER_SKIP_DIRS
                            and queued_at_depth2 < OFFER_CHILD_DIR_SAMPLE
                        ):
                            queue.append((Path(entry.path), rel_path, depth + 1))
                            queued_at_depth2 += 1
                    elif is_data_filename(name) and entry.is_file(follow_symlinks=False):
                        if reads_left <= 0:
                            return
                        reads_left -= 1
                        candidate = Path(entry.path)
                        if _sniff(candidate):
                            yield candidate
        except OSError:
            continue


def offers_collection(folder: Path, served_root: Path | None = None) -> bool:
    """Offer the shared table only where actual SoftSchema records exist under *folder*."""
    from .indexer import has_collection

    if has_collection(folder):
        return True
    root = served_root if served_root is not None else folder
    ignore, _ = make_collection_ignore_filter(folder, root)
    return next(_samples(folder, ignore=ignore), None) is not None


def _extract_frontmatter_text(text: str) -> str | None:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return None
    body: list[str] = []
    for line in lines[1:]:
        if line.strip() in ("---", "..."):
            return "".join(body)
        body.append(line)
    return None


def relative_schema_pointer(name: str, content: bytes) -> str | None:
    """Extract a safe relative ``softschema.schema`` pointer without importing ``softschema``."""
    if len(content) > POINTER_BYTES:
        return None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    lower = name.lower()
    document: Any
    try:
        if lower.endswith(".json"):
            document = json.loads(text)
        elif lower.endswith(".md"):
            fm = _extract_frontmatter_text(text)
            if fm is None:
                return None
            document = yaml.load(fm, Loader=_YAML_LOADER)
        elif lower.endswith((".yaml", ".yml")):
            document = yaml.load(text, Loader=_YAML_LOADER)
        else:
            return None
    except (ValueError, yaml.YAMLError):
        return None
    if not isinstance(document, dict):
        return None
    metadata = document.get("softschema")
    if not isinstance(metadata, dict):
        return None
    ref = metadata.get("schema")
    if (
        not isinstance(ref, str)
        or not ref
        or ref.startswith("/")
        or PureWindowsPath(ref).drive
        or "\x00" in ref
        or "\\" in ref
    ):
        return None
    return ref


def _schema_pointer(path: Path, served_root: Path) -> Path | None:
    try:
        content = _read(path, POINTER_BYTES + 1)
        ref = relative_schema_pointer(path.name, content)
        if ref is None:
            return None
        target = Path(os.path.normpath(path.parent / ref))
        resolved_root = served_root.resolve()
        if (
            target.is_relative_to(resolved_root)
            and target.resolve(strict=True) == target
            and target.is_file()
        ):
            return target
    except (OSError, ValueError):
        return None
    return None


def collection_root(folder: Path, served_root: Path) -> Path:
    """Find the served ancestor that contains the folder and its sampled schemas."""
    return _sample_root(folder.resolve(), served_root.resolve(), int(time.monotonic() // 3))


@lru_cache(maxsize=128)
def _sample_root(folder: Path, served_root: Path, _refresh_window: int) -> Path:
    from itertools import islice

    folder_ignore, _ = make_collection_ignore_filter(folder, served_root)
    sampled = list(islice(_samples(folder, ignore=folder_ignore), POINTER_SAMPLE_LIMIT))
    if not sampled:
        return folder

    schemas: list[Path] = []
    for entry in sampled:
        target = _schema_pointer(entry, served_root)
        if target is None:
            continue
        candidate_root = Path(os.path.commonpath([folder, target.parent]))
        if not candidate_root.is_relative_to(served_root):
            continue
        # Explicit hidden schema pointers (e.g. `.state/schemas/foo.schema.yaml`) are
        # allowed when verified in-root and non-symlink, without opening general dot walks.
        rel_target = target.relative_to(candidate_root)
        if pointer_has_hidden_segment(rel_target.as_posix()):
            schemas.append(target.parent)
            continue
        candidate_ignore, _ = make_collection_ignore_filter(candidate_root, served_root)
        if not candidate_ignore(rel_target):
            schemas.append(target.parent)
    if schemas:
        return Path(os.path.commonpath([folder, *schemas]))

    # Use `_schema_folder()` ONLY as an ancestor hint AFTER real records were sampled.
    for candidate in (folder, *folder.parents):
        if not candidate.is_relative_to(served_root):
            break
        if _schema_folder(candidate):
            candidate_ignore, _ = make_collection_ignore_filter(candidate, served_root)
            if not candidate_ignore(folder.relative_to(candidate), is_dir=True):
                return candidate
    return folder
