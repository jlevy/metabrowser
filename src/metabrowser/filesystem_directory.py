"""Directory reads anchored to a captured filesystem root."""

from __future__ import annotations

import asyncio
import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from metabrowser.content_errors import ContentUnavailableError
from metabrowser.directory_content import PathParts, _DirectoryRecord
from metabrowser.gz_io import ArtifactPath
from metabrowser.inventory_engine.contract import canonical_inventory_path, native_inventory_path
from metabrowser.source import (
    ContentRef,
    ContentStat,
    ContentWindow,
    _filesystem_fingerprint,
    _skip_forward,
)

_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK


def _stamp(status: os.stat_result) -> tuple[int, ...]:
    return (status.st_dev, status.st_ino, status.st_mtime_ns, status.st_ctime_ns, status.st_size)


@dataclass(frozen=True, slots=True)
class FilesystemDirectoryReader:
    root: bytes
    root_identity: tuple[int, int] | None

    def parse(self, identity: str) -> PathParts | None:
        native = native_inventory_path(identity)
        if native is None or canonical_inventory_path(native) != identity:
            return None
        parts = tuple(os.fsencode(native).split(b"/")) if native else ()
        if any(part in (b"", b".", b"..") or b"\0" in part for part in parts):
            return None
        return parts

    def identity(self, parts: PathParts) -> str:
        return canonical_inventory_path(os.fsdecode(b"/".join(parts)))

    @contextmanager
    def directory(self, parts: PathParts) -> Generator[int]:
        fd = os.open("/", _DIRECTORY_FLAGS)
        try:
            for component in self.root.split(b"/")[1:]:
                if component:
                    new = os.open(component, _DIRECTORY_FLAGS, dir_fd=fd)
                    os.close(fd)
                    fd = new
            root = os.fstat(fd)
            if (root.st_dev, root.st_ino) != self.root_identity:
                raise OSError("the served root was replaced")
            for component in parts:
                new = os.open(component, _DIRECTORY_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = new
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def open_regular(self, parts: PathParts) -> Generator[int]:
        """Open a regular file by descriptor under the captured root."""
        if not parts:
            raise FileNotFoundError("empty path")
        with self.directory(parts[:-1]) as directory:
            fd = os.open(parts[-1], _FILE_FLAGS, dir_fd=directory)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("the selected path is not a regular file")
            yield fd
        finally:
            os.close(fd)

    async def lookup(self, parts: PathParts) -> _DirectoryRecord | None:
        return await asyncio.to_thread(self._lookup, parts)

    def _lookup(self, parts: PathParts) -> _DirectoryRecord | None:
        try:
            if not parts:
                with self.directory(()) as _:
                    return _DirectoryRecord(b"", "directory")
            with self.directory(parts[:-1]) as fd:
                status = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
                return self._record(parts, status)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except OSError as exc:
            raise ContentUnavailableError(self.identity(parts)) from exc

    async def list_entries(
        self, parts: PathParts, max_entries: int
    ) -> tuple[tuple[_DirectoryRecord, ...], bool]:
        return await asyncio.to_thread(self._list_entries, parts, max_entries)

    def _list_entries(
        self, parts: PathParts, max_entries: int
    ) -> tuple[tuple[_DirectoryRecord, ...], bool]:
        found = []
        unavailable = False
        try:
            with self.directory(parts) as fd, os.scandir(fd) as entries:
                for entry in entries:
                    if len(found) >= max_entries:
                        return tuple(found), False
                    name = os.fsencode(entry.name)
                    try:
                        status = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        unavailable = True
                        found.append(_DirectoryRecord(name, "other"))
                    else:
                        found.append(self._record((*parts, name), status))
        except OSError as exc:
            raise ContentUnavailableError(self.identity(parts)) from exc
        return tuple(found), not unavailable

    def _record(self, parts: PathParts, status: os.stat_result) -> _DirectoryRecord:
        name = parts[-1]
        if stat.S_ISDIR(status.st_mode):
            return _DirectoryRecord(name, "directory")
        if not stat.S_ISREG(status.st_mode):
            return _DirectoryRecord(name, "other")
        artifact = ArtifactPath(Path(os.fsdecode(name)))
        ref = ContentRef(
            identity=self.identity(parts),
            logical_ext=artifact.logical_ext,
            fingerprint=_filesystem_fingerprint(artifact.disk_path.name, status),
            stored_size=status.st_size,
            reader=_FilesystemDirectoryFile(self, parts, artifact, _stamp(status)),
        )
        return _DirectoryRecord(name, "file", file=ref)


@dataclass(frozen=True, slots=True)
class _FilesystemDirectoryFile:
    backend: FilesystemDirectoryReader
    parts: PathParts
    artifact: ArtifactPath
    stamp: tuple[int, ...]

    @contextmanager
    def _open(self) -> Generator[int]:
        try:
            with self.backend.open_regular(self.parts) as fd:
                if _stamp(os.fstat(fd)) != self.stamp:
                    raise OSError("the listed file changed")
                yield fd
                if _stamp(os.fstat(fd)) != self.stamp:
                    raise OSError("the listed file changed during the read")
        except OSError as exc:
            raise ContentUnavailableError(self.backend.identity(self.parts)) from exc

    async def stat(self) -> ContentStat:
        return await asyncio.to_thread(self._stat)

    def _stat(self) -> ContentStat:
        with self._open() as fd:
            if not self.artifact.is_compressed:
                return ContentStat(size=os.fstat(fd).st_size)
            with (
                os.fdopen(fd, "rb", closefd=False) as source,
                self.artifact.open_binary(source=source) as stream,
            ):
                return ContentStat(
                    size=sum(len(chunk) for chunk in iter(lambda: stream.read(65536), b""))
                )

    async def read_window(self, *, offset: int, max_bytes: int) -> ContentWindow:
        return await asyncio.to_thread(self._read_window, offset, max_bytes)

    def _read_window(self, offset: int, max_bytes: int) -> ContentWindow:
        with (
            self._open() as fd,
            os.fdopen(fd, "rb", closefd=False) as source,
            self.artifact.open_binary(
                source=source, max_output_bytes=offset + max_bytes + 1
            ) as stream,
        ):
            if self.artifact.is_compressed:
                _skip_forward(stream, offset)
            else:
                stream.seek(offset)
            data = stream.read(max_bytes + 1)
        return ContentWindow(data=data[:max_bytes], offset=offset, has_more=len(data) > max_bytes)
