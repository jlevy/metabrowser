"""Provider stores this build does not own, for tests of what it leaves alone.

A build keeps what it fetched for a source in the store its provider format names. Two
other kinds can stand beside it in the source: the store of the releases before provider
stores, and the store of a build with another format. Every path here comes from
:mod:`metabrowser.cache.paths`, as every provider path does
(``tests/test_provider_store_paths.py``).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import stat
import subprocess
import sys
import uuid
from collections.abc import Callable, Generator, Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Final

import pytest

from metabrowser import storage_lease
from metabrowser.cache import paths
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.github.pull_list import ListedRepository

# A format id no build computes: its digits are not a fingerprint's.
ANOTHER_FORMAT = "github-c9-0123456789ab"

type Snapshot = dict[str, tuple[str, int, int, int, int, str]]


@pytest.fixture
def leases_released() -> Iterator[None]:
    """Release every cache home a test opened when it ends, and fail if one is still held.

    Outside a scope a home's lease is held until the process ends, and a lease is an open
    descriptor. A test of provider stores opens several homes, one for each store built
    apart, and a worker of the suite with a thousand descriptors open fails every later
    ``select`` in it, whatever the test. A module of such tests asks for this fixture
    with ``pytestmark``, so its tests leave none.
    """

    held = set(storage_lease._LEASES)  # pyright: ignore[reportPrivateUsage]
    with storage_lease.cache_use_scope():
        yield
    left = set(storage_lease._LEASES) - held  # pyright: ignore[reportPrivateUsage]
    assert not left, "a cache home this test opened is still leased"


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


def built_apart(
    repository: ListedRepository, directory: str, fill: Callable[[ListedRepository], None]
) -> Path:
    """Leave at *directory* below the home the store *fill* writes where nothing else stands.

    A build's first read or write of a repository carries what an earlier version kept
    for it, so a store filled beside another would begin with that one's rows. *fill* is
    given the repository in a home of its own, as the version that wrote such a store
    had it, and the store it leaves is moved here with every file as it was written.

    That home is used inside a scope of its own, so its lease is released here and not
    held for the rest of the run (:func:`leases_released`).
    """

    from metabrowser.builtin_plugins.github import pull_list, pull_record
    from tests.cache_home_fixture import (
        FixtureSource,
        _stage_and_publish_source,  # pyright: ignore[reportPrivateUsage]
        build_empty_home,
    )

    apart = repository.home.parent / f"apart-{uuid.uuid4().hex[:8]}"
    own = paths.source_pulls_directory(repository.slug)
    with storage_lease.cache_use_scope():
        build_empty_home(apart)
        source = FixtureSource("https", repository.source)
        assert source.slug == repository.slug, "the fixture source is not this repository's"
        _stage_and_publish_source(apart, source, opened=False)
        fill(pull_list.ListedRepository(apart, repository.slug, repository.owner, repository.repo))
        LOCAL_SQLITE_POOL.close_prefix(apart, own)
        pull_record._clear_process_caches(apart, repository.slug)  # pyright: ignore[reportPrivateUsage]
    target = repository.home / directory
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.rename(apart / own, target)
    return target


_OWNER = """
import fcntl, json, os, sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
db.execute("PRAGMA wal_autocheckpoint=0")
db.execute("BEGIN IMMEDIATE")
for sql, values in json.loads(sys.argv[2]):
    db.execute(sql, values)
db.execute("COMMIT")
if sys.argv[3] == "held":
    # SQLite's PENDING_BYTE (os.h), never closed: closing would drop the owner's locks.
    fcntl.lockf(os.open(sys.argv[1], os.O_RDWR), fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0x40000000)
