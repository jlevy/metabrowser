"""Cross-process directory lock (``DirLock``) using atomic ``mkdir`` and ``owner.json``.

This module has zero ``sqlite3`` and zero ``metabrowser.cache`` imports so both local
configuration writers (``~/.config/metabrowser/`` on potentially NFS-backed ``$HOME``)
and coarse SQLite WAL maintenance (``LOCAL_SQLITE_POOL``) can share one lock primitive
without pulling SQLite or cache contracts into plain local-folder browsing.

Unlike BSD ``flock``, atomic ``mkdir`` + ``owner.json`` works reliably across NFSv3/v4
and SMB mounts without failing on ``ENOSYS`` / ``ENOLCK`` / ``EOPNOTSUPP`` or hanging on
wedged remote lock daemons. Same-host dead holders are reclaimed immediately via
``ESRCH``, process start timestamp, and boot ID inspection followed by atomic
rename-aside; cross-host or stalled holders expire after ``stale_s`` without a heartbeat.
Release verifies both the held directory inode and ownership token before unlinking
``owner.json`` and calling ``rmdir``.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import json
import os
import secrets
import shutil
import socket
import stat
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any, Final

from metabrowser.home import PRIVATE_DIRECTORY_MODE, PRIVATE_FILE_MODE

# Default lock name for coarse SQLite WAL maintenance (VACUUM, clear_pulls, < 3.51.3
# passive checkpoints).
MAINTENANCE_LOCK_NAME: Final = ".maintenance.lock"
# How long an acquirer waits for the lock unless it says otherwise. The page's deadline
# for a clear, ``SAVED_DATA_CLEAR_TIMEOUT_MS`` in ``static/plugin-sdk-views.js``, is kept
# above it (``tests/test_github_saved_data_deadline.py``), so a clear that waited the
# whole of it for a slow holder still answers the page.
DIR_LOCK_TIMEOUT_S: Final = 30.0
DIR_LOCK_STALE_S: Final = 30.0
DIR_LOCK_HEARTBEAT_S: Final = 5.0
DIR_LOCK_ORPHAN_GRACE_S: Final = 2.0
_DIR_LOCK_RETRY_FIRST_S: Final = 0.005
_DIR_LOCK_RETRY_MAX_S: Final = 0.050


class DirLockTimeoutError(TimeoutError):
    """Acquiring a :class:`DirLock` exceeded its timeout."""


# ── Host & process identity ─────────────────────────────────────────────────────


@functools.cache
def _boot_id() -> str:
    """Stable identifier for the current OS boot, or empty string if unavailable."""
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError):
            return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        return ""
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, AttributeError):
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
            buf = ctypes.create_string_buffer(16)
            size = ctypes.c_size_t(16)
            if (
                libc.sysctlbyname(b"kern.boottime", buf, ctypes.byref(size), None, 0) == 0
                and size.value >= 12
            ):
                tv_sec, tv_usec = struct.unpack("=qi", buf.raw[:12])
                return f"{tv_sec}.{tv_usec}"
    return ""


def _pid_start_time(pid: int) -> str | None:
    """Process start timestamp for *pid* to detect PID reuse, or ``None`` if unavailable."""
    if pid <= 0:
        return None
    if sys.platform.startswith("linux"):
        try:
            raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        except OSError:
            return None
        close = raw.rfind(")")
        if close < 0:
            return None
        fields = raw[close + 2 :].split()
        # Field 22 (1-indexed) is starttime; field 3 is index 0 after ') '.
        return fields[19] if len(fields) > 19 else None
    if sys.platform == "darwin":
        with contextlib.suppress(OSError, AttributeError):
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
            # struct proc_bsdinfo is 136 bytes; pbi_start_tvsec / tvusec sit at 120 / 128.
            buf = ctypes.create_string_buffer(136)
            if libc.proc_pidinfo(int(pid), 3, 0, buf, 136) >= 136:
                sec, usec = struct.unpack_from("=QQ", buf.raw, 120)
                return f"{sec}.{usec}"
    return None


def _pid_alive(pid: int, expected_start: str | None) -> bool:
    """Whether *pid* is still the same live process on this host."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # Owned by another user -> PID was reused (or foreign).
        return False
    except OSError:
        return False
    if expected_start is not None:
        current_start = _pid_start_time(pid)
        if current_start is not None and current_start != expected_start:
            return False
    return True


def _current_abandon() -> threading.Event | None:
    """Return the active async cancellation event from ``cache.locks`` if loaded."""
    locks_mod = sys.modules.get("metabrowser.cache.locks")
    if locks_mod is None:
        return None
    waits = getattr(locks_mod, "_WAITS", None)
    event = getattr(waits, "abandon", None)
    return event if isinstance(event, threading.Event) else None


def _raise_abandoned(message: str) -> None:
    locks_mod = sys.modules.get("metabrowser.cache.locks")
    error_cls = getattr(locks_mod, "LockWaitAbandonedError", None)
    if isinstance(error_cls, type) and issubclass(error_cls, BaseException):
        raise error_cls(message)
    raise TimeoutError(message)


