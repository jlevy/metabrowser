"""Owner-only storage for Metabrowser cache and configuration directories.

Repository stores and provider records may contain private content. This module resolves
independent cache and configuration roots using application overrides and XDG defaults,
verifies owner-only access before reading or writing, creates the cache skeleton, and
publishes files atomically. The helpers also protect the separate configuration root.
Browsing an ordinary local path never initializes the cache. Its inventory reads only
its bounded operator setting, without creating or repairing configuration.
Serving one writes a single file below the configuration root: its entry in the recent
targets list (:mod:`metabrowser.recent_targets`).

Each rule answers a specific threat:

- **Nothing another principal can redirect.** Every directory the kernel traverses to
  reach the home must be owned by root or the current user and must not give anyone
  else write access, whether through its mode (unless the sticky bit is set) or, on
  macOS, through an ACL allow entry, because whoever can write to an ancestor can rename
  the home away and substitute their own. Read access above the home is harmless and
  accepted. A symbolic link above the home is followed only when root or the current
  user owns it — ``/home`` pointing into ``/var/home`` is layout, not an attack — and
  each directory it leads through is held to the same rule.
- **Nothing another principal can read.** The home is owned by the current user, has no
  group or other mode bits, and on macOS has no ACL allow entry for anyone else. An
  entry below it is private under the same test: no group or other permission bits and
  no allow entry for another principal. Any owner-only mode passes, so the ``0400``
  objects and owner-only directories that Git writes under umask ``077`` need no repair.
  A regular file has exactly one link, since a second link reaches the same content from
  outside.
- **No window and no side effect before verification.** The home is created by path
  under its verified parent, then set to ``0700`` and stripped of inherited ACL entries
  while it is still empty. Entries this module creates are exactly ``0700`` directories
  and ``0600`` files without ACL entries, whatever the umask and whatever a parent would
  have them inherit; they start with the restrictive mode, which a umask can only
  narrow, and are removed again if they are refused. Entries are reached by directory
  descriptor with ``O_NOFOLLOW`` and re-identified by device and inode after opening.
  That identity is only a hint, because an unlinked entry's inode number can be reused
  at once, as Linux file systems do; safety never rests on it alone, since owner, type,
  mode, link count, and ACL are all judged again on the opened descriptor. A file is
  opened with ``O_NONBLOCK`` and without ``O_TRUNC``, and all of that is judged before
  it is truncated or handed back.
- **Judged again on every call; only descriptors are reused.** Every call walks the
  ancestors by path and judges each one again. The home and the directories below it
  are kept open once verified, and a later call reuses such a descriptor only when a
  no-follow stat of the directory's name, taken on this call through its parent's
  descriptor (by path, for the home), shows the held device and inode, the name reaches
  it through the mount the descriptor was opened through, its owner is the current user
  who may read it, it has no group or other mode bits, and an ACL read through the held
  descriptor on this call has no entries at all. That is a state in which opening it
  again would succeed, reach the same directory through the same mount, and leave no
  policy refusing or changing it. Anything else, an error or a platform that cannot tell
  the mount included, opens and verifies it as if nothing were held. A held descriptor
  pins its inode and mount, so neither number can belong to anything else. A walk
  borrows one directory at a time, and a forked child closes everything its parent
  owned and refuses every handle taken before the fork. Files are always opened and
  judged afresh. :func:`private_directory` verifies a directory once for several files
  opened together, such as a database and its journal files; a change made while its
  block runs is noticed by the next call.
- **Repair only what is ours, and never mistake repair for revocation.** Repairing an
  entry the current user owns removes its group and other permission bits and clears a
  sharing ACL, with a logged warning; a caller that must change nothing, such as a route
  that only reports state, asks for ``shared="refuse"`` and is refused instead of
  repairing. Repair never adds owner permissions, so an existing
  entry whose own mode denies its owner the access requested is refused instead.
  Tightening affects later opens only: a descriptor or directory handle opened while the
  entry was shared stays usable. Directories and read-only opens are therefore repaired,
  but an in-place write to a file that was shared is refused. Record writes create a
  temporary file with ``O_CREAT | O_EXCL`` and rename it into place. A lock file that was
  ever shared is replaced the same way only after its old file's lock is acquired without
  blocking, and that lock is released after the rename; if it cannot be acquired the file
  is refused, because another holder may still have it locked and a replacement would let
  a second holder take the same lock. The home is never repaired, and nothing above it is
  modified.
- **Fail closed.** A platform without descriptor-relative, no-follow operations —
  Windows today — a file system that does not keep modes, and an ACL that cannot be read
  or interpreted are all refused as ``unverifiable``.

On Linux only mode bits are inspected, and that suffices for POSIX ACLs. Once an object
has an ACL, its group-class mode bits are the ACL mask, which bounds every named user
and group entry and the owning group, and its other-class bits are the ``other`` entry;
a mode without group or other bits clears both, so no entry grants access. A parent's
default ACL reaches a new entry through the create mode, and the exact mode set
afterwards clears the mask again. NFSv4 ACLs are not inspected.

Only a directory this module has just created is ever given owner access it lacks,
which a umask such as ``0777`` leaves it without. That never follows a link: macOS
changes the mode without following, Linux changes it through an ``O_PATH`` descriptor,
and a platform with neither refuses and removes the directory.

A refusal is a :class:`PrivateStorageError`. Its message names a logical location and a
remedy but never a path, because it may reach a job status or an API envelope and a
cache path can name a private repository; the path stays on the exception for local
logs and CLI rendering. Any other ``OSError`` leaves the public functions without file
names, chained to the original.
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import functools
import logging
import os
import re
import secrets
import stat
import struct
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal

from metabrowser.inventory_engine.contract import require_canonical_inventory_path

try:
    import fcntl
except ImportError:  # Windows: every public call below refuses as unverifiable first.
    fcntl = None

log = logging.getLogger(__name__)

PRIVATE_DIRECTORY_MODE: Final = 0o700
PRIVATE_FILE_MODE: Final = 0o600

METABROWSER_CACHE_DIR_ENV: Final = "METABROWSER_CACHE_DIR"
DEFAULT_CACHE_NAME: Final = ".cache/metabrowser"
CACHE_DIRECTORY: Final = "."
CACHEDIR_TAG_PATH: Final = "CACHEDIR.TAG"
# https://bford.info/cachedir/: backup and cleanup tools skip a directory holding a file
# with this name that begins with this signature.
CACHEDIR_TAG_SIGNATURE: Final = b"Signature: 8a477f597d28d172789f06886806bc55"
CACHEDIR_TAG_CONTENT: Final = (
    CACHEDIR_TAG_SIGNATURE + b"\n"
    b"# This file is a cache directory tag created by Metabrowser.\n"
    b"# For information about cache directory tags, see https://bford.info/cachedir/\n"
)
# The owner-only directories of the f03 layout, parents first. Lock files live under
# locks/ so no publication or sweep ever renames one.
F01_DIRECTORIES: Final = (
    "",
    "locks",
    "locks/sources",
    "locks/stores",
    "locks/staging",
    "locks/providers",
    "staging",
    "sources",
    "repos",
)

# Any permission granted to group or other.
_SHARED_ACCESS_BITS: Final = 0o077
# Above the home only write access matters: the home itself refuses traversal, but
# whoever can write to an ancestor can replace everything below it.
_SHARED_WRITE_BITS: Final = 0o022
_WRITE_ACCESS_FLAGS: Final = os.O_WRONLY | os.O_RDWR
_ROOT_UID: Final = 0
# The number of symbolic links Linux follows while resolving one path (MAXSYMLINKS).
_MAX_SYMLINK_HOPS: Final = 40
# How a no-follow, non-blocking open says the entry is not what was inspected: a final
# link is ELOOP on Linux and macOS and EMLINK on FreeBSD, O_DIRECTORY on a link or file
# is ENOTDIR, and a FIFO without a reader, a socket, or a device is ENXIO, ENODEV, or
# EOPNOTSUPP.
_UNOPENABLE_ERRNOS: Final = frozenset(
    {
        errno.ELOOP,
        errno.EMLINK,
        errno.ENOTDIR,
        errno.ENXIO,
        errno.ENODEV,
        errno.EOPNOTSUPP,
        errno.ENOTSUP,
    }
)

_OWNER_ONLY_CHECKS_SUPPORTED: Final = (
    os.name == "posix"
    and hasattr(os, "O_NOFOLLOW")
    and hasattr(os, "O_DIRECTORY")
    and hasattr(os, "O_NONBLOCK")
    and os.open in os.supports_dir_fd
    and os.mkdir in os.supports_dir_fd
    and os.stat in os.supports_dir_fd
    and os.stat in os.supports_follow_symlinks
    and os.chmod in os.supports_dir_fd
)
_LINK_SAFE_CHMOD: Final = os.chmod in os.supports_follow_symlinks
_O_PATH: Final[int | None] = getattr(os, "O_PATH", None)
_PROC_SELF_FD: Final = Path("/proc/self/fd")

# How many times a read opens a file that is republished, by rename, while it is opened.
# Measured 2026-11-17 on a 4-CPU Linux container with six busy loops beside it: a thread
# republished one record with write_private_file_atomic in a tight loop, far more often
# than any Metabrowser writer, while another read it. Of 100,000 reads, 351 needed two
# opens, 13 three, and 1 four; unloaded, 1 needed three. A writer that never stops is
# refused after this many.
MAX_READ_OPENS: Final = 4

# Atomic publication. A temporary file is `.<target>.<16 hex>.tmp` beside its target and
# holds an exclusive flock for its whole life, so a later writer of the same target can
# tell a crashed writer's leftover from a live one without guessing from its age. A file
# exists before it can be locked, so its writer creates and locks it while holding a
# shared flock on the directory, and a sweep judges other writers' temporaries only while
# holding that flock exclusively: one it can lock then was left by a writer that crashed.
_TEMPORARY_SUFFIX_RE: Final = r"\.[0-9a-f]{16}\.tmp"
_TEMPORARY_ATTEMPTS: Final = 4
# How flock says the file system cannot take a lock at all; cache/locks.py refuses such a
# home.
UNSUPPORTED_LOCK_ERRNOS: Final = frozenset(
    {errno.ENOLCK, errno.EOPNOTSUPP, errno.ENOTSUP, errno.EINVAL, errno.ENOSYS}
)
# How it says a directory cannot be locked, which a file system can refuse alone: Apple's
# published SMB client source locks only regular files and answers EISDIR (not measured
# here). A directory that cannot be locked cannot be locked exclusively by a sweep either,
# so there writers create their temporaries without the directory lock and sweeps skip.
_DIRECTORY_LOCK_UNSUPPORTED_ERRNOS: Final = UNSUPPORTED_LOCK_ERRNOS | {errno.EISDIR}
# How long a writer tries for the directory's shared lock while a sweep holds it
# exclusively, retrying without blocking at intervals that double from the first to the
# cap. Past the bound it goes ahead without the lock: the sweep holding it listed its
# candidates before the writer's file existed, and a later sweep can at worst cause the
# refusal this lock prevents, never an exposure. Measured 2026-11-17 on a 10-CPU Mac with
# 8 and then 16 processes writing one target, each leaving a crash leftover every fifth
# write, at load average 25 to 40: of 4,538 exclusive holds the median was 0.17 ms and
# the longest 38 ms, and of 25,600 writers' waits the longest was 69 ms. The first retry
# outlasts the median hold several times over, the cap keeps a waiter to 20 attempts a
# second, and the bound is 14 times the longest wait, so only a stopped or stalled holder
# reaches it.
_TEMPORARIES_LOCK_RETRY_FIRST_S: Final = 0.001
_TEMPORARIES_LOCK_RETRY_MAX_S: Final = 0.05
_TEMPORARIES_LOCK_WAIT_S: Final = 1.0
# No-replace renames: renameat2(RENAME_NOREPLACE) on Linux, renamex_np(RENAME_EXCL) on
# macOS. A file system that does not implement the flag answers with one of these, and
# publication then relies on its verify-absent check under the owning lock alone.
_AT_FDCWD: Final = -100
_RENAME_NOREPLACE: Final = 0x1
_RENAME_EXCL: Final = 0x4
_NO_REPLACE_UNSUPPORTED_ERRNOS: Final = frozenset(
    {errno.EINVAL, errno.ENOSYS, errno.ENOTSUP, errno.EOPNOTSUPP}
)

# macOS extended ACLs, read through libSystem. ``acl_copy_ext_native`` exports an ACL
# as a ``struct kauth_filesec`` from <sys/kauth.h>: a header of magic, owner and group
# GUIDs, entry count, and flags, followed by one ``struct kauth_ace`` per entry.
_EXTENDED_ACLS = sys.platform == "darwin"
_LIBSYSTEM: Final = "/usr/lib/libSystem.B.dylib"
_ACL_TYPE_EXTENDED: Final = 0x00000100
_KAUTH_FILESEC_MAGIC: Final = 0x012CC16D
_KAUTH_FILESEC_NOACL: Final = 0xFFFFFFFF
_FILESEC_HEADER: Final = struct.Struct("=I16s16sII")
_FILESEC_ACE: Final = struct.Struct("=16sII")
_ACL_KIND_MASK: Final = 0xF
_ACL_PERMIT: Final = 1
_ACL_DENY: Final = 2
_GUID_SIZE: Final = 16
_ID_TYPE_UID: Final = 0
_ACL_READ_CLASS_RIGHTS: Final = (
    (1 << 1)  # read data, list directory
    | (1 << 3)  # execute, search
    | (1 << 7)  # read attributes
    | (1 << 9)  # read extended attributes
    | (1 << 11)  # read security
    | (1 << 20)  # synchronize
    | (1 << 22)  # generic execute
    | (1 << 24)  # generic read
)
_ACL_WRITE_CLASS_RIGHTS: Final = (
    (1 << 2)  # write data, add file
    | (1 << 4)  # delete
    | (1 << 5)  # append data, add subdirectory
    | (1 << 6)  # delete child
    | (1 << 8)  # write attributes
    | (1 << 10)  # write extended attributes
    | (1 << 12)  # write security
    | (1 << 13)  # change owner
    | (1 << 21)  # generic all
    | (1 << 23)  # generic write
)
_ACL_KNOWN_RIGHTS: Final = _ACL_READ_CLASS_RIGHTS | _ACL_WRITE_CLASS_RIGHTS


class PrivateStorageLocation(StrEnum):
    """Where owner-only storage was refused, as a logical place rather than a path."""

    HOME_ANCESTOR = "home_ancestor"
    HOME = "home"
    ENTRY = "entry"


type EntryKind = Literal["file", "directory"]
type EntryPurpose = Literal["read", "write"]

type SharedEntryPolicy = Literal["repair", "keep", "refuse"]
"""What an open does with an existing entry other users can reach, target and parents.

