"""Cross-process directory lock (``DirLock``) using atomic ``mkdir`` and ``owner.json``.

This module has zero ``sqlite3`` and zero ``metabrowser.cache`` imports so both local
configuration writers (``~/.config/metabrowser/`` on potentially NFS-backed ``$HOME``)
and coarse SQLite WAL maintenance (``LOCAL_SQLITE_POOL``) can share one lock primitive
without pulling SQLite or cache contracts into plain local-folder browsing.

Unlike BSD ``flock``, atomic ``mkdir`` + ``owner.json`` works reliably across NFSv3/v4
and SMB mounts without failing on ``ENOSYS`` / ``ENOLCK`` / ``EOPNOTSUPP`` or hanging on
wedged remote lock daemons. Every operation runs strictly through verified ``dir_fd``
descriptors enforcing T11 owner-only, ``O_NOFOLLOW``, mode, and ACL invariants. Same-host
dead holders are reclaimed immediately via ``ESRCH``, process start timestamp, per-host
identity, and immutable boot ID inspection; cross-host, orphan, or stalled holders expire
by local monotonic progress observation (immune to NFS client/server wall-clock skew).
Reclaim and release atomically claim ``owner.json`` inside the pinned ``dir_fd`` and
remove only empty directories with ``os.rmdir`` (never ``os.rename`` + ``shutil.rmtree``).
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import json
import math
import os
import secrets
import socket
import stat
import struct
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from metabrowser.home import (
    PRIVATE_DIRECTORY_MODE,
    PRIVATE_FILE_MODE,
    PrivateStorageError,
    PrivateStorageLocation,
    PrivateStorageViolation,
    finish_created_child_directory,
    open_verified_child_directory,
    verified_private_parent,
)

# Default lock name for coarse SQLite WAL maintenance (VACUUM, clear_pulls, < 3.51.3
# passive checkpoints).
MAINTENANCE_LOCK_NAME: Final = ".maintenance.lock"
# How long an acquirer waits for the lock unless it says otherwise. The page's deadline
# for a clear, ``SAVED_DATA_CLEAR_TIMEOUT_MS`` in ``static/plugin-sdk-views.js``, is kept
# above it (``tests/test_github_saved_data_deadline.py``), so a clear that waited the
# whole of it for a slow holder still answers the page.
DIR_LOCK_TIMEOUT_S: Final = 30.0
# Kept strictly below DIR_LOCK_TIMEOUT_S (and 5x DIR_LOCK_HEARTBEAT_S) so a default
# waiter reliably outlives one full stale interval before timing out.
DIR_LOCK_STALE_S: Final = 25.0
DIR_LOCK_HEARTBEAT_S: Final = 5.0
DIR_LOCK_ORPHAN_GRACE_S: Final = 2.0
_DIR_LOCK_RETRY_FIRST_S: Final = 0.005
_DIR_LOCK_RETRY_MAX_S: Final = 0.050
_MAX_POSIX_PID: Final = 0x7FFFFFFF
_MAX_OWNER_BYTES: Final = 8192
_RELEASE_WAIT_S: Final = 5.0
_GENERIC_HOSTNAMES: Final[frozenset[str]] = frozenset({"", "localhost", "localhost.localdomain"})
_DARWIN_LIBSYSTEM: Final = "/usr/lib/libSystem.B.dylib"
_DARWIN_PROC_PIDTBSDINFO: Final = 3
_DARWIN_PROC_BSDINFO_SIZE: Final = 136
_DARWIN_PROC_START_OFFSET: Final = 120


class DirLockTimeoutError(TimeoutError):
    """Acquiring a :class:`DirLock` exceeded its timeout."""


# ── Host & process identity ─────────────────────────────────────────────────────


@functools.cache
def _darwin_libsystem() -> ctypes.CDLL | None:
    """Load macOS ``libSystem`` once with explicit ctypes ``argtypes`` and ``restype``."""
    if sys.platform != "darwin":
        return None
    try:
        libc = ctypes.CDLL(_DARWIN_LIBSYSTEM, use_errno=True)
        libc.sysctlbyname.argtypes = (
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_void_p,
            ctypes.c_size_t,
        )
        libc.sysctlbyname.restype = ctypes.c_int
        libc.proc_pidinfo.argtypes = (
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        )
        libc.proc_pidinfo.restype = ctypes.c_int
        return libc
    except (OSError, AttributeError):
        return None


def _darwin_sysctl_string(name: bytes) -> str:
    """Query a NUL-terminated ASCII string sysctl on macOS, or empty string if unavailable."""
    libc = _darwin_libsystem()
    if libc is None:
        return ""
    buf = ctypes.create_string_buffer(128)
    size = ctypes.c_size_t(len(buf))
    ctypes.set_errno(0)
    with contextlib.suppress(OSError, ctypes.ArgumentError):
        if libc.sysctlbyname(name, buf, ctypes.byref(size), None, 0) == 0 and size.value > 0:
            raw = buf.raw[: size.value].split(b"\x00", 1)[0]
            return raw.decode("ascii", errors="ignore").strip()
    return ""


@functools.cache
def _boot_id() -> str:
    """Immutable identifier for the current OS boot, or empty string if unavailable.

    Uses ``/proc/sys/kernel/random/boot_id`` on Linux and ``kern.bootsessionuuid`` on
    macOS (unlike ``kern.boottime``, ``kern.bootsessionuuid`` does not shift across
    sleep/wake cycles or wall-clock/NTP steps).
    """
    if sys.platform.startswith("linux"):
        with contextlib.suppress(OSError):
            return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        return ""
    if sys.platform == "darwin":
        return _darwin_sysctl_string(b"kern.bootsessionuuid")
    return ""


@functools.cache
def _host_id() -> str:
    """Persistent per-host identifier to distinguish NFS clients sharing a hostname."""
    if sys.platform.startswith("linux"):
        for candidate in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            with contextlib.suppress(OSError):
                value = Path(candidate).read_text(encoding="ascii").strip()
                if value:
                    return value
        return ""
    if sys.platform == "darwin":
        return _darwin_sysctl_string(b"kern.uuid")
    return ""


def _pid_start_time(pid: int) -> str | None:
    """Process start timestamp for *pid* to detect PID reuse, or ``None`` if unavailable."""
    if isinstance(pid, bool) or pid <= 0 or pid > _MAX_POSIX_PID:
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
        libc = _darwin_libsystem()
        if libc is None:
            return None
        buf = ctypes.create_string_buffer(_DARWIN_PROC_BSDINFO_SIZE)
        ctypes.set_errno(0)
        with contextlib.suppress(OSError, OverflowError, ctypes.ArgumentError):
            if (
                libc.proc_pidinfo(
                    pid,
                    _DARWIN_PROC_PIDTBSDINFO,
                    0,
                    buf,
                    _DARWIN_PROC_BSDINFO_SIZE,
                )
                >= _DARWIN_PROC_BSDINFO_SIZE
            ):
                sec, usec = struct.unpack_from("=QQ", buf.raw, _DARWIN_PROC_START_OFFSET)
                return f"{sec}.{usec}"
    return None


def _pid_alive(pid: int, expected_start: str | None) -> bool:
    """Whether *pid* is still the same live process on this host."""
    if isinstance(pid, bool) or pid <= 0 or pid > _MAX_POSIX_PID:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError, OSError, OverflowError):
        # ProcessLookupError: dead. PermissionError: foreign user -> PID reused.
        return False
    if expected_start is not None:
        current_start = _pid_start_time(pid)
        if current_start is not None and current_start != expected_start:
            return False
    return True


def _validate_lock_name(name: str) -> str:
    """Require *name* to be a single safe path segment inside the parent directory."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
        raise ValueError(f"DirLock name must be a single path segment: {name!r}")
    return name


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"unsupported JSON constant in owner.json: {token}")


