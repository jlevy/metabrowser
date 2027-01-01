"""Focused unit tests for the standalone, zero-SQLite ``metabrowser.dir_lock`` module."""

from __future__ import annotations

import errno
import json
import os
import signal
import socket
import stat
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from metabrowser import dir_lock as dir_lock_module
from metabrowser.dir_lock import (
    DIR_LOCK_STALE_S,
    DIR_LOCK_TIMEOUT_S,
    DirLock,
    DirLockTimeoutError,
    _boot_id,  # pyright: ignore[reportPrivateUsage]
    _host_id,  # pyright: ignore[reportPrivateUsage]
    _pid_alive,  # pyright: ignore[reportPrivateUsage]
    _pid_start_time,  # pyright: ignore[reportPrivateUsage]
)
from metabrowser.home import (
    PrivateStorageError,
    PrivateStorageViolation,
    write_private_file_atomic,
)


@pytest.fixture
def lock_parent(tmp_path: Path) -> Path:
    parent = tmp_path / "private-lock-parent"
    parent.mkdir(mode=0o700)
    parent.chmod(0o700)
    return parent


def test_importing_dir_lock_loads_no_sqlite_or_cache_modules() -> None:
    script = textwrap.dedent(
        """
        import sys
        import metabrowser.dir_lock
        assert "sqlite3" not in sys.modules, "dir_lock imported sqlite3"
        cache_mods = [m for m in sys.modules if m == "metabrowser.cache" or m.startswith("metabrowser.cache.")]
        assert cache_mods == [], f"dir_lock imported cache modules: {cache_mods}"
        """
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_dir_lock_stale_is_strictly_below_default_timeout() -> None:
    assert DIR_LOCK_STALE_S < DIR_LOCK_TIMEOUT_S


def test_dir_lock_acquire_heartbeat_and_clean_release(lock_parent: Path) -> None:
    with DirLock(lock_parent, ".test.lock", heartbeat_s=0.05) as lock:
        assert lock.path == lock_parent / ".test.lock"
        assert stat.S_IMODE(lock.path.stat().st_mode) == 0o700
        owner_file = lock.path / "owner.json"
        assert stat.S_IMODE(owner_file.stat().st_mode) == 0o600
        first_owner = json.loads(owner_file.read_text(encoding="utf-8"))
        assert first_owner["pid"] == os.getpid()
        assert first_owner["token"] == lock.token
        assert first_owner["host_id"] == _host_id()
        time.sleep(0.15)
        later_owner = json.loads(owner_file.read_text(encoding="utf-8"))
        assert later_owner["heartbeat_at"] >= first_owner["heartbeat_at"]
    assert not (lock_parent / ".test.lock").exists()


def test_dir_lock_times_out_when_held_by_live_owner(lock_parent: Path) -> None:
    with DirLock(lock_parent, ".busy.lock", heartbeat_s=0), pytest.raises(DirLockTimeoutError):
        DirLock(lock_parent, ".busy.lock", timeout_s=0.05, stale_s=30.0).acquire()


@pytest.mark.parametrize(
    "bad_name",
    ["", ".", "..", "../outside", "sub/dir", "a\\b", "/abs", "bad\x00name"],
)
def test_dir_lock_rejects_unsafe_lock_names(lock_parent: Path, bad_name: str) -> None:
    with pytest.raises(ValueError, match="single path segment"):
        DirLock(lock_parent, bad_name)


def test_dir_lock_enforces_t11_on_parent_and_existing_lock_entries(
    tmp_path: Path, lock_parent: Path
) -> None:
    # 1. Permissive parent directory is refused immediately.
    shared_parent = tmp_path / "shared-parent"
    shared_parent.mkdir(mode=0o755)
    shared_parent.chmod(0o755)
    with pytest.raises(PrivateStorageError) as exc_info:
        DirLock(shared_parent, ".cfg.lock", timeout_s=5.0).acquire()
    assert exc_info.value.violation is PrivateStorageViolation.PERMISSIVE

    # 2. Symlink at lock entry is refused immediately (no timeout stall).
    decoy = tmp_path / "decoy"
    decoy.mkdir(mode=0o700)
    sym = lock_parent / ".sym.lock"
    sym.symlink_to(decoy)
    t0 = time.monotonic()
    with pytest.raises(PrivateStorageError) as sym_err:
        DirLock(lock_parent, ".sym.lock", timeout_s=5.0).acquire()
    assert sym_err.value.violation is PrivateStorageViolation.SYMLINK
    assert time.monotonic() - t0 < 1.0

    # 3. Regular file at lock entry is refused immediately with NOT_DIRECTORY.
    reg = lock_parent / ".reg.lock"
    reg.write_text("not a dir", encoding="utf-8")
    reg.chmod(0o600)
    with pytest.raises(PrivateStorageError) as reg_err:
        DirLock(lock_parent, ".reg.lock", timeout_s=5.0).acquire()
    assert reg_err.value.violation is PrivateStorageViolation.NOT_DIRECTORY

    # 4. Permissive 0755 lock directory is refused immediately with PERMISSIVE.
    perm_dir = lock_parent / ".perm.lock"
    perm_dir.mkdir(mode=0o755)
    perm_dir.chmod(0o755)
    with pytest.raises(PrivateStorageError) as perm_err:
        DirLock(lock_parent, ".perm.lock", timeout_s=5.0).acquire()
    assert perm_err.value.violation is PrivateStorageViolation.PERMISSIVE


def test_dir_lock_reclaims_dead_pid_pid_reuse_reboot_orphan_and_stale_heartbeat(
    lock_parent: Path,
) -> None:
    # 1. Instant same-host ESRCH reclaim after SIGKILL.
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            textwrap.dedent(
                """
                import sys, time
                from pathlib import Path
                from metabrowser.dir_lock import DirLock
                lock = DirLock(Path(sys.argv[1]), ".reclaim.lock", stale_s=3600.0)
                lock.acquire()
                print("held", flush=True)
                time.sleep(60)
                """
            ),
            str(lock_parent),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
    os.kill(holder.pid, signal.SIGKILL)
    holder.wait(timeout=5)
    t0 = time.monotonic()
    with DirLock(lock_parent, ".reclaim.lock", stale_s=3600.0):
        assert time.monotonic() - t0 < 1.0

    # 2. Same-host PID reuse detection via pid_start mismatch.
    lock_dir = lock_parent / ".reclaim.lock"
    lock_dir.mkdir(mode=0o700)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": socket.gethostname(),
                "host_id": _host_id(),
                "boot_id": _boot_id(),
                "pid": os.getpid(),
                "pid_start": "0.0",
                "token": "reused-pid",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    if _pid_start_time(os.getpid()) is not None:
        with DirLock(lock_parent, ".reclaim.lock", stale_s=3600.0) as reclaimed:
            assert reclaimed.token != "reused-pid"

    # 3. Same-host boot_id mismatch (rebooted host).
    if _boot_id():
        lock_dir.mkdir(mode=0o700, exist_ok=True)
        (lock_dir / "owner.json").write_text(
            json.dumps(
                {
                    "host": socket.gethostname(),
                    "host_id": _host_id(),
                    "boot_id": "previous-boot-id",
                    "pid": os.getpid(),
                    "pid_start": _pid_start_time(os.getpid()),
                    "token": "old-boot",
                    "created_at": time.time(),
                    "heartbeat_at": time.time(),
                }
            ),
            encoding="utf-8",
        )
        with DirLock(lock_parent, ".reclaim.lock", stale_s=3600.0) as reclaimed:
            assert reclaimed.token != "old-boot"

    # 4. Orphan lock directory without owner.json reclaimed past local monotonic orphan_grace_s.
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    with DirLock(lock_parent, ".reclaim.lock", orphan_grace_s=0.05, stale_s=3600.0):
        assert (lock_dir / "owner.json").is_file()

    # 5. Cross-host stale heartbeat reclaim via local monotonic stall observation.
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "remote-node.example",
                "host_id": "remote-host-uuid",
                "boot_id": "remote-boot",
                "pid": 4242,
                "pid_start": None,
                "token": "stale-remote",
                "created_at": time.time() - 120.0,
                "heartbeat_at": time.time() - 120.0,
            }
        ),
        encoding="utf-8",
    )
    with DirLock(lock_parent, ".reclaim.lock", stale_s=0.1, timeout_s=2.0) as reclaimed:
        assert reclaimed.token != "stale-remote"


