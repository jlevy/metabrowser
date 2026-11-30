"""Read a collection from immutable directory content."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Coroutine
from concurrent.futures import TimeoutError as FutureTimeout
from functools import partial
from typing import TYPE_CHECKING, Any, TypedDict, Unpack

from metabrowser.plugin_api import ContentReadError, ContentRef, DirectoryRef, read_content_window

from .indexer import COLLECTION_WORKER

if TYPE_CHECKING:
    from softschema.collection import CollectionFile, CollectionListing, CollectionScan

    from .indexer import CollectionVersion
    from .source import CollectionSource


class _PinnedReader:
    def __init__(self, directory: DirectoryRef) -> None:
        self.directory = directory
        self.loop = asyncio.get_running_loop()
        self.stopped = threading.Event()
        self.refs: dict[str, ContentRef] = {}
        self.identity = json.dumps(
            ["visible-utf8-v1", directory.source_identity, directory.identity],
            separators=(",", ":"),
        )

    def _check_active(self) -> None:
        self.directory.require_active()
        if self.stopped.is_set() or not self.loop.is_running():
            raise asyncio.CancelledError

    async def _list(self, remaining: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        files: list[CollectionFile] = []
        problems: list[dict[str, str]] = []
        todo = [self.directory]
        depth = len(self.directory.parts)
        while todo:
            self._check_active()
            parent = todo.pop()
            if not remaining:
                problems.append({"path": parent.identity, "code": "entry_limit"})
                break
            try:
                listing = await parent.list_entries(max_entries=remaining)
            except ContentReadError:
                parent.require_active()
                problems.append({"path": parent.identity, "code": "directory_unreadable"})
                continue
            remaining -= len(listing.entries)
            directories = []
            for entry in listing.entries:
                name = entry.name
                if name.startswith(b".") or (entry.file is None and entry.directory is None):
                    continue
                try:
                    logical = b"/".join(entry.parts[depth:]).decode("utf-8")
                except UnicodeDecodeError:
                    problems.append({"path": entry.identity, "code": "non_utf8_path"})
                    continue
                if entry.directory is not None:
                    directories.append(entry.directory)
                elif entry.file is not None and name.lower().endswith(
                    (b".md", b".yaml", b".yml", b".json")
                ):
                    if entry.file.stored_size is None:
                        problems.append({"path": logical, "code": "file_unreadable"})
                    else:
                        self.refs[logical] = entry.file
                        files.append(
                            CollectionFile(logical, entry.file.fingerprint, entry.file.stored_size)
                        )
            if not listing.complete:
                problems.append({"path": parent.identity, "code": "entry_limit"})
                break
            todo.extend(reversed(directories))
        self._check_active()
        return CollectionListing(tuple(files), not problems, tuple(problems))

    def _wait[T](self, task: Coroutine[Any, Any, T]) -> T:
        try:
            future = asyncio.run_coroutine_threadsafe(task, self.loop)
        except RuntimeError:
            task.close()
            raise
        try:
            while True:
                self._check_active()
                try:
                    return future.result(timeout=0.25)
                except FutureTimeout:
                    if future.done():
                        return future.result()
        finally:
            future.cancel()

    def list_files(self, *, max_entries: int) -> CollectionListing:
        self._check_active()
        return self._wait(self._list(max_entries))

    async def _read(self, file: CollectionFile, limit: int) -> bytes | None:
        self._check_active()
        try:
            window = await read_content_window(self.refs[file.path], max_bytes=limit)
        except ContentReadError:
            self._check_active()
            return None
        return window.data if not window.has_more and len(window.data) == file.size else None

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        self._check_active()
        return self._wait(self._read(file, max_bytes))


class _ScanLimits(TypedDict, total=False):
    max_entries: int
    max_file_bytes: int
    max_total_bytes: int


async def scan_pinned_collection(
    directory: DirectoryRef,
    *,
    previous: CollectionScan | None = None,
    **limits: Unpack[_ScanLimits],
) -> CollectionScan:
    """Run the synchronous reader while async content reads stay on the owning loop."""
    from softschema.collection import scan_collection_reader

    reader = _PinnedReader(directory)
    try:
        scan = await reader.loop.run_in_executor(
            COLLECTION_WORKER, partial(scan_collection_reader, reader, previous=previous, **limits)
        )
        directory.require_active()
        return scan
    finally:
        reader.stopped.set()


def pinned_table(
    folder: DirectoryRef, version: CollectionVersion, *, root: DirectoryRef
) -> CollectionSource:
    """Project a snapshot in one folder and keep collection-wide references."""
    from .source import CollectionSource

    def source_identity(path: str) -> str:
        identity = root.relative_identity(path.encode())
        if identity is None:
            raise ValueError("record path leaves its collection")
        return identity

    return CollectionSource(
        version,
        identity=("visible-utf8-v1", folder.source_identity, root.identity),
        root_wire=root.identity,
        folder_prefix=b"/".join(folder.parts[len(root.parts) :]).decode("utf-8"),
        source_wire=source_identity,
    )
