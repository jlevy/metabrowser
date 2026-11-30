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
from metabrowser.plugin_api import ContentReadError, DirectoryRef, read_content_window
from metabrowser.table_source import NoTableSourceError

from . import offer
from .indexer import INDEX_LIMIT, INDEX_WAIT_SECONDS, CollectionVersion
from .pinned_reader import pinned_table, scan_pinned_collection

if TYPE_CHECKING:
    from .source import CollectionSource


@dataclass
class _State:
    generation: int
    loop: asyncio.AbstractEventLoop
    scopes: OrderedDict[str, DirectoryRef | None] = field(default_factory=OrderedDict)
    scans: OrderedDict[str, asyncio.Task[CollectionVersion]] = field(default_factory=OrderedDict)
    refresh: dict[str, float] = field(default_factory=dict)


_state: _State | None = None


def _current(folder: DirectoryRef) -> _State:
    global _state
    folder.require_active()
    loop = asyncio.get_running_loop()
    if _state is None or _state.generation != folder.source_generation or _state.loop is not loop:
        if _state is not None:
            for task in _state.scans.values():
                if not task.done() and _state.loop.is_running():
                    _state.loop.call_soon_threadsafe(task.cancel)
        _state = _State(folder.source_generation, loop)
    return _state


async def _scope(folder: DirectoryRef) -> DirectoryRef | None:
    state = _current(folder)
    wire = folder.identity
    if wire in state.scopes:
        state.scopes.move_to_end(wire)
        return state.scopes[wire]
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
    root = (
        await folder.ancestor(len(prefix))
        if offered and prefix != folder.parts
        else folder
        if offered
        else None
    )
    folder.require_active()
    if readable:
        state.scopes[wire] = root
        if len(state.scopes) > 128:
            state.scopes.popitem(last=False)
    return root


async def offers_pinned(folder: DirectoryRef) -> bool:
    return await _scope(folder) is not None


async def _scan(folder: DirectoryRef, root: DirectoryRef) -> CollectionVersion:
    try:
        snapshot = await scan_pinned_collection(root)
    except SourceChangedError:
        raise
    except Exception:
        folder.require_active()
        logging.getLogger(__name__).exception("Pinned collection scan failed")
        return CollectionVersion(indexing=False, failed=True)
    generation = await asyncio.to_thread(
        lambda: hashlib.sha256(snapshot.snapshot_json().encode()).hexdigest()[:24]
    )
    folder.require_active()
    return CollectionVersion(snapshot, generation, indexing=False, cache_available=False)


def _consume_scan_failure(task: asyncio.Task[CollectionVersion]) -> None:
    # An offer can start a background scan whose requester leaves before it finishes.
    if not task.cancelled():
        task.exception()


async def open_pinned(folder: DirectoryRef, wait: bool) -> CollectionSource:
    root = await _scope(folder)
    if root is None:
        raise NoTableSourceError("This folder has no collection table.")
    state = _current(folder)
    key = root.identity
    task = state.scans.get(key)
    if task is None or (task.done() and time.monotonic() >= state.refresh.get(key, float("inf"))):
        if key not in state.scans and len(state.scans) >= INDEX_LIMIT:
            old = next((name for name, scan in state.scans.items() if scan.done()), None)
            if old is None:
                return pinned_table(folder, CollectionVersion(), root=root)
            del state.scans[old]
            state.refresh.pop(old, None)
        task = asyncio.create_task(_scan(folder, root))
        task.add_done_callback(_consume_scan_failure)
        state.scans[key] = task
        state.refresh.pop(key, None)
    state.scans.move_to_end(key)
    if wait and not task.done():
        await asyncio.wait({task}, timeout=INDEX_WAIT_SECONDS)
    folder.require_active()
    if task.done():
        version = task.result()
        if version.snapshot is None or not version.snapshot.complete:
            state.refresh.setdefault(key, time.monotonic() + 3.0)
    else:
        version = CollectionVersion()
    return pinned_table(folder, version, root=root)
