"""Focused tests for ``cache/local_sqlite.py``, four-case read-only WAL, DirLock, and SoftSchema."""

from __future__ import annotations

import contextlib
import contextvars
import errno
import json
import logging
import os
import signal
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from metabrowser import sqlite_access, storage_lease
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import (  # pyright: ignore[reportPrivateUsage]
    _row,
)
from metabrowser.builtin_plugins.softschema import indexer
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import (
    BUSY_TIMEOUT_MS,
    LOCAL_SQLITE_POOL,
    CopyTargetError,
    CopyTooLargeError,
    DirLock,
    DirLockTimeoutError,
    NameTakenError,
    NestedUseError,
    OversizedUnrecoveredWalError,
    PoolCloseTimeoutError,
    ReadRaceError,
    ReadTurnError,
    UnownedLogError,
    WriteTurnError,
    is_busy_error,
)
from metabrowser.home import PrivateStorageError, ensure_private_directory, open_private_file
from metabrowser.storage_lease import bound_cache_worker, cache_use_scope
from tests.cache_home_fixture import (  # pyright: ignore[reportPrivateUsage]
    FixtureSource,
    _stage_and_publish_source,
    build_empty_home,
)
from tests.github_pull_fixture import (
    CANONICAL,
    FETCHED_AT,
    READER,
    generated_item,
    seed_catalog,
)
from tests.provider_store_support import (
    changed,
    leases_released,  # noqa: F401  # pyright: ignore[reportUnusedImport]
    left_in_the_middle_of_a_write,
    owned_by_another_process,
    require_no_fchown_by_sqlite,
    snapshot,
)

SOURCE = FixtureSource("https", CANONICAL)
STAMP = FETCHED_AT.isoformat().replace("+00:00", "Z")


def _fingerprint(directory: Path) -> set[tuple[str, int, bytes, int]]:
    return {
        (
            path.relative_to(directory).as_posix(),
            stat.S_IMODE(path.stat().st_mode),
            path.read_bytes(),
            path.stat().st_mtime_ns,
        )
        for path in directory.rglob("*")
        if path.is_file()
    }


@pytest.fixture
def repository(tmp_path: Path) -> ListedRepository:
    home = tmp_path / "home"
    build_empty_home(home)
    _stage_and_publish_source(home, SOURCE, opened=False)
    return ListedRepository(home, SOURCE.slug, "octo", "demo")


def _catalog_path(repository: ListedRepository) -> Path:
    return repository.home / pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]


# ── Multi-process WAL contention stress test ────────────────────────────────────


_MP_WRITER = """
import sys
from pathlib import Path
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import _row
from metabrowser.builtin_plugins.github.pull_status import BUCKETS, ChecksSummary, PullStatus
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from tests.github_pull_fixture import generated_item

home = Path(sys.argv[1])
slug = sys.argv[2]
worker = int(sys.argv[3])
iterations = int(sys.argv[4])
repo = ListedRepository(home, slug, "octo", "demo")
try:
    for i in range(iterations):
        number = 1000 + worker * 100 + i
        item = generated_item(number)
        row, _ = _row(item)
        while True:
            current = pull_catalog.read_catalog(home, slug)
            assert current is not None
            if pull_catalog.publish_page(repo, current, current, (row,)):
                break
        status = PullStatus(
            number=number,
            head="a" * 40,
            base_ref="main",
            observed_at=item["updated_at"],
            observed_by="read",
            conflicts="mergeable",
            merge_state="clean",
            checks=ChecksSummary(
                state="success", counts={bucket: int(bucket == "pass") for bucket in BUCKETS}
            ),
        )
        pull_catalog.write_pull_statuses(repo, (status,))
finally:
    LOCAL_SQLITE_POOL.close_all()
print("ok")
"""

_MP_READER = """
import sys
from pathlib import Path
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

home = Path(sys.argv[1])
slug = sys.argv[2]
iterations = int(sys.argv[3])
repo = ListedRepository(home, slug, "octo", "demo")
try:
    for _ in range(iterations):
        state, rows, _ = pull_catalog.catalog_window(home, slug, "all", limit=50)
        assert state is not None and rows, "expected consistent non-empty catalog window"
        found = pull_catalog.catalog_search(repo, "#1")
        assert found["rows"], "expected seeded pull request 1 in search"
        heads = pull_catalog.catalog_heads(repo)
        assert heads.state is not None
finally:
    LOCAL_SQLITE_POOL.close_all()
print("ok")
"""