- ``repair`` tightens the target and every parent directory on the way to it, which is
  what a caller about to use the entry wants.
- ``keep`` changes neither and refuses neither, for a caller that must observe the entry
  exactly as it is: the lock replacement, which locks the old file before replacing it
  and would otherwise make a shared lock file look private to every later open while its
  holder still has it, and the pre-read that decides whether this release may touch the
  home at all. Such a caller repairs through its later write, which uses ``repair``.
- ``refuse`` raises :class:`PrivateStorageError` for a shared target or a shared parent
  and changes neither, for a read that must not touch what the user owns and must not
  report what it could not verify. A request that reports state has no business
  chmod-ing a cache entry, and a repair would also hide from the next reader that the
  entry was shared.
"""


class PrivateStorageViolation(StrEnum):
    """Why a location cannot hold owner-only content."""

    SYMLINK = "symlink"
    FOREIGN_OWNER = "foreign_owner"
    PERMISSIVE = "permissive"
    HARD_LINK = "hard_link"
    NOT_DIRECTORY = "not_directory"
    NOT_REGULAR_FILE = "not_regular_file"
    UNVERIFIABLE = "unverifiable"


_UNSUPPORTED_PLATFORM: Final = (
    "this platform does not provide the ownership and no-follow checks owner-only storage "
    "relies on, and current-user-only ACL verification for Windows is not implemented "
    "yet. Remote repository and provider content cannot be stored on this platform"
)
_MODES_NOT_KEPT: Final = (
    "its file system did not keep owner-only permissions. Set the applicable override "
    "(METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a "
    "directory on a file system with Unix permissions"
)
_CHECK_DENIED: Final = (
    "permission was denied while checking it. Make sure it belongs to the current user, "
    "or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) "
    "to a private directory you own"
)
_CREATE_DENIED: Final = (
    "permission was denied while creating it. Make sure the current user can write to the "
    "directory that holds it, or set the applicable override (METABROWSER_CACHE_DIR or "
    "METABROWSER_CONFIG_DIR) to a private directory you own"
)
_CANNOT_RESTORE: Final = (
    "the umask left the new directory without owner access, and this platform cannot "
    "restore it without following a link. Run Metabrowser with a umask that keeps owner "
    "permissions, such as 077"
)
_OWNER_DENIED: Final = (
    "its own permissions deny the current user this access, and Metabrowser never widens "
    "the owner permissions of an existing entry. Replace it, or restore owner access with "
    "chmod u+rw (u+rwx for a directory)"
)
_CHANGED_DURING_CHECK: Final = (
    "it was replaced while it was being checked. Make sure nothing else is modifying the "
    "storage directory, then retry"
)
_TOO_MANY_LINKS: Final = (
    "too many symbolic links lead through it. Set the applicable override "
    "(METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to the real location "
    "of the storage directory"
)
_ACL_UNVERIFIABLE: Final = (
    "its access control list could not be read or interpreted. Remove the list with "
    "chmod -N, or set the applicable override (METABROWSER_CACHE_DIR or "
    "METABROWSER_CONFIG_DIR) to a directory on a local APFS volume"
)

_SUBJECTS: Final = {
    PrivateStorageLocation.HOME_ANCESTOR: (
        "A path component above the Metabrowser storage directory"
    ),
    PrivateStorageLocation.HOME: "The Metabrowser storage directory",
    PrivateStorageLocation.ENTRY: "An entry in the Metabrowser storage directory",
}
_MOVE_HOME: Final = (
    "or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) "
    "to a private directory you own"
)


def _describe(
    violation: PrivateStorageViolation,
    location: PrivateStorageLocation,
    mode: int | None,
    detail: str | None,
    through_acl: bool,
    kind: EntryKind | None = None,
    purpose: EntryPurpose = "write",
) -> str:
    """Return a path-free, actionable sentence for one refusal."""

    subject = _SUBJECTS[location]
    if through_acl:
        access = " through an access control list"
    else:
        access = "" if mode is None else f" (mode {mode:04o})"
    above = location is PrivateStorageLocation.HOME_ANCESTOR
    match violation:
        case PrivateStorageViolation.SYMLINK if above:
            return (
                f"{subject} is a symbolic link owned by another user, which could redirect "
                "private content. Set the applicable override (METABROWSER_CACHE_DIR or "
                "METABROWSER_CONFIG_DIR) to a path that does not pass through it."
            )
        case PrivateStorageViolation.SYMLINK if location is PrivateStorageLocation.HOME:
            return (
                f"{subject} is a symbolic link. Set the applicable override "
                f"(METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to the directory it "
                "points to instead."
            )
        case PrivateStorageViolation.SYMLINK:
            return (
                f"{subject} is a symbolic link, and Metabrowser never writes private content "
                f"through one. Move the link aside, {_MOVE_HOME}."
            )
        case PrivateStorageViolation.FOREIGN_OWNER if above:
            return (
                f"{subject} is owned by another user, who could replace the storage "
                f"directory. Set "
                "the applicable override (METABROWSER_CACHE_DIR or "
                "METABROWSER_CONFIG_DIR) to a path whose directories belong to you or "
                "to root."
            )
        case PrivateStorageViolation.FOREIGN_OWNER:
            return (
                f"{subject} is owned by another user, as happens after running Metabrowser "
                f"with sudo. Restore its ownership to the current user, {_MOVE_HOME}."
            )
        case PrivateStorageViolation.PERMISSIVE if above:
            return (
                f"{subject} gives other users write access{access}, so they could replace "
                "the storage directory. Remove that access, or set the applicable "
                "override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a path "
                "outside it."
            )
        case PrivateStorageViolation.PERMISSIVE if location is PrivateStorageLocation.HOME:
            remedy = "Remove those entries with chmod -N" if through_acl else "Run chmod 700 on it"
            return f"{subject} is accessible to other users{access}. {remedy}, {_MOVE_HOME}."
        case PrivateStorageViolation.PERMISSIVE if purpose == "read":
            # A read refuses because Metabrowser will not change the user's entries to
            # answer a request, so the remedy is the one that makes this entry private
            # again, and it differs for a directory and a file.
            remedy = (
                "Remove those entries with chmod -N"
                if through_acl
                else f"Run chmod {'700' if kind == 'directory' else '600'} on it"
            )
            return (
                f"{subject} is accessible to other users{access}, and Metabrowser does not "
                f"change your entries to answer a request. {remedy}, {_MOVE_HOME}."
            )
        case PrivateStorageViolation.PERMISSIVE:
            return (
                f"{subject} is accessible to other users{access}, and tightening it would not "
                "revoke a descriptor opened while it was shared. Remove it, or replace it "
                "atomically with a new private file instead of writing it in place."
            )
        case PrivateStorageViolation.HARD_LINK:
            return (
                f"{subject} has more than one hard link, so its content can be reached from "
                "outside the storage directory. Remove it, or replace it atomically with a "
                "new private file."
            )
        case PrivateStorageViolation.NOT_DIRECTORY if above:
            return (
                f"{subject} is not a directory. Set the applicable override "
                f"(METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a path whose "
                "components are directories."
            )
        case PrivateStorageViolation.NOT_DIRECTORY:
            return f"{subject} is not a directory. Move it aside, {_MOVE_HOME}."
        case PrivateStorageViolation.NOT_REGULAR_FILE:
            return f"{subject} is not a regular file. Move it aside, {_MOVE_HOME}."
        case PrivateStorageViolation.UNVERIFIABLE:
            return f"{subject} cannot be verified as private to the current user: {detail}."


class PrivateStorageError(Exception):
    """Owner-only storage was refused.

    ``str()`` is path-free and actionable, so it is safe for a job status or response
    body. ``path`` names the offending location for local logs and CLI rendering only;
    a caller that may report a location derives a logical one from it rather than
    repeating this path. ``mode`` is set when a permission mode caused a permissive
    refusal, and ``kind`` and ``purpose`` say whether a directory or a file was refused
    and whether the caller was reading or writing, which decides the remedy offered.
    ``replaced`` is true when an entry on the path was replaced while it was being
    checked: the same call made again judges, in full, whatever replaced it. The site that
    raises says so, not the message: a write that runs out of temporary names shares it.
    """

    def __init__(
        self,
        violation: PrivateStorageViolation,
        location: PrivateStorageLocation,
        path: Path,
        *,
        mode: int | None = None,
        detail: str | None = None,
        through_acl: bool = False,
        kind: EntryKind | None = None,
        purpose: EntryPurpose = "write",
        replaced: bool = False,
    ) -> None:
        super().__init__(_describe(violation, location, mode, detail, through_acl, kind, purpose))
        self.violation: PrivateStorageViolation = violation
        self.location: PrivateStorageLocation = location
        self.path: Path = path
        self.mode: int | None = mode
        self.kind: EntryKind | None = kind
        self.purpose: EntryPurpose = purpose
        self.replaced: bool = replaced


class StorageDirectoryError(ValueError):
    """A cache or configuration setting does not name a usable storage directory."""


class PrivateFileTooLargeError(ValueError):
    """A private file is larger than the bound its reader gave. ``str()`` names no path."""


def _without_file_names[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    """Re-raise an ``OSError`` leaving *function* without its file names.

    Python puts the name it passed to the system call into the message, and below the
    home that name can be a private repository's slug.
    """

    @functools.wraps(function)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return function(*args, **kwargs)
        except OSError as error:
            if error.errno is None:
                raise OSError("file system operation failed") from error
            raise OSError(error.errno, os.strerror(error.errno)) from error

    return wrapper


# ── Public API ─────────────────────────────────────────────────────


@_without_file_names
def validate_private_home(home: Path) -> None:
    """Refuse *home* unless only the current user can read, redirect, or replace it.

    Changes nothing. A missing home raises :class:`FileNotFoundError`, because whether
    that is an error belongs to the caller.
    """

    _require_home_argument(home)
    with _verified_directory(home, "", shared="refuse", create=False):
        pass


@_without_file_names
def ensure_private_directory(home: Path, relative_path: str = "") -> Path:
    """Create or verify the owner-only directory *relative_path* below *home*.

    *relative_path* is a POSIX-relative path such as ``"staging"``; the empty
    string names the home. A missing home is created ``0700`` inside an existing parent,
    but an existing home is never repaired. Missing directories below it are created
    exactly ``0700`` without ACL entries. An existing one the current user owns keeps its
    owner permissions and loses only group and other access and any ACL that shares it,
    which does not revoke a directory handle someone opened while it was shared. Returns
    the directory's path.
    """

    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=True)
    with _verified_directory(home, relative_path, shared="repair", create=True) as (_fd, path):
        return path


@_without_file_names
def open_private_file(
    home: Path, relative_path: str, flags: int, *, shared: SharedEntryPolicy = "repair"
) -> int:
    """Open the owner-only file *relative_path* below *home* with ``os.open`` *flags*.

    Returns a blocking descriptor the caller must close, unless *flags* ask for
    ``O_NONBLOCK``. With ``O_CREAT`` a missing file is created exactly ``0600`` without
    ACL entries; with ``O_EXCL`` an existing file raises :class:`FileExistsError`. An
    existing file must be a regular file with one link that the current user owns, and
    any owner-only mode, such as the ``0400`` Git gives objects, is accepted as it is.
    Opened read-only, a file that was shared loses only its group and other access and
    its sharing ACL. Opened for writing, a file that was shared is refused instead,
    because tightening would not revoke a descriptor opened while it was shared: write
    records by creating a temporary file with ``O_CREAT | O_EXCL`` and renaming it into
    place, and replace a lock file the same way. Owner permissions are never widened, so
    a write to a ``0400`` file is refused. ``O_TRUNC`` is applied only after
    verification. Parent directories are verified as in
    :func:`ensure_private_directory` but never created, so a missing one raises
    :class:`FileNotFoundError`.

    *shared* decides what an existing shared file and its shared parent directories get;
    :data:`SharedEntryPolicy` states each value exactly. ``keep`` and ``refuse`` both
    leave every mode and ACL on the path alone; only ``refuse`` turns a shared one into a
    :class:`PrivateStorageError`.
    """

    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=False)
    _require_file_flags(flags)
    directory, _, name = relative_path.rpartition("/")
    with _verified_directory(home, directory, shared=shared, create=False) as (fd, path):
        return _open_file_entry(fd, name, flags, path / name, shared=shared)


def read_private_file_bounded(
    home: Path,
    relative_path: str,
    *,
    max_bytes: int,
    shared: SharedEntryPolicy = "repair",
) -> bytes:
    """Read the owner-only file *relative_path* below *home*, of at most *max_bytes*.

    A missing file raises :class:`FileNotFoundError` and a larger one
    :class:`PrivateFileTooLargeError`, judged by its size before a byte is read and again
    by what was read, since a file can grow. *shared* is passed to
    :func:`open_private_file`: a caller that must change nothing, such as a read route,
    passes ``"refuse"`` so a shared file is reported rather than tightened. A file
    republished by rename while it is opened is opened again, up to
    :data:`MAX_READ_OPENS` times, so a read sees the old file or the new and never a
    refusal that only says a writer was at work.
    """

    fd = _open_for_bounded_read(home, relative_path, shared)
    try:
        if os.fstat(fd).st_size > max_bytes:
            raise PrivateFileTooLargeError("the file is larger than its reader allows")
        chunks: list[bytes] = []
        remaining = max_bytes + 1
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        os.close(fd)
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise PrivateFileTooLargeError("the file is larger than its reader allows")
    return data


def _open_for_bounded_read(home: Path, relative_path: str, shared: SharedEntryPolicy) -> int:
    for opens in range(1, MAX_READ_OPENS + 1):
        try:
            return open_private_file(
                home, relative_path, os.O_RDONLY | os.O_NONBLOCK, shared=shared
            )
        except PrivateStorageError as exc:
            # A writer renamed a newer file into place while this open checked the old
            # one. Opening again judges the newer one in full, as a read begun a moment
            # later would have.
            if not exc.replaced or opens == MAX_READ_OPENS:
                raise
    raise AssertionError("unreachable")


class PrivateDirectory:
    """An owner-only directory below the home, verified once for several entries in it.

    :func:`private_directory` yields one. Its :meth:`open` opens a file in the directory
    exactly as :func:`open_private_file` opens one, and :meth:`verify_entry` verifies an
    existing regular file without opening a file descriptor, while the home's ancestors,
    the home, and the directories down to this one were verified when the block began
    rather than again for each file. Keep the block to a few entries in one step, such as
    a database and its sidecar files: a change to those directories made during the block
    is noticed by the next call, not by the next entry in the block.
    """

    __slots__ = ("_fd", "_generation", "_path", "_shared")

    def __init__(self, fd: int, path: Path, shared: SharedEntryPolicy, generation: int) -> None:
        self._fd: int | None = fd
        self._path: Path = path
        self._shared: SharedEntryPolicy = shared
        self._generation: int = generation

    def _require_dir_fd(self, verb: str) -> int:
        if self._fd is None:
            raise ValueError("the private directory was used after its block ended")
        if self._generation != _HELD_DIRECTORIES.generation:
            # A forked child closed the descriptor, and its number may name something else.
            raise ValueError("the private directory was verified before this process forked")
        return self._fd

    def _require_entry_fd(self, name: str, verb: str) -> int:
        dir_fd = self._require_dir_fd(verb)
        if "/" in name:
            raise ValueError(f"a private directory {verb} its own entries; name one without '/'")
        require_canonical_inventory_path(name, "application-home path", allow_root=False)
        return dir_fd

    @_without_file_names
    def open(self, name: str, flags: int) -> int:
        """Open the owner-only file *name* in this directory; see :func:`open_private_file`."""

        dir_fd = self._require_entry_fd(name, "opens")
        _require_file_flags(flags)
        return _open_file_entry(dir_fd, name, flags, self._path / name, shared=self._shared)

    @_without_file_names
    def list_regular_names(self) -> list[str]:
        """List sorted regular-file names in this verified directory without following symlinks."""

        dir_fd = self._require_dir_fd("lists")
        names: list[str] = []
        for entry_name in sorted(os.listdir(dir_fd)):
            try:
                status = os.stat(entry_name, dir_fd=dir_fd, follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISREG(status.st_mode):
                names.append(entry_name)
        return names

    @_without_file_names
    def list_regular_stats(self, *, max_entries: int) -> dict[str, os.stat_result]:
        """Return no-follow regular file identities, refusing an incomplete snapshot."""

        # Opening the directory anew gives this scan its own offset even when
        # other workers hold the same verified descriptor.
        held = self._require_dir_fd("lists")
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=held)
        try:
            files: dict[str, os.stat_result] = {}
            with os.scandir(fd) as entries:
                for index, entry in enumerate(entries):
                    if index >= max_entries:
                        raise ValueError(f"directory exceeds the limit of {max_entries} entries")
                    status = entry.stat(follow_symlinks=False)
                    if stat.S_ISREG(status.st_mode):
                        files[entry.name] = status
            return files
        finally:
            os.close(fd)

    @_without_file_names
    def unlink_regular(self, name: str) -> bool:
        """Unlink *name* inside this verified directory only when it is a regular file."""

        dir_fd = self._require_entry_fd(name, "unlinks")
        try:
            status = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(status.st_mode):
            return False
        try:
            os.unlink(name, dir_fd=dir_fd)
        except FileNotFoundError:
            return False
        return True

    @_without_file_names
    def stat_entry(self, name: str) -> os.stat_result:
        """Stat *name* inside this verified directory without following symlinks."""

        dir_fd = self._require_entry_fd(name, "stats")
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)

    @_without_file_names
    def verify_entry_stat(
        self,
        name: str,
        *,
        expected_identity: tuple[int, int] | None = None,
        purpose: EntryPurpose = "read",
    ) -> os.stat_result:
        """Verify the owner-only regular file *name* without opening a descriptor.

        Checks regular-file type, ownership, single hard link, owner-only mode bits,
        owner access for *purpose*, macOS extended ACLs via ``acl_get_link_np`` (no
        symlink follow, no descriptor open or close), and *expected_identity*
        ``(st_dev, st_ino)`` when provided. Changes nothing: a shared entry is always
        refused because tightening requires an open descriptor. Because no descriptor on
        *name* is opened or closed, active POSIX record locks held by this process on the
        file are never dropped. Returns the verified :class:`os.stat_result`.
        """

        dir_fd = self._require_entry_fd(name, "verifies")
        location = PrivateStorageLocation.ENTRY
        path = self._path / name
        status = _stat_no_follow(dir_fd, name, location, path)
        _require_regular_file(status, location, path)
        mode = stat.S_IMODE(status.st_mode)
        if mode & _SHARED_ACCESS_BITS:
            raise PrivateStorageError(
                PrivateStorageViolation.PERMISSIVE,
                location,
                path,
                mode=mode,
                kind="file",
                purpose=purpose,
            )
        if _foreign_grants(None, location, path):
            raise PrivateStorageError(
                PrivateStorageViolation.PERMISSIVE,
                location,
                path,
                through_acl=True,
                kind="file",
                purpose=purpose,
            )
        required = (stat.S_IRUSR | stat.S_IWUSR) if purpose == "write" else stat.S_IRUSR
        if mode & required != required:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE,
                location,
                path,
                detail=_OWNER_DENIED,
            )
        identity = (status.st_dev, status.st_ino)
        if expected_identity is not None and identity != expected_identity:
            raise _replaced_during_check(location, path)
        return status

    def verify_entry(
        self,
        name: str,
        *,
        expected_identity: tuple[int, int] | None = None,
        purpose: EntryPurpose = "read",
    ) -> tuple[int, int]:
        """Verify the owner-only regular file *name* without opening a descriptor.

        Same checks as :meth:`verify_entry_stat`, returning ``(st_dev, st_ino)``.
        """

        status = self.verify_entry_stat(name, expected_identity=expected_identity, purpose=purpose)
        return (status.st_dev, status.st_ino)


@contextlib.contextmanager
def private_directory(
    home: Path, relative_path: str, *, shared: SharedEntryPolicy = "repair"
) -> Generator[PrivateDirectory]:
    """Verify the owner-only directory *relative_path* below *home* once, for several opens.

    *relative_path* is a POSIX-relative path; the empty string names the home. The
    directory and everything on the way to it are verified as :func:`open_private_file`
    verifies a file's parents, under the same *shared* policy, and are never created, so a
    missing one raises :class:`FileNotFoundError`. The yielded :class:`PrivateDirectory`
    is usable only inside the block.
    """

    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=True)
    with contextlib.ExitStack() as stack:
        fd, path = _enter_verified_directory(stack, home, relative_path, shared)
        directory = PrivateDirectory(fd, path, shared, _HELD_DIRECTORIES.generation)
        try:
            yield directory
        finally:
            directory._fd = None  # pyright: ignore[reportPrivateUsage]


@_without_file_names
def _enter_verified_directory(
    stack: contextlib.ExitStack[bool | None],
    home: Path,
    relative_path: str,
    shared: SharedEntryPolicy,
) -> tuple[int, Path]:
    """Verify as :func:`private_directory` does, leaving any error without file names."""

    return stack.enter_context(
        _verified_directory(home, relative_path, shared=shared, create=False)
    )


@contextlib.contextmanager
def verified_private_parent(parent: Path) -> Generator[int]:
    """Verify *parent* as an owner-only directory and yield its pinned descriptor.

    Enforces the full T11 ancestor, ownership, mode, symlink, and ACL checks without
    mutating *parent*. Intended for :class:`~metabrowser.dir_lock.DirLock` so every lock
    operation runs through a verified ``dir_fd`` rather than raw paths.
    """

    _require_home_argument(parent)
    with contextlib.ExitStack() as stack:
        fd, _path = _enter_verified_directory(stack, parent, "", "refuse")
        yield fd


@_without_file_names
def open_verified_child_directory(parent_fd: int, name: str, path: Path) -> int:
    """Open and verify existing owner-only child directory *name* inside *parent_fd*.

    Refuses symlinks, non-directories, foreign owners, permissive modes, and foreign
    ACLs immediately with :class:`PrivateStorageError` without modifying the entry.
    """

    return _open_directory_entry(parent_fd, name, path, create=False, shared="refuse")


@_without_file_names
def finish_created_child_directory(parent_fd: int, name: str, path: Path) -> int:
    """Open, verify, clear inherited ACLs, and set exact ``0700`` on newly created *name*."""

    location = PrivateStorageLocation.ENTRY
    status = _stat_no_follow(parent_fd, name, location, path)
    try:
        _require_directory(status, location, path)
        fd = _open_no_follow(
            parent_fd,
            name,
            os.O_RDONLY | os.O_DIRECTORY,
            location,
            path,
            restore_mode=PRIVATE_DIRECTORY_MODE,
            denied=_OWNER_DENIED,
        )
        try:
            opened = _require_same_object(fd, status, location, path)
            _require_directory(opened, location, path)
            _clear_acl(fd, location, path)
            _set_exact_mode(fd, PRIVATE_DIRECTORY_MODE, location, path)
        except BaseException:
            os.close(fd)
            raise
    except BaseException:
        _remove_created_directory(parent_fd, name, status)
        raise
    return fd


def _require_file_flags(flags: int) -> None:
    if flags & os.O_DIRECTORY:
        raise ValueError("open_private_file opens files; use ensure_private_directory")
    if flags & os.O_TRUNC and not flags & _WRITE_ACCESS_FLAGS:
        raise ValueError("O_TRUNC needs O_WRONLY or O_RDWR")


@_without_file_names
def private_directory_is_writable(home: Path, relative_path: str) -> bool:
    """Whether a verified private directory currently permits writes, without changing it.

    This is an admission check for disposable caches, not a promise that a later atomic
    replacement succeeds: permissions, ACLs, free space, or mounts can change afterward.
    Unsupported effective-access checks refuse admission. Every component is verified by
    descriptor with the read-only ``refuse`` policy, as for a private record read.
    """
    _require_home_argument(home)
    require_canonical_inventory_path(relative_path, "application-home path", allow_root=True)
    with _verified_directory(home, relative_path, shared="refuse", create=False) as (fd, _path):
        needed = stat.S_IWUSR | stat.S_IXUSR
        if stat.S_IMODE(os.fstat(fd).st_mode) & needed != needed:
            return False
        if os.fstatvfs(fd).f_flag & os.ST_RDONLY:
            return False
        if os.access not in os.supports_dir_fd or os.access not in os.supports_effective_ids:
            return False
        return os.access(".", os.W_OK | os.X_OK, dir_fd=fd, effective_ids=True)


@_without_file_names
def require_private_directory_writable(home: Path, relative_path: str) -> None:
    """Raise :class:`PrivateStorageError` when a verified private directory refuses writes."""
    if not private_directory_is_writable(home, relative_path):
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.ENTRY,
            home / relative_path,
            detail=_CREATE_DENIED,
        )


def _storage_directory(
    override: str, xdg: str, fallback: str, environ: Mapping[str, str] | None
) -> Path:
    """Resolve an exact override or XDG base without creating anything."""
    variables = os.environ if environ is None else environ
    name = override if override in variables else xdg
    value = variables.get(name)
    if value is None:
        return Path.home() / fallback / "metabrowser"
    path = Path(value)
    if not value or not path.is_absolute() or ".." in path.parts:
        raise StorageDirectoryError(
            f"{name} must be a nonempty absolute path without '..' components."
        )
    return path if name == override else path / "metabrowser"


def application_cache(environ: Mapping[str, str] | None = None) -> Path:
    """Resolve METABROWSER_CACHE_DIR, XDG_CACHE_HOME/metabrowser, or ~/.cache/metabrowser.

    When ``METABROWSER_CACHE_DIR`` is unset and the configured cache directory sits on a
    detected non-local or non-WAL-safe mount, automatically relocates to a verified
    owner-only local directory under ``$XDG_RUNTIME_DIR/metabrowser-cache``,
    ``$TMPDIR/metabrowser-cache``, or ``/tmp/metabrowser-cache-<euid>`` and logs one
    diagnostic warning per process.
    """
    raw = _storage_directory("METABROWSER_CACHE_DIR", "XDG_CACHE_HOME", ".cache", environ)
    variables = os.environ if environ is None else environ
    if METABROWSER_CACHE_DIR_ENV in variables:
        return raw
    from metabrowser.cache.mount_locality import resolve_application_cache

    return resolve_application_cache(raw, environ=variables, emit_warning=True).active.path


def configuration_directory(environ: Mapping[str, str] | None = None) -> Path:
    """Resolve METABROWSER_CONFIG_DIR, XDG_CONFIG_HOME/metabrowser, or ~/.config/metabrowser."""
    return _storage_directory("METABROWSER_CONFIG_DIR", "XDG_CONFIG_HOME", ".config", environ)


def state_directory(environ: Mapping[str, str] | None = None) -> Path:
    """Resolve METABROWSER_STATE_DIR, XDG_STATE_HOME/metabrowser, or ~/.local/state/metabrowser.

    The XDG directory for state that outlives a restart but is not configuration: the
    event log (:mod:`metabrowser.event_log`) lives here.
    """
    return _storage_directory("METABROWSER_STATE_DIR", "XDG_STATE_HOME", ".local/state", environ)


def _contains_storage_path(root: Path, path: Path) -> bool:
    if path.is_relative_to(root):
        return True
    try:
        identity = root.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    for ancestor in (path, *path.parents):
        try:
            if os.path.samestat(identity, ancestor.stat()):
                return True
        except (FileNotFoundError, NotADirectoryError):
            continue
    return False


def storage_paths_overlap(first: Path, second: Path) -> bool:
    """Compare resolved paths, including differently spelled filesystem aliases."""
    return _contains_storage_path(first, second) or _contains_storage_path(second, first)


@_without_file_names
def validate_storage_separation(cache: Path) -> None:
    """Refuse overlapping roots so discarding cache cannot discard configuration."""
    if storage_paths_overlap(cache.resolve(), configuration_directory().resolve()):
        raise StorageDirectoryError(
            "Cache and configuration directories must be separate, non-overlapping paths. "
            "Set METABROWSER_CACHE_DIR and METABROWSER_CONFIG_DIR to distinct directories."
        )


def ensure_storage_root(directory: Path) -> None:
    """Create missing parents, then verify the private application directory."""
    missing: list[Path] = []
    parent = directory.parent
    while not parent.exists():
        missing.append(parent)
        parent = parent.parent
    for ancestor in reversed(missing):
        ensure_private_directory(ancestor)
    ensure_private_directory(directory)


@_without_file_names
def ensure_cachedir_tag(home: Path) -> None:
    """Create or repair ``CACHEDIR.TAG`` below *home* unless its signature prefix already matches."""

    ensure_private_directory(home, "")
    for attempt in range(MAX_READ_OPENS):
        try:
            fd = _open_for_bounded_read(home, CACHEDIR_TAG_PATH, "repair")
        except FileNotFoundError:
            try:
                write_private_file_atomic(
                    home, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT, replace=False
                )
            except FileExistsError:
                if attempt + 1 == MAX_READ_OPENS:
                    raise
                continue
            break
        else:
            try:
                existing = os.read(fd, len(CACHEDIR_TAG_SIGNATURE))
            finally:
                os.close(fd)
            if existing != CACHEDIR_TAG_SIGNATURE:
                write_private_file_atomic(home, CACHEDIR_TAG_PATH, CACHEDIR_TAG_CONTENT)
            break


def ensure_home(home: Path) -> Path:
    """Create or verify the home and its owner-only ``f03`` skeleton; return the cache root.

    Every directory in :data:`F01_DIRECTORIES` is created ``0700`` or verified, and
    ``CACHEDIR.TAG`` is written atomically unless a file beginning with the cache
    directory signature is already there. Records inside the skeleton are the cache
    layout's business, not this function's.
    """

    for directory in F01_DIRECTORIES:
        ensure_private_directory(home, directory)
    ensure_cachedir_tag(home)
    return home / CACHE_DIRECTORY


@_without_file_names
def write_private_file_atomic(
    home: Path,
    relative_path: str,
    data: bytes,
    *,
    replace: bool = True,
    lock_temporaries: bool = True,
) -> None:
    """Publish *data* at *relative_path* below *home* by atomic rename.

    The bytes go to an exclusive ``0600`` temporary file beside the target and are
    flushed with ``fsync``; the file is renamed into place and the directory is synced.
    A reader sees the old content or the new, never a partial write. With *replace*
    false an existing target raises :class:`FileExistsError`, through the platform's
    no-replace rename where it has one.

    With *lock_temporaries* true (the default), the temporary file holds an exclusive
    ``flock`` while it lives and stale leftovers are swept under the directory's
    temporaries ``flock``. Callers that already serialize mutations to *relative_path*
    under an owning :class:`~metabrowser.dir_lock.DirLock` (such as
    ``~/.config/metabrowser/`` on potentially NFS-backed ``$HOME``) pass
    ``lock_temporaries=False`` to publish and sweep stale leftovers with zero ``flock``
    system calls. A write that fails once its temporary is created removes it. The
    parent directory must already exist.
    """

    require_canonical_inventory_path(relative_path, "application-home path", allow_root=False)
    _require_home_argument(home)
    directory, _, name = relative_path.rpartition("/")
    for _ in range(_TEMPORARY_ATTEMPTS):
        temporary = f".{name}.{secrets.token_hex(8)}.tmp"
        fd = _hold_new_temporary(
            home, directory, name, temporary, lock_temporaries=lock_temporaries
        )
        if fd is None:
            continue
        path = home / (f"{directory}/{temporary}" if directory else temporary)
        try:
            try:
                _write_all(fd, data)
                os.fsync(fd)
                if replace:
                    os.replace(path, home / relative_path)
                else:
                    rename_without_replacing(path, home / relative_path, regular_file=True)
            except BaseException:
                # A sweep can be skipped for a while, so a leftover would outlast it.
                with contextlib.suppress(OSError):
                    if _same_inode(fd, path):
                        os.unlink(path)
                raise
            _sync_directory(home / directory if directory else home)
            return
        finally:
            os.close(fd)
    # Not replaced: no entry at the path was checked, and each temporary name was taken, or
    # its file locked or replaced by something other than a sweep before this writer held
    # it, which opening the target again cannot help.
    raise PrivateStorageError(
        PrivateStorageViolation.UNVERIFIABLE,
        PrivateStorageLocation.ENTRY,
        home / relative_path,
        detail=_CHANGED_DURING_CHECK,
    )


def rename_without_replacing(source: Path, target: Path, *, regular_file: bool = False) -> bool:
    """Rename *source* to *target*, raising :class:`FileExistsError` if *target* exists.

    Uses ``renameat2(RENAME_NOREPLACE)`` on Linux or ``renamex_np(RENAME_EXCL)`` on
    macOS, which refuse even an empty target directory that ``os.rename`` would replace.
    Returns whether that rename was used. Where the file system lacks it,
    a staged regular file can still be published exclusively with a hard link.
    This matters for editable files whose other writers do not take our locks.
    Other callers must hold the lock that owns the target, since the fallback
    for directories relies on checking the target with ``lstat`` first.
    """

    function, flag, dirfd_arguments = _no_replace_rename()
    if function is not None:
        ctypes.set_errno(0)
        arguments: tuple[object, ...]
        if dirfd_arguments:
            arguments = (_AT_FDCWD, os.fsencode(source), _AT_FDCWD, os.fsencode(target), flag)
        else:
            arguments = (os.fsencode(source), os.fsencode(target), flag)
        if function(*arguments) == 0:
            return True
        failure = ctypes.get_errno()
        if failure == errno.EEXIST:
            raise FileExistsError(failure, os.strerror(failure))
        if failure not in _NO_REPLACE_UNSUPPORTED_ERRNOS:
            raise OSError(failure, os.strerror(failure))
    if regular_file:
        os.link(source, target, follow_symlinks=False)
        os.unlink(source)
        return False
    try:
        os.lstat(target)
    except FileNotFoundError:
        os.rename(source, target)
        return False
    raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST))


def no_replace_rename_available() -> bool:
    """Whether this platform exposes an atomic no-replace rename."""

    return _no_replace_rename()[0] is not None


# ── Atomic publication ─────────────────────────────────────────────


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def _sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _same_inode(fd: int, path: Path) -> bool:
    """Whether *path* still names the file open as *fd*."""

    opened = os.fstat(fd)
    try:
        current = os.lstat(path)
    except FileNotFoundError:
        return False
    return (opened.st_dev, opened.st_ino) == (current.st_dev, current.st_ino)


def _hold_new_temporary(
    home: Path,
    directory: str,
    name: str,
    temporary: str,
    *,
    lock_temporaries: bool = True,
) -> int | None:
    """Create *temporary* for the target *name* in *directory*, then sweep leftovers.

    The file is created as :func:`open_private_file` creates one, through the verified
    directory. When *lock_temporaries* is true, its ``flock`` is taken before the
    directory's shared lock is released so no sweep judges it unlocked, and leftovers
    are removed by :func:`_remove_stale_temporaries`. When *lock_temporaries* is false
    (caller already holds a :class:`~metabrowser.dir_lock.DirLock` serializing writers
    of *name*), no ``flock`` is taken and any leftover temporaries of *name* are removed
    directly by :func:`_remove_stale_temporaries_unlocked`. Returns the held descriptor,
    or ``None`` if the name was taken or the file was locked or replaced by something
    else before it was held. If anything fails once the file is held, it is removed
    while still held, and its descriptor is closed whatever fails.
    """

    require_canonical_inventory_path(temporary, "application-home path", allow_root=False)
    fd: int | None = None
    held = False
    with (
        _verified_directory(home, directory, shared="repair", create=False) as (parent_fd, parent),
        _own_description(parent_fd, parent) as directory_fd,
    ):
        path = parent / temporary
        try:
            if lock_temporaries:
                with _temporaries_lock(directory_fd, parent, exclusive=False):
                    try:
                        fd = _open_file_entry(
                            parent_fd, temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, path
                        )
                    except FileExistsError:
                        return None
                    held = _hold_temporary(fd, path)
                if held:
                    _remove_stale_temporaries(parent_fd, directory_fd, parent, name, temporary)
            else:
                try:
                    fd = _open_file_entry(
                        parent_fd, temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, path
                    )
                except FileExistsError:
                    return None
                held = True
                _remove_stale_temporaries_unlocked(parent_fd, directory_fd, name, temporary)
        except BaseException:
            if fd is not None:
                if held:
                    _remove_created_file(parent_fd, temporary, fd)
                os.close(fd)
            raise
    if not held:
        os.close(fd)
        return None
    return fd


# Unlocked temporary files (published under an owning DirLock) are swept only once older
# than this grace window, safely above DIR_LOCK_STALE_S so no transient overlap or NFS
# clock skew can unlink an active writer's temporary file.
_UNLOCKED_TEMPORARY_GRACE_S: Final = 60.0


def _remove_stale_temporaries_unlocked(
    parent_fd: int,
    directory_fd: int,
    name: str,
    own: str,
    *,
    grace_s: float = _UNLOCKED_TEMPORARY_GRACE_S,
) -> None:
    """Remove leftover temporaries of *name* older than *grace_s* under an owning ``DirLock``."""

    pattern = re.compile(rf"\.{re.escape(name)}{_TEMPORARY_SUFFIX_RE}")
    others = [
        entry
        for entry in os.listdir(directory_fd)
        if entry != own and pattern.fullmatch(entry) is not None
    ]
    cutoff = time.time() - grace_s
    uid = os.geteuid()
    removed = 0
    for entry in others:
        try:
            status = os.stat(entry, dir_fd=parent_fd, follow_symlinks=False)
        except OSError:
            continue
        if not stat.S_ISREG(status.st_mode):
            continue
        if status.st_uid != uid or status.st_nlink != 1:
            continue
        if status.st_mtime > cutoff:
            continue
        try:
            os.unlink(entry, dir_fd=parent_fd)
            removed += 1
        except OSError:
            pass
    for _ in range(removed):
        log.info("Removed a temporary file left by an interrupted write")


def _hold_temporary(fd: int, path: Path) -> bool:
    """Take a new temporary file's liveness lock; ``False`` if something else took it first."""

    if fcntl is None:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.ENTRY,
            path,
            detail=_UNSUPPORTED_PLATFORM,
        )
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return _same_inode(fd, path)


