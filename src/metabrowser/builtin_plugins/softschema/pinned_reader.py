"""Collection input for an immutable, already admitted Git subject."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Coroutine
from concurrent.futures import TimeoutError as FutureTimeout
from functools import partial
from typing import TYPE_CHECKING, Any, TypedDict, Unpack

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
    def __init__(
        self, subject: GitRevisionSubject, lease: SourceLease, root: GitTreeEntry | None
    ) -> None:
        self.subject = subject
        self.lease = lease
        self.root = root
        self.prefix = len(root.path.segments) if root is not None else 0
        self.loop = asyncio.get_running_loop()
        self.stopped = threading.Event()
        self.identity = json.dumps(
            [
                "git-visible-utf8-v1",
                subject.identity,
                subject.tree_oid,
                root.path.to_wire() if root else "",
            ],
            separators=(",", ":"),
        )

    def check_lease(self) -> None:
        if self.stopped.is_set() or not self.lease.held or not self.loop.is_running():
            raise asyncio.CancelledError

    async def _list(self, remaining: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        files: list[CollectionFile] = []
        problems: list[dict[str, str]] = []
        todo: list[GitTreeEntry | None] = [self.root]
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
                    logical = b"/".join(child.path.segments[self.prefix :]).decode("utf-8")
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

    def _wait[T](self, task: Coroutine[Any, Any, T]) -> T:
        try:
            future = asyncio.run_coroutine_threadsafe(task, self.loop)
        except RuntimeError:
            task.close()
            raise
        try:
            while True:
                self.check_lease()
                try:
                    return future.result(timeout=0.25)
                except FutureTimeout:
                    if future.done():
                        return future.result()
        finally:
            future.cancel()

    def list_files(self, *, max_entries: int) -> CollectionListing:
        self.check_lease()
        return self._wait(self._list(max_entries))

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
        return self._wait(self._read(file, max_bytes))


class _ScanLimits(TypedDict, total=False):
    max_entries: int
    max_file_bytes: int
    max_total_bytes: int


async def scan_pinned_collection(
    session: SourceSession,
    *,
    root: GitTreeEntry | None = None,
    previous: CollectionScan | None = None,
    **limits: Unpack[_ScanLimits],
) -> CollectionScan:
    """Scan the captured pin on a worker; its Git batch reads stay on the owning loop."""
    from softschema.collection import scan_collection_reader

    if not isinstance(session.subject, GitRevisionSubject):
        raise ValueError("a pinned collection requires a Git revision")
    reader = _PinnedReader(session.subject, session.lease, root)
    try:
        # The synchronous scanner waits on Git operations scheduled on this loop.
        # Keep the default executor free for those operations to decode tree objects.
        scan = await reader.loop.run_in_executor(
            COLLECTION_WORKER,
            partial(
                scan_collection_reader,
                reader,
                previous=previous,
                **limits,
            ),
        )
        reader.check_lease()
        return scan
    finally:
        reader.stopped.set()


def pinned_table(
    subject: GitRevisionSubject,
    folder: GitPath,
    version: CollectionVersion,
    *,
    root: GitPath | None = None,
) -> CollectionSource:
    """Project a pinned snapshot in the opened folder, keeping collection-wide references."""
    from .source import CollectionSource

    scope = root or GitPath.root()
    if folder.segments[: len(scope.segments)] != scope.segments:
        raise ValueError("folder is outside its pinned collection")
    prefix = scope.to_wire()
    return CollectionSource(
        version,
        identity=("git-visible-utf8-v1", subject.identity, subject.tree_oid, prefix),
        root_wire=prefix,
        folder_prefix=b"/".join(folder.segments[len(scope.segments) :]).decode("utf-8"),
        source_wire=lambda path: "/".join(filter(None, (prefix, wire_path(path)))),
    )
