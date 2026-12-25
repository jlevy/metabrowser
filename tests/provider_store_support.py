"""Provider stores this build does not own, for tests of what it leaves alone.

A build keeps what it fetched for a source in the store its provider format names. Two
other kinds can stand beside it in the source: the store of the releases before provider
stores, and the store of a build with another format. Every path here comes from
:mod:`metabrowser.cache.paths`, as every provider path does
(``tests/test_provider_store_paths.py``).
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest

from metabrowser.cache import paths
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

# A format id no build computes: its digits are not a fingerprint's.
ANOTHER_FORMAT = "github-c9-0123456789ab"

type Snapshot = dict[str, tuple[str, int, int, int, int, str]]


def store_of_format(slug: str, format_id: str) -> str:
    """Where a build whose provider format is *format_id* keeps its store for *slug*."""

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(paths, "provider_store_format", lambda: format_id)
        return paths.source_pulls_directory(slug)


def catalog_of_format(slug: str, format_id: str) -> str:
    """The catalog in :func:`store_of_format`."""

    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(paths, "provider_store_format", lambda: format_id)
        return paths.source_pulls_catalog(slug)


def hand_store_to(home: Path, slug: str, directory: str) -> Path:
    """Move this build's store for *slug* to *directory* below *home*, and forget it.

    What a build wrote then stands where another build, or an earlier release, would have
    left it, with every file as that one wrote it, and this build starts with no store.
    """

    from metabrowser.builtin_plugins.github import pull_record

    own = paths.source_pulls_directory(slug)
    LOCAL_SQLITE_POOL.close_prefix(home, own)
    pull_record._clear_process_caches(home, slug)  # pyright: ignore[reportPrivateUsage]
    target = home / directory
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.rename(home / own, target)
    return target


def snapshot(directory: Path) -> Snapshot:
    """*directory* and every entry below it: type, mode, inode, both change times, bytes.

    A file rewritten to the same bytes has a new modification time, one replaced by rename
    a new inode, an entry created or removed changes its directory's modification time,
    and a mode, an owner, or a restored modification time changes the status time. So two
    equal snapshots mean nothing in the tree was written, replaced, created, removed, or
    given other permissions in between, which equal bytes alone would not.
    """

    entries: Snapshot = {}
    walked = [directory, *sorted(directory.rglob("*"))]
    for path in walked:
        status = path.lstat()
        if stat.S_ISLNK(status.st_mode):
            kind, content = "link", os.readlink(path)
        elif stat.S_ISDIR(status.st_mode):
            kind, content = "directory", ""
        else:
            kind, content = "file", hashlib.sha256(path.read_bytes()).hexdigest()
        entries[path.relative_to(directory).as_posix()] = (
            kind,
            stat.S_IMODE(status.st_mode),
            status.st_ino,
            status.st_mtime_ns,
            status.st_ctime_ns,
            content,
        )
    return entries
