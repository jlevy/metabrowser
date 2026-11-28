"""Collection input for an immutable, already admitted Git subject."""

from __future__ import annotations

import asyncio
import json
import threading
from functools import partial
from typing import TYPE_CHECKING

from metabrowser.git.process import GitError
from metabrowser.git.tree_source import GitPath, GitRevisionSubject, GitTreeEntry
from metabrowser.source import SourceLease, SourceSession

from .indexer import COLLECTION_WORKER

if TYPE_CHECKING:
    from softschema.collection import CollectionFile, CollectionListing, CollectionScan

    from .indexer import CollectionVersion
    from .source import CollectionSource


def wire_path(logical: str) -> str:
    """Encode a logical collection path without interpreting display or host path syntax."""
    return GitPath(tuple(part.encode() for part in logical.split("/"))).to_wire() if logical else ""


class _PinnedReader:
    def __init__(self, subject: GitRevisionSubject, lease: SourceLease) -> None:
        self.subject = subject
        self.lease = lease
        self.loop = asyncio.get_running_loop()
        self.stopped = threading.Event()
        self.identity = json.dumps(
            ["git-visible-utf8-v1", subject.identity, subject.tree_oid], separators=(",", ":")
        )

    def check_lease(self) -> None:
        if self.stopped.is_set() or not self.lease.held:
            raise asyncio.CancelledError

    async def _list(self, remaining: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        files: list[CollectionFile] = []
        problems: list[dict[str, str]] = []
        todo: list[GitTreeEntry | None] = [None]
        while todo:
            self.check_lease()
            parent = todo.pop()
            path = parent.path if parent is not None else GitPath.root()
            if not remaining:
                problems.append({"path": path.to_wire(), "code": "entry_limit"})
                break
            try:
                children, complete = await self.subject.tree_source.list_tree_prefix(
                    parent, max_entries=remaining
                )
            except GitError:
                problems.append({"path": path.to_wire(), "code": "directory_unreadable"})
                continue
            remaining -= len(children)
            directories: list[GitTreeEntry] = []
            for child in children:
                name = child.path.segments[-1]
                if name.startswith(b".") or child.is_symlink or child.is_gitlink:
                    continue
                try:
                    logical = b"/".join(child.path.segments).decode("utf-8")
                except UnicodeDecodeError:
                    problems.append({"path": child.path.to_wire(), "code": "non_utf8_path"})
                    continue
                if child.is_tree:
                    directories.append(child)
                elif child.mode in ("100644", "100755"):
                    if not name.lower().endswith((b".md", b".yaml", b".yml", b".json")):
                        continue
                    if child.size is None:
                        problems.append({"path": logical, "code": "file_unreadable"})
                    else:
                        files.append(CollectionFile(logical, child.oid, child.size))
            if not complete:
                problems.append({"path": path.to_wire(), "code": "entry_limit"})
                break
            todo.extend(reversed(directories))
        self.check_lease()
        return CollectionListing(tuple(files), not problems, tuple(problems))

    def list_files(self, *, max_entries: int) -> CollectionListing:
        self.check_lease()
        return asyncio.run_coroutine_threadsafe(self._list(max_entries), self.loop).result()

    async def _read(self, file: CollectionFile, limit: int) -> bytes | None:
        self.check_lease()
        if file.size > limit:
            return None
        try:
            data, total = await self.subject.tree_source.read_blob_window(
                file.fingerprint, offset=0, max_bytes=limit
            )
        except GitError:
            return None
        self.check_lease()
        return data if total == file.size and len(data) == total else None

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        self.check_lease()
        return asyncio.run_coroutine_threadsafe(self._read(file, max_bytes), self.loop).result()


async def scan_pinned_collection(
    session: SourceSession,
    *,
    max_entries: int,
    max_file_bytes: int,
    max_total_bytes: int,
    previous: CollectionScan | None = None,
) -> CollectionScan:
    """Scan the captured pin on a worker; its Git batch reads stay on the owning loop."""
    from softschema.collection import scan_collection_reader

    if not isinstance(session.subject, GitRevisionSubject):
        raise ValueError("a pinned collection requires a Git revision")
    reader = _PinnedReader(session.subject, session.lease)
    try:
        # The synchronous scanner waits on Git operations scheduled on this loop.
        # Keep the default executor free for those operations to decode tree objects.
        scan = await reader.loop.run_in_executor(
            COLLECTION_WORKER,
            partial(
                scan_collection_reader,
                reader,
                previous=previous,
                max_entries=max_entries,
                max_file_bytes=max_file_bytes,
                max_total_bytes=max_total_bytes,
            ),
        )
        reader.check_lease()
        return scan
    finally:
        reader.stopped.set()


def pinned_table(
    subject: GitRevisionSubject, folder: GitPath, version: CollectionVersion
) -> CollectionSource:
    """Project a pinned snapshot in the opened folder, keeping collection-wide references."""
    from .source import CollectionSource

    return CollectionSource(
        version,
        identity=("git-visible-utf8-v1", subject.identity, subject.tree_oid),
        root_wire="",
        folder_prefix=b"/".join(folder.segments).decode("utf-8"),
        source_wire=wire_path,
    )
