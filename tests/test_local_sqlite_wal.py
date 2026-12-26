"""Focused tests for ``cache/local_sqlite.py``, four-case read-only WAL, DirLock, and SoftSchema."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from metabrowser import sqlite_access
from metabrowser.builtin_plugins.github import pull_catalog
from metabrowser.builtin_plugins.github.pull_list import ListedRepository
from metabrowser.builtin_plugins.github.pull_list_refresh import (  # pyright: ignore[reportPrivateUsage]
    _row,
)
from metabrowser.builtin_plugins.softschema import indexer
from metabrowser.cache import local_sqlite
from metabrowser.cache.local_sqlite import (
    LOCAL_SQLITE_POOL,
    CopyTargetError,
    CopyTooLargeError,
    DirLock,
    DirLockTimeoutError,
    OversizedUnrecoveredWalError,
    ReadRaceError,
    UnownedLogError,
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
    lock_dir = parent / local_sqlite.MAINTENANCE_LOCK_NAME
    lock_dir.mkdir(mode=0o700)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": os.uname().nodename if hasattr(os, "uname") else "",
                "boot_id": local_sqlite._boot_id(),  # pyright: ignore[reportPrivateUsage]
                "pid": os.getpid(),
                "pid_start": "0.0",
                "token": "stale-reuse",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    if local_sqlite._pid_start_time(os.getpid()) is not None:  # pyright: ignore[reportPrivateUsage]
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


def test_softschema_indexer_uses_managed_wal_and_refuses_shared_or_symlinked_cache(
    tmp_path: Path,
) -> None:
    """``softschema/indexer.py`` runs under WAL mode with owner-only privacy and clean teardown."""
    home = tmp_path / "home"
    ensure_private_directory(home, "plugins/softschema")
    db_path = home / "plugins" / "softschema" / "collection.sqlite"

    # Concurrent _save calls across bound worker threads succeed with zero SQLITE_BUSY and 0600 permissions.
    payloads = [
        (json.dumps({"records": [], "schemas": [], "index": i}), f"gen-{i:04d}") for i in range(16)
    ]
    with cache_use_scope():
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [
                pool.submit(
                    bound_cache_worker(
                        lambda r=raw, g=gen: indexer.CollectionIndex._save(db_path, r, g)  # pyright: ignore[reportPrivateUsage]
                    )
                )
                for raw, gen in payloads
            ]
            for future in futures:
                future.result()

        assert stat.S_IMODE(db_path.stat().st_mode) == 0o600
        assert Path(f"{db_path}-wal").exists()

    # Exiting cache_use_scope closed pooled handles cleanly (after bound workers returned).
    assert not Path(f"{db_path}-wal").exists()
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        row = conn.execute("SELECT contents, generation FROM snapshot WHERE id = 1").fetchone()
        assert row is not None and row[1].startswith("gen-")

    # Shared (0644) database is refused by _save and returns None on _load without repairing.
    db_path.chmod(0o644)
    try:
        assert indexer.CollectionIndex._load(db_path) is None  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(PrivateStorageError):
            indexer.CollectionIndex._save(db_path, "{}", "gen-shared")  # pyright: ignore[reportPrivateUsage]
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o644
    finally:
        db_path.chmod(0o600)

    # Symlinked database is refused by _save and returns None on _load.
    saved = tmp_path / "external.sqlite"
    db_path.rename(saved)
    db_path.symlink_to(saved)
    assert indexer.CollectionIndex._load(db_path) is None  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(PrivateStorageError):
        indexer.CollectionIndex._save(db_path, "{}", "gen-link")  # pyright: ignore[reportPrivateUsage]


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


@pytest.mark.usefixtures("leases_released", "settled")
def test_a_read_that_may_not_copy_says_the_journal_is_unowned(
    theirs: tuple[Path, str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a caller that copies the database hears it; every other read waits as for a writer."""

    home, relative, _target = theirs
    monkeypatch.setattr(local_sqlite, "_READ_RETRY_BUDGET_S", 0.05)

    def count(db: sqlite3.Connection) -> int:
        return db.execute("SELECT count(*) FROM made").fetchone()[0]

    with (
        left_in_the_middle_of_a_write(home / relative, _NEVER_COMMITTED),
        pytest.raises(ReadRaceError),
    ):
        LOCAL_SQLITE_POOL.read(home, relative, count, private_copy=False)
    before = _fingerprint(home)
    with pytest.raises(UnownedLogError):
        LOCAL_SQLITE_POOL.read(home, relative, count, private_copy=False)
    with pytest.raises(ReadRaceError):
        LOCAL_SQLITE_POOL.read(home, relative, count)
    assert _fingerprint(home) == before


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
