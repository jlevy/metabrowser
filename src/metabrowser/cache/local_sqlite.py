"""Consumer-agnostic local SQLite WAL pool, read-only matrix, and maintenance DirLock.

Every SQLite database Metabrowser owns (the GitHub pull-request catalog and SoftSchema's
collection snapshot cache) opens through this module instead of calling ``sqlite3.connect``
directly. It enforces five invariants by construction:

1. **Hardened WAL profile.** Writable connections apply
   :func:`metabrowser.sqlite_access.apply_settings`, ``journal_mode=WAL``,
   ``synchronous=NORMAL``, ``busy_timeout=5000``, ``foreign_keys=ON``,
   ``temp_store=MEMORY``, ``cache_size=-4096`` (or caller bound), and
   ``wal_autocheckpoint=1000`` gated on SQLite ``>= 3.51.3`` (falling back to
   ``wal_autocheckpoint=0`` plus passive checkpointing under :class:`DirLock` on older
   libraries to avoid the 3.7.0–3.51.2 concurrent WAL-reset race).
2. **No read-to-write upgrade deadlocks.** Writes run on ``isolation_level=None`` with
   explicit ``BEGIN IMMEDIATE`` and bounded jittered retries on ``SQLITE_BUSY`` /
   ``SQLITE_BUSY_SNAPSHOT`` (5 ms to 100 ms, capped at 5 s).
3. **Zero POSIX lock drops and O(1) descriptors.** At most one pooled write connection and
   one pooled read connection stay open per ``(home_dev, home_ino, relative_path)`` key.
   Cold ``0 -> 1`` admission opens and closes raw inspection descriptors *before*
   ``sqlite3.connect`` when zero connections exist in this process; hot per-call checks
   verify privacy and ``(st_dev, st_ino)`` via FD-free
   :meth:`metabrowser.home.PrivateDirectory.verify_entry` (zero file opens or closes while
   connected). Reads of a database with no pooled connection take turns within the
   process (:class:`_Turn`), one thread looking at its files and keeping its turn until
   its connection is closed, so the same holds between them. A close of the pooled
   connections waits for the uses in progress and keeps new ones waiting until it is done
   (:class:`_DatabaseSlot`), so it holds between them and a close as well. Every such
   wait has a bound and an error that names it. What another process puts at a
   database's name while a connection is opened on it is not taken for that database's
   own (:func:`_first_use`).
4. **Four-case read-only and zero-side-effect GET WAL matrix.** Active pooled databases
   reuse the pooled read connection; quiescent WAL files open ``?mode=ro&immutable=1`` with
   pre/post validation; live external dirty WALs open ``?mode=ro`` (falling through on
   read-only permissions); unowned or unwritable dirty WALs read from a bounded private
   ``0700`` ``$TMPDIR`` copy (reusing :func:`metabrowser.sqlite_access._private_copy` and
   :data:`metabrowser.sqlite_access.COPY_MAX_BYTES`). A stopped server leaves such a log
   behind, so this is the ordinary state of a database nobody has open. A caller that
   keeps the copy (:meth:`LocalSqlitePool.copy_database`) has it made where it will
   stay, bounded by what that caller allows. A caller that reads another owner's
   database and must write nothing beside it can ask for such a log to be read where it
   stands (*in_place* of :meth:`LocalSqlitePool.read_connection`).
5. **Deterministic teardown.** Pooled connections run ``PRAGMA optimize`` on clean write
   close and close automatically on :func:`metabrowser.storage_lease.cache_use_scope` exit,
   ``clear_pulls``, observed inode replacement, and between tests, once nothing of this
   process uses them; where a use does not end in time they stay open and serve. Forked
   children detach from parent handles without invoking ``sqlite3_close`` on inherited
   connections.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import json
import logging
import os
import random
import re
import secrets
import shutil
import socket
import sqlite3
import stat
import struct
import sys
import tempfile
import threading
import time
import weakref
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser import sqlite_access
from metabrowser.cache import locks as cache_locks
from metabrowser.cache.atomic import sync_directory
from metabrowser.home import (
    PRIVATE_DIRECTORY_MODE,
    PRIVATE_FILE_MODE,
    PrivateStorageError,
    PrivateStorageLocation,
    PrivateStorageViolation,
    open_private_file,
    private_directory,
    rename_without_replacing,
)
from metabrowser.storage_lease import (
    CacheUseScope,
    current_cache_use_scope,
    register_scope_close_callback,
)

log = logging.getLogger(__name__)

# ── WAL profile constants ───────────────────────────────────────────────────────

# SQLite 3.51.3 fixed the rare 3.7.0–3.51.2 WAL-reset race when two processes open and
# checkpoint concurrently (fsqlite#12). Older libraries disable autocheckpoint and run
# PASSIVE checkpoints under DirLock instead.
AUTOCHECKPOINT_MIN_LIBRARY: Final = (3, 51, 3)
# Steady-state WAL target (~4 MiB at 4 KiB pages) on SQLite >= 3.51.3.
WAL_AUTOCHECKPOINT_PAGES: Final = 1000
# `-wal` byte threshold that triggers a DirLock-serialized PASSIVE checkpoint on < 3.51.3.
WAL_FALLBACK_CHECKPOINT_BYTES: Final = 4 * 1024 * 1024
BUSY_TIMEOUT_MS: Final = 5000
DEFAULT_CACHE_KIB: Final = 4096
DEFAULT_READ_OPCODES: Final = 100_000
# Bounded jittered retry window on SQLITE_BUSY / SQLITE_BUSY_SNAPSHOT for write commits.
WRITE_RETRY_MIN_S: Final = 0.005
WRITE_RETRY_MAX_S: Final = 0.100
WRITE_RETRY_BUDGET_S: Final = 5.0
# Short busy-timeout slice used during BEGIN IMMEDIATE when an async caller can cancel,
# so a cancelled waiter stops promptly and never commits after cancellation.
_CANCELABLE_BUSY_SLICE_MS: Final = 50
# Lock-free read validation window: twice Linux's 10 ms HZ=100 jiffy (APFS is 1 ns).
# Only waited when a cold immutable read observes a fresh mtime within this window.
_RACY_MTIME_S: Final = 0.02
_READ_RETRY_BUDGET_S: Final = 1.5
# How long a read of a database this process has no pooled connection to waits for
# another thread's read of it to end (:class:`_Turn`), after which it is a read that
# could not be made now (:class:`ReadTurnError`). As long as a connection waits for
# another process's lock, which is the wait that holds such a read up: the read that
# waits on the database's owner is let go by that timeout, and the reads behind it wait
# for it no longer than it waited itself.
#
# Measured 2026-12-26 on SQLite 3.55.0 and Linux, with a catalog whose pending lock a
# process held for good and three waves of eight list reads two seconds apart. Before
# reads took turns every read failed 5.0 s after it began. With this bound each failed
# within 8.0 s, and the last 10.0 s after the first began. With no bound they failed
# one after another, 5.0 s to 116 s after they began. Where nothing holds a read up,
# eight threads reading one such catalog at once took about 5 ms a read at the median,
# against 10 to 30 ms before they took turns: about 30 on 4 CPUs at a load near 1, and
# about 10 at a load near 5.
#
# The bound is not set for a queue of reads that each cost much, and such a queue can
# outlast it with no owner in the way. A store left with its log by a stopped server is
# read through a private copy of all of it (case 4 of read_connection) until this
# process first writes it, one copy for a read and one read at a time. Measured the
# same day on 4 CPUs at a load of 2.4 to 2.8 with a store of 60.3 MiB, near the most a
# private copy is made of: one read alone took 42 ms; of 64 begun at once the last was
# answered after 2.7 s; of 128, after 5.0 s, and 1 to 4 gave up; of 160, 122 were
# answered and 38 gave up. A read that gives up says the database is in use, and nothing
# of what it holds. Not every caller keeps the two apart. The GitHub catalog's reads do
# only in a wait of their own (``catalog_wait``): those of an answer about a list, and
# those of a job deciding what to ask GitHub. Most of its reads made alone answer as for
# a catalog with nothing saved.
COLD_READ_TURN_WAIT_S: Final = BUSY_TIMEOUT_MS / 1000.0
# How long one use of a database waits for this process's other uses of it to make way,
# where that is not a read's wait for its turn: a close of the pooled connections for the
# uses in progress, a use that arrives meanwhile for that close, a writer's first open
# for the reads that have no pooled connection, and such a read for that open
# (:class:`_DatabaseSlot`). At the bound the close has not happened
# (:class:`PoolCloseTimeoutError`), and the read or the write was not begun
# (:class:`ReadTurnError`, :class:`WriteTurnError`). Twice the wait for another
# process's lock: a use that waited the whole of that wait and then did its work is
# waited for, and one that holds on longer is not.
#
# Measured 2026-12-26 on SQLite 3.55.0 and Linux, 4 CPUs at a load near 11, with a
# database of 30,000 pull requests (55.4 MiB). The longest use was a `VACUUM`, 0.34 s;
# a write of every row took 85 ms, a page of 100 rows at most 38 ms, and a close after
# them 27 ms. With eight readers, a writer, and a close every 0.2 s for 20 s, a close
# waited at most 10 ms for the uses, a use at most 37 ms for a close, and a writer's
# first open at most 36 ms. So what reaches the bound is a use that is stuck or waits on
# another process, and not one that is slow.
SLOT_WAIT_S: Final = 2 * BUSY_TIMEOUT_MS / 1000.0
# The oldest SQLite on which reading an unowned log where it stands was measured
# (2026-12-25, and on 3.55.0; `tests/test_local_sqlite_wal.py` holds what was seen). Asked
# to open a log's index read-only (`readonly_shm=1`), SQLite since 3.22.0 does not
# believe an index no live connection vouches for, and reads the log through one it
# builds in its own memory. A library older than 3.22.0 believes that file as it lies,
# and one older than what was measured takes the private copy.
UNOWNED_LOG_IN_PLACE_MIN_LIBRARY: Final = (3, 45, 1)
# Disable CPython's per-connection LRU statement cache (matching sqlite_access._connection).
# On free-threaded Python (3.14t, PEP 703 biased refcounting), a pooled connection with
# check_same_thread=False prepares statements on worker threads; closing it from another
# thread decrefs worker-owned sqlite3.Statement and LRU list nodes from a non-owning thread,
# deferring their finalization until cyclic GC runs and leaving sqlite3_close_v2() with
# open zombie FDs, uncheckpointed WAL, and retained locks. Measured overhead on Python 3.14t
# is ~1.3 us/query (10,000 point lookups: 24.2 ms vs 11.5 ms).
_CACHED_STATEMENTS: Final = 0
_SIDECARS: Final = sqlite_access.SIDECAR_SUFFIXES
# What ends the name of a database :meth:`LocalSqlitePool.initialize_from` is building.
_STAGED_SUFFIX: Final = ".staged"

# Coarse maintenance DirLock defaults (VACUUM, clear_pulls, < 3.51.3 passive checkpoint).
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

# Primary result codes indicating a read-only / permission denial on Case 3 `?mode=ro`
# against a live WAL whose `-shm` cannot be opened/mapped RW -> fall through to Case 4.
_READONLY_SQLITE_CODES: Final = frozenset(
    {sqlite3.SQLITE_READONLY, sqlite3.SQLITE_PERM, sqlite3.SQLITE_CANTOPEN}
)
_READONLY_OS_ERRNOS: Final = frozenset({errno.EACCES, errno.EPERM, errno.EROFS})
_NO_ROOM_ERRNOS: Final = frozenset({errno.ENOSPC, errno.EDQUOT})


class NotSqliteDatabaseError(ValueError):
    """The target file is non-empty and does not start with SQLite's header magic."""


class EmptyDatabaseError(ValueError):
    """The target file is zero bytes long when opened for reading."""


class OversizedUnrecoveredWalError(OSError):
    """An unrecovered dirty WAL plus main file exceeds COPY_MAX_BYTES for a read-only copy."""


class UnownedLogError(OSError):
    """The database's log or journal holds what no connection can read where it stands.

    A write-ahead log with frames that no live connection holds, or that this process
    may not join the holder of: a read then goes through a private copy, and a caller
    that asked for none hears this, as does one whose copy the temporary folder has no
    room for. Or a rollback journal whose writer died inside its transaction: only a
    connection that may write rolls it back, so every read hears this. No wait ends
    either state, so it is raised at once and is not the database in use
    (:class:`ReadRaceError`): the next write ends it, by opening the database.
    """


# What a NameTakenError says, which a reader may be shown: it names no path.
_NAME_TAKEN: Final = (
    "another program made a file at the database's name while it was being published"
)


class NameTakenError(FileExistsError):
    """A database was not published: another program made a file at its name first.

    Between the name going and the new database taking it
    (:meth:`LocalSqlitePool._publish_in_place`), a program that opens the name as plain
    SQLite does makes a file there, which this pool never does. That file is the other
    program's, and is left as it is, so the database the caller asked for is not there
    and nothing of the caller's may be written there. No wait ends it: only removing what
    holds the name does. ``strerror`` says so without naming a path.
    """


class CopyTooLargeError(OSError):
    """The database is larger than the caller of a copy lets the copy be."""


class CopyTargetError(OSError):
    """Writing a copy failed where the copy is kept, or may have.

    It says nothing about the database being copied. ``errno`` is the failure's own
    where it has one, as for no room on the disk.
    """


class DirLockTimeoutError(TimeoutError):
    """Acquiring a maintenance DirLock exceeded its timeout."""


class ReadRaceError(sqlite3.OperationalError):
    """A read met a writer's changes or locks on every try until its retry budget ended.

    It says the database's owner is writing, and nothing about what the database holds.
    What stopped the last try is its cause, and ends its message.
    """


class ReadTurnError(ReadRaceError):
    """A read waited its bound for this process's own use of the database to make way.

    :data:`COLD_READ_TURN_WAIT_S` for another read this process has open, or
    :data:`SLOT_WAIT_S` for a writer's first open or for a close of the pooled
    connections; or, for each, as long as its caller said. The database is in use, as
    for any :class:`ReadRaceError`, but by this process: it says nothing about the
    database's owner, nor about what the database holds.
    """


class WriteTurnError(sqlite3.OperationalError):
    """A writer waited its bound for this process's own use of the database.

    The bound is :data:`SLOT_WAIT_S`, or the time its caller gave (*turn_until* of
    :meth:`LocalSqlitePool.write_connection`). It waited for the reads this process has
    open with no pooled connection, which a writer's first open waits out, for a close of
    the pooled connections, or—when its caller gave *turn_until*—for another thread's
    write of the database. The write was not begun. As for :class:`ReadTurnError`, it
    says nothing about the database's owner, nor about what the database holds.
    """


