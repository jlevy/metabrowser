"""Bounded, zero-interference discovery for SoftSchema collections and artifacts.

This module runs on every folder and text-file view check, so it must stay strictly
bounded and NEVER import ``softschema``, ``jsonschema``, or ``ruamel.yaml``.
"""

from __future__ import annotations

import json
import os
import re
import stat
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Sequence
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any, Final

import yaml

from metabrowser.ignore_filter import ALLOWLIST_DIRS, HierarchicalGitIgnore, IgnoreFilter
from metabrowser.paths_safe import register_root_callback

# Two-tier bounded directory sampling for `offers_collection()` and pinned `_scope()`.
# Measured on real `.gitignore`-bearing repository folders (Python 3.14, arm64 macOS,
# 2026-12-31, with cached `HierarchicalGitIgnore` and extension/skip-dir filtering
# before `.gitignore` evaluation, zero `softschema`/`jsonschema`/`ruamel` imports):
#   - repo `src/metabrowser`: ~1.7–2.2 ms warm, ~9.4 ms cold (17 scandirs, 0 `.gitignore` re-opens)
#   - repo `tests`: < 1 ms warm
#   - ordinary folder (40 plain Markdown files + 5 subdirs): < 1 ms
#   - sharded folder (120 entity subdirs x 12 records each): < 1 ms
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
_POINTER_YAML_MAX_EVENTS: Final = 4096
_POINTER_YAML_MAX_DEPTH: Final = 64
_YAML_DESCRIBE_MAX_EVENTS: Final = 65_536
_YAML_DESCRIBE_MAX_DEPTH: Final = 64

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
# Directories that explicit schema pointers must NEVER enter (VCS, tool caches, noise).
DENIED_POINTER_DIRS: Final = IGNORED_DOT_DIRS | _SCOPED_NOISE_DIRS

_YAML_LOADER: Any = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_JSON_SPACE: Final = frozenset(b" \t\r\n")
_KEY_ESCAPE_MARKERS: Final = (b"\\u", b"\\x", b"\\U")
_YAML_KEY_ESCAPE_BYTES: Final = (b"\\u", b"\\x", b"\\U", b"\\\n", b"\\\r")
_YAML_KEY_ESCAPE_STRS: Final = ("\\u", "\\x", "\\U", "\\\n", "\\\r")
_HIDDEN_SEGMENT_RE: Final = re.compile(rb'(?:^|[/"\'\s])\.(?!\.)[^/\s"\']+')
_SCHEMA_KEYS: Final = frozenset({b"$schema", b"x-softschema", b"properties", b"$defs"})
_SCHEMA_AND_RECORD_KEYS: Final = _SCHEMA_KEYS | frozenset({b"softschema"})
_YAML_NON_STRING_PLAIN: Final = frozenset(
    {"", "null", "Null", "NULL", "~", "true", "True", "TRUE", "false", "False", "FALSE"}
)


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


def pointer_enters_denied_dir(parts: Sequence[str]) -> bool:
    """True when any path segment enters a denied VCS, tool-cache, or noise directory."""
    return any(part.lower() in DENIED_POINTER_DIRS for part in parts)


def is_valid_relative_posix_path(path: str) -> bool:
    """True when *path* is a normalized relative POSIX path without ``..``, ``\\``, or NUL."""
    if not path or "\x00" in path or "\\" in path or path.startswith("/") or path.endswith("/"):
        return False
    return not any(part in ("", ".", "..") for part in path.split("/"))


def is_valid_external_markdown_path(path: str) -> bool:
    """True when *path* is a normalized, non-hidden, non-denied relative ``.md`` path."""
    if not is_valid_relative_posix_path(path) or not path.lower().endswith(".md"):
        return False
    parts = path.split("/")
    if any(part.startswith(".") for part in parts):
        return False
    return not pointer_enters_denied_dir(parts)


def _schema_folder(folder: Path) -> bool:
    return any(
        candidate.is_dir() and not candidate.is_symlink()
        for candidate in (folder / name for name in _SCHEMA_FOLDERS)
    )


def _read(path: Path, limit: int) -> bytes | None:
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
    except BaseException:
        os.close(fd)
        raise
    with os.fdopen(fd, "rb") as stream:
        return stream.read(limit)


def _sniff(path: Path) -> bool:
    try:
        prefix = _read(path, SNIFF_BYTES)
    except OSError:
        return False
    if prefix is None:
        return False
    return has_schema_marker(path.suffix, prefix)