@contextlib.contextmanager
def _own_description(parent_fd: int, path: Path) -> Generator[int]:
    """Open the directory *parent_fd* names, at *path*, again for this caller alone.

    A verified descriptor is shared by every thread in this process, and both a read
    position and a ``flock`` belong to the open file description: two threads locking
    through one would both be granted the lock. A directory without owner search
    permission is refused as unverifiable, as a look inside it would be.
    """

    fd = _open_no_follow(
        parent_fd, ".", os.O_RDONLY | os.O_DIRECTORY, PrivateStorageLocation.ENTRY, path
    )
    try:
        yield fd
    finally:
        os.close(fd)


@contextlib.contextmanager
def _temporaries_lock(directory_fd: int, path: Path, *, exclusive: bool) -> Generator[bool]:
    """Hold the directory's temporaries lock through *directory_fd*; yield whether it is held.

    A writer takes it shared from before it creates its temporary until it has locked it.
    It may wait while a sweep holds the lock exclusively, which a sweep does only while it
    opens, tries, and removes the other temporaries; nothing there waits on anyone except
    the warning logged if a swept file must first be tightened. The wait is bounded by
    :data:`_TEMPORARIES_LOCK_WAIT_S`, after which the writer goes ahead without the lock.
    A sweep only tries it, and gets ``False`` while any writer is between creating and
    locking. Where the file system cannot lock a directory it is ``False`` for both, and
    the writer goes ahead. It is released with ``LOCK_UN`` rather than by closing the
    descriptor, because a child forked meanwhile shares the description and would
    otherwise hold the lock for as long as it lives.
    """

    if fcntl is None:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.ENTRY,
            path,
            detail=_UNSUPPORTED_PLATFORM,
        )
    if exclusive:
        held = _try_directory_lock(directory_fd, fcntl.LOCK_EX) is True
    else:
        held = _wait_for_shared_directory_lock(directory_fd)
    try:
        yield held
    finally:
        if held:
            fcntl.flock(directory_fd, fcntl.LOCK_UN)


