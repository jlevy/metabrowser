"""Bounded directory operations over a captured content source."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, Protocol

from metabrowser.content_errors import ContentUnavailableError
from metabrowser.source import (
    ContentRef,
    SourceLease,
    SourceSession,
    as_git_revision_subject,
    get_source_session,
)

PathParts = tuple[bytes, ...]


@dataclass(frozen=True, slots=True)
class _DirectoryRecord:
    name: bytes
    kind: Literal["file", "directory", "other"]
    file: ContentRef | None = None
    reader: DirectoryReader | None = field(default=None, repr=False, compare=False)


class DirectoryReader(Protocol):
    def parse(self, identity: str) -> PathParts | None: ...

    def identity(self, parts: PathParts) -> str: ...

    async def lookup(self, parts: PathParts) -> _DirectoryRecord | None: ...

    async def list_entries(
        self, parts: PathParts, max_entries: int
    ) -> tuple[tuple[_DirectoryRecord, ...], bool]: ...


def _relative_parts(base: PathParts, relative: bytes) -> PathParts | None:
    if relative.startswith(b"/") or b"\0" in relative:
        return None
    parts = list(base)
    for name in relative.split(b"/"):
        if name == b"..":
            if not parts:
                return None
            parts.pop()
        elif name and name != b".":
            parts.append(name)
    return tuple(parts)


@dataclass(frozen=True, slots=True)
class DirectoryEntry:
    """One named child or resolved path, with its source-canonical identity."""

    name: bytes
    identity: str
    parts: PathParts
    file: ContentRef | None = None
    directory: DirectoryRef | None = None


@dataclass(frozen=True, slots=True)
class DirectoryListing:
    entries: tuple[DirectoryEntry, ...]
    complete: bool


@dataclass(frozen=True, slots=True)
class DirectoryRef:
    """An opaque directory and a lease on the source that supplied it."""

    parts: PathParts
    _reader: DirectoryReader = field(repr=False, compare=False)
    _session: SourceSession = field(repr=False, compare=False)

    @property
    def identity(self) -> str:
        return self._reader.identity(self.parts)

    @property
    def source_identity(self) -> str:
        return self._session.subject.identity

    @property
    def source_generation(self) -> int:
        return self._session.generation

    @property
    def filesystem_root(self) -> Path | None:
        """The host root, when the source supports filesystem-specific operations."""
        return self._session.subject.filesystem_root

    @property
    def filesystem_path(self) -> Path | None:
        root = self.filesystem_root
        return None if root is None else root.joinpath(*(os.fsdecode(part) for part in self.parts))

    def require_active(self) -> None:
        self._session.lease.require_held()

    async def list_entries(self, *, max_entries: int) -> DirectoryListing:
        """List a bounded prefix of children, counting links and special entries."""
        if max_entries <= 0:
            raise ValueError("directory entry bound must be positive")
        self.require_active()
        records, complete = await self._session.lease.read(
            self._reader.list_entries(self.parts, max_entries)
        )
        return DirectoryListing(
            tuple(self._entry((*self.parts, item.name), item) for item in records), complete
        )

    async def resolve(self, relative: bytes) -> DirectoryEntry | None:
        """Resolve a relative POSIX spelling without following links or leaving the source."""
        self.require_active()
        parts = _relative_parts(self.parts, relative)
        return None if parts is None else await self._lookup(parts)

    async def ancestor(self, depth: int) -> DirectoryRef:
        """Open the ancestor at the given depth from the source root."""
        if not 0 <= depth <= len(self.parts):
            raise ValueError("ancestor depth must be within the directory path")
        result = await self._lookup(self.parts[:depth])
        if result is None or result.directory is None:
            raise ContentUnavailableError(self.identity)
        return result.directory

    def relative_identity(self, relative: bytes) -> str | None:
        """Encode a relative name in this source's wire format without a lookup."""
        parts = _relative_parts(self.parts, relative)
        return None if parts is None else self._reader.identity(parts)

    @asynccontextmanager
    async def detached(self) -> AsyncGenerator[DirectoryRef]:
        """Yield a directory handle that can outlive a request-scoped read's teardown."""
        if not self._session.request_scoped:
            yield self
            return
        pin = as_git_revision_subject(self._session.subject)
        if pin is None:
            detached_session = SourceSession(
                self._session.subject,
                self._session.generation,
                SourceLease(generation=self._session.generation),
                request_scoped=True,
            )
            try:
                reader = self._session.subject.content.directory_reader()
                yield DirectoryRef(self.parts, reader, detached_session)
            finally:
                detached_session.close()
            return
        from metabrowser.git.tree_source import GitRevisionSubject, GitTreeSource

        tree = GitTreeSource(
            target=pin.tree_source.target,
            root_tree_oid=pin.tree_oid,
            max_files=pin.tree_source.max_files,
        )
        if pin.tree_source.shared_root_index is not None:
            tree.share_root_index(pin.tree_source.shared_root_index)
        detached_subject = GitRevisionSubject(
            commit_oid=pin.commit_oid,
            tree_oid=pin.tree_oid,
            content=tree,
            store_identity=pin.store_identity,
            ref=pin.ref,
        )
        detached_session = SourceSession(
            detached_subject,
            self._session.generation,
            SourceLease(generation=self._session.generation),
            request_scoped=True,
        )
        try:
            reader = detached_subject.content.directory_reader()
            yield DirectoryRef(self.parts, reader, detached_session)
        finally:
            detached_session.close()
            await tree.aclose()

    async def _lookup(self, parts: PathParts) -> DirectoryEntry | None:
        self.require_active()
        item = await self._session.lease.read(self._reader.lookup(parts))
        return None if item is None else self._entry(parts, item)

    def _entry(self, parts: PathParts, item: _DirectoryRecord) -> DirectoryEntry:
        return DirectoryEntry(
            item.name,
            self._reader.identity(parts),
            parts,
            file=replace(item.file, lease=self._session.lease) if item.file is not None else None,
            directory=(
                replace(self, parts=parts, _reader=item.reader or self._reader)
                if item.kind == "directory"
                else None
            ),
        )


async def resolve_content_directory(
    identity: str, *, session: SourceSession | None = None
) -> DirectoryRef | None:
    """Open a directory with the same client identity on either content source."""
    session = get_source_session() if session is None else session
    session.lease.require_held()
    reader = session.content.directory_reader()
    parts = reader.parse(identity)
    if parts is None:
        return None
    result = await DirectoryRef(parts, reader, session)._lookup(parts)
    return result.directory if result is not None else None