def test_multiprocess_wal_contention_has_zero_lock_errors(repository: ListedRepository) -> None:
    """Concurrent writer and reader OS processes commit pages, statuses, and queries with zero SQLITE_BUSY."""
    seed_catalog(repository, [generated_item(1)], reader=READER)
    LOCAL_SQLITE_POOL.close_all()

    env = dict(os.environ)
    writers = [
        subprocess.Popen(
            [sys.executable, "-c", _MP_WRITER, str(repository.home), repository.slug, str(w), "12"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        for w in range(3)
    ]
    readers = [
        subprocess.Popen(
            [sys.executable, "-c", _MP_READER, str(repository.home), repository.slug, "25"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        for _ in range(3)
    ]
    for proc in (*writers, *readers):
        out, err = proc.communicate(timeout=45)
        assert proc.returncode == 0, (
            f"worker failed (rc={proc.returncode}):\nstdout={out}\nstderr={err}"
        )
        assert out.strip() == "ok"

    state, rows, _ = pull_catalog.catalog_window(repository.home, repository.slug, "all", limit=100)
    assert state is not None
    # 1 seeded + 3 writers * 12 PRs = 37 rows, zero lost commits.
    assert state.cached["all"] == 37
    assert len(rows) == 37
    assert pull_catalog.read_pull_status(repository.home, repository.slug, 1000) is not None


# ── Four-case read-only and zero-side-effect GET WAL matrix ─────────────────────


def test_ro_wal_case_1_active_pool_is_zero_side_effect(repository: ListedRepository) -> None:
    """Case 1: Active pooled WAL connection serves reads with byte-identical disk state."""
    seed_catalog(repository, [generated_item(1), generated_item(2)], reader=READER)
    path = _catalog_path(repository)
    assert Path(f"{path}-wal").exists()
    assert Path(f"{path}-shm").exists()
    assert stat.S_IMODE(Path(f"{path}-wal").stat().st_mode) == 0o600
    assert stat.S_IMODE(Path(f"{path}-shm").stat().st_mode) == 0o600

    before = _fingerprint(repository.home)
    state, rows, _ = pull_catalog.catalog_window(repository.home, repository.slug, "all", limit=10)
    assert state is not None and [r["number"] for r in rows] == [2, 1]
    assert _fingerprint(repository.home) == before


def test_ro_wal_case_2_quiescent_immutable_works_on_chmod_500_and_retries_change(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Case 2: Quiescent WAL opens ``immutable=1`` on ``chmod 500`` and retries on concurrent stat change."""
    seed_catalog(repository, [generated_item(7)], reader=READER)
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    pulls_dir = path.parent
    assert not Path(f"{path}-wal").exists()
    assert not Path(f"{path}-shm").exists()

    pulls_dir.chmod(0o500)
    try:
        before = _fingerprint(repository.home)
        state, rows, _ = pull_catalog.catalog_window(
            repository.home, repository.slug, "all", limit=10
        )
        assert state is not None and [r["number"] for r in rows] == [7]
        assert not Path(f"{path}-wal").exists()
        assert not Path(f"{path}-shm").exists()
        assert _fingerprint(repository.home) == before
    finally:
        pulls_dir.chmod(0o700)

    # Pre/post stat validation retry: inject one transient mismatch on _reobserve_fast.
    real_reobserve = local_sqlite._reobserve_fast  # pyright: ignore[reportPrivateUsage]
    calls = 0

    def flaky_reobserve(target: Path) -> sqlite_access.Observation | None:
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return real_reobserve(target)

    monkeypatch.setattr(local_sqlite, "_reobserve_fast", flaky_reobserve)
    state2 = pull_catalog.read_catalog(repository.home, repository.slug)
    assert state2 is not None and calls >= 2


_LIVE_EXTERNAL_WRITER = """
import json, sqlite3, sys
path = sys.argv[1]
conn = sqlite3.connect(path, isolation_level=None)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA wal_autocheckpoint=0")
conn.execute("BEGIN IMMEDIATE")
conn.execute(
    "INSERT INTO pulls(number, state, updated_at, body) VALUES (99, 'open', '2026-10-02T00:00:00Z', ?)",
    (sys.argv[2],),
)
conn.execute("COMMIT")
conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
print("ready", flush=True)
sys.stdin.readline()
conn.close()
"""


def test_ro_wal_case_3_live_external_wal_on_chmod_500_and_fallthrough_to_case_4(
    repository: ListedRepository,
) -> None:
    """Case 3 reads live external WAL on ``chmod 500`` via ``?mode=ro`` and falls through on unwritable ``-shm``."""
    seed_catalog(repository, [generated_item(1)], reader=READER)
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    pulls_dir = path.parent
    row99, _ = _row(generated_item(99))

    proc = subprocess.Popen(
        [sys.executable, "-c", _LIVE_EXTERNAL_WRITER, str(path), row99.model_dump_json()],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None and proc.stdout.readline().strip() == "ready"
        wal = Path(f"{path}-wal")
        shm = Path(f"{path}-shm")
        assert wal.stat().st_size > sqlite_access.WAL_HEADER_BYTES
        assert shm.exists()

        # Case 3: directory is chmod 500 while existing files stay 0600 -> ?mode=ro sees item 99.
        pulls_dir.chmod(0o500)
        try:
            before = _fingerprint(repository.home)
            found = pull_catalog.catalog_row(repository.home, repository.slug, 99)
            assert found is not None and found.number == 99
            assert _fingerprint(repository.home) == before

            # Fallthrough to Case 4: make -shm read-only (0400) so ?mode=ro hits SQLITE_READONLY/EACCES.
            shm.chmod(0o400)
            try:
                before_ro = _fingerprint(repository.home)
                found_fallback = pull_catalog.catalog_row(repository.home, repository.slug, 99)
                assert found_fallback is not None and found_fallback.number == 99
                assert _fingerprint(repository.home) == before_ro
            finally:
                shm.chmod(0o600)
        finally:
            pulls_dir.chmod(0o700)
    finally:
        if proc.stdin is not None:
            proc.stdin.write("quit\n")
            proc.stdin.flush()
        proc.communicate(timeout=10)


@pytest.mark.parametrize("keep_unlocked_shm", [False, True])
def test_ro_wal_case_4_crashed_dirty_wal_private_copy_and_oversized_degrade(
    repository: ListedRepository,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    keep_unlocked_shm: bool,
) -> None:
    """Case 4 reads crashed WAL via bounded private 0700 copy leaving cache untouched, and degrades if oversized."""
    seed_catalog(repository, [generated_item(1)], reader=READER)
    LOCAL_SQLITE_POOL.close_all()
    path = _catalog_path(repository)
    row77, _ = _row(generated_item(77))

    # Stage a crashed uncheckpointed WAL (written in a staging copy, then moved in after closing).
    stage = tmp_path / "stage.sqlite3"
    stage.write_bytes(path.read_bytes())
    writer = sqlite3.connect(stage, isolation_level=None)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO pulls(number, state, updated_at, body) VALUES (77, 'open', '2026-10-02T00:00:00Z', ?)",
            (row77.model_dump_json(),),
        )
        writer.execute("COMMIT")
        suffixes = ("", "-wal", "-shm") if keep_unlocked_shm else ("", "-wal")
        for suffix in suffixes:
            dest = Path(f"{path}{suffix}")
            dest.write_bytes(Path(f"{stage}{suffix}").read_bytes())
            dest.chmod(0o600)
    finally:
        writer.close()

    assert Path(f"{path}-wal").stat().st_size > sqlite_access.WAL_HEADER_BYTES
    assert Path(f"{path}-shm").exists() is keep_unlocked_shm

    # Read from chmod 500 dir: Case 4 copies to 0700 $TMPDIR, reads item 77, leaves home untouched.
    path.parent.chmod(0o500)
    try:
        before = _fingerprint(repository.home)
        found = pull_catalog.catalog_row(repository.home, repository.slug, 77)
        assert found is not None and found.number == 77
        assert _fingerprint(repository.home) == before

        # Oversized (> COPY_MAX_BYTES) raises OversizedUnrecoveredWalError and degrades to cache miss.
        monkeypatch.setattr(sqlite_access, "COPY_MAX_BYTES", 100)
        with pytest.raises(OversizedUnrecoveredWalError):
            LOCAL_SQLITE_POOL.read(
                repository.home,
                pull_catalog._relative(repository.slug),  # pyright: ignore[reportPrivateUsage]
                lambda db: db.execute("SELECT 1").fetchone(),
            )
        assert pull_catalog.catalog_row(repository.home, repository.slug, 77) is None
        assert _fingerprint(repository.home) == before
    finally:
        path.parent.chmod(0o700)


# ── SQLite < 3.51.3 fallback test ───────────────────────────────────────────────


def test_sqlite_below_3_51_3_disables_autocheckpoint_and_uses_dirlock_passive_checkpoint(
    repository: ListedRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On SQLite < 3.51.3, wal_autocheckpoint=0 and oversized -wal triggers PASSIVE checkpoint under DirLock."""
    monkeypatch.setattr(sqlite_access, "library_version", lambda: (3, 51, 2))
    monkeypatch.setattr(local_sqlite, "WAL_FALLBACK_CHECKPOINT_BYTES", 1)

    checkpoints: list[tuple[Path, str]] = []
    real_passive = LOCAL_SQLITE_POOL.passive_checkpoint

    def tracked_passive(home: Path, relative_path: str, **kwargs: object) -> tuple[int, int, int]:
        checkpoints.append((home, relative_path))
        return real_passive(home, relative_path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(LOCAL_SQLITE_POOL, "passive_checkpoint", tracked_passive)
    seed_catalog(repository, [generated_item(1)], reader=READER)

    with pull_catalog._database(repository.home, repository.slug, write=True) as db:  # pyright: ignore[reportPrivateUsage]
        assert db.execute("PRAGMA wal_autocheckpoint").fetchone() == (0,)
    assert checkpoints, "expected DirLock-serialized passive checkpoint on SQLite < 3.51.3"


# ── DirLock dead-PID reclaim, heartbeat expiry, and token-checked release ──────


def test_dirlock_owner_schema_dead_pid_reclaim_pid_reuse_and_token_guard(
    tmp_path: Path,
) -> None:
    """DirLock records owner.json, instantly reclaims SIGKILLed / reused PIDs, expires stale heartbeats, and guards release by token."""
    parent = tmp_path / "lock-parent"
    parent.mkdir(mode=0o700)

    # 1. Normal acquire records complete owner.json and removes lock cleanly on release.
    with DirLock(parent) as lock:
        owner = json.loads((lock.path / "owner.json").read_text(encoding="utf-8"))
        assert set(owner) == {
            "host",
            "host_id",
            "boot_id",
            "pid",
            "pid_start",
            "token",
            "created_at",
            "heartbeat_at",
        }
        assert owner["pid"] == os.getpid()
        assert owner["token"] == lock.token
    assert not (parent / local_sqlite.MAINTENANCE_LOCK_NAME).exists()

    # 2. Instant same-host ESRCH dead-PID reclaim after SIGKILL.
    holder_script = """
import sys, time
from pathlib import Path
from metabrowser.cache.local_sqlite import DirLock
lock = DirLock(Path(sys.argv[1]), stale_s=3600.0)
lock.acquire()
print("acquired", flush=True)
time.sleep(60)
"""
    proc = subprocess.Popen(
        [sys.executable, "-c", holder_script, str(parent)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None and proc.stdout.readline().strip() == "acquired"
    os.kill(proc.pid, signal.SIGKILL)
    proc.wait(timeout=5)
    t0 = time.monotonic()
    with DirLock(parent, stale_s=3600.0):
        elapsed = time.monotonic() - t0
    assert elapsed < 1.0, f"expected instant ESRCH reclaim, took {elapsed:.2f}s"

    # 3. Same-host PID reuse detection via mismatched pid_start.
    from metabrowser.dir_lock import (
        _boot_id,  # pyright: ignore[reportPrivateUsage]
        _pid_start_time,  # pyright: ignore[reportPrivateUsage]
    )

    lock_dir = parent / local_sqlite.MAINTENANCE_LOCK_NAME
    lock_dir.mkdir(mode=0o700)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": os.uname().nodename if hasattr(os, "uname") else "",
                "boot_id": _boot_id(),
                "pid": os.getpid(),
                "pid_start": "0.0",
                "token": "stale-reuse",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    if _pid_start_time(os.getpid()) is not None:
        with DirLock(parent, stale_s=3600.0) as reclaimed:
            assert reclaimed.token != "stale-reuse"

    # 4. Cross-host heartbeat expiry reclaim.
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "other-host.example",
                "boot_id": "remote-boot",
                "pid": 12345,
                "pid_start": None,
                "token": "remote-stale",
                "created_at": time.time() - 600,
                "heartbeat_at": time.time() - 600,
            }
        ),
        encoding="utf-8",
    )
    with DirLock(parent, stale_s=1.0) as expired_reclaim:
        assert expired_reclaim.token != "remote-stale"

    # 5. Token-checked release guard: if ownership changed, old holder's release leaves new lock intact.
    first = DirLock(parent, heartbeat_s=0)
    first.acquire()
    second_token = "replacement-owner-token"
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "other-host.example",
                "boot_id": "b",
                "pid": 999999,
                "pid_start": None,
                "token": second_token,
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    first.release()
    assert lock_dir.exists()
    assert json.loads((lock_dir / "owner.json").read_text())["token"] == second_token


# ── Lifecycle: cache_use_scope teardown, VACUUM INTO, and fork safety ───────────


def test_cache_use_scope_exit_closes_pooled_connections_and_vacuum_into_exports_snapshot(
    repository: ListedRepository, tmp_path: Path
) -> None:
    """Exiting ``cache_use_scope`` runs ``PRAGMA optimize`` and closes WAL sidecars; ``VACUUM INTO`` captures WAL frames."""
    path = _catalog_path(repository)
    relative = pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    snapshot = tmp_path / "exported.sqlite3"

    with cache_use_scope():
        seed_catalog(repository, [generated_item(1), generated_item(2)], reader=READER)
        assert Path(f"{path}-wal").exists()
        LOCAL_SQLITE_POOL.export_snapshot(repository.home, relative, snapshot)

    # Exiting cache_use_scope closed pooled handles cleanly, checkpointing and removing sidecars.
    assert not Path(f"{path}-wal").exists()
    assert not Path(f"{path}-shm").exists()

    with contextlib.closing(sqlite3.connect(snapshot)) as snap:
        assert snap.execute("SELECT COUNT(*) FROM pulls").fetchone() == (2,)


def test_cross_thread_close_database_releases_wal_immediately_while_workers_stay_alive(
    repository: ListedRepository, tmp_path: Path
) -> None:
    """Closing a pooled DB from another thread releases WAL sidecars and locks without GC.

    Regression for free-threaded Python (3.14t): CPython's default per-connection
    ``statement_cache`` retains worker-owned ``sqlite3.Statement`` objects whose biased
    refcounts defer finalization when ``close()`` runs on a different thread, leaving
    ``sqlite3_close_v2()`` with open zombie handles while pool workers remain alive.
    """
    path = _catalog_path(repository)
    relative = pull_catalog._relative(repository.slug)  # pyright: ignore[reportPrivateUsage]
    snapshot = tmp_path / "snapshot.sqlite3"
    seed_catalog(repository, [generated_item(1)], reader=READER)
    LOCAL_SQLITE_POOL.export_snapshot(repository.home, relative, snapshot)

    barrier = threading.Barrier(2)

    def worker(offset: int) -> None:
        barrier.wait(timeout=5.0)
        for index in range(offset, offset + 12):
            pull_catalog.write_repo_op(repository.home, repository.slug, f"k-{index}", "{}")
            assert pull_catalog.read_repo_op(repository.home, repository.slug, f"k-{index}")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(worker, 0), pool.submit(worker, 12)]
        for future in futures:
            future.result()

        # Worker threads remain alive and idle inside the executor (as in asyncio.to_thread).
        assert Path(f"{path}-wal").exists()
        LOCAL_SQLITE_POOL.close_database(repository.home, relative)
        assert not Path(f"{path}-wal").exists()
        assert not Path(f"{path}-shm").exists()

        # Replacing with a DELETE-mode snapshot and immediately mutating via a separate
        # connection must never hit SQLITE_BUSY against a zombie pooled handle.
        path.write_bytes(snapshot.read_bytes())
        path.chmod(0o600)
        with contextlib.closing(sqlite3.connect(path, timeout=0.5)) as db:
            (value,) = db.execute("SELECT value FROM checkpoint").fetchone()
            db.execute("UPDATE checkpoint SET value = ?", (value,))
            db.commit()


_FORK_TEST_SCRIPT = """
import os, sys
from pathlib import Path
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import _row
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL
from tests.github_pull_fixture import READER, generated_item, seed_catalog

home = Path(sys.argv[1])
slug = sys.argv[2]
repo = ListedRepository(home, slug, "octo", "demo")
seed_catalog(repo, [generated_item(1)], reader=READER)
with pull_catalog._database(repo.home, repo.slug, write=True) as writer:
    writer.execute("BEGIN IMMEDIATE")
    writer.execute(
        "INSERT INTO pulls(number, state, updated_at, body) VALUES (2, 'open', '2026-10-02T00:00:00Z', ?)",
        (_row(generated_item(2))[0].model_dump_json(),),
    )
    pid = os.fork()
    if pid == 0:
        try:
            row1 = pull_catalog.catalog_row(repo.home, repo.slug, 1)
            row2 = pull_catalog.catalog_row(repo.home, repo.slug, 2)
            ok = row1 is not None and row1.number == 1 and row2 is None
            os._exit(0 if ok else 2)
        except BaseException:
            os._exit(3)
    _, status = os.waitpid(pid, 0)
    assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, f"child status {status}"
    writer.execute("COMMIT")
assert pull_catalog.catalog_row(repo.home, repo.slug, 2) is not None
LOCAL_SQLITE_POOL.close_all()
print("fork-ok")
"""


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires POSIX fork")
def test_forked_child_detaches_from_parent_pool_without_disturbing_active_writer(
    repository: ListedRepository,
) -> None:
    """A forked child resets LocalSqlitePool cleanly without calling sqlite3_close on parent handles."""
    done = subprocess.run(
        [sys.executable, "-c", _FORK_TEST_SCRIPT, str(repository.home), repository.slug],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert done.returncode == 0, f"stdout={done.stdout}\nstderr={done.stderr}"
    assert done.stdout.strip() == "fork-ok"


# ── SoftSchema indexer concurrency and privacy tests ────────────────────────────


def _empty_softschema_scan(reader_identity: str = "local-v3:test:default") -> Any:
    from softschema.collection import CollectionScan

    return CollectionScan(
        records=(),
        schemas=(),
        problems=(),
        complete=True,
        added=(),
        changed=(),
        removed=(),
        _version=4,
        _scope=(reader_identity, False, None, 50_000, 1024 * 1024, 64 * 1024 * 1024),
        _files={},
        _known_stamps={},
        _bound_records=(),
    )


def test_softschema_indexer_uses_managed_wal_and_refuses_shared_or_symlinked_cache(
    tmp_path: Path,
) -> None:
    """``softschema/indexer.py`` runs under WAL mode with owner-only privacy and clean teardown."""
    home = tmp_path / "home"
    ensure_private_directory(home, "plugins/softschema")
    db_path = home / "plugins" / "softschema" / "collection.sqlite"

    # Concurrent _save calls across bound worker threads succeed with zero SQLITE_BUSY and 0600 permissions.
    scan = _empty_softschema_scan()
    generations = [f"gen-{i:04d}" for i in range(16)]
    with cache_use_scope():
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [
                pool.submit(
                    bound_cache_worker(
                        lambda g=gen: indexer.CollectionIndex._save(  # pyright: ignore[reportPrivateUsage]
                            db_path, scan, g, reader_identity="local-v3:test:default"
                        )
                    )
                )
                for gen in generations
            ]
            for future in futures:
                future.result()

        assert stat.S_IMODE(db_path.stat().st_mode) == 0o600
        assert Path(f"{db_path}-wal").exists()

    # Exiting cache_use_scope closed pooled handles cleanly (after bound workers returned).
    assert not Path(f"{db_path}-wal").exists()
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert conn.execute("PRAGMA main.user_version").fetchone() == (
            indexer.SOFTSCHEMA_CACHE_SCHEMA_VERSION,
        )
        row = conn.execute("SELECT generation, complete FROM meta WHERE id = 1").fetchone()
        assert row is not None and row[0].startswith("gen-") and row[1] == 1

    # Shared (0644) database is refused by _save and returns None on _load without repairing.
    db_path.chmod(0o644)
    try:
        assert indexer.CollectionIndex._load(db_path) is None  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(PrivateStorageError):
            indexer.CollectionIndex._save(db_path, scan, "gen-shared")  # pyright: ignore[reportPrivateUsage]
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o644
    finally:
        db_path.chmod(0o600)

    # Symlinked database is refused by _save and returns None on _load.
    saved = tmp_path / "external.sqlite"
    db_path.rename(saved)
    db_path.symlink_to(saved)
    assert indexer.CollectionIndex._load(db_path) is None  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(PrivateStorageError):
        indexer.CollectionIndex._save(db_path, scan, "gen-link")  # pyright: ignore[reportPrivateUsage]


# ── A database published whole, or not at all ────────────────────────────────────────────


def _staged(directory: Path) -> list[str]:
    """Everything in *directory* that is not the published database or a lock."""

    return sorted(
        entry.name
        for entry in directory.iterdir()
        if entry.name != "made.sqlite3" and not entry.name.startswith(".maintenance")
    )


def _writes(home: Path, rows: int = 3) -> Any:
    """A build that leaves a whole database of *rows* rows at the path it is given."""

    def build(relative: str) -> bool:
        with contextlib.closing(sqlite3.connect(home / relative)) as db, db:
            db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
            db.executemany("INSERT INTO made VALUES (?)", [(n,) for n in range(rows)])
        return True

    return build


def _rows(database: Path) -> int:
    with contextlib.closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as db:
        return db.execute("SELECT count(*) FROM made").fetchone()[0]


@pytest.fixture
def made(tmp_path: Path) -> tuple[Path, str, Path]:
    """A home, a database's path below it, and the private directory that holds it."""

    home = tmp_path / "home"
    build_empty_home(home)
    ensure_private_directory(home, "made")
    return home, "made/made.sqlite3", home / "made"


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_publishes_the_database_its_build_wrote(
    made: tuple[Path, str, Path],
) -> None:
    """What stands at the path is the whole database, owner-only, and nothing beside it."""

    home, relative, directory = made
    given: list[tuple[str, int, int]] = []

    def build(staged: str) -> bool:
        status = (home / staged).stat()
        given.append((staged, status.st_size, stat.S_IMODE(status.st_mode)))
        assert not (home / relative).exists(), "nothing is published while it is written"
        return _writes(home)(staged)

    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, build) is True

    [(staged, size, mode)] = given
    assert Path(staged).parent.as_posix() == "made" and staged != relative
    assert (size, mode) == (0, 0o600), "the build is given an empty file only its owner reads"
    assert _rows(home / relative) == 3
    assert stat.S_IMODE((home / relative).stat().st_mode) == 0o600
    assert _staged(directory) == []


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_never_replaces_a_database_that_is_there(
    made: tuple[Path, str, Path],
) -> None:
    """A database published first stays, byte for byte, and the build is not run."""

    home, relative, directory = made
    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, _writes(home, rows=1)) is True
    before = _fingerprint(directory)
    ran: list[str] = []

    def build(staged: str) -> bool:
        ran.append(staged)
        return _writes(home, rows=9)(staged)

    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, build) is False
    assert ran == []
    assert _fingerprint(directory) == before

    # One that appears while the build runs is kept too: the rename does not replace.
    (home / relative).unlink()

    def raced(staged: str) -> bool:
        _writes(home, rows=9)(staged)
        _writes(home, rows=1)(relative)
        return True

    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, raced) is False
    assert _rows(home / relative) == 1
    assert _staged(directory) == []


@pytest.mark.parametrize("how", ["declines", "raises", "leaves a journal", "leaves a log"])
@pytest.mark.usefixtures("leases_released")
def test_initialize_from_publishes_nothing_a_build_did_not_finish(
    made: tuple[Path, str, Path], how: str
) -> None:
    """A build that declines, fails, or leaves part of the database outside its file."""

    home, relative, directory = made

    def build(staged: str) -> bool:
        _writes(home)(staged)
        if how == "raises":
            raise OSError("the disk went away")
        if how == "leaves a journal":
            Path(f"{home / staged}-journal").write_bytes(b"half a transaction")
        if how == "leaves a log":
            Path(f"{home / staged}-wal").write_bytes(b"pages not yet in the file")
        return how != "declines"

    if how == "raises":
        with pytest.raises(OSError, match="the disk went away"):
            LOCAL_SQLITE_POOL.initialize_from(home, relative, build)
    else:
        assert LOCAL_SQLITE_POOL.initialize_from(home, relative, build) is False
    assert not (home / relative).exists()
    assert _staged(directory) == []


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_clears_what_a_crashed_call_left_and_nothing_else(
    made: tuple[Path, str, Path], tmp_path: Path
) -> None:
    """Staged files of this database go, a link among them unfollowed; other names stay."""

    home, relative, directory = made
    outside = tmp_path / "outside.sqlite3"
    outside.write_bytes(b"not this cache's")
    left = f".made.sqlite3.{'0' * 16}.staged"
    (directory / left).write_bytes(b"half a database")
    (directory / f"{left}-journal").write_bytes(b"half a transaction")
    (directory / f".made.sqlite3.{'1' * 16}.staged").symlink_to(outside)
    kept = [
        "other.sqlite3",
        f".other.sqlite3.{'0' * 16}.staged",  # another database's
        f".made.sqlite3.{'0' * 15}.staged",  # not a name this stages
        f".made.sqlite3.{'0' * 16}.staged.bak",
    ]
    for name in kept:
        (directory / name).write_bytes(b"kept")
    seen: list[list[str]] = []

    def build(staged: str) -> bool:
        seen.append(_staged(directory))
        return _writes(home)(staged)

    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, build) is True

    [during] = seen
    assert len(set(during) - set(kept)) == 1, "only the file this call stages is beside the target"
    assert _staged(directory) == sorted(kept)
    assert outside.read_bytes() == b"not this cache's"
    assert _rows(home / relative) == 3


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_waits_its_turn_and_then_gives_up(made: tuple[Path, str, Path]) -> None:
    """Held by another, the lock is waited for as long as asked, and nothing is staged."""

    home, relative, directory = made
    with DirLock(directory):
        with pytest.raises(DirLockTimeoutError):
            LOCAL_SQLITE_POOL.initialize_from(home, relative, _writes(home), timeout_s=0.05)
        assert _staged(directory) == []
        assert not (home / relative).exists()
    assert LOCAL_SQLITE_POOL.initialize_from(home, relative, _writes(home), timeout_s=0.05) is True


