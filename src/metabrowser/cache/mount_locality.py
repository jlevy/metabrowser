"""Fast, read-only OS filesystem and mount-locality classification for SQLite WAL safety.

SQLite write-ahead logging (WAL) coordinates concurrent readers and writers through
shared memory (``mmap(MAP_SHARED)`` on ``-shm``) and POSIX ``fcntl`` byte-range locks.
Network filesystems (NFS, SMB/CIFS, AFP, WebDAV, 9p) and unverified FUSE mounts do not
guarantee coherent shared memory or lock semantics across hosts or client restarts.

This module provides pure-stdlib, read-only (< 1 ms) mount-locality inspection:

- **macOS:** ``statfs(2)`` via ``ctypes`` (selecting ``statfs$INODE64`` on Intel and
  ``statfs`` on Apple Silicon for ``__DARWIN_STRUCT_STATFS64``), inspecting
  ``f_flags & MNT_LOCAL`` and ``f_fstypename``.
- **Linux:** ``/proc/self/mountinfo`` parsed after fail-closed component-by-component
  symlink resolution, splitting strictly on literal ``\\n``, unescaping octal sequences
  (``\\040``, ``\\011``, ``\\012``, ``\\134``), walking the mount hierarchy
  (``mount_id`` / ``parent_id``) on path-component boundaries so parent over-mounts
  shadow hidden submounts, and cross-checking ``st_dev`` (``major:minor``).

It also implements central default-cache auto-relocation when ``METABROWSER_CACHE_DIR``
is unset and the configured cache directory sits on a detected non-WAL-safe mount,
verifying owner-only (``0700``, ``O_NOFOLLOW``, ``st_uid == os.geteuid()``, local
``sqlite_wal_safe``) relocation candidates without creating directories during read-only
diagnostics.
"""

from __future__ import annotations

import ctypes
import functools
import logging
import os
import re
import stat
import sys
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from metabrowser.home import (
    METABROWSER_CACHE_DIR_ENV,
    PRIVATE_DIRECTORY_MODE,
    PrivateStorageError,
    PrivateStorageLocation,
    PrivateStorageViolation,
    StorageDirectoryError,
    _storage_directory,
    configuration_directory,
    private_directory_is_writable,
    state_directory,
    storage_paths_overlap,
    validate_private_home,
)

log = logging.getLogger(__name__)

type FilesystemClassification = Literal[
    "local_sqlite_safe",
    "network_or_remote",
    "unverified_fuse",
    "unknown",
]

# ── Actionable reconfiguration messages (path-free for safe error propagation) ──

SQLITE_WAL_LOCALITY_WHY: Final = (
    "SQLite WAL requires coherent local -shm shared memory and POSIX byte-range "
    "locking, which network and unverified FUSE filesystems do not guarantee."
)

CACHE_FILESYSTEM_REMEDY: Final = (
    f"{SQLITE_WAL_LOCALITY_WHY} "
    "Set METABROWSER_CACHE_DIR to a local filesystem directory "
    "(for example, `export METABROWSER_CACHE_DIR=/tmp/metabrowser-cache-$(id -u)` or "
    "`$XDG_RUNTIME_DIR/metabrowser-cache`), set XDG_CACHE_HOME to a local filesystem "
    "path, or run Metabrowser in an environment with local disk storage for the cache "
    "directory."
)

RELOCATED_CACHE_REMEDY: Final = (
    f"{SQLITE_WAL_LOCALITY_WHY} "
    "To configure a persistent local cache path explicitly, set METABROWSER_CACHE_DIR "
    "(for example, `export METABROWSER_CACHE_DIR=/tmp/metabrowser-cache-$(id -u)` or "
    "`$XDG_RUNTIME_DIR/metabrowser-cache`), set XDG_CACHE_HOME to a local filesystem "
    "path, or run Metabrowser in an environment with local disk storage for the cache "
    "directory."
)

# ── Filesystem type tables ──────────────────────────────────────────────────────

DARWIN_MNT_LOCAL: Final = 0x00001000
_DARWIN_LIBSYSTEM: Final = "/usr/lib/libSystem.B.dylib"
_DARWIN_MFSTYPENAMELEN: Final = 16
_DARWIN_MAXPATHLEN: Final = 1024
_MAX_SYMLINK_HOPS: Final = 40

DARWIN_LOCAL_SQLITE_SAFE_TYPES: Final[frozenset[str]] = frozenset({"apfs", "hfs", "ufs", "tmpfs"})
DARWIN_NETWORK_FS_TYPES: Final[frozenset[str]] = frozenset(
    {"nfs", "nfs4", "smbfs", "afpfs", "webdav", "cifs", "9p", "autofs"}
)
DARWIN_FUSE_FS_TYPES: Final[frozenset[str]] = frozenset({"osxfuse", "macfuse", "fusefs"})