def test_dir_lock_hardens_owner_json_against_fifo_overflow_nan_and_future_timestamps(
    lock_parent: Path,
) -> None:
    # 1. Oversized PID never raises OverflowError or ctypes.ArgumentError.
    assert _pid_alive(10**20, None) is False
    assert _pid_start_time(10**20) is None
    assert _pid_alive(True, None) is False  # type: ignore[arg-type]

    # 2. FIFO at owner.json never hangs acquire() or release(), and is reclaimed after orphan_grace_s.
    fifo_dir = lock_parent / ".fifo.lock"
    fifo_dir.mkdir(mode=0o700)
    os.mkfifo(fifo_dir / "owner.json", 0o600)
    t0 = time.monotonic()
    with pytest.raises(DirLockTimeoutError):
        DirLock(lock_parent, ".fifo.lock", timeout_s=0.05, orphan_grace_s=2.0).acquire()
    assert time.monotonic() - t0 < 0.5
    with DirLock(lock_parent, ".fifo.lock", timeout_s=1.0, orphan_grace_s=0.05) as reclaimed:
        assert reclaimed.token

    # 3. Overflowing pid / heartbeat_at, NaN, Infinity, bool, and far-future timestamps never crash or wedge.
    cases = [
        '{"host":"other","pid":100000000000000000000,"heartbeat_at":1e300,"token":"future"}',
        f'{{"host":"other","pid":1,"heartbeat_at":{10**400},"token":"huge-hb"}}',
        '{"host":"other","pid":1,"heartbeat_at":NaN,"token":"nan-hb"}',
        '{"host":"other","pid":1,"heartbeat_at":Infinity,"token":"inf-hb"}',
        '{"host":"other","pid":1,"heartbeat_at":true,"token":"bool-hb"}',
    ]
    for index, raw in enumerate(cases):
        name = f".bad-{index}.lock"
        d = lock_parent / name
        d.mkdir(mode=0o700)
        (d / "owner.json").write_text(raw, encoding="utf-8")
        with DirLock(
            lock_parent, name, timeout_s=1.0, stale_s=0.04, orphan_grace_s=0.04
        ) as reclaimed:
            assert reclaimed.token