_PUBLISH_ONCE_WORKER = """
import contextlib, sqlite3, sys
from pathlib import Path
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

home, relative, mine = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3])


def build(staged: str) -> bool:
    with contextlib.closing(sqlite3.connect(home / staged)) as db, db:
        db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO made VALUES (?)", [(mine * 1000 + n,) for n in range(200)])
    return True


print(int(LOCAL_SQLITE_POOL.initialize_from(home, relative, build)))
"""


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_by_several_processes_publishes_one_whole_database(
    made: tuple[Path, str, Path],
) -> None:
    """One process's database stands, whole and alone; the others report that it is not theirs."""

    home, relative, directory = made
    workers = [
        subprocess.Popen(
            [sys.executable, "-c", _PUBLISH_ONCE_WORKER, str(home), relative, str(index)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for index in range(1, 5)
    ]
    results = [(worker.communicate(timeout=45), worker.returncode) for worker in workers]
    assert [code for _, code in results] == [0] * 4, [err for (_, err), _ in results]
    published = [
        index for index, ((out, _), _) in enumerate(results, start=1) if out.strip() == "1"
    ]
    assert len(published) == 1

    with contextlib.closing(sqlite3.connect(f"file:{home / relative}?mode=ro", uri=True)) as db:
        numbers = [n for (n,) in db.execute("SELECT n FROM made ORDER BY n")]
    assert numbers == [published[0] * 1000 + n for n in range(200)]
    assert _staged(directory) == []


# ── A copy the caller keeps ────────────────────────────────────────────────────────────
#
# A database this process does not own is copied to where the caller keeps the copy, as
# of one moment, and is only read. How its owner left it decides how: a quiet one and one
# with a live owner are read in place, and one whose log nobody owns is copied as files.

KEPT_AS = {
    "closed by its owner": "pages",
    "open in its owner, with rows in the log": "pages",
    "left by an owner that was killed, with rows in the log": "files",
}
_ONE_MORE = [("INSERT INTO made VALUES (?)", [100])]


@pytest.fixture
def theirs(tmp_path: Path) -> tuple[Path, str, str]:
    """A home, another owner's database of three rows below it, and an empty file of ours."""

    home = tmp_path / "home"
    build_empty_home(home)
    ensure_private_directory(home, "theirs")
    ensure_private_directory(home, "ours")
    database = home / "theirs/data.sqlite3"
    os.close(os.open(database, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    with contextlib.closing(sqlite3.connect(database)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
        db.executemany("INSERT INTO made VALUES (?)", [(n,) for n in range(3)])
    os.close(open_private_file(home, "ours/copy.sqlite3", os.O_WRONLY | os.O_CREAT | os.O_EXCL))
    return home, "theirs/data.sqlite3", "ours/copy.sqlite3"


@contextlib.contextmanager
def _left(home: Path, relative: str, how: str) -> Generator[list[int]]:
    """The database at *relative* as its owner left it, with the rows it then holds."""

    database = home / relative
    if how == "closed by its owner":
        yield [0, 1, 2]
        return
    with owned_by_another_process(database, _ONE_MORE):
        if how.startswith("open"):
            yield [0, 1, 2, 100]
            return
    yield [0, 1, 2, 100]


def _made(database: Path) -> list[int]:
    """The rows of the database at *database*, as its next opener finds them."""

    with contextlib.closing(sqlite3.connect(database)) as db:
        return [n for (n,) in db.execute("SELECT n FROM made ORDER BY n")]


@pytest.mark.parametrize("how", KEPT_AS)
@pytest.mark.usefixtures("leases_released")
def test_copy_database_keeps_what_the_owner_committed_and_writes_nothing_of_its(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    """Every committed row arrives, the log's among them, whatever the copy's size.

    The bound on a private copy in the temporary folder is one request's, and is not
    this copy's: set below the database, the copy is made all the same.
    """

    home, relative, target = theirs
    if how.startswith("open"):
        require_no_fchown_by_sqlite()  # the copy reads the owner's log through a connection
    monkeypatch.setattr(sqlite_access, "COPY_MAX_BYTES", 100)
    with _left(home, relative, how) as rows:
        before = snapshot(home / "theirs")
        made = LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20)
        after = snapshot(home / "theirs")
        assert made == KEPT_AS[how]
        # A reader of a log its owner has open leaves its mark in the log's index.
        assert set(changed(before, after)) <= ({"data.sqlite3-shm"} if "open" in how else set())
    assert _made(home / target) == rows
    assert stat.S_IMODE((home / target).stat().st_mode) == 0o600


@pytest.mark.usefixtures("leases_released")
def test_a_read_that_may_not_copy_says_the_log_is_unowned(
    theirs: tuple[Path, str, str],
) -> None:
    """Asked to read only in place, the pool copies nothing and says why it cannot read."""

    home, relative, _target = theirs
    with _left(home, relative, "left by an owner that was killed, with rows in the log"):
        before = _fingerprint(home)

        def count(db: sqlite3.Connection) -> int:
            return db.execute("SELECT count(*) FROM made").fetchone()[0]

        with pytest.raises(UnownedLogError):
            LOCAL_SQLITE_POOL.read(home, relative, count, private_copy=False)
        assert LOCAL_SQLITE_POOL.read(home, relative, count) == 4
        assert _fingerprint(home) == before


def _made_in(db: sqlite3.Connection) -> list[int]:
    return [n for (n,) in db.execute("SELECT n FROM made ORDER BY n")]


def _no_copy(*_args: object) -> Path:
    raise AssertionError("a private copy was made of a database to be read where it stands")


# What the index file beside a log nobody owns can hold: SQLite believes none of it.
_INDEX_LEFT = ("as its owner left it", "as it was before the owner's last commit", "empty", "noise")


@pytest.mark.parametrize("index", _INDEX_LEFT)
@pytest.mark.usefixtures("leases_released")
def test_a_log_nobody_owns_is_read_where_it_stands_with_nothing_written_or_copied(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, index: str
) -> None:
    """Asked to, the pool reads what a killed owner committed last, and writes nothing.

    The rows are in the log alone, newer than the database's main file, and nobody has
    the log open. SQLite, told it may not write the log's index, reads the log through
    an index it builds in its own memory, so what the index file holds does not count,
    and no byte beside the database is written, created, or copied. The bound on one
    request's private copy, set here below the database, is not this read's.
    """

    require_no_fchown_by_sqlite()
    home, relative, _target = theirs
    database = home / relative
    shm = Path(f"{database}-shm")
    with owned_by_another_process(database, _ONE_MORE):
        pass
    earlier = shm.read_bytes()
    with owned_by_another_process(database, [("INSERT INTO made VALUES (?)", [101])]):
        pass
    if index == "as it was before the owner's last commit":
        shm.write_bytes(earlier)
    elif index == "empty":
        shm.write_bytes(b"")
    elif index == "noise":
        shm.write_bytes(os.urandom(len(earlier)))
    monkeypatch.setattr(sqlite_access, "COPY_MAX_BYTES", 100)
    monkeypatch.setattr(sqlite_access, "_private_copy", _no_copy)
    before = snapshot(home / "theirs")
    for _ in range(2):
        assert LOCAL_SQLITE_POOL.read(home, relative, _made_in, in_place=True) == [
            0,
            1,
            2,
            100,
            101,
        ]
    assert changed(before, snapshot(home / "theirs")) == []


@pytest.mark.parametrize("why", ["no index file", "an older library"])
@pytest.mark.usefixtures("leases_released")
def test_a_log_that_cannot_be_read_where_it_stands_is_read_from_a_copy_as_before(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """Where SQLite cannot read the log in place, asking for it changes nothing.

    SQLite opens no log without an index file beside it, and a library older than the
    one measured is not asked: the read takes the private copy, a caller that allows
    none hears that the log is unowned, and nothing is created beside the database.
    """

    home, relative, _target = theirs
    copy = sqlite_access._private_copy  # pyright: ignore[reportPrivateUsage]
    copies: list[Path] = []

    def counted(obs: sqlite_access.Observation, scratch: Path) -> Path:
        copies.append(scratch)
        return copy(obs, scratch)

    with _left(home, relative, "left by an owner that was killed, with rows in the log") as rows:
        if why == "no index file":
            os.unlink(f"{home / relative}-shm")
        else:
            oldest = local_sqlite.UNOWNED_LOG_IN_PLACE_MIN_LIBRARY
            monkeypatch.setattr(
                sqlite_access, "library_version", lambda: (*oldest[:2], oldest[2] - 1)
            )
        monkeypatch.setattr(sqlite_access, "_private_copy", counted)
        before = snapshot(home / "theirs")
        assert LOCAL_SQLITE_POOL.read(home, relative, _made_in, in_place=True) == rows
        assert len(copies) == 1
        with pytest.raises(UnownedLogError):
            LOCAL_SQLITE_POOL.read(home, relative, _made_in, in_place=True, private_copy=False)
        assert changed(before, snapshot(home / "theirs")) == []


_ARRIVES = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=0.2)
db.execute("PRAGMA wal_autocheckpoint=0")
db.execute("INSERT INTO made VALUES (200)")
print(*db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone(), flush=True)
if sys.argv[2] == "closes":
    db.close()
print("done", flush=True)
sys.stdin.readline()
"""


@pytest.mark.parametrize("then", ["stays", "closes"])
@pytest.mark.usefixtures("leases_released")
def test_an_owner_that_arrives_during_a_read_in_place_moves_nothing_under_it(
    theirs: tuple[Path, str, str], then: str
) -> None:
    """One read is one moment of the database, whatever an owner that arrives does.

    The owner writes a row, checkpoints, and stays or closes, all while a read is open.
    The read holds the lock a checkpoint needs, so the row goes to the log, no page of
    the main file moves, and the owner's close removes neither the log nor its index:
    the read answers as it began, and no entry beside the database comes or goes. The
    next read then sees a moment of its own.
    """

    home, relative, _target = theirs
    folder = home / "theirs"
    with _left(home, relative, "left by an owner that was killed, with rows in the log") as rows:
        names = sorted(entry.name for entry in folder.iterdir())
        main = (home / relative).read_bytes()
        with LOCAL_SQLITE_POOL.read_connection(home, relative, in_place=True) as db:
            db.execute("BEGIN")
            assert _made_in(db) == rows
            owner = subprocess.Popen(
                [sys.executable, "-c", _ARRIVES, str(home / relative), then],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                assert owner.stdout is not None
                answer = owner.stdout.readline().split()
                assert answer[::2] == ["1", "0"], owner.communicate(timeout=10)
                assert owner.stdout.readline().strip() == "done"
                assert _made_in(db) == rows
                assert (home / relative).read_bytes() == main
                assert sorted(entry.name for entry in folder.iterdir()) == names
                db.execute("ROLLBACK")
                assert _made_in(db) in (rows, [*rows, 200])
            finally:
                owner.kill()
                owner.communicate(timeout=10)
        assert sorted(entry.name for entry in folder.iterdir()) == names
        assert LOCAL_SQLITE_POOL.read(home, relative, _made_in, in_place=True) == [*rows, 200]


def _whole(home: Path) -> bytes:
    """A whole database of nine rows, as bytes."""

    _writes(home, rows=9)("ours/built.sqlite3")
    return (home / "ours/built.sqlite3").read_bytes()


# Every way the pool publishes a whole database at a name, here one of nine rows.
_PUBLISHES: dict[str, Callable[[Path, str], object]] = {
    "ensure_initialized": lambda home, relative: LOCAL_SQLITE_POOL.ensure_initialized(
        home, relative, lambda: _whole(home)
    ),
    "initialize_from": lambda home, relative: LOCAL_SQLITE_POOL.initialize_from(
        home, relative, _writes(home, rows=9)
    ),
    "replace_database": lambda home, relative: LOCAL_SQLITE_POOL.replace_database(
        home, relative, lambda: _whole(home)
    ),
}


@pytest.mark.parametrize("publishes", _PUBLISHES)
@pytest.mark.usefixtures("leases_released")
def test_a_database_published_at_a_name_takes_nothing_of_a_log_left_there(
    theirs: tuple[Path, str, str], publishes: str
) -> None:
    """A log an earlier database left at the name goes before the next is published there.

    The earlier one's owner was killed with rows in its log, and then the database was
    removed and the log was not, as by a process killed between the two. SQLite applies a
    log it finds beside a database to that database, so the new one would answer with
    the earlier one's pages, or be damaged by them.
    """

    home, relative, _ = theirs
    with _left(home, relative, "left by an owner that was killed, with rows in the log"):
        pass
    (home / relative).unlink()
    log = sqlite_access.sidecar(home / relative, "-wal")
    assert log.stat().st_size > sqlite_access.WAL_HEADER_BYTES

    _PUBLISHES[publishes](home, relative)

    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == list(range(9))
    assert _made(home / relative) == list(range(9))


# Another process that, once told to, opens a database by the name it is given (a URI),
# writes row 999 to it in a log, says whether it could, and keeps it open until told again.
_OPENS_BY_THE_NAME = """
import os, sqlite3, sys
os.umask(0o077)
sys.stdin.readline()
try:
    db = sqlite3.connect(sys.argv[1], uri=True, isolation_level=None, timeout=5)
    db.execute("PRAGMA journal_mode = WAL")
    db.execute("CREATE TABLE IF NOT EXISTS made (n INTEGER PRIMARY KEY)")
    db.execute("INSERT INTO made VALUES (999)")
    print("written", flush=True)
except sqlite3.Error:
    print("refused", flush=True)
sys.stdin.readline()
"""


@pytest.mark.parametrize(
    "opens", ["as the pool's writer opens one", "as plain SQLite does, making one if none"]
)
@pytest.mark.parametrize(
    "publishes", ["ensure_initialized", "replace_database"], ids=["an empty file", "a database"]
)
@pytest.mark.usefixtures("leases_released")
def test_what_is_published_in_place_of_a_file_has_no_log_made_beside_that_file(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, publishes: str, opens: str
) -> None:
    """The name goes before its log, so nothing that opens the file meanwhile makes a log.

    Another process opens the file at the name just as its log has gone, writes, and
    stays open. By then the name is free: opened as the pool opens a database there is
    nothing to open, and plain SQLite makes a database of its own, which the publication
    leaves as it is. Its caller is then told that nothing was published
    (:class:`NameTakenError`), so that it writes nothing in the other's database. Before
    2026-12-26 the log went while the file still had the name, the other process made a
    new log for it, and the database published next was read with that log: "database
    disk image is malformed", while the other was open and after.
    """

    home, relative, _ = theirs
    database = home / relative
    if publishes == "ensure_initialized":
        database.write_bytes(b"")
    pools_way = opens.startswith("as the pool's")
    uri = database.as_uri() + ("?mode=rw" if pools_way else "")
    other = subprocess.Popen(
        [sys.executable, "-c", _OPENS_BY_THE_NAME, uri],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert other.stdin is not None and other.stdout is not None
    told: list[str] = []
    remove = type(LOCAL_SQLITE_POOL)._remove_sidecars  # pyright: ignore[reportPrivateUsage]

    def then_another_opens(target: Path) -> None:
        remove(target)
        assert other.stdin is not None and other.stdout is not None
        other.stdin.write("open\n")
        other.stdin.flush()
        told.append(other.stdout.readline().strip())

    try:
        with monkeypatch.context() as watched:
            watched.setattr(
                type(LOCAL_SQLITE_POOL), "_remove_sidecars", staticmethod(then_another_opens)
            )
            if pools_way:
                _PUBLISHES[publishes](home, relative)
            else:
                with pytest.raises(NameTakenError) as taken:
                    _PUBLISHES[publishes](home, relative)
                assert "another program made a file" in str(taken.value.strerror)
                assert str(home) not in str(taken.value)
        found = list(range(9)) if pools_way else [999]
        assert told == (["refused"] if pools_way else ["written"])
        assert _whole_rows(database) == found
    finally:
        other.communicate("close\n", timeout=10)
    assert _whole_rows(database) == found
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == found


@pytest.mark.usefixtures("leases_released")
def test_initialize_from_leaves_the_log_of_a_database_created_during_build_whole(
    made: tuple[Path, str, Path],
) -> None:
    """Sidecars at target are never unlinked once another process creates target during build."""

    home, relative, directory = made
    target = home / relative
    created: list[tuple[str, list[object]]] = [
        ("CREATE TABLE made (n INTEGER PRIMARY KEY)", []),
        ("INSERT INTO made VALUES (?)", [42]),
    ]
    with contextlib.ExitStack() as stack:

        def build(staged: str) -> bool:
            _writes(home, rows=9)(staged)
            os.close(os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            stack.enter_context(owned_by_another_process(target, created))
            return True

        assert LOCAL_SQLITE_POOL.initialize_from(home, relative, build) is False
        assert Path(f"{target}-wal").exists() and Path(f"{target}-shm").exists()
        assert _whole_rows(target) == [42]
    assert _whole_rows(target) == [42]
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == [42]
    assert _staged(directory) == ["made.sqlite3-shm", "made.sqlite3-wal"]


_HOLDS_WAL_WRITE_LOCK = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None)
db.execute("BEGIN IMMEDIATE")
print("ready", flush=True)
sys.stdin.readline()
db.execute("ROLLBACK")
db.close()
"""


@pytest.mark.parametrize("state", ["cold", "hot"])
@pytest.mark.usefixtures("leases_released")
def test_a_bounded_write_gives_up_on_another_processs_lock_at_turn_until(
    theirs: tuple[Path, str, str], state: str
) -> None:
    """A write given turn_until bounds SQLite's lock wait and restores BUSY_TIMEOUT_MS after."""

    home, relative, _target = theirs
    database = home / relative
    if state == "hot":
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (50)")
        )
        holder = subprocess.Popen(
            [sys.executable, "-c", _HOLDS_WAL_WRITE_LOCK, str(database)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            assert holder.stdout is not None and holder.stdin is not None
            assert holder.stdout.readline().strip() == "ready", holder.communicate(timeout=10)
            began = time.monotonic()
            with pytest.raises(sqlite3.OperationalError) as refused:
                LOCAL_SQLITE_POOL.write_transaction(
                    home,
                    relative,
                    lambda db: db.execute("INSERT INTO made VALUES (99)"),
                    turn_until=began + 0.3,
                )
            took = time.monotonic() - began
        finally:
            holder.communicate("\n", timeout=10)
    else:
        with owned_by_another_process(database, _ONE_MORE, reads_held_off=True):
            began = time.monotonic()
            with pytest.raises(sqlite3.OperationalError) as refused:
                LOCAL_SQLITE_POOL.write_transaction(
                    home,
                    relative,
                    lambda db: db.execute("INSERT INTO made VALUES (99)"),
                    turn_until=began + 0.3,
                )
            took = time.monotonic() - began
    assert is_busy_error(refused.value)
    assert took < 2.5

    def read_busy_timeout(db: sqlite3.Connection) -> int:
        row = db.execute("PRAGMA busy_timeout").fetchone()
        assert row is not None
        return int(row[0])

    # After the lock clears, an unbounded write succeeds and the pooled writer keeps BUSY_TIMEOUT_MS.
    assert LOCAL_SQLITE_POOL.write_transaction(home, relative, read_busy_timeout) == BUSY_TIMEOUT_MS
    # A bounded write that succeeds on a pooled connection also restores BUSY_TIMEOUT_MS on exit.
    LOCAL_SQLITE_POOL.write_transaction(
        home,
        relative,
        lambda db: db.execute("INSERT INTO made VALUES (99)"),
        turn_until=time.monotonic() + 0.3,
    )
    assert LOCAL_SQLITE_POOL.write_transaction(home, relative, read_busy_timeout) == BUSY_TIMEOUT_MS
    expected = [0, 1, 2, 50, 99] if state == "hot" else [0, 1, 2, 99, 100]
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == expected


def _whole_rows(database: Path) -> list[int]:
    """The rows of the database at *database*, once SQLite has found it whole."""

    with contextlib.closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        return [n for (n,) in db.execute("SELECT n FROM made ORDER BY n")]


# Build and close the replacement before the reader's retry budget starts. The last
# close checkpoints the bulk rows. On signal, clear the old files and reopen at the
# final name so the last three rows live only in the new owner's log there.
_ANOTHER_TAKES_THE_NAME = """
import os, sqlite3, sys
path, rows = sys.argv[1], int(sys.argv[2])
staged = path + ".staged"
os.close(os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
db = sqlite3.connect(staged, isolation_level=None)
db.execute("PRAGMA journal_mode = WAL")
db.execute("BEGIN")
db.execute("CREATE TABLE bodies (body TEXT)")
db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
db.executemany("INSERT INTO bodies VALUES (?)", [("y" * 900,)] * rows)
db.executemany("INSERT INTO made VALUES (?)", [(n,) for n in range(1000, 1000 + rows - 3)])
db.execute("COMMIT")
db.close()
print("ready", flush=True)
if sys.stdin.readline().strip() != "take":
    sys.exit()
for name in (path, path + "-wal", path + "-shm"):
    if os.path.exists(name):
        os.unlink(name)
os.rename(staged, path)
db = sqlite3.connect(path, isolation_level=None)
db.executemany("INSERT INTO made VALUES (?)", [(n,) for n in range(1000 + rows - 3, 1000 + rows)])
if "rebuilding" in sys.argv:
    # As a process has the log's index while it rebuilds it: nobody else may use the log.
    import fcntl
    index = os.open(path + "-shm", os.O_RDWR)
    for lock in (120, 122):
        fcntl.lockf(index, fcntl.LOCK_EX, 1, lock)
    header = os.pread(index, 96, 0)
    os.pwrite(index, bytes(96), 0)
print("there", flush=True)
sys.stdin.readline()
if "rebuilding" in sys.argv:
    os.pwrite(index, header, 0)
print(db.execute("PRAGMA integrity_check").fetchone()[0], *[row[0] for row in db.execute("SELECT n FROM made")], flush=True)
sys.stdin.readline()
"""


@pytest.mark.parametrize("found", ["an empty database", "an index another process is making"])
@pytest.mark.usefixtures("leases_released")
def test_a_writers_first_open_that_fails_says_why_whatever_it_finds_there(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, found: str
) -> None:
    """The look at the name after the open asks whose the name is, and nothing else.

    A writer may open an empty database, and an index may be seen before it has its
    size. Neither is what went wrong, and neither is a reason to say less than SQLite did.
    """

    home, relative, _ = theirs
    path = home / relative
    if found == "an empty database":
        path.write_bytes(b"")

    def refused(connection: sqlite3.Connection, **kwargs: Any) -> bool:
        if found == "an index another process is making":
            path.with_name(path.name + "-shm").touch(mode=0o600)
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(local_sqlite, "_configure_write_connection", refused)
    with (
        pytest.raises(sqlite3.OperationalError, match="database is locked"),
        LOCAL_SQLITE_POOL.write_connection(home, relative),
    ):
        pytest.fail("the open did not fail")


@pytest.mark.parametrize("how", KEPT_AS)
@pytest.mark.usefixtures("leases_released")
def test_copy_database_refuses_a_database_past_the_callers_bound(
    theirs: tuple[Path, str, str], how: str
) -> None:
    home, relative, target = theirs
    with _left(home, relative, how):
        size = (home / relative).stat().st_size
        with pytest.raises(CopyTooLargeError):
            LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=size - 1)


@pytest.mark.parametrize("how", KEPT_AS)
@pytest.mark.usefixtures("leases_released")
def test_copy_database_applies_no_log_an_earlier_try_left_beside_the_copy(
    theirs: tuple[Path, str, str], tmp_path: Path, how: str
) -> None:
    """What stands beside the target is not the source's, and SQLite would apply it."""

    home, relative, target = theirs
    other = tmp_path / "other.sqlite3"
    with contextlib.closing(sqlite3.connect(other)) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
    with owned_by_another_process(other, [("INSERT INTO made VALUES (?)", [666])]):
        pass
    (home / target).write_bytes(other.read_bytes())
    Path(f"{home / target}-wal").write_bytes(Path(f"{other}-wal").read_bytes())
    assert _made(tmp_path / "other.sqlite3") == [666]

    with _left(home, relative, how) as rows:
        LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20)
    assert _made(home / target) == rows


@pytest.mark.parametrize("how", KEPT_AS)
@pytest.mark.usefixtures("leases_released")
def test_copy_database_says_a_failure_to_write_the_copy_is_not_the_sources(
    theirs: tuple[Path, str, str], how: str
) -> None:
    """A copy that cannot be written is the caller's disk, whatever state the source is in."""

    home, relative, target = theirs
    if how.startswith("open"):
        require_no_fchown_by_sqlite()  # the copy reads the owner's log through a connection
    Path(f"{home / target}-wal").mkdir()  # nothing can be cleared or written under this name
    with _left(home, relative, how):
        before = snapshot(home / "theirs")
        with pytest.raises(CopyTargetError):
            LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20)
        assert set(changed(before, snapshot(home / "theirs"))) <= {"data.sqlite3-shm"}


_NEVER_COMMITTED = [("DELETE FROM made", []), ("INSERT INTO made VALUES (?)", [100])]


@pytest.fixture
def settled(monkeypatch: pytest.MonkeyPatch) -> None:
    """Files written a moment ago count as settled, so a test need not wait a second."""

    monkeypatch.setattr(sqlite_access, "RACY_MTIME_SECONDS", 0.0)


@pytest.mark.usefixtures("leases_released", "settled")
def test_copy_database_gives_what_was_last_committed_when_the_writer_died_in_a_write(
    theirs: tuple[Path, str, str],
) -> None:
    """A journal nobody will ever finish is rolled back in the copy, never where it lies.

    The main file holds pages of a transaction that did not commit, and no read of it
    in place is a moment of the database. Its owner's next start would roll the journal
    back; the copy does the same to itself, and the source keeps every byte, the
    journal among them, for that owner.
    """

    home, relative, target = theirs
    with left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED):
        pass
    before = snapshot(home / "theirs")
    assert "data.sqlite3-journal" in before
    assert LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22) == "files"
    assert _made(home / target) == [0, 1, 2]
    assert not Path(f"{home / target}-journal").exists()
    assert changed(before, snapshot(home / "theirs")) == []


@pytest.mark.usefixtures("leases_released", "settled")
def test_copy_database_takes_nothing_from_under_a_writer_that_is_alive(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A journal with a live writer is that writer's: the copy waits, and is then not made."""

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)
    with left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED):
        before = snapshot(home / "theirs")
        with pytest.raises(ReadRaceError):
            LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22)
        assert changed(before, snapshot(home / "theirs")) == []
    assert (home / target).stat().st_size == 0
    assert not Path(f"{home / target}-journal").exists()