LINUX_LOCAL_SQLITE_SAFE_TYPES: Final[frozenset[str]] = frozenset(
    {
        "ext2",
        "ext3",
        "ext4",
        "xfs",
        "btrfs",
        "zfs",
        "tmpfs",
        "f2fs",
        "bcachefs",
        "overlay",
    }
)
LINUX_NETWORK_FS_TYPES: Final[frozenset[str]] = frozenset(
    {
        "nfs",
        "nfs4",
        "cifs",
        "smb3",
        "smbfs",
        "9p",
        "autofs",
        "afs",
        "ceph",
        "glusterfs",
        "lustre",
        "gpfs",
        "ncpfs",
        "ocfs2",
        "gfs2",
        "vboxsf",
        "vmhgfs",
        "prl_fs",
        "virtiofs",
        "davfs",
        "fuse.sshfs",
        "fuse.gcsfuse",
        "fuse.s3fs",
        "fuse.rclone",
        "fuse.davfs2",
        "fuse.glusterfs",
        "fuse.ceph",
        "fuse.gvfsd-fuse",
        "fuse.curlftpfs",
        "fuse.cvmfs",
        "fuse.juicefs",
    }
)

_PROC_MOUNTINFO: Final = Path("/proc/self/mountinfo")
_MOUNTINFO_OCTAL_RE: Final = re.compile(r"\\([0-7]{3})")
_LINUX_ANON_DEV_FS_TYPES: Final[frozenset[str]] = frozenset({"btrfs", "overlay"})

# Emit at most one relocation warning per (original_path, active_path) per process.
_RELOCATION_WARN_LOCK = threading.Lock()
_LOGGED_RELOCATIONS: set[tuple[Path, Path]] = set()


def clear_relocation_warnings() -> None:
    """Reset the per-process relocation warning deduplication set (intended for tests)."""
    with _RELOCATION_WARN_LOCK:
        _LOGGED_RELOCATIONS.clear()


@dataclass(frozen=True, slots=True)
class CacheFilesystemReport:
    """Read-only filesystem locality verdict for one cache directory path."""

    path: Path
    resolved_path: Path
    mount_point: str | None
    fs_type: str | None
    sqlite_wal_safe: bool
    classification: FilesystemClassification
    reason: str
    remedy: str | None
    relocated_from: Path | None = None

    def to_json(self) -> dict[str, object]:
        """Structured dict representation for CLI ``--json`` / ``--yaml`` output."""
        return {
            "path": str(self.path),
            "resolved_path": str(self.resolved_path),
            "mount_point": self.mount_point,
            "fs_type": self.fs_type,
            "sqlite_wal_safe": self.sqlite_wal_safe,
            "classification": self.classification,
            "reason": self.reason,
            "remedy": self.remedy,
            "relocated_from": str(self.relocated_from) if self.relocated_from is not None else None,
        }


@dataclass(frozen=True, slots=True)
class ResolvedCacheFilesystem:
    """Both the configured cache path's verdict and the active (possibly relocated) verdict."""

    configured: CacheFilesystemReport
    active: CacheFilesystemReport
    explicit: bool

    @property
    def relocated(self) -> bool:
        return self.active.relocated_from is not None


# ── Fail-closed path resolution & nearest existing ancestor (read-only) ─────────


class _PathInspectionError(Exception):
    """Raised when a path cannot be resolved safely (caller must fail closed)."""


def _resolve_for_mount_inspection(path: Path) -> tuple[Path, Path]:
    """Resolve *path* component-by-component without writing, failing closed on non-ENOENT errors.

    Returns ``(resolved_path, nearest_existing_ancestor)``. Only ``ENOENT`` stops symlink
    traversal and leaves remaining components lexical; ``EACCES``, ``ESTALE``, ``EIO``,
    ``ELOOP``, ``ENOTDIR``, ``ENAMETOOLONG``, and symlink loops raise
    :class:`_PathInspectionError` so mount locality never fails open by climbing to ``/``.
    """
    try:
        absolute = path if path.is_absolute() else Path(os.getcwd()) / path
    except OSError as exc:
        log.debug("Could not resolve working directory for %s: %s", path, exc)
        raise _PathInspectionError("could not resolve working directory for cache path") from exc

    parts = list(absolute.parts)
    if not parts:
        raise _PathInspectionError("cache path is empty")

    current = Path(parts[0])
    try:
        os.lstat(current)
    except OSError as exc:
        log.debug("Could not inspect filesystem root for %s: %s", path, exc)
        raise _PathInspectionError("could not inspect filesystem root") from exc

    pending = list(reversed(parts[1:]))
    hops = 0
    missing_tail: list[str] = []

    while pending:
        component = pending.pop()
        if not component or component == ".":
            continue
        if component == "..":
            if missing_tail:
                raise _PathInspectionError(
                    "cache path traverses '..' through a non-existent directory"
                )
            current = current.parent
            continue
        if missing_tail:
            missing_tail.append(component)
            continue

        candidate = current / component
        try:
            st = os.lstat(candidate)
        except FileNotFoundError:
            missing_tail.append(component)
            continue
        except OSError as exc:
            log.debug("Could not inspect cache path component %s: %s", candidate, exc)
            raise _PathInspectionError("could not inspect cache path component") from exc

        if stat.S_ISLNK(st.st_mode):
            hops += 1
            if hops > _MAX_SYMLINK_HOPS:
                raise _PathInspectionError(
                    "cache path contains a symbolic link loop or too many symbolic links"
                )
            try:
                target_raw = os.readlink(candidate)
            except OSError as exc:
                log.debug("Could not read symbolic link %s: %s", candidate, exc)
                raise _PathInspectionError("could not read symbolic link on cache path") from exc
            target = Path(target_raw)
            if target.is_absolute():
                current = Path(target.anchor)
                pending.extend(reversed(target.parts[1:]))
            else:
                pending.extend(reversed(target.parts))
            continue

        if pending and not stat.S_ISDIR(st.st_mode):
            raise _PathInspectionError("a non-directory component lies along the cache path")
        current = candidate

    try:
        os.stat(current)
    except OSError as exc:
        log.debug("Could not stat cache filesystem ancestor %s: %s", current, exc)
        raise _PathInspectionError("could not stat cache filesystem ancestor") from exc

    resolved = current
    for tail in missing_tail:
        resolved = resolved / tail
    return resolved, current