def test_dir_lock_boot_id_uses_immutable_darwin_uuid_and_host_id_prevents_generic_host_theft(
    lock_parent: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if sys.platform == "darwin":
        boot = _boot_id()
        assert boot, "macOS kern.bootsessionuuid should be non-empty"
        # UUID contains hyphens and is NOT a float tv_sec.tv_usec from kern.boottime.
        assert "-" in boot
        assert _host_id(), "macOS kern.uuid should be non-empty"

    # Two distinct NFS clients both named "localhost" with different host_ids must NOT steal.
    monkeypatch.setattr(socket, "gethostname", lambda: "localhost")
    lock_dir = lock_parent / ".generic.lock"
    lock_dir.mkdir(mode=0o700)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "localhost",
                "host_id": "different-nfs-client-uuid",
                "boot_id": "different-boot-uuid",
                "pid": 99999999,
                "pid_start": None,
                "token": "other-client",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(DirLockTimeoutError):
        DirLock(lock_parent, ".generic.lock", timeout_s=0.06, stale_s=30.0).acquire()

    # Even without host_id (legacy record), a generic hostname with a live PID must not steal on boot mismatch.
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "localhost",
                "boot_id": "different-boot-uuid",
                "pid": os.getpid(),
                "pid_start": _pid_start_time(os.getpid()),
                "token": "live-generic",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(DirLockTimeoutError):
        DirLock(lock_parent, ".generic.lock", timeout_s=0.06, stale_s=30.0).acquire()


def test_dir_lock_clock_skew_immune_orphan_and_cross_host_heartbeat(lock_parent: Path) -> None:
    # 1. Server clock lagging by 60s on a fresh empty lock dir must NOT allow instant theft
    #    before the waiter's own local monotonic orphan_grace_s elapses.
    lag_dir = lock_parent / ".lag.lock"
    lag_dir.mkdir(mode=0o700)
    lag_ts = time.time() - 60.0
    os.utime(lag_dir, (lag_ts, lag_ts))
    with pytest.raises(DirLockTimeoutError):
        DirLock(lock_parent, ".lag.lock", timeout_s=0.05, orphan_grace_s=0.3).acquire()
    lag_dir.rmdir()

    # 2. Server clock leading by +300s on an orphan lock dir MUST still reclaim after
    #    local monotonic orphan_grace_s (< timeout_s).
    lead_dir = lock_parent / ".lead.lock"
    lead_dir.mkdir(mode=0o700)
    lead_ts = time.time() + 300.0
    os.utime(lead_dir, (lead_ts, lead_ts))
    with DirLock(lock_parent, ".lead.lock", timeout_s=1.0, orphan_grace_s=0.05) as reclaimed:
        assert (reclaimed.path / "owner.json").is_file()

    # 3. Cross-host holder whose wall clock lags ours by 1 hour is NOT stolen while heartbeats advance.
    skew_dir = lock_parent / ".skew.lock"
    skew_dir.mkdir(mode=0o700)
    stop = threading.Event()
    beat_counter = [0]

    def remote_heartbeat() -> None:
        while not stop.is_set():
            beat_counter[0] += 1
            (skew_dir / "owner.json").write_text(
                json.dumps(
                    {
                        "host": "lagging-host.example",
                        "host_id": "lagging-host-id",
                        "boot_id": "lagging-boot",
                        "pid": 1234,
                        "pid_start": None,
                        "token": "remote-live",
                        "created_at": time.time() - 3600.0,
                        "heartbeat_at": time.time() - 3600.0 + beat_counter[0] * 0.01,
                    }
                ),
                encoding="utf-8",
            )
            stop.wait(0.02)

    t = threading.Thread(target=remote_heartbeat, daemon=True)
    t.start()
    try:
        while beat_counter[0] < 1:
            time.sleep(0.005)
        with pytest.raises(DirLockTimeoutError):
            DirLock(lock_parent, ".skew.lock", timeout_s=0.15, stale_s=0.08).acquire()
    finally:
        stop.set()
        t.join(timeout=2.0)

    # Once heartbeats stop advancing, local monotonic stale_s reclaims it.
    with DirLock(lock_parent, ".skew.lock", timeout_s=1.0, stale_s=0.08) as reclaimed:
        assert reclaimed.token != "remote-live"


def test_dir_lock_heartbeat_stall_release_never_leaks_or_resurrects_owner(
    lock_parent: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_write = DirLock._write_owner_atomic  # pyright: ignore[reportPrivateUsage]
    beat_entered = threading.Event()
    allow_beat_finish = threading.Event()
    calls = 0

    def slow_heartbeat_write(dir_fd: int, payload: dict[str, object]) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            # Second write is the heartbeat thread's update: stall > 1.0s (past old 1.0s join!).
            beat_entered.set()
            allow_beat_finish.wait(timeout=5.0)
        real_write(dir_fd, payload)

    monkeypatch.setattr(DirLock, "_write_owner_atomic", staticmethod(slow_heartbeat_write))

    lock = DirLock(lock_parent, ".hb.lock", heartbeat_s=0.02)
    lock.acquire()
    assert beat_entered.wait(timeout=2.0)

    release_done = threading.Event()

    def do_release() -> None:
        lock.release()
        release_done.set()

    rel_thread = threading.Thread(target=do_release, daemon=True)
    rel_thread.start()
    time.sleep(0.15)
    # While beat() still holds _fd_lock, release() must NOT close dir_fd or leave lock half-torn.
    assert not release_done.is_set()
    allow_beat_finish.set()
    rel_thread.join(timeout=3.0)
    assert release_done.is_set()

    # Lock directory is completely removed (no ENOTEMPTY leftover, no resurrected owner.json).
    assert not (lock_parent / ".hb.lock").exists()
    # Immediate re-acquire by same live process succeeds with zero self-deadlock.
    with DirLock(lock_parent, ".hb.lock", timeout_s=0.2, heartbeat_s=0) as next_lock:
        assert next_lock.token


def test_dir_lock_concurrent_reclaimers_preserve_mutual_exclusion(lock_parent: Path) -> None:
    # Seed a stale dead-PID lock directory and race 8 threads to reclaim + enter critical section.
    stale_dir = lock_parent / ".race.lock"
    stale_dir.mkdir(mode=0o700)
    (stale_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": socket.gethostname(),
                "host_id": _host_id(),
                "boot_id": "dead-boot",
                "pid": 99999999,
                "pid_start": "0.0",
                "token": "dead-owner",
                "created_at": time.time() - 60.0,
                "heartbeat_at": time.time() - 60.0,
            }
        ),
        encoding="utf-8",
    )

    active = 0
    max_active = 0
    counter = 0
    guard = threading.Lock()
    barrier = threading.Barrier(8)
    errors: list[BaseException] = []

    def worker() -> None:
        nonlocal active, max_active, counter
        try:
            barrier.wait(timeout=5.0)
            for _ in range(3):
                with DirLock(lock_parent, ".race.lock", timeout_s=5.0, heartbeat_s=0):
                    with guard:
                        active += 1
                        max_active = max(max_active, active)
                    time.sleep(0.005)
                    with guard:
                        counter += 1
                        active -= 1
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)

    assert not errors
    assert max_active == 1, f"mutual exclusion violated: max_active={max_active}"
    assert counter == 24
    assert not stale_dir.exists()


