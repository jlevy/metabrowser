"""Mtime-keyed in-memory LRU cache for derived file values.

Adapted from kash's ``mtime_cache.py`` (https://github.com/jlevy/kash). Wraps
``cachetools.LRUCache`` keyed by absolute path; each entry stores a
``strif.file_mtime_hash`` fingerprint of ``(name, size, st_mtime_ns)``.

``read()`` returns a :class:`CacheRead` discriminating three outcomes so
callers can distinguish "cache miss, please re-derive" from "file vanished,
do not retry":

- hit:    ``value`` is the cached payload, ``present`` is True
- miss:   ``value`` is None, ``present`` is True (caller re-derives + updates)
- absent: ``value`` is None, ``present`` is False (file gone, caller skips)
"""

from __future__ import annotations

import copy
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cachetools import LRUCache
from strif import file_mtime_hash

LOG = logging.getLogger(__name__)


@dataclass
class CacheStats:
    """In-memory counters for cache operations. Mutable in place by
    design — the cache hot path bumps fields under the cache lock,
    and a frozen dataclass with ``replace`` per increment would force
    an allocation per read/update."""

    hits: int = 0
    misses: int = 0
    updates: int = 0
    deletes: int = 0
    absents: int = 0


@dataclass(frozen=True, slots=True)
class CacheRead[T]:
    """Result of :meth:`MtimeCache.read`. See module docstring."""

    value: T | None = None
    present: bool = True

    @property
    def hit(self) -> bool:
        return self.value is not None and self.present

    @property
    def absent(self) -> bool:
        return not self.present


_ABSENT: CacheRead[Any] = CacheRead(value=None, present=False)
_MISS: CacheRead[Any] = CacheRead(value=None, present=True)


class MtimeCache[T]:
    """In-memory LRU cache with mtime-based invalidation."""

    def __init__(self, max_size: int, name: str, log_freq: int = 500):
        self.cache: LRUCache[str, tuple[str, T]] = LRUCache(maxsize=max_size)
        self.lock = threading.RLock()
        self.stats = CacheStats()
        self.prev_stats = CacheStats()
        self.name = name
        self.log_freq = log_freq

    def _cache_key(self, path: Path, *, variant: str = "") -> str:
        base = str(path.resolve())
        return f"{base}\x00{variant}" if variant else base

    def read(self, path: Path, *, variant: str = "") -> CacheRead[T]:
        """Look up ``path``. Returns a hit, miss, or absent CacheRead.

        The stat runs *outside* :attr:`lock`: on a slow filesystem it can
        block for a long time, and holding the lock across it would
        serialize every concurrent cache read behind that one stat. A hit
        is self-consistent regardless of interleaving — the cached value
        is only returned when it matches the cached fingerprint — and a
        stat that races an :meth:`update` merely degrades to a miss or a
        one-generation-stale-but-consistent hit, which mtime keying
        already tolerates.
        """

        key = self._cache_key(path, variant=variant)
        try:
            mtime_hash = file_mtime_hash(path)
        except FileNotFoundError:
            with self.lock:
                self.log_stats()
                if key in self.cache:
                    del self.cache[key]
                self.stats.absents += 1
            return _ABSENT
        with self.lock:
            self.log_stats()
            cache_entry = self.cache.get(key)
            if cache_entry:
                cached_mtime_hash, cached_value = cache_entry
                if cached_mtime_hash == mtime_hash:
                    self.stats.hits += 1
                    return CacheRead(value=copy.deepcopy(cached_value), present=True)
                del self.cache[key]
            self.stats.misses += 1
        return _MISS

    def update(self, path: Path, value: T, *, variant: str = "") -> None:
        key = self._cache_key(path, variant=variant)
        value = copy.deepcopy(value)
        with self.lock:
            self.log_stats()
            try:
                mtime_hash = file_mtime_hash(path)
            except FileNotFoundError:
                return
            self.cache[key] = (mtime_hash, value)
            self.stats.updates += 1

    def delete(self, path: Path) -> None:
        # An empty cache has nothing to invalidate, and `_cache_key` is `path.resolve()`
        # -- a syscall. Invalidation is driven by paths, not by cache contents, so the
        # overwhelmingly common call is for a path this cache has never held: the cache
        # is an LRU of 256 entries and a tree has hundreds of thousands. Checking first
        # is what keeps a discovery walk from paying one resolve per entry per cache for
        # answers that were never stored.
        #
        # Read outside the lock, deliberately, because `_cache_key` is the syscall and
        # `read` already keeps it off the lock for the same reason. The race that buys
        # is benign: a concurrent `update` between this check and the return leaves an
        # entry undeleted, and entries are keyed by mtime hash, so the next `read`
        # re-stats, compares, and misses. A stale entry is a miss and never a wrong
        # answer -- the same property the whole cache rests on.
        if not self.cache:
            return
        key = self._cache_key(path)
        prefix = f"{key}\x00"
        with self.lock:
            self.log_stats()
            matching = [k for k in self.cache if k == key or k.startswith(prefix)]
            for match_key in matching:
                del self.cache[match_key]
                self.stats.deletes += 1

    def log_stats(self) -> None:
        if self._stats_changed(self.log_freq):
            LOG.debug(
                "%s file cache stats: hits: %s, misses: %s, updates: %s, deletes: %s, absents: %s",
                self.name,
                self.stats.hits,
                self.stats.misses,
                self.stats.updates,
                self.stats.deletes,
                self.stats.absents,
            )
            self.prev_stats = copy.deepcopy(self.stats)

    def _stats_changed(self, threshold: int) -> bool:
        return (
            max(
                self.stats.hits - self.prev_stats.hits,
                self.stats.misses - self.prev_stats.misses,
                self.stats.updates - self.prev_stats.updates,
                self.stats.deletes - self.prev_stats.deletes,
                self.stats.absents - self.prev_stats.absents,
            )
            > threshold
        )
