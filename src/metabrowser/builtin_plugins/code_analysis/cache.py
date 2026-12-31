"""Private disk cache directory and bounded in-memory projection cache for Code Analysis.

``fdu`` content-analysis sidecars live under ``plugin_cache_directory("code-analysis") / "fdu"``
(owner-only ``0700``). If no private cache directory can be opened, callers degrade cleanly
to ``--cache=off`` rather than failing requests.

Normalized ``/report`` and ``/graph`` HTTP projections are kept in a small in-memory LRU
with per-key single-flight deduplication and cleared automatically whenever the served root
changes.
"""

from __future__ import annotations

import asyncio
import functools
import time
from collections import OrderedDict
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any, Final

from metabrowser.plugin_api import (
    PluginCacheUnavailableError,
    plugin_cache_directory,
    register_root_callback,
)

# Measured 2026-12-30 on the Metabrowser repository: a normalized 11-view report projection
# is ~120–260 KiB and a 500-file graph projection is ~180–350 KiB. Keeping 16 entries caps
# resident memory under ~5 MiB while covering rapid tab switches and ignored-mode toggles.
PROJECTION_CACHE_MAX_ENTRIES: Final[int] = 16
PROJECTION_CACHE_TTL_S: Final[float] = 30.0

_FDU_CACHE_SENTINEL: Final = object()
_fdu_cache_dir: Path | None | object = _FDU_CACHE_SENTINEL


def resolve_fdu_cache_dir() -> Path | None:
    """Return the owner-only ``fdu`` sidecar directory, or ``None`` if unavailable.

    Blocking: run off the event loop via :func:`asyncio.to_thread` on request paths.
    """
    global _fdu_cache_dir
    if _fdu_cache_dir is not _FDU_CACHE_SENTINEL:
        assert _fdu_cache_dir is None or isinstance(_fdu_cache_dir, Path)
        return _fdu_cache_dir
    try:
        base = plugin_cache_directory("code-analysis")
        fdu_dir = base / "fdu"
        fdu_dir.mkdir(mode=0o700, exist_ok=True)
    except (PluginCacheUnavailableError, OSError):
        _fdu_cache_dir = None
        return None
    _fdu_cache_dir = fdu_dir
    return fdu_dir


class _ProjectionFlight[T]:
    """One scan, possibly queued behind the scan it supersedes."""

    def __init__(
        self,
        compute: Callable[[], Coroutine[Any, Any, T]],
        previous: asyncio.Task[T] | None,
    ) -> None:
        self.started = False

        async def run() -> T:
            if previous is not None:
                # Serialize scans for a key even if the earlier scan fails.
                await asyncio.wait((previous,))
            self.started = True
            return await compute()

        self.task = asyncio.create_task(run())


class ProjectionCache[T]:
    """Bounded TTL LRU cache with per-key single-flight async deduplication."""

    def __init__(
        self,
        *,
        max_entries: int = PROJECTION_CACHE_MAX_ENTRIES,
        ttl_s: float = PROJECTION_CACHE_TTL_S,
    ) -> None:
        self._max_entries = max_entries
        self._ttl_s = ttl_s
        self._items: OrderedDict[tuple[object, ...], tuple[float, T]] = OrderedDict()
        self._in_flight: dict[tuple[object, ...], _ProjectionFlight[T]] = {}

    def get(self, key: tuple[object, ...]) -> T | None:
        """Return a fresh cached value for *key*, or ``None``."""
        entry = self._items.get(key)
        if entry is None:
            return None
        stamped_at, value = entry
        if time.monotonic() - stamped_at >= self._ttl_s:
            self._items.pop(key, None)
            return None
        self._items.move_to_end(key)
        return value

    def put(self, key: tuple[object, ...], value: T) -> None:
        """Insert *value* at the MRU end, evicting the oldest entry past capacity."""
        self._items[key] = (time.monotonic(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max_entries:
            self._items.popitem(last=False)

    async def get_or_compute(
        self,
        key: tuple[object, ...],
        compute: Callable[[], Coroutine[Any, Any, T]],
        *,
        fresh: bool = False,
    ) -> T:
        """Return cached *key* or coalesce concurrent computations into one task."""
        if not fresh:
            cached = self.get(key)
            if cached is not None:
                return cached
        else:
            self._items.pop(key, None)

        flight = self._in_flight.get(key)
        # A running scan may have read a file before the edit that prompted Refresh.
        # Publish its successor immediately so all readers share the queued scan.
        if flight is None or (fresh and flight.started):
            flight = _ProjectionFlight(compute, flight.task if flight else None)
            self._in_flight[key] = flight
            flight.task.add_done_callback(functools.partial(self._finished, key))
        # A disconnect cancels only this wait. As in ComparisonCache, wait() leaves
        # exception retrieval to the callback even when every reader disconnects.
        await asyncio.wait((flight.task,))
        return flight.task.result()

    def _finished(self, key: tuple[object, ...], task: asyncio.Task[T]) -> None:
        # Both clear() and Refresh retire the previous task's right to publish.
        flight = self._in_flight.get(key)
        current = flight is not None and flight.task is task
        if not task.cancelled() and task.exception() is None and current:
            self.put(key, task.result())
        if current:
            del self._in_flight[key]

    def clear(self) -> None:
        """Drop all cached projections (in-flight tasks finish cleanly without leaking)."""
        self._items.clear()
        self._in_flight.clear()


report_cache: ProjectionCache[dict[str, object]] = ProjectionCache()
graph_cache: ProjectionCache[dict[str, object]] = ProjectionCache()
history_cache: ProjectionCache[dict[str, object]] = ProjectionCache()


def forget_code_analysis_caches() -> None:
    """Clear all in-memory report/graph/history projections and the resolved disk cache path."""
    global _fdu_cache_dir
    report_cache.clear()
    graph_cache.clear()
    history_cache.clear()
    _fdu_cache_dir = _FDU_CACHE_SENTINEL


register_root_callback(forget_code_analysis_caches)


__all__ = [
    "PROJECTION_CACHE_MAX_ENTRIES",
    "PROJECTION_CACHE_TTL_S",
    "ProjectionCache",
    "forget_code_analysis_caches",
    "graph_cache",
    "history_cache",
    "report_cache",
    "resolve_fdu_cache_dir",
]
