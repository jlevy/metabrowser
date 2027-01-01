"""Read a collection from immutable directory content."""

from __future__ import annotations

import asyncio
import contextlib
import json
import posixpath
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import TimeoutError as FutureTimeout
from functools import partial
from typing import TYPE_CHECKING, Any, Final, TypedDict, Unpack

from metabrowser.plugin_api import ContentReadError, ContentRef, DirectoryRef, read_content_window

from . import offer
from .indexer import COLLECTION_WORKER

if TYPE_CHECKING:
    from softschema.collection import CollectionFile, CollectionListing, CollectionScan

    from .indexer import CollectionVersion
    from .source import CollectionSource

# Bounded prefetch and hidden-schema discovery caps.
# Measured 2026-12-31 on 1,021 pinned YAML/MD records with a `.tbd/` dot-directory:
# pre-reading only `SNIFF_BYTES` (4 KiB) first eliminates ~2.2 MiB of wasted reads on
# non-hidden-pointer files while retaining up to 4 MiB of full small-record bytes so
# `read_file` avoids a second Git blob read.
_PREFETCH_TOTAL_MAX_BYTES: Final = 4 * 1024 * 1024
_DISCOVERY_READ_MAX_BYTES: Final = 8 * 1024 * 1024


class _PinnedReader:
    def __init__(
        self,
        directory: DirectoryRef,
        *,
        previous: CollectionScan | None = None,
        on_check: Callable[[], None] | None = None,
        on_listed: Callable[[int, int], None] | None = None,
        on_record: Callable[[], None] | None = None,
    ) -> None:
        self.directory = directory
        self.loop = asyncio.get_running_loop()
        self.stopped = threading.Event()
        self.on_check = on_check
        self.on_listed = on_listed
        self.on_record = on_record
        self.refs: dict[str, ContentRef] = {}
        self._prefetched: dict[str, bytes] = {}
        self._prefetched_bytes = 0
        self.identity = json.dumps(
            ["visible-utf8-v2", directory.source_identity, directory.identity],
            separators=(",", ":"),
        )
        self._prior_stamps: dict[str, str] = {}
        self._prior_schema_refs: dict[str, str] = {}
        if previous is not None:
            known = getattr(previous, "_known_stamps", None)
            if isinstance(known, dict):
                self._prior_stamps = dict(known)
            for rec in previous.records:
                if rec.metadata is not None and rec.metadata.schema_ref:
                    self._prior_schema_refs[rec.path] = rec.metadata.schema_ref

    def _check_active(self) -> None:
        self.directory.require_active()
        if self.stopped.is_set() or self.loop.is_closed() or not self.loop.is_running():
            raise asyncio.CancelledError

    async def _discover_hidden_schemas(
        self,
        files: list[CollectionFile],
        *,
        max_entries: int,
    ) -> None:
        from softschema.collection import CollectionFile

        seen_paths = {item.path for item in files}
        checked_refs: set[tuple[str, str]] = set()
        discovery_bytes = 0
        for item in list(files):
            self._check_active()
            if len(files) >= max_entries or discovery_bytes >= _DISCOVERY_READ_MAX_BYTES:
                break
            if not offer.is_data_filename(item.path):
                continue
            ref: str | None = None
            if self._prior_stamps.get(item.path) == item.fingerprint:
                ref = self._prior_schema_refs.get(item.path)
                if ref is None:
                    continue
            else:
                content_ref = self.refs.get(item.path)
                if content_ref is None:
                    continue
                # Sniff at most `SNIFF_BYTES` (4 KiB) first so ordinary records without a
                # hidden schema pointer never trigger 64 KiB blob reads.
                try:
                    sniff_window = await read_content_window(
                        content_ref, max_bytes=offer.SNIFF_BYTES
                    )
                except ContentReadError:
                    self._check_active()
                    continue
                discovery_bytes += len(sniff_window.data)
                if (
                    not sniff_window.has_more
                    and len(sniff_window.data) == item.size
                    and self._prefetched_bytes + len(sniff_window.data) <= _PREFETCH_TOTAL_MAX_BYTES
                ):
                    self._prefetched[item.path] = sniff_window.data
                    self._prefetched_bytes += len(sniff_window.data)
                if not offer.prefix_may_have_hidden_schema_pointer(sniff_window.data):
                    continue
                raw_data = sniff_window.data
                is_md = item.path.lower().endswith(".md")
                if sniff_window.has_more:
                    if not is_md and item.size > offer.POINTER_BYTES:
                        continue
                    pointer_limit = (
                        offer.POINTER_BYTES if is_md else min(item.size, offer.POINTER_BYTES + 1)
                    )
                    try:
                        full_window = await read_content_window(
                            content_ref, max_bytes=pointer_limit
                        )
                    except ContentReadError:
                        self._check_active()
                        continue
                    discovery_bytes += len(full_window.data)
                    raw_data = full_window.data
                    if (
                        not full_window.has_more
                        and len(full_window.data) == item.size
                        and self._prefetched_bytes + len(full_window.data)
                        <= _PREFETCH_TOTAL_MAX_BYTES
                    ):
                        self._prefetched[item.path] = full_window.data
                        self._prefetched_bytes += len(full_window.data)
                ref = await asyncio.to_thread(
                    offer.relative_schema_pointer, item.path.rsplit("/", 1)[-1], raw_data
                )
            if (
                not ref
                or not offer.pointer_has_hidden_segment(ref)
                or offer.pointer_enters_denied_dir(ref.split("/"))
            ):
                continue
            parent_dir = item.path.rpartition("/")[0]
            pair = (parent_dir, ref)
            if pair in checked_refs:
                continue
            checked_refs.add(pair)
            target_rel = posixpath.normpath(posixpath.join(parent_dir, ref))
            if (
                not target_rel
                or target_rel == ".."
                or target_rel.startswith("../")
                or target_rel in seen_paths
                or offer.pointer_enters_denied_dir(target_rel.split("/"))
                or not offer.is_schema_filename(target_rel.rsplit("/", 1)[-1])
            ):
                continue
            try:
                resolved = await self.directory.resolve(target_rel.encode("utf-8"))
            except (ContentReadError, UnicodeEncodeError):
                self._check_active()
                continue
            if (
                resolved is not None
                and resolved.file is not None
                and resolved.file.stored_size is not None
            ):
                self.refs[target_rel] = resolved.file
                files.append(
                    CollectionFile(target_rel, resolved.file.fingerprint, resolved.file.stored_size)
                )
                seen_paths.add(target_rel)

    async def _list(self, remaining: int) -> CollectionListing:
        from softschema.collection import CollectionFile, CollectionListing

        max_entries = remaining
        files: list[CollectionFile] = []
        problems: list[dict[str, str]] = []
        todo = [self.directory]
        depth = len(self.directory.parts)
        has_hidden_dirs = False
        entry_limit_hit = False
        while todo:
            self._check_active()
            parent = todo.pop()
            if not remaining:
                problems.append({"path": parent.identity, "code": "entry_limit"})
                entry_limit_hit = True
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
                if name.startswith(b"."):
                    if entry.directory is not None:
                        try:
                            text_dir = name.decode("utf-8")
                            if text_dir not in offer.IGNORED_DOT_DIRS:
                                has_hidden_dirs = True
                        except UnicodeDecodeError:
                            pass
                    continue
                if entry.file is None and entry.directory is None:
                    continue
                if self.on_check is not None:
                    self.on_check()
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
                entry_limit_hit = True
                break
            todo.extend(reversed(directories))
        # Only skip hidden-schema discovery on entry-limit exhaustion, not on unrelated
        # non-fatal problems (e.g. an unrelated non-UTF-8 path elsewhere in the tree).
        if not entry_limit_hit and has_hidden_dirs:
            await self._discover_hidden_schemas(files, max_entries=max_entries)
        self._check_active()
        if self.on_listed is not None:
            reused = sum(
                1 for item in files if self._prior_stamps.get(item.path) == item.fingerprint
            )
            self.on_listed(len(files), reused)
        return CollectionListing(tuple(files), not problems, tuple(problems))

    def _wait[T](self, task: Coroutine[Any, Any, T]) -> T:
        try:
            self._check_active()
            future = asyncio.run_coroutine_threadsafe(task, self.loop)
        except BaseException:
            task.close()
            raise
        try:
            while True:
                self._check_active()
                try:
                    return future.result(timeout=0.05)
                except FutureTimeout:
                    if future.done():
                        return future.result()
        finally:
            if not future.done():
                with contextlib.suppress(RuntimeError):
                    future.cancel()

    def list_files(self, *, max_entries: int) -> CollectionListing:
        self._check_active()
        return self._wait(self._list(max_entries))

    async def _read(self, file: CollectionFile, limit: int) -> bytes | None:
        self._check_active()
        cached = self._prefetched.pop(file.path, None)
        if cached is not None:
            self._prefetched_bytes = max(0, self._prefetched_bytes - len(cached))
            return cached if len(cached) <= limit and len(cached) == file.size else None
        try:
            window = await read_content_window(self.refs[file.path], max_bytes=limit)
        except ContentReadError:
            self._check_active()
            return None
        return window.data if not window.has_more and len(window.data) == file.size else None

    def read_file(self, file: CollectionFile, *, max_bytes: int) -> bytes | None:
        self._check_active()
        if self.on_record is not None:
            self.on_record()
        return self._wait(self._read(file, max_bytes))


class _ScanLimits(TypedDict, total=False):
    max_entries: int
    max_file_bytes: int
    max_total_bytes: int


async def scan_pinned_collection(
    directory: DirectoryRef,
    *,
    previous: CollectionScan | None = None,
    on_check: Callable[[], None] | None = None,
    on_listed: Callable[[int, int], None] | None = None,
    on_record: Callable[[], None] | None = None,
    **limits: Unpack[_ScanLimits],
) -> CollectionScan:
    """Run the synchronous reader while async content reads stay on the owning loop."""
    from softschema.collection import scan_collection_reader

    reader = _PinnedReader(
        directory,
        previous=previous,
        on_check=on_check,
        on_listed=on_listed,
        on_record=on_record,
    )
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
        identity=("visible-utf8-v2", folder.source_identity, root.identity),
        root_wire=root.identity,
        folder_prefix=b"/".join(folder.parts[len(root.parts) :]).decode("utf-8"),
        source_wire=source_identity,
    )