def _parse_finite_timestamp(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        ts = float(value)
    except (OverflowError, ValueError):
        return None
    return ts if math.isfinite(ts) else None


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


@dataclass(slots=True)
class _ReclaimTracker:
    """Per-acquirer local monotonic progress tracker for one observed lock directory inode."""

    observed_id: tuple[int, int] | None = None
    orphan_first_seen: float | None = None
    last_hb_value: float | None = None
    last_hb_changed_at: float | None = None

    def reset(self, observed_id: tuple[int, int] | None = None) -> None:
        self.observed_id = observed_id
        self.orphan_first_seen = None
        self.last_hb_value = None
        self.last_hb_changed_at = None


# ── DirLock ─────────────────────────────────────────────────────────────────────


class DirLock:
    """Cross-process directory lock using atomic ``mkdir`` and ``owner.json``.

    Used for NFS-safe configuration writes (``~/.config/metabrowser/``) and coarse
    SQLite WAL maintenance operations (``VACUUM``, ``clear_pulls``, unusable-catalog
    replacement, cold initialization, and SQLite ``< 3.51.3`` passive checkpoints).
    Never used on the hot SQLite WAL read/write path.

    All operations execute relative to a T11-verified parent ``dir_fd``. Dead owners on
    the same host are reclaimed immediately via ``ESRCH`` / ``pid_start`` / ``boot_id``
    inspection; cross-host, orphan, or stalled owners expire after *stale_s* (or
    *orphan_grace_s*) of local monotonic observation without assuming clock sync across
    NFS clients and servers. Reclaim and release atomically claim ``owner.json`` inside
    the pinned ``dir_fd`` and remove only empty directories via ``os.rmdir``.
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
        _validate_lock_name(name)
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
        self._parent_identity: tuple[int, int] | None = None
        self._owner_payload: dict[str, Any] = {}
        self._stop_heartbeat = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None
        self._fd_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._deferred_release = False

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
        my_host_id = _host_id()
        my_boot = _boot_id()
        my_pid = os.getpid()
        my_start = _pid_start_time(my_pid)
        tracker = _ReclaimTracker()

        while True:
            _check_abandoned()
            retry_immediately = False
            acquired = False

            with verified_private_parent(self._parent) as parent_fd:
                parent_stat = os.fstat(parent_fd)
                parent_identity = (parent_stat.st_dev, parent_stat.st_ino)
                try:
                    os.mkdir(self._name, PRIVATE_DIRECTORY_MODE, dir_fd=parent_fd)
                except FileExistsError:
                    if self._try_reclaim(parent_fd, my_host, my_host_id, my_boot, tracker):
                        retry_immediately = True
                else:
                    # Directory created exclusively by this call; verify & publish via dir_fd.
                    try:
                        dir_fd = finish_created_child_directory(parent_fd, self._name, self._path)
                    except FileNotFoundError:
                        retry_immediately = True
                    except PrivateStorageError as exc:
                        if exc.replaced:
                            retry_immediately = True
                        else:
                            raise
                    else:
                        info = os.fstat(dir_fd)
                        dir_identity = (info.st_dev, info.st_ino)
                        now = time.time()
                        token = secrets.token_hex(16)
                        payload: dict[str, Any] = {
                            "host": my_host,
                            "host_id": my_host_id,
                            "boot_id": my_boot,
                            "pid": my_pid,
                            "pid_start": my_start,
                            "token": token,
                            "created_at": now,
                            "heartbeat_at": now,
                        }
                        try:
                            self._write_owner_atomic(dir_fd, payload)
                            # Confirm our pinned directory is still the directory named at
                            # self._name before entering the critical section.
                            current = os.stat(self._name, dir_fd=parent_fd, follow_symlinks=False)
                        except FileNotFoundError:
                            self._cleanup_aborted_dir(parent_fd, dir_fd, dir_identity)
                            retry_immediately = True
                        except BaseException:
                            self._cleanup_aborted_dir(parent_fd, dir_fd, dir_identity)
                            raise
                        else:
                            if (current.st_dev, current.st_ino) != dir_identity:
                                self._cleanup_aborted_dir(parent_fd, dir_fd, dir_identity)
                                retry_immediately = True
                            else:
                                with self._fd_lock:
                                    self._token = token
                                    self._dir_fd = dir_fd
                                    self._dir_identity = dir_identity
                                    self._parent_identity = parent_identity
                                    self._owner_payload = payload
                                with self._state_lock:
                                    self._deferred_release = False
                                acquired = True

            if acquired:
                self._start_heartbeat()
                return self
            if retry_immediately:
                delay = _DIR_LOCK_RETRY_FIRST_S
                continue
            if time.monotonic() >= deadline:
                raise DirLockTimeoutError(
                    errno.EBUSY, f"timed out acquiring directory lock {self._name}"
                ) from None
            _sleep_cancelable(min(delay, max(0.0, deadline - time.monotonic())))
            delay = min(delay * 2, _DIR_LOCK_RETRY_MAX_S)

    def _cleanup_aborted_dir(
        self, parent_fd: int, dir_fd: int, dir_identity: tuple[int, int]
    ) -> None:
        """Clean entries inside *dir_fd*, ``rmdir`` only if identity still matches, and close."""
        try:
            with contextlib.suppress(PrivateStorageError, OSError):
                self._clean_dir_entries(dir_fd)
            with contextlib.suppress(OSError):
                current = os.stat(self._name, dir_fd=parent_fd, follow_symlinks=False)
                if (current.st_dev, current.st_ino) == dir_identity:
                    os.rmdir(self._name, dir_fd=parent_fd)
        finally:
            os.close(dir_fd)

    def release(self) -> None:
        self._stop_heartbeat.set()
        thread = self._heartbeat_thread
        self._heartbeat_thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=_RELEASE_WAIT_S)

        if self._fd_lock.acquire(timeout=_RELEASE_WAIT_S):
            try:
                self._finish_release_locked()
            finally:
                self._fd_lock.release()
            return

        # The heartbeat thread is stuck in uninterruptible I/O holding _fd_lock.
        # Transfer teardown ownership so beat() completes cleanup and closes dir_fd
        # when it unblocks rather than closing a descriptor another thread still uses.
        with self._state_lock:
            self._deferred_release = True
        if self._fd_lock.acquire(blocking=False):
            try:
                self._finish_release_locked()
            finally:
                self._fd_lock.release()

    def _finish_release_locked(self) -> None:
        """Tear down ``owner.json``, remove empty lock dir via verified ``parent_fd``, and close."""
        dir_fd = self._dir_fd
        expected_id = self._dir_identity
        expected_token = self._token
        parent_identity = self._parent_identity
        self._dir_fd = None
        self._dir_identity = None
        self._parent_identity = None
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
            # Atomically claim owner.json inside dir_fd so a concurrent reclaimer cannot
            # also claim and race teardown of this directory.
            claim = f".release.{secrets.token_hex(8)}.tmp"
            try:
                os.rename("owner.json", claim, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
            except OSError:
                return
            with contextlib.suppress(PrivateStorageError, OSError):
                self._clean_dir_entries(dir_fd)
            with (
                contextlib.suppress(PrivateStorageError, OSError),
                verified_private_parent(self._parent) as parent_fd,
            ):
                pstat = os.fstat(parent_fd)
                if parent_identity is not None and (pstat.st_dev, pstat.st_ino) != parent_identity:
                    return
                current = os.stat(self._name, dir_fd=parent_fd, follow_symlinks=False)
                if (current.st_dev, current.st_ino) == expected_id:
                    os.rmdir(self._name, dir_fd=parent_fd)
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
                with self._fd_lock:
                    if self._stop_heartbeat.is_set() or self._dir_fd is None:
                        break
                    dir_fd = self._dir_fd
                    try:
                        owner = self._read_owner_from_fd(dir_fd)
                        if owner is None or owner.get("token") != self._token:
                            break
                        updated = {**self._owner_payload, "heartbeat_at": time.time()}
                        self._write_owner_atomic(dir_fd, updated)
                        self._owner_payload = updated
                    except OSError:
                        break
            with self._state_lock:
                deferred = self._deferred_release
            if deferred:
                with self._fd_lock:
                    self._finish_release_locked()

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
        try:
            os.replace(tmp_name, "owner.json", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name, dir_fd=dir_fd)
            raise

    @staticmethod
    def _read_owner_from_fd(dir_fd: int, filename: str = "owner.json") -> dict[str, Any] | None:
        try:
            fd = os.open(
                filename,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                dir_fd=dir_fd,
            )
        except OSError:
            return None
        try:
            st = os.fstat(fd)
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_uid != os.geteuid()
                or st.st_nlink != 1
                or st.st_size > _MAX_OWNER_BYTES
            ):
                return None
            chunks: list[bytes] = []
            remaining = _MAX_OWNER_BYTES + 1
            while remaining > 0:
                chunk = os.read(fd, remaining)
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            data = b"".join(chunks)
            if len(data) > _MAX_OWNER_BYTES:
                return None
        except OSError:
            return None
        finally:
            os.close(fd)
        try:
            parsed = json.loads(data.decode("utf-8"), parse_constant=_reject_json_constant)
        except (UnicodeDecodeError, ValueError, RecursionError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _clean_dir_entries(self, dir_fd: int) -> None:
        """Unlink owner-owned non-directory entries inside pinned *dir_fd* without recursion."""
        list_fd = os.open(
            ".", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd
        )
        try:
            entries = os.listdir(list_fd)
        finally:
            os.close(list_fd)
        uid = os.geteuid()
        for entry in entries:
            try:
                st = os.stat(entry, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if st.st_uid != uid:
                raise PrivateStorageError(
                    PrivateStorageViolation.FOREIGN_OWNER,
                    PrivateStorageLocation.ENTRY,
                    self._path / entry,
                )
            if not stat.S_ISDIR(st.st_mode):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(entry, dir_fd=dir_fd)

    def _try_reclaim(
        self,
        parent_fd: int,
        my_host: str,
        my_host_id: str,
        my_boot: str,
        tracker: _ReclaimTracker,
    ) -> bool:
        """Inspect an existing lock directory via *parent_fd* and reclaim it if dead or stale."""
        try:
            dir_fd = open_verified_child_directory(parent_fd, self._name, self._path)
        except FileNotFoundError:
            tracker.reset()
            return True
        except PrivateStorageError as exc:
            if exc.replaced:
                return False
            raise
        except OSError:
            return False

        try:
            opened = os.fstat(dir_fd)
            stale_id = (opened.st_dev, opened.st_ino)
            if tracker.observed_id != stale_id:
                tracker.reset(stale_id)

            owner = self._read_owner_from_fd(dir_fd)
            mono_now = time.monotonic()
            reclaimable = False
            expected_token: str | None = None

            if owner is None:
                if tracker.orphan_first_seen is None:
                    tracker.orphan_first_seen = mono_now
                if mono_now - tracker.orphan_first_seen >= self._orphan_grace_s:
                    reclaimable = True
            else:
                raw_token = owner.get("token")
                expected_token = raw_token if isinstance(raw_token, str) else None
                owner_host_id = owner.get("host_id")
                host = owner.get("host")
                boot = owner.get("boot_id")
                pid = owner.get("pid")
                pid_start = owner.get("pid_start")

                if isinstance(owner_host_id, str) and owner_host_id and my_host_id:
                    same_host = owner_host_id == my_host_id
                    generic_host_fallback = False
                else:
                    same_host = isinstance(host, str) and bool(host) and host == my_host
                    generic_host_fallback = (
                        isinstance(host, str) and host.strip().lower() in _GENERIC_HOSTNAMES
                    )

                if same_host:
                    pid_start_str = pid_start if isinstance(pid_start, str) else None
                    boot_mismatch = (
                        isinstance(boot, str) and bool(boot) and bool(my_boot) and boot != my_boot
                    )
                    if (
                        isinstance(pid, int)
                        and not isinstance(pid, bool)
                        and not _pid_alive(pid, pid_start_str)
                    ) or (boot_mismatch and not generic_host_fallback):
                        reclaimable = True

                if not reclaimable:
                    hb = _parse_finite_timestamp(owner.get("heartbeat_at"))
                    if hb is None:
                        if tracker.orphan_first_seen is None:
                            tracker.orphan_first_seen = mono_now
                        if mono_now - tracker.orphan_first_seen >= self._orphan_grace_s:
                            reclaimable = True
                    else:
                        if tracker.last_hb_value is None or hb != tracker.last_hb_value:
                            tracker.last_hb_value = hb
                            tracker.last_hb_changed_at = mono_now
                        if (
                            tracker.last_hb_changed_at is not None
                            and mono_now - tracker.last_hb_changed_at >= self._stale_s
                        ):
                            reclaimable = True

            if not reclaimable:
                return False

            if owner is not None:
                claim = f".reclaim.{secrets.token_hex(8)}.tmp"
                try:
                    os.rename("owner.json", claim, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                except OSError:
                    return False
                if expected_token is not None:
                    claimed = self._read_owner_from_fd(dir_fd, claim)
                    if claimed is not None and claimed.get("token") != expected_token:
                        with contextlib.suppress(OSError):
                            os.replace(claim, "owner.json", src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
                        return False

            self._clean_dir_entries(dir_fd)

            try:
                current = os.stat(self._name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                tracker.reset()
                return True
            except OSError:
                return False
            if (current.st_dev, current.st_ino) != stale_id:
                return False
            try:
                os.rmdir(self._name, dir_fd=parent_fd)
            except FileNotFoundError:
                tracker.reset()
                return True
            except OSError:
                return False
            tracker.reset()
            return True
        finally:
            os.close(dir_fd)


__all__ = [
    "DIR_LOCK_HEARTBEAT_S",
    "DIR_LOCK_ORPHAN_GRACE_S",
    "DIR_LOCK_STALE_S",
    "DIR_LOCK_TIMEOUT_S",
    "MAINTENANCE_LOCK_NAME",
    "DirLock",
    "DirLockTimeoutError",
]