class PoolCloseTimeoutError(TimeoutError):
    """Closing a database's pooled connections waited its bound for the uses of them.

    The close did not happen: the connections are open as they were and the database
    is served as before. ``strerror`` says so without naming a path.
    """


class NestedUseError(sqlite3.ProgrammingError):
    """A thread asked for a use of a database that the use it has open of it rules out.

    Inside its own write a thread may read the database, and that is all. A write or a
    close of the connections inside any use, and a read inside another through the
    pooled connection, would wait for the calling thread itself, or for a thread that
    waits for it. A read inside one with no pooled connection, or inside a writer's
    first open, would look at the files under the connection already open there, and
    drop its locks (:class:`_Turn`). So each is refused at once. It is the caller's
    mistake, and says nothing about the database.
    """


def _read_turn_busy() -> ReadTurnError:
    return ReadTurnError("another read of the database is still open in this process")


def _read_held_up() -> ReadTurnError:
    return ReadTurnError("this process is opening or closing its connections to the database")


def _write_turn_busy() -> WriteTurnError:
    return WriteTurnError("another write of the database is still open in this process")


def _write_held_up() -> WriteTurnError:
    return WriteTurnError(
        "this process has reads of the database open, or is closing its connections to it"
    )


class _RetryableReadError(Exception):
    """A lock-free read observed concurrent file changes and should retry from the top."""


def run_retried_read[T](
    open_connection: Callable[[], contextlib.AbstractContextManager[sqlite3.Connection]],
    fn: Callable[[sqlite3.Connection], T],
    *,
    deadline: float | None = None,
) -> T:
    """Run *fn* on a connection from *open_connection*, retrying lock-free validation races."""

    def attempt() -> T:
        with open_connection() as conn:
            return fn(conn)

    return _run_retried(attempt, deadline=deadline)


def _run_retried[T](attempt: Callable[[], T], *, deadline: float | None = None) -> T:
    """Run *attempt* until it meets no change to the files it read without a lock."""
    retry_deadline = deadline if deadline is not None else time.monotonic() + _READ_RETRY_BUDGET_S
    wait = sqlite_access.RETRY_FIRST_SECONDS
    while True:
        try:
            return attempt()
        except _RetryableReadError as exc:
            if time.monotonic() >= retry_deadline:
                raise ReadRaceError(f"the database stayed busy or kept changing: {exc}") from exc
            _sleep_cancelable(min(wait, max(0.0, retry_deadline - time.monotonic())))
            wait = min(wait * 2, sqlite_access.RETRY_MAX_SECONDS)


# ── Host & process identity for DirLock ─────────────────────────────────────────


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
    """Return the active async cancellation event from ``run_lock_section``, if any."""
    event = getattr(cache_locks._WAITS, "abandon", None)  # pyright: ignore[reportPrivateUsage]
    return event if isinstance(event, threading.Event) else None


def _sleep_cancelable(seconds: float) -> None:
    """Sleep up to *seconds*, aborting immediately if ``run_lock_section`` cancelled."""
    abandon = _current_abandon()
    if abandon is None:
        time.sleep(seconds)
        return
    if abandon.wait(seconds):
        raise cache_locks.LockWaitAbandonedError("abandoned a SQLite wait")


def _check_abandoned() -> None:
    abandon = _current_abandon()
    if abandon is not None and abandon.is_set():
        raise cache_locks.LockWaitAbandonedError("abandoned a SQLite wait")


# ── Coarse maintenance DirLock ──────────────────────────────────────────────────


