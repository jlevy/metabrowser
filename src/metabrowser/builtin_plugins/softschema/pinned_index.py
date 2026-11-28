"""Bounded folder offers and collection indexes for a captured Git revision."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from metabrowser.git.process import GitError
from metabrowser.git.tree_source import GitPath, GitTreeEntry
from metabrowser.table_source import PinnedFolderHandle

from . import offer
from .indexer import INDEX_LIMIT, INDEX_WAIT_SECONDS, CollectionVersion
from .pinned_reader import pinned_table, scan_pinned_collection

if TYPE_CHECKING:
    from metabrowser.source import SourceSession

    from .source import CollectionSource


@dataclass
class _State:
    session: SourceSession
    loop: asyncio.AbstractEventLoop
    scopes: OrderedDict[str, GitTreeEntry | None] = field(default_factory=OrderedDict)
    scans: OrderedDict[str, asyncio.Task[CollectionVersion]] = field(default_factory=OrderedDict)
    refresh: dict[str, float] = field(default_factory=dict)


_state: _State | None = None


def _current(handle: PinnedFolderHandle) -> _State:
    global _state
    handle.session.lease.require_held()
    loop = asyncio.get_running_loop()
    if _state is None or _state.session is not handle.session or _state.loop is not loop:
        if _state is not None:
            for task in _state.scans.values():
                if not task.done() and _state.loop.is_running():
                    _state.loop.call_soon_threadsafe(task.cancel)
        _state = _State(handle.session, loop)
    return _state


def _relative_target(path: GitPath, pointer: str) -> GitPath | None:
    parts = list(path.parent().segments)
    for part in pointer.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part.encode())
    return GitPath(tuple(parts))


async def _scope(handle: PinnedFolderHandle) -> GitTreeEntry | None:
    state = _current(handle)
    folder = handle.entry
    wire = folder.path.to_wire()
    if wire in state.scopes:
        state.scopes.move_to_end(wire)
        return state.scopes[wire]
    tree = handle.subject.tree_source
    remaining = offer.OFFER_ENTRY_LIMIT
    todo = [folder]
    samples = 0
    offered = False
    readable = True
    prefix = folder.path.segments
    while todo and remaining and samples < offer.POINTER_SAMPLE_LIMIT:
        parent = todo.pop(0)
        try:
            entries, _ = await tree.list_tree_prefix(parent, max_entries=remaining)
        except GitError:
            readable = False
            continue
        remaining -= len(entries)
        for entry in entries:
            name = entry.path.segments[-1]
            if name.startswith(b".") or entry.is_symlink or entry.is_gitlink:
                continue
            if entry.is_tree:
                if parent is folder:
                    if name in (b"_schemas", b"schemas"):
                        offered = True
                    todo.append(entry)
                continue
            if not name.endswith((b".md", b".json", b".yaml", b".yml")):
                continue
            try:
                text_name = name.decode()
                suffix = "." + text_name.rsplit(".", 1)[-1]
                data, size = await tree.read_blob_window(
                    entry.oid, offset=0, max_bytes=offer.SNIFF_BYTES
                )
                if not offer.has_schema_marker(suffix, data.removeprefix(b"\xef\xbb\xbf")):
                    continue
                offered = True
                samples += 1
                if len(data) < size <= offer.POINTER_BYTES:
                    data, _ = await tree.read_blob_window(entry.oid, offset=0, max_bytes=size)
                if len(data) == size:
                    pointer = await asyncio.to_thread(
                        offer.relative_schema_pointer, text_name, data
                    )
                    if pointer:
                        target_path = _relative_target(entry.path, pointer)
                        target = await tree.resolve_path(target_path) if target_path else None
                        if target is not None and target.mode in ("100644", "100755"):
                            common = target.path.parent().segments
                            while prefix != common[: len(prefix)]:
                                prefix = prefix[:-1]
            except (GitError, UnicodeError):
                readable = False
            if samples >= offer.POINTER_SAMPLE_LIMIT:
                break
    # The filesystem adapter also ships with SoftSchema 0.10.0. Its reader
    # capability is needed only after discovery identifies a pinned collection.
    # The root's Git wire path can carry arbitrary bytes. Only the selected
    # folder prefix relative to that root becomes a SoftSchema logical string.
    try:
        b"/".join(folder.path.segments[len(prefix) :]).decode("utf-8")
    except UnicodeDecodeError:
        offered = False
    if offered:
        from softschema import collection

        offered = hasattr(collection, "scan_collection_reader")
    # Probe only: no payload scan starts while composing the folder's view list.
    answer = await tree.resolve_path(GitPath(prefix)) if offered else None
    handle.session.lease.require_held()
    if readable:
        state.scopes[wire] = answer
        if len(state.scopes) > 128:
            state.scopes.popitem(last=False)
    return answer


async def offers_pinned(handle: PinnedFolderHandle) -> bool:
    return await _scope(handle) is not None


async def _scan(handle: PinnedFolderHandle, root: GitTreeEntry) -> CollectionVersion:
    try:
        snapshot = await scan_pinned_collection(handle.session, root=root)
    except Exception:
        logging.getLogger(__name__).exception("Pinned collection scan failed")
        return CollectionVersion(indexing=False, failed=True)
    generation = await asyncio.to_thread(
        lambda: hashlib.sha256(snapshot.snapshot_json().encode()).hexdigest()[:24]
    )
    return CollectionVersion(snapshot, generation, indexing=False, cache_available=False)


async def open_pinned(handle: PinnedFolderHandle, wait: bool) -> CollectionSource:
    from metabrowser.table_source import NoTableSourceError

    root = await _scope(handle)
    if root is None:
        raise NoTableSourceError("This folder has no collection table.")
    state = _current(handle)
    key = root.path.to_wire()
    task = state.scans.get(key)
    if task is None or (task.done() and time.monotonic() >= state.refresh.get(key, float("inf"))):
        if key not in state.scans and len(state.scans) >= INDEX_LIMIT:
            old = next((name for name, scan in state.scans.items() if scan.done()), None)
            if old is None:
                return pinned_table(
                    handle.subject, handle.entry.path, CollectionVersion(), root=root.path
                )
            del state.scans[old]
            state.refresh.pop(old, None)
        task = asyncio.create_task(_scan(handle, root))
        state.scans[key] = task
        state.refresh.pop(key, None)
    state.scans.move_to_end(key)
    if wait and not task.done():
        await asyncio.wait({task}, timeout=INDEX_WAIT_SECONDS)
    handle.session.lease.require_held()
    if task.done():
        version = task.result()
        if version.snapshot is None or not version.snapshot.complete:
            state.refresh.setdefault(key, time.monotonic() + 3.0)
    else:
        version = CollectionVersion()
    return pinned_table(handle.subject, handle.entry.path, version, root=root.path)