def _try_directory_lock(directory_fd: int, operation: int) -> bool | None:
    """Try *operation* once without blocking; ``None`` if the directory cannot be locked."""

    if fcntl is None:
        return None
    try:
        fcntl.flock(directory_fd, operation | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError as error:
        if error.errno not in _DIRECTORY_LOCK_UNSUPPORTED_ERRNOS:
            raise
        return None
    return True


def _wait_for_shared_directory_lock(directory_fd: int) -> bool:
    """Take the shared temporaries lock, retrying up to :data:`_TEMPORARIES_LOCK_WAIT_S`.

    A thread blocked in ``flock`` cannot be interrupted, and a stopped or stalled sweep
    would hold every writer of its directory, so the lock is retried without blocking.
    """

    assert fcntl is not None  # _temporaries_lock refused this platform first.
    deadline = time.monotonic() + _TEMPORARIES_LOCK_WAIT_S
    delay = _TEMPORARIES_LOCK_RETRY_FIRST_S
    while (held := _try_directory_lock(directory_fd, fcntl.LOCK_SH)) is False:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log.warning(
                "Another process held a storage folder's lock for temporary files for "
                "over %.1f s; writing without it",
                _TEMPORARIES_LOCK_WAIT_S,
            )
            return False
        time.sleep(min(delay, remaining))
        delay = min(delay * 2, _TEMPORARIES_LOCK_RETRY_MAX_S)
    return held is True


def _remove_stale_temporaries(
    parent_fd: int, directory_fd: int, parent: Path, name: str, own: str
) -> None:
    """Remove temporaries of *name* whose writers are gone from the verified *parent*.

    *own* is the caller's held temporary. The others are judged under the directory's
    exclusive temporaries lock, and only through *parent_fd*, the directory that lock is
    on: a writer holds the shared lock from before it creates its temporary until it has
    locked it, so a temporary whose lock is free then was left by a writer that crashed.
    While a writer is creating one the sweep is left to a later write.
    """

    pattern = re.compile(rf"\.{re.escape(name)}{_TEMPORARY_SUFFIX_RE}")
    others = [
        entry
        for entry in os.listdir(directory_fd)
        if entry != own and pattern.fullmatch(entry) is not None
    ]
    if not others:
        return
    removed = 0
    with _temporaries_lock(directory_fd, parent, exclusive=True) as held:
        if not held:
            return
        for entry in others:
            removed += _remove_if_unlocked(parent_fd, entry, parent / entry)
    # Logged once the lock is released: a handler can block, on a full stderr pipe.
    for _ in range(removed):
        log.info("Removed a temporary file left by an interrupted write")


def _remove_if_unlocked(parent_fd: int, name: str, path: Path) -> bool:
    """Unlink the temporary *name* in *parent_fd* if its liveness lock is free.

    Returns whether it was removed.
    """

    if fcntl is None:
        return False
    try:
        fd = _open_file_entry(parent_fd, name, os.O_RDONLY | os.O_NONBLOCK, path)
    except (FileNotFoundError, PrivateStorageError):
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        opened = os.fstat(fd)
        try:
            current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
            return False
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=parent_fd)
        return True
    finally:
        os.close(fd)


