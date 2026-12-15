"""The pull request catalog keeps active POSIX locks and O(1) FDs without PROCESS_HANDLES (mb-cggp).

A POSIX record lock belongs to a ``(process, inode)`` pair, so closing any file descriptor on
the catalog or its ``-shm`` wal-index in the server process drops every lock any connection in
the process holds there, letting another process acquire ``BEGIN IMMEDIATE`` while a write
transaction is in flight.

:class:`metabrowser.cache.local_sqlite.LocalSqlitePool` replaces
``sqlite_access.PROCESS_HANDLES`` with pooled connections and FD-free hot privacy checks via
:meth:`metabrowser.home.PrivateDirectory.verify_entry` (zero file opens or closes while
connected), keeping open descriptors ``O(1)`` under sustained overlapping requests.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from metabrowser import sqlite_access
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import CANONICAL

SOURCE = FixtureSource("https", CANONICAL)

_PROBE = """
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=0)
try:
    connection.execute("BEGIN IMMEDIATE")
except sqlite3.OperationalError:
    print("refused")
else:
    connection.execute("ROLLBACK")
    print("locked")
"""


def _another_process_locks(path: Path) -> str:
    done = subprocess.run(
        [sys.executable, "-c", _PROBE, str(path)], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def _open_fd_count() -> int:
    for directory in ("/dev/fd", "/proc/self/fd"):
        if os.path.isdir(directory):
            return len(os.listdir(directory))
    pytest.skip("no /dev/fd or /proc/self/fd on this platform")


@pytest.fixture
def repository(tmp_path: Path) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    listed = ListedRepository(home, SOURCE.slug, "octo", "demo")
    pull_catalog._initialize(listed)  # pyright: ignore[reportPrivateUsage]
    return listed


def test_process_handles_is_retired() -> None:
    """``sqlite_access.PROCESS_HANDLES`` is removed once internal DBs use LocalSqlitePool."""
    assert not hasattr(sqlite_access, "PROCESS_HANDLES")
    assert not hasattr(sqlite_access, "_ProcessHandles")


def test_a_read_beside_a_writer_keeps_the_writers_lock(repository: ListedRepository) -> None:
    path = repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO pulls(number, state, updated_at, body) "
            "VALUES (1, 'open', '2026-01-01T00:00:00Z', '{}')"
        )
        assert _another_process_locks(path) == "refused"
        # Readers on other threads of the server process verify privacy FD-free and read
        # concurrently without disturbing the writer's WAL write lock.
        errors: list[BaseException] = []

        def read_refusal() -> None:
            try:
                pull_catalog.catalog_refusal(repository.home, repository.slug)
            except BaseException as exc:
                errors.append(exc)

        readers = [threading.Thread(target=read_refusal) for _ in range(4)]
        for reader in readers:
            reader.start()
        for reader in readers:
            reader.join()
        assert errors == []
        pull_catalog.read_catalog(repository.home, repository.slug)
        pull_catalog._initialize(repository)  # pyright: ignore[reportPrivateUsage]
        assert _another_process_locks(path) == "refused"
        writer.execute("COMMIT")
    assert _another_process_locks(path) == "locked"


def test_the_hazard_is_real(repository: ListedRepository) -> None:
    """The probe sees a dropped lock: closing an ad-hoc handle on WAL ``-shm`` drops it."""
    path = repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    shm = path.with_name(path.name + "-shm")
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        assert shm.exists()
        assert _another_process_locks(path) == "refused"
        with open(shm, "rb") as handle:
            handle.read(32)
        assert _another_process_locks(path) == "locked"
        writer.execute("ROLLBACK")


def test_a_refused_read_keeps_the_writers_lock(repository: ListedRepository) -> None:
    """A read whose FD-free privacy check refuses a shared DB never drops the writer's lock."""
    path = repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO pulls(number, state, updated_at, body) "
            "VALUES (1, 'open', '2026-01-01T00:00:00Z', '{}')"
        )
        assert _another_process_locks(path) == "refused"
        path.chmod(0o644)
        try:
            assert pull_catalog.read_catalog(repository.home, repository.slug) is None
            assert _another_process_locks(path) == "refused"
        finally:
            path.chmod(0o600)
        writer.execute("COMMIT")
    assert _another_process_locks(path) == "locked"


