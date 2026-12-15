"""Descriptor-relative filesystem operations for offline cache maintenance."""

from __future__ import annotations

import ctypes
import functools
import os
import re
import stat
import sys
from collections.abc import Callable, Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from metabrowser.cache.listing import ListingLimitError
from metabrowser.cache.paths import REPOSITORY_GIT
from metabrowser.cache.projection import MAX_DIRECTORY_ENTRIES
from metabrowser.home import (
    _LIBSYSTEM,
    _RENAME_EXCL,
    _RENAME_NOREPLACE,
    PrivateStorageLocation,
    _descriptor_mount_identity,
    _foreign_grants,
    _mount_identity,
    _open_directory_entry,
    _open_file_entry,
    _require_home_argument,
    _verified_directory,
)

# Bound descriptors held by a walk and the work on any one payload. A tree exceeding
# either bound has an unknown size and cannot be removed with this command.
MAX_TREE_DEPTH: Final = 128
MAX_TREE_NODES: Final = 1_000_000
FINDER_METADATA: Final = ".DS_Store"
_FINDER_METADATA_MODE: Final = stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IROTH
_GIT_PACK: Final = re.compile(
    r"pack-(?:[0-9a-f]{40}|[0-9a-f]{64})\.(?:idx|pack|rev|bitmap|mtimes|keep)"
)

type Parts = tuple[str, ...]


class UnsafeCacheTreeError(Exception):
    """A payload cannot be verified within the pinned cache root."""


@dataclass(frozen=True, slots=True)
class Bytes:
    """The two byte counts supplied by stat for regular files."""

    apparent: int = 0
    allocated: int = 0

    def __add__(self, other: Bytes) -> Bytes:
        return Bytes(self.apparent + other.apparent, self.allocated + other.allocated)


def _identity(status: os.stat_result) -> tuple[int, int]:
    return status.st_dev, status.st_ino


def _require_name(name: str) -> None:
    if not name or name in (".", "..") or "/" in name or "\x00" in name:
        raise UnsafeCacheTreeError(f"Invalid cache path component {name!r}.")


@functools.cache
def _atomic_rename() -> tuple[Callable[..., int], int] | None:
    try:
        if sys.platform == "darwin":
            function = ctypes.CDLL(_LIBSYSTEM, use_errno=True).renameatx_np
            flags = _RENAME_EXCL
        elif sys.platform.startswith("linux"):
            function = ctypes.CDLL(None, use_errno=True).renameat2
            flags = _RENAME_NOREPLACE
        else:
            return None
    except (OSError, AttributeError):
        return None
    function.restype = ctypes.c_int
    function.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    return function, flags


def require_atomic_rename() -> None:
    if _atomic_rename() is None:
        raise UnsafeCacheTreeError("This platform cannot detach cache entries atomically.")


def _rename(source_fd: int, source: str, target_fd: int, target: str) -> None:
    rename = _atomic_rename()
    if rename is None:
        raise UnsafeCacheTreeError("This platform cannot detach cache entries atomically.")
    function, flag = rename
    if function(source_fd, os.fsencode(source), target_fd, os.fsencode(target), flag):
        failure = ctypes.get_errno()
        raise OSError(failure, os.strerror(failure))


def _entries(fd: int) -> Generator[str]:
    # A descriptor of its own keeps scandir's offset out of every caller's descriptor.
    scan_fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=fd)
    try:
        with os.scandir(scan_fd) as entries:
            for entry in entries:
                yield entry.name
    finally:
        os.close(scan_fd)


@contextmanager
def pinned_cache(home: Path) -> Generator[CacheTree]:
    _require_home_argument(home)
    with _verified_directory(home, "", shared="refuse", create=False) as (root_fd, _):
        yield CacheTree(home, root_fd)