@pytest.mark.usefixtures("leases_released")
def test_copy_database_waits_out_the_moment_a_file_time_cannot_tell_writes_apart(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files that could have been written since they were looked at are not a moment yet.

    A write inside the time a file's clock cannot divide leaves the file's time as it
    was, so a pair written that recently is not known to be unchanged across its copy.
    """

    home, relative, target = theirs
    with left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED):
        pass
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)
    monkeypatch.setattr(sqlite_access, "RACY_MTIME_SECONDS", 3600.0)
    with pytest.raises(ReadRaceError):
        LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22)
    assert (home / target).stat().st_size == 0
    monkeypatch.setattr(sqlite_access, "RACY_MTIME_SECONDS", 0.0)
    assert LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22) == "files"
    assert _made(home / target) == [0, 1, 2]


@pytest.mark.usefixtures("leases_released", "settled")
def test_copy_database_makes_the_copy_again_when_a_journal_changed_under_it(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A journal that is not the one first seen was written meanwhile: that copy is not kept."""

    home, relative, target = theirs
    with left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED):
        pass
    copy = local_sqlite._copy_private_file  # pyright: ignore[reportPrivateUsage]
    journal = Path(f"{home / relative}-journal")
    copies: list[str] = []

    def touched_once(home: Path, source: str, *args: Any, **kwargs: Any) -> None:
        copy(home, source, *args, **kwargs)
        copies.append(source)
        if copies == [relative, f"{relative}-journal"]:
            os.utime(journal, ns=(0, journal.stat().st_mtime_ns - 5_000_000_000))

    monkeypatch.setattr(local_sqlite, "_copy_private_file", touched_once)
    assert LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22) == "files"
    assert len(copies) == 4
    assert _made(home / target) == [0, 1, 2]


