"""Private disk cache directory and bounded in-memory projection cache for Code Analysis.

``fdu`` content-analysis sidecars live under ``plugin_cache_directory("code-analysis") / "fdu"``
(owner-only ``0700``). If no private cache directory can be opened, callers degrade cleanly
to ``--cache=off`` rather than failing requests.

Normalized ``/report``, ``/graph``, and ``/history`` HTTP projections — plus the shared
repo-wide parsed Git commit stream — are kept in bounded :class:`ProgressiveCache` LRUs
with per-key single-flight deduplication and cleared automatically whenever the served
root changes.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from metabrowser.plugin_api import (
    PluginCacheUnavailableError,
    ProgressiveCache,
    plugin_cache_directory,
    register_root_callback,
)

if TYPE_CHECKING:
    from metabrowser.builtin_plugins.code_analysis.git_history import RawRepoHistory

# Measured 2026-12-30 on the Metabrowser repository: a normalized 11-view report projection
# is ~120–260 KiB and a 500-file graph projection is ~180–350 KiB. Keeping 32 entries caps
# resident memory under ~10 MiB while keeping recently visited subfolders warm for 5 minutes
# across tab/folder switches (invalidated immediately on explicit `fresh=True` or root change).
PROJECTION_CACHE_MAX_ENTRIES: Final[int] = 32
PROJECTION_CACHE_TTL_S: Final[float] = 300.0

# Commit history at a given `(repo_root, head_sha)` is immutable, so both the shared raw
# commit stream and its sliced projections stay warm for an hour (automatically superseded
# whenever `HEAD` moves or `fresh=True` is requested).
HISTORY_CACHE_TTL_S: Final[float] = 3600.0
RAW_HISTORY_CACHE_MAX_ENTRIES: Final[int] = 8

# Thin alias preserved for callers importing `ProjectionCache` from this module.
ProjectionCache = ProgressiveCache

_FDU_CACHE_SENTINEL: Final = object()
_fdu_cache_dir: Path | None | object = _FDU_CACHE_SENTINEL
_history_cache_dir: Path | None | object = _FDU_CACHE_SENTINEL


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


def resolve_history_cache_dir() -> Path | None:
    """Return the owner-only compressed Git history cache directory, or ``None``.

    Blocking: run off the event loop via :func:`asyncio.to_thread` on request paths.
    """
    global _history_cache_dir
    if _history_cache_dir is not _FDU_CACHE_SENTINEL:
        assert _history_cache_dir is None or isinstance(_history_cache_dir, Path)
        return _history_cache_dir
    try:
        base = plugin_cache_directory("code-analysis")
        hist_dir = base / "history"
        hist_dir.mkdir(mode=0o700, exist_ok=True)
    except (PluginCacheUnavailableError, OSError):
        _history_cache_dir = None
        return None
    _history_cache_dir = hist_dir
    return hist_dir


report_cache: ProgressiveCache[dict[str, object]] = ProgressiveCache(
    max_entries=PROJECTION_CACHE_MAX_ENTRIES,
    ttl_s=PROJECTION_CACHE_TTL_S,
    cancel_when_orphaned=True,
)
graph_cache: ProgressiveCache[dict[str, object]] = ProgressiveCache(
    max_entries=PROJECTION_CACHE_MAX_ENTRIES,
    ttl_s=PROJECTION_CACHE_TTL_S,
    cancel_when_orphaned=True,
)
history_cache: ProgressiveCache[dict[str, object]] = ProgressiveCache(
    max_entries=PROJECTION_CACHE_MAX_ENTRIES,
    ttl_s=HISTORY_CACHE_TTL_S,
    cancel_when_orphaned=True,
)
raw_history_cache: ProgressiveCache[RawRepoHistory] = ProgressiveCache(
    max_entries=RAW_HISTORY_CACHE_MAX_ENTRIES,
    ttl_s=HISTORY_CACHE_TTL_S,
    cancel_when_orphaned=True,
)


def forget_code_analysis_caches() -> None:
    """Clear all in-memory report/graph/history projections and the resolved disk cache path."""
    global _fdu_cache_dir, _history_cache_dir
    report_cache.clear()
    graph_cache.clear()
    history_cache.clear()
    raw_history_cache.clear()
    _fdu_cache_dir = _FDU_CACHE_SENTINEL
    _history_cache_dir = _FDU_CACHE_SENTINEL


register_root_callback(forget_code_analysis_caches)


__all__ = [
    "HISTORY_CACHE_TTL_S",
    "PROJECTION_CACHE_MAX_ENTRIES",
    "PROJECTION_CACHE_TTL_S",
    "RAW_HISTORY_CACHE_MAX_ENTRIES",
    "ProjectionCache",
    "forget_code_analysis_caches",
    "graph_cache",
    "history_cache",
    "raw_history_cache",
    "report_cache",
    "resolve_fdu_cache_dir",
    "resolve_history_cache_dir",
]