# ── macOS statfs(2) ─────────────────────────────────────────────────────────────


class _DarwinStatfs64(ctypes.Structure):
    """macOS ``__DARWIN_STRUCT_STATFS64`` from ``<sys/mount.h>`` (2168 bytes)."""

    _fields_ = (
        ("f_bsize", ctypes.c_uint32),
        ("f_iosize", ctypes.c_int32),
        ("f_blocks", ctypes.c_uint64),
        ("f_bfree", ctypes.c_uint64),
        ("f_bavail", ctypes.c_uint64),
        ("f_files", ctypes.c_uint64),
        ("f_ffree", ctypes.c_uint64),
        ("f_fsid", ctypes.c_int32 * 2),
        ("f_owner", ctypes.c_uint32),
        ("f_type", ctypes.c_uint32),
        ("f_flags", ctypes.c_uint32),
        ("f_fssubtype", ctypes.c_uint32),
        ("f_fstypename", ctypes.c_char * _DARWIN_MFSTYPENAMELEN),
        ("f_mntonname", ctypes.c_char * _DARWIN_MAXPATHLEN),
        ("f_mntfromname", ctypes.c_char * _DARWIN_MAXPATHLEN),
        ("f_flags_ext", ctypes.c_uint32),
        ("f_reserved", ctypes.c_uint32 * 7),
    )


@functools.cache
def _darwin_statfs_func() -> Callable[..., int] | None:
    """Resolve the 64-bit ``statfs`` symbol on macOS (``statfs$INODE64`` on Intel, ``statfs`` on arm64)."""
    if sys.platform != "darwin":
        return None
    try:
        libc = ctypes.CDLL(_DARWIN_LIBSYSTEM, use_errno=True)
        fn = getattr(libc, "statfs$INODE64", None) or getattr(libc, "statfs", None)
        if fn is None:
            return None
        fn.argtypes = (ctypes.c_char_p, ctypes.POINTER(_DarwinStatfs64))
        fn.restype = ctypes.c_int
        return fn
    except (OSError, AttributeError):
        return None


def _query_darwin_statfs(probe_path: Path) -> tuple[str, str, int] | None:
    """Run ``statfs(2)`` on *probe_path*; return ``(fs_type, mount_point, f_flags)`` or ``None``."""
    fn = _darwin_statfs_func()
    if fn is None:
        return None
    buf = _DarwinStatfs64()
    ctypes.set_errno(0)
    if fn(os.fsencode(probe_path), ctypes.byref(buf)) != 0:
        return None
    fs_type = buf.f_fstypename.decode("utf-8", errors="replace").rstrip("\x00")
    mount_point = os.fsdecode(buf.f_mntonname.rstrip(b"\x00"))
    return fs_type, mount_point, int(buf.f_flags)