def _sleep_cancelable(seconds: float) -> None:
    """Sleep up to *seconds*, aborting immediately if ``run_lock_section`` cancelled."""
    abandon = _current_abandon()
    if abandon is None:
        time.sleep(seconds)
        return
    if abandon.wait(seconds):
        _raise_abandoned("abandoned a DirLock wait")


def _check_abandoned() -> None:
    abandon = _current_abandon()
    if abandon is not None and abandon.is_set():
        _raise_abandoned("abandoned a DirLock wait")


# ── DirLock ─────────────────────────────────────────────────────────────────────


class DirLock:
    """Cross-process directory lock using atomic ``mkdir`` and ``owner.json``.

    Used for NFS-safe configuration writes (``~/.config/metabrowser/``) and coarse
    SQLite WAL maintenance operations (``VACUUM``, ``clear_pulls``, unusable-catalog
    replacement, cold initialization, and SQLite ``< 3.51.3`` passive checkpoints).
    Never used on the hot SQLite WAL read/write path.

    Dead owners on the same host are reclaimed immediately via ``ESRCH`` / ``pid_start`` /
    ``boot_id`` inspection and atomic rename-aside; cross-host or stalled owners expire
    after *stale_s* without a heartbeat. Release verifies the held directory inode and
    ownership token before removing ``owner.json`` and calling ``rmdir``.
    """

    def __init__(
        self,
        parent: Path,
        name: str = MAINTENANCE_LOCK_NAME,
        *,
        timeout_s: float = DIR_LOCK_TIMEOUT_S,
        stale_s: float = DIR_LOCK_STALE_S,
        heartbeat_s: float = DIR_LOCK_HEARTBEAT_S,
        orphan_grace_s: float = DIR_LOCK_ORPHAN_GRACE_S,
    ) -> None:
        self._parent = parent
        self._name = name
        self._path = parent / name
        self._timeout_s = timeout_s
        self._stale_s = stale_s
        self._heartbeat_s = heartbeat_s
        self._orphan_grace_s = orphan_grace_s
        self._token: str = ""
        self._dir_fd: int | None = None
        self._dir_identity: tuple[int, int] | None = None
        self._owner_payload: dict[str, Any] = {}
        self._stop_heartbeat = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None

    @property
    def path(self) -> Path:
        return self._path

    @property
    def token(self) -> str:
        return self._token

    def acquire(self) -> DirLock:
        deadline = time.monotonic() + self._timeout_s
        delay = _DIR_LOCK_RETRY_FIRST_S
        my_host = socket.gethostname()
        my_boot = _boot_id()
        my_pid = os.getpid()
        my_start = _pid_start_time(my_pid)

        while True:
            _check_abandoned()
            try:
                os.mkdir(self._path, PRIVATE_DIRECTORY_MODE)
            except FileExistsError:
                if self._try_reclaim(my_host, my_boot):
                    delay = _DIR_LOCK_RETRY_FIRST_S
                    continue
                if time.monotonic() >= deadline:
                    raise DirLockTimeoutError(
                        errno.EBUSY, f"timed out acquiring directory lock {self._name}"
                    ) from None
                _sleep_cancelable(min(delay, max(0.0, deadline - time.monotonic())))
                delay = min(delay * 2, _DIR_LOCK_RETRY_MAX_S)
                continue

            # Directory created exclusively by this call; pin via dir_fd and publish owner.json.
            dir_fd = os.open(
                self._path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
            )
            try:
                os.fchmod(dir_fd, PRIVATE_DIRECTORY_MODE)
                info = os.fstat(dir_fd)
                now = time.time()
                self._token = secrets.token_hex(16)
                self._dir_fd = dir_fd
                self._dir_identity = (info.st_dev, info.st_ino)
                self._owner_payload = {
                    "host": my_host,
                    "boot_id": my_boot,
                    "pid": my_pid,
                    "pid_start": my_start,
                    "token": self._token,
                    "created_at": now,
                    "heartbeat_at": now,
                }
                self._write_owner_atomic(dir_fd, self._owner_payload)
            except BaseException:
                os.close(dir_fd)
                self._dir_fd = None
                self._dir_identity = None
                with contextlib.suppress(OSError):
                    shutil.rmtree(self._path, ignore_errors=True)
                raise

            self._start_heartbeat()
            return self

    def release(self) -> None:
        self._stop_heartbeat.set()
        thread = self._heartbeat_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._heartbeat_thread = None

        dir_fd = self._dir_fd
        expected_id = self._dir_identity
        expected_token = self._token
        self._dir_fd = None
        self._dir_identity = None
        if dir_fd is None or expected_id is None:
            return
        try:
            held = os.fstat(dir_fd)
            if (held.st_dev, held.st_ino) != expected_id:
                return
            owner = self._read_owner_from_fd(dir_fd)
            if owner is None or owner.get("token") != expected_token:
                # Ownership was lost or reclaimed; do not disturb the new holder.
                return
            with contextlib.suppress(FileNotFoundError):
                os.unlink("owner.json", dir_fd=dir_fd)
            # Only remove self._path when it still names our pinned directory inode.
            with contextlib.suppress(OSError):
                current = os.lstat(self._path)
                if (current.st_dev, current.st_ino) == expected_id:
                    os.rmdir(self._path)
        finally:
            os.close(dir_fd)

    def __enter__(self) -> DirLock:
        return self.acquire()

    def __exit__(self, *_exc: object) -> None:
        self.release()

    def _start_heartbeat(self) -> None:
        self._stop_heartbeat.clear()
        if self._heartbeat_s <= 0:
            return

        def beat() -> None:
            while not self._stop_heartbeat.wait(self._heartbeat_s):
                dir_fd = self._dir_fd
                if dir_fd is None:
                    return
                try:
                    owner = self._read_owner_from_fd(dir_fd)
                    if owner is None or owner.get("token") != self._token:
                        return
                    updated = {**self._owner_payload, "heartbeat_at": time.time()}
                    self._write_owner_atomic(dir_fd, updated)
                    self._owner_payload = updated
                except OSError:
                    return

        thread = threading.Thread(target=beat, name="metab-dirlock-heartbeat", daemon=True)
        self._heartbeat_thread = thread
        thread.start()

    @staticmethod
    def _write_owner_atomic(dir_fd: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        tmp_name = f".owner.{secrets.token_hex(8)}.tmp"
        fd = os.open(
            tmp_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            PRIVATE_FILE_MODE,
            dir_fd=dir_fd,
        )
        try:
            os.fchmod(fd, PRIVATE_FILE_MODE)
            view = memoryview(raw)
            written = 0
            while written < len(raw):
                written += os.write(fd, view[written:])
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            with contextlib.suppress(OSError):
                os.unlink(tmp_name, dir_fd=dir_fd)
            raise
        os.close(fd)
        os.replace(tmp_name, "owner.json", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)

    @staticmethod
    def _read_owner_from_fd(dir_fd: int) -> dict[str, Any] | None:
        try:
            fd = os.open("owner.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
        except OSError:
            return None
        try:
            data = os.read(fd, 8192)
        except OSError:
            return None
        finally:
            os.close(fd)
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _try_reclaim(self, my_host: str, my_boot: str) -> bool:
        """Inspect an existing lock directory and atomically rename it aside if dead/stale."""
        try:
            info = os.lstat(self._path)
        except FileNotFoundError:
            return True
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode):
            return False
        stale_id = (info.st_dev, info.st_ino)
        now = time.time()
        try:
            dir_fd = os.open(
                self._path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
            )
        except OSError:
            return False
        try:
            opened = os.fstat(dir_fd)
            if (opened.st_dev, opened.st_ino) != stale_id:
                return False
            owner = self._read_owner_from_fd(dir_fd)
        finally:
            os.close(dir_fd)

        reclaimable = False
        if owner is None:
            # Allow a brief window for a freshly created directory to finish writing owner.json.
            if now - info.st_mtime >= self._orphan_grace_s:
                reclaimable = True
        else:
            host = owner.get("host")
            boot = owner.get("boot_id")
            pid = owner.get("pid")
            pid_start = owner.get("pid_start")
            heartbeat_at = owner.get("heartbeat_at")
            if (
                isinstance(host, str)
                and host == my_host
                and (
                    (isinstance(boot, str) and boot and my_boot and boot != my_boot)
                    or (
                        isinstance(pid, int)
                        and not isinstance(pid, bool)
                        and not _pid_alive(pid, pid_start if isinstance(pid_start, str) else None)
                    )
                )
            ):
                reclaimable = True
            if not reclaimable and isinstance(heartbeat_at, (int, float)):
                if now - float(heartbeat_at) > self._stale_s:
                    reclaimable = True
            elif (
                not reclaimable
                and not isinstance(heartbeat_at, (int, float))
                and now - info.st_mtime >= self._orphan_grace_s
            ):
                reclaimable = True

        if not reclaimable:
            return False

        # Re-check inode identity immediately before atomic rename-aside.
        try:
            again = os.lstat(self._path)
            if (again.st_dev, again.st_ino) != stale_id:
                return False
        except OSError:
            return False
        trash = self._parent / f"{self._name}.stale.{secrets.token_hex(8)}"
        try:
            os.rename(self._path, trash)
        except FileNotFoundError:
            return True
        except OSError:
            return False
        shutil.rmtree(trash, ignore_errors=True)
        return True


__all__ = [
    "DIR_LOCK_HEARTBEAT_S",
    "DIR_LOCK_ORPHAN_GRACE_S",
    "DIR_LOCK_STALE_S",
    "DIR_LOCK_TIMEOUT_S",
    "MAINTENANCE_LOCK_NAME",
    "DirLock",
    "DirLockTimeoutError",
]