@pytest.mark.usefixtures("leases_released", "settled")
def test_copy_database_leaves_alone_a_journal_that_names_another_file(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rolling such a journal back reaches for a file outside the copy, so it is not copied."""

    home, relative, target = theirs
    with left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED):
        pass
    with open(f"{home / relative}-journal", "ab") as journal:
        journal.write(sqlite_access.JOURNAL_MAGIC)
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)
    with pytest.raises(ReadRaceError):
        LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 22)
    assert (home / target).stat().st_size == 0
    assert not Path(f"{home / target}-journal").exists()


def _waited_for_nobody(_seconds: float) -> None:
    raise AssertionError("the read waited, and nobody is at the database")


@pytest.mark.parametrize("asking", [{}, {"private_copy": False}, {"in_place": True}], ids=str)
@pytest.mark.usefixtures("leases_released", "settled")
def test_a_read_of_a_database_its_writer_died_in_does_not_say_it_is_in_use(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, asking: dict[str, Any]
) -> None:
    """A journal whose writer is gone is not waited for, whatever the read asks.

    While the writer lives its database is in use, and a read says so when its tries
    end. Killed, it leaves a journal that only an open that may write rolls back, so no
    wait ends that state: a read says at once that nobody owns the journal, and changes
    nothing. The next write is such an open, and what was last committed is read after it.
    """

    home, relative, _target = theirs
    with monkeypatch.context() as brief:
        brief.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)
        with (
            left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED),
            pytest.raises(ReadRaceError),
        ):
            LOCAL_SQLITE_POOL.read(home, relative, _made_in, **asking)
    before = _fingerprint(home)
    with monkeypatch.context() as waits:
        waits.setattr(local_sqlite, "_sleep_cancelable", _waited_for_nobody)
        with pytest.raises(UnownedLogError):
            LOCAL_SQLITE_POOL.read(home, relative, _made_in, **asking)
    assert _fingerprint(home) == before

    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)")
    )
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in, **asking) == [0, 1, 2, 7]


@pytest.mark.usefixtures("leases_released", "settled")
def test_a_writer_that_ends_as_it_is_looked_for_is_not_taken_for_a_dead_one(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A journal seen, and then no lock, is a commit that ended in between.

    A writer takes its journal away before it lets its lock go. A read that saw the
    first and then no lock reads again, and answers what the writer committed.
    """

    home, relative, _target = theirs
    journal = Path(f"{home / relative}-journal")
    os.close(os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    journal.write_bytes(sqlite_access.JOURNAL_MAGIC)
    asked: list[int] = []

    def ends(main_fd: int) -> bool:
        asked.append(main_fd)
        journal.unlink()
        return False

    monkeypatch.setattr(sqlite_access, "_held_for_writing", ends)
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == [0, 1, 2]
    assert len(asked) == 1


@pytest.mark.usefixtures("leases_released")
def test_a_read_with_no_room_for_its_private_copy_does_not_say_the_database_is_in_use(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The temporary folder's disk is not the database's owner, and no wait for one frees it.

    A stopped server leaves a log that is read from a private copy until this process
    first writes. With no room for that copy a read says so at once, and the write,
    which needs none, is made: from then on the database is read where it stands.
    """

    home, relative, _target = theirs

    def full(_obs: sqlite_access.Observation, _scratch: Path) -> Path:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    with _left(home, relative, "left by an owner that was killed, with rows in the log") as rows:
        monkeypatch.setattr(sqlite_access, "_private_copy", full)
        with monkeypatch.context() as waits:
            waits.setattr(local_sqlite, "_sleep_cancelable", _waited_for_nobody)
            with pytest.raises(UnownedLogError) as told:
                LOCAL_SQLITE_POOL.read(home, relative, _made_in)
        assert told.value.errno == errno.ENOSPC
        LOCAL_SQLITE_POOL.write_transaction(
            home,
            relative,
            lambda db: db.execute("INSERT INTO made VALUES (7)"),
            admit_write=lambda _db: None,
        )
        assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == sorted([*rows, 7])


@pytest.mark.usefixtures("leases_released")
def test_copy_database_makes_the_copy_again_when_the_source_changed_under_it(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files copied while their owner wrote are no moment of the database: not kept.

    The copy is made again, and a source that changes under every try is said to be in
    use, with nothing left that a later opener would take for the database.
    """

    home, relative, target = theirs
    look = local_sqlite._reobserve_fast  # pyright: ignore[reportPrivateUsage]
    looks: list[int] = []

    def changed_once(path: Path) -> sqlite_access.Observation | None:
        looks.append(1)
        return None if len(looks) == 1 else look(path)

    with _left(home, relative, "left by an owner that was killed, with rows in the log") as rows:
        monkeypatch.setattr(local_sqlite, "_reobserve_fast", changed_once)
        assert LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20) == "files"
        assert len(looks) == 2
        assert _made(home / target) == rows

        monkeypatch.setattr(local_sqlite, "_reobserve_fast", lambda _path: None)
        monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)
        with pytest.raises(ReadRaceError):
            LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20)


# ── One thread at a time at a database the pool keeps no connection to ───────────────
#
# Looking at a database's files opens and closes descriptors on them, and closing any
# descriptor of a file drops every lock the process holds on that file, SQLite's among
# them. A read beside a live owner counts on those locks: they keep the owner's
# checkpoint from moving pages the read has yet to fetch. So the looks one process takes
# at a database it has not written take turns.

# An owner with a table of its own in the log and nothing of `made` there, so that a read
# begun now fetches `made` from the main file. Asked, it commits a row to `made` and
# checkpoints as far as the readers it can see allow.
_AT_WORK = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=0.2)
assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
db.execute("PRAGMA wal_autocheckpoint=0")
db.execute("CREATE TABLE beside (n)")
print("ready", flush=True)
sys.stdin.readline()
db.execute("INSERT INTO made VALUES (100)")
print(*db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone(), flush=True)
sys.stdin.readline()
"""


def _copied(home: Path, relative: str, target: str) -> list[int]:
    LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20)
    return _made(home / target)


def _exported(home: Path, relative: str, _target: str) -> list[int]:
    destination = home.parent / "exported.sqlite3"
    LOCAL_SQLITE_POOL.export_snapshot(home, relative, destination)
    return _made(destination)


def _written(home: Path, relative: str, _target: str) -> list[int]:
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)")
    )
    return LOCAL_SQLITE_POOL.read(home, relative, _made_in)


# Every look the pool takes at a database it keeps no connection to, with the rows found.
_LOOKS: dict[str, Callable[[Path, str, str], list[int]]] = {
    "a read": lambda home, relative, _target: LOCAL_SQLITE_POOL.read(home, relative, _made_in),
    "a copy": _copied,
    "a snapshot": _exported,
}
# Every use of a database through the pool. A write leaves row 7, and its connection is
# the pool's from then on: opening it is a look at the files too.
_USES: dict[str, Callable[[Path, str, str], list[int]]] = {**_LOOKS, "a write": _written}


def _written_once_admitted(home: Path, relative: str, _target: str) -> list[int]:
    def admit(db: sqlite3.Connection) -> None:
        _made_in(db)

    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)"), admit_write=admit
    )
    return LOCAL_SQLITE_POOL.read(home, relative, _made_in)


# Every connection the pool opens on a database by its name while that has a log, by what
# has it opened. The log has a live owner, but where it says otherwise.
_OF_NOBODYS = "a read, where it stands, of a log nobody owns"
_OPENS: dict[str, Callable[[Path, str, str], list[int]]] = {
    **_LOOKS,
    _OF_NOBODYS: lambda home, relative, _target: LOCAL_SQLITE_POOL.read(
        home, relative, _made_in, in_place=True
    ),
    "a write": _written,
    "what a write shows its caller first": _written_once_admitted,
    "a read once this process has written": _LOOKS["a read"],
}


def _if_pooled(opens: str, home: Path, relative: str) -> None:
    """Leave the pool a writing connection, and none to read with, where *opens* is of those."""

    if opens == "a read once this process has written":
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (8)")
        )


def _as_a_connection_is_first_used(
    monkeypatch: pytest.MonkeyPatch, database: Path, act: Callable[[], None]
) -> list[str]:
    """Run *act* once, when the next connection to *database* begins its first statement.

    The connection is open by then, and SQLite has not looked for the database's log.
    What is answered holds that statement from then on.
    """

    connect = sqlite3.connect
    began: list[str] = []

    def connects(target: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        connection = connect(target, *args, **kwargs)
        if str(target).startswith(database.as_uri()):

            def begins(statement: str) -> None:
                if not began:
                    began.append(statement)
                    act()

            connection.set_trace_callback(begins)
        return connection

    monkeypatch.setattr(sqlite3, "connect", connects)
    return began


@contextlib.contextmanager
def _ready_to_take_the_name(
    database: Path, rows: int, *how: str
) -> Generator[tuple[Callable[[], None], subprocess.Popen[str]]]:
    """Return the signal to replace *database* and the process that keeps its replacement open."""

    other = subprocess.Popen(
        [sys.executable, "-c", _ANOTHER_TAKES_THE_NAME, str(database), str(rows), *how],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout is not None and other.stdin is not None
        answers, asks = other.stdout, other.stdin
        assert answers.readline() == "ready\n", other.communicate(timeout=10)

        def take_name() -> None:
            asks.write("take\n")
            asks.flush()
            assert answers.readline() == "there\n", other.communicate(timeout=10)

        yield take_name, other
    finally:
        other.kill()
        other.communicate(timeout=10)


@pytest.mark.parametrize(
    "tables",
    [
        pytest.param(0, id="read as one with the new one's log"),
        # Their root pages are past the end the new one's log names.
        pytest.param(60, id="read as damaged"),
    ],
)
@pytest.mark.parametrize("opens", _OPENS)
@pytest.mark.usefixtures("leases_released")
def test_a_database_replaced_as_a_connection_to_it_is_first_used_is_not_read_with_the_new_ones_log(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, opens: str, tables: int
) -> None:
    """A database goes with its own log only, whatever another process does meanwhile.

    SQLite finds a log by name, at a connection's first use of the database. Here another
    process clears the store and fills it again when the connection is open and has not
    been used. The use sees that and starts over, with the new database; a snapshot says
    that the database was replaced, and one made again is of the new one. Before
    2026-12-26 all but the read of a log nobody owns went on with the earlier database and
    the new one's log. A read answered from the two as one, or said the database is
    damaged, and a write went into that log or had its caller replace the new database for
    a damaged one.
    """

    home, relative, target = theirs
    how = "left by an owner that was killed" if opens == _OF_NOBODYS else "open in its owner"
    how += ", with rows in the log"
    rows = 90
    new = list(range(1000, 1000 + rows))
    with contextlib.closing(sqlite3.connect(home / relative)) as db, db:
        for n in range(tables):
            db.execute(f"CREATE TABLE more_{n} (n INTEGER)")
    with _ready_to_take_the_name(home / relative, rows) as (take_name, owner):
        with _left(home, relative, how):
            _if_pooled(opens, home, relative)
            with monkeypatch.context() as staged:
                began = _as_a_connection_is_first_used(staged, home / relative, take_name)
                if opens == "a snapshot":
                    with pytest.raises(PrivateStorageError) as refused:
                        _OPENS[opens](home, relative, target)
                    assert refused.value.replaced
                found = _OPENS[opens](home, relative, target)
            assert began, "no connection was opened where this test stages one"
        written = [7] if opens in ("a write", "what a write shows its caller first") else []
        assert found == [*written, *new]
        told, _ = owner.communicate("look\n", timeout=20)
        assert told.split() == ["ok", *map(str, [*written, *new])]


@pytest.mark.usefixtures("leases_released")
def test_a_database_that_takes_the_name_before_a_writer_opens_it_is_not_changed(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whose the name is, is asked before a writing connection's first use as well.

    A writer opens by name the database it has just admitted, and another process can
    have put another there by then: here a newer release's, which the writer is to leave
    as it is. The first use makes a database one that has a log. Asked only after that,
    the writer would have changed the database it then refuses.
    """

    home, relative, _target = theirs
    database, newer = home / relative, home / "theirs/newer.sqlite3"
    with contextlib.closing(sqlite3.connect(newer)) as db, db:
        db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
        db.execute("PRAGMA user_version=9")
    newer.chmod(0o600)
    whole = newer.read_bytes()
    connect = sqlite3.connect

    def connects(target: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        if target == f"{database.as_uri()}?mode=rw" and newer.exists():
            newer.replace(database)
        return connect(target, *args, **kwargs)

    def admit(db: sqlite3.Connection) -> None:
        if db.execute("PRAGMA user_version").fetchone() != (0,):
            raise ValueError("a newer release wrote it")

    monkeypatch.setattr(sqlite3, "connect", connects)
    with pytest.raises(ValueError, match="a newer release"):
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)"), admit_write=admit
        )
    assert not newer.exists(), "the writer opened no connection where this test stages one"
    assert database.read_bytes() == whole
    assert not any(os.path.lexists(f"{database}{suffix}") for suffix in ("-wal", "-shm"))


@pytest.mark.parametrize("still_there", ["-shm", "-wal", None])
@pytest.mark.parametrize("opens", _OPENS)
@pytest.mark.usefixtures("leases_released")
def test_a_database_removed_as_a_connection_to_it_is_first_used_is_said_to_be_gone(
    theirs: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    opens: str,
    still_there: str | None,
) -> None:
    """A use that meets another process's clear says that there is no database.

    That is so however far the clear is with what stands beside it. SQLite itself says
    "disk I/O error" then, which a refresh once logged of a store that was being reset.
    """

    home, relative, target = theirs

    def another_clears() -> None:
        for suffix in {"", "-wal", "-shm"} - {still_there}:
            Path(f"{home / relative}{suffix}").unlink()

    with _ready_to_take_the_name(home / relative, 10) as (take_name, owner):
        take_name()
        if opens == _OF_NOBODYS:
            owner.kill()
            owner.wait(10)
        _if_pooled(opens, home, relative)
        with monkeypatch.context() as staged:
            began = _as_a_connection_is_first_used(staged, home / relative, another_clears)
            with pytest.raises(FileNotFoundError):
                _OPENS[opens](home, relative, target)
        assert began, "no connection was opened where this test stages one"


