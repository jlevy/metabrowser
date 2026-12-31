"""Fast, read-only OS filesystem and mount-locality classification for SQLite WAL safety.

SQLite write-ahead logging (WAL) coordinates concurrent readers and writers through
shared memory (``mmap(MAP_SHARED)`` on ``-shm``) and POSIX ``fcntl`` byte-range locks.
Network filesystems (NFS, SMB/CIFS, AFP, WebDAV, 9p) and unverified FUSE mounts do not
guarantee coherent shared memory or lock semantics across hosts or client restarts.

This module provides pure-stdlib, read-only (< 1 ms) mount-locality inspection:

- **macOS:** ``statfs(2)`` via ``ctypes`` (selecting ``statfs$INODE64`` on Intel and
  ``statfs`` on Apple Silicon for ``__DARWIN_STRUCT_STATFS64``), inspecting
  ``f_flags & MNT_LOCAL`` and ``f_fstypename``.
- **Linux:** ``/proc/self/mountinfo`` parsed after ``os.path.realpath()``, unescaping
  octal sequences (``\\040``, ``\\011``, ``\\012``, ``\\134``), matching on
  path-component boundaries, and selecting the last longest match (``>=``) so
  over-mounts shadow underlying roots.

It also implements central default-cache auto-relocation when ``METABROWSER_CACHE_DIR``
is unset and the default cache directory sits on a non-local or unverified FUSE mount,
verifying owner-only (``0700``, ``O_NOFOLLOW``, ``st_uid == os.getuid()``, local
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
    "(for example, `export METABROWSER_CACHE_DIR=/tmp/metabrowser-cache-$USER` or "
    "`$XDG_RUNTIME_DIR/metabrowser-cache`), set XDG_CACHE_HOME to a local filesystem "
    "path, or run Metabrowser in an environment with local disk storage for the cache "
    "directory."
)

RELOCATED_CACHE_REMEDY: Final = (
    f"{SQLITE_WAL_LOCALITY_WHY} "
    "To configure a persistent local cache path explicitly, set METABROWSER_CACHE_DIR "
    "(for example, `export METABROWSER_CACHE_DIR=/tmp/metabrowser-cache-$USER` or "
    "`$XDG_RUNTIME_DIR/metabrowser-cache`), set XDG_CACHE_HOME to a local filesystem "
    "path, or run Metabrowser in an environment with local disk storage for the cache "
    "directory."
)

# ── Filesystem type tables ──────────────────────────────────────────────────────

DARWIN_MNT_LOCAL: Final = 0x00001000
_DARWIN_LIBSYSTEM: Final = "/usr/lib/libSystem.B.dylib"
_DARWIN_MFSTYPENAMELEN: Final = 16
_DARWIN_MAXPATHLEN: Final = 1024

DARWIN_LOCAL_SQLITE_SAFE_TYPES: Final[frozenset[str]] = frozenset(
    {"apfs", "hfs", "ufs", "tmpfs", "devfs"}
)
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


# ── Nearest existing ancestor (completely read-only) ────────────────────────────


def _nearest_existing_ancestor(resolved_path: Path) -> Path:
    """Walk up from *resolved_path* to the nearest existing directory without writing anything."""
    current = resolved_path
    while not os.path.exists(current) and current != current.parent:
        current = current.parent
    return current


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


def unescape_mountinfo_field(raw: str) -> str:
    """Decode Linux ``show_mountinfo`` octal escapes (``\\040``, ``\\011``, ``\\012``, ``\\134``) in one pass."""
    return _MOUNTINFO_OCTAL_RE.sub(lambda match: chr(int(match.group(1), 8)), raw)


def parse_linux_mountinfo(text: str) -> list[tuple[str, str]]:
    """Parse ``/proc/self/mountinfo`` text into ``(mount_point, fs_type)`` pairs in table order."""
    entries: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line:
            continue
        parts = line.split(" ")
        if len(parts) < 9:
            continue
        try:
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
        entries.append((normalized_mount, fs_type))
    return entries


def _mount_prefix_matches(target: str, mount_point: str) -> bool:
    """Whether *target* falls inside *mount_point* on a path-component boundary."""
    if mount_point == "/":
        return target.startswith("/")
    return target == mount_point or target.startswith(mount_point + "/")


def match_linux_mount(target_path: str, mountinfo_text: str) -> tuple[str, str] | None:
    """Select the last longest matching ``(mount_point, fs_type)`` for *target_path*.

    Uses ``len(mount) >= len(best)`` so later over-mounts at the same path shadow
    underlying roots (for example, an NFS mount or container overlay over ``/``).
    """
    if not target_path.startswith("/"):
        return None
    normalized_target = "/" if target_path == "/" else target_path.rstrip("/")
    if not normalized_target:
        normalized_target = "/"
    best_mount: str | None = None
    best_fs: str | None = None
    for mount_point, fs_type in parse_linux_mountinfo(mountinfo_text):
        if _mount_prefix_matches(normalized_target, mount_point) and (
            best_mount is None or len(mount_point) >= len(best_mount)
        ):
            best_mount = mount_point
            best_fs = fs_type
    if best_mount is None or best_fs is None:
        return None
    return best_mount, best_fs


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
    if normalized == "fuse" or normalized == "fuseblk" or normalized.startswith("fuse."):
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
    resolved_path = Path(os.path.realpath(path))
    probe_path = _nearest_existing_ancestor(resolved_path)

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
        matched = match_linux_mount(str(resolved_path), mountinfo)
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


def _relocation_candidates(environ: Mapping[str, str]) -> list[Path]:
    """Ordered local fallback candidates when default ``~/.cache/metabrowser`` is non-local."""
    candidates: list[Path] = []
    xdg_runtime = environ.get("XDG_RUNTIME_DIR", "")
    if xdg_runtime:
        runtime_path = Path(xdg_runtime)
        if runtime_path.is_absolute() and ".." not in runtime_path.parts:
            candidates.append(runtime_path / "metabrowser-cache")
    if hasattr(os, "getuid"):
        candidates.append(Path("/tmp") / f"metabrowser-cache-{os.getuid()}")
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
        return None
    try:
        config_dir = configuration_directory(environ)
    except (StorageDirectoryError, RuntimeError):
        config_dir = None
    if config_dir is not None and storage_paths_overlap(candidate.resolve(), config_dir.resolve()):
        return None

    if not hasattr(os, "getuid"):
        return None
    expected_uid = os.getuid()

    try:
        validate_private_home(candidate)
    except FileNotFoundError:
        # validate_private_home already verified every ancestor above candidate.
        parent = candidate.parent
        if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
            return None
        return report
    except (PrivateStorageError, OSError):
        return None

    # Candidate exists: confirm O_NOFOLLOW directory, exact 0700 mode, matching UID, writable.
    try:
        fd = os.open(
            candidate,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
        )
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            return None
        if info.st_uid != expected_uid:
            return None
        if stat.S_IMODE(info.st_mode) != PRIVATE_DIRECTORY_MODE:
            return None
    finally:
        os.close(fd)
    try:
        if not private_directory_is_writable(candidate, ""):
            return None
    except (PrivateStorageError, OSError):
        return None
    return report


def _log_relocation_once(
    original: CacheFilesystemReport,
    relocated: CacheFilesystemReport,
) -> None:
    key = (original.path, relocated.path)
    with _RELOCATION_WARN_LOCK:
        if key in _LOGGED_RELOCATIONS:
            return
        _LOGGED_RELOCATIONS.add(key)
    fs_label = original.fs_type or original.classification
    log.warning(
        "Default cache directory %s is on %s (%s), which is not safe for SQLite WAL; "
        "relocating cache to local %s directory %s. %s",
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
    """Inspect *configured_path* and auto-relocate non-local default caches when safe."""
    variables = os.environ if environ is None else environ
    explicit = METABROWSER_CACHE_DIR_ENV in variables
    configured = inspect_cache_filesystem(configured_path)
    if configured.sqlite_wal_safe or explicit:
        return ResolvedCacheFilesystem(configured=configured, active=configured, explicit=explicit)
    if configured.classification not in ("network_or_remote", "unverified_fuse"):
        return ResolvedCacheFilesystem(configured=configured, active=configured, explicit=explicit)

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
                f"default cache on {orig_fs} auto-relocated to local "
                f"{cand_report.fs_type or 'disk'} storage"
            ),
            remedy=RELOCATED_CACHE_REMEDY,
            relocated_from=configured_path,
        )
        if emit_warning:
            _log_relocation_once(configured, active)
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
    remedy = report.remedy or CACHE_FILESYSTEM_REMEDY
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