print("ready", flush=True)
sys.stdin.readline()
"""


@contextlib.contextmanager
def owned_by_another_process(
    database: Path,
    statements: Sequence[tuple[str, Sequence[object]]],
    *,
    reads_held_off: bool = False,
) -> Generator[None]:
    """Another process commits *statements* to *database* and keeps it open, then is killed.

    Inside the block that process is the database's live owner, and what it committed
    is in the write-ahead log alone: it checkpoints nothing. On the way out it is
    killed, as a server is that was stopped with no chance to close, so the log stays
    with what it wrote and nobody owns it. That is how every server leaves the stores it
    wrote, and a store closed in the test's own process never is.

    With *reads_held_off* it also holds, until it is killed, the lock SQLite takes on
    its way to writing the database file itself, which no connection of another
    process begins a read past: each one waits SQLite's own busy timeout, or as long as
    it was told to.
    """

    held = "held" if reads_held_off else "free"
    owner = subprocess.Popen(
        [sys.executable, "-c", _OWNER, str(database), json.dumps(statements), held],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert owner.stdout is not None
        ready = owner.stdout.readline().strip()
        assert ready == "ready", owner.communicate(timeout=10)
        yield
    finally:
        owner.kill()
        owner.communicate(timeout=10)
    log = Path(f"{database}-wal")
    assert log.stat().st_size > 32 and Path(f"{database}-shm").exists()


_WRITER = """
import json, sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
assert db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
db.execute("PRAGMA cache_size=1")
db.execute("BEGIN IMMEDIATE")
for sql, values in json.loads(sys.argv[2]):
    db.execute(sql, values)
db.execute("CREATE TABLE never_committed (filler)")
db.execute(
    "WITH RECURSIVE counted(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM counted WHERE n < 400) "
    "INSERT INTO never_committed SELECT randomblob(4000) FROM counted"
)
print("ready", flush=True)
sys.stdin.readline()
"""


@contextlib.contextmanager
def left_in_the_middle_of_a_write(
    database: Path, statements: Sequence[tuple[str, Sequence[object]]]
) -> Generator[None]:
    """Another process runs *statements* on *database* in a transaction it never commits.

    It keeps the database with a rollback journal, as the releases before write-ahead
    logs kept their catalogs, and writes more than its cache holds, so pages of the
    transaction are in the main file and what they were is in the journal. Inside the
    block that process is alive, and holds the database for writing. On the way out it
    is killed, as by a crash or a power cut: the journal stays, and the main file holds
    changes nobody committed until some process that may write rolls them back.
    """

    journal = Path(f"{database}-journal")
    writer = subprocess.Popen(
        [sys.executable, "-c", _WRITER, str(database), json.dumps(statements)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert writer.stdout is not None
        ready = writer.stdout.readline().strip()
        assert ready == "ready", writer.communicate(timeout=10)
        assert any(journal.read_bytes()[:28]), "no page of the transaction reached the main file"
        yield
    finally:
        writer.kill()
        writer.communicate(timeout=10)
    assert any(journal.read_bytes()[:28])


def changed(before: Snapshot, after: Snapshot) -> list[str]:
    """The entries that differ between two snapshots of a store, by name."""

    return sorted(
        name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
    )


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


SQLITE_FCHOWN_SKIP: Final = (
    "SQLite as root sets the owner of every log and index it opens, which moves their status times"
)


def require_no_fchown_by_sqlite() -> None:
    """Skip the calling test where SQLite itself moves the status time of a log it opens.

    Run as root, SQLite gives every ``-wal`` and ``-shm`` it opens the owner of the
    database, a connection that only reads among them, so that the database's owner can
    still open what root created. The owner is usually the one they have, and the call
    moves their status times all the same, which :func:`snapshot` compares: seen
    2026-12-26 on SQLite 3.55.0, where ``strace`` shows the ``fchown`` and a read-only
    connection moved the status time of a log whose bytes and modification time stood.
    So a test that has this process open a database beside its log, and then holds the
    directory to an equal snapshot, fails as root on a change that is SQLite's and says
    nothing about the product. It asks here first, as a test that stages a refusal asks
    ``tests/mode_denials.py``. CI runs as an ordinary user and runs them, so strict mode
    fails the skip there (``docs/dev-e2e-testing.md``, "Skips").
    """

    geteuid = getattr(os, "geteuid", None)
    if geteuid is not None and geteuid() == 0:
        pytest.skip(SQLITE_FCHOWN_SKIP)