@pytest.mark.usefixtures("leases_released")
def test_a_writer_that_could_not_open_a_replaced_database_leaves_the_new_ones_log(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Closing a connection that came to nothing does nothing to what is at the name now.

    SQLite checkpoints a database's log and deletes it, by name, as the last connection to
    it closes. It looks first whether the database is still at its name, but not for a
    connection whose first transaction failed. Here another process puts a new database
    there, and our writer's first transaction fails on its log's index, which it is
    rebuilding. When it is done it is killed. The log then holds the only copy of its
    last rows, and our writer, starting over, finds them.
    """

    home, relative, target = theirs
    rows = 10  # with many, SQLite would refuse that checkpoint for the size of the old file
    new = list(range(1000, 1000 + rows))
    monkeypatch.setattr(local_sqlite, "BUSY_TIMEOUT_MS", 50)
    look = local_sqlite._stat_path
    with _ready_to_take_the_name(home / relative, rows, "rebuilding") as (take_name, owner):
        began = _as_a_connection_is_first_used(monkeypatch, home / relative, take_name)

        def killed_by_now(path: Path) -> Any:
            if began and owner.returncode is None:
                assert owner.stdin is not None and owner.stdout is not None
                owner.stdin.write("look\n")
                owner.stdin.flush()
                assert owner.stdout.readline().split() == ["ok", *map(str, new)]
                owner.kill()
                owner.wait(10)
            return look(path)

        monkeypatch.setattr(local_sqlite, "_stat_path", killed_by_now)
        found = _written(home, relative, target)
        assert began, "no connection was opened where this test stages one"
        # SQLite swallows trace callback errors if the owner exits while rebuilding the index.
        assert owner.returncode == -signal.SIGKILL
    assert found == [7, *new]


def _in_a_thread(answers: dict[str, Any], name: str, act: Callable[[], object]) -> threading.Thread:
    """Start a thread of this test's scope that leaves what *act* answers or raises at *name*."""

    def run() -> None:
        try:
            answers[name] = act()
        except BaseException as exc:
            answers[name] = exc

    thread = threading.Thread(target=bound_cache_worker(run), name=name, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize(
    ("second", "meanwhile"),
    [(use, asked) for use in _USES for asked in ("nothing else", "the pool is asked to close it")],
)
@pytest.mark.usefixtures("leases_released")
def test_a_read_is_one_moment_whatever_else_its_process_looks_at_meanwhile(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, second: str, meanwhile: str
) -> None:
    """A read beside a live owner answers as of when it began, with a second look under way.

    The read begins, and has yet to fetch the table it will answer with. Another thread
    then looks at the database, the owner commits a row to that table and checkpoints,
    and the read fetches the table. It answers without the row: the owner's checkpoint
    left that page in the log, because the read's locks were still held. The second
    look, made once the read is done, finds the row. A close of the database asked for
    in between changes none of it: it waits for the read, and the second look for it.
    Before 2026-12-26 a writer's first open that came after such a close did not wait.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)  # the test is no race
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
    reading, go = threading.Event(), threading.Event()
    answers: dict[str, Any] = {}

    def held(db: sqlite3.Connection) -> list[int]:
        db.execute("BEGIN")
        db.execute("SELECT count(*) FROM beside").fetchone()
        reading.set()
        assert go.wait(30)
        return _made_in(db)

    owner = subprocess.Popen(
        [sys.executable, "-c", _AT_WORK, str(home / relative)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    threads: list[threading.Thread] = []
    try:
        assert owner.stdout is not None and owner.stdin is not None
        assert owner.stdout.readline().strip() == "ready", owner.communicate(timeout=10)
        read = lambda: LOCAL_SQLITE_POOL.read(home, relative, held)
        threads.append(_in_a_thread(answers, "first", read))
        try:
            assert reading.wait(10), answers
            if meanwhile == "the pool is asked to close it":
                close = lambda: LOCAL_SQLITE_POOL.close_database(home, relative)
                threads.append(_in_a_thread(answers, "close", close))
                threads[-1].join(0.2)  # long enough to have begun; it ends with the read
            look = lambda: _USES[second](home, relative, target)
            threads.append(_in_a_thread(answers, "second", look))
            threads[-1].join(0.5)  # long enough to have looked, were it not waiting its turn
            owner.stdin.write("\n")
            owner.stdin.flush()
            assert len(owner.stdout.readline().split()) == 3, owner.communicate(timeout=10)
        finally:
            go.set()
            for thread in threads:
                thread.join(10)
    finally:
        owner.kill()
        owner.communicate(timeout=10)
    assert not any(thread.is_alive() for thread in threads)
    assert answers.pop("close", None) is None
    found = [0, 1, 2, 7, 100] if second == "a write" else [0, 1, 2, 100]
    assert answers == {"first": [0, 1, 2], "second": found}


@pytest.mark.usefixtures("leases_released")
def test_a_read_its_owner_holds_off_gives_up_saying_what_held_it_up(
    theirs: tuple[Path, str, str],
) -> None:
    """A read that gave up keeps what stopped its last try, as its cause and in its words.

    The owner holds the lock that every read of another process takes first, and changes
    nothing. So the error, and the log line made of it, names that lock and not a change,
    and SQLite's own error is still in its chain.
    """

    home, relative, _target = theirs
    with (
        owned_by_another_process(home / relative, _ONE_MORE, reads_held_off=True),
        pytest.raises(ReadRaceError) as gave_up,
    ):
        LOCAL_SQLITE_POOL.read(home, relative, _made_in, turn_until=time.monotonic())
    last = gave_up.value.__cause__
    assert isinstance(last, local_sqlite._RetryableReadError)  # pyright: ignore[reportPrivateUsage]
    assert str(gave_up.value).endswith(str(last))
    busy = last.__cause__
    assert isinstance(busy, sqlite3.OperationalError)
    assert busy.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY


@pytest.mark.parametrize("second", _LOOKS)
@pytest.mark.usefixtures("leases_released")
def test_a_look_that_cannot_have_its_turn_says_the_database_is_in_use(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, second: str
) -> None:
    """The wait for a turn ends, and a look that gave up holds nothing up afterwards.

    A read that its database's owner holds up would otherwise hold every later look of
    the process behind it, one after another. Once the first is done the database is
    read again, and written: a look that gave up is no longer counted among the reads a
    writer's first open waits for.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.2)
    reading, done = threading.Event(), threading.Event()
    answers: dict[str, Any] = {}

    def held(db: sqlite3.Connection) -> list[int]:
        reading.set()
        assert done.wait(30)
        return _made_in(db)

    first = _in_a_thread(answers, "first", lambda: LOCAL_SQLITE_POOL.read(home, relative, held))
    try:
        assert reading.wait(10), answers
        with pytest.raises(ReadRaceError):
            _LOOKS[second](home, relative, target)
    finally:
        done.set()
        first.join(10)
    assert answers == {"first": [0, 1, 2]}
    assert _LOOKS[second](home, relative, target) == [0, 1, 2]

    def write() -> list[int]:
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)")
        )
        return LOCAL_SQLITE_POOL.read(home, relative, _made_in)

    _in_a_thread(answers, "writer", write).join(10)
    assert answers.get("writer") == [0, 1, 2, 7]


# Checkpoints the database named so that its log can begin anew, and says 1 where another
# process's read of it is in the way.
_CHECKPOINTS = """
import sqlite3, sys
db = sqlite3.connect(sys.argv[1], isolation_level=None, timeout=0)
print(db.execute("PRAGMA wal_checkpoint(RESTART)").fetchone()[0])
"""


@pytest.mark.parametrize("looks", _LOOKS)
@pytest.mark.usefixtures("leases_released")
def test_a_look_inside_a_read_on_one_thread_is_refused_and_the_read_keeps_its_locks(
    theirs: tuple[Path, str, str], looks: str
) -> None:
    """A thread's own second look would rob the read it has open as another thread's would.

    So it is refused, and before it looks: a checkpoint in another process still finds
    the read in its way. Before 2026-12-26 the look was made, and left the read around it
    no lock at all.
    """

    home, relative, target = theirs

    def in_the_way() -> str:
        asked = [sys.executable, "-c", _CHECKPOINTS, str(home / relative)]
        return subprocess.run(asked, capture_output=True, text=True, timeout=20).stdout.strip()

    def outer(db: sqlite3.Connection) -> tuple[list[int], str]:
        db.execute("BEGIN")
        rows = _made_in(db)
        with pytest.raises(NestedUseError):
            _LOOKS[looks](home, relative, target)
        return rows, in_the_way()

    with _left(home, relative, "open in its owner, with rows in the log") as rows:
        assert LOCAL_SQLITE_POOL.read(home, relative, outer) == (rows, "1")
        assert in_the_way() == "0"


@pytest.mark.usefixtures("leases_released")
def test_a_read_that_meets_the_pool_closing_its_connection_reads_the_database(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A database closed a moment ago is there, and is read, with no look outside a turn.

    The read comes for a database this process has written, just before the pool has a
    connection to it, and finds one when it goes to count itself among the reads with
    none. The pool closes that connection before the read can use it. The read starts
    over and answers.
    """

    home, relative, _target = theirs
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)")
    )
    pool = type(LOCAL_SQLITE_POOL)
    lookup, enter = pool._lookup_slot, pool._enter_ephemeral_read  # pyright: ignore[reportPrivateUsage]
    staged: list[str] = []

    def not_yet(self: Any, home: Path, relative_path: str) -> Any:
        if not staged:
            staged.append("the read came before the connection")
            return None
        return lookup(self, home, relative_path)

    def then_closed(self: Any, home: Path, relative_path: str, until: float | None) -> Any:
        slot = enter(self, home, relative_path, until)
        if slot is None and len(staged) == 1:
            staged.append("the connection was closed under the read")
            self.close_database(home, relative_path)
        return slot

    monkeypatch.setattr(pool, "_lookup_slot", not_yet)
    monkeypatch.setattr(pool, "_enter_ephemeral_read", then_closed)
    assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == [0, 1, 2, 7]
    assert len(staged) == 2


# ── One slot for a database until its connections are closed ─────────────────────────────

# A pooled connection counts on its locks as a read with none does, and for more: a writer
# robbed of its lock on the log shares the log with another process's writer. So nothing
# of the process looks at a database's files from the pool's first connection to it until
# the pool has closed its last, and a use that arrives while the pool is closing the
# database waits for that.

# Another process beside a database this process has open. Asked "held", it says whether
# a live connection holds the log's index, which is what this product asks before it
# takes a log for one nobody owns. Asked anything else, it says whether a write could
# begin there now.
_BESIDE = """
import sqlite3, sys
from pathlib import Path
from metabrowser import sqlite_access

database = Path(sys.argv[1])
print("ready", flush=True)
for asked in sys.stdin:
    if asked.strip() == "held":
        index = sqlite_access.sidecar(database, "-shm")
        print("held" if sqlite_access._shm_in_use(index) else "free", flush=True)
        continue
    db = sqlite3.connect(database, isolation_level=None, timeout=0)
    try:
        db.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as error:
        print("busy" if "locked" in str(error) else repr(error), flush=True)
    else:
        db.execute("ROLLBACK")
        print("began", flush=True)
    finally:
        db.close()
"""


@contextlib.contextmanager
def _beside(database: Path) -> Generator[Callable[[str], str]]:
    """Another process beside *database* (:data:`_BESIDE`), and how to ask it."""

    other = subprocess.Popen(
        [sys.executable, "-W", "ignore::DeprecationWarning", "-c", _BESIDE, str(database)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert other.stdout is not None and other.stdin is not None
        answers, asks = other.stdout, other.stdin
        assert answers.readline().strip() == "ready", other.communicate(timeout=10)

        def ask(what: str) -> str:
            asks.write(what + "\n")
            asks.flush()
            return answers.readline().strip()

        yield ask
    finally:
        other.kill()
        other.communicate(timeout=10)


@contextlib.contextmanager
def _held_open(
    answers: dict[str, Any], name: str, use: Callable[[Callable[[sqlite3.Connection], None]], Any]
) -> Generator[threading.Event]:
    """A thread named *name* with a use of a database open from here until the block ends.

    *use* is given what to run on the connection. The block is given the event that says
    the use has its connection, which it may have yet to wait for.
    """

    there, go = threading.Event(), threading.Event()

    def held(_db: sqlite3.Connection) -> None:
        there.set()
        assert go.wait(40)

    thread = _in_a_thread(answers, name, lambda: use(held))
    try:
        yield there
    finally:
        go.set()
        thread.join(10)
    assert not thread.is_alive()


def _writing(home: Path, relative: str, answers: dict[str, Any]) -> Any:
    """A thread with a write of the database open, row 50 written and not yet committed."""

    def use(held: Callable[[sqlite3.Connection], None]) -> None:
        def write(db: sqlite3.Connection) -> None:
            db.execute("INSERT INTO made VALUES (50)")
            held(db)

        LOCAL_SQLITE_POOL.write_transaction(home, relative, write)

    return _held_open(answers, "the writer", use)


def _reading(home: Path, relative: str, answers: dict[str, Any]) -> Any:
    """A thread with a read of the database open."""

    return _held_open(
        answers, "the reader", lambda held: LOCAL_SQLITE_POOL.read(home, relative, held)
    )


def _stopped(
    monkeypatch: pytest.MonkeyPatch, step: str, who: str
) -> tuple[threading.Event, threading.Event]:
    """Stop the thread named *who* as it first comes to *step*.

    A function of the pool's module, or with a dot before it a step of the pool itself
    that takes no pool. Says when the thread is there, and is told when it may go on.
    """

    owner: Any = type(LOCAL_SQLITE_POOL) if step.startswith(".") else local_sqlite
    real = getattr(owner, step.removeprefix("."))
    there, go = threading.Event(), threading.Event()

    def stopped(*args: Any, **kwargs: Any) -> Any:
        if threading.current_thread().name == who and not there.is_set():
            there.set()
            assert go.wait(40)
        return real(*args, **kwargs)

    replacement = staticmethod(stopped) if step.startswith(".") else stopped
    monkeypatch.setattr(owner, step.removeprefix("."), replacement)
    return there, go


def _in_line(monkeypatch: pytest.MonkeyPatch, who: str) -> threading.Event:
    """Says when the thread named *who* has come for its turn, which it then waits for."""

    there, go = _stopped(monkeypatch, "._take_turn", who)
    go.set()  # it is the turn that holds the thread, and nothing here
    return there


def _first_open_waits(home: Path, relative: str) -> bool:
    """Whether a writer's first open of the database is waiting for the looks it counts."""

    slot = LOCAL_SQLITE_POOL._lookup_slot(home, relative)  # pyright: ignore[reportPrivateUsage]
    return slot is not None and slot.writer_opening and slot.ephemeral_reads > 0


def _comes(condition: Callable[[], bool]) -> bool:
    """Whether *condition* comes to hold within ten seconds, asked every few milliseconds."""

    until = time.monotonic() + 10.0
    while not condition():
        if time.monotonic() >= until:
            return False
        time.sleep(0.005)
    return True


def _rows_after(*written: int) -> list[int]:
    return sorted({0, 1, 2, *written})


@pytest.mark.parametrize("arrives", _USES)
@pytest.mark.usefixtures("leases_released")
def test_a_writer_keeps_its_lock_while_the_pool_waits_to_close_its_database(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, arrives: str
) -> None:
    """A use that arrives while a close waits for a writer waits too, and looks at nothing.

    The writer has a transaction open, so no other process can begin one. The pool is
    asked to close the database, which waits for the writer, and then another use of
    the database arrives. Another process still cannot begin a write: the use waited
    for the close, and did not look at the files under the writer. Before 2026-12-26 it
    was given a slot of its own at once, looked, and took the writer's lock with it.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # the test is no race
    answers: dict[str, Any] = {}
    threads: list[threading.Thread] = []
    with _beside(home / relative) as ask, _writing(home, relative, answers) as writing:
        assert writing.wait(10), answers
        assert ask("begin") == "busy"
        close = lambda: LOCAL_SQLITE_POOL.close_database(home, relative)
        threads.append(_in_a_thread(answers, "the close", close))
        threads[-1].join(0.2)  # long enough to have begun; it ends with the write
        use = lambda: _USES[arrives](home, relative, target)
        threads.append(_in_a_thread(answers, "the use", use))
        threads[-1].join(0.5)  # long enough to have looked, were it not waiting
        assert ask("begin") == "busy"
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    found = _rows_after(50, 7) if arrives == "a write" else _rows_after(50)
    assert answers == {"the writer": None, "the close": None, "the use": found}


@pytest.mark.usefixtures("leases_released")
def test_a_write_that_waited_for_the_writers_lock_as_a_close_began_waits_for_the_close(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write let in before a close began asks again once it has the writer's lock.

    It waits for that lock behind another thread's write, and meanwhile a close begins
    and waits for that write too. When the write ends, both go on; here the close is held
    before its turn, so the waiting write has the lock while the slot is being closed. It
    waits for the close, and is made through the database's next slot. Were it to go on
    with the pooled connection, the close would shut that under it, and its rows would
    not be committed ("Cannot operate on a closed database").
    """

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # the test is no race
    pool = type(LOCAL_SQLITE_POOL)
    at_the_lock, held_up = threading.Event(), threading.Event()
    take_lock, wait = pool._acquire_lock_cancelable, pool._wait  # pyright: ignore[reportPrivateUsage]

    def takes_lock(self: Any, lock: threading.Lock, *args: Any, **kwargs: Any) -> None:
        if threading.current_thread().name == "the second write":
            at_the_lock.set()
        take_lock(self, lock, *args, **kwargs)

    def waits(slot: Any, ready: Callable[[Any], bool], *args: Any, **kwargs: Any) -> None:
        not_closing = local_sqlite._DatabaseSlot.not_closing  # pyright: ignore[reportPrivateUsage]
        if threading.current_thread().name == "the second write" and ready is not_closing:
            held_up.set()
        wait(slot, ready, *args, **kwargs)

    monkeypatch.setattr(pool, "_acquire_lock_cancelable", takes_lock)
    monkeypatch.setattr(pool, "_wait", staticmethod(waits))
    before_its_turn, go = _stopped(monkeypatch, "._take_turn", "the close")
    closed = threading.Event()
    written_through: list[object] = []

    def second() -> list[int]:
        def write(db: sqlite3.Connection) -> None:
            db.execute("INSERT INTO made VALUES (7)")
            written_through.append(LOCAL_SQLITE_POOL._lookup_slot(home, relative))  # pyright: ignore[reportPrivateUsage]
            held_up.set()  # it goes on, and the close is to come under it
            assert closed.wait(10)
            db.execute("INSERT INTO made VALUES (8)")

        LOCAL_SQLITE_POOL.write_transaction(home, relative, write)
        return LOCAL_SQLITE_POOL.read(home, relative, _made_in)

    def close() -> None:
        try:
            LOCAL_SQLITE_POOL.close_database(home, relative)
        finally:
            closed.set()

    answers: dict[str, Any] = {}
    with _writing(home, relative, answers) as writing:
        assert writing.wait(10), answers
        slot = LOCAL_SQLITE_POOL._lookup_slot(home, relative)  # pyright: ignore[reportPrivateUsage]
        assert slot is not None
        writes = _in_a_thread(answers, "the second write", second)
        assert at_the_lock.wait(10), answers
        closes = _in_a_thread(answers, "the close", close)
        assert _comes(lambda: slot.closing), answers
    assert before_its_turn.wait(10), answers
    assert held_up.wait(10), answers
    go.set()
    for thread in (closes, writes):
        thread.join(10)
    assert not closes.is_alive() and not writes.is_alive()
    assert answers == {
        "the writer": None,
        "the close": None,
        "the second write": _rows_after(50, 7, 8),
    }
    assert slot.closed and written_through and written_through[0] is not slot


@pytest.mark.parametrize("arrives", _USES)
@pytest.mark.usefixtures("leases_released")
def test_nothing_looks_at_a_database_whose_connections_the_pool_is_closing(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, arrives: str
) -> None:
    """A use that arrives while the pool closes a connection waits until it is closed.

    A connection being closed still holds the log's index, and closing it is where the
    log is checkpointed and removed: a look at the files then drops the locks that is
    done under. So another process finds the index held for as long as the close takes,
    whatever arrives. Before 2026-12-26 the database was given another slot before the
    connections of the first were closed, and a use that came then looked at once.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # the test is no race
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (50)")
    )
    there, go = _stopped(monkeypatch, "_close_writer_cleanly", "the close")
    answers: dict[str, Any] = {}
    threads: list[threading.Thread] = []
    with _beside(home / relative) as ask:
        close = lambda: LOCAL_SQLITE_POOL.close_database(home, relative)
        threads.append(_in_a_thread(answers, "the close", close))
        try:
            assert there.wait(10), answers
            assert ask("held") == "held"
            use = lambda: _USES[arrives](home, relative, target)
            threads.append(_in_a_thread(answers, "the use", use))
            threads[-1].join(0.5)  # long enough to have looked, were it not waiting
            assert ask("held") == "held"
        finally:
            go.set()
            for thread in threads:
                thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    found = _rows_after(50, 7) if arrives == "a write" else _rows_after(50)
    assert answers == {"the close": None, "the use": found}


# Where a look at a database's files is stopped: the step of the pool it has come to.
_LOOK_STOPPED = {
    "as it looks at the files": "_observe_cold_under_private_directory",
    "in line for its turn": "._take_turn",
}


@pytest.mark.parametrize("stopped", _LOOK_STOPPED)
@pytest.mark.parametrize("looks", _LOOKS)
@pytest.mark.usefixtures("leases_released")
def test_a_writers_first_open_waits_for_a_look_at_the_files(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, looks: str, stopped: str
) -> None:
    """A writer opens the pool's first connection only once no look is under way.

    A read, a copy or a snapshot is stopped as it looks at the files, or before that,
    in line for its turn at them, and a write comes whose connection would be the
    pool's first. It waits for the look. So when the look goes on, no connection of the
    process is on the files it opens and closes, and the writer that follows has its
    lock: another process cannot begin a write under it. Before 2026-12-26 a snapshot
    was not among the looks a writer waits for.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # the test is no race
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)
    there, go = _stopped(monkeypatch, _LOOK_STOPPED[stopped], "the look")
    answers: dict[str, Any] = {}
    with _beside(home / relative) as ask:
        look = _in_a_thread(answers, "the look", lambda: _LOOKS[looks](home, relative, target))
        try:
            assert there.wait(10), answers
            with _writing(home, relative, answers) as writing:
                # Until the writer waits for the look, or has opened in spite of it.
                assert _comes(lambda: writing.is_set() or _first_open_waits(home, relative))
                go.set()
                assert writing.wait(10), answers
                look.join(10)
                assert ask("begin") == "busy"
        finally:
            go.set()
            look.join(10)
    assert not look.is_alive()
    assert answers == {"the look": [0, 1, 2], "the writer": None}