def classify_darwin_statfs(
    path: Path,
    resolved_path: Path,
    *,
    fs_type: str,
    mount_point: str,
    f_flags: int,
) -> CacheFilesystemReport:
    """Classify one macOS ``statfs(2)`` result into a :class:`CacheFilesystemReport`."""
    normalized = fs_type.strip().lower()
    is_local_flag = bool(f_flags & DARWIN_MNT_LOCAL)

    if normalized in DARWIN_FUSE_FS_TYPES or normalized.startswith("fuse"):
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point or None,
            fs_type=fs_type or None,
            sqlite_wal_safe=False,
            classification="unverified_fuse",
            reason=f"filesystem type {fs_type!r} is an unverified FUSE mount",
            remedy=CACHE_FILESYSTEM_REMEDY,
        )
    if normalized in DARWIN_NETWORK_FS_TYPES or not is_local_flag:
        why = (
            f"filesystem type {fs_type!r} is a network or remote mount"
            if normalized in DARWIN_NETWORK_FS_TYPES
            else f"mount does not report MNT_LOCAL (filesystem type {fs_type!r})"
        )
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point or None,
            fs_type=fs_type or None,
            sqlite_wal_safe=False,
            classification="network_or_remote",
            reason=why,
            remedy=CACHE_FILESYSTEM_REMEDY,
        )
    if normalized in DARWIN_LOCAL_SQLITE_SAFE_TYPES:
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point or None,
            fs_type=fs_type or None,
            sqlite_wal_safe=True,
            classification="local_sqlite_safe",
            reason=f"local {fs_type} mount supports SQLite WAL",
            remedy=None,
        )
    return CacheFilesystemReport(
        path=path,
        resolved_path=resolved_path,
        mount_point=mount_point or None,
        fs_type=fs_type or None,
        sqlite_wal_safe=False,
        classification="unknown",
        reason=f"filesystem type {fs_type!r} is not in the verified local SQLite WAL allowlist",
        remedy=CACHE_FILESYSTEM_REMEDY,
    )


# ── Linux /proc/self/mountinfo ──────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _LinuxMountEntry:
    mount_id: int
    parent_id: int
    dev_major_minor: tuple[int, int] | None
    mount_point: str
    fs_type: str
    order: int


def unescape_mountinfo_field(raw: str) -> str:
    """Decode Linux ``show_mountinfo`` octal escapes (``\\040``, ``\\011``, ``\\012``, ``\\134``) in one pass."""
    return _MOUNTINFO_OCTAL_RE.sub(lambda match: chr(int(match.group(1), 8)), raw)


def _parse_dev_major_minor(raw: str) -> tuple[int, int] | None:
    major_s, sep, minor_s = raw.partition(":")
    if not sep:
        return None
    try:
        return int(major_s), int(minor_s)
    except ValueError:
        return None


def _parse_linux_mountinfo_entries(text: str) -> list[_LinuxMountEntry]:
    """Parse ``/proc/self/mountinfo`` strictly on literal ``\\n`` records."""
    entries: list[_LinuxMountEntry] = []
    # Linux show_mountinfo escapes only space, tab, \n, and \; paths/options containing
    # \r or Unicode line separators appear verbatim on a single \n-terminated record.
    for order, line in enumerate(text.split("\n")):
        if not line:
            continue
        parts = line.split(" ")
        if len(parts) < 9:
            continue
        try:
            mount_id = int(parts[0])
            parent_id = int(parts[1])
            sep = parts.index("-", 6)
        except ValueError:
            continue
        if sep + 1 >= len(parts):
            continue
        mount_point = unescape_mountinfo_field(parts[4])
        fs_type = unescape_mountinfo_field(parts[sep + 1])
        if not mount_point:
            continue
        normalized_mount = "/" if mount_point == "/" else mount_point.rstrip("/")
        if not normalized_mount:
            normalized_mount = "/"
        entries.append(
            _LinuxMountEntry(
                mount_id=mount_id,
                parent_id=parent_id,
                dev_major_minor=_parse_dev_major_minor(parts[2]),
                mount_point=normalized_mount,
                fs_type=fs_type,
                order=order,
            )
        )
    return entries


def parse_linux_mountinfo(text: str) -> list[tuple[str, str]]:
    """Parse ``/proc/self/mountinfo`` text into ``(mount_point, fs_type)`` pairs in table order."""
    return [(entry.mount_point, entry.fs_type) for entry in _parse_linux_mountinfo_entries(text)]


def _mount_prefix_matches(target: str, mount_point: str) -> bool:
    """Whether *target* falls inside *mount_point* on a path-component boundary."""
    if mount_point == "/":
        return target.startswith("/")
    return target == mount_point or target.startswith(mount_point + "/")


