"""Folder offers and collection indexes for immutable directory content."""

from __future__ import annotations

import asyncio
import hashlib
import logging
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
from .indexer import INDEX_LIMIT, INDEX_WAIT_SECONDS, CollectionVersion
from .pinned_reader import pinned_table, scan_pinned_collection

if TYPE_CHECKING:
    from .source import CollectionSource


_CacheKey = tuple[str, str]


@dataclass
class _State:
    loop: asyncio.AbstractEventLoop
    scopes: OrderedDict[_CacheKey, int | None] = field(default_factory=OrderedDict)
    scans: OrderedDict[_CacheKey, asyncio.Task[CollectionVersion]] = field(
        default_factory=OrderedDict
    )
    refresh: dict[_CacheKey, float] = field(default_factory=dict)
    task_scopes: dict[asyncio.Task[CollectionVersion], CacheUseScope] = field(default_factory=dict)


_state: _State | None = None


def _cancel_state_tasks(state: _State, *, scope: CacheUseScope | None = None) -> None:
    def _cancel() -> None:
        for key, task in list(state.scans.items()):
            if scope is not None and state.task_scopes.get(task) is not scope:
                continue
            if not task.done():
                task.cancel()
            state.task_scopes.pop(task, None)
            if state.scans.get(key) is task:
                del state.scans[key]
                state.refresh.pop(key, None)

    if state.loop.is_closed():
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is state.loop or not state.loop.is_running():
        _cancel()
    else:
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


async def _scope(folder: DirectoryRef) -> DirectoryRef | None:
    state = _current(folder)
    key = (folder.source_identity, folder.identity)
    if key in state.scopes:
        state.scopes.move_to_end(key)
        depth = state.scopes[key]
        if depth is None:
            return None
        return folder if depth == len(folder.parts) else await folder.ancestor(depth)
    remaining = offer.OFFER_ENTRY_LIMIT
    todo = [folder]
    samples = 0
    offered = False
    readable = True
    prefix = folder.parts
    while todo and remaining and samples < offer.POINTER_SAMPLE_LIMIT:
        parent = todo.pop(0)
        try:
            listing = await parent.list_entries(max_entries=remaining)
        except ContentReadError:
            folder.require_active()
            readable = False
            continue
        remaining -= len(listing.entries)
        for entry in listing.entries:
            name = entry.name
            if name.startswith(b"."):
                continue
            if entry.directory is not None:
                if parent is folder:
                    if name in (b"_schemas", b"schemas"):
                        offered = True
                    todo.append(entry.directory)
                continue
            ref = entry.file
            if ref is None or not name.endswith((b".md", b".json", b".yaml", b".yml")):
                continue
            try:
                text_name = name.decode()
                window = await read_content_window(ref, max_bytes=offer.SNIFF_BYTES)
                if not offer.has_schema_marker(
                    ref.logical_ext, window.data.removeprefix(b"\xef\xbb\xbf")
                ):
                    continue
                offered = True
                samples += 1
                if (
                    window.has_more
                    and ref.stored_size is not None
                    and ref.stored_size <= offer.POINTER_BYTES
                ):
                    window = await read_content_window(ref, max_bytes=offer.POINTER_BYTES)
                if not window.has_more:
                    pointer = await asyncio.to_thread(
                        offer.relative_schema_pointer, text_name, window.data
                    )
                    if pointer:
                        target = await parent.resolve(pointer.encode())
                        if target is not None and target.file is not None:
                            common = target.parts[:-1]
                            while prefix != common[: len(prefix)]:
                                prefix = prefix[:-1]
            except (ContentReadError, UnicodeError):
                folder.require_active()
                readable = False
            if samples >= offer.POINTER_SAMPLE_LIMIT:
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
        if len(state.scopes) > 128:
            state.scopes.popitem(last=False)
    return root


async def offers_pinned(folder: DirectoryRef) -> bool:
    return await _scope(folder) is not None


async def _scan(_folder: DirectoryRef, root: DirectoryRef) -> CollectionVersion:
    async with root.detached() as scan_root:
        try:
            snapshot = await scan_pinned_collection(scan_root)
        except SourceChangedError:
            raise
        except Exception:
            scan_root.require_active()
            logging.getLogger(__name__).exception("Pinned collection scan failed")
            return CollectionVersion(indexing=False, failed=True)
        generation = await asyncio.to_thread(
            lambda: hashlib.sha256(snapshot.snapshot_json().encode()).hexdigest()[:24]
        )
        scan_root.require_active()
        return CollectionVersion(snapshot, generation, indexing=False, cache_available=False)


def _consume_scan_failure(state: _State, task: asyncio.Task[CollectionVersion]) -> None:
    state.task_scopes.pop(task, None)
    # An offer can start a background scan whose requester leaves before it finishes.
    if not task.cancelled():
        task.exception()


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
            if key not in state.scans and len(state.scans) >= INDEX_LIMIT:
                old = next((name for name, scan in state.scans.items() if scan.done()), None)
                if old is None:
                    return pinned_table(folder, CollectionVersion(), root=root)
                del state.scans[old]
                state.refresh.pop(old, None)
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
            return pinned_table(folder, CollectionVersion(), root=root)
        if task.cancelled() or task.exception() is not None:
            if state.scans.get(key) is task:
                del state.scans[key]
                state.refresh.pop(key, None)
            if attempt == 0:
                continue
            if task.cancelled():
                return pinned_table(folder, CollectionVersion(), root=root)
            exc = task.exception()
            assert exc is not None
            raise exc
        version = task.result()
        if version.snapshot is None or not version.snapshot.complete:
            state.refresh.setdefault(key, time.monotonic() + 3.0)
        return pinned_table(folder, version, root=root)
    return pinned_table(folder, CollectionVersion(), root=root)