class DirLock:
    """Cross-process directory lock using atomic ``mkdir`` and ``owner.json``.

    Used exclusively for coarse maintenance operations (``VACUUM``, ``clear_pulls``,
    unusable-catalog replacement, cold initialization, and SQLite ``< 3.51.3`` passive
    checkpoints). Never used on the hot SQLite WAL read/write path.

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
                        errno.EBUSY, f"timed out acquiring maintenance lock {self._name}"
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


# ── Cold 0 -> 1 admission observation ────────────────────────────────────────────


def _stat_path(path: Path) -> sqlite_access.FileState | None:
    try:
        return sqlite_access.FileState.of(os.stat(path, follow_symlinks=False))
    except FileNotFoundError:
        return None


def _read_head_no_follow(path: Path, size: int) -> bytes:
    fd = os.open(
        path,
        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | os.O_CLOEXEC,
    )
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file")
        return os.pread(fd, size, 0)
    finally:
        os.close(fd)


def _observe_cold_under_private_directory(
    home: Path,
    relative_path: str,
    *,
    write: bool,
) -> tuple[tuple[int, int], sqlite_access.Observation]:
    """Run cold ``0 -> 1`` admission inside one ``private_directory`` verification.

    Opens and closes the main database and any present sidecars *before* ``sqlite3.connect``
    is called (when zero connections exist in this process, so closing drops zero locks).
    Returns ``((home_dev, home_ino), Observation)``.
    """
    flags = os.O_RDWR if write else os.O_RDONLY
    directory, _, name = relative_path.rpartition("/")
    db_path = home / relative_path

    with private_directory(home, directory, shared="refuse") as entries:
        home_info = os.lstat(home)
        home_id = (home_info.st_dev, home_info.st_ino)
        journal: sqlite_access.FileState | None = None
        journal_live = False
        journal_unowned = False
        wal: sqlite_access.FileState | None = None
        wal_header = b""
        shm: sqlite_access.FileState | None = None
        shm_in_use = False

        main_fd = entries.open(name, flags)
        try:
            main_stat = os.fstat(main_fd)
            header = os.pread(main_fd, sqlite_access.HEADER_BYTES, 0)

            # Inspect sidecars under the same single ancestor walk.
            for suffix in _SIDECARS:
                try:
                    side_fd = entries.open(name + suffix, flags)
                except FileNotFoundError:
                    continue
                try:
                    side_stat = os.fstat(side_fd)
                    side_state = sqlite_access.FileState.of(side_stat)
                    if suffix == "-journal":
                        journal = side_state
                        if side_stat.st_size > 0:
                            journal_live = any(
                                os.pread(side_fd, sqlite_access.JOURNAL_HEADER_BYTES, 0)
                            )
                    elif suffix == "-wal":
                        wal = side_state
                        if side_stat.st_size > 0:
                            wal_header = os.pread(side_fd, sqlite_access.WAL_HEADER_BYTES, 0)
                    elif suffix == "-shm":
                        shm = side_state
                        if wal is not None and wal.size > sqlite_access.WAL_HEADER_BYTES:
                            shm_in_use = sqlite_access._index_in_use(side_fd)  # pyright: ignore[reportPrivateUsage]
                finally:
                    os.close(side_fd)
            if journal_live and (wal is None or wal.size <= sqlite_access.WAL_HEADER_BYTES):
                # Asked after the journal was seen: a writer that began since holds its
                # lock before it writes a journal, so one that is alive is seen here. One
                # that ended since took its journal away before it let its lock go, so
                # the journal has no writer only if it is still there.
                journal_unowned = (
                    not sqlite_access._held_for_writing(main_fd)  # pyright: ignore[reportPrivateUsage]
                    and _stat_path(sqlite_access.sidecar(db_path, "-journal")) == journal
                )
        finally:
            os.close(main_fd)

    obs = sqlite_access.Observation(
        path=db_path,
        main=sqlite_access.FileState.of(main_stat),
        header=header,
        journal=journal,
        journal_live=journal_live,
        wal=wal,
        wal_header=wal_header,
        shm=shm,
        shm_in_use=shm_in_use,
        observed_ns=time.time_ns(),
        journal_unowned=journal_unowned,
    )
    return home_id, obs


def _reobserve_fast(path: Path) -> sqlite_access.Observation | None:
    """Re-stat *path* and its sidecars without re-walking home ancestors (post-read check)."""
    try:
        main_state = _stat_path(path)
        if main_state is None:
            return None
        header = _read_head_no_follow(path, sqlite_access.HEADER_BYTES)
    except OSError:
        return None
    if len(header) < sqlite_access.HEADER_BYTES:
        return None

    journal_path = sqlite_access.sidecar(path, "-journal")
    journal = _stat_path(journal_path)
    journal_live = False
    if journal is not None and journal.size > 0:
        try:
            journal_live = any(
                _read_head_no_follow(journal_path, sqlite_access.JOURNAL_HEADER_BYTES)
            )
        except FileNotFoundError:
            journal = None
        except OSError:
            journal_live = True

    wal_path = sqlite_access.sidecar(path, "-wal")
    wal = _stat_path(wal_path)
    wal_header = b""
    if wal is not None and wal.size > 0:
        try:
            wal_header = _read_head_no_follow(wal_path, sqlite_access.WAL_HEADER_BYTES)
        except FileNotFoundError:
            wal = None
        except OSError:
            return None

    shm = _stat_path(sqlite_access.sidecar(path, "-shm"))
    return sqlite_access.Observation(
        path=path,
        main=main_state,
        header=header,
        journal=journal,
        journal_live=journal_live,
        wal=wal,
        wal_header=wal_header,
        shm=shm,
        shm_in_use=False,
        observed_ns=time.time_ns(),
    )


class _SlotClobberedError(Exception):
    """Internal signal that a pooled database or its ``-shm`` was truncated in place."""


def _verify_hot_fd_free(
    home: Path,
    relative_path: str,
    *,
    expected_identity: tuple[int, int],
    purpose: Literal["read", "write"],
) -> tuple[int, int]:
    """Verify the database and any present sidecars with zero file opens or closes."""
    directory, _, name = relative_path.rpartition("/")
    with private_directory(home, directory, shared="refuse") as entries:
        main_status = entries.verify_entry_stat(
            name, expected_identity=expected_identity, purpose=purpose
        )
        if main_status.st_size < sqlite_access.HEADER_BYTES:
            raise _SlotClobberedError("the database file was truncated in place")
        for suffix in _SIDECARS:
            try:
                side_status = entries.verify_entry_stat(name + suffix, purpose=purpose)
            except FileNotFoundError:
                continue
            if suffix == "-shm" and side_status.st_size < _WAL_INDEX_REGION_BYTES:
                raise _SlotClobberedError("the WAL shared-memory index was truncated in place")
        return (main_status.st_dev, main_status.st_ino)


@contextlib.contextmanager
def _first_use(path: Path, identity: tuple[int, int]) -> Generator[None]:
    """The first use of a connection just opened, by name, on the database of *identity*.

    SQLite finds a database's log by name as well, and only when the connection is first
    used. So whose the name is, is asked twice. Before the use, for the connection to
    have the database it was opened for. And after it, whether it answered or failed, for
    that database to have been read with its own log. Another process can have put another
    database there in between, as when it clears a store and fills it again: what SQLite
    made of the one's file and the other's log then says nothing of either, damage above
    all, and a write would go into the other's log. What is raised instead is that the
    database was replaced (:class:`PrivateStorageError`), or that there is none.

    The connection is closed after this and not within it: while it is open no other
    file can have its database's identity. No file is opened or closed here, and nothing
    is asked of what stands beside the database or of any file's size, which may be
    another process's work in progress.
    """

    def look() -> None:
        named = _stat_path(path)
        if named is None:
            raise FileNotFoundError("the database file does not exist")
        if (named.dev, named.ino) != identity:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE,
                PrivateStorageLocation.ENTRY,
                path,
                detail="it was replaced while it was being opened",
                replaced=True,
            )

    look()
    try:
        yield
    except Exception:
        look()
        raise
    look()


def _validate_header(
    header: bytes,
    *,
    write: bool,
    inspect_header: Callable[[bytes], None] | None,
) -> None:
    if header and not sqlite_access.is_database_header(header):
        raise NotSqliteDatabaseError("the database file is not an SQLite database")
    if not header and not write:
        raise EmptyDatabaseError("the database file is empty")
    if header and inspect_header is not None:
        inspect_header(header)


def _primary_code(exc: sqlite3.Error) -> int:
    return getattr(exc, "sqlite_errorcode", 0) & 0xFF


# What a failed backup reports that only reading its source can cause. The target is a
# file nothing else has open, emptied before the backup: no other connection holds a
# lock on it, it has no page to be damaged, and none of it is read.
_SOURCE_ONLY_PRIMARY_CODES: Final = frozenset(
    {
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
        sqlite3.SQLITE_CORRUPT,
        sqlite3.SQLITE_NOTADB,
    }
)
_SOURCE_ONLY_CODES: Final = frozenset({sqlite3.SQLITE_IOERR_READ, sqlite3.SQLITE_IOERR_SHORT_READ})


def _backup_failed_at_source(exc: sqlite3.Error) -> bool:
    """Whether a failed backup says its source could not be read, and nothing of the copy."""
    return (
        _primary_code(exc) in _SOURCE_ONLY_PRIMARY_CODES
        or getattr(exc, "sqlite_errorcode", 0) in _SOURCE_ONLY_CODES
    )


def _copy_failed(exc: OSError) -> CopyTargetError:
    """*exc*, met while a copy was written, as the copy's failure, in the system's words.

    Only the error's number is kept: its own text can name the file, which below a home
    can be a private repository's slug.
    """
    code = exc.errno if exc.errno is not None else errno.EIO
    return CopyTargetError(code, os.strerror(code))


# How much of a file one read of a copy takes.
_COPY_CHUNK_BYTES: Final = 1024 * 1024


def _copy_private_file(
    home: Path,
    source_relative: str,
    target_relative: str,
    seen: sqlite_access.FileState,
    *,
    create: bool,
) -> None:
    """Copy the owner-only file at *source_relative*, which was *seen*, to *target_relative*.

    The source is opened as any private file another owner keeps: only read, and refused
    if it is shared. It must still be the file that was seen, and must not outgrow what
    was seen of it. The target is an existing private file, or with *create* a new one.
    A failure of the target is :class:`CopyTargetError`; one of the source, or a source
    that is no longer the file seen, is a read to make again.
    """
    try:
        source_fd = open_private_file(
            home, source_relative, os.O_RDONLY | os.O_CLOEXEC, shared="refuse"
        )
    except OSError as exc:
        raise _RetryableReadError("a file of the database could not be opened") from exc
    try:
        if not seen.same_content(sqlite_access.FileState.of(os.fstat(source_fd))):
            raise _RetryableReadError("a file of the database changed before it was copied")
        flags = os.O_WRONLY | os.O_CLOEXEC | (os.O_CREAT | os.O_EXCL if create else os.O_TRUNC)
        try:
            target_fd = open_private_file(home, target_relative, flags)
        except PrivateStorageError as exc:
            raise CopyTargetError(errno.EACCES, str(exc)) from exc
        except OSError as exc:
            raise _copy_failed(exc) from exc
        try:
            left = seen.size
            while left > 0:
                try:
                    chunk = os.read(source_fd, min(_COPY_CHUNK_BYTES, left))
                except OSError as exc:
                    raise _RetryableReadError("a file of the database could not be read") from exc
                if not chunk:
                    raise _RetryableReadError("a file of the database shrank while it was copied")
                left -= len(chunk)
                try:
                    view = memoryview(chunk)
                    while view:
                        view = view[os.write(target_fd, view) :]
                except OSError as exc:
                    raise _copy_failed(exc) from exc
        finally:
            os.close(target_fd)
    finally:
        os.close(source_fd)


def _names_another_file(home: Path, relative: str, seen: sqlite_access.FileState) -> bool:
    """Whether the rollback journal at *relative*, which was *seen*, names a super-journal.

    A journal that does ends with SQLite's journal magic. Rolling it back looks for
    that other file by the path the journal gives, wherever the journal lies, and may
    delete it. A journal that cannot be read as the file seen counts as one.
    """
    try:
        fd = open_private_file(home, relative, os.O_RDONLY | os.O_CLOEXEC, shared="refuse")
    except OSError:
        return True
    try:
        if not seen.same_content(sqlite_access.FileState.of(os.fstat(fd))):
            return True
        magic = sqlite_access.JOURNAL_MAGIC
        return os.pread(fd, len(magic), max(0, seen.size - len(magic))) == magic
    except OSError:
        return True
    finally:
        os.close(fd)


def _copy_with_journal(
    home: Path,
    relative_path: str,
    target_relative: str,
    obs: sqlite_access.Observation,
    *,
    max_bytes: int,
) -> None:
    """Copy a database and the rollback journal its writer died with, as *obs* saw them.

    The main file may hold pages of the transaction that never committed, and the
    journal holds what those pages were: SQLite writes a page's old content to the
    journal, and makes it durable, before it changes the page. So the two files, as
    they stood at one moment, roll back to what was last committed, in the copy as
    where they lie. They stood so when nothing wrote either of them while they were
    copied, which is held three ways:

    - no process holds a write lock on the main file, before the copy and after it: the
      one writer is dead, and a process that came to roll the journal back would hold
      one (``journal_unowned``);
    - both files are the same files, sizes, and times afterward, and neither was written
      within :data:`~metabrowser.sqlite_access.RACY_MTIME_SECONDS` of the first look,
      inside which a write need not move a file's time;
    - the journal goes after the main file, so that even a writer nobody saw leaves the
      old content of every page it changed in what was copied.

    A journal that names a super-journal is left alone (:func:`_names_another_file`),
    since rolling it back reaches outside the copy. Each of these that does not hold is
    a read to make again, which ends as :class:`ReadRaceError` when it never does.
    """
    journal = obs.journal
    if journal is None or not obs.journal_unowned:
        raise _RetryableReadError("rollback journal is live")
    window_ns = int(sqlite_access.RACY_MTIME_SECONDS * 1e9)
    if any(
        -window_ns < obs.observed_ns - state.mtime_ns < window_ns for state in (obs.main, journal)
    ):
        raise _RetryableReadError("the database was written a moment ago")
    if _names_another_file(home, relative_path + "-journal", journal):
        raise _RetryableReadError("the journal names a file outside the copy")
    if obs.main.size + journal.size > max_bytes:
        raise CopyTooLargeError(errno.EFBIG, "the database is larger than its copy may be")
    _copy_private_file(home, relative_path, target_relative, obs.main, create=False)
    _copy_private_file(
        home, relative_path + "-journal", target_relative + "-journal", journal, create=True
    )
    _, after = _observe_cold_under_private_directory(home, relative_path, write=False)
    if (
        not after.journal_unowned
        or not obs.main.same_content(after.main)
        or not journal.same_content(after.journal)
        or after.header != obs.header
        or after.wal != obs.wal
    ):
        raise _RetryableReadError("the database changed while its files were copied")


def is_busy_error(exc: sqlite3.Error) -> bool:
    code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
    if code == sqlite3.SQLITE_BUSY:
        return True
    text = str(exc).lower()
    return "database is locked" in text or "database table is locked" in text


def _is_readonly_permission_error(exc: BaseException) -> bool:
    if isinstance(exc, PermissionError):
        return True
    if isinstance(exc, OSError) and exc.errno in _READONLY_OS_ERRNOS:
        return True
    if isinstance(exc, sqlite3.Error):
        code = getattr(exc, "sqlite_errorcode", 0) & 0xFF
        if code in _READONLY_SQLITE_CODES:
            return True
        text = str(exc).lower()
        return "readonly" in text or "unable to open database file" in text
    return False


def _is_notadb_error(exc: sqlite3.Error) -> bool:
    return (getattr(exc, "sqlite_errorcode", 0) & 0xFF) == sqlite3.SQLITE_NOTADB


def _busy_wait_s(until: float | None) -> float:
    """How long a connection waits for another process's lock, set as it opens.

    What is left until *until*, a time of the monotonic clock, and
    :data:`BUSY_TIMEOUT_MS` at most or with none given. A cold read or a bounded write is
    given the time it waits for its turn (*turn_until* of
    :meth:`LocalSqlitePool.read_connection` and
    :meth:`LocalSqlitePool.write_connection`), so a try begun inside its caller's wait
    ends with that wait, whoever holds the lock. A connection opened or used once *until*
    has passed waits for no lock, and runs only what it can run at once.
    """
    most = BUSY_TIMEOUT_MS / 1000.0
    return most if until is None else max(0.0, min(most, until - time.monotonic()))


def _busy_timeout_ms(until: float | None) -> int:
    """Whole-millisecond form of :func:`_busy_wait_s` for ``PRAGMA busy_timeout``."""
    if until is None:
        return BUSY_TIMEOUT_MS
    return max(0, min(BUSY_TIMEOUT_MS, int((until - time.monotonic()) * 1000)))


def _configure_read_connection(
    connection: sqlite3.Connection,
    *,
    read_opcodes: int,
    deadline: float | None,
    value_max_bytes: int,
    cache_kib: int,
) -> None:
    # The wait for another process's lock is the one the connection was opened with.
    sqlite_access.bound_work(connection, opcodes=read_opcodes, deadline=deadline)
    sqlite_access.apply_settings(connection, value_max_bytes=value_max_bytes, cache_kib=cache_kib)
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA temp_store = MEMORY")


def _configure_write_connection(
    connection: sqlite3.Connection,
    *,
    value_max_bytes: int,
    cache_kib: int,
    busy_timeout_ms: int = BUSY_TIMEOUT_MS,
) -> bool:
    """Apply the hardened WAL PRAGMA profile; return whether autocheckpoint is enabled."""
    connection.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
    sqlite_access.apply_settings(connection, value_max_bytes=value_max_bytes, cache_kib=cache_kib)
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA temp_store = MEMORY")
    autocheckpoint = sqlite_access.library_version() >= AUTOCHECKPOINT_MIN_LIBRARY
    pages = WAL_AUTOCHECKPOINT_PAGES if autocheckpoint else 0
    connection.execute(f"PRAGMA wal_autocheckpoint = {pages}")
    return autocheckpoint


def _shm_is_truncated(db_path: Path) -> bool:
    """Whether *db_path*-shm currently exists on disk with fewer than 32 KiB.

    SQLite mmaps -shm in 32 KiB regions; if an external process truncates an actively
    mapped -shm below one region, any SQLite call (including ``PRAGMA optimize`` and
    ``sqlite3_close``) dereferences past EOF and triggers ``SIGBUS``.
    """
    shm_path = sqlite_access.sidecar(db_path, "-shm")
    try:
        info = os.stat(shm_path, follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size < _WAL_INDEX_REGION_BYTES


def _disable_checkpoint_on_close(connection: sqlite3.Connection) -> None:
    flag = getattr(sqlite3, "SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE", None)
    if flag is not None:
        with contextlib.suppress(sqlite3.Error, AttributeError):
            connection.setconfig(flag, True)


def _close_writer_cleanly(
    connection: sqlite3.Connection, db_path: Path, *, checkpoint: bool = True
) -> None:
    if _shm_is_truncated(db_path):
        log.warning("detaching SQLite WAL writer because its -shm file was truncated externally")
        _DETACHED_CONNECTIONS.append(connection)
        return
    with contextlib.suppress(sqlite3.Error):
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        if checkpoint:
            connection.execute("PRAGMA optimize")
    if not checkpoint:
        _disable_checkpoint_on_close(connection)
    with contextlib.suppress(sqlite3.Error):
        connection.close()


def _close_reader_cleanly(
    connection: sqlite3.Connection, db_path: Path | None = None, *, checkpoint: bool = True
) -> None:
    if db_path is not None and _shm_is_truncated(db_path):
        log.warning("detaching SQLite WAL reader because its -shm file was truncated externally")
        _DETACHED_CONNECTIONS.append(connection)
        return
    with contextlib.suppress(sqlite3.Error):
        connection.set_progress_handler(None, 0)
        if connection.in_transaction:
            connection.execute("ROLLBACK")
    if not checkpoint:
        _disable_checkpoint_on_close(connection)
    with contextlib.suppress(sqlite3.Error):
        connection.close()


# ── Pooled connection slot & LocalSqlitePool ────────────────────────────────────


type PoolKey = tuple[int, int, str]


class _Turn:
    """One thread's turn at a database this process has no pooled connection to.

    A look at such a database opens and closes descriptors on its files, and closing
    any descriptor of a file drops every lock the process holds on that file. Among
    those are SQLite's own, under a connection another thread has open on the same
    database beside its live owner. They are what keeps that owner's checkpoint from
    moving pages under the read, and what tells a process that opens the database
    after its owner died that the log's index is in use and not its to rebuild. A read
    so robbed answers from two moments, and a copy would keep them for good; a writer
    so robbed shares the log with another process's writer, and the database is
    damaged. So one thread at a time is at such a database, from before it looks at the
    files until the connection it opens is closed: a read, a copy of the files, and a
    snapshot, each counted among the reads a writer's first open waits for
    (:meth:`LocalSqlitePool._enter_ephemeral_read`).

    The turn is also where the pool's own connections begin and end. A writer's first
    open has it from before it looks at the files until its connection is the
    database's pooled one, and a close of the pooled connections has it until they are
    closed. So the pool has a connection to a database, or a thread is looking at its
    files, and never both: every look is made in the turn, by the only thread at the
    database, while the pool has no connection to it.

    Measured on SQLite 3.55.0 and Linux. 2026-12-25: a reader's open transaction
    stops its live owner's ``wal_checkpoint(TRUNCATE)`` (busy), and no longer does
    once the reader's process has opened and closed a descriptor on the database,
    its log, and the log's index. 2026-12-26, through the GitHub catalog's list read
    with no turn taken: held between its state and its rows while the process read
    the catalog once more, it answered the state of one publication with the rows of
    a later one after the owner's passive checkpoint, after the owner closed, and
    after the owner was killed and the next process to open the catalog rebuilt the
    log's index; three threads reading as fast as they could beside an owner writing
    170 rows a second got 7 such answers in 65,160.

    The wait for a turn is bounded, by :data:`COLD_READ_TURN_WAIT_S` or by the time
    its caller gives (*turn_until* of :meth:`LocalSqlitePool.read_connection`). A thread
    that has the turn cannot take it again, and is not left to wait for itself: a read,
    a write or a close of the database that it asks for then is refused at once
    (:class:`NestedUseError`), since each would look at the files, or close connections,
    under the use it has open as another thread's would.

    The turn is the database's and not a slot's (:attr:`LocalSqlitePool._turns`), and
    the waiting for it is arranged by the slot (:class:`_DatabaseSlot`), which is the
    database's only one until its connections are closed. So a use counted on one slot
    is never unknown to another: before 2026-12-26 a slot being closed was replaced at
    once, a read or a writer's first open that came meanwhile looked at the files
    under the connections still open or being closed, and with another process writing
    the database was damaged.
    """

    __slots__ = ("__weakref__", "_lock", "_owner")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # Written only by the thread that has the lock, so a thread that reads its own
        # identity here has the turn.
        self._owner: int | None = None

    def acquire(self, timeout: float) -> bool:
        """Take the turn, waiting no longer than *timeout* seconds. Whether it was taken."""
        if not self._lock.acquire(timeout=timeout):
            return False
        self._owner = threading.get_ident()
        return True

    def release(self) -> None:
        self._owner = None
        self._lock.release()

    def held(self) -> bool:
        """Whether the calling thread has the turn."""
        return self._owner == threading.get_ident()


@dataclass(eq=False, slots=True)
class _DatabaseSlot:
    """What this process has open on one database, and who waits for whom there.

    The database has one slot from its first use until the slot's pooled connections
    are closed (:meth:`LocalSqlitePool._close_slot`), and only then another. Three
    kinds of use are counted on it. ``active_users`` are the uses of the pooled
    connections. ``ephemeral_reads`` are the reads, copies and snapshots made with no
    pooled connection, each of which has the database's turn (:class:`_Turn`) or is in
    line for it. ``writer_opening`` is a writer's first open.

    They make way for each other, each wait bounded by :data:`SLOT_WAIT_S`. A writer's
    first open keeps new reads without a pooled connection from being counted, waits
    for those that are, and then takes the turn. A close (``closing``) keeps every new
    use out, waits for all three kinds to end, takes the turn, and closes the
    connections; only then is the slot ``closed`` and the database given another. A
    use that arrives meanwhile waits for that, and starts over. A close that waited its
    bound gives up, and the slot serves as before.

    A thread that has a use of the database open waits for neither
    (:meth:`LocalSqlitePool._inside`), since both wait for that use. A read it asks for
    inside its own write is made, and anything else is refused
    (:class:`NestedUseError`). ``reader_thread`` and ``writer_thread`` are the threads
    that hold ``reader_lock`` and ``writer_lock``, and with the turn they say which
    thread is inside. That a write is never begun inside another use also leaves the
    two locks one order, the writer's first.
    """

    key: PoolKey
    home_path: Path
    relative_path: str
    db_path: Path
    turn: _Turn
    state_lock: threading.Lock = field(default_factory=threading.Lock)
    cond: threading.Condition = field(init=False)
    writer_lock: threading.Lock = field(default_factory=threading.Lock)
    reader_lock: threading.Lock = field(default_factory=threading.Lock)
    writer: sqlite3.Connection | None = None
    reader: sqlite3.Connection | None = None
    identity: tuple[int, int] | None = None
    autocheckpoint: bool = True
    value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES
    cache_kib: int = DEFAULT_CACHE_KIB
    active_users: int = 0
    ephemeral_reads: int = 0
    writer_opening: bool = False
    scopes: set[CacheUseScope] = field(default_factory=set)
    closing: bool = False
    closed: bool = False
    reader_thread: int | None = None
    writer_thread: int | None = None

    def __post_init__(self) -> None:
        self.cond = threading.Condition(self.state_lock)

    def has_pooled_connection(self) -> bool:
        return self.writer is not None or self.reader is not None

    def unused(self) -> bool:
        """Nothing of this process uses the database: what a close waits for."""
        return not (self.active_users or self.ephemeral_reads or self.writer_opening)

    def unread_cold(self) -> bool:
        """No read with no pooled connection is open or in line: what a first open waits for."""
        return self.ephemeral_reads == 0

    def not_closing(self) -> bool:
        """No close is in progress: it ended, or gave up."""
        return self.closed or not self.closing

    def not_closing_or_opening(self) -> bool:
        """No close and no writer's first open is in progress."""
        return self.closed or not (self.closing or self.writer_opening)


