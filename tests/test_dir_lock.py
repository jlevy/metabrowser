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
import time
from pathlib import Path

import pytest

from metabrowser.dir_lock import (
    DirLock,
    DirLockTimeoutError,
    _boot_id,  # pyright: ignore[reportPrivateUsage]
    _pid_start_time,  # pyright: ignore[reportPrivateUsage]
)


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


def test_dir_lock_acquire_heartbeat_and_clean_release(tmp_path: Path) -> None:
    with DirLock(tmp_path, ".test.lock", heartbeat_s=0.05) as lock:
        assert lock.path == tmp_path / ".test.lock"
        assert stat.S_IMODE(lock.path.stat().st_mode) == 0o700
        owner_file = lock.path / "owner.json"
        assert stat.S_IMODE(owner_file.stat().st_mode) == 0o600
        first_owner = json.loads(owner_file.read_text(encoding="utf-8"))
        assert first_owner["pid"] == os.getpid()
        assert first_owner["token"] == lock.token
        time.sleep(0.15)
        later_owner = json.loads(owner_file.read_text(encoding="utf-8"))
        assert later_owner["heartbeat_at"] >= first_owner["heartbeat_at"]
    assert not (tmp_path / ".test.lock").exists()


def test_dir_lock_times_out_when_held_by_live_owner(tmp_path: Path) -> None:
    with DirLock(tmp_path, ".busy.lock", heartbeat_s=0), pytest.raises(DirLockTimeoutError):
        DirLock(tmp_path, ".busy.lock", timeout_s=0.05, stale_s=30.0).acquire()


def test_dir_lock_reclaims_dead_pid_pid_reuse_reboot_orphan_and_stale_heartbeat(
    tmp_path: Path,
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
            str(tmp_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
    os.kill(holder.pid, signal.SIGKILL)
    holder.wait(timeout=5)
    t0 = time.monotonic()
    with DirLock(tmp_path, ".reclaim.lock", stale_s=3600.0):
        assert time.monotonic() - t0 < 1.0

    # 2. Same-host PID reuse detection via pid_start mismatch.
    lock_dir = tmp_path / ".reclaim.lock"
    lock_dir.mkdir(mode=0o700)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": socket.gethostname(),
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
        with DirLock(tmp_path, ".reclaim.lock", stale_s=3600.0) as reclaimed:
            assert reclaimed.token != "reused-pid"

    # 3. Same-host boot_id mismatch (rebooted host).
    if _boot_id():
        lock_dir.mkdir(mode=0o700, exist_ok=True)
        (lock_dir / "owner.json").write_text(
            json.dumps(
                {
                    "host": socket.gethostname(),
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
        with DirLock(tmp_path, ".reclaim.lock", stale_s=3600.0) as reclaimed:
            assert reclaimed.token != "old-boot"

    # 4. Orphan lock directory without owner.json reclaimed past orphan_grace_s.
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    old_ts = time.time() - 10.0
    os.utime(lock_dir, (old_ts, old_ts))
    with DirLock(tmp_path, ".reclaim.lock", orphan_grace_s=0.1, stale_s=3600.0):
        assert (lock_dir / "owner.json").is_file()

    # 5. Cross-host stale heartbeat reclaim.
    lock_dir.mkdir(mode=0o700, exist_ok=True)
    (lock_dir / "owner.json").write_text(
        json.dumps(
            {
                "host": "remote-node.example",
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
    with DirLock(tmp_path, ".reclaim.lock", stale_s=1.0) as reclaimed:
        assert reclaimed.token != "stale-remote"


def test_dir_lock_token_checked_release_and_zero_flock_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fcntl

    def fail_flock(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSYS, "flock must never be called by DirLock")

    monkeypatch.setattr(fcntl, "flock", fail_flock)

    first = DirLock(tmp_path, ".token.lock", heartbeat_s=0)
    first.acquire()
    # Replace owner.json token to simulate reclaim by another holder.
    (first.path / "owner.json").write_text(
        json.dumps(
            {
                "host": "other-host.example",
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