@pytest.mark.usefixtures("leases_released")
def test_a_writers_first_open_waits_for_a_read_in_line_for_its_turn(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read is among those a writer's first open waits for before it has its turn.

    One read is open, a second is in line behind it, and a write comes whose connection
    would be the pool's first. When the first read ends the second is answered, and only
    then does the writer open. Were a read counted once it had its turn, the writer
    would open first and the read would wait for that open with the turn in hand: the
    reads behind it would give up on a turn nobody reads under, for as long as the open
    took.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # the test is no race
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)
    order: list[str] = []
    observe = local_sqlite._observe_cold_under_private_directory  # pyright: ignore[reportPrivateUsage]

    def observed(*args: Any, **kwargs: Any) -> Any:
        if kwargs["write"]:
            order.append("the writer opens")
        return observe(*args, **kwargs)

    def answered(db: sqlite3.Connection) -> list[int]:
        order.append("the read in line is answered")
        return _made_in(db)

    monkeypatch.setattr(local_sqlite, "_observe_cold_under_private_directory", observed)
    in_line = _in_line(monkeypatch, "in line")
    answers: dict[str, Any] = {}
    threads: list[threading.Thread] = []
    with _reading(home, relative, answers) as reading:
        assert reading.wait(10), answers
        read = lambda: LOCAL_SQLITE_POOL.read(home, relative, answered)
        threads.append(_in_a_thread(answers, "in line", read))
        assert in_line.wait(10), answers
        write = lambda: _written(home, relative, target)
        threads.append(_in_a_thread(answers, "the writer", write))
        assert _comes(lambda: _first_open_waits(home, relative)), answers
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    assert order == ["the read in line is answered", "the writer opens"]
    assert answers == {"the reader": None, "in line": [0, 1, 2], "the writer": [0, 1, 2, 7]}


def _copied_until(home: Path, relative: str, target: str, until: float) -> list[int]:
    LOCAL_SQLITE_POOL.copy_database(home, relative, target, max_bytes=1 << 20, turn_until=until)
    return _made(home / target)


# The looks whose caller says until when they wait for their turn, with the rows found.
_LOOKS_UNTIL: dict[str, Callable[[Path, str, str, float], list[int]]] = {
    "a read": lambda home, relative, _target, until: LOCAL_SQLITE_POOL.read(
        home, relative, _made_in, turn_until=until
    ),
    "a copy": _copied_until,
}


def _written_until(home: Path, relative: str, _target: str, until: float) -> list[int]:
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)"), turn_until=until
    )
    return LOCAL_SQLITE_POOL.read(home, relative, _made_in)


# The uses whose caller can say until when they wait for the pool, with the rows found.
_USES_UNTIL: dict[str, Callable[[Path, str, str, float], list[int]]] = {
    **_LOOKS_UNTIL,
    "a write": _written_until,
}
# Whose bound a use waits by, and the uses that have such a one.
_BOUNDS: dict[str, Collection[str]] = {"the pool's": _USES, "its caller's": _USES_UNTIL}


def _waiting_little(
    monkeypatch: pytest.MonkeyPatch,
    bound: str,
    arrives: str,
    where: tuple[Path, str, str],
) -> list[int]:
    """The use *arrives* names, which waits 0.3 s for the pool, by *bound*."""

    if bound == "the pool's":
        monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 0.3)
        return _USES[arrives](*where)
    return _USES_UNTIL[arrives](*where, time.monotonic() + 0.3)


@pytest.mark.parametrize("looks", _LOOKS_UNTIL)
@pytest.mark.usefixtures("leases_released")
def test_a_look_waits_for_its_turn_until_the_time_its_caller_gives(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, looks: str
) -> None:
    """A caller with a wait of its own to keep to says until when, and the pool's is not used.

    The pool's own wait is nothing here. A look given a time that has passed gives up
    at once behind a read. One given time is in line until that read ends, and then
    answers. And with nothing in its way a look is made whatever the time.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 0.0)
    in_line = _in_line(monkeypatch, "the look")
    look = _LOOKS_UNTIL[looks]
    answers: dict[str, Any] = {}
    with _reading(home, relative, answers) as reading:
        assert reading.wait(10), answers
        with pytest.raises(ReadTurnError):
            look(home, relative, target, time.monotonic() - 1.0)
        later = lambda: look(home, relative, target, time.monotonic() + 40.0)
        waiting = _in_a_thread(answers, "the look", later)
        assert in_line.wait(10), answers
    waiting.join(10)
    assert answers == {"the reader": None, "the look": [0, 1, 2]}
    assert look(home, relative, target, time.monotonic() - 1.0) == [0, 1, 2]


# What a thread asks for inside a use it has open, on the same database. Each is that
# one use and no other, so that what is refused is what was asked for.
_ASKED_INSIDE: dict[str, Callable[[Path, str], object]] = {
    "a read": lambda home, relative: LOCAL_SQLITE_POOL.read(home, relative, _made_in),
    "a write": lambda home, relative: LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (7)").rowcount
    ),
    "a close": lambda home, relative: LOCAL_SQLITE_POOL.close_database(home, relative),
}


def _inside[T](has_open: str, home: Path, relative: str, ask: Callable[[], T]) -> T:
    """What *ask* answers, called by a thread from inside the use named *has_open*."""

    if has_open == "a write":
        return LOCAL_SQLITE_POOL.write_transaction(home, relative, lambda _db: ask())
    if has_open == "a read through the pool":
        # A read finds the pool's connection once the process has written the database.
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (50)")
        )
    return LOCAL_SQLITE_POOL.read(home, relative, lambda _db: ask())


@pytest.mark.parametrize(
    ("has_open", "asks", "let_in"),
    [
        ("a write", "a read", True),
        ("a write", "a write", False),
        ("a write", "a close", False),
        ("a read through the pool", "a read", False),
        ("a read through the pool", "a write", False),
        ("a read through the pool", "a close", False),
        ("a read with no pooled connection", "a read", False),
        ("a read with no pooled connection", "a write", False),
        ("a read with no pooled connection", "a close", False),
    ],
)
@pytest.mark.usefixtures("leases_released")
def test_a_use_inside_a_use_on_one_thread_is_made_or_refused_and_never_waits(
    theirs: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    has_open: str,
    asks: str,
    let_in: bool,
) -> None:
    """A thread never waits for itself: what it asks for inside its own use is refused.

    All but a read inside a write, which is made through the pool's reading connection.
    Each of the others waited for the thread that asked, without end, before
    2026-12-26, but for two. A write inside a read through the pool could wait for a
    thread that was waiting for it, and a read inside one with no pooled connection was
    made, and robbed the one around it. Afterwards nothing is left held: the database
    is written, read and closed.
    """

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # a wait would outlast the test
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)

    def ask() -> object:
        try:
            return _ASKED_INSIDE[asks](home, relative)
        except NestedUseError as refused:
            return refused

    began = time.monotonic()
    found = _inside(has_open, home, relative, ask)
    assert time.monotonic() - began < 20
    assert isinstance(found, NestedUseError) is not let_in, found
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (8)")
    )
    assert 8 in LOCAL_SQLITE_POOL.read(home, relative, _made_in)
    LOCAL_SQLITE_POOL.close_database(home, relative)
    assert not os.path.lexists(f"{home / relative}-wal")


@pytest.mark.parametrize("asks", _ASKED_INSIDE)
@pytest.mark.usefixtures("leases_released")
def test_what_a_writers_first_open_asks_its_caller_cannot_use_the_database(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, asks: str
) -> None:
    """A writer's first open shows its caller the database before it opens it for writing.

    That is asked on a connection of its own, in the middle of the open: a use of the
    database through the pool from there would look at the files under that connection,
    or wait for the open it is part of. Each is refused, and the write is not made.
    Afterwards nothing is left held.
    """

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # a wait would outlast the test
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)

    def asked(_db: sqlite3.Connection) -> None:
        _ASKED_INSIDE[asks](home, relative)

    began = time.monotonic()
    with pytest.raises(NestedUseError):
        LOCAL_SQLITE_POOL.write_transaction(
            home,
            relative,
            lambda db: db.execute("INSERT INTO made VALUES (50)"),
            admit_write=asked,
        )
    assert time.monotonic() - began < 20
    assert _written(home, relative, "") == _rows_after(7)
    LOCAL_SQLITE_POOL.close_database(home, relative)
    assert not os.path.lexists(f"{home / relative}-wal")


@pytest.mark.usefixtures("leases_released")
def test_a_read_inside_a_write_is_made_while_the_pool_waits_to_close_the_database(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A close waits for a write, so a read that write makes does not wait for the close.

    And it is made as with no close asked: through the pool's reading connection, with
    no look at the files, so that another process still cannot begin a write. Before
    2026-12-26 such a read looked at the files under its own writer.
    """

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # a wait would outlast the test
    monkeypatch.setattr(local_sqlite, "COLD_READ_TURN_WAIT_S", 40.0)
    answers: dict[str, Any] = {}
    threads: list[threading.Thread] = []
    with _beside(home / relative) as ask:

        def read() -> tuple[list[int], float, str]:
            close = lambda: LOCAL_SQLITE_POOL.close_database(home, relative)
            threads.append(_in_a_thread(answers, "the close", close))
            threads[-1].join(0.2)  # long enough to have begun; it ends with this write
            began = time.monotonic()
            rows = LOCAL_SQLITE_POOL.read(home, relative, _made_in)
            return rows, time.monotonic() - began, ask("begin")

        rows, took, begin = _inside("a write", home, relative, read)
    threads[0].join(10)
    assert not threads[0].is_alive() and answers == {"the close": None}
    assert (rows, begin) == ([0, 1, 2], "busy") and took < 20