@functools.cache
def _no_replace_rename() -> tuple[Callable[..., int] | None, int, bool]:
    """Return the platform no-replace rename, its flag, and whether it takes dirfds."""

    try:
        if sys.platform == "darwin":
            function = ctypes.CDLL(_LIBSYSTEM, use_errno=True).renamex_np
            function.restype = ctypes.c_int
            function.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
            return function, _RENAME_EXCL, False
        if sys.platform.startswith("linux"):
            function = ctypes.CDLL(None, use_errno=True).renameat2
            function.restype = ctypes.c_int
            function.argtypes = (
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_uint,
            )
            return function, _RENAME_NOREPLACE, True
    except (OSError, AttributeError):
        pass
    return None, 0, False


# ── The home and what lies above it ────────────────────────────────


def _owner_only_checks_supported() -> bool:
    """Whether this platform provides every primitive the checks rely on."""

    return _OWNER_ONLY_CHECKS_SUPPORTED


def _require_home_argument(home: Path) -> None:
    if not _owner_only_checks_supported():
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.HOME,
            home,
            detail=_UNSUPPORTED_PLATFORM,
        )
    if not home.is_absolute() or ".." in home.parts:
        raise ValueError("application home must be an absolute path without '..' components")


def _verify_home_ancestors(home: Path) -> None:
    """Verify every directory the kernel traverses to reach *home*, following trusted links."""

    uid = os.geteuid()
    current = Path(home.anchor)
    _require_trusted_ancestor(current, _lstat_ancestor(current), uid)
    pending = list(reversed(home.parent.parts[1:]))
    hops = 0
    while pending:
        name = pending.pop()
        if name == "..":
            current = current.parent
            continue
        candidate = current / name
        status = _lstat_ancestor(candidate)
        if not stat.S_ISLNK(status.st_mode):
            _require_trusted_ancestor(candidate, status, uid)
            current = candidate
            continue
        if status.st_uid not in (_ROOT_UID, uid):
            raise PrivateStorageError(
                PrivateStorageViolation.SYMLINK, PrivateStorageLocation.HOME_ANCESTOR, candidate
            )
        hops += 1
        if hops > _MAX_SYMLINK_HOPS:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE,
                PrivateStorageLocation.HOME_ANCESTOR,
                candidate,
                detail=_TOO_MANY_LINKS,
            )
        # A relative target resolves from the directory holding the link; an absolute one
        # restarts at the (already verified) root.
        target = Path(os.readlink(candidate))
        if target.is_absolute():
            current = Path(target.anchor)
            pending.extend(reversed(target.parts[1:]))
        else:
            pending.extend(reversed(target.parts))


def _lstat_ancestor(path: Path) -> os.stat_result:
    try:
        return os.lstat(path)
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE,
            PrivateStorageLocation.HOME_ANCESTOR,
            path,
            detail=_CHECK_DENIED,
        ) from error


def _require_trusted_ancestor(path: Path, status: os.stat_result, uid: int) -> None:
    location = PrivateStorageLocation.HOME_ANCESTOR
    if not stat.S_ISDIR(status.st_mode):
        raise PrivateStorageError(PrivateStorageViolation.NOT_DIRECTORY, location, path)
    if status.st_uid not in (_ROOT_UID, uid):
        raise PrivateStorageError(PrivateStorageViolation.FOREIGN_OWNER, location, path)
    mode = stat.S_IMODE(status.st_mode)
    if mode & _SHARED_WRITE_BITS and not mode & stat.S_ISVTX:
        raise PrivateStorageError(PrivateStorageViolation.PERMISSIVE, location, path, mode=mode)
    if any(
        entry.rights & _ACL_WRITE_CLASS_RIGHTS for entry in _foreign_grants(None, location, path)
    ):
        raise PrivateStorageError(
            PrivateStorageViolation.PERMISSIVE, location, path, through_acl=True
        )


def _create_home_if_missing(home: Path) -> None:
    location = PrivateStorageLocation.HOME
    try:
        os.mkdir(home, PRIVATE_DIRECTORY_MODE)
    except FileExistsError:
        return
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, home, detail=_CREATE_DENIED
        ) from error
    # The umask can only have removed bits, and the verified parent lets nobody else
    # replace the new home, so it is finished by path while it is still empty.
    os.chmod(home, PRIVATE_DIRECTORY_MODE)
    fd = _open_no_follow(None, home, os.O_RDONLY | os.O_DIRECTORY, location, home)
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) != PRIVATE_DIRECTORY_MODE:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE, location, home, detail=_MODES_NOT_KEPT
            )
        _clear_acl(fd, location, home)
    finally:
        os.close(fd)


def _open_home(home: Path) -> int:
    """Open a verified descriptor on the home, which is refused rather than repaired."""

    location = PrivateStorageLocation.HOME
    status = _stat_no_follow(None, home, location, home)
    _require_directory(status, location, home)
    _refuse_shared_home_mode(status, home)
    fd = _open_no_follow(None, home, os.O_RDONLY | os.O_DIRECTORY, location, home)
    try:
        opened = _require_same_object(fd, status, location, home)
        _require_directory(opened, location, home)
        _refuse_shared_home_mode(opened, home)
        if _foreign_grants(fd, location, home):
            raise PrivateStorageError(
                PrivateStorageViolation.PERMISSIVE, location, home, through_acl=True
            )
    except BaseException:
        os.close(fd)
        raise
    return fd


def _refuse_shared_home_mode(status: os.stat_result, home: Path) -> None:
    mode = stat.S_IMODE(status.st_mode)
    if mode & _SHARED_ACCESS_BITS:
        raise PrivateStorageError(
            PrivateStorageViolation.PERMISSIVE, PrivateStorageLocation.HOME, home, mode=mode
        )


# ── Held directory descriptors ─────────────────────────────────────
#
# Opening the home and each directory below it costs a stat, an open, an fstat, an ACL
# read, and a close, and every one of those system calls gives up the GIL, which is what
# made a busy server slow (see _HELD_DIRECTORY_LIMIT). So a directory that has been
# opened and verified is kept open, and a later call reuses its descriptor only when, on
# that call:
#
# - a no-follow stat of its name, taken through the parent's descriptor (by path for the
#   home), shows the held device and inode;
# - the name reaches that directory through the mount the held descriptor was opened
#   through (see _mount_identity), because device and inode name a directory, not the
#   mount it is reached through, and a Linux bind mount shows the same directory under
#   different mount flags, such as read-only;
# - the directory is owned by the current user, readable by them, and has no group or
#   other mode bits; and
# - its ACL, read through the held descriptor, has no entries at all.
#
# That is exactly a state in which a fresh open would succeed, reach the same directory
# through the same mount, and leave every policy accepting the directory unchanged, so
# the descriptor is reused only where opening it again would make no difference.
# Anything else, including any error and a platform that cannot tell the mount, falls
# back to opening and verifying that directory as if nothing were held; each directory
# below it is then confirmed or opened the same way, through the descriptor this call
# verified for its parent. A directory with any ACL entry, even one that only denies, is
# therefore opened and verified in full on every call, as before.
#
# Nothing about a directory's privacy is remembered between calls: only descriptors are,
# and every check is made again on every call. A held descriptor pins its inode and its
# mount, so neither number can be reused while it is held. The ancestors above the home
# are not held: they are walked and judged by path on every call as before.
#
# A walk borrows one directory at a time: a parent is released as soon as its child is
# confirmed or opened, and a held directory that fails its check is released before the
# fallback opens it, so a walk of any depth uses at most two descriptors besides those
# held for reuse. A held descriptor is never read from: reading a directory moves an
# offset every holder shares, so a listing opens its own descriptor on ".". A descriptor
# is closed when it is no longer held and its last borrower releases it.
#
# Leases belong to the process that took them. A forked child closes every descriptor its
# parent owned, held or still borrowed, and starts a new generation: a lease or a
# PrivateDirectory from before the fork can then neither use nor close a descriptor
# number the child may already have reused for something else. No descriptor of the
# cache is outside what the child closes at the moment of a fork: opening one and
# registering it happen inside _HeldDirectories.opening, which a fork from another thread
# waits out, and dropping one and closing it happen together under the lock a fork takes.
# The description an atomic write opens of a directory to lock it is not the cache's, and
# a child can inherit it; its lock is released with LOCK_UN, which no copy outlives (see
# _temporaries_lock).
# These rules run in os.register_at_fork hooks, so they cover os.fork and native code
# that brackets its fork with PyOS_BeforeFork and PyOS_AfterFork_*; a native fork without
# them bypasses them, and nothing in Metabrowser forks that way.