@pytest.mark.parametrize("suffix", ["-wal", "-shm"])
@pytest.mark.parametrize("tamper", ["shared", "symlink"])
def test_untrusted_wal_and_shm_sidecars_refused_under_active_write_without_dropping_lock(
    repository: ListedRepository, tmp_path: Path, suffix: str, tamper: str
) -> None:
    """Symlinked or shared ``-wal`` / ``-shm`` entries are refused mid-write with zero lock drops."""
    path = repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    sidecar = path.with_name(path.name + suffix)
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO pulls(number, state, updated_at, body) "
            "VALUES (1, 'open', '2026-01-01T00:00:00Z', '{}')"
        )
        assert sidecar.exists()
        assert _another_process_locks(path) == "refused"
        backup: Path | None = None
        try:
            if tamper == "shared":
                sidecar.chmod(0o644)
            else:
                # Rename aside (preserving the live mapped inode!) and place a symlink at sidecar.
                backup = tmp_path / f"real{suffix}"
                sidecar.rename(backup)
                decoy = tmp_path / f"decoy{suffix}"
                decoy.write_bytes(b"decoy")
                decoy.chmod(0o600)
                sidecar.symlink_to(decoy)
            assert pull_catalog.read_catalog(repository.home, repository.slug) is None
            assert pull_catalog.catalog_window(
                repository.home, repository.slug, "all", limit=10
            ) == (
                None,
                [],
                None,
            )
            assert _another_process_locks(path) == "refused"
        finally:
            if tamper == "shared":
                sidecar.chmod(0o600)
            else:
                sidecar.unlink(missing_ok=True)
                assert backup is not None
                backup.rename(sidecar)
        writer.execute("COMMIT")
    assert _another_process_locks(path) == "locked"


@pytest.mark.macos_tier
@pytest.mark.skipif(
    sys.platform != "darwin",
    reason="extended ACLs are inspected only on macOS (acl_get_link_np)",
)
def test_acl_granted_wal_and_shm_sidecars_refused_under_active_write_without_dropping_lock(
    repository: ListedRepository,
) -> None:
    """On macOS, an extended ACL on ``-wal`` or ``-shm`` is refused via ``acl_get_link_np``
    (zero FD opens/closes) without dropping an active writer's POSIX lock."""
    path = repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO pulls(number, state, updated_at, body) "
            "VALUES (1, 'open', '2026-01-01T00:00:00Z', '{}')"
        )
        assert _another_process_locks(path) == "refused"
        for suffix in ("-wal", "-shm"):
            sidecar = path.with_name(path.name + suffix)
            assert sidecar.exists()
            subprocess.run(
                ["/bin/chmod", "+a", "group:everyone allow read", str(sidecar)],
                check=True,
                capture_output=True,
            )
            try:
                assert pull_catalog.read_catalog(repository.home, repository.slug) is None
                assert _another_process_locks(path) == "refused"
            finally:
                subprocess.run(["/bin/chmod", "-N", str(sidecar)], check=True, capture_output=True)
        writer.execute("COMMIT")
    assert _another_process_locks(path) == "locked"


def test_sustained_overlapping_requests_keep_open_fd_count_bounded(
    repository: ListedRepository,
) -> None:
    """Continuous overlapping reads alongside an active writer keep process FD count O(1)."""
    with pull_catalog._database(repository.home, repository.slug, write=True) as writer:  # pyright: ignore[reportPrivateUsage]
        writer.execute("BEGIN IMMEDIATE")
        # Warm the single pooled read connection once.
        pull_catalog.read_catalog(repository.home, repository.slug)
        baseline_fds = _open_fd_count()

        # Run 200 overlapping reader iterations across 4 worker threads while writer never releases.
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                for _ in range(50):
                    pull_catalog.read_catalog(repository.home, repository.slug)
                    pull_catalog.catalog_window(repository.home, repository.slug, "all", limit=10)
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []

        peak_after = _open_fd_count()
        writer.execute("ROLLBACK")

    # Previously PROCESS_HANDLES deferred ~3 FDs per overlapping request (~1,200 FDs here);
    # with LocalSqlitePool + FD-free verify_entry the delta stays O(1).
    assert peak_after - baseline_fds <= 8, f"FD leak detected: {baseline_fds} -> {peak_after}"