@pytest.mark.parametrize("bound", ["the pool's", "the caller's"])
@pytest.mark.usefixtures("leases_released")
def test_a_close_gives_up_at_its_bound_and_the_database_is_served_as_before(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, bound: str
) -> None:
    """A close that cannot have the database in time closes nothing, and says so.

    The writer it waited for keeps its lock, a read is answered through the pool as
    before, and once the writer is done the database is closed as any other. Before
    2026-12-26 a close waited without end.
    """

    home, relative, _target = theirs
    answers: dict[str, Any] = {}
    with _beside(home / relative) as ask, _writing(home, relative, answers) as writing:
        assert writing.wait(10), answers
        began = time.monotonic()
        if bound == "the pool's":
            monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 0.3)
        with pytest.raises(PoolCloseTimeoutError) as refused:
            LOCAL_SQLITE_POOL.close_database(
                home, relative, until=None if bound == "the pool's" else began + 0.3
            )
        assert time.monotonic() - began < 5
        assert str(home) not in str(refused.value) and refused.value.strerror
        monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
        assert LOCAL_SQLITE_POOL.read(home, relative, _made_in) == [0, 1, 2]
        assert ask("begin") == "busy"
    LOCAL_SQLITE_POOL.close_database(home, relative)
    assert not any(os.path.lexists(f"{home / relative}{suffix}") for suffix in ("-wal", "-shm"))
    assert _made(home / relative) == _rows_after(50)


@contextlib.contextmanager
def _in_the_way(
    what: str,
    home: Path,
    relative: str,
    answers: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None]:
    """*what* is at the database from here until the block ends, and is then done."""

    if what == "a close that waits for a writer":
        with _writing(home, relative, answers) as writing:
            assert writing.wait(10), answers
            until = time.monotonic() + 40
            close = lambda: LOCAL_SQLITE_POOL.close_database(home, relative, until=until)
            closing = _in_a_thread(answers, "the close", close)
            closing.join(0.2)  # long enough to have begun; it ends with the write
            yield
        closing.join(10)
        assert not closing.is_alive()
    elif what == "a read with no pooled connection":
        with _reading(home, relative, answers) as reading:
            assert reading.wait(10), answers
            yield
    else:
        assert what == "a writer's first open"
        there, go = _stopped(monkeypatch, "_observe_cold_under_private_directory", "the writer")
        with _writing(home, relative, answers):
            try:
                assert there.wait(10), answers
                yield
            finally:
                go.set()


@pytest.mark.parametrize(
    ("way", "arrives", "bound"),
    [
        (way, use, bound)
        for bound, bounded in _BOUNDS.items()
        for way, uses in {
            "a close that waits for a writer": _USES,
            "a read with no pooled connection": ["a write"],
            "a writer's first open": _LOOKS,
        }.items()
        for use in uses
        if use in bounded
    ],
)
@pytest.mark.usefixtures("leases_released")
def test_a_use_that_waited_its_bound_for_the_pool_says_so_and_is_made_afterwards(
    theirs: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    way: str,
    arrives: str,
    bound: str,
) -> None:
    """No use waits without end for a close, for a first open, or for the reads before one.

    At its bound, the pool's or the time its caller gave, a read says the database is
    in use, as for any other reason it is, and a write says the same of its own kind;
    neither has begun. Once what was in the way is done, the same use is made. Before
    2026-12-26 a writer's first open waited without end for a read, and a read for a
    writer's first open.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # for what is in the way
    answers: dict[str, Any] = {}
    with _in_the_way(way, home, relative, answers, monkeypatch):
        began = time.monotonic()
        with pytest.raises(WriteTurnError if arrives == "a write" else ReadTurnError):
            _waiting_little(monkeypatch, bound, arrives, theirs)
        assert time.monotonic() - began < 5
        monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
    written = {7} if arrives == "a write" else set[int]()
    if way != "a read with no pooled connection":
        written.add(50)
    assert _USES[arrives](home, relative, target) == _rows_after(*written)


@pytest.mark.usefixtures("leases_released")
def test_a_write_given_a_time_keeps_to_it_behind_another_threads_write(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A caller's time bounds a write's wait for another thread's write as well.

    An answer about a list that has to upgrade its catalog makes that write within the
    wait its reads share. Here another thread holds the pooled writer, and a write given
    0.3 s says the database is in use and writes nothing; once the other is done, the
    same write is made. Before 2026-12-26 it waited for the other write however long that
    took, and the answer with it.
    """

    home, relative, target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # it is not the pool's bound
    answers: dict[str, Any] = {}
    with _writing(home, relative, answers) as writing:
        assert writing.wait(10), answers
        began = time.monotonic()
        with pytest.raises(WriteTurnError):
            _written_until(home, relative, target, began + 0.3)
        assert time.monotonic() - began < 5
    assert answers == {"the writer": None}
    assert _written_until(home, relative, target, time.monotonic() + 40) == _rows_after(50, 7)


@pytest.mark.parametrize("comes", ["a close", "a write"])
@pytest.mark.usefixtures("leases_released")
def test_a_close_and_a_writers_first_open_wait_for_the_turn_whoever_has_it(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, comes: str
) -> None:
    """The turn keeps the pool's connections from a look that the slot does not count.

    Every look is counted today, and the counts alone keep a close and a first open
    from one. A snapshot was once a look that had the turn and was not counted, which
    is how a writer came to open under it. So the two take the turn as well, and wait
    for whoever has it: here a thread that is counted nowhere.
    """

    home, relative, _target = theirs
    if comes == "a close":
        LOCAL_SQLITE_POOL.write_transaction(
            home, relative, lambda db: db.execute("INSERT INTO made VALUES (50)")
        )
    slot = LOCAL_SQLITE_POOL._slot_for(home, relative)  # pyright: ignore[reportPrivateUsage]
    has_it, go = threading.Event(), threading.Event()
    answers: dict[str, Any] = {}

    def look() -> None:
        assert slot.turn.acquire(10)
        try:
            has_it.set()
            assert go.wait(40)
        finally:
            slot.turn.release()

    def use() -> object:
        if comes == "a close":
            return LOCAL_SQLITE_POOL.close_database(home, relative)
        return _written(home, relative, "")

    looking = _in_a_thread(answers, "the look", look)
    try:
        assert has_it.wait(10), answers
        monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 0.3)
        began = time.monotonic()
        with pytest.raises(PoolCloseTimeoutError if comes == "a close" else WriteTurnError):
            use()
        assert time.monotonic() - began < 5
    finally:
        go.set()
        looking.join(10)
    assert not looking.is_alive() and answers == {"the look": None}
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
    assert use() == (None if comes == "a close" else _rows_after(7))


@pytest.mark.parametrize("bound", _BOUNDS)
@pytest.mark.parametrize(
    ("arrives", "in_use_by", "left"),
    [
        ("a read", "the writer", "replaced"),
        ("a read", "the writer", "removed"),
        ("a read", "the writer", "emptied"),
        ("a write", "the reader", "replaced"),
        ("a write", "the reader", "removed"),
        ("a write", "the reader", "emptied"),
    ],
)
@pytest.mark.usefixtures("leases_released")
def test_connections_to_a_database_that_is_gone_are_not_waited_for_without_end(
    theirs: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    arrives: str,
    in_use_by: str,
    left: str,
    bound: str,
) -> None:
    """A use that finds the pool's connections on a file that is no longer the database.

    As after another process reset the store, or emptied the file where it stands. The
    use closes them and starts over, and waits for that no longer than any close waits,
    or than its caller said: while another thread still uses them it says the database
    is in use, or that there is none where none is left. Once that thread is done, the
    next use is of what is there now.
    """

    home, relative, target = theirs
    database = home / relative
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # for what is in the way
    LOCAL_SQLITE_POOL.write_transaction(
        home, relative, lambda db: db.execute("INSERT INTO made VALUES (40)")
    )
    answers: dict[str, Any] = {}
    using = _writing if in_use_by == "the writer" else _reading
    with using(home, relative, answers) as there:
        assert there.wait(10), answers
        if left == "emptied":
            os.truncate(database, 0)
        else:
            for suffix in ("", "-wal", "-shm"):
                os.unlink(f"{database}{suffix}")
        if left == "replaced":
            os.close(os.open(database, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            with contextlib.closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE made (n INTEGER PRIMARY KEY)")
                db.execute("INSERT INTO made VALUES (9)")
        began = time.monotonic()
        in_use = WriteTurnError if arrives == "a write" else ReadTurnError
        with pytest.raises(FileNotFoundError if left == "removed" else in_use):
            _waiting_little(monkeypatch, bound, arrives, theirs)
        assert time.monotonic() - began < 5
        monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
    if left == "emptied":
        return  # what a database emptied under its log holds is not this test's
    if left == "removed":
        with pytest.raises(FileNotFoundError):
            _USES[arrives](home, relative, target)
    else:
        found = _USES[arrives](home, relative, target)
        assert found == ([7, 9] if arrives == "a write" else [9])


@pytest.mark.parametrize("finds", ["a read", "a write", "a writer's first open"])
@pytest.mark.usefixtures("leases_released")
def test_a_use_that_finds_no_database_there_says_so_by_the_time_its_caller_gave(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch, finds: str
) -> None:
    """The pool's connections are of no use then, and are closed once no thread uses them.

    What found it so waits for that no longer than its caller said, and raises what
    SQLite told it. The next use to find the same closes them.
    """

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)  # a wait would outlast the test
    if finds != "a writer's first open":
        _written(home, relative, "")
    answers: dict[str, Any] = {}
    using = _writing if finds == "a read" else _reading
    with contextlib.ExitStack() as others:

        def told(_db: sqlite3.Connection) -> None:
            if not answers:
                answers["asked"] = True  # a write is tried twice, and one other is enough
                assert others.enter_context(using(home, relative, answers)).wait(10), answers
            told = sqlite3.DatabaseError("file is not a database")
            told.sqlite_errorcode = sqlite3.SQLITE_NOTADB
            raise told

        use = LOCAL_SQLITE_POOL.read if finds == "a read" else LOCAL_SQLITE_POOL.write_transaction
        began = time.monotonic()
        with pytest.raises(sqlite3.DatabaseError, match="not a database"):
            use(home, relative, told, turn_until=began + 0.3)
        assert time.monotonic() - began < 5


@pytest.mark.usefixtures("leases_released")
def test_the_end_of_a_use_of_the_cache_does_not_wait_without_end_for_a_database_in_use(
    theirs: tuple[Path, str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A scope that ends with a database of its in use says so, and what follows is done.

    The pool closes a scope's databases when the scope ends. One still in use is left
    open and the rest of the ending goes on. Before 2026-12-26 it waited for the use.
    """

    home, relative, _target = theirs
    then: list[str] = []
    callbacks = storage_lease._SCOPE_CLOSE_CALLBACKS  # pyright: ignore[reportPrivateUsage]
    after_the_pool = [*callbacks, lambda _scope, _released: then.append("what follows")]
    monkeypatch.setattr(storage_lease, "_SCOPE_CLOSE_CALLBACKS", after_the_pool)
    there, go = threading.Event(), threading.Event()

    def held(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO made VALUES (50)")
        there.set()
        assert go.wait(40)

    write = lambda: LOCAL_SQLITE_POOL.write_transaction(home, relative, held)
    with caplog.at_level(logging.WARNING, logger=local_sqlite.__name__):
        with cache_use_scope():
            # A thread of the scope itself, as a request's is, and no worker with one of its own.
            writer = threading.Thread(target=contextvars.copy_context().run, args=(write,))
            writer.daemon = True
            writer.start()
            try:
                assert there.wait(10)
                monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 0.3)
                began = time.monotonic()
            except BaseException:
                go.set()
                raise
        try:
            assert time.monotonic() - began < 5
            assert then == ["what follows"]
            assert "still in use" in caplog.text
        finally:
            go.set()
            writer.join(10)
    assert not writer.is_alive()
    monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
    LOCAL_SQLITE_POOL.close_database(home, relative)
    assert _made(home / relative) == _rows_after(50)


def test_a_softschema_index_stops_while_another_thread_still_uses_its_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stopping an index neither waits out a use of its snapshot nor fails for it.

    A stop is what cancels a refresh, and what evicts an index, so it must come back.
    The snapshot is closed when the use of the cache that opened it ends.
    """

    home = tmp_path / "home"
    ensure_private_directory(home, "plugins/softschema")
    snapshot_path = home / "plugins" / "softschema" / "collection.sqlite"
    relative = "plugins/softschema/collection.sqlite"
    answers: dict[str, Any] = {}
    with cache_use_scope():
        indexer.CollectionIndex._save(snapshot_path, _empty_softschema_scan(), "gen-0")  # pyright: ignore[reportPrivateUsage]
        index = indexer.CollectionIndex(tmp_path, tmp_path)
        index._database_path = snapshot_path  # pyright: ignore[reportPrivateUsage]
        using = _held_open(
            answers, "the refresh", lambda held: LOCAL_SQLITE_POOL.read(home, relative, held)
        )
        with using as there:
            assert there.wait(10), answers
            monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 0.3)
            began = time.monotonic()
            index.stop()
            assert time.monotonic() - began < 5
            monkeypatch.setattr(local_sqlite, "SLOT_WAIT_S", 40.0)
        assert answers == {"the refresh": None}
        assert Path(f"{snapshot_path}-wal").exists()
    assert not Path(f"{snapshot_path}-wal").exists()


_FORKS_BESIDE_A_READ = """
import os, sys, threading
from pathlib import Path
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import LOCAL_SQLITE_POOL

home, relative = Path(sys.argv[1]), sys.argv[2]
local_sqlite.COLD_READ_TURN_WAIT_S = 0.2
reading, done = threading.Event(), threading.Event()


def held(db):
    reading.set()
    done.wait(20)


def count(db):
    return db.execute("SELECT count(*) FROM made").fetchone()[0]


reader = threading.Thread(target=lambda: LOCAL_SQLITE_POOL.read(home, relative, held))
reader.start()
assert reading.wait(10)
pid = os.fork()
if pid == 0:
    try:
        os._exit(0 if LOCAL_SQLITE_POOL.read(home, relative, count) == 3 else 2)
    except BaseException:
        os._exit(3)
_, status = os.waitpid(pid, 0)
done.set()
reader.join(10)
assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0, f"child status {status}"
LOCAL_SQLITE_POOL.close_all()
print("fork-ok")
"""


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires POSIX fork")
def test_a_child_forked_beside_a_read_has_turns_of_its_own(theirs: tuple[Path, str, str]) -> None:
    """The thread that had the turn in the parent is not in the child to give it up."""

    home, relative, _target = theirs
    script = [sys.executable, "-W", "ignore::DeprecationWarning", "-c", _FORKS_BESIDE_A_READ]
    done = subprocess.run(
        [*script, str(home), relative], capture_output=True, text=True, timeout=30, check=False
    )
    assert done.returncode == 0, f"stdout={done.stdout}\nstderr={done.stderr}"
    assert done.stdout.strip() == "fork-ok"