# Directories held open for reuse per process; descriptors that calls in progress are
# borrowing come on top, at most two per call. Serving one pull request of the stand-in
# repository that tests/github_pull_fixture.py builds, through two minutes of scrolling
# its Pulls list, opening pull requests, and browsing its files, held 11 distinct
# directories across the cache and configuration homes, each repository adding about
# five. The limit holds that for several repositories at once while keeping the
# descriptors well under the 256 a macOS process may open by default.
_HELD_DIRECTORY_LIMIT: Final = 32


@dataclass(eq=False, slots=True)
class _HeldDirectory:
    """A verified directory's descriptor, what it pins, and who is borrowing it.

    *mount* is the (inode, mount) pair :func:`_descriptor_mount_identity` reported for the
    descriptor, compared with what :func:`_mount_identity` reports for the name.
    """

    fd: int
    device: int
    inode: int
    mount: tuple[int, int]
    users: int = 0
    retired: bool = False


class _HeldDirectories:
    """A bounded, thread-safe set of held directory descriptors keyed by home and path.

    Every descriptor it has not yet closed is in ``_owned``, held for reuse or retired
    and still borrowed, so a forked child can close all of them. No descriptor of the
    cache is ever anywhere else at a fork: one is opened and registered inside
    :meth:`opening`, which a fork waits out, and one is dropped from ``_owned`` and
    closed in a single step under the lock, which a fork takes. A lease is valid only in
    the generation it was taken in, which a fork advances in the child.
    """

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._lock = threading.Lock()
        self._settled = threading.Condition(self._lock)
        self._opening: dict[int, int] = {}
        self._held: OrderedDict[tuple[str, str], _HeldDirectory] = OrderedDict()
        self._owned: set[_HeldDirectory] = set()
        self.generation = 0

    @contextlib.contextmanager
    def opening(self) -> Generator[None]:
        """Keep a fork from another thread out while a directory is opened and kept."""

        me = threading.get_ident()
        with self._lock:
            self._opening[me] = self._opening.get(me, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                left = self._opening.get(me, 0) - 1
                if left > 0:
                    self._opening[me] = left
                else:
                    self._opening.pop(me, None)
                    self._settled.notify_all()

    def acquire(self, key: tuple[str, str]) -> _HeldDirectory | None:
        """Borrow the held directory for *key* until :meth:`release`, or return ``None``."""

        with self._lock:
            held = self._held.get(key)
            if held is not None:
                self._held.move_to_end(key)
                held.users += 1
            return held

    def release(self, held: _HeldDirectory, generation: int) -> None:
        """End a borrow taken in *generation*; one from before a fork is void."""

        with self._lock:
            if generation != self.generation:
                return
            held.users -= 1
            if held.retired and held.users == 0:
                self._close(held)

    def keep(self, key: tuple[str, str], fd: int) -> _HeldDirectory:
        """Own *fd*, a directory just opened and verified, borrowed until :meth:`release`.

        Call it inside :meth:`opening`, which also covered the open. It is held for reuse
        only where this platform can tell the mount it was opened through; otherwise it
        is closed when released. The descriptor is the caller's to close if this raises.
        """

        status = os.fstat(fd)
        mount = _descriptor_mount_identity(fd)
        held = _HeldDirectory(
            fd, status.st_dev, status.st_ino, mount or (-1, -1), users=1, retired=mount is None
        )
        with self._lock:
            self._owned.add(held)
            if mount is not None:
                replaced = [self._held.pop(key)] if key in self._held else []
                self._held[key] = held
                while len(self._held) > self._limit:
                    replaced.append(self._held.popitem(last=False)[1])
                for old in replaced:
                    self._retire(old)
        return held

    def forget(self, key: tuple[str, str], held: _HeldDirectory) -> None:
        """Stop holding *held*, which its caller is still borrowing, if *key* names it."""

        with self._lock:
            if self._held.get(key) is held:
                del self._held[key]
                held.retired = True

    def clear(self) -> None:
        """Stop holding every directory; each closes when its last borrower releases it."""

        with self._lock:
            retired = list(self._held.values())
            self._held.clear()
            for held in retired:
                self._retire(held)

    def before_fork(self) -> None:
        """Wait out every other thread's open, then hold the lock across the fork.

        The child then copies a state in which every descriptor of the cache is owned.
        A fork from a thread that is itself opening, such as from a signal handler, does
        not wait for its own open, whose descriptor the child may then keep until exit.
        """

        self._lock.acquire()
        me = threading.get_ident()
        while any(thread != me for thread in self._opening):
            self._settled.wait()

    def after_fork_in_parent(self) -> None:
        self._lock.release()

    def after_fork_in_child(self) -> None:
        """Close every descriptor the parent owned and void every lease taken before.

        Only the forking thread survives, so no borrower is left to release what it held,
        and a release from before the fork must not close a number the child reuses.
        """

        owned, self._owned, self._held = self._owned, set(), OrderedDict()
        self.generation += 1
        self._lock = threading.Lock()
        self._settled = threading.Condition(self._lock)
        self._opening = {}
        for held in owned:
            with contextlib.suppress(OSError):
                os.close(held.fd)

    def _retire(self, held: _HeldDirectory) -> None:
        """Mark *held* retired and close it if nobody borrows it. Call under the lock."""

        held.retired = True
        if not held.users:
            self._close(held)

    def _close(self, held: _HeldDirectory) -> None:
        """Close *held* and stop owning it in one step. Call under the lock."""

        self._owned.discard(held)
        os.close(held.fd)


_HELD_DIRECTORIES: Final = _HeldDirectories(_HELD_DIRECTORY_LIMIT)
if hasattr(os, "register_at_fork"):
    os.register_at_fork(
        before=_HELD_DIRECTORIES.before_fork,
        after_in_parent=_HELD_DIRECTORIES.after_fork_in_parent,
        after_in_child=_HELD_DIRECTORIES.after_fork_in_child,
    )


@contextlib.contextmanager
def _verified_directory(
    home: Path, relative_path: str, *, shared: SharedEntryPolicy, create: bool
) -> Generator[tuple[int, Path]]:
    """Yield a verified descriptor on *relative_path* below *home* and its path.

    The ancestors above the home are verified as always. The home and each directory
    below it are a held descriptor the current call confirmed, or are opened and verified
    by :func:`_open_home` and :func:`_open_directory_entry` exactly as they would be with
    nothing held, creating what is missing when *create* is set. Only the directory
    being looked into is borrowed at any time. The descriptor stays valid until the block
    ends, in this process only, and must not be closed or read from by the caller.
    """

    _verify_home_ancestors(home)
    generation = _HELD_DIRECTORIES.generation
    root = os.fspath(home)
    path, prefix = home, ""
    current = _confirm_held((root, prefix), None, home, generation)
    if current is None:
        with _HELD_DIRECTORIES.opening():
            if create:
                _create_home_if_missing(home)
            current = _hold((root, prefix), _open_home(home))
    try:
        for name in relative_path.split("/") if relative_path else ():
            path, prefix = path / name, f"{prefix}/{name}" if prefix else name
            child = _confirm_held((root, prefix), current.fd, name, generation)
            if child is None:
                with _HELD_DIRECTORIES.opening():
                    opened = _open_directory_entry(
                        current.fd, name, path, create=create, shared=shared
                    )
                    child = _hold((root, prefix), opened)
            parent, current = current, child
            _HELD_DIRECTORIES.release(parent, generation)
        yield current.fd, path
    finally:
        _HELD_DIRECTORIES.release(current, generation)


def _hold(key: tuple[str, str], fd: int) -> _HeldDirectory:
    try:
        return _HELD_DIRECTORIES.keep(key, fd)
    except BaseException:
        os.close(fd)
        raise


def _confirm_held(
    key: tuple[str, str], parent_fd: int | None, name: str | Path, generation: int
) -> _HeldDirectory | None:
    """Borrow the held directory for *key* if a fresh look shows it unchanged and private.

    *name* is looked up without following a link, through *parent_fd* or, for the home,
    by path. ``None`` means the directory must be opened and verified as usual: nothing
    is held, its name now refers to something else or reaches it through another mount,
    or anything about it is not plainly private, including a lookup or ACL read that
    failed, which that verification reports. A rejected directory is released here.
    """

    held = _HELD_DIRECTORIES.acquire(key)
    if held is None:
        return None
    try:
        status = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        mode = stat.S_IMODE(status.st_mode)
        unchanged = bool(
            (status.st_dev, status.st_ino) == (held.device, held.inode)
            and stat.S_ISDIR(status.st_mode)
            and status.st_uid == os.geteuid()
            # A fresh open needs owner read access; without it, opening refuses.
            and mode & stat.S_IRUSR
            and not mode & _SHARED_ACCESS_BITS
            # The same directory through another mount, such as a read-only bind mount,
            # is not what a fresh open would reach.
            and _mount_identity(parent_fd, name) == held.mount
            # Any entry at all, a deny entry for the owner included, defers to the full
            # check, which reads it with the same function.
            and not (_EXTENDED_ACLS and _read_acl(held.fd, Path(name)))
        )
    except (OSError, _AclUnverifiable):
        unchanged = False
    if unchanged:
        return held
    _HELD_DIRECTORIES.forget(key, held)
    _HELD_DIRECTORIES.release(held, generation)
    return None


# ── Mount identity ─────────────────────────────────────────────────
#
# What a held directory is reached through. A descriptor keeps the mount it was opened
# through for its whole life, so it is recorded once; a name is looked up afresh on
# every call, without following a final link. Each platform's answer is an
# (inode, mount) pair from one system call, compared only with the same platform's answer
# for the descriptor:
#
# - Linux: statx(2) STATX_MNT_ID, the mount ID /proc/self/mountinfo shows. Bind mounts
#   of one directory share its device and inode but each has its own mount ID, and a held
#   descriptor keeps its mount, and so its ID, from being freed and reused.
# - macOS: getattrlistat(2) ATTR_CMN_FSID with FSOPT_RETURN_REALDEV, the file system ID
#   of the volume the vnode belongs to. Without that option a volume group answers one
#   logical ID for all its volumes: on a current Mac the sealed system volume at / and
#   the data volume at /System/Volumes/Data both report it, and so does st_dev. With it,
#   every mounted volume has its own, and macOS has no bind mount that shows one
#   directory through two of them.
#
# Anywhere else, and wherever the call fails or omits the answer, there is no mount
# identity, and nothing is held for reuse.

_LINUX_AT_FDCWD: Final = -100
_LINUX_AT_SYMLINK_NOFOLLOW: Final = 0x100
_LINUX_AT_NO_AUTOMOUNT: Final = 0x800
_LINUX_AT_EMPTY_PATH: Final = 0x1000
_STATX_INO: Final = 0x100
_STATX_MNT_ID: Final = 0x1000
# struct statx is 256 bytes; stx_mask is at 0, stx_ino at 32, and stx_mnt_id at 144.
_STATX_SIZE: Final = 256
_STATX_MASK: Final = struct.Struct("=I")
_STATX_INO_AT: Final = 32
_STATX_MNT_ID_AT: Final = 144
_STATX_U64: Final = struct.Struct("=Q")

_DARWIN_AT_FDCWD: Final = -2
_ATTR_BIT_MAP_COUNT: Final = 5
_ATTR_CMN_RETURNED_ATTRS: Final = 0x80000000
_ATTR_CMN_FSID: Final = 0x00000004
_ATTR_CMN_FILEID: Final = 0x02000000
_FSOPT_NOFOLLOW: Final = 0x00000001
# Report the volume's own file system ID rather than its volume group's.
_FSOPT_RETURN_REALDEV: Final = 0x00000200
# The returned buffer: its length, the attribute_set_t of what was returned (common set
# first), then the fsid_t and the 64-bit file ID, each at a 4-byte boundary.
_MOUNT_ATTRIBUTES: Final = struct.Struct("=II16xiiQ")


class _AttrList(ctypes.Structure):
    _fields_ = (
        ("bitmapcount", ctypes.c_ushort),
        ("reserved", ctypes.c_uint16),
        ("commonattr", ctypes.c_uint32),
        ("volattr", ctypes.c_uint32),
        ("dirattr", ctypes.c_uint32),
        ("fileattr", ctypes.c_uint32),
        ("forkattr", ctypes.c_uint32),
    )


def _mount_identity(dir_fd: int | None, name: str | Path) -> tuple[int, int] | None:
    """The (inode, mount) *name* reaches now, without following a final link, or ``None``."""

    functions = _mount_functions()
    if functions is None:
        return None
    if sys.platform.startswith("linux"):
        return _statx_identity(
            functions[0],
            _LINUX_AT_FDCWD if dir_fd is None else dir_fd,
            os.fsencode(name),
            _LINUX_AT_SYMLINK_NOFOLLOW | _LINUX_AT_NO_AUTOMOUNT,
        )
    buffer = ctypes.create_string_buffer(_MOUNT_ATTRIBUTES.size)
    ctypes.set_errno(0)
    result = functions[0](
        _DARWIN_AT_FDCWD if dir_fd is None else dir_fd,
        os.fsencode(name),
        ctypes.byref(_mount_attribute_list()),
        buffer,
        _MOUNT_ATTRIBUTES.size,
        _FSOPT_NOFOLLOW | _FSOPT_RETURN_REALDEV,
    )
    return None if result != 0 else _attribute_identity(buffer.raw)


def _descriptor_mount_identity(fd: int) -> tuple[int, int] | None:
    """The (inode, mount) of the open descriptor *fd*, or ``None`` where it cannot be told."""

    functions = _mount_functions()
    if functions is None:
        return None
    if sys.platform.startswith("linux"):
        return _statx_identity(functions[0], fd, b"", _LINUX_AT_EMPTY_PATH)
    buffer = ctypes.create_string_buffer(_MOUNT_ATTRIBUTES.size)
    ctypes.set_errno(0)
    result = functions[1](
        fd,
        ctypes.byref(_mount_attribute_list()),
        buffer,
        _MOUNT_ATTRIBUTES.size,
        _FSOPT_RETURN_REALDEV,
    )
    return None if result != 0 else _attribute_identity(buffer.raw)


def _statx_identity(
    statx: Callable[..., int], dir_fd: int, name: bytes, flags: int
) -> tuple[int, int] | None:
    buffer = ctypes.create_string_buffer(_STATX_SIZE)
    ctypes.set_errno(0)
    if statx(dir_fd, name, flags, _STATX_INO | _STATX_MNT_ID, buffer) != 0:
        return None
    raw = buffer.raw
    (mask,) = _STATX_MASK.unpack_from(raw, 0)
    if mask & (_STATX_INO | _STATX_MNT_ID) != _STATX_INO | _STATX_MNT_ID:
        return None
    (inode,) = _STATX_U64.unpack_from(raw, _STATX_INO_AT)
    (mount,) = _STATX_U64.unpack_from(raw, _STATX_MNT_ID_AT)
    return inode, mount


def _attribute_identity(raw: bytes) -> tuple[int, int] | None:
    length, returned, fsid_major, fsid_type, inode = _MOUNT_ATTRIBUTES.unpack_from(raw, 0)
    wanted = _ATTR_CMN_FSID | _ATTR_CMN_FILEID
    if length != _MOUNT_ATTRIBUTES.size or returned & wanted != wanted:
        return None
    return inode, (fsid_major & 0xFFFFFFFF) << 32 | (fsid_type & 0xFFFFFFFF)


@functools.cache
def _mount_attribute_list() -> _AttrList:
    return _AttrList(
        _ATTR_BIT_MAP_COUNT, 0, _ATTR_CMN_RETURNED_ATTRS | _ATTR_CMN_FSID | _ATTR_CMN_FILEID
    )


@functools.cache
def _mount_functions() -> tuple[Callable[..., int], ...] | None:
    """This platform's mount-identity calls, or ``None`` where it has none."""

    try:
        if sys.platform.startswith("linux"):
            statx = ctypes.CDLL(None, use_errno=True).statx
            statx.restype = ctypes.c_int
            statx.argtypes = (
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_uint,
                ctypes.c_void_p,
            )
            return (statx,)
        if sys.platform == "darwin":
            library = ctypes.CDLL(_LIBSYSTEM, use_errno=True)
            named = library.getattrlistat
            named.restype = ctypes.c_int
            named.argtypes = (
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.POINTER(_AttrList),
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.c_ulong,
            )
            held = library.fgetattrlist
            held.restype = ctypes.c_int
            held.argtypes = (
                ctypes.c_int,
                ctypes.POINTER(_AttrList),
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.c_uint,
            )
            return named, held
    except (OSError, AttributeError):
        pass
    return None


# ── Entries below the home ─────────────────────────────────────────


def _open_directory_entry(
    parent_fd: int, name: str, path: Path, *, create: bool, shared: SharedEntryPolicy = "repair"
) -> int:
    """Open a verified owner-only descriptor on the directory *name* inside *parent_fd*.

    A directory this call creates is finished at exactly ``0700`` and removed again if it
    is refused. What an existing shared one gets follows *shared*: ``repair`` takes its
    group and other access and its sharing ACL away, ``keep`` leaves it exactly as it is,
    and ``refuse`` raises :class:`PrivateStorageError` instead of either.
    """

    location = PrivateStorageLocation.ENTRY
    created = False
    if create:
        try:
            os.mkdir(name, PRIVATE_DIRECTORY_MODE, dir_fd=parent_fd)
            created = True
        except FileExistsError:
            pass
        except PermissionError as error:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CREATE_DENIED
            ) from error
    status = _stat_no_follow(parent_fd, name, location, path)
    repair = _Repair()
    try:
        _require_directory(status, location, path)
        # Only a directory this call created may be given owner access it lacks, which a
        # umask such as 0777 leaves it without.
        fd = _open_no_follow(
            parent_fd,
            name,
            os.O_RDONLY | os.O_DIRECTORY,
            location,
            path,
            restore_mode=PRIVATE_DIRECTORY_MODE if created else None,
            denied=_OWNER_DENIED,
        )
        try:
            opened = _require_same_object(fd, status, location, path)
            _require_directory(opened, location, path)
            if created:
                _clear_acl(fd, location, path)
                _set_exact_mode(fd, PRIVATE_DIRECTORY_MODE, location, path)
            elif shared == "refuse":
                mode = stat.S_IMODE(opened.st_mode)
                if mode & _SHARED_ACCESS_BITS:
                    raise PrivateStorageError(
                        PrivateStorageViolation.PERMISSIVE,
                        location,
                        path,
                        mode=mode,
                        kind="directory",
                        purpose="read",
                    )
                if _foreign_grants(fd, location, path):
                    raise PrivateStorageError(
                        PrivateStorageViolation.PERMISSIVE,
                        location,
                        path,
                        through_acl=True,
                        kind="directory",
                        purpose="read",
                    )
            elif shared == "repair":
                if _foreign_grants(fd, location, path):
                    repair.cleared_acl = _clear_acl(fd, location, path)
                repair.previous_mode = _remove_shared_access(fd, opened, location, path)
        except BaseException:
            os.close(fd)
            raise
    except BaseException:
        if created:
            _remove_created_directory(parent_fd, name, status)
        raise
    repair.log(path)
    return fd