def _walk_linux_mount_tree(
    normalized_target: str, entries: list[_LinuxMountEntry]
) -> _LinuxMountEntry | None:
    """Walk the ``/proc/self/mountinfo`` ``mount_id``/``parent_id`` tree like the Linux VFS.

    From the active root mount, advances through same-path over-mounts first, then steps
    into the *shortest* matching child mount (the first mount point crossed when walking
    *normalized_target* component by component). Deeper submounts attached to a shadowed
    parent mount are therefore never selected over an ancestor over-mount.
    """
    if not entries:
        return None
    by_id: dict[int, _LinuxMountEntry] = {entry.mount_id: entry for entry in entries}
    children: dict[int, list[_LinuxMountEntry]] = {}
    for entry in entries:
        children.setdefault(entry.parent_id, []).append(entry)

    # Identify top-level root mount(s) whose parent lies outside this namespace's table.
    top_roots = [e for e in entries if e.mount_point == "/" and e.parent_id not in by_id]
    current: _LinuxMountEntry | None
    if top_roots:
        current = max(top_roots, key=lambda e: e.order)
    else:
        top_matching = [
            e
            for e in entries
            if e.parent_id not in by_id and _mount_prefix_matches(normalized_target, e.mount_point)
        ]
        if not top_matching:
            return None
        current = min(top_matching, key=lambda e: (len(e.mount_point), -e.order))

    visited: set[int] = {current.mount_id}
    while True:
        # Advance through any over-mount(s) stacked directly at current.mount_point.
        while True:
            over_mounts = [
                child
                for child in children.get(current.mount_id, ())
                if child.mount_point == current.mount_point and child.mount_id not in visited
            ]
            if not over_mounts:
                break
            current = max(over_mounts, key=lambda e: e.order)
            visited.add(current.mount_id)

        # Transition into the first (shortest) strictly deeper child mount along the path.
        deeper = [
            child
            for child in children.get(current.mount_id, ())
            if child.mount_point != current.mount_point
            and child.mount_id not in visited
            and _mount_prefix_matches(normalized_target, child.mount_point)
        ]
        if not deeper:
            break
        current = min(deeper, key=lambda e: (len(e.mount_point), -e.order))
        visited.add(current.mount_id)

    return current


def match_linux_mount(
    target_path: str,
    mountinfo_text: str,
    *,
    probe_dev: tuple[int, int] | None = None,
) -> tuple[str, str] | None:
    """Select the active VFS ``(mount_point, fs_type)`` for *target_path*.

    Walks the ``mount_id``/``parent_id`` mount hierarchy so over-mounts on an ancestor
    shadow hidden child mounts beneath the previous mount, and cross-checks
    ``probe_dev`` (``(major, minor)`` from ``os.stat``) when provided.
    """
    if not target_path.startswith("/"):
        return None
    normalized_target = "/" if target_path == "/" else target_path.rstrip("/")
    if not normalized_target:
        normalized_target = "/"
    entries = _parse_linux_mountinfo_entries(mountinfo_text)
    if not entries:
        return None

    tree_match = _walk_linux_mount_tree(normalized_target, entries)

    if probe_dev is not None:
        if tree_match is not None and tree_match.dev_major_minor == probe_dev:
            return tree_match.mount_point, tree_match.fs_type
        dev_matches = [
            entry
            for entry in entries
            if entry.dev_major_minor == probe_dev
            and _mount_prefix_matches(normalized_target, entry.mount_point)
        ]
        if dev_matches:
            if tree_match is None or (
                tree_match.fs_type.strip().lower() not in _LINUX_ANON_DEV_FS_TYPES
            ):
                chosen = max(dev_matches, key=lambda e: (len(e.mount_point), e.order))
                return chosen.mount_point, chosen.fs_type
            # Even on btrfs/overlay (where st_dev can differ from mountinfo), fail closed
            # if a matching probe_dev mount is non-WAL-safe.
            unsafe_matches = [
                entry
                for entry in dev_matches
                if entry.fs_type.strip().lower() not in LINUX_LOCAL_SQLITE_SAFE_TYPES
            ]
            if unsafe_matches:
                chosen = max(unsafe_matches, key=lambda e: (len(e.mount_point), e.order))
                return chosen.mount_point, chosen.fs_type

    if tree_match is None:
        return None
    return tree_match.mount_point, tree_match.fs_type


def classify_linux_fs_type(
    path: Path,
    resolved_path: Path,
    *,
    mount_point: str,
    fs_type: str,
) -> CacheFilesystemReport:
    """Classify one Linux mountinfo ``(mount_point, fs_type)`` entry."""
    normalized = fs_type.strip().lower()
    if normalized in LINUX_LOCAL_SQLITE_SAFE_TYPES:
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point,
            fs_type=fs_type,
            sqlite_wal_safe=True,
            classification="local_sqlite_safe",
            reason=f"local {fs_type} mount supports SQLite WAL",
            remedy=None,
        )
    if normalized in LINUX_NETWORK_FS_TYPES:
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point,
            fs_type=fs_type,
            sqlite_wal_safe=False,
            classification="network_or_remote",
            reason=f"filesystem type {fs_type!r} is a network or remote mount",
            remedy=CACHE_FILESYSTEM_REMEDY,
        )
    if (
        normalized == "fuse"
        or normalized == "fuseblk"
        or normalized.startswith("fuse.")
        or normalized.startswith("fuseblk.")
    ):
        return CacheFilesystemReport(
            path=path,
            resolved_path=resolved_path,
            mount_point=mount_point,
            fs_type=fs_type,
            sqlite_wal_safe=False,
            classification="unverified_fuse",
            reason=f"filesystem type {fs_type!r} is an unverified FUSE mount",
            remedy=CACHE_FILESYSTEM_REMEDY,
        )
    return CacheFilesystemReport(
        path=path,
        resolved_path=resolved_path,
        mount_point=mount_point,
        fs_type=fs_type or None,
        sqlite_wal_safe=False,
        classification="unknown",
        reason=f"filesystem type {fs_type!r} is not in the verified local SQLite WAL allowlist",
        remedy=CACHE_FILESYSTEM_REMEDY,
    )


