"""Bounded discovery for the Table view of a served collection folder."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path, PureWindowsPath

from metabrowser.ignore_filter import IgnoreMode, make_ignore_filter

# On Patch the Conference and Universe, the median offer took 0.01 ms at
# the root and at most 0.22 ms in people/, over 20 reads with a warm filesystem.
# The entry cap bounds shallow traversal even when the folder holds no records.
OFFER_ENTRY_LIMIT = 40
SNIFF_BYTES = 4096
# Resolving the sampled pointers in people/ took 14–26 ms on the same corpora,
# after importing the reader. Reuse that inference within the refresh window.
POINTER_SAMPLE_LIMIT = 6
POINTER_BYTES = 64 * 1024
_DATA_SUFFIXES = (".md", ".json", ".yaml", ".yml")
_SCHEMA_FOLDERS = ("_schemas", "schemas")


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
    prefix = _read(path, SNIFF_BYTES)
    return has_schema_marker(path.suffix, prefix)


def has_schema_marker(suffix: str, prefix: bytes) -> bool:
    if suffix == ".md":
        parts = prefix.splitlines()
        if not parts or parts[0].strip() != b"---":
            return False
        for line in parts[1:]:
            if line.strip() == b"---":
                return False
            if line.startswith((b"softschema:", b'"softschema":', b"'softschema':")):
                return True
        return False
    return b"softschema:" in prefix or b'"softschema"' in prefix


def _samples(folder: Path) -> Iterator[Path]:
    remaining = OFFER_ENTRY_LIMIT
    candidates = [folder]
    while candidates and remaining:
        candidate = candidates.pop(0)
        try:
            with os.scandir(candidate) as entries:
                for entry in entries:
                    remaining -= 1
                    if not entry.name.startswith(".") and not entry.is_symlink():
                        if candidate == folder and entry.is_dir(follow_symlinks=False):
                            candidates.append(Path(entry.path))
                        elif (
                            entry.name.endswith(_DATA_SUFFIXES)
                            and entry.is_file(follow_symlinks=False)
                            and _sniff(Path(entry.path))
                        ):
                            yield Path(entry.path)
                    if not remaining:
                        break
        except OSError:
            continue


def offers_collection(folder: Path) -> bool:
    """Offer the shared table where discovery finds a schema directory or an artifact."""
    from .indexer import has_collection

    return (
        has_collection(folder) or _schema_folder(folder) or next(_samples(folder), None) is not None
    )


def _schema_pointer(path: Path, served_root: Path) -> Path | None:
    try:
        content = _read(path, POINTER_BYTES + 1)
        ref = relative_schema_pointer(path.name, content)
        if ref is None:
            return None
        target = Path(os.path.normpath(path.parent / ref))
        if (
            target.is_relative_to(served_root)
            and target.resolve(strict=True) == target
            and target.is_file()
        ):
            return target
    except (OSError, ValueError):
        return None
    return None


def relative_schema_pointer(name: str, content: bytes) -> str | None:
    from softschema import parse_schema_metadata
    from softschema.validate import parse_frontmatter_text, parse_yaml_text

    if len(content) > POINTER_BYTES:
        return None
    try:
        text = content.decode("utf-8-sig")
        if name.endswith(".md"):
            _, document = parse_frontmatter_text(text, source=name)
        else:
            document = parse_yaml_text(text, source=name)
        metadata = (
            parse_schema_metadata(document.get("softschema"))
            if isinstance(document, dict)
            else None
        )
        ref = metadata.schema_ref if metadata is not None else None
        if (
            not ref
            or ref.startswith("/")
            or PureWindowsPath(ref).drive
            or "\x00" in ref
            or "\\" in ref
        ):
            return None
        return ref
    except ValueError:
        return None


def collection_root(folder: Path, served_root: Path) -> Path:
    """Find the served ancestor that contains the folder and its sampled schemas."""
    return _sample_root(folder, served_root, int(time.monotonic() // 3))


@lru_cache(maxsize=128)
def _sample_root(folder: Path, served_root: Path, _refresh_window: int) -> Path:
    from itertools import islice

    ignored = make_ignore_filter(served_root, IgnoreMode.default)
    schemas = []
    for entry in islice(_samples(folder), POINTER_SAMPLE_LIMIT):
        if ignored(entry.relative_to(served_root)):
            continue
        target = _schema_pointer(entry, served_root)
        if target is not None and not ignored(target.relative_to(served_root)):
            schemas.append(target.parent)
    if schemas:
        return Path(os.path.commonpath([folder, *schemas]))
    for candidate in (folder, *folder.parents):
        if not candidate.is_relative_to(served_root):
            break
        if _schema_folder(candidate) and not ignored(
            candidate.relative_to(served_root), is_dir=True
        ):
            return candidate
    return folder