# Size of one SQLite WAL-index (-shm) mmap region (32 KiB). Truncating an actively
# mmap'd -shm below this causes SIGBUS inside walIndexReadHdr / sqlite3WalClose.
_WAL_INDEX_REGION_BYTES: Final = 32 * 1024

# Inherited connections detached in a forked child (or after external -shm truncation) so
# GC never runs sqlite3_close() on parent WAL handles or truncated mmap regions.
_DETACHED_CONNECTIONS: list[sqlite3.Connection] = []


class LocalSqlitePool:
    """Process-local pool of managed WAL SQLite connections keyed by ``(home_dev, home_ino, relative_path)``."""

    def __init__(self) -> None:
        self._pool_lock = threading.Lock()
        self._slots: dict[PoolKey, _DatabaseSlot] = {}
        # The turn at each database a slot or a thread has hold of, and at no other: by
        # the pool's key and not only on a slot, so that it is the database's whatever
        # becomes of its slots.
        self._turns: weakref.WeakValueDictionary[PoolKey, _Turn] = weakref.WeakValueDictionary()

    @staticmethod
    def _record_scope(slot: _DatabaseSlot) -> None:
        scope = current_cache_use_scope()
        slot.scopes.add(scope)
        if scope.parent is not None and not scope.parent.closed:
            slot.scopes.add(scope.parent)

    def _slot_for(self, home: Path, relative_path: str) -> _DatabaseSlot:
        """The database's slot, made if it has none.

        One that is being closed is still the database's: it is replaced only once its
        connections are closed (:meth:`_close_slot`), and the caller waits for that
        (:meth:`_make_way`).
        """
        home_info = os.lstat(home)
        key: PoolKey = (home_info.st_dev, home_info.st_ino, relative_path)
        with self._pool_lock:
            slot = self._slots.get(key)
            if slot is None:
                slot = _DatabaseSlot(
                    key=key,
                    home_path=home,
                    relative_path=relative_path,
                    db_path=home / relative_path,
                    turn=self._turn_for(key),
                )
                self._slots[key] = slot
            return slot

    def _lookup_slot(self, home: Path, relative_path: str) -> _DatabaseSlot | None:
        try:
            home_info = os.lstat(home)
        except OSError:
            with self._pool_lock:
                for slot in self._slots.values():
                    if slot.home_path == home and slot.relative_path == relative_path:
                        return slot
            return None
        key: PoolKey = (home_info.st_dev, home_info.st_ino, relative_path)
        with self._pool_lock:
            return self._slots.get(key)

    def _acquire_lock_cancelable(
        self,
        lock: threading.Lock,
        *,
        until: float | None = None,
        busy: Callable[[], Exception] = _write_turn_busy,
    ) -> None:
        """Take *lock*, which another thread's use of a pooled connection holds.

        With *until*, a time of the monotonic clock, the wait ends then with what *busy*
        makes, by default that another write is open; a lock that is free is taken
        whatever the time. Without it the wait ends only where the caller's work is
        abandoned.
        """
        abandon = _current_abandon()
        if abandon is None and until is None:
            lock.acquire()
            return
        while True:
            left = 0.02 if until is None else max(0.0, until - time.monotonic())
            if lock.acquire(timeout=left if abandon is None else min(left, 0.02)):
                return
            if abandon is not None and abandon.is_set():
                raise cache_locks.LockWaitAbandonedError("abandoned waiting for SQLite connection")
            if until is not None and time.monotonic() >= until:
                raise busy()

    def _turn_for(self, key: PoolKey) -> _Turn:
        """The turn at the database *key* names. The caller holds the pool's lock."""
        turn = self._turns.get(key)
        if turn is None:
            turn = self._turns[key] = _Turn()
        return turn

    @staticmethod
    def _take_turn(
        turn: _Turn, busy: Callable[[], Exception], *, until: float | None = None
    ) -> None:
        """Wait for *turn* until *until*, or :data:`COLD_READ_TURN_WAIT_S` with none given.

        What *busy* makes ends the wait, so the reads behind one that a busy owner holds
        up are not held without end, and no thread waits forever on a turn whatever
        else it holds. A turn that is free is taken whatever the time.
        """
        abandon = _current_abandon()
        if until is None:
            until = time.monotonic() + COLD_READ_TURN_WAIT_S
        while True:
            left = max(0.0, until - time.monotonic())
            if turn.acquire(left if abandon is None else min(left, 0.02)):
                return
            if abandon is not None and abandon.is_set():
                raise cache_locks.LockWaitAbandonedError("abandoned waiting for SQLite connection")
            if time.monotonic() >= until:
                raise busy()

    @staticmethod
    def _inside(slot: _DatabaseSlot) -> bool:
        """Whether the calling thread has a use of the slot's database open.

        It holds the pooled reading or writing connection, or has the database's turn,
        which a read with no pooled connection keeps until it ends.
        """
        me = threading.get_ident()
        return slot.reader_thread == me or slot.writer_thread == me or slot.turn.held()

    @staticmethod
    def _wait(
        slot: _DatabaseSlot,
        ready: Callable[[_DatabaseSlot], bool],
        until: float,
        busy: Callable[[], Exception],
    ) -> None:
        """Wait on the slot's condition, which the caller holds, until it is *ready*.

        No later than *until*, a time of the monotonic clock, where what *busy* makes is
        raised: no wait on a slot is without end.
        """
        abandon = _current_abandon()
        while not ready(slot):
            if abandon is not None and abandon.is_set():
                raise cache_locks.LockWaitAbandonedError("abandoned waiting for SQLite connection")
            left = until - time.monotonic()
            if left <= 0:
                raise busy()
            slot.cond.wait(timeout=min(left, 0.05))

    def _make_way(
        self,
        slot: _DatabaseSlot,
        until: float,
        busy: Callable[[], Exception],
        *,
        for_first_open: bool,
    ) -> bool:
        """Whether the calling thread may use *slot* now. The caller holds its condition.

        False sends the caller back for the database's slot: this one has been closed,
        or the thread waited here, for a close of the connections to end and, with
        *for_first_open*, for a writer's first open, and what it waited for has changed
        the slot. A thread with a use of the database open does not wait: the close and
        the first open are waiting for that use to end.
        """
        if slot.closed:
            return False
        ready = (
            _DatabaseSlot.not_closing_or_opening if for_first_open else _DatabaseSlot.not_closing
        )
        if ready(slot) or self._inside(slot):
            return True
        self._wait(slot, ready, until, busy)
        return False

    def _close_slot(
        self, slot: _DatabaseSlot, *, checkpoint: bool = True, until: float | None = None
    ) -> None:
        """Close the slot's pooled connections once nothing of this process uses them.

        The slot is marked as closing, which keeps every new use out, and the uses in
        progress are waited for, until *until*, a time of the monotonic clock, or for
        :data:`SLOT_WAIT_S` where the caller gives none. Then, with the database's turn
        (:class:`_Turn`), the connections are closed, and only after that is the slot
        given up for another. So nothing of this process looks at the files, or opens a
        connection to them, from the moment the last use ended until the connections
        are closed.

        :class:`PoolCloseTimeoutError` when the uses did not end in time: the slot is as
        it was, and serves. :class:`NestedUseError`, at once, on a thread that has a
        use of the database open, which this close would wait for.
        """
        if until is None:
            until = time.monotonic() + SLOT_WAIT_S

        def busy() -> PoolCloseTimeoutError:
            return PoolCloseTimeoutError(
                errno.EBUSY, "the database is still in use by this process"
            )

        with slot.cond:
            if slot.closed:
                return
            if self._inside(slot):
                raise NestedUseError(
                    "a database's connections cannot be closed inside a use of them on one thread"
                )
            # Another thread's close of the slot is this one's too, unless it gives up.
            self._wait(slot, _DatabaseSlot.not_closing, until, busy)
            if slot.closed:
                return
            slot.closing = True
            try:
                self._wait(slot, _DatabaseSlot.unused, until, busy)
            except BaseException:
                slot.closing = False
                slot.cond.notify_all()
                raise
        # Nothing of this process is at the database, and `closing` keeps it so. The turn
        # is free unless something is at the database that the slot does not count.
        try:
            self._take_turn(slot.turn, busy, until=until)
        except BaseException:
            with slot.cond:
                slot.closing = False
                slot.cond.notify_all()
            raise
        try:
            with slot.cond:
                writer, reader = slot.writer, slot.reader
                slot.writer = None
                slot.reader = None
                slot.identity = None
                slot.scopes.clear()
            try:
                try:
                    if reader is not None:
                        _close_reader_cleanly(reader, slot.db_path, checkpoint=checkpoint)
                finally:
                    if writer is not None:
                        _close_writer_cleanly(writer, slot.db_path, checkpoint=checkpoint)
            finally:
                # Whatever the closing came to, the slot is done with: a use that waits
                # for it must not wait for nothing.
                with self._pool_lock:
                    if self._slots.get(slot.key) is slot:
                        del self._slots[slot.key]
                with slot.cond:
                    slot.closed = True
                    slot.cond.notify_all()
        finally:
            slot.turn.release()

    def _close_unusable(
        self, slot: _DatabaseSlot, *, checkpoint: bool, until: float | None
    ) -> bool:
        """Close a slot whose connections a use found to be of no use. Whether it did.

        They are to a file that is no longer the database, or to one that is not a
        database. They stay open where the calling thread has another use of them open,
        and where the uses of them did not end by *until*, the time the caller of that
        use gave, or in :data:`SLOT_WAIT_S` for none: the next use to find them so
        closes them.
        """
        if self._inside(slot):
            return False
        try:
            self._close_slot(slot, checkpoint=checkpoint, until=until)
        except PoolCloseTimeoutError:
            return False
        return True

    @staticmethod
    def _release_writer(slot: _DatabaseSlot) -> None:
        slot.writer_thread = None
        slot.writer_lock.release()

    def _close_slots(self, slots: list[_DatabaseSlot], until: float | None) -> None:
        """Close each of *slots*, all within one wait (:meth:`_close_slot`).

        Every slot is tried. The first that could not be closed, in time or from where
        the caller stands, is raised once the others are done, so that one database in
        use does not keep the rest open.
        """
        if until is None:
            until = time.monotonic() + SLOT_WAIT_S
        failed: PoolCloseTimeoutError | NestedUseError | None = None
        for slot in slots:
            try:
                self._close_slot(slot, until=until)
            except (PoolCloseTimeoutError, NestedUseError) as exc:
                failed = failed or exc
        if failed is not None:
            raise failed

    def close_database(self, home: Path, relative_path: str, *, until: float | None = None) -> None:
        """Close pooled connections for one database (running ``PRAGMA optimize`` on writer).

        It waits for the uses of them in progress, until *until* (a time of the
        monotonic clock) or for :data:`SLOT_WAIT_S` where none is given, and raises
        :class:`PoolCloseTimeoutError` if they did not end: the database is then served
        as before. Uses that arrive meanwhile wait for the close, each no longer than
        :data:`SLOT_WAIT_S`.
        """
        slot = self._lookup_slot(home, relative_path)
        if slot is not None:
            self._close_slot(slot, until=until)

    def close_prefix(
        self, home: Path, directory_prefix: str, *, until: float | None = None
    ) -> None:
        """Close pooled connections for every database below *directory_prefix* in *home*.

        As :meth:`close_database`, with one wait for them all.
        """
        prefix = directory_prefix.rstrip("/") + "/"
        try:
            home_info = os.lstat(home)
            home_id: tuple[int, int] | None = (home_info.st_dev, home_info.st_ino)
        except OSError:
            home_id = None
        with self._pool_lock:
            targets = [
                slot
                for slot in self._slots.values()
                if (
                    (home_id is not None and (slot.key[0], slot.key[1]) == home_id)
                    or slot.home_path == home
                )
                and (
                    slot.relative_path == directory_prefix or slot.relative_path.startswith(prefix)
                )
            ]
        self._close_slots(targets, until)

    def close_home(self, home_identity: tuple[int, int]) -> None:
        """Close all pooled connections belonging to cache root *home_identity*."""
        with self._pool_lock:
            targets = [
                slot for slot in self._slots.values() if (slot.key[0], slot.key[1]) == home_identity
            ]
        self._close_slots(targets, None)

    def close_all(self) -> None:
        """Close every pooled SQLite connection in this process."""
        with self._pool_lock:
            targets = list(self._slots.values())
        self._close_slots(targets, None)

    def _on_scope_close(
        self, scope: CacheUseScope, released_roots: tuple[tuple[int, int], ...]
    ) -> None:
        released = set(released_roots)
        targets: list[_DatabaseSlot] = []
        with self._pool_lock:
            candidates = list(self._slots.values())
        for slot in candidates:
            should_close = False
            with slot.cond:
                if (slot.key[0], slot.key[1]) in released:
                    should_close = True
                elif scope in slot.scopes:
                    slot.scopes.discard(scope)
                    if not slot.scopes:
                        should_close = True
            if should_close:
                targets.append(slot)
        try:
            self._close_slots(targets, None)
        except (PoolCloseTimeoutError, NestedUseError) as exc:
            # The use of the cache ends here whatever this process still has open, and
            # the callbacks after this one must run. What is in use stays open, to the
            # end of the process or to a later close.
            log.warning(
                "a SQLite database was still in use by this process when its use of the "
                "cache ended; its connections were left open (%s)",
                type(exc).__name__,
            )

    def _after_fork_in_child(self) -> None:
        """Detach inherited parent connections in a forked child without calling sqlite3_close."""
        for slot in self._slots.values():
            if slot.writer is not None:
                _DETACHED_CONNECTIONS.append(slot.writer)
                slot.writer = None
            if slot.reader is not None:
                _DETACHED_CONNECTIONS.append(slot.reader)
                slot.reader = None
        self._slots = {}
        self._pool_lock = threading.Lock()
        # A turn another thread held at the fork would never be given up in the child.
        self._turns = weakref.WeakValueDictionary()

    # ── Maintenance helpers ─────────────────────────────────────────────────────

    def ensure_initialized(
        self,
        home: Path,
        relative_path: str,
        build_bytes: Callable[[], bytes],
        *,
        lock_name: str = MAINTENANCE_LOCK_NAME,
    ) -> None:
        """Atomically publish an initial database if absent or empty, without opening FDs on hit.

        Raises :class:`NameTakenError` if another program made a file at the name while
        the database was being published there.
        """
        directory, _, name = relative_path.rpartition("/")
        target = home / relative_path
        # Fast path: verify FD-free so calling this while a writer holds a transaction
        # never opens or closes a descriptor on the active database.
        try:
            with private_directory(home, directory, shared="refuse") as entries:
                entries.verify_entry(name, purpose="read")
            if os.stat(target, follow_symlinks=False).st_size > 0:
                return
        except FileNotFoundError:
            pass

        lock_parent = home / directory if directory else home
        with DirLock(lock_parent, lock_name):
            try:
                with private_directory(home, directory, shared="refuse") as entries:
                    entries.verify_entry(name, purpose="read")
                if os.stat(target, follow_symlinks=False).st_size > 0:
                    return
            except FileNotFoundError:
                pass
            self.close_database(home, relative_path)
            if not self._publish_in_place(home, relative_path, build_bytes()):
                raise NameTakenError(errno.EEXIST, _NAME_TAKEN)

    def initialize_from(
        self,
        home: Path,
        relative_path: str,
        build: Callable[[str], bool],
        *,
        lock_name: str = MAINTENANCE_LOCK_NAME,
        timeout_s: float = DIR_LOCK_TIMEOUT_S,
    ) -> bool:
        """Publish the database *build* makes, unless one is there. Whether it did.

        :meth:`ensure_initialized` for a database too large to hold as bytes: under the
        same lock, and only while *relative_path* names nothing, *build* is given the
        path, relative to *home*, of an empty owner-only file beside the target that
        nothing else uses. It writes a whole database there, closes every connection to
        it, and returns whether it did. That file is then flushed and renamed to
        *relative_path* without replacing, and the directory is flushed. So a reader
        finds no database or a whole one, and a database another process published
        first is never replaced. A file left with a journal or a log beside it is not the
        whole database, and is not published.

        The directory must exist. A file a crashed call left under such a name, with any
        journal or log of it, is removed before *build* runs, and this call's own when it
        does not publish: the lock is held, so no live call owns one. Raises
        :class:`DirLockTimeoutError` after *timeout_s* without the lock.
        """
        directory, _, name = relative_path.rpartition("/")
        parent = home / directory if directory else home
        target = home / relative_path
        with DirLock(parent, lock_name, timeout_s=timeout_s):
            self._remove_staged(parent, name)
            try:
                os.lstat(target)
            except FileNotFoundError:
                pass
            else:
                return False
            staged_name = f".{name}.{secrets.token_hex(8)}{_STAGED_SUFFIX}"
            staged_relative = f"{directory}/{staged_name}" if directory else staged_name
            staged = home / staged_relative
            published = False
            try:
                os.close(
                    open_private_file(
                        home, staged_relative, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
                    )
                )
                if not build(staged_relative):
                    return False
                self.close_database(home, staged_relative)
                if any(os.path.lexists(f"{staged}{suffix}") for suffix in _SIDECARS):
                    return False
                fd = os.open(staged, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                self.close_database(home, relative_path)
                try:
                    os.lstat(target)
                except FileNotFoundError:
                    pass
                else:
                    return False
                self._remove_sidecars(target)
                try:
                    rename_without_replacing(staged, target)
                except FileExistsError:
                    return False
                published = True
            finally:
                if not published:
                    self.close_database(home, staged_relative)
                    self._remove_staged(parent, name)
            sync_directory(parent)
            return True

    @staticmethod
    def _remove_sidecars(target: Path) -> None:
        """Remove the log or journal a database that is gone left at *target*.

        SQLite applies one it finds beside a database to that database, whichever one it
        was written for. A database removed while another process had it open leaves its
        log, as does one whose remover was killed after the file and before the log, and
        a new database published beside that log is damaged by the first connection to
        it. The caller holds the maintenance lock, no database has the name, and the
        caller publishes one there next.
        """
        for suffix in _SIDECARS:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(f"{target}{suffix}")

    def _publish_in_place(self, home: Path, relative_path: str, data: bytes) -> bool:
        """Publish *data* as the database at *relative_path*, in place of what is there.

        The caller holds the maintenance lock and has closed this process's connections.
        The new file is written whole beside the name first. Then the name goes, then any
        log or journal at it (:meth:`_remove_sidecars`), and then the new file takes the
        name, without replacing what has come there meanwhile. A connection opens a log by
        the database's name, and once the name is gone no new one opens the database: one
        that opens by the name in the pool's way finds nothing, and one that makes a
        database there keeps it, whole. Before 2026-12-26 the log went while the earlier
        database still had the name, another process that opened it then made a new log,
        and the database published next was read with that log ("database disk image is
        malformed"). A call killed once the name went leaves no database there, and the
        next to publish there removes what is left, the staged file among it, first.

        Returns whether *data* took the name. It did not if another program made a file
        there meanwhile, which is then the other program's, and its caller raises
        :class:`NameTakenError`, so that nothing of the caller's is written into that file.
        """
        directory, _, name = relative_path.rpartition("/")
        parent = home / directory if directory else home
        target = home / relative_path
        self._remove_staged(parent, name)
        staged_name = f".{name}.{secrets.token_hex(8)}{_STAGED_SUFFIX}"
        staged_relative = f"{directory}/{staged_name}" if directory else staged_name
        staged = home / staged_relative
        fd = open_private_file(
            home, staged_relative, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
        )
        try:
            try:
                view = memoryview(data)
                while view:
                    view = view[os.write(fd, view) :]
                os.fsync(fd)
            finally:
                os.close(fd)
            with contextlib.suppress(FileNotFoundError):
                os.unlink(target)
            self._remove_sidecars(target)
            try:
                rename_without_replacing(staged, target)
            except FileExistsError:
                published = False
            else:
                published = True
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(staged)
        sync_directory(parent)
        return published

    @staticmethod
    def _remove_staged(parent: Path, name: str) -> None:
        """Remove every file this pool stages for *name* in *parent* to publish it there.

        Through the directory's descriptor and by name, so a link is removed and never
        followed, and nothing but those names is touched. The caller holds the lock.
        """
        staged = re.compile(
            rf"\.{re.escape(name)}\.[0-9a-f]{{16}}{re.escape(_STAGED_SUFFIX)}(?:-journal|-wal|-shm)?"
        )
        try:
            fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        except FileNotFoundError:
            return
        try:
            with os.scandir(fd) as listed:
                names = [entry.name for entry in listed if staged.fullmatch(entry.name)]
            for found in names:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(found, dir_fd=fd)
        finally:
            os.close(fd)

    def replace_database(
        self,
        home: Path,
        relative_path: str,
        build_bytes: Callable[[], bytes],
        *,
        lock_name: str = MAINTENANCE_LOCK_NAME,
    ) -> None:
        """Replace an unusable database under DirLock after closing pooled handles.

        The old file and its log go before the new file is published
        (:meth:`_publish_in_place`), so a reader finds the old database, none, or the new.
        Raises :class:`NameTakenError` if another program made a file at the name
        meanwhile: the new database is then not there, and the old is gone.
        """
        directory, _, _ = relative_path.rpartition("/")
        lock_parent = home / directory if directory else home
        with DirLock(lock_parent, lock_name):
            self.close_database(home, relative_path)
            if not self._publish_in_place(home, relative_path, build_bytes()):
                raise NameTakenError(errno.EEXIST, _NAME_TAKEN)

    def vacuum(
        self,
        home: Path,
        relative_path: str,
        *,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
        should_vacuum: Callable[[sqlite3.Connection], bool] | None = None,
        on_vacuumed: Callable[[sqlite3.Connection], None] | None = None,
        lock_name: str = MAINTENANCE_LOCK_NAME,
    ) -> bool:
        """Run ``VACUUM`` under the database's maintenance :class:`DirLock`.

        Returns ``True`` when ``VACUUM`` ran, or ``False`` when *should_vacuum* returned
        ``False`` after re-checking inside :class:`DirLock`. When *on_vacuumed* is given,
        it commits inside ``BEGIN IMMEDIATE`` before a best-effort ``TRUNCATE`` checkpoint
        reclaims the compacted WAL frames back into the main database file.
        """
        directory, _, _ = relative_path.rpartition("/")
        lock_parent = home / directory if directory else home
        with (
            DirLock(lock_parent, lock_name),
            self.write_connection(
                home,
                relative_path,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
                inspect_header=inspect_header,
                admit_write=admit_write,
            ) as conn,
        ):
            if should_vacuum is not None:
                conn.execute("BEGIN")
                try:
                    proceed = should_vacuum(conn)
                finally:
                    with contextlib.suppress(sqlite3.Error):
                        if conn.in_transaction:
                            conn.execute("ROLLBACK")
                if not proceed:
                    return False

            deadline = time.monotonic() + WRITE_RETRY_BUDGET_S
            backoff = WRITE_RETRY_MIN_S
            while True:
                _check_abandoned()
                previous_attached = conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 1)
                try:
                    conn.execute("VACUUM")
                    break
                except sqlite3.OperationalError as exc:
                    if not is_busy_error(exc) or time.monotonic() >= deadline:
                        raise
                    jitter = random.uniform(WRITE_RETRY_MIN_S, min(backoff, WRITE_RETRY_MAX_S))
                    _sleep_cancelable(min(jitter, max(0.0, deadline - time.monotonic())))
                    backoff = min(backoff * 2, WRITE_RETRY_MAX_S)
                finally:
                    conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, previous_attached)

            if on_vacuumed is not None:
                record_deadline = time.monotonic() + WRITE_RETRY_BUDGET_S
                record_backoff = WRITE_RETRY_MIN_S
                while True:
                    _check_abandoned()
                    try:
                        self._execute_immediate_tx(conn, on_vacuumed)
                        break
                    except sqlite3.OperationalError as exc:
                        if not is_busy_error(exc) or time.monotonic() >= record_deadline:
                            raise
                        jitter = random.uniform(
                            WRITE_RETRY_MIN_S, min(record_backoff, WRITE_RETRY_MAX_S)
                        )
                        _sleep_cancelable(min(jitter, max(0.0, record_deadline - time.monotonic())))
                        record_backoff = min(record_backoff * 2, WRITE_RETRY_MAX_S)

            with contextlib.suppress(sqlite3.Error):
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            with contextlib.suppress(sqlite3.Error):
                conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            return True

    def passive_checkpoint(
        self,
        home: Path,
        relative_path: str,
        *,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        lock_name: str = MAINTENANCE_LOCK_NAME,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
    ) -> tuple[int, int, int]:
        """Run ``PRAGMA wal_checkpoint(PASSIVE)`` under :class:`DirLock`."""
        directory, _, _ = relative_path.rpartition("/")
        lock_parent = home / directory if directory else home
        with (
            DirLock(lock_parent, lock_name),
            self.write_connection(
                home,
                relative_path,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
                inspect_header=inspect_header,
                admit_write=admit_write,
            ) as conn,
        ):
            row = conn.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            return (int(row[0]), int(row[1]), int(row[2]))

    def export_snapshot(
        self,
        home: Path,
        relative_path: str,
        destination: Path,
        *,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
    ) -> None:
        """Export a self-contained single-file SQLite snapshot via ``VACUUM INTO``."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        staged = destination.parent / f".{destination.name}.{secrets.token_hex(8)}.snap"
        # Counted among the reads with no pooled connection, with the database's turn, as
        # a read is. None where the pool has a connection to it, or there is no home.
        slot = self._enter_ephemeral_read(home, relative_path)
        try:
            try:
                if slot is None and os.path.lexists(home):
                    with self.write_connection(
                        home,
                        relative_path,
                        value_max_bytes=value_max_bytes,
                        cache_kib=cache_kib,
                    ) as conn:
                        previous_attached = conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 1)
                        try:
                            conn.execute("VACUUM INTO ?", (str(staged),))
                        finally:
                            conn.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, previous_attached)
                else:
                    # Cold path: read-only connection without query_only=ON can run VACUUM
                    # INTO without modifying the source database. With no home there is
                    # no file to look at, and the look says what is missing.
                    _, obs = _observe_cold_under_private_directory(home, relative_path, write=False)
                    _validate_header(obs.header, write=False, inspect_header=None)
                    if obs.journal_kind == "wal" and obs.wal_has_frames and not obs.shm_in_use:
                        with tempfile.TemporaryDirectory(prefix="metab-wal-snap-") as tmp:
                            scratch = Path(tmp)
                            os.chmod(scratch, PRIVATE_DIRECTORY_MODE)
                            copied = sqlite_access._private_copy(obs, scratch)  # pyright: ignore[reportPrivateUsage]
                            conn = sqlite3.connect(
                                copied.as_uri() + "?mode=ro",
                                uri=True,
                                isolation_level=None,
                                cached_statements=_CACHED_STATEMENTS,
                            )
                            try:
                                conn.execute("VACUUM INTO ?", (str(staged),))
                            finally:
                                conn.close()
                    else:
                        mode = (
                            "?mode=ro"
                            if (obs.wal_has_frames and obs.shm_in_use)
                            else "?mode=ro&immutable=1"
                        )
                        conn = sqlite3.connect(
                            (home / relative_path).as_uri() + mode,
                            uri=True,
                            isolation_level=None,
                            cached_statements=_CACHED_STATEMENTS,
                        )
                        identity = (obs.main.dev, obs.main.ino)
                        try:
                            with _first_use(obs.path, identity):
                                conn.execute("VACUUM INTO ?", (str(staged),))
                        finally:
                            conn.close()
            finally:
                if slot is not None:
                    self._leave_ephemeral_read(slot)
            os.chmod(staged, PRIVATE_FILE_MODE)
            os.replace(staged, destination)
        except BaseException:
            with contextlib.suppress(OSError):
                staged.unlink()
            raise

    # ── Read path: Four-Case Read-Only and Zero-Side-Effect GET WAL Matrix ──────

    def read[T](
        self,
        home: Path,
        relative_path: str,
        fn: Callable[[sqlite3.Connection], T],
        *,
        read_opcodes: int = DEFAULT_READ_OPCODES,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        deadline: float | None = None,
        private_copy: bool = True,
        in_place: bool = False,
        turn_until: float | None = None,
    ) -> T:
        """Execute *fn* on a read-only connection, retrying lock-free validation races."""
        return run_retried_read(
            lambda: self.read_connection(
                home,
                relative_path,
                read_opcodes=read_opcodes,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
                inspect_header=inspect_header,
                deadline=deadline,
                private_copy=private_copy,
                in_place=in_place,
                turn_until=turn_until,
            ),
            fn,
            deadline=deadline,
        )

    @contextlib.contextmanager
    def read_connection(
        self,
        home: Path,
        relative_path: str,
        *,
        read_opcodes: int = DEFAULT_READ_OPCODES,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        deadline: float | None = None,
        private_copy: bool = True,
        in_place: bool = False,
        turn_until: float | None = None,
    ) -> Generator[sqlite3.Connection]:
        """Yield a read-only connection following the four-case read-only WAL matrix.

        - **Case 1 (Active local pool):** reuses the pooled read connection after FD-free
          :meth:`PrivateDirectory.verify_entry` (zero file opens/closes, zero lock drops).
        - **Case 2 (Quiescent WAL or rollback):** opens ``?mode=ro&immutable=1`` with
          pre/post validation (zero files created, works on ``chmod 500`` / ``ST_RDONLY``).
        - **Case 3 (Live external dirty WAL):** opens ``?mode=ro`` directly, falling
          through to Case 4 on read-only permission errors. It waits for the owner's
          lock :data:`BUSY_TIMEOUT_MS` at most, and no later than *turn_until*
          (:func:`_busy_wait_s`), as a read of a log where it stands does.
        - **Case 4 (Unowned or unwritable dirty WAL):** reads from a bounded private
          ``0700`` ``$TMPDIR`` copy (raising :class:`OversizedUnrecoveredWalError` if over
          ``COPY_MAX_BYTES``). With *private_copy* false it raises
          :class:`UnownedLogError` and copies nothing: for a caller that reads only where
          the database stands, and copies it elsewhere when it cannot
          (:meth:`copy_database`). With *in_place* the log is first read where it
          stands, through an index of it that SQLite builds in its own memory, which
          writes and creates nothing beside the database and has no bound on its size;
          the copy is made only where that cannot be done. That is for a caller that
          reads another owner's database and must write nothing beside it.

        A database whose writer died inside a transaction and left its rollback journal
        is none of these: :class:`UnownedLogError`, whatever the caller asked for.

        Cases 2 to 4 are read as the one thread of this process that is at the database
        (:class:`_Turn`): closing any other descriptor of its files would drop the lock
        that keeps a writer's checkpoint from under the read.

        A read waits for this process's own close of the database, and for its writer's
        first open, and at its bound says the database is in use
        (:class:`ReadTurnError`). It waits for those, and for its turn, until
        *turn_until*, a time of the monotonic clock, where one is given: for a caller
        that has a wait of its own to keep to, as one that waits as long for a lock on
        the same store. Inside its own write a thread is let in at once, and inside
        another read, or what a writer's first open asks its caller, it is refused
        (:class:`NestedUseError`).
        """
        # Try Case 1 first when a slot already exists with an active pooled connection.
        until = time.monotonic() + SLOT_WAIT_S if turn_until is None else turn_until
        while True:
            slot = self._lookup_slot(home, relative_path)
            if slot is None:
                break
            with slot.cond:
                if not self._make_way(slot, until, _read_held_up, for_first_open=True):
                    continue
                if not slot.has_pooled_connection() or slot.identity is None:
                    break
                if slot.reader_thread == threading.get_ident():
                    raise NestedUseError(
                        "a read of a database through the pool inside another on one thread"
                    )
                expected_id = slot.identity
                slot.active_users += 1
                self._record_scope(slot)

            # Case 1: FD-free privacy verification under one ancestor walk.
            replace_slot = False
            try:
                _verify_hot_fd_free(
                    home, relative_path, expected_identity=expected_id, purpose="read"
                )
            except FileNotFoundError:
                with slot.cond:
                    slot.active_users -= 1
                    slot.cond.notify_all()
                self._close_unusable(slot, checkpoint=False, until=turn_until)
                raise
            except _SlotClobberedError as exc:
                with slot.cond:
                    slot.active_users -= 1
                    slot.cond.notify_all()
                if not self._close_unusable(slot, checkpoint=False, until=turn_until):
                    raise _read_held_up() from exc
                continue
            except PrivateStorageError as exc:
                with slot.cond:
                    slot.active_users -= 1
                    slot.cond.notify_all()
                if exc.replaced:
                    if not self._close_unusable(slot, checkpoint=False, until=turn_until):
                        raise _read_held_up() from exc
                    continue
                raise

            # Reuse or lazily open slot.reader while slot.writer is already admitted.
            try:
                self._acquire_lock_cancelable(slot.reader_lock)
            except BaseException:
                with slot.cond:
                    slot.active_users -= 1
                    slot.cond.notify_all()
                raise

            slot.reader_thread = threading.get_ident()
            try:
                reader = slot.reader
                if reader is None:
                    reader = sqlite3.connect(
                        slot.db_path.as_uri() + "?mode=ro",
                        uri=True,
                        timeout=BUSY_TIMEOUT_MS / 1000.0,
                        isolation_level=None,
                        check_same_thread=False,
                        cached_statements=_CACHED_STATEMENTS,
                    )
                    try:
                        with _first_use(slot.db_path, expected_id):
                            _configure_read_connection(
                                reader,
                                read_opcodes=read_opcodes,
                                deadline=deadline,
                                value_max_bytes=value_max_bytes,
                                cache_kib=cache_kib,
                            )
                            reader.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
                    except PrivateStorageError as exc:
                        reader.close()
                        if exc.replaced:
                            continue  # the next look at the slot finds it so, and closes it
                        raise
                    except BaseException:
                        reader.close()
                        raise
                    with slot.cond:
                        slot.reader = reader
                        slot.value_max_bytes = value_max_bytes
                        slot.cache_kib = cache_kib
                else:
                    if value_max_bytes != slot.value_max_bytes:
                        reader.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, value_max_bytes)
                        slot.value_max_bytes = value_max_bytes
                    sqlite_access.bound_work(reader, opcodes=read_opcodes, deadline=deadline)

                try:
                    yield reader
                except sqlite3.DatabaseError as exc:
                    if _is_notadb_error(exc):
                        replace_slot = True
                    raise
                finally:
                    with contextlib.suppress(sqlite3.Error):
                        reader.set_progress_handler(None, 0)
                        if reader.in_transaction:
                            reader.execute("ROLLBACK")
            finally:
                slot.reader_thread = None
                slot.reader_lock.release()
                with slot.cond:
                    slot.active_users -= 1
                    slot.cond.notify_all()
                if replace_slot:
                    self._close_unusable(slot, checkpoint=True, until=turn_until)
            return

        # Cold 0 -> 1 path (Cases 2, 3, and 4).
        with self._cold_read_connection(
            home,
            relative_path,
            read_opcodes=read_opcodes,
            value_max_bytes=value_max_bytes,
            cache_kib=cache_kib,
            inspect_header=inspect_header,
            deadline=deadline,
            private_copy=private_copy,
            in_place=in_place,
            turn_until=turn_until,
        ) as conn:
            yield conn

    @contextlib.contextmanager
    def _cold_read_connection(
        self,
        home: Path,
        relative_path: str,
        *,
        read_opcodes: int,
        value_max_bytes: int,
        cache_kib: int,
        inspect_header: Callable[[bytes], None] | None,
        deadline: float | None,
        private_copy: bool,
        in_place: bool,
        turn_until: float | None,
    ) -> Generator[sqlite3.Connection]:
        """Run cold ``0 -> 1`` read-only admission and open under Case 2, Case 3, or Case 4."""
        # First observe cold while checking whether a slot exists (and registering an
        # ephemeral read guard so no writer opens and takes locks while our ephemeral FD closes).
        slot = self._enter_ephemeral_read(home, relative_path, turn_until)
        if slot is None:
            if not os.path.lexists(home):
                # No home yet: let cold admission produce the path-free error.
                _observe_cold_under_private_directory(home, relative_path, write=False)
                raise FileNotFoundError("the database file does not exist")
            # A pooled connection became active while we waited: start over, to read
            # through it (Case 1), or cold after all where it has been closed since. A
            # look at the files from here would be outside this read's turn, and would
            # say of a database closed a moment ago that it does not exist.
            with self.read_connection(
                home,
                relative_path,
                read_opcodes=read_opcodes,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
                inspect_header=inspect_header,
                deadline=deadline,
                private_copy=private_copy,
                in_place=in_place,
                turn_until=turn_until,
            ) as conn:
                yield conn
            return

        try:
            _, obs = _observe_cold_under_private_directory(home, relative_path, write=False)
            _validate_header(obs.header, write=False, inspect_header=inspect_header)

            # Wait briefly if a rollback journal is live. One whose writer died is rolled
            # back only by a connection that may write, which no read here is, so no wait
            # ends it.
            if obs.journal_live:
                if obs.journal_unowned:
                    raise UnownedLogError(
                        errno.EAGAIN, "the database's journal cannot be read where it stands"
                    )
                raise _RetryableReadError("rollback journal is live")

            # Case 2: Rollback database or quiescent WAL (no -wal or -wal <= WAL_HEADER_BYTES).
            if obs.journal_kind == "rollback" or not obs.wal_has_frames:
                obs = self._wait_racy_window(obs)
                with self._open_immutable_validated(
                    obs,
                    read_opcodes=read_opcodes,
                    deadline=deadline,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                ) as conn:
                    yield conn
                return

            # Case 3: Live dirty WAL (-wal has frames AND -shm exists with live SHM_DMS_BYTE holder).
            if obs.shm is not None and obs.shm_in_use:
                case3_conn: sqlite3.Connection | None = None
                try:
                    case3_conn = sqlite3.connect(
                        obs.path.as_uri() + "?mode=ro",
                        uri=True,
                        timeout=_busy_wait_s(turn_until),
                        isolation_level=None,
                        cached_statements=_CACHED_STATEMENTS,
                    )
                    identity = (obs.main.dev, obs.main.ino)
                    with _first_use(obs.path, identity):
                        _configure_read_connection(
                            case3_conn,
                            read_opcodes=read_opcodes,
                            deadline=deadline,
                            value_max_bytes=value_max_bytes,
                            cache_kib=cache_kib,
                        )
                        # Probe schema/shm accessibility before yielding so EACCES/EROFS/
                        # SQLITE_READONLY on `-shm` mapping falls through cleanly to Case 4.
                        case3_conn.execute("BEGIN")
                        case3_conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
                        case3_conn.execute("ROLLBACK")
                except PrivateStorageError as exc:
                    if case3_conn is not None:
                        _close_reader_cleanly(case3_conn)
                    if exc.replaced:
                        raise _RetryableReadError("database changed while opening Case 3") from exc
                    raise
                except (sqlite3.Error, OSError) as exc:
                    if case3_conn is not None:
                        _close_reader_cleanly(case3_conn)
                        case3_conn = None
                    if _is_readonly_permission_error(exc):
                        # Fall through to Case 4 private copy below.
                        pass
                    elif isinstance(exc, sqlite3.Error) and is_busy_error(exc):
                        raise _RetryableReadError("live WAL busy") from exc
                    else:
                        raise
                if case3_conn is not None:
                    try:
                        yield case3_conn
                    finally:
                        _close_reader_cleanly(case3_conn)
                    return

            # Case 4 where the database stands, for a caller that asked. `readonly_shm=1`
            # has SQLite open the log's index read-only; with no live connection to vouch
            # for that file it does not map it, and reads the log into an index in its own
            # memory for each read. An index file has to exist, whatever it holds. Where
            # there is none, on an older library, and wherever the open fails, the read
            # goes on to the copy below.
            if (
                in_place
                and obs.shm is not None
                and sqlite_access.library_version() >= UNOWNED_LOG_IN_PLACE_MIN_LIBRARY
            ):
                standing: sqlite3.Connection | None = None
                try:
                    standing = sqlite3.connect(
                        obs.path.as_uri() + "?mode=ro&readonly_shm=1",
                        uri=True,
                        timeout=_busy_wait_s(turn_until),
                        isolation_level=None,
                        cached_statements=_CACHED_STATEMENTS,
                    )
                    identity = (obs.main.dev, obs.main.ino)
                    with _first_use(obs.path, identity):
                        _configure_read_connection(
                            standing,
                            read_opcodes=read_opcodes,
                            deadline=deadline,
                            value_max_bytes=value_max_bytes,
                            cache_kib=cache_kib,
                        )
                        standing.execute("BEGIN")
                        standing.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
                        standing.execute("ROLLBACK")
                except (sqlite3.Error, OSError, PrivateStorageError) as exc:
                    # The copy below is this read's answer, as before; why it was needed
                    # is worth a line to whoever asks why a read took one.
                    log.debug("a log nobody owns was not read where it stands: %r", exc)
                    if standing is not None:
                        _close_reader_cleanly(standing)
                        standing = None
                if standing is not None:
                    try:
                        yield standing
                    finally:
                        _close_reader_cleanly(standing)
                    return

            # Case 4: Unowned or unwritable dirty WAL -> bounded private 0700 $TMPDIR copy.
            if not private_copy:
                raise UnownedLogError(
                    errno.EAGAIN, "the database's log cannot be read where it stands"
                )
            with self._open_private_copy(
                obs,
                read_opcodes=read_opcodes,
                deadline=deadline,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
            ) as conn:
                yield conn
        finally:
            self._leave_ephemeral_read(slot)

    def _enter_ephemeral_read(
        self, home: Path, relative_path: str, turn_until: float | None = None
    ) -> _DatabaseSlot | None:
        """Reserve an ephemeral cold read on *relative_path*, or return None if now pooled.

        The read has the database's turn (:class:`_Turn`) until it is left. It waits
        until *turn_until* where its caller gives a time, for a close of the pooled
        connections or a writer's first open to end and then for its turn; with none
        given, :data:`SLOT_WAIT_S` for the first and :data:`COLD_READ_TURN_WAIT_S` for
        the turn.
        """
        until = time.monotonic() + SLOT_WAIT_S if turn_until is None else turn_until
        while True:
            try:
                slot = self._slot_for(home, relative_path)
            except OSError:
                # Missing or inaccessible home: run cold admission directly so home.py
                # raises its exact path-free PrivateStorageError / FileNotFoundError.
                return None
            with slot.cond:
                if slot.turn.held():
                    # Inside a read, or what a writer's first open asks its caller: the
                    # look would be made under the connection either has open.
                    raise NestedUseError(
                        "a read of a database inside a read or first open of it on one thread"
                    )
                if not self._make_way(slot, until, _read_held_up, for_first_open=True):
                    # Started over with nothing of that slot in hand, which its users
                    # need to leave it.
                    continue
                if slot.has_pooled_connection():
                    return None
                slot.ephemeral_reads += 1
            break
        # Counted before it waits for its turn, so that no thread waits for a writer's
        # first open with the turn in hand, and that open waits for the reads in line
        # as it does for the one that is open.
        try:
            self._take_turn(slot.turn, _read_turn_busy, until=turn_until)
        except BaseException:
            with slot.cond:
                slot.ephemeral_reads -= 1
                slot.cond.notify_all()
            raise
        return slot

    def _leave_ephemeral_read(self, slot: _DatabaseSlot) -> None:
        try:
            slot.turn.release()
        finally:
            # Whatever the turn said: a writer's first open waits for this count.
            with slot.cond:
                slot.ephemeral_reads -= 1
                slot.cond.notify_all()

    @staticmethod
    def _wait_racy_window(obs: sqlite_access.Observation) -> sqlite_access.Observation:
        """Skip a racy mtime window on a cold WAL immutable read without re-walking ancestors."""
        if obs.journal_kind != "wal":
            return obs
        window_ns = int(_RACY_MTIME_S * 1e9)
        stamps = [obs.main.mtime_ns] + ([obs.wal.mtime_ns] if obs.wal is not None else [])
        racy_remaining = 0.0
        for stamp in stamps:
            delta = obs.observed_ns - stamp
            if -window_ns < delta < window_ns:
                racy_remaining = max(racy_remaining, (window_ns - max(delta, 0)) / 1e9)
        if racy_remaining <= 0.0:
            return obs
        _sleep_cancelable(racy_remaining + 0.002)
        after = _reobserve_fast(obs.path)
        if after is None or not obs.unchanged(after):
            raise _RetryableReadError("database changed during racy mtime window")
        return after

    @contextlib.contextmanager
    def _open_immutable_validated(
        self,
        obs: sqlite_access.Observation,
        *,
        read_opcodes: int,
        deadline: float | None,
        value_max_bytes: int,
        cache_kib: int,
    ) -> Generator[sqlite3.Connection]:
        """Case 2: open ``?mode=ro&immutable=1`` and validate unchanged stats/headers after."""
        conn = sqlite3.connect(
            obs.path.as_uri() + "?mode=ro&immutable=1",
            uri=True,
            timeout=sqlite_access.BUSY_TIMEOUT_SECONDS,
            isolation_level=None,
            cached_statements=_CACHED_STATEMENTS,
        )
        read_error: sqlite3.Error | None = None
        try:
            _configure_read_connection(
                conn,
                read_opcodes=read_opcodes,
                deadline=deadline,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
            )
            yield conn
        except sqlite3.Error as exc:
            read_error = exc
            raise
        finally:
            _close_reader_cleanly(conn)
            after = _reobserve_fast(obs.path)
            unchanged = after is not None and obs.unchanged(after)
            if not unchanged:
                # Concurrent commit or checkpoint invalidated this lock-free read.
                if read_error is not None:
                    raise _RetryableReadError(
                        "database changed during immutable read"
                    ) from read_error
                raise _RetryableReadError("database changed during immutable read")

    @contextlib.contextmanager
    def _open_private_copy(
        self,
        obs: sqlite_access.Observation,
        *,
        read_opcodes: int,
        deadline: float | None,
        value_max_bytes: int,
        cache_kib: int,
    ) -> Generator[sqlite3.Connection]:
        """Case 4: copy main DB + ``-wal`` into a private ``0700`` ``$TMPDIR`` folder."""
        max_bytes = sqlite_access.COPY_MAX_BYTES
        total = obs.main.size + (obs.wal.size if obs.wal is not None else 0)
        if total > max_bytes:
            raise OversizedUnrecoveredWalError(
                errno.EFBIG,
                f"unrecovered WAL database ({total:,} bytes) exceeds copy limit ({max_bytes:,} bytes)",
            )
        with tempfile.TemporaryDirectory(prefix="metab-wal-ro-") as tmp:
            scratch = Path(tmp)
            os.chmod(scratch, PRIVATE_DIRECTORY_MODE)
            try:
                copied = sqlite_access._private_copy(obs, scratch)  # pyright: ignore[reportPrivateUsage]
            except OSError as exc:
                if exc.errno in _NO_ROOM_ERRNOS:
                    raise UnownedLogError(exc.errno, "no room for a private copy") from exc
                raise _RetryableReadError("source changed while making private WAL copy") from exc
            # Ensure copied files are owner-writable inside scratch so SQLite can build db-shm
            # even when source files were 0400 inside a 0500 directory.
            os.chmod(copied, PRIVATE_FILE_MODE)
            copied_wal = sqlite_access.sidecar(copied, "-wal")
            if copied_wal.exists():
                os.chmod(copied_wal, PRIVATE_FILE_MODE)
            after = _reobserve_fast(obs.path)
            if after is None or not obs.unchanged(after):
                raise _RetryableReadError("source changed during private WAL copy")
            conn = sqlite3.connect(
                copied.as_uri() + "?mode=ro",
                uri=True,
                timeout=BUSY_TIMEOUT_MS / 1000.0,
                isolation_level=None,
                cached_statements=_CACHED_STATEMENTS,
            )
            try:
                _configure_read_connection(
                    conn,
                    read_opcodes=read_opcodes,
                    deadline=deadline,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                )
                yield conn
            finally:
                _close_reader_cleanly(conn)

    # ── A copy the caller keeps ─────────────────────────────────────────────────

    def copy_database(
        self,
        home: Path,
        relative_path: str,
        target_relative: str,
        *,
        max_bytes: int,
        admit: Callable[[sqlite3.Connection], object] | None = None,
        read_opcodes: int = DEFAULT_READ_OPCODES,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        turn_until: float | None = None,
    ) -> Literal["pages", "files"]:
        """Leave in *target_relative* a copy of the database at *relative_path*, as of one moment.

        For a database this process does not own and must not write beside. The source
        is only read, as :meth:`read_connection` reads it, and nothing is created in its
        directory. *target_relative* names an existing owner-only file that nothing else
        uses, as :meth:`initialize_from` gives its builder; what it holds, and any
        journal or log beside it, is replaced. Returns how the copy was made:

        - ``"pages"``: a connection read the source where it stands (cases 1 to 3 of
          :meth:`read_connection`). *admit* looked at it inside the read transaction,
          and what it raised stopped the copy before a page moved. SQLite's backup then
          copied that transaction's pages, which runs none of the source's SQL.
        - ``"files"``: the source's log holds frames no connection can read in place
          (case 4), or its writer died and left a rollback journal. The main file and
          then the log or journal were copied as files, to the target and to that
          sidecar's name beside it, and the copy counts only if the source was the same
          after it as before, as for a private copy. *admit* has not seen it.

        Either way the caller opens the target next, with a connection that may write,
        which recovers a log beside it or rolls a journal back: the copy then holds what
        the source's owner last committed, as its next start would have left the source.
        This is :meth:`read_connection`'s private copy made where the caller keeps it:
        bounded by *max_bytes*, since it is made once and not for every request, on the
        disk the copy stays on and not in the temporary folder, and never copied twice.

        A failure says whose it is. :class:`CopyTargetError` is one of writing the copy,
        or one that may have been, and says nothing about the source. Every other error
        is of reading the source: :class:`CopyTooLargeError` for one past *max_bytes*,
        :class:`ReadRaceError` when it kept changing under the copy or its files could
        not be read, and whatever *admit* or opening it raises. *turn_until* is how
        long the copy waits for another thread of this process to be done with the
        source, as for :meth:`read_connection`.
        """
        target = home / target_relative

        def clear() -> None:
            # An earlier try may have left a log or a journal beside the target, and
            # SQLite would apply it to whatever the target holds next.
            try:
                os.truncate(target, 0)
                for suffix in _SIDECARS:
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(f"{target}{suffix}")
            except OSError as exc:
                raise _copy_failed(exc) from exc

        def copy_pages(db: sqlite3.Connection) -> None:
            db.execute("BEGIN")
            try:
                if admit is not None:
                    admit(db)
                page_size: int = db.execute("PRAGMA main.page_size").fetchone()[0]
                page_count: int = db.execute("PRAGMA main.page_count").fetchone()[0]
                if page_size * page_count > max_bytes:
                    raise CopyTooLargeError(
                        errno.EFBIG, "the database is larger than its copy may be"
                    )
                clear()
                try:
                    copied = sqlite3.connect(
                        target, isolation_level=None, cached_statements=_CACHED_STATEMENTS
                    )
                except sqlite3.Error as exc:
                    raise CopyTargetError(errno.EIO, "the copy could not be opened") from exc
                with contextlib.closing(copied):
                    try:
                        db.backup(copied)
                    except sqlite3.Error as exc:
                        if _backup_failed_at_source(exc):
                            raise
                        raise CopyTargetError(
                            errno.ENOSPC
                            if _primary_code(exc) == sqlite3.SQLITE_FULL
                            else errno.EIO,
                            "the copy could not be written",
                        ) from exc
            finally:
                if db.in_transaction:
                    with contextlib.suppress(sqlite3.Error):
                        db.execute("ROLLBACK")

        def attempt() -> Literal["pages", "files"]:
            try:
                with self.read_connection(
                    home,
                    relative_path,
                    read_opcodes=read_opcodes,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                    inspect_header=inspect_header,
                    private_copy=False,
                    turn_until=turn_until,
                ) as db:
                    copy_pages(db)
            except UnownedLogError:
                clear()
                self._copy_files(
                    home,
                    relative_path,
                    target_relative,
                    max_bytes=max_bytes,
                    inspect_header=inspect_header,
                    turn_until=turn_until,
                )
                return "files"
            return "pages"

        return _run_retried(attempt)

    def _copy_files(
        self,
        home: Path,
        relative_path: str,
        target_relative: str,
        *,
        max_bytes: int,
        inspect_header: Callable[[bytes], None] | None,
        turn_until: float | None,
    ) -> None:
        """:meth:`copy_database` for a database whose log no connection reads in place.

        Its own look at the source, in its own turn at it and under its own guard
        against a writer of this process: the main file goes first, as in a private
        copy, because a checkpoint during the copy moves only pages the log still holds,
        so the pair is consistent unless the log restarts, which the look after the copy
        sees.
        """
        slot = self._enter_ephemeral_read(home, relative_path, turn_until)
        if slot is None:
            # This process opened the database meanwhile, or the home is gone: the next
            # try reads it in place, or says what is missing.
            raise _RetryableReadError("the database is open in this process")
        try:
            _, obs = _observe_cold_under_private_directory(home, relative_path, write=False)
            _validate_header(obs.header, write=False, inspect_header=inspect_header)
            if obs.journal_live:
                _copy_with_journal(home, relative_path, target_relative, obs, max_bytes=max_bytes)
                return
            if obs.wal is None or not obs.wal_has_frames:
                raise _RetryableReadError("the database no longer has a log to copy")
            if obs.main.size + obs.wal.size > max_bytes:
                raise CopyTooLargeError(errno.EFBIG, "the database is larger than its copy may be")
            _copy_private_file(home, relative_path, target_relative, obs.main, create=False)
            _copy_private_file(
                home, relative_path + "-wal", target_relative + "-wal", obs.wal, create=True
            )
            after = _reobserve_fast(obs.path)
            if after is None or not obs.unchanged(after):
                raise _RetryableReadError("the database changed while its files were copied")
        finally:
            self._leave_ephemeral_read(slot)

    # ── Write path: pooled WAL writer, BEGIN IMMEDIATE, jittered retry ──────────

    @contextlib.contextmanager
    def write_connection(
        self,
        home: Path,
        relative_path: str,
        *,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
        turn_until: float | None = None,
    ) -> Generator[sqlite3.Connection]:
        """Yield the pooled WAL write connection for ``(home, relative_path)``.

        Cold ``0 -> 1`` opens inspect the database and sidecars while zero connections are
        open in this process, run *admit_write* read-only (zero disk writes) before
        switching to WAL mode, and then pool the RW connection. Hot calls verify privacy
        and ``(st_dev, st_ino)`` FD-free via :meth:`PrivateDirectory.verify_entry`.

        A cold open is made in the database's turn (:class:`_Turn`), once the reads this
        process has open with no pooled connection are done. A write waits for those,
        and for this process's own close of the database, until *turn_until* where one
        is given, as for a read (:meth:`read_connection`), and at its bound says so
        (:class:`WriteTurnError`). Its wait for another thread's write of the database
        ends then too; given no *turn_until*, a write waits for that one however long
        it takes, as a ``VACUUM`` may. When *turn_until* is given, SQLite's wait for
        another process's lock is also cut to what is left until *turn_until*
        (:func:`_busy_wait_s`). It is never begun inside another use of the
        database on the calling thread (:class:`NestedUseError`), and neither
        *inspect_header* nor *admit_write* may use the database through the pool.
        """
        until = time.monotonic() + SLOT_WAIT_S if turn_until is None else turn_until
        while True:
            slot = self._slot_for(home, relative_path)
            with slot.cond:
                if self._inside(slot):
                    # Inside a write it would wait for its own thread, and inside a read
                    # for a thread that may be waiting, in a write, to read.
                    raise NestedUseError(
                        "a write of a database inside another use of it on one thread"
                    )
                if not self._make_way(slot, until, _write_held_up, for_first_open=False):
                    continue
            self._acquire_lock_cancelable(slot.writer_lock, until=turn_until)
            holding_writer_lock = True
            try:
                with slot.cond:
                    if slot.closed or slot.closing:
                        # Closed, or a close of it began, while this waited for the lock.
                        continue
                    slot.writer_thread = threading.get_ident()
                    has_writer = slot.writer is not None
                    expected_id = slot.identity
                    if has_writer and expected_id is not None:
                        slot.active_users += 1
                        self._record_scope(slot)
                    else:
                        # A first open from here on, which a close waits for and which
                        # keeps new reads with no pooled connection from being counted.
                        slot.writer_opening = True

                if has_writer and expected_id is not None:
                    # Hot path: FD-free verification, zero file opens/closes.
                    try:
                        _verify_hot_fd_free(
                            home, relative_path, expected_identity=expected_id, purpose="write"
                        )
                    except FileNotFoundError:
                        with slot.cond:
                            slot.active_users -= 1
                            slot.cond.notify_all()
                        holding_writer_lock = False
                        self._release_writer(slot)
                        self._close_unusable(slot, checkpoint=False, until=turn_until)
                        raise
                    except _SlotClobberedError as exc:
                        with slot.cond:
                            slot.active_users -= 1
                            slot.cond.notify_all()
                        holding_writer_lock = False
                        self._release_writer(slot)
                        if not self._close_unusable(slot, checkpoint=False, until=turn_until):
                            raise _write_held_up() from exc
                        continue
                    except PrivateStorageError as exc:
                        with slot.cond:
                            slot.active_users -= 1
                            slot.cond.notify_all()
                        if exc.replaced:
                            holding_writer_lock = False
                            self._release_writer(slot)
                            if not self._close_unusable(slot, checkpoint=False, until=turn_until):
                                raise _write_held_up() from exc
                            continue
                        raise

                    writer = slot.writer
                    assert writer is not None
                    invalidate = False
                    try:
                        if value_max_bytes != slot.value_max_bytes:
                            writer.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, value_max_bytes)
                            slot.value_max_bytes = value_max_bytes
                        if turn_until is not None:
                            writer.execute(f"PRAGMA busy_timeout = {_busy_timeout_ms(turn_until)}")
                        yield writer
                    except sqlite3.DatabaseError as exc:
                        if _is_notadb_error(exc):
                            invalidate = True
                        raise
                    finally:
                        with contextlib.suppress(sqlite3.Error):
                            if writer.in_transaction:
                                writer.execute("ROLLBACK")
                        if turn_until is not None:
                            with contextlib.suppress(sqlite3.Error):
                                writer.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
                        with slot.cond:
                            slot.active_users -= 1
                            slot.cond.notify_all()
                        if invalidate:
                            holding_writer_lock = False
                            self._release_writer(slot)
                            self._close_unusable(slot, checkpoint=True, until=turn_until)
                    return

                # Cold 0 -> 1 writer open: wait for the reads with no pooled connection
                # that are in flight or in line, then take the database's turn, so that
                # this is the only thread at the database from its look at the files
                # until its connection is the pooled one.
                try:
                    with slot.cond:
                        self._wait(slot, _DatabaseSlot.unread_cold, until, _write_held_up)
                        existing_reader = slot.reader
                        expected_id = slot.identity
                    self._take_turn(slot.turn, _write_held_up, until=until)
                except BaseException:
                    with slot.cond:
                        slot.writer_opening = False
                        slot.cond.notify_all()
                    raise

                try:
                    try:
                        if existing_reader is not None and expected_id is not None:
                            # A pooled reader already admitted this database; verify FD-free.
                            _verify_hot_fd_free(
                                home, relative_path, expected_identity=expected_id, purpose="write"
                            )
                            admitted_id = expected_id
                        else:
                            # Zero connections in this process: run full cold admission and
                            # close all inspection FDs before sqlite3.connect.
                            _, obs = _observe_cold_under_private_directory(
                                home, relative_path, write=True
                            )
                            _validate_header(obs.header, write=True, inspect_header=inspect_header)
                            admitted_id = (obs.main.dev, obs.main.ino)
                            # If caller supplies a write admission preflight, run it read-only
                            # BEFORE opening RW / switching journal_mode=WAL so newer or unknown
                            # catalogs are refused with zero bytes touched on disk.
                            if admit_write is not None and obs.header:
                                # Oversized crashed WAL with <= supported header user_version:
                                # proceed to RW open so SQLite recovers -shm, then let the
                                # caller's transaction check _declarations before writing.
                                with contextlib.suppress(OversizedUnrecoveredWalError):
                                    self._preflight_admit_read_only(
                                        obs,
                                        admit_write,
                                        value_max_bytes=value_max_bytes,
                                        cache_kib=cache_kib,
                                        until=turn_until,
                                    )

                        writer = sqlite3.connect(
                            slot.db_path.as_uri() + "?mode=rw",
                            uri=True,
                            timeout=_busy_wait_s(turn_until),
                            isolation_level=None,
                            check_same_thread=False,
                            cached_statements=_CACHED_STATEMENTS,
                        )
                        try:
                            with _first_use(slot.db_path, admitted_id):
                                autocheckpoint = _configure_write_connection(
                                    writer,
                                    value_max_bytes=value_max_bytes,
                                    cache_kib=cache_kib,
                                    busy_timeout_ms=_busy_timeout_ms(turn_until),
                                )
                        except BaseException:
                            # As it closes, SQLite does not ask whose the name is for a
                            # connection whose first transaction failed, and would delete
                            # the log of a database that took it meanwhile.
                            _disable_checkpoint_on_close(writer)
                            writer.close()
                            raise
                    except BaseException:
                        with slot.cond:
                            slot.writer_opening = False
                            slot.cond.notify_all()
                        raise

                    with slot.cond:
                        slot.writer = writer
                        slot.identity = admitted_id
                        slot.autocheckpoint = autocheckpoint
                        slot.value_max_bytes = value_max_bytes
                        slot.cache_kib = cache_kib
                        slot.writer_opening = False
                        slot.active_users += 1
                        self._record_scope(slot)
                        slot.cond.notify_all()
                finally:
                    slot.turn.release()

                invalidate = False
                try:
                    yield writer
                except sqlite3.DatabaseError as exc:
                    if _is_notadb_error(exc):
                        invalidate = True
                    raise
                finally:
                    with contextlib.suppress(sqlite3.Error):
                        if writer.in_transaction:
                            writer.execute("ROLLBACK")
                    if turn_until is not None:
                        with contextlib.suppress(sqlite3.Error):
                            writer.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
                    with slot.cond:
                        slot.active_users -= 1
                        slot.cond.notify_all()
                    if invalidate:
                        holding_writer_lock = False
                        self._release_writer(slot)
                        self._close_unusable(slot, checkpoint=True, until=turn_until)
                return
            finally:
                if holding_writer_lock:
                    self._release_writer(slot)

    def _preflight_admit_read_only(
        self,
        obs: sqlite_access.Observation,
        admit_write: Callable[[sqlite3.Connection], None],
        *,
        value_max_bytes: int,
        cache_kib: int,
        until: float | None = None,
    ) -> None:
        """Run *admit_write* strictly read-only on *obs* (with zero disk mutations)."""
        deadline = time.monotonic() + _READ_RETRY_BUDGET_S
        if until is not None:
            deadline = min(deadline, until)
        wait = sqlite_access.RETRY_FIRST_SECONDS
        current_obs = obs
        while True:
            try:
                if current_obs.journal_live:
                    raise _RetryableReadError("rollback journal is live")
                if current_obs.journal_kind == "rollback" or not current_obs.wal_has_frames:
                    current_obs = self._wait_racy_window(current_obs)
                    with self._open_immutable_validated(
                        current_obs,
                        read_opcodes=DEFAULT_READ_OPCODES,
                        deadline=None,
                        value_max_bytes=value_max_bytes,
                        cache_kib=cache_kib,
                    ) as conn:
                        admit_write(conn)
                    return
                if current_obs.shm is not None and current_obs.shm_in_use:
                    conn = sqlite3.connect(
                        current_obs.path.as_uri() + "?mode=ro",
                        uri=True,
                        timeout=_busy_wait_s(until),
                        isolation_level=None,
                        cached_statements=_CACHED_STATEMENTS,
                    )
                    identity = (current_obs.main.dev, current_obs.main.ino)
                    try:
                        with _first_use(current_obs.path, identity):
                            _configure_read_connection(
                                conn,
                                read_opcodes=DEFAULT_READ_OPCODES,
                                deadline=None,
                                value_max_bytes=value_max_bytes,
                                cache_kib=cache_kib,
                            )
                            conn.execute("BEGIN")
                            admit_write(conn)
                            conn.execute("ROLLBACK")
                        return
                    except (sqlite3.Error, OSError) as exc:
                        if _is_readonly_permission_error(exc):
                            pass
                        elif isinstance(exc, sqlite3.Error) and is_busy_error(exc):
                            raise _RetryableReadError("live WAL busy") from exc
                        else:
                            raise
                    finally:
                        _close_reader_cleanly(conn)
                with self._open_private_copy(
                    current_obs,
                    read_opcodes=DEFAULT_READ_OPCODES,
                    deadline=None,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                ) as conn:
                    admit_write(conn)
                return
            except UnownedLogError:
                # No room for that copy. The caller's transaction checks before it writes,
                # as it does for a database that stays busy below.
                return
            except _RetryableReadError:
                if time.monotonic() >= deadline:
                    return
                _sleep_cancelable(min(wait, max(0.0, deadline - time.monotonic())))
                wait = min(wait * 2, sqlite_access.RETRY_MAX_SECONDS)
                refreshed = _reobserve_fast(obs.path)
                if refreshed is None:
                    return
                current_obs = refreshed

    def write_transaction[T](
        self,
        home: Path,
        relative_path: str,
        fn: Callable[[sqlite3.Connection], T],
        *,
        value_max_bytes: int = sqlite_access.VALUE_MAX_BYTES,
        cache_kib: int = DEFAULT_CACHE_KIB,
        inspect_header: Callable[[bytes], None] | None = None,
        admit_write: Callable[[sqlite3.Connection], None] | None = None,
        lock_name: str = MAINTENANCE_LOCK_NAME,
        turn_until: float | None = None,
    ) -> T:
        """Run *fn* inside ``BEGIN IMMEDIATE ... COMMIT`` with jittered ``SQLITE_BUSY`` retry.

        After commit, publishes the WAL read mark via a trivial read so subsequent ``GET``
        requests leave ``-shm`` byte-for-byte unchanged, and triggers a DirLock-serialized
        PASSIVE checkpoint when running on SQLite ``< 3.51.3`` past the WAL size threshold.
        *turn_until* bounds both the wait for this process's own uses of the database
        (:meth:`write_connection`, another thread's write among them) and the wait and
        ``SQLITE_BUSY`` retries for another process's lock (:func:`_busy_wait_s`).
        """
        deadline = time.monotonic() + WRITE_RETRY_BUDGET_S
        if turn_until is not None:
            deadline = min(deadline, turn_until)
        backoff = WRITE_RETRY_MIN_S
        attempt = 0
        while True:
            attempt += 1
            _check_abandoned()
            try:
                with self.write_connection(
                    home,
                    relative_path,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                    inspect_header=inspect_header,
                    admit_write=admit_write,
                    turn_until=turn_until,
                ) as conn:
                    result = self._execute_immediate_tx(
                        conn, fn, until=deadline if turn_until is not None else None
                    )
                    needs_fallback_checkpoint = (
                        sqlite_access.library_version() < AUTOCHECKPOINT_MIN_LIBRARY
                    )
            except sqlite3.OperationalError as exc:
                if not is_busy_error(exc) or time.monotonic() >= deadline:
                    raise
                jitter = random.uniform(WRITE_RETRY_MIN_S, min(backoff, WRITE_RETRY_MAX_S))
                _sleep_cancelable(min(jitter, max(0.0, deadline - time.monotonic())))
                backoff = min(backoff * 2, WRITE_RETRY_MAX_S)
                continue
            except sqlite3.DatabaseError as exc:
                if _is_notadb_error(exc) and attempt == 1:
                    # A pooled handle saw an in-place overwrite with non-SQLite bytes;
                    # retry once so cold 0 -> 1 admission inspects the header cleanly.
                    continue
                raise
            except PrivateStorageError as exc:
                if exc.replaced and attempt < 4:
                    continue
                raise

            if needs_fallback_checkpoint:
                self._maybe_fallback_checkpoint(
                    home,
                    relative_path,
                    value_max_bytes=value_max_bytes,
                    cache_kib=cache_kib,
                    lock_name=lock_name,
                )
            return result

    @staticmethod
    def _execute_immediate_tx[T](
        conn: sqlite3.Connection,
        fn: Callable[[sqlite3.Connection], T],
        *,
        until: float | None = None,
    ) -> T:
        abandon = _current_abandon()
        timeout_ms = _busy_timeout_ms(until)
        begin_ms = min(_CANCELABLE_BUSY_SLICE_MS, timeout_ms) if abandon is not None else timeout_ms
        if abandon is not None or until is not None:
            conn.execute(f"PRAGMA busy_timeout = {begin_ms}")
        try:
            conn.execute("BEGIN IMMEDIATE")
        finally:
            if abandon is not None or until is not None:
                with contextlib.suppress(sqlite3.Error):
                    conn.execute(f"PRAGMA busy_timeout = {_busy_timeout_ms(until)}")
        try:
            _check_abandoned()
            result = fn(conn)
            _check_abandoned()
            if conn.in_transaction:
                conn.execute("COMMIT")
        except BaseException:
            with contextlib.suppress(sqlite3.Error):
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            raise
        # Advance SQLite's WAL read mark (aReadMark) as part of the write so subsequent
        # read-only GETs find the latest frame already marked and modify zero bytes in -shm.
        with contextlib.suppress(sqlite3.Error):
            conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
        return result

    def _maybe_fallback_checkpoint(
        self,
        home: Path,
        relative_path: str,
        *,
        value_max_bytes: int,
        cache_kib: int,
        lock_name: str,
    ) -> None:
        wal_path = sqlite_access.sidecar(home / relative_path, "-wal")
        try:
            wal_size = os.stat(wal_path, follow_symlinks=False).st_size
        except OSError:
            return
        if wal_size < WAL_FALLBACK_CHECKPOINT_BYTES:
            return
        with contextlib.suppress(DirLockTimeoutError, PrivateStorageError, OSError, sqlite3.Error):
            self.passive_checkpoint(
                home,
                relative_path,
                value_max_bytes=value_max_bytes,
                cache_kib=cache_kib,
                lock_name=lock_name,
            )


LOCAL_SQLITE_POOL: Final = LocalSqlitePool()

register_scope_close_callback(LOCAL_SQLITE_POOL._on_scope_close)  # pyright: ignore[reportPrivateUsage]
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=LOCAL_SQLITE_POOL._after_fork_in_child)  # pyright: ignore[reportPrivateUsage]


__all__ = [
    "AUTOCHECKPOINT_MIN_LIBRARY",
    "BUSY_TIMEOUT_MS",
    "DEFAULT_CACHE_KIB",
    "DEFAULT_READ_OPCODES",
    "DIR_LOCK_HEARTBEAT_S",
    "DIR_LOCK_ORPHAN_GRACE_S",
    "DIR_LOCK_STALE_S",
    "DIR_LOCK_TIMEOUT_S",
    "LOCAL_SQLITE_POOL",
    "MAINTENANCE_LOCK_NAME",
    "SLOT_WAIT_S",
    "UNOWNED_LOG_IN_PLACE_MIN_LIBRARY",
    "WAL_AUTOCHECKPOINT_PAGES",
    "WAL_FALLBACK_CHECKPOINT_BYTES",
    "WRITE_RETRY_BUDGET_S",
    "WRITE_RETRY_MAX_S",
    "WRITE_RETRY_MIN_S",
    "CopyTargetError",
    "CopyTooLargeError",
    "DirLock",
    "DirLockTimeoutError",
    "EmptyDatabaseError",
    "LocalSqlitePool",
    "NameTakenError",
    "NestedUseError",
    "NotSqliteDatabaseError",
    "OversizedUnrecoveredWalError",
    "PoolCloseTimeoutError",
    "ReadRaceError",
    "ReadTurnError",
    "UnownedLogError",
    "WriteTurnError",
    "is_busy_error",
    "run_retried_read",
]