def _open_file_entry(
    parent_fd: int,
    name: str,
    flags: int,
    path: Path,
    *,
    shared: SharedEntryPolicy = "repair",
) -> int:
    """Open a verified owner-only descriptor on the file *name* inside *parent_fd*."""

    location = PrivateStorageLocation.ENTRY
    creating = bool(flags & os.O_CREAT)
    exclusive = creating and bool(flags & os.O_EXCL)
    before: os.stat_result | None
    # An open-or-create can retry once if the file appears before creation or disappears
    # between inspection and opening.
    for _ in range(2):
        try:
            before = _stat_no_follow(parent_fd, name, location, path)
        except FileNotFoundError:
            if not creating:
                raise
            before = None
        if before is not None:
            _require_regular_file(before, location, path)
        if before is None or exclusive:
            create_flags = (flags & ~os.O_TRUNC) | os.O_CREAT | os.O_EXCL
            try:
                fd = _open_no_follow(parent_fd, name, create_flags, location, path)
            except FileExistsError:
                if exclusive:
                    raise
                continue
            return _finish_created_file(parent_fd, name, fd, flags, path)
        try:
            return _open_existing_file(parent_fd, name, flags, before, path, shared=shared)
        except FileNotFoundError:
            if not creating:
                raise
    # The entry changed during both attempts.
    raise _replaced_during_check(location, path)


def _finish_created_file(
    parent_fd: int,
    name: str,
    fd: int,
    flags: int,
    path: Path,
) -> int:
    """Verify a file this call created, removing it again if it is refused."""

    location = PrivateStorageLocation.ENTRY
    try:
        _require_regular_file(os.fstat(fd), location, path)
        _clear_acl(fd, location, path)
        _set_exact_mode(fd, PRIVATE_FILE_MODE, location, path)
        _restore_blocking(fd, flags)
    except BaseException:
        _remove_created_file(parent_fd, name, fd)
        os.close(fd)
        raise
    return fd


def _open_existing_file(
    parent_fd: int,
    name: str,
    flags: int,
    before: os.stat_result,
    path: Path,
    *,
    shared: SharedEntryPolicy = "repair",
) -> int:
    location = PrivateStorageLocation.ENTRY
    writes = bool(flags & _WRITE_ACCESS_FLAGS)
    if writes and stat.S_IMODE(before.st_mode) & _SHARED_ACCESS_BITS:
        raise PrivateStorageError(
            PrivateStorageViolation.PERMISSIVE,
            location,
            path,
            mode=stat.S_IMODE(before.st_mode),
        )
    open_flags = flags & ~(os.O_CREAT | os.O_EXCL | os.O_TRUNC)
    fd = _open_no_follow(parent_fd, name, open_flags, location, path, denied=_OWNER_DENIED)
    repair = _Repair()
    try:
        opened = os.fstat(fd)
        _require_regular_file(opened, location, path, same_as=before)
        mode = stat.S_IMODE(opened.st_mode)
        refusing_read = shared == "refuse"
        purpose: EntryPurpose = "write" if writes else "read"
        if (writes or refusing_read) and mode & _SHARED_ACCESS_BITS:
            raise PrivateStorageError(
                PrivateStorageViolation.PERMISSIVE,
                location,
                path,
                mode=mode,
                kind="file",
                purpose=purpose,
            )
        foreign_grants = _foreign_grants(fd, location, path)
        if foreign_grants and (writes or refusing_read):
            raise PrivateStorageError(
                PrivateStorageViolation.PERMISSIVE,
                location,
                path,
                through_acl=True,
                kind="file",
                purpose=purpose,
            )
        if shared == "repair":
            if foreign_grants:
                repair.cleared_acl = _clear_acl(fd, location, path)
            repair.previous_mode = _remove_shared_access(fd, opened, location, path)
        if flags & os.O_TRUNC:
            os.ftruncate(fd, 0)
        _restore_blocking(fd, flags)
    except BaseException:
        os.close(fd)
        raise
    repair.log(path)
    return fd


def _remove_created_file(parent_fd: int, name: str, fd: int) -> None:
    """Unlink *name* only while it still names the file this call created as *fd*."""

    with contextlib.suppress(OSError):
        created = os.fstat(fd)
        current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if (current.st_dev, current.st_ino) == (created.st_dev, created.st_ino):
            os.unlink(name, dir_fd=parent_fd)


def _remove_created_directory(parent_fd: int, name: str, created: os.stat_result) -> None:
    """Remove *name* only while it is still the empty directory this call created.

    No descriptor is held here, so a reused inode number could make another directory
    match; only the owner or root can place one inside the verified private parent, and
    ``rmdir`` removes nothing but an empty directory. The file cleanup holds its
    descriptor, so its inode cannot be reused while it compares.
    """

    with contextlib.suppress(OSError):
        current = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
        if stat.S_ISDIR(current.st_mode) and (current.st_dev, current.st_ino) == (
            created.st_dev,
            created.st_ino,
        ):
            os.rmdir(name, dir_fd=parent_fd)


@dataclass(slots=True)
class _Repair:
    """What repairing one existing entry changed, reported once it has been verified."""

    previous_mode: int | None = None
    cleared_acl: bool = False

    def log(self, path: Path) -> None:
        if self.previous_mode is not None:
            log.warning(
                "Tightened %s to owner-only access: mode %04o is now %04o",
                path,
                self.previous_mode,
                self.previous_mode & ~_SHARED_ACCESS_BITS,
            )
        if self.cleared_acl:
            log.warning("Removed the access control list that shared %s with other users", path)


# ── Shared checks ──────────────────────────────────────────────────


def _stat_no_follow(
    dir_fd: int | None, name: str | Path, location: PrivateStorageLocation, path: Path
) -> os.stat_result:
    try:
        return os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CHECK_DENIED
        ) from error