def _read_linux_mountinfo() -> str | None:
    try:
        return _PROC_MOUNTINFO.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return None


# ── Public inspection API ───────────────────────────────────────────────────────


def inspect_cache_filesystem(path: Path) -> CacheFilesystemReport:
    """Classify the backing filesystem of *path* without creating or modifying anything."""
    try:
        resolved_path, probe_path = _resolve_for_mount_inspection(path)
    except _PathInspectionError as exc:
        return CacheFilesystemReport(
            path=path,
            resolved_path=path,
            mount_point=None,
            fs_type=None,
            sqlite_wal_safe=False,
            classification="unknown",
            reason=str(exc),
            remedy=CACHE_FILESYSTEM_REMEDY,
        )

    if sys.platform == "darwin":
        queried = _query_darwin_statfs(probe_path)
        if queried is None:
            return CacheFilesystemReport(
                path=path,
                resolved_path=resolved_path,
                mount_point=None,
                fs_type=None,
                sqlite_wal_safe=False,
                classification="unknown",
                reason="could not query macOS statfs(2) for the cache directory",
                remedy=CACHE_FILESYSTEM_REMEDY,
            )
        fs_type, mount_point, f_flags = queried
        return classify_darwin_statfs(
            path,
            resolved_path,
            fs_type=fs_type,
            mount_point=mount_point,
            f_flags=f_flags,
        )

    if sys.platform.startswith("linux"):
        mountinfo = _read_linux_mountinfo()
        if mountinfo is None:
            return CacheFilesystemReport(
                path=path,
                resolved_path=resolved_path,
                mount_point=None,
                fs_type=None,
                sqlite_wal_safe=False,
                classification="unknown",
                reason="could not read /proc/self/mountinfo to verify mount locality",
                remedy=CACHE_FILESYSTEM_REMEDY,
            )
        probe_dev: tuple[int, int] | None = None
        try:
            probe_stat = os.stat(probe_path)
        except OSError as exc:
            log.debug("Could not stat cache filesystem ancestor %s: %s", probe_path, exc)
            return CacheFilesystemReport(
                path=path,
                resolved_path=resolved_path,
                mount_point=None,
                fs_type=None,
                sqlite_wal_safe=False,
                classification="unknown",
                reason="could not stat cache filesystem ancestor",
                remedy=CACHE_FILESYSTEM_REMEDY,
            )
        if hasattr(os, "major") and hasattr(os, "minor"):
            probe_dev = (os.major(probe_stat.st_dev), os.minor(probe_stat.st_dev))
        matched = match_linux_mount(str(resolved_path), mountinfo, probe_dev=probe_dev)
        if matched is None:
            return CacheFilesystemReport(
                path=path,
                resolved_path=resolved_path,
                mount_point=None,
                fs_type=None,
                sqlite_wal_safe=False,
                classification="unknown",
                reason="no matching mount entry found in /proc/self/mountinfo",
                remedy=CACHE_FILESYSTEM_REMEDY,
            )
        mount_point, fs_type = matched
        return classify_linux_fs_type(
            path,
            resolved_path,
            mount_point=mount_point,
            fs_type=fs_type,
        )

    return CacheFilesystemReport(
        path=path,
        resolved_path=resolved_path,
        mount_point=None,
        fs_type=None,
        sqlite_wal_safe=False,
        classification="unknown",
        reason=f"mount-locality inspection is not implemented for platform {sys.platform!r}",
        remedy=CACHE_FILESYSTEM_REMEDY,
    )


# ── Relocation candidate verification & default-cache auto-relocation ───────────


def _is_verified_private_parent(directory: Path, *, label: str) -> bool:
    """Verify *directory* (``$XDG_RUNTIME_DIR`` or ``$TMPDIR``) is an existing ``0700`` user dir."""
    if not directory.is_absolute() or ".." in directory.parts:
        log.debug("Rejected %s relocation parent: not a clean absolute path", label)
        return False
    if not hasattr(os, "geteuid"):
        return False
    expected_uid = os.geteuid()
    try:
        validate_private_home(directory)
    except (FileNotFoundError, PrivateStorageError, OSError) as exc:
        log.debug("Rejected %s relocation parent: %s", label, exc)
        return False
    try:
        fd = os.open(
            directory,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
        )
    except OSError as exc:
        log.debug("Rejected %s relocation parent: cannot open (%s)", label, exc)
        return False
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISDIR(info.st_mode)
            or info.st_uid != expected_uid
            or stat.S_IMODE(info.st_mode) != PRIVATE_DIRECTORY_MODE
        ):
            log.debug("Rejected %s relocation parent: not an owner-only 0700 directory", label)
            return False
    finally:
        os.close(fd)
    try:
        if not private_directory_is_writable(directory, ""):
            log.debug("Rejected %s relocation parent: directory is not writable", label)
            return False
    except (PrivateStorageError, OSError) as exc:
        log.debug("Rejected %s relocation parent: %s", label, exc)
        return False
    return True


