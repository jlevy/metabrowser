"""Folder offers and collection indexes for immutable directory content."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from metabrowser.content_errors import SourceChangedError
from metabrowser.plugin_api import (
    ContentReadError,
    DirectoryRef,
    read_content_window,
    register_root_callback,
)
from metabrowser.storage_lease import (
    CacheUseScope,
    current_cache_use_scope,
    register_scope_close_callback,
)
from metabrowser.table_source import NoTableSourceError

from . import offer
from .indexer import (
    INDEX_LIMIT,
    INDEX_WAIT_SECONDS,
    CollectionPhase,
    CollectionVersion,
    _snapshot_indices,
)
from .pinned_reader import pinned_table, scan_pinned_collection

if TYPE_CHECKING:
    from .source import CollectionSource


_CacheKey = tuple[str, str]
_SKIP_DIR_BYTES = frozenset(name.encode("utf-8") for name in offer.OFFER_SKIP_DIRS)


class _PinnedProgress:
    """Thread-safe scan progress shared between a pinned scan task and concurrent pollers."""

    __slots__ = ("_files_total", "_lock", "_paths_checked", "_phase", "_records_processed")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._paths_checked = 0
        self._records_processed = 0
        self._files_total = 0
        self._phase: CollectionPhase = "discovering"

    def on_check(self) -> None:
        with self._lock:
            self._paths_checked += 1

    def on_listed(self, total: int, reused: int = 0) -> None:
        with self._lock:
            self._files_total = total
            self._records_processed = reused
            self._phase = "indexing"

    def on_record(self) -> None:
        with self._lock:
            self._records_processed += 1
            if self._phase == "discovering":
                self._phase = "indexing"

    def snapshot(self) -> tuple[int, int, int, CollectionPhase]:
        with self._lock:
            return (
                self._paths_checked,
                self._records_processed,
                self._files_total,
                self._phase,
            )


@dataclass
class _State:
    loop: asyncio.AbstractEventLoop
    scopes: OrderedDict[_CacheKey, int | None] = field(default_factory=OrderedDict)
    scope_scopes: dict[_CacheKey, CacheUseScope] = field(default_factory=dict)
    scans: OrderedDict[_CacheKey, asyncio.Task[CollectionVersion]] = field(
        default_factory=OrderedDict
    )
    refresh: dict[_CacheKey, float] = field(default_factory=dict)
    progress: dict[_CacheKey, _PinnedProgress] = field(default_factory=dict)
    task_scopes: dict[asyncio.Task[CollectionVersion], CacheUseScope] = field(default_factory=dict)


_state: _State | None = None


def _cancel_state_tasks(state: _State, *, scope: CacheUseScope | None = None) -> None:
    def _cancel() -> None:
        if scope is None:
            state.scopes.clear()
            state.scope_scopes.clear()
        else:
            for scope_key in [k for k, sc in state.scope_scopes.items() if sc is scope]:
                state.scopes.pop(scope_key, None)
                state.scope_scopes.pop(scope_key, None)
        for key, task in list(state.scans.items()):
            if scope is not None and state.task_scopes.get(task) is not scope:
                continue
            if not task.done() and not state.loop.is_closed():
                with contextlib.suppress(RuntimeError):
                    task.cancel()
            state.task_scopes.pop(task, None)
            if state.scans.get(key) is task:
                del state.scans[key]
                state.refresh.pop(key, None)
                state.progress.pop(key, None)

    if state.loop.is_closed():
        _cancel()
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is state.loop or not state.loop.is_running():
        _cancel()
    else:
        with contextlib.suppress(RuntimeError):
            state.loop.call_soon_threadsafe(_cancel)


def _reset() -> None:
    global _state
    state = _state
    _state = None
    if state is not None:
        _cancel_state_tasks(state)


def _on_scope_close(scope: CacheUseScope, _released_roots: tuple[tuple[int, int], ...]) -> None:
    state = _state
    if state is not None:
        _cancel_state_tasks(state, scope=scope)


register_root_callback(_reset)
register_scope_close_callback(_on_scope_close)


def _current(folder: DirectoryRef) -> _State:
    global _state
    folder.require_active()
    loop = asyncio.get_running_loop()
    if _state is None or _state.loop is not loop:
        if _state is not None:
            _cancel_state_tasks(_state)
        _state = _State(loop)
    return _state


async def _has_schema_folder(directory: DirectoryRef) -> bool:
    for name in (b"_schemas", b"schemas"):
        try:
            found = await directory.resolve(name)
        except ContentReadError:
            directory.require_active()
            return False
        if found is not None and found.directory is not None:
            return True
    return False


async def _scope(folder: DirectoryRef) -> DirectoryRef | None:
    state = _current(folder)
    key = (folder.source_identity, folder.identity)
    if key in state.scopes:
        state.scopes.move_to_end(key)
        depth = state.scopes[key]
        if depth is None:
            return None
        return folder if depth == len(folder.parts) else await folder.ancestor(depth)

    samples = 0
    reads_left = offer.OFFER_TOTAL_READ_LIMIT
    offered = False
    readable = True
    pointer_found = False
    prefix = folder.parts

    async def inspect_directory(
        parent: DirectoryRef,
        *,
        entry_limit: int,
        depth: int,
        child_queue: list[tuple[DirectoryRef, int]],
        child_cap: int,
    ) -> None:
        nonlocal samples, reads_left, offered, readable, pointer_found, prefix
        try:
            listing = await parent.list_entries(max_entries=entry_limit)
        except ContentReadError:
            folder.require_active()
            readable = False
            return
        queued = 0
        for entry in listing.entries:
            name = entry.name
            if name.startswith(b"."):
                continue
            if entry.directory is not None:
                if (
                    depth < offer.OFFER_MAX_DEPTH
                    and name not in _SKIP_DIR_BYTES
                    and queued < child_cap
                ):
                    child_queue.append((entry.directory, depth + 1))
                    queued += 1
                continue
            ref = entry.file
            if ref is None:
                continue
            try:
                text_name = name.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not offer.is_data_filename(text_name):
                continue
            if reads_left <= 0:
                break
            reads_left -= 1
            try:
                window = await read_content_window(ref, max_bytes=offer.SNIFF_BYTES)
                if not offer.has_schema_marker(
                    ref.logical_ext, window.data.removeprefix(b"\xef\xbb\xbf")
                ):
                    continue
                offered = True
                samples += 1
                is_md = ref.logical_ext.lower() == ".md"
                if window.has_more and (
                    is_md
                    or (ref.stored_size is not None and ref.stored_size <= offer.POINTER_BYTES)
                ):
                    window = await read_content_window(ref, max_bytes=offer.POINTER_BYTES)
                if not window.has_more or is_md:
                    pointer = await asyncio.to_thread(
                        offer.relative_schema_pointer, text_name, window.data
                    )
                    if pointer and not offer.pointer_enters_denied_dir(pointer.split("/")):
                        target = await parent.resolve(pointer.encode("utf-8"))
                        if target is not None and target.file is not None and target.parts:
                            target_parts = [
                                part.decode("utf-8", errors="ignore") for part in target.parts
                            ]
                            if offer.is_schema_filename(
                                target_parts[-1]
                            ) and not offer.pointer_enters_denied_dir(target_parts):
                                pointer_found = True
                                common = target.parts[:-1]
                                while prefix != common[: len(prefix)]:
                                    prefix = prefix[:-1]
            except (ContentReadError, UnicodeError):
                folder.require_active()
                readable = False
            if samples >= offer.POINTER_SAMPLE_LIMIT:
                break

    # Tier 1: direct entries of `folder` (depth 0).
    queue: list[tuple[DirectoryRef, int]] = []
    await inspect_directory(
        folder,
        entry_limit=offer.OFFER_DIRECT_ENTRY_LIMIT,
        depth=0,
        child_queue=queue,
        child_cap=offer.OFFER_CHILD_DIR_SAMPLE,
    )

    # Tier 2: bounded breadth-first sample into child directories up to OFFER_MAX_DEPTH.
    depth2_queued = 0
    while queue and reads_left > 0 and samples < offer.POINTER_SAMPLE_LIMIT:
        parent, dir_depth = queue.pop(0)
        next_queue: list[tuple[DirectoryRef, int]] = []
        await inspect_directory(
            parent,
            entry_limit=offer.OFFER_PER_DIR_ENTRY_LIMIT,
            depth=dir_depth,
            child_queue=next_queue,
            child_cap=max(0, offer.OFFER_CHILD_DIR_SAMPLE - depth2_queued),
        )
        for item in next_queue:
            if depth2_queued >= offer.OFFER_CHILD_DIR_SAMPLE:
                break
            queue.append(item)
            depth2_queued += 1

    # Ancestor `_schemas`/`schemas` hint ONLY after actual records were found.
    if offered and not pointer_found:
        for candidate_depth in range(len(folder.parts), -1, -1):
            candidate = (
                folder
                if candidate_depth == len(folder.parts)
                else await folder.ancestor(candidate_depth)
            )
            if await _has_schema_folder(candidate):
                prefix = candidate.parts
                break

    try:
        b"/".join(folder.parts[len(prefix) :]).decode("utf-8")
    except UnicodeDecodeError:
        offered = False
    depth = len(prefix) if offered else None
    root = (
        await folder.ancestor(depth)
        if depth is not None and depth != len(folder.parts)
        else folder
        if offered
        else None
    )
    folder.require_active()
    if readable:
        state.scopes[key] = depth
        state.scope_scopes[key] = current_cache_use_scope()
        if len(state.scopes) > 128:
            evicted_key, _ = state.scopes.popitem(last=False)
            state.scope_scopes.pop(evicted_key, None)
    return root


async def peek_pinned_scope(
    folder: DirectoryRef,
) -> tuple[DirectoryRef | None, CollectionVersion | None]:
    """Return ``(collection_root, warm_version)`` for a pinned folder without starting a scan."""
    root = await _scope(folder)
    if root is None:
        return None, None
    state = _current(folder)
    key = (folder.source_identity, root.identity)
    task = state.scans.get(key)
    if task is not None and task.done() and not task.cancelled() and task.exception() is None:
        return root, task.result()
    return root, None


async def offers_pinned(folder: DirectoryRef) -> bool:
    return await _scope(folder) is not None


async def _scan(_folder: DirectoryRef, root: DirectoryRef) -> CollectionVersion:
    key = (_folder.source_identity, root.identity)
    tracker = (_state.progress.get(key) if _state is not None else None) or _PinnedProgress()
    async with root.detached() as scan_root:
        try:
            snapshot = await scan_pinned_collection(
                scan_root,
                on_check=tracker.on_check,
                on_listed=tracker.on_listed,
                on_record=tracker.on_record,
            )
        except SourceChangedError:
            raise
        except Exception:
            scan_root.require_active()
            logging.getLogger(__name__).exception("Pinned collection scan failed")
            checked, processed, total, _ = tracker.snapshot()
            return CollectionVersion(
                indexing=False,
                failed=True,
                paths_checked=checked,
                ignore_scope="pinned",
                records_processed=processed,
                files_total=total,
                phase="failed",
            )
        generation = await asyncio.to_thread(
            lambda: hashlib.sha256(snapshot.snapshot_json().encode()).hexdigest()[:24]
        )
        folders, by_path = _snapshot_indices(snapshot)
        scan_root.require_active()
        checked, processed, total, _ = tracker.snapshot()
        return CollectionVersion(
            snapshot,
            generation,
            indexing=False,
            cache_available=False,
            paths_checked=checked,
            ignore_scope="pinned",
            record_folders=folders,
            records_by_path=by_path,
            records_processed=processed,
            files_total=total,
            phase="ready",
        )


def _consume_scan_failure(state: _State, task: asyncio.Task[CollectionVersion]) -> None:
    state.task_scopes.pop(task, None)
    # An offer can start a background scan whose requester leaves before it finishes.
    if not task.cancelled():
        task.exception()


def _in_flight_version(progress: _PinnedProgress | None) -> CollectionVersion:
    if progress is None:
        return CollectionVersion(ignore_scope="pinned", phase="discovering")
    checked, processed, total, phase = progress.snapshot()
    return CollectionVersion(
        paths_checked=checked,
        ignore_scope="pinned",
        records_processed=processed,
        files_total=total,
        phase=phase,
    )


async def open_pinned(folder: DirectoryRef, wait: bool) -> CollectionSource:
    root = await _scope(folder)
    if root is None:
        raise NoTableSourceError("This folder has no collection table.")
    key = (folder.source_identity, root.identity)
    for attempt in range(2):
        state = _current(folder)
        task = state.scans.get(key)
        failed = (
            task is not None and task.done() and (task.cancelled() or task.exception() is not None)
        )
        if (
            task is None
            or failed
            or (task.done() and time.monotonic() >= state.refresh.get(key, float("inf")))
        ):
            if failed and state.scans.get(key) is task:
                del state.scans[key]
                state.refresh.pop(key, None)
                state.progress.pop(key, None)
            if key not in state.scans and len(state.scans) >= INDEX_LIMIT:
                old = next((name for name, scan in state.scans.items() if scan.done()), None)
                if old is None:
                    return pinned_table(folder, CollectionVersion(ignore_scope="pinned"), root=root)
                del state.scans[old]
                state.refresh.pop(old, None)
                state.progress.pop(old, None)
            tracker = _PinnedProgress()
            state.progress[key] = tracker
            task = asyncio.create_task(_scan(folder, root))
            state.task_scopes[task] = current_cache_use_scope()
            task.add_done_callback(lambda done, s=state: _consume_scan_failure(s, done))
            state.scans[key] = task
            state.refresh.pop(key, None)
        state.scans.move_to_end(key)
        if wait and not task.done():
            await asyncio.wait({task}, timeout=INDEX_WAIT_SECONDS)
        folder.require_active()
        if not task.done():
            return pinned_table(folder, _in_flight_version(state.progress.get(key)), root=root)
        if task.cancelled() or task.exception() is not None:
            if state.scans.get(key) is task:
                del state.scans[key]
                state.refresh.pop(key, None)
                state.progress.pop(key, None)
            if attempt == 0 and not current_cache_use_scope().closed:
                continue
            if task.cancelled():
                return pinned_table(folder, CollectionVersion(ignore_scope="pinned"), root=root)
            exc = task.exception()
            assert exc is not None
            raise exc
        version = task.result()
        if version.snapshot is None or not version.snapshot.complete:
            state.refresh.setdefault(key, time.monotonic() + 3.0)
        return pinned_table(folder, version, root=root)
    return pinned_table(folder, CollectionVersion(ignore_scope="pinned"), root=root)