def _require_directory(
    status: os.stat_result, location: PrivateStorageLocation, path: Path
) -> None:
    if stat.S_ISLNK(status.st_mode):
        raise PrivateStorageError(PrivateStorageViolation.SYMLINK, location, path)
    if not stat.S_ISDIR(status.st_mode):
        raise PrivateStorageError(PrivateStorageViolation.NOT_DIRECTORY, location, path)
    if status.st_uid != os.geteuid():
        raise PrivateStorageError(PrivateStorageViolation.FOREIGN_OWNER, location, path)


def _replaced_during_check(location: PrivateStorageLocation, path: Path) -> PrivateStorageError:
    """The refusal of an entry that another was put in place of while this call checked it."""

    return PrivateStorageError(
        PrivateStorageViolation.UNVERIFIABLE,
        location,
        path,
        detail=_CHANGED_DURING_CHECK,
        replaced=True,
    )


def _require_regular_file(
    status: os.stat_result,
    location: PrivateStorageLocation,
    path: Path,
    *,
    same_as: os.stat_result | None = None,
) -> None:
    if stat.S_ISLNK(status.st_mode):
        raise PrivateStorageError(PrivateStorageViolation.SYMLINK, location, path)
    if not stat.S_ISREG(status.st_mode):
        raise PrivateStorageError(PrivateStorageViolation.NOT_REGULAR_FILE, location, path)
    if same_as is not None and (status.st_dev, status.st_ino) != (
        same_as.st_dev,
        same_as.st_ino,
    ):
        raise _replaced_during_check(location, path)
    if status.st_uid != os.geteuid():
        raise PrivateStorageError(PrivateStorageViolation.FOREIGN_OWNER, location, path)
    if status.st_nlink == 0:
        raise _replaced_during_check(location, path)
    if status.st_nlink != 1:
        raise PrivateStorageError(PrivateStorageViolation.HARD_LINK, location, path)


def _open_no_follow(
    dir_fd: int | None,
    name: str | Path,
    flags: int,
    location: PrivateStorageLocation,
    path: Path,
    *,
    restore_mode: int | None = None,
    denied: str | None = None,
) -> int:
    """Open without following a final link and without blocking on a FIFO.

    With *restore_mode* and a parent descriptor, a directory this call created whose mode
    the umask left without owner access is set to that mode, without following a link,
    and opened once more. Otherwise a permission failure is refused with *denied* as its
    explanation.
    """

    def attempt() -> int:
        try:
            return os.open(
                name,
                flags | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                PRIVATE_FILE_MODE,
                dir_fd=dir_fd,
            )
        except OSError as error:
            if error.errno in _UNOPENABLE_ERRNOS:
                raise _unopenable(dir_fd, name, flags, location, path) from error
            raise

    if denied is None:
        denied = _CREATE_DENIED if flags & os.O_CREAT else _CHECK_DENIED
    try:
        return attempt()
    except PermissionError as error:
        if restore_mode is None or dir_fd is None:
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE, location, path, detail=denied
            ) from error
        parent_fd, mode = dir_fd, restore_mode
    _restore_owner_access(parent_fd, str(name), mode, location, path)
    try:
        return attempt()
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CHECK_DENIED
        ) from error


def _restore_owner_access(
    parent_fd: int, name: str, mode: int, location: PrivateStorageLocation, path: Path
) -> None:
    """Set *name*'s mode without following a link, or refuse where that is impossible."""

    try:
        if _LINK_SAFE_CHMOD:
            os.chmod(name, mode, dir_fd=parent_fd, follow_symlinks=False)
            return
        if _O_PATH is None or not _PROC_SELF_FD.is_dir():
            raise PrivateStorageError(
                PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CANNOT_RESTORE
            )
        # An O_PATH descriptor names the inode itself without needing read access, and
        # its /proc link changes exactly that inode.
        handle = os.open(name, _O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd)
        try:
            if stat.S_ISLNK(os.fstat(handle).st_mode):
                raise PrivateStorageError(PrivateStorageViolation.SYMLINK, location, path)
            os.chmod(_PROC_SELF_FD / str(handle), mode)
        finally:
            os.close(handle)
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CHECK_DENIED
        ) from error


def _unopenable(
    dir_fd: int | None,
    name: str | Path,
    flags: int,
    location: PrivateStorageLocation,
    path: Path,
) -> PrivateStorageError:
    """Classify a no-follow open that failed because of what the entry turned out to be."""

    try:
        status = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    except OSError:
        status = None
    if status is not None and stat.S_ISLNK(status.st_mode):
        return PrivateStorageError(PrivateStorageViolation.SYMLINK, location, path)
    if status is not None and flags & os.O_DIRECTORY and not stat.S_ISDIR(status.st_mode):
        return PrivateStorageError(PrivateStorageViolation.NOT_DIRECTORY, location, path)
    if status is not None and not flags & os.O_DIRECTORY and not stat.S_ISREG(status.st_mode):
        return PrivateStorageError(PrivateStorageViolation.NOT_REGULAR_FILE, location, path)
    return _replaced_during_check(location, path)


def _require_same_object(
    fd: int, expected: os.stat_result, location: PrivateStorageLocation, path: Path
) -> os.stat_result:
    """Refuse a descriptor whose (device, inode) differs from the entry inspected earlier.

    A match does not prove identity: once the inspected entry is unlinked, its inode
    number may be reused immediately (Linux does), so a replacement can match. Callers
    therefore judge owner, type, mode, link count, and ACL again on the returned status
    and descriptor, and this check only turns an observable swap into a clear refusal.
    """

    opened = os.fstat(fd)
    if (opened.st_dev, opened.st_ino) != (expected.st_dev, expected.st_ino):
        raise _replaced_during_check(location, path)
    return opened


def _set_exact_mode(fd: int, mode: int, location: PrivateStorageLocation, path: Path) -> None:
    """Finish an entry this call created at exactly *mode*, through its descriptor."""

    if stat.S_IMODE(os.fstat(fd).st_mode) != mode:
        _change_mode(fd, mode, location, path)


def _remove_shared_access(
    fd: int, opened: os.stat_result, location: PrivateStorageLocation, path: Path
) -> int | None:
    """Remove group and other permission bits, leaving the owner's untouched.

    Returns the mode before the change, or ``None`` when the entry was already owner-only.
    """

    previous = stat.S_IMODE(opened.st_mode)
    if not previous & _SHARED_ACCESS_BITS:
        return None
    _change_mode(fd, previous & ~_SHARED_ACCESS_BITS, location, path)
    return previous


def _change_mode(fd: int, mode: int, location: PrivateStorageLocation, path: Path) -> None:
    try:
        os.fchmod(fd, mode)
    except PermissionError as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_CHECK_DENIED
        ) from error
    if stat.S_IMODE(os.fstat(fd).st_mode) != mode:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_MODES_NOT_KEPT
        )


def _restore_blocking(fd: int, flags: int) -> None:
    if not flags & os.O_NONBLOCK:
        os.set_blocking(fd, True)


# ── macOS extended ACLs ────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _AclEntry:
    """One extended ACL entry: its kind, the principal's GUID, and its rights bits."""

    kind: int
    principal: bytes
    rights: int


class _AclUnverifiable(Exception):
    """An extended ACL could not be read, cleared, or interpreted."""


def _foreign_grants(
    fd: int | None, location: PrivateStorageLocation, path: Path
) -> tuple[_AclEntry, ...]:
    """Return the ACL allow entries that name a principal other than the current user.

    Reads through *fd*, or through *path* without following a final link when *fd* is
    ``None``. Deny entries never grant access and are ignored; an entry of any other
    kind, or an allow entry with a right this module does not know, is refused.
    """

    if not _EXTENDED_ACLS:
        return ()
    try:
        grants: list[_AclEntry] = []
        for entry in _read_acl(fd, path):
            if entry.kind == _ACL_DENY:
                continue
            if entry.kind != _ACL_PERMIT or entry.rights & ~_ACL_KNOWN_RIGHTS:
                raise _AclUnverifiable(f"kind {entry.kind} with rights {entry.rights:#x}")
            if not _is_current_user(entry.principal):
                grants.append(entry)
        return tuple(grants)
    except _AclUnverifiable as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_ACL_UNVERIFIABLE
        ) from error


def _clear_acl(fd: int, location: PrivateStorageLocation, path: Path) -> bool:
    """Remove every extended ACL entry through *fd*; return whether there were any."""

    if not _EXTENDED_ACLS:
        return False
    try:
        if not _read_acl(fd, path):
            return False
        library = _libsystem()
        empty = library.acl_init(0)
        if not empty:
            raise _AclUnverifiable("acl_init failed")
        try:
            ctypes.set_errno(0)
            if library.acl_set_fd_np(fd, empty, _ACL_TYPE_EXTENDED) != 0:
                raise _AclUnverifiable(f"acl_set_fd_np failed with errno {ctypes.get_errno()}")
        finally:
            library.acl_free(empty)
        if _read_acl(fd, path):
            raise _AclUnverifiable("entries remained after clearing")
    except _AclUnverifiable as error:
        raise PrivateStorageError(
            PrivateStorageViolation.UNVERIFIABLE, location, path, detail=_ACL_UNVERIFIABLE
        ) from error
    return True


def _read_acl(fd: int | None, path: Path) -> tuple[_AclEntry, ...]:
    library = _libsystem()
    ctypes.set_errno(0)
    if fd is None:
        handle = library.acl_get_link_np(os.fsencode(path), _ACL_TYPE_EXTENDED)
    else:
        handle = library.acl_get_fd_np(fd, _ACL_TYPE_EXTENDED)
    if not handle:
        failure = ctypes.get_errno()
        if failure == errno.ENOENT:
            return ()
        raise _AclUnverifiable(f"reading the ACL failed with errno {failure}")
    try:
        size = library.acl_size(handle)
        if size < _FILESEC_HEADER.size:
            raise _AclUnverifiable("acl_size failed")
        buffer = ctypes.create_string_buffer(size)
        written = library.acl_copy_ext_native(buffer, handle, size)
    finally:
        library.acl_free(handle)
    if not _FILESEC_HEADER.size <= written <= size:
        raise _AclUnverifiable("acl_copy_ext_native failed")
    return _parse_filesec(buffer.raw[:written])


def _parse_filesec(raw: bytes) -> tuple[_AclEntry, ...]:
    magic, _owner, _group, count, _flags = _FILESEC_HEADER.unpack_from(raw)
    if magic != _KAUTH_FILESEC_MAGIC:
        raise _AclUnverifiable("unexpected ACL format")
    if count == _KAUTH_FILESEC_NOACL:
        return ()
    body = raw[_FILESEC_HEADER.size :]
    if len(body) != count * _FILESEC_ACE.size:
        raise _AclUnverifiable("ACL size does not match its entry count")
    return tuple(
        _AclEntry(kind=flags & _ACL_KIND_MASK, principal=principal, rights=rights)
        for principal, flags, rights in _FILESEC_ACE.iter_unpack(body)
    )


def _is_current_user(principal: bytes) -> bool:
    """Whether an ACL principal GUID is the effective user; an unknown one is not."""

    library = _libsystem()
    uid = os.geteuid()
    own = ctypes.create_string_buffer(_GUID_SIZE)
    if library.mbr_uid_to_uuid(uid, own) == 0 and own.raw == principal:
        return True
    identifier = ctypes.c_uint32()
    identifier_type = ctypes.c_int()
    if library.mbr_uuid_to_id(principal, ctypes.byref(identifier), ctypes.byref(identifier_type)):
        return False
    return identifier_type.value == _ID_TYPE_UID and identifier.value == uid


@functools.cache
def _libsystem() -> ctypes.CDLL:
    try:
        library = ctypes.CDLL(_LIBSYSTEM, use_errno=True)
        signatures: dict[str, tuple[type[object] | None, tuple[type[object], ...]]] = {
            "acl_get_fd_np": (ctypes.c_void_p, (ctypes.c_int, ctypes.c_int)),
            "acl_get_link_np": (ctypes.c_void_p, (ctypes.c_char_p, ctypes.c_int)),
            "acl_size": (ctypes.c_ssize_t, (ctypes.c_void_p,)),
            "acl_copy_ext_native": (
                ctypes.c_ssize_t,
                (ctypes.c_char_p, ctypes.c_void_p, ctypes.c_ssize_t),
            ),
            "acl_init": (ctypes.c_void_p, (ctypes.c_int,)),
            "acl_set_fd_np": (ctypes.c_int, (ctypes.c_int, ctypes.c_void_p, ctypes.c_int)),
            "acl_free": (ctypes.c_int, (ctypes.c_void_p,)),
            "mbr_uid_to_uuid": (ctypes.c_int, (ctypes.c_uint32, ctypes.c_char_p)),
            "mbr_uuid_to_id": (
                ctypes.c_int,
                (ctypes.c_char_p, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_int)),
            ),
        }
        for name, (restype, argtypes) in signatures.items():
            function = getattr(library, name)
            function.restype = restype
            function.argtypes = argtypes
    except (OSError, AttributeError) as error:
        raise _AclUnverifiable("libSystem ACL functions are unavailable") from error
    return library