class CacheTree:
    """Inspect, detach and remove only names beneath one verified cache descriptor."""

    def __init__(self, home: Path, root_fd: int) -> None:
        self.home = home
        self.root_fd = root_fd
        self._root = os.fstat(root_fd)
        mount = _descriptor_mount_identity(root_fd)
        if mount is None or mount[0] != self._root.st_ino:
            raise UnsafeCacheTreeError("Cannot verify the filesystem mount of the cache root.")
        self._mount = mount[1]

    def confirm_root(self) -> None:
        with pinned_cache(self.home) as current:
            if _identity(current._root) != _identity(self._root) or current._mount != self._mount:
                raise UnsafeCacheTreeError("The cache root was replaced during maintenance.")

    def _check_node(
        self,
        parent: int,
        name: str,
        parts: Parts,
        *,
        directory: bool = False,
        link: str | None = None,
    ) -> os.stat_result:
        _require_name(name)
        entry = os.stat(name, dir_fd=parent, follow_symlinks=False)
        mode = entry.st_mode
        if not stat.S_ISDIR(mode) and (
            directory
            or entry.st_nlink != 1
            or (
                not stat.S_ISREG(mode)
                and (
                    not stat.S_ISLNK(mode)
                    or link is None
                    or os.readlink(name, dir_fd=parent) != link
                )
            )
        ):
            raise UnsafeCacheTreeError(f"{_logical(parts)} has an unsafe entry type or link.")
        if entry.st_uid != os.geteuid():
            raise UnsafeCacheTreeError(f"{_logical(parts)} is owned by another user.")
        if entry.st_dev != self._root.st_dev or _mount_identity(parent, name) != (
            entry.st_ino,
            self._mount,
        ):
            raise UnsafeCacheTreeError(
                f"{_logical(parts)} crosses an unverifiable or foreign mount."
            )
        return entry

    def _confirm_open(self, fd: int, before: os.stat_result, parts: Parts) -> None:
        opened = os.fstat(fd)
        if (
            _identity(opened) != _identity(before)
            or _descriptor_mount_identity(fd) != (before.st_ino, self._mount)
            or opened.st_uid != before.st_uid
        ):
            raise UnsafeCacheTreeError(f"{_logical(parts)} was replaced during maintenance.")

    @contextmanager
    def _child(
        self, parent: int, parts: Parts, *, private: bool = True, create: bool = False
    ) -> Generator[int]:
        name = parts[-1]
        _require_name(name)
        if create:
            fd = _open_directory_entry(
                parent, name, self.home.joinpath(*parts), create=True, shared="refuse"
            )
            try:
                before = self._check_node(parent, name, parts, directory=True)
                self._confirm_open(fd, before, parts)
                yield fd
            finally:
                os.close(fd)
            return
        before = self._check_node(parent, name, parts, directory=True)
        if private:
            fd = _open_directory_entry(
                parent, name, self.home.joinpath(*parts), create=False, shared="refuse"
            )
        else:
            fd = os.open(
                name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent
            )
        try:
            self._confirm_open(fd, before, parts)
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def directory(self, parts: Parts) -> Generator[int]:
        if parts:
            with self.directory(parts[:-1]) as parent, self._child(parent, parts) as fd:
                yield fd
        else:
            yield self.root_fd

    def names(self, parts: Parts, *, absent_ok: bool = True) -> tuple[str, ...]:
        names: list[str] = []
        try:
            with self.directory(parts) as fd, closing(_entries(fd)) as entries:
                for name in entries:
                    if len(names) == MAX_DIRECTORY_ENTRIES:
                        raise ListingLimitError(MAX_DIRECTORY_ENTRIES)
                    names.append(name)
        except FileNotFoundError:
            if not absent_ok:
                raise
        return tuple(sorted(names))

    def read_prefix(self, parts: Parts, limit: int, *, private: bool = True) -> bytes:
        with self.directory(parts[:-1]) as parent:
            name = parts[-1]
            before = self._check_node(parent, name, parts)
            if not stat.S_ISREG(before.st_mode):
                raise UnsafeCacheTreeError(f"{_logical(parts)} is not a regular file.")
            fd = self._open_file(parent, parts, private=private)
            try:
                self._confirm_open(fd, before, parts)
                result = bytearray()
                while len(result) < limit:
                    chunk = os.read(fd, limit - len(result))
                    if not chunk:
                        break
                    result.extend(chunk)
                after = self._check_node(parent, name, parts)
                if _identity(after) != _identity(before) or after.st_ctime_ns != before.st_ctime_ns:
                    raise UnsafeCacheTreeError(f"{_logical(parts)} changed while it was read.")
                return bytes(result)
            finally:
                os.close(fd)

    def _open_file(self, parent: int, parts: Parts, *, private: bool) -> int:
        name = parts[-1]
        if private:
            return _open_file_entry(
                parent,
                name,
                os.O_RDONLY | os.O_NONBLOCK,
                self.home.joinpath(*parts),
                shared="refuse",
            )
        return os.open(
            name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent
        )

    def link_target(self, parts: Parts) -> str | None:
        try:
            with self.directory(parts[:-1]) as parent:
                name = parts[-1]
                _require_name(name)
                info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                return os.readlink(name, dir_fd=parent) if stat.S_ISLNK(info.st_mode) else None
        except FileNotFoundError:
            return None

    def finder_metadata(self, parts: Parts) -> Bytes:
        """Validate and size one ordinary Finder file without reading its contents."""

        with self.directory(parts[:-1]) as parent:
            before = self._check_node(parent, parts[-1], parts)
            if parts[-1] != FINDER_METADATA or not stat.S_ISREG(before.st_mode):
                raise UnsafeCacheTreeError(f"{_logical(parts)} is not a Finder metadata file.")
            return self._walk(
                parent,
                parts,
                before,
                [1],
                opaque_at=None,
                links={},
                git_payload=False,
                finder_metadata=parts,
            )

    def measure(
        self,
        parts: Parts,
        *,
        opaque_at: int | None = None,
        links: Mapping[Parts, str] | None = None,
        git_payload: bool = False,
        finder_metadata: Parts | None = None,
    ) -> tuple[os.stat_result, Bytes]:
        with self.directory(parts[:-1]) as parent:
            before = self._check_node(parent, parts[-1], parts, directory=True)
            sizes = self._walk(
                parent,
                parts,
                before,
                [MAX_TREE_NODES],
                opaque_at=opaque_at,
                links=links or {},
                git_payload=git_payload,
                finder_metadata=finder_metadata,
            )
            return before, sizes

    def _walk(
        self,
        parent: int,
        parts: Parts,
        before: os.stat_result,
        budget: list[int],
        *,
        opaque_at: int | None,
        links: Mapping[Parts, str],
        git_payload: bool,
        finder_metadata: Parts | None = None,
        remove: bool = False,
    ) -> Bytes:
        if budget[0] == 0 or len(parts) > MAX_TREE_DEPTH:
            raise UnsafeCacheTreeError(f"{_logical(parts)} exceeds the cache tree scan bound.")
        budget[0] -= 1
        private = opaque_at is None or len(parts) <= opaque_at
        is_directory = stat.S_ISDIR(before.st_mode)
        if opaque_at == len(parts) and not is_directory:
            raise UnsafeCacheTreeError(f"{_logical(parts)} is not a private plugin directory.")
        if is_directory:
            total = Bytes()
            with self._child(parent, parts, private=private) as fd, closing(_entries(fd)) as names:
                self._confirm_open(fd, before, parts)
                for name in names:
                    child = (*parts, name)
                    status = self._check_node(fd, name, child, link=links.get(child))
                    total += self._walk(
                        fd,
                        child,
                        status,
                        budget,
                        opaque_at=opaque_at,
                        links=links,
                        git_payload=git_payload,
                        finder_metadata=finder_metadata,
                        remove=remove,
                    )
        elif stat.S_ISLNK(before.st_mode):
            # The one published overlay link owns no regular-file bytes.
            total = Bytes()
        else:
            if private:
                # Git writes immutable pack data as 0444 despite its private umask.
                # Only allow shared read bits on these files below private parents.
                pack = (
                    git_payload
                    and parts[-4:-1] == (REPOSITORY_GIT, "objects", "pack")
                    and _GIT_PACK.fullmatch(parts[-1]) is not None
                    and not (
                        before.st_mode & (stat.S_IWGRP | stat.S_IXGRP | stat.S_IWOTH | stat.S_IXOTH)
                    )
                )
                # Finder uses ordinary read bits for its bookkeeping at the admitted
                # cache root, sources/, and repos/ directories (including detached
                # cleanup targets). Reject any mode bit outside 0o0644.
                metadata = parts == finder_metadata and not (
                    stat.S_IMODE(before.st_mode) & ~_FINDER_METADATA_MODE
                )
                shared_read = pack or metadata
                fd = self._open_file(parent, parts, private=not shared_read)
                try:
                    self._confirm_open(fd, before, parts)
                    if shared_read:
                        opened = os.fstat(fd)
                        if not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1:
                            raise UnsafeCacheTreeError(
                                f"{_logical(parts)} changed during maintenance."
                            )
                        if metadata and (stat.S_IMODE(opened.st_mode) & ~_FINDER_METADATA_MODE):
                            raise UnsafeCacheTreeError(f"{_logical(parts)} has unsafe permissions.")
                        if pack and (
                            opened.st_mode
                            & (stat.S_IWGRP | stat.S_IXGRP | stat.S_IWOTH | stat.S_IXOTH)
                        ):
                            raise UnsafeCacheTreeError(f"{_logical(parts)} has unsafe permissions.")
                        if _foreign_grants(
                            fd, PrivateStorageLocation.ENTRY, self.home.joinpath(*parts)
                        ):
                            raise UnsafeCacheTreeError(
                                f"{_logical(parts)} has a shared access control list."
                            )
                finally:
                    os.close(fd)
            total = Bytes(before.st_size, before.st_blocks * 512)
        current = self._check_node(parent, parts[-1], parts, link=links.get(parts))
        if _identity(current) != _identity(before) or (
            not (remove and is_directory) and current.st_ctime_ns != before.st_ctime_ns
        ):
            raise UnsafeCacheTreeError(f"{_logical(parts)} changed during maintenance.")
        if remove:
            operation = os.rmdir if is_directory else os.unlink
            operation(parts[-1], dir_fd=parent)
        return total

    def make_directory(self, parts: Parts) -> None:
        with self.directory(parts[:-1]) as parent, self._child(parent, parts, create=True):
            os.fsync(parent)

    def confirm_directory(self, parts: Parts) -> None:
        with self.directory(parts):
            pass

    def is_directory(self, parts: Parts) -> bool:
        with self.directory(parts[:-1]) as parent:
            return stat.S_ISDIR(self._check_node(parent, parts[-1], parts).st_mode)

    def refuse_matching_inodes(
        self, parts: Parts, protected: Mapping[tuple[int, int], str]
    ) -> None:
        """Refuse a possible outside alias to a node inside a selected tree."""

        with self.directory(parts[:-1]) as parent:
            self._refuse_matching_inodes(parent, parts, protected, [MAX_TREE_NODES])

    def _refuse_matching_inodes(
        self,
        parent: int,
        parts: Parts,
        protected: Mapping[tuple[int, int], str],
        remaining: list[int],
    ) -> None:
        if len(parts) > MAX_TREE_DEPTH:
            raise UnsafeCacheTreeError(f"{_logical(parts)} exceeds the protected-path scan bound.")
        before = self._check_node(parent, parts[-1], parts, directory=True)
        if _identity(before) in protected:
            raise UnsafeCacheTreeError(f"{_logical(parts)} aliases {protected[_identity(before)]}.")
        with self._child(parent, parts, private=False) as fd, closing(_entries(fd)) as names:
            self._confirm_open(fd, before, parts)
            for name in names:
                if remaining[0] == 0:
                    raise UnsafeCacheTreeError(
                        f"{_logical(parts)} exceeds the protected-path scan bound."
                    )
                remaining[0] -= 1
                status = os.stat(name, dir_fd=fd, follow_symlinks=False)
                description = protected.get(_identity(status))
                child = (*parts, name)
                if description:
                    raise UnsafeCacheTreeError(f"{_logical(child)} aliases {description}.")
                if stat.S_ISDIR(status.st_mode):
                    self._refuse_matching_inodes(fd, child, protected, remaining)

    def confirm_payload(self, parts: Parts, before: os.stat_result) -> None:
        with self.directory(parts[:-1]) as parent:
            self._confirm_payload_at(parent, parts, before)

    def _confirm_payload_at(self, parent: int, parts: Parts, before: os.stat_result) -> None:
        current = self._check_node(parent, parts[-1], parts, directory=True)
        if _identity(current) != _identity(before) or current.st_ctime_ns != before.st_ctime_ns:
            raise UnsafeCacheTreeError(f"{_logical(parts)} changed after preflight.")

    def detach(self, source: Parts, pending: Parts, before: os.stat_result) -> None:
        with self.directory(source[:-1]) as old, self.directory(pending[:-1]) as new:
            self._confirm_payload_at(old, source, before)
            _rename(old, source[-1], new, pending[-1])
            # An interrupted detach must be durable before any of its contents are freed.
            os.fsync(old)
            os.fsync(new)

    def remove_pending(
        self,
        parts: Parts,
        before: os.stat_result,
        *,
        original: Parts,
        opaque_at: int | None,
        links: Mapping[Parts, str],
        git_payload: bool,
        finder_metadata: Parts | None = None,
    ) -> None:
        try:
            with self.directory(original[:-1]) as old:
                os.fsync(old)
        except FileNotFoundError:
            # A separate whole-cache cleanup may already have detached the old parent.
            os.fsync(self.root_fd)
        with self.directory(parts[:-1]) as parent:
            current = self._check_node(parent, parts[-1], parts)
            if _identity(current) != _identity(before):
                raise UnsafeCacheTreeError(f"{_logical(parts)} was replaced after preflight.")
            # A retry can encounter a detach whose original directory flush was interrupted.
            os.fsync(parent)
            # Remove each verified boundary link before any store record. A crash can
            # only leave a link if the evidence needed to verify it again also survives.
            for link_parts, destination in links.items():
                with self.directory(link_parts[:-1]) as directory:
                    name = link_parts[-1]
                    status = self._check_node(directory, name, link_parts, link=destination)
                    if not stat.S_ISLNK(status.st_mode):
                        raise UnsafeCacheTreeError(
                            f"{_logical(link_parts)} changed after preflight."
                        )
                    os.unlink(name, dir_fd=directory)
                    os.fsync(directory)
            self._walk(
                parent,
                parts,
                current,
                [MAX_TREE_NODES],
                opaque_at=opaque_at,
                links={},
                git_payload=git_payload,
                finder_metadata=finder_metadata,
                remove=True,
            )
            os.fsync(parent)


def _logical(parts: Parts) -> str:
    return repr("/".join(parts))