def _relocation_candidates(environ: Mapping[str, str]) -> list[Path]:
    """Ordered local fallback candidates when a non-explicit cache sits on a non-local mount.

    Prefers verified user-private ``0700`` directories (``$XDG_RUNTIME_DIR``, then
    ``$TMPDIR`` such as macOS's ``/var/folders/.../T/``) before falling back to shared
    sticky ``/tmp/metabrowser-cache-<euid>``.
    """
    candidates: list[Path] = []
    seen: set[Path] = set()

    def _add(candidate: Path) -> None:
        if candidate not in seen:
            seen.add(candidate)
            candidates.append(candidate)

    for env_name in ("XDG_RUNTIME_DIR", "TMPDIR"):
        raw = environ.get(env_name, "")
        if not raw:
            continue
        parent = Path(raw)
        if _is_verified_private_parent(parent, label=env_name):
            _add(parent / "metabrowser-cache")

    if hasattr(os, "geteuid"):
        _add(Path("/tmp") / f"metabrowser-cache-{os.geteuid()}")
    return candidates


def verify_relocation_candidate(
    candidate: Path,
    *,
    environ: Mapping[str, str],
) -> CacheFilesystemReport | None:
    """Verify *candidate* is local SQLite-WAL-safe and owner-only (or creatable ``0700``).

    Completely read-only: never creates or repairs directories. Returns the candidate's
    :class:`CacheFilesystemReport` when safe, or ``None`` if rejected.
    """
    report = inspect_cache_filesystem(candidate)
    if not report.sqlite_wal_safe:
        log.debug(
            "Rejected relocation candidate %s: filesystem not SQLite-WAL-safe (%s)",
            candidate,
            report.classification,
        )
        return None

    for label, resolver in (
        ("configuration", configuration_directory),
        ("state", state_directory),
    ):
        try:
            other_dir = resolver(environ)
        except (StorageDirectoryError, RuntimeError):
            other_dir = None
        if other_dir is not None:
            try:
                overlaps = storage_paths_overlap(candidate.resolve(), other_dir.resolve())
            except (OSError, RuntimeError) as exc:
                log.debug(
                    "Rejected relocation candidate %s: failed to resolve overlap with %s (%s)",
                    candidate,
                    label,
                    exc,
                )
                return None
            if overlaps:
                log.debug(
                    "Rejected relocation candidate %s: overlaps %s directory",
                    candidate,
                    label,
                )
                return None

    if not hasattr(os, "geteuid"):
        return None
    expected_uid = os.geteuid()

    try:
        validate_private_home(candidate)
    except FileNotFoundError:
        # validate_private_home already verified every ancestor above candidate.
        parent = candidate.parent
        if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
            log.debug(
                "Rejected relocation candidate %s: parent directory is not writable",
                candidate,
            )
            return None
        return report
    except (PrivateStorageError, OSError) as exc:
        log.debug("Rejected relocation candidate %s: %s", candidate, exc)
        return None

    # Candidate exists: confirm O_NOFOLLOW directory, exact 0700 mode, matching UID, writable.
    try:
        fd = os.open(
            candidate,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
        )
    except OSError as exc:
        log.debug("Rejected relocation candidate %s: cannot open (%s)", candidate, exc)
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            log.debug("Rejected relocation candidate %s: not a directory", candidate)
            return None
        if info.st_uid != expected_uid:
            log.debug("Rejected relocation candidate %s: foreign owner", candidate)
            return None
        if stat.S_IMODE(info.st_mode) != PRIVATE_DIRECTORY_MODE:
            log.debug(
                "Rejected relocation candidate %s: mode %04o is not 0700",
                candidate,
                stat.S_IMODE(info.st_mode),
            )
            return None
    finally:
        os.close(fd)
    try:
        if not private_directory_is_writable(candidate, ""):
            log.debug("Rejected relocation candidate %s: not writable", candidate)
            return None
    except (PrivateStorageError, OSError) as exc:
        log.debug("Rejected relocation candidate %s: %s", candidate, exc)
        return None
    return report