def test_unlocked_atomic_write_preserves_fresh_temps_and_sweeps_aged_stale_temps(
    lock_parent: Path,
) -> None:
    fresh_tmp = lock_parent / ".config.yml.1111111111111111.tmp"
    fresh_tmp.write_bytes(b"in-flight")
    fresh_tmp.chmod(0o600)

    stale_tmp = lock_parent / ".config.yml.2222222222222222.tmp"
    stale_tmp.write_bytes(b"abandoned")
    stale_tmp.chmod(0o600)
    old = time.time() - 120.0
    os.utime(stale_tmp, (old, old))

    write_private_file_atomic(lock_parent, "config.yml", b"published\n", lock_temporaries=False)
    assert (lock_parent / "config.yml").read_bytes() == b"published\n"
    assert fresh_tmp.exists(), "fresh temporary within grace window must not be deleted"
    assert not stale_tmp.exists(), "aged stale temporary must be swept"


def test_dir_lock_token_checked_release_and_zero_flock_calls(
    lock_parent: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    def fail_flock(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSYS, "flock must never be called by DirLock")

    monkeypatch.setattr(fcntl, "flock", fail_flock)

    first = DirLock(lock_parent, ".token.lock", heartbeat_s=0)
    first.acquire()
    # Replace owner.json token to simulate reclaim by another holder.
    (first.path / "owner.json").write_text(
        json.dumps(
            {
                "host": "other-host.example",
                "host_id": "other-host-id",
                "boot_id": "other",
                "pid": 999999,
                "pid_start": None,
                "token": "new-holder-token",
                "created_at": time.time(),
                "heartbeat_at": time.time(),
            }
        ),
        encoding="utf-8",
    )
    first.release()
    assert first.path.is_dir()
    assert json.loads((first.path / "owner.json").read_text())["token"] == "new-holder-token"
    assert dir_lock_module.DIR_LOCK_STALE_S < dir_lock_module.DIR_LOCK_TIMEOUT_S