def _decode_double_quoted_key(raw: bytes) -> bytes | None:
    """Decode JSON/YAML double-quoted escape sequences in a short mapping key."""
    if len(raw) > 256:
        return None
    if b"\\" not in raw:
        return raw
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    out: list[str] = []
    i = 0
    n = len(text)
    simple = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }
    while i < n:
        ch = text[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            return None
        esc = text[i + 1]
        if esc in simple:
            out.append(simple[esc])
            i += 2
        elif esc == "x" and i + 4 <= n:
            try:
                out.append(chr(int(text[i + 2 : i + 4], 16)))
            except ValueError:
                return None
            i += 4
        elif esc == "u" and i + 6 <= n:
            try:
                code = int(text[i + 2 : i + 6], 16)
            except ValueError:
                return None
            if 0xD800 <= code <= 0xDFFF:
                return None
            out.append(chr(code))
            i += 6
        elif esc == "U" and i + 10 <= n:
            try:
                code = int(text[i + 2 : i + 10], 16)
            except ValueError:
                return None
            if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
                return None
            out.append(chr(code))
            i += 10
        else:
            return None
    return "".join(out).encode("utf-8")


def _has_key_escape(raw: bytes) -> bool:
    return any(marker in raw for marker in _KEY_ESCAPE_MARKERS)


def _match_explicit_yaml_key_candidate(
    candidate: bytes, key: bytes, *, conservative_escaped: bool = False
) -> bool:
    """True when *candidate* (after ``?`` or on the next indented line) names *key*."""
    trimmed = candidate.lstrip(b" \t")
    if not trimmed:
        return False
    if trimmed.startswith(b'"'):
        end = _skip_json_string(trimmed, 1)
        if end < len(trimmed):
            trailing = trimmed[end + 1 :].lstrip(b" \t")
            if trailing and not trailing.startswith(b"#"):
                return False
            raw_key = trimmed[1:end]
            decoded = _decode_double_quoted_key(raw_key) if b"\\" in raw_key else raw_key
            if decoded is not None:
                return decoded == key
            return conservative_escaped and _has_key_escape(raw_key)
        return conservative_escaped and _has_key_escape(trimmed[1:])
    if trimmed.startswith(b"'"):
        end = _skip_single_quoted_yaml(trimmed, 1)
        if end < len(trimmed):
            trailing = trimmed[end + 1 :].lstrip(b" \t")
            if trailing and not trailing.startswith(b"#"):
                return False
            return trimmed[1:end].replace(b"''", b"'") == key
        return False
    comment_at = len(trimmed)
    for sep in (b" #", b"\t#"):
        idx = trimmed.find(sep)
        if idx != -1 and idx < comment_at:
            comment_at = idx
    return trimmed[:comment_at].rstrip(b" \t") == key


def _is_top_level_yaml_key(line: bytes, key: bytes, *, conservative_escaped: bool = False) -> bool:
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
    if line.startswith(b'"') and b"\\" in line:
        end = _skip_json_string(line, 1)
        if end < len(line):
            rest = line[end + 1 :].lstrip(b" \t")
            if rest.startswith(b":"):
                raw_key = line[1:end]
                decoded = _decode_double_quoted_key(raw_key)
                if decoded is not None:
                    return decoded == key
                if conservative_escaped and _has_key_escape(raw_key):
                    return True
        elif conservative_escaped and _has_key_escape(line[1:]):
            return True
    if line.startswith((b"? ", b"?\t")):
        return _match_explicit_yaml_key_candidate(
            line[1:], key, conservative_escaped=conservative_escaped
        )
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


def _skip_single_quoted_yaml(data: bytes, start: int) -> int:
    """Return index of closing ``'`` starting after opening ``'``, handling ``''`` escapes."""
    n = len(data)
    i = start
    while i < n:
        if data[i] == 0x27:  # "'"
            if i + 1 < n and data[i + 1] == 0x27:
                i += 2
                continue
            return i
        i += 1
    return n


def _json_top_level_keys(
    prefix: bytes,
    targets: frozenset[bytes],
    *,
    stop_on_any: bool = False,
    conservative_escaped_softschema: bool = False,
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
                    if (
                        conservative_escaped_softschema
                        and b"softschema" in targets
                        and _has_key_escape(data[i + 1 :])
                    ):
                        found.add(b"softschema")
                    break
                raw_key = data[i + 1 : end]
                key_bytes: bytes | None = raw_key
                if b"\\" in raw_key:
                    key_bytes = _decode_double_quoted_key(raw_key)
                    if (
                        key_bytes is None
                        and conservative_escaped_softschema
                        and b"softschema" in targets
                        and _has_key_escape(raw_key)
                    ):
                        key_bytes = b"softschema"
                i = end + 1
                while i < n and data[i] in _JSON_SPACE:
                    i += 1
                if i >= n or data[i] != 0x3A:  # ':'
                    break
                i += 1
                if key_bytes is not None and key_bytes in targets:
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


def _skip_yaml_flow_ws_and_comments(data: bytes, i: int) -> int:
    """Advance *i* past YAML flow whitespace and ``#...`` line comments."""
    n = len(data)
    while i < n:
        if data[i] in _JSON_SPACE:
            i += 1
        elif data[i] == 0x23:  # '#' comment to end of line
            nl = data.find(b"\n", i)
            if nl < 0:
                return n
            i = nl + 1
        else:
            break
    return i


def _yaml_flow_top_level_keys(
    data: bytes,
    targets: frozenset[bytes],
    *,
    stop_on_any: bool = False,
    conservative_escaped_softschema: bool = False,
) -> set[bytes]:
    """Scan a root YAML flow mapping ``{...}`` for depth-1 keys in *targets*."""
    n = len(data)
    i = _skip_yaml_flow_ws_and_comments(data, 0)
    if i >= n or data[i] != 0x7B:  # '{'
        return set()
    i += 1
    depth = 1
    expect_key = True
    found: set[bytes] = set()
    while i < n:
        if depth == 1:
            i = _skip_yaml_flow_ws_and_comments(data, i)
            if i >= n:
                break
            byte = data[i]
            if byte == 0x7D:  # '}'
                break
            if expect_key:
                key_bytes: bytes | None = None
                if byte == 0x22:  # '"'
                    end = _skip_json_string(data, i + 1)
                    if end >= n:
                        if (
                            conservative_escaped_softschema
                            and b"softschema" in targets
                            and _has_key_escape(data[i + 1 :])
                        ):
                            found.add(b"softschema")
                        break
                    raw_key = data[i + 1 : end]
                    key_bytes = _decode_double_quoted_key(raw_key) if b"\\" in raw_key else raw_key
                    if (
                        key_bytes is None
                        and conservative_escaped_softschema
                        and b"softschema" in targets
                        and _has_key_escape(raw_key)
                    ):
                        key_bytes = b"softschema"
                    i = end + 1
                elif byte == 0x27:  # "'"
                    end = _skip_single_quoted_yaml(data, i + 1)
                    if end >= n:
                        break
                    key_bytes = data[i + 1 : end].replace(b"''", b"'")
                    i = end + 1
                elif byte in (0x7B, 0x5B, 0x2C, 0x3A, 0x5D):
                    break
                else:
                    start = i
                    while i < n and data[i] not in (0x3A, 0x2C, 0x7D, 0x7B, 0x5B, 0x5D, 0x0A, 0x0D):
                        if data[i] == 0x23 and i > start and data[i - 1] in (0x20, 0x09):
                            break
                        i += 1
                    key_bytes = data[start:i].strip()
                i = _skip_yaml_flow_ws_and_comments(data, i)
                if i >= n or data[i] != 0x3A:  # ':'
                    break
                i += 1
                if key_bytes is not None and key_bytes in targets:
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
            elif byte == 0x27:
                end = _skip_single_quoted_yaml(data, i + 1)
                if end >= n:
                    break
                i = end + 1
            elif byte == 0x23 and (i == 0 or data[i - 1] in _JSON_SPACE):
                nl = data.find(b"\n", i)
                if nl < 0:
                    break
                i = nl + 1
            elif byte in (0x7B, 0x5B):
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
            elif byte == 0x27:
                end = _skip_single_quoted_yaml(data, i + 1)
                if end >= n:
                    break
                i = end + 1
            elif byte == 0x23 and (i == 0 or data[i - 1] in _JSON_SPACE):
                nl = data.find(b"\n", i)
                if nl < 0:
                    break
                i = nl + 1
            elif byte in (0x7B, 0x5B):
                depth += 1
                i += 1
            elif byte in (0x7D, 0x5D):
                depth -= 1
                i += 1
            else:
                i += 1
    return found


def _yaml_top_level_keys(
    prefix: bytes,
    targets: frozenset[bytes],
    *,
    conservative_escaped_softschema: bool = False,
) -> set[bytes]:
    """Scan zero-indent YAML lines in *prefix* for any keys in *targets*."""
    data = prefix.removeprefix(b"\xef\xbb\xbf")
    found: set[bytes] = set()
    first_content = True
    expect_explicit_key = False
    offset = 0
    for raw_line in data.splitlines(keepends=True):
        line = raw_line.rstrip(b"\r\n")
        stripped = line.strip()
        if not stripped or stripped.startswith(b"#") or stripped.startswith(b"%"):
            offset += len(raw_line)
            continue
        if line.startswith(b"---") and (len(line) == 3 or line[3] in (0x20, 0x09)):
            rest = line[3:].lstrip(b" \t")
            if not rest or rest.startswith(b"#"):
                offset += len(raw_line)
                continue
            if rest.startswith(b"{"):
                flow_start = offset + len(line) - len(rest)
                return _yaml_flow_top_level_keys(
                    data[flow_start:],
                    targets,
                    conservative_escaped_softschema=conservative_escaped_softschema,
                )
        if line.rstrip(b" \t") == b"...":
            break
        if expect_explicit_key:
            expect_explicit_key = False
            if line and line[0] in (0x20, 0x09):
                for target in targets:
                    if _match_explicit_yaml_key_candidate(
                        line,
                        target,
                        conservative_escaped=(
                            conservative_escaped_softschema and target == b"softschema"
                        ),
                    ):
                        found.add(target)
                        if len(found) == len(targets):
                            return found
                offset += len(raw_line)
                continue
        if line.startswith(b"?") and (len(line) == 1 or line[1] in (0x20, 0x09)):
            after_q = line[1:].lstrip(b" \t")
            if not after_q or after_q.startswith(b"#"):
                first_content = False
                expect_explicit_key = True
                offset += len(raw_line)
                continue
        if first_content:
            first_content = False
            if line[0] in (0x2D, 0x5B):  # '-' or '[': top-level sequence, not a mapping
                return set()
            if stripped.startswith(b"{"):
                return _yaml_flow_top_level_keys(
                    data[offset:],
                    targets,
                    conservative_escaped_softschema=conservative_escaped_softschema,
                )
        for target in targets:
            if _is_top_level_yaml_key(
                line,
                target,
                conservative_escaped=(conservative_escaped_softschema and target == b"softschema"),
            ):
                found.add(target)
                if len(found) == len(targets):
                    return found
        offset += len(raw_line)
    return found


def has_schema_marker(suffix: str, prefix: bytes) -> bool:
    """True when *prefix*'s leading ``SNIFF_BYTES`` has a top-level ``softschema`` mapping key."""
    ext = suffix.lower()
    head = prefix[:SNIFF_BYTES]
    data = head.removeprefix(b"\xef\xbb\xbf")
    if b"softschema" not in data and not _has_key_escape(data):
        return False
    if ext == ".md":
        nl = data.find(b"\n")
        if nl < 0 or data[:nl].rstrip(b"\r").rstrip(b" \t") != b"---":
            return False
        fm_lines: list[bytes] = []
        closed = False
        for raw_line in data[nl + 1 :].splitlines(keepends=True):
            if raw_line.rstrip(b"\r\n").rstrip(b" \t") in (b"---", b"..."):
                closed = True
                break
            fm_lines.append(raw_line)
        # Require a closing fence unless the snippet filled SNIFF_BYTES (long frontmatter).
        if not closed and len(prefix) < SNIFF_BYTES:
            return False
        return bool(
            _yaml_top_level_keys(
                b"".join(fm_lines),
                frozenset({b"softschema"}),
                conservative_escaped_softschema=True,
            )
        )
    if ext in (".yaml", ".yml"):
        return bool(
            _yaml_top_level_keys(
                data,
                frozenset({b"softschema"}),
                conservative_escaped_softschema=True,
            )
        )
    if ext == ".json":
        return bool(
            _json_top_level_keys(
                data,
                frozenset({b"softschema"}),
                stop_on_any=True,
                conservative_escaped_softschema=True,
            )
        )
    return False


def _reject_json_constant(_value: str) -> Any:
    raise ValueError("non-JSON constant")


def _zero_int(_value: str) -> int:
    return 0


def _zero_float(_value: str) -> float:
    return 0.0


def _is_softschema_fence_line(line: str) -> bool:
    """Exact match for ``softschema._portable.is_fence_line`` (column-0 ``---`` + ASCII blanks)."""
    if line.endswith("\r"):
        line = line[:-1]
    return line.rstrip(" \t") == "---"


def _split_softschema_frontmatter(text: str) -> tuple[bool, str | None]:
    """Exact match for ``softschema._portable.opens_frontmatter_fence`` + ``split_frontmatter``."""
    if not text:
        return False, None
    first_nl = text.find("\n")
    first_end = len(text) if first_nl == -1 else first_nl
    if not _is_softschema_fence_line(text[:first_end]):
        return False, None
    if first_nl == -1:
        return True, None
    meta_start = first_nl + 1
    cursor = meta_start
    while cursor < len(text):
        nl = text.find("\n", cursor)
        line_end = len(text) if nl == -1 else nl
        next_pos = len(text) if nl == -1 else nl + 1
        if _is_softschema_fence_line(text[cursor:line_end]):
            meta = text[meta_start:cursor]
            if not meta.strip(" \t\r\n"):
                return True, None
            return True, meta
        cursor = next_pos
    return True, None


def _has_yaml_key_escape_bytes(raw: bytes) -> bool:
    return any(marker in raw for marker in _YAML_KEY_ESCAPE_BYTES)


def _has_yaml_key_escape_str(text: str) -> bool:
    return any(marker in text for marker in _YAML_KEY_ESCAPE_STRS)


def may_be_record_bytes(suffix: str, raw: bytes) -> bool:
    """Sound full-file pre-filter against ``softschema._read_record`` (zero ``softschema`` import).

    Returns ``False`` only when *raw* is provably not a SoftSchema record so callers can
    safely persist it as ``files.kind = 'other'`` and exclude it from ``scan_collection_reader``.
    Invalid UTF-8 always returns ``True`` so ``file_unreadable`` is never suppressed.
    """
    ext = suffix.lower()
    if ext not in _DATA_SUFFIXES:
        return False
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return True

    if ext == ".json":
        if b"softschema" not in raw and not _has_yaml_key_escape_bytes(raw):
            return False
        stripped = text.lstrip(" \t\r\n")
        if stripped.startswith(("{", "[")):
            try:
                doc = json.loads(
                    text,
                    parse_int=_zero_int,
                    parse_float=_zero_float,
                    parse_constant=_reject_json_constant,
                )
            except (ValueError, RecursionError):
                return True
            return isinstance(doc, dict) and "softschema" in doc
        return True

    if ext in (".yaml", ".yml"):
        return b"softschema" in raw or _has_yaml_key_escape_bytes(raw)

    # ext == ".md": inspect frontmatter only when a complete non-empty `---` block exists,
    # and fall back to full text for unterminated fences or pure-YAML `.md` records.
    fenced, fm = _split_softschema_frontmatter(text)
    region = fm if (fenced and fm is not None) else text
    return "softschema" in region or _has_yaml_key_escape_str(region)


def _yaml_top_level_softschema_state(text: str) -> bool | None:
    """Stream *text* via PyYAML ``CSafeLoader`` to test for a depth-1 ``softschema`` key.

    Returns ``True`` on the first depth-1 mapping key decoding to ``"softschema"``
    (plain, quoted, ``\\u``/``\\x``/``\\U``, explicit ``?``, and line-continuation keys),
    ``False`` when the document has no such key or uses a construct unconditionally
    rejected by ``softschema`` (alias, anchor, explicit tag, ``<<`` merge key, non-mapping
    root, or depth > 64), and ``None`` on ``YAMLError`` or event-cap exhaustion.
    """
    stack: list[list[Any]] = []
    events = 0
    try:
        for event in yaml.parse(text, Loader=_YAML_LOADER):
            events += 1
            if events > _YAML_DESCRIBE_MAX_EVENTS:
                return None
            if isinstance(event, yaml.AliasEvent):
                return False
            if getattr(event, "anchor", None) is not None:
                return False
            if getattr(event, "tag", None) is not None:
                return False
            if isinstance(event, (yaml.StreamStartEvent, yaml.DocumentStartEvent)):
                continue
            if isinstance(event, (yaml.DocumentEndEvent, yaml.StreamEndEvent)):
                break

            if not stack:
                if not isinstance(event, yaml.MappingStartEvent):
                    return False
                stack.append(["map", True])
                continue

            top = stack[-1]
            if isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                popped = stack.pop()
                if not stack:
                    break
                parent = stack[-1]
                if parent[0] == "map":
                    parent[1] = popped[0] != "key_container"
                continue

            if top[0] in ("seq", "key_container"):
                if isinstance(event, yaml.MappingStartEvent):
                    if len(stack) >= _YAML_DESCRIBE_MAX_DEPTH:
                        return False
                    stack.append(["map", True])
                elif isinstance(event, yaml.SequenceStartEvent):
                    if len(stack) >= _YAML_DESCRIBE_MAX_DEPTH:
                        return False
                    stack.append(["seq"])
                continue

            if top[1]:
                if isinstance(event, yaml.ScalarEvent):
                    if event.value == "<<":
                        return False
                    if len(stack) == 1 and event.value == "softschema":
                        return True
                    top[1] = False
                elif isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                    if len(stack) >= _YAML_DESCRIBE_MAX_DEPTH:
                        return False
                    stack.append(["key_container"])
                continue

            if isinstance(event, yaml.MappingStartEvent):
                if len(stack) >= _YAML_DESCRIBE_MAX_DEPTH:
                    return False
                stack.append(["map", True])
            elif isinstance(event, yaml.SequenceStartEvent):
                if len(stack) >= _YAML_DESCRIBE_MAX_DEPTH:
                    return False
                stack.append(["seq"])
            elif isinstance(event, yaml.ScalarEvent):
                top[1] = True
    except (yaml.YAMLError, RecursionError, ValueError):
        return None
    return False


def _yaml_region_may_describe_record(
    region: str,
    region_bytes: bytes,
    *,
    pure_yaml_max_bytes: int | None,
    allow_repair: bool,
) -> bool:
    if pure_yaml_max_bytes is not None and len(region_bytes) > pure_yaml_max_bytes:
        return False
    if "softschema" not in region and not _has_yaml_key_escape_str(region):
        return False
    state = _yaml_top_level_softschema_state(region)
    if state is not None:
        return state
    if not allow_repair:
        return "softschema" in region
    if "softschema" in region:
        return True
    return bool(
        _yaml_top_level_keys(
            region_bytes,
            frozenset({b"softschema"}),
            conservative_escaped_softschema=True,
        )
    )


def may_describe_record_bytes(
    suffix: str,
    raw: bytes,
    *,
    pure_yaml_max_bytes: int | None = None,
) -> bool:
    """Bounded ``/describe`` pre-filter requiring a top-level ``softschema`` key.

    Unlike :func:`may_be_record_bytes` (which must admit unreadable/malformed files so
    collection indexing reports ``file_unreadable`` / ``unreadable``), single-record
    ``/describe`` returns 404 whenever ``record.metadata is None``. This helper rejects
    invalid UTF-8, non-SoftSchema YAML/Markdown files that merely contain escape
    sequences in values, and YAML payloads exceeding *pure_yaml_max_bytes* before
    ``softschema`` or pure-Python ``ruamel.yaml`` is invoked.
    """
    ext = suffix.lower()
    if ext not in _DATA_SUFFIXES:
        return False
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False

    if ext == ".json":
        if b"softschema" not in raw and not _has_yaml_key_escape_bytes(raw):
            return False
        stripped = text.lstrip(" \t\r\n")
        if stripped.startswith(("{", "[")):
            try:
                doc = json.loads(
                    text,
                    parse_int=_zero_int,
                    parse_float=_zero_float,
                    parse_constant=_reject_json_constant,
                )
            except (ValueError, RecursionError):
                pass
            else:
                return isinstance(doc, dict) and "softschema" in doc
        return _yaml_region_may_describe_record(
            text,
            raw,
            pure_yaml_max_bytes=pure_yaml_max_bytes,
            allow_repair=True,
        )

    if ext in (".yaml", ".yml"):
        return _yaml_region_may_describe_record(
            text,
            raw,
            pure_yaml_max_bytes=pure_yaml_max_bytes,
            allow_repair=True,
        )

    # ext == ".md": empty or unterminated frontmatter can never yield valid metadata on
    # `/describe`; otherwise bound only the YAML frontmatter region (keeping large
    # Markdown prose bodies up to `_RECORD_READ_MAX_BYTES`).
    fenced, fm = _split_softschema_frontmatter(text)
    if fenced:
        if fm is None:
            return False
        return _yaml_region_may_describe_record(
            fm,
            fm.encode("utf-8"),
            pure_yaml_max_bytes=pure_yaml_max_bytes,
            allow_repair=True,
        )
    return _yaml_region_may_describe_record(
        text,
        raw,
        pure_yaml_max_bytes=pure_yaml_max_bytes,
        allow_repair=False,
    )


def offers_record_file(prefix: bytes, ext: str) -> bool:
    """File-view offer predicate for standalone SoftSchema record files (pure <=4 KiB sniff)."""
    lower = ext.lower()
    if lower not in _DATA_SUFFIXES:
        return False
    return has_schema_marker(lower, prefix[:SNIFF_BYTES])


offers_record_file._inline_offer = True  # type: ignore[attr-defined]


def offers_schema_file(prefix: bytes, ext: str) -> bool:
    """File-view offer predicate for JSON Schema / SoftSchema schema definitions (pure <=4 KiB)."""
    lower = ext.lower()
    if lower not in (".yaml", ".yml", ".json"):
        return False
    head = prefix[:SNIFF_BYTES].removeprefix(b"\xef\xbb\xbf")
    if not any(key in head for key in _SCHEMA_KEYS):
        return False
    if lower == ".json":
        keys = _json_top_level_keys(head, _SCHEMA_AND_RECORD_KEYS)
    else:
        keys = _yaml_top_level_keys(head, _SCHEMA_AND_RECORD_KEYS)
    if b"softschema" in keys:
        return False
    return b"x-softschema" in keys or (
        b"$schema" in keys
        and (b"properties" in keys or b"$defs" in keys or b"json-schema.org" in head[:1024])
    )


offers_schema_file._inline_offer = True  # type: ignore[attr-defined]


def pointer_has_hidden_segment(ref: str) -> bool:
    """True when a relative schema pointer traverses a dot-prefixed path segment."""
    return any(part.startswith(".") and part not in (".", "..") for part in ref.split("/"))


def prefix_may_have_hidden_schema_pointer(prefix: bytes) -> bool:
    """Cheap prefilter before parsing YAML/JSON to find hidden schema pointers."""
    if b"softschema" not in prefix or b"schema" not in prefix:
        return False
    return _HIDDEN_SEGMENT_RE.search(prefix) is not None


# ── Cached stat-validated HierarchicalGitIgnore for fast folder discovery ───────

_IGNORE_CACHE_LOCK = threading.Lock()
_IGNORE_CACHE: OrderedDict[Path, HierarchicalGitIgnore] = OrderedDict()
_IGNORE_CACHE_LIMIT: Final = 16


def _cached_git_ignore(root: Path) -> HierarchicalGitIgnore:
    with _IGNORE_CACHE_LOCK:
        cached = _IGNORE_CACHE.get(root)
        if cached is not None:
            _IGNORE_CACHE.move_to_end(root)
    if cached is not None and cached.is_fresh():
        return cached
    fresh = HierarchicalGitIgnore(root)
    fresh.prime_root()
    with _IGNORE_CACHE_LOCK:
        _IGNORE_CACHE[root] = fresh
        _IGNORE_CACHE.move_to_end(root)
        if len(_IGNORE_CACHE) > _IGNORE_CACHE_LIMIT:
            _IGNORE_CACHE.popitem(last=False)
    return fresh


def _rel_str(path: str | Path) -> str:
    return path if isinstance(path, str) else path.as_posix()


def _make_default_filter(root: Path) -> IgnoreFilter:
    base = _cached_git_ignore(root)

    def _default(path: str | Path, *, is_dir: bool = False) -> bool:
        rel = _rel_str(path)
        parts = rel.split("/")
        if any(part in _SCOPED_NOISE_DIRS for part in parts):
            return True
        if any(part in ALLOWLIST_DIRS for part in parts):
            return False
        return base(rel, is_dir=is_dir)

    return _default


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
    root_filter = _make_default_filter(resolved_root)
    if resolved_scope == resolved_root or not resolved_scope.is_relative_to(resolved_root):
        return root_filter, "default"

    scope_rel = resolved_scope.relative_to(resolved_root).as_posix()
    if root_filter(scope_rel, is_dir=True):
        return _make_default_filter(resolved_scope), "scoped-default"

    prefix = f"{scope_rel}/"

    def _prefixed(path: str | Path, *, is_dir: bool = False) -> bool:
        rel = _rel_str(path)
        if any(part in _SCOPED_NOISE_DIRS for part in rel.split("/")):
            return True
        return root_filter(prefix + rel, is_dir=is_dir)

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
                if is_dir:
                    if name in OFFER_SKIP_DIRS or len(child_dirs) >= OFFER_CHILD_DIR_SAMPLE:
                        continue
                    if ignore is not None and ignore(name, is_dir=True):
                        continue
                    child_dirs.append((Path(entry.path), name, 1))
                elif is_data_filename(name):
                    if ignore is not None and ignore(name, is_dir=False):
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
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
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_dir:
                        if (
                            depth >= OFFER_MAX_DEPTH
                            or name in OFFER_SKIP_DIRS
                            or queued_at_depth2 >= OFFER_CHILD_DIR_SAMPLE
                        ):
                            continue
                        rel_path = f"{rel_prefix}/{name}"
                        if ignore is not None and ignore(rel_path, is_dir=True):
                            continue
                        queue.append((Path(entry.path), rel_path, depth + 1))
                        queued_at_depth2 += 1
                    elif is_data_filename(name):
                        rel_path = f"{rel_prefix}/{name}"
                        if ignore is not None and ignore(rel_path, is_dir=False):
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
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
    if not lines or lines[0].rstrip("\r\n").rstrip(" \t") != "---":
        return None
    body: list[str] = []
    for line in lines[1:]:
        if line.rstrip("\r\n").rstrip(" \t") in ("---", "..."):
            return "".join(body)
        body.append(line)
    return None


def _yaml_schema_pointer(text: str) -> str | None:
    """Extract ``softschema.schema`` via PyYAML's streaming event parser with strict bounds.

    Rejects aliases, anchors, and merge keys (``<<``) outright and stops immediately once
    ``softschema.schema`` is read, preventing YAML alias-DAG and merge-key DoS bombs
    without importing ``ruamel.yaml`` or ``softschema``.
    """
    # Frame types:
    # - ["map", expecting_key: bool, current_key: str | None, is_softschema_map: bool]
    # - ["seq"]
    # - ["key_container"]  (complex mapping key; popping advances parent to expecting value)
    stack: list[list[Any]] = []
    events = 0
    try:
        for event in yaml.parse(text, Loader=_YAML_LOADER):
            events += 1
            if events > _POINTER_YAML_MAX_EVENTS:
                return None
            if isinstance(event, yaml.AliasEvent):
                return None
            if getattr(event, "anchor", None) is not None:
                return None
            if isinstance(event, (yaml.StreamStartEvent, yaml.DocumentStartEvent)):
                continue
            if isinstance(event, (yaml.DocumentEndEvent, yaml.StreamEndEvent)):
                break

            if not stack:
                if not isinstance(event, yaml.MappingStartEvent):
                    return None
                stack.append(["map", True, None, False])
                continue

            top = stack[-1]
            if isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                popped = stack.pop()
                if popped[0] == "map" and popped[3]:
                    return None
                if not stack:
                    break
                parent = stack[-1]
                if parent[0] == "map":
                    if popped[0] == "key_container":
                        parent[1] = False
                        parent[2] = None
                    else:
                        parent[1] = True
                        parent[2] = None
                continue

            if top[0] in ("seq", "key_container"):
                if isinstance(event, yaml.MappingStartEvent):
                    if len(stack) >= _POINTER_YAML_MAX_DEPTH:
                        return None
                    stack.append(["map", True, None, False])
                elif isinstance(event, yaml.SequenceStartEvent):
                    if len(stack) >= _POINTER_YAML_MAX_DEPTH:
                        return None
                    stack.append(["seq"])
                continue

            # top[0] == "map"
            if top[1]:
                # Expecting mapping key.
                if isinstance(event, yaml.ScalarEvent):
                    if event.value == "<<" and event.style is None:
                        return None
                    top[2] = event.value
                    top[1] = False
                elif isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
                    if len(stack) >= _POINTER_YAML_MAX_DEPTH:
                        return None
                    stack.append(["key_container"])
                continue

            # Expecting mapping value for `top[2]`.
            if isinstance(event, yaml.MappingStartEvent):
                if len(stack) >= _POINTER_YAML_MAX_DEPTH:
                    return None
                is_ss = len(stack) == 1 and top[2] == "softschema"
                stack.append(["map", True, None, is_ss])
            elif isinstance(event, yaml.SequenceStartEvent):
                if len(stack) >= _POINTER_YAML_MAX_DEPTH:
                    return None
                stack.append(["seq"])
            elif isinstance(event, yaml.ScalarEvent):
                if top[3] and top[2] == "schema":
                    if event.tag is not None and event.tag != "tag:yaml.org,2002:str":
                        return None
                    if event.style is None and event.value in _YAML_NON_STRING_PLAIN:
                        return None
                    return str(event.value)
                top[1] = True
                top[2] = None
    except (yaml.YAMLError, RecursionError, ValueError):
        return None
    return None


def _valid_relative_pointer(ref: object) -> str | None:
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


def _json_schema_pointer(prefix: bytes) -> str | None:
    """Extract ``softschema.schema`` from the leading bytes of a JSON object without full parse."""
    data = prefix.removeprefix(b"\xef\xbb\xbf")
    n = len(data)
    i = 0
    while i < n and data[i] in _JSON_SPACE:
        i += 1
    if i >= n or data[i] != 0x7B:  # '{'
        return None
    i += 1
    depth = 1
    expect_key = True
    while i < n:
        if depth == 1:
            while i < n and data[i] in _JSON_SPACE:
                i += 1
            if i >= n or data[i] == 0x7D:
                return None
            if expect_key:
                if data[i] != 0x22:
                    return None
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    return None
                raw_key = data[i + 1 : end]
                key_bytes = _decode_double_quoted_key(raw_key) if b"\\" in raw_key else raw_key
                i = end + 1
                while i < n and data[i] in _JSON_SPACE:
                    i += 1
                if i >= n or data[i] != 0x3A:
                    return None
                i += 1
                if key_bytes == b"softschema":
                    while i < n and data[i] in _JSON_SPACE:
                        i += 1
                    if i >= n or data[i] != 0x7B:
                        return None
                    i += 1
                    sub_depth = 1
                    sub_expect_key = True
                    while i < n:
                        if sub_depth == 1:
                            while i < n and data[i] in _JSON_SPACE:
                                i += 1
                            if i >= n or data[i] == 0x7D:
                                return None
                            if sub_expect_key:
                                if data[i] != 0x22:
                                    return None
                                sub_end = _skip_json_string(data, i + 1)
                                if sub_end >= n:
                                    return None
                                raw_sub = data[i + 1 : sub_end]
                                sub_key = (
                                    _decode_double_quoted_key(raw_sub)
                                    if b"\\" in raw_sub
                                    else raw_sub
                                )
                                i = sub_end + 1
                                while i < n and data[i] in _JSON_SPACE:
                                    i += 1
                                if i >= n or data[i] != 0x3A:
                                    return None
                                i += 1
                                if sub_key == b"schema":
                                    while i < n and data[i] in _JSON_SPACE:
                                        i += 1
                                    if i >= n or data[i] != 0x22:
                                        return None
                                    val_end = _skip_json_string(data, i + 1)
                                    if val_end >= n:
                                        return None
                                    try:
                                        decoded = json.loads(data[i : val_end + 1].decode("utf-8"))
                                    except (UnicodeDecodeError, ValueError):
                                        return None
                                    return decoded if isinstance(decoded, str) else None
                                sub_expect_key = False
                                continue
                            byte = data[i]
                            if byte == 0x22:
                                sub_end = _skip_json_string(data, i + 1)
                                if sub_end >= n:
                                    return None
                                i = sub_end + 1
                            elif byte in (0x7B, 0x5B):
                                sub_depth += 1
                                i += 1
                            elif byte == 0x2C:
                                sub_expect_key = True
                                i += 1
                            else:
                                i += 1
                        else:
                            byte = data[i]
                            if byte == 0x22:
                                sub_end = _skip_json_string(data, i + 1)
                                if sub_end >= n:
                                    return None
                                i = sub_end + 1
                            elif byte in (0x7B, 0x5B):
                                sub_depth += 1
                                i += 1
                            elif byte in (0x7D, 0x5D):
                                sub_depth -= 1
                                i += 1
                            else:
                                i += 1
                    return None
                expect_key = False
                continue
            byte = data[i]
            if byte == 0x22:
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    return None
                i = end + 1
            elif byte in (0x7B, 0x5B):
                depth += 1
                i += 1
            elif byte == 0x2C:
                expect_key = True
                i += 1
            else:
                i += 1
        else:
            byte = data[i]
            if byte == 0x22:
                end = _skip_json_string(data, i + 1)
                if end >= n:
                    return None
                i = end + 1
            elif byte in (0x7B, 0x5B):
                depth += 1
                i += 1
            elif byte in (0x7D, 0x5D):
                depth -= 1
                i += 1
            else:
                i += 1
    return None


def _decode_utf8_prefix(content: bytes, limit: int) -> str | None:
    """Decode *content* strictly as UTF-8, trimming only a UTF-8 sequence split at *limit*."""
    if len(content) <= limit:
        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
    body = content[:limit].removeprefix(b"\xef\xbb\xbf")
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.reason == "unexpected end of data" and exc.end == len(body):
            try:
                return body[: exc.start].decode("utf-8")
            except UnicodeDecodeError:
                return None
        return None


def relative_schema_pointer(name: str, content: bytes) -> str | None:
    """Extract a safe relative ``softschema.schema`` pointer without importing ``softschema``."""
    lower = name.lower()
    if lower.endswith(".md"):
        # Allow `.md` records > 64 KiB: frontmatter sits at the top of the file within
        # `POINTER_BYTES` and must have a complete closing `---`/`...` fence.
        text = _decode_utf8_prefix(content, POINTER_BYTES)
        if text is None:
            return None
        fm = _extract_frontmatter_text(text)
        if fm is None:
            return None
        return _valid_relative_pointer(_yaml_schema_pointer(fm))

    if lower.endswith(".json"):
        if len(content) > POINTER_BYTES:
            return _valid_relative_pointer(_json_schema_pointer(content[:POINTER_BYTES]))
        try:
            text = content.decode("utf-8-sig")
            document = json.loads(text)
        except (UnicodeDecodeError, ValueError, RecursionError):
            return None
        if not isinstance(document, dict):
            return None
        metadata = document.get("softschema")
        if not isinstance(metadata, dict):
            return None
        return _valid_relative_pointer(metadata.get("schema"))

    if lower.endswith((".yaml", ".yml")):
        # Allow `.yaml`/`.yml` records > 64 KiB: `_yaml_schema_pointer` streams events and
        # returns immediately once the leading `softschema.schema` scalar is parsed.
        text = _decode_utf8_prefix(content, POINTER_BYTES)
        if text is None:
            return None
        return _valid_relative_pointer(_yaml_schema_pointer(text))

    return None


def _schema_pointer(path: Path, served_root: Path) -> Path | None:
    try:
        content = _read(path, POINTER_BYTES + 1)
        if content is None:
            return None
        ref = relative_schema_pointer(path.name, content)
        if ref is None or pointer_enters_denied_dir(ref.split("/")):
            return None
        target = Path(os.path.normpath(path.parent / ref))
        resolved_root = served_root.resolve()
        if (
            is_schema_filename(target.name)
            and target.is_relative_to(resolved_root)
            and not pointer_enters_denied_dir(target.relative_to(resolved_root).parts)
            and target.resolve(strict=True) == target
            and target.is_file()
        ):
            return target
    except (OSError, ValueError):
        return None
    return None


def collection_scope(folder: Path, served_root: Path) -> tuple[Path, str]:
    """Return ``(scan_root, scoped_subdir)`` for *folder*.

    Normally ``scoped_subdir == ""`` and ``scan_root`` is the collection root. When *folder*
    is inside a gitignored subtree whose sampled records reference a verified tracked ancestor
    schema inside *served_root*, ``scan_root`` is the common ancestor holding both *folder* and
    those schemas while ``scoped_subdir`` names *folder* relative to ``scan_root`` so scanning
    walks ONLY the opened subtree while still keeping every schema path normalized without ``..``.
    """
    return _sample_scope(folder.resolve(), served_root.resolve(), int(time.monotonic() // 3))


def collection_root(folder: Path, served_root: Path) -> Path:
    """Find the served ancestor that contains the folder and its sampled schemas."""
    scan_root, scoped_subdir = collection_scope(folder, served_root)
    return (scan_root / scoped_subdir) if scoped_subdir else scan_root


@lru_cache(maxsize=128)
def _sample_scope(folder: Path, served_root: Path, _refresh_window: int) -> tuple[Path, str]:
    from itertools import islice

    candidate_ignores: dict[Path, IgnoreFilter] = {}

    def _ignore_for(candidate: Path) -> IgnoreFilter:
        cached = candidate_ignores.get(candidate)
        if cached is None:
            cached, _ = make_collection_ignore_filter(candidate, served_root)
            candidate_ignores[candidate] = cached
        return cached

    folder_ignore = _ignore_for(folder)
    sampled = list(islice(_samples(folder, ignore=folder_ignore), POINTER_SAMPLE_LIMIT))
    if not sampled:
        return folder, ""

    schemas: list[Path] = []
    ancestor_schemas: list[Path] = []
    for entry in sampled:
        target = _schema_pointer(entry, served_root)
        if target is None:
            continue
        candidate_root = Path(os.path.commonpath([folder, target.parent]))
        if not candidate_root.is_relative_to(served_root):
            continue
        candidate_ignore = _ignore_for(candidate_root)
        rel_target = target.relative_to(candidate_root).as_posix()
        # Never lift the collection root to an ancestor whose ignore rules skip `folder`
        # itself; record the ancestor schema separately so a scoped scan can still bind it.
        if candidate_root != folder and candidate_ignore(
            folder.relative_to(candidate_root).as_posix(), is_dir=True
        ):
            if pointer_has_hidden_segment(rel_target) or not candidate_ignore(rel_target):
                ancestor_schemas.append(target.parent)
            continue
        # Explicit hidden schema pointers (e.g. `.state/schemas/foo.schema.yaml`) are
        # allowed when verified in-root, non-denied, and non-symlink.
        if pointer_has_hidden_segment(rel_target):
            schemas.append(target.parent)
            continue
        if not candidate_ignore(rel_target):
            schemas.append(target.parent)
    if schemas:
        return Path(os.path.commonpath([folder, *schemas])), ""
    if ancestor_schemas:
        scan_root = Path(os.path.commonpath([folder, *ancestor_schemas]))
        return scan_root, folder.relative_to(scan_root).as_posix()

    # Use `_schema_folder()` ONLY as an ancestor hint AFTER real records were sampled.
    for candidate in (folder, *folder.parents):
        if not candidate.is_relative_to(served_root):
            break
        if _schema_folder(candidate):
            candidate_ignore = _ignore_for(candidate)
            if candidate == folder or not candidate_ignore(
                folder.relative_to(candidate).as_posix(), is_dir=True
            ):
                return candidate, ""
    return folder, ""


def _clear_offer_caches() -> None:
    with _IGNORE_CACHE_LOCK:
        _IGNORE_CACHE.clear()
    _sample_scope.cache_clear()


register_root_callback(_clear_offer_caches)