def _log_relocation_once(
    original: CacheFilesystemReport,
    relocated: CacheFilesystemReport,
    *,
    origin_label: str,
) -> None:
    key = (original.path, relocated.path)
    with _RELOCATION_WARN_LOCK:
        if key in _LOGGED_RELOCATIONS:
            return
        _LOGGED_RELOCATIONS.add(key)
    fs_label = original.fs_type or original.classification
    heading = origin_label[:1].upper() + origin_label[1:]
    log.warning(
        "%s directory %s is on %s (%s), which is not safe for SQLite WAL; "
        "relocating cache to local %s directory %s. %s",
        heading,
        original.path,
        fs_label,
        original.mount_point or "non-local mount",
        relocated.fs_type or "local",
        relocated.path,
        RELOCATED_CACHE_REMEDY,
    )


def resolve_application_cache(
    configured_path: Path,
    *,
    environ: Mapping[str, str] | None = None,
    emit_warning: bool = True,
) -> ResolvedCacheFilesystem:
    """Inspect *configured_path* and auto-relocate non-explicit non-WAL-safe caches when safe."""
    variables = os.environ if environ is None else environ
    explicit = METABROWSER_CACHE_DIR_ENV in variables
    configured = inspect_cache_filesystem(configured_path)
    if configured.sqlite_wal_safe or explicit or configured.fs_type is None:
        return ResolvedCacheFilesystem(configured=configured, active=configured, explicit=explicit)

    origin_label = "XDG_CACHE_HOME cache" if "XDG_CACHE_HOME" in variables else "default cache"
    for candidate in _relocation_candidates(variables):
        cand_report = verify_relocation_candidate(candidate, environ=variables)
        if cand_report is None:
            continue
        orig_fs = configured.fs_type or configured.classification
        active = CacheFilesystemReport(
            path=candidate,
            resolved_path=cand_report.resolved_path,
            mount_point=cand_report.mount_point,
            fs_type=cand_report.fs_type,
            sqlite_wal_safe=True,
            classification=cand_report.classification,
            reason=(
                f"{origin_label} on {orig_fs} auto-relocated to local "
                f"{cand_report.fs_type or 'disk'} storage"
            ),
            remedy=RELOCATED_CACHE_REMEDY,
            relocated_from=configured_path,
        )
        if emit_warning:
            _log_relocation_once(configured, active, origin_label=origin_label)
        return ResolvedCacheFilesystem(configured=configured, active=active, explicit=False)

    return ResolvedCacheFilesystem(configured=configured, active=configured, explicit=False)


def resolve_cache_location(
    environ: Mapping[str, str] | None = None,
    *,
    emit_warning: bool = False,
) -> ResolvedCacheFilesystem:
    """Resolve and classify the active cache directory from *environ* without writing anything."""
    raw = _storage_directory("METABROWSER_CACHE_DIR", "XDG_CACHE_HOME", ".cache", environ)
    return resolve_application_cache(raw, environ=environ, emit_warning=emit_warning)


def resolve_cache_filesystem(
    environ: Mapping[str, str] | None = None,
    *,
    emit_warning: bool = False,
) -> CacheFilesystemReport:
    """Return the active :class:`CacheFilesystemReport` for *environ* (read-only)."""
    return resolve_cache_location(environ, emit_warning=emit_warning).active


def require_sqlite_wal_safe(home: Path) -> CacheFilesystemReport:
    """Verify *home* sits on a SQLite-WAL-safe local filesystem or raise :class:`PrivateStorageError`.

    The raised error's message is path-free (per :class:`PrivateStorageError`'s contract)
    and carries the full actionable reconfiguration remedy.
    """
    report = inspect_cache_filesystem(home)
    if report.sqlite_wal_safe:
        return report
    remedy = (report.remedy or CACHE_FILESYSTEM_REMEDY).rstrip(".")
    raise PrivateStorageError(
        PrivateStorageViolation.UNVERIFIABLE,
        PrivateStorageLocation.HOME,
        home,
        detail=f"{report.reason}. {remedy}",
    )


__all__ = [
    "CACHE_FILESYSTEM_REMEDY",
    "DARWIN_FUSE_FS_TYPES",
    "DARWIN_LOCAL_SQLITE_SAFE_TYPES",
    "DARWIN_MNT_LOCAL",
    "DARWIN_NETWORK_FS_TYPES",
    "LINUX_LOCAL_SQLITE_SAFE_TYPES",
    "LINUX_NETWORK_FS_TYPES",
    "RELOCATED_CACHE_REMEDY",
    "SQLITE_WAL_LOCALITY_WHY",
    "CacheFilesystemReport",
    "FilesystemClassification",
    "ResolvedCacheFilesystem",
    "classify_darwin_statfs",
    "classify_linux_fs_type",
    "clear_relocation_warnings",
    "inspect_cache_filesystem",
    "match_linux_mount",
    "parse_linux_mountinfo",
    "require_sqlite_wal_safe",
    "resolve_application_cache",
    "resolve_cache_filesystem",
    "resolve_cache_location",
    "unescape_mountinfo_field",
    "verify_relocation_candidate",
]
