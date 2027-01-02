"""Priority-tiered background session monitor with scope-multiplexed watches and coalesced pushes.

Browser views (Agents overview, Session list, Session, Conversation, and expanded nested
subagents) register lightweight watch leases through ``POST /api/plugin/agents/watch``.
Multiple tabs or subagent cards watching the same home or session collapse to a single
deduplicated scope entry with per-client lease refcounting, and expired or unwatched scopes
perform zero background work.

While at least one watch is active, one daemon worker (wrapped in ``bound_cache_worker``
and guarded by a monotonic worker epoch) runs two priority-tiered lanes:

- **Hot lane** (:data:`HOT_TICK_SECONDS` cadence): checks watched session files and live
  sessions inside watched homes, advancing their WAL ledger checkpoints by ``O(delta)``
  bytes (:meth:`.ledger.AgentLedger.ingest_jsonl_append` for JSONL providers, or adaptive
  single-document replacement for Gemini CLI chats) and updating each grown session in
  O(1) via :meth:`.catalog.HomeCatalog.update_session_from_file` (falling back to a normal
  duty-cycled refresh only for unmapped files, never forcing full-home rescans).
- **Cold lane** (interleaved after hot work, yielding the GIL via
  :func:`.catalog.cooperative_pause`):
  maintains a per-home ``discovery_revision``-keyed queue built once from
  :meth:`.ledger.AgentLedger.all_source_checkpoints`, incrementally backfilling unindexed
  historical transcript slices within :data:`COLD_FILES_PER_TICK` and
  :data:`COLD_SLICE_BYTES`, re-queueing multi-slice files until complete, and performing
  zero ``lstat`` or SQLite queries once a home is caught up.

Only when a scope's observed catalog revision, live set, watched file stat, or usage
facts actually move does the monitor publish a coalesced ``plugin.event``
(``plugin="agents", topic="update"``) with explicit ``catalog_changed``,
``live_changed``, ``file_changed``, and ``facts_delta`` signals rate-limited to at most
once per :data:`PUSH_COALESCE_SECONDS` per scope.
"""

from __future__ import annotations

import logging
import os
import stat
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal

from metabrowser.plugin_api import (
    bound_cache_worker,
    publish_plugin_event,
    register_root_callback,
)

from . import catalog as catalogs
from .homes import is_within
from .model import Agent, Home, LiveSession
from .providers import PROVIDERS
from .store import _home_relative

_LOG = logging.getLogger(__name__)

# Hot-lane cadence: balances soft real-time updates (<= 1-2 s write-to-paint) against
# steady-state stat/fstat overhead on multi-home desktops.
HOT_TICK_SECONDS: Final = 1.0

# Coalescing floor for SSE `plugin.event` pushes per watch scope (at most 1/s).
PUSH_COALESCE_SECONDS: Final = 1.0

# Default and bounded idle TTLs for client watch leases. Unrenewed leases expire
# automatically so closed tabs or collapsed subagents consume zero background CPU.
DEFAULT_WATCH_TTL_SECONDS: Final = 30.0
MIN_WATCH_TTL_SECONDS: Final = 5.0
MAX_WATCH_TTL_SECONDS: Final = 120.0

# Hard ceiling on simultaneous registered scopes and per-scope leases.
MAX_ACTIVE_WATCHES: Final = 256
MAX_LEASES_PER_WATCH: Final = 64

# How long the worker stays alive after the last watch expires before exiting cleanly.
IDLE_EXIT_SECONDS: Final = 5.0

# Cold-lane per-tick bounds: at most 4 historical files and 512 KiB per file per tick,
# yielding the GIL between every file so interactive routes never starve.
COLD_FILES_PER_TICK: Final = 4
COLD_SLICE_BYTES: Final = 512 * 1024

# Upper bound on in-memory file signature / adaptive-cadence caches so long-running
# servers over large homes never grow memory without bound.
MAX_TRACKED_FILES: Final = 4096

# Gemini CLI chats are rewritten as single JSON documents rather than appended JSONL.
# Above 4 MiB, step down re-parse frequency from HOT_TICK_SECONDS to GEMINI_LARGE_CADENCE_SECONDS
# so large JSON decodes never contend with interactive request handlers.
GEMINI_LARGE_BYTES: Final = 4 * 1024 * 1024
GEMINI_LARGE_CADENCE_SECONDS: Final = 3.0

DEFAULT_LEASE_ID: Final = "default"

ScopeKind = Literal["home", "session"]
_StatSig = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class WatchKey:
    """Canonical deduplication key for one monitored scope."""

    kind: ScopeKind
    folder: str
    agent: Agent | None = None
    session_id: str | None = None
    path: str | None = None


@dataclass(slots=True)
class _WatchEntry:
    key: WatchKey
    homes: tuple[Home, ...]
    target_path: Path | None
    leases: dict[str, float] = field(default_factory=dict)
    last_revs: tuple[tuple[str, int, str], ...] | None = None
    last_live: tuple[object, ...] | None = None
    last_file_sig: _StatSig | None = None
    initialized: bool = False
    last_pushed_at: float = 0.0
    pending_facts: int = 0
    pending_catalog: bool = False
    pending_live: bool = False
    pending_file: bool = False


@dataclass(frozen=True, slots=True)
class _WatchSnapshot:
    key: WatchKey
    homes: tuple[Home, ...]
    target_path: Path | None


@dataclass(slots=True)
class _ColdHomeQueue:
    discovery_revision: int
    pending: deque[Path]


def _lru_put[V](
    table: OrderedDict[str, V], key: str, value: V, limit: int = MAX_TRACKED_FILES
) -> None:
    table[key] = value
    table.move_to_end(key)
    while len(table) > limit:
        table.popitem(last=False)


class SessionMonitor:
    """In-memory coordinator for watched agent homes and active sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._tick_lock = threading.Lock()
        self._watches: dict[WatchKey, _WatchEntry] = {}
        self._gemini_last_read: OrderedDict[str, float] = OrderedDict()
        self._file_sigs: OrderedDict[str, _StatSig] = OrderedDict()
        self._cold_skipped: OrderedDict[str, _StatSig] = OrderedDict()
        self._cold_queues: OrderedDict[tuple[str, str], _ColdHomeQueue] = OrderedDict()
        self._caches_epoch = -1
        self._thread: threading.Thread | None = None
        self._epoch = 0
        self._idle_since: float | None = None

    def watch(
        self,
        key: WatchKey,
        homes: tuple[Home, ...],
        *,
        target_path: Path | None = None,
        ttl_seconds: float = DEFAULT_WATCH_TTL_SECONDS,
        lease_id: str | None = None,
    ) -> tuple[bool, float]:
        """Register or renew a deduplicated watch scope under *lease_id*.

        Returns ``(accepted, ttl_seconds)``. When the watch table or lease table is full
        and *key*/*lease_id* is not already present, returns ``(False, 0.0)`` without
        evicting active leases.
        """

        clamped_ttl = max(MIN_WATCH_TTL_SECONDS, min(MAX_WATCH_TTL_SECONDS, float(ttl_seconds)))
        lid = lease_id or DEFAULT_LEASE_ID
        now = time.monotonic()
        with self._cond:
            self._prune_expired_locked(now)
            existing = self._watches.get(key)
            if existing is not None:
                if lid not in existing.leases and len(existing.leases) >= MAX_LEASES_PER_WATCH:
                    return False, 0.0
                existing.homes = homes
                existing.target_path = target_path
                existing.leases[lid] = now + clamped_ttl
            else:
                if len(self._watches) >= MAX_ACTIVE_WATCHES:
                    return False, 0.0
                self._watches[key] = _WatchEntry(
                    key=key,
                    homes=homes,
                    target_path=target_path,
                    leases={lid: now + clamped_ttl},
                )
            self._idle_since = None
            self._ensure_worker_locked()
            self._cond.notify_all()
        return True, clamped_ttl

    def unwatch(self, key: WatchKey, *, lease_id: str | None = None) -> bool:
        """Release *lease_id* on *key*, removing the scope once no active leases remain."""

        lid = lease_id or DEFAULT_LEASE_ID
        with self._cond:
            self._prune_expired_locked(time.monotonic())
            entry = self._watches.get(key)
            if entry is None:
                return False
            if lease_id is None:
                # Backward-compatible explicit unwatch without a lease_id drops the
                # default lease if present, or removes the scope when it is the sole entry.
                removed = entry.leases.pop(lid, None) is not None
                if not removed and len(entry.leases) == 1:
                    entry.leases.clear()
                    removed = True
            else:
                removed = entry.leases.pop(lid, None) is not None
            if not entry.leases:
                del self._watches[key]
            if not self._watches:
                self._idle_since = time.monotonic()
            if removed:
                self._cond.notify_all()
            return removed

    def active_count(self) -> int:
        """Number of live, non-expired deduplicated watch scopes."""

        with self._lock:
            self._prune_expired_locked(time.monotonic())
            return len(self._watches)

    def stop(self) -> None:
        """Invalidate the current worker epoch and drop every registered scope."""

        with self._cond:
            self._epoch += 1
            self._thread = None
            self._watches.clear()
            self._idle_since = None
            self._cond.notify_all()

    def _clear_tick_caches(self, epoch: int) -> None:
        """Clear tick-owned caches strictly under ``self._tick_lock`` when the epoch changes."""

        if self._caches_epoch != epoch:
            self._gemini_last_read.clear()
            self._file_sigs.clear()
            self._cold_skipped.clear()
            self._cold_queues.clear()
            self._caches_epoch = epoch

    def _enqueue_cold_path(self, hkey: tuple[str, str], path: Path) -> None:
        """Hand a partially ingested hot-lane file off to the home's cold queue if present."""

        queue = self._cold_queues.get(hkey)
        if queue is not None and path not in queue.pending:
            queue.pending.append(path)

    def run_once(self) -> int:
        """Execute one hot + cold pass synchronously (used by the worker and tests).

        Returns the number of coalesced plugin update events published.
        """

        with self._tick_lock:
            now_mono = time.monotonic()
            with self._lock:
                epoch = self._epoch
                self._prune_expired_locked(now_mono)
                snapshots = [
                    _WatchSnapshot(key=e.key, homes=e.homes, target_path=e.target_path)
                    for e in self._watches.values()
                ]
            if not snapshots:
                return 0
            self._clear_tick_caches(epoch)

            generation = catalogs.generation()
            clock_now = catalogs.CLOCK()
            published = 0

            seen_homes: dict[tuple[str, str], Home] = {}
            live_by_home: dict[
                tuple[str, str], tuple[tuple[str, str, str | None, float | None], ...]
            ] = {}
            home_facts_delta: dict[tuple[str, str], int] = {}
            file_facts_delta: dict[str, int] = {}
            resolved_targets: dict[WatchKey, tuple[Path, ...]] = {}

            # -- Hot lane: watched session files + live sessions in watched homes ------
            for snap_item in snapshots:
                if self._epoch_changed(epoch):
                    return published
                for home in snap_item.homes:
                    hkey = (home.agent, str(home.path))
                    if hkey not in seen_homes:
                        seen_homes[hkey] = home
                        cat = catalogs.catalog_for(home, generation)
                        cat.flush_due_hot_summaries()
                        live_items = cat.live(clock_now)
                        live_by_home[hkey] = tuple(
                            (item.session_id, item.source, item.status, item.updated_at)
                            for item in live_items
                        )
                        delta = self._ingest_hot_live(cat, home, live_items, file_facts_delta)
                        if delta:
                            home_facts_delta[hkey] = home_facts_delta.get(hkey, 0) + delta

                # Resolve watched session target paths (by explicit path or by session_id).
                targets: list[Path] = []
                if snap_item.target_path is not None:
                    targets.append(snap_item.target_path)
                elif (
                    snap_item.key.kind == "session"
                    and snap_item.key.session_id is not None
                    and snap_item.homes
                ):
                    home = snap_item.homes[0]
                    cat = catalogs.catalog_for(home, generation)
                    entry = cat.entry_for(snap_item.key.session_id)
                    if entry is not None:
                        targets.extend(Path(p) for p in entry.summary.source_paths)
                resolved_targets[snap_item.key] = tuple(targets)

                if targets and snap_item.homes:
                    home = snap_item.homes[0]
                    hkey = (home.agent, str(home.path))
                    cat = catalogs.catalog_for(home, generation)
                    needs_duty_refresh = False
                    for tpath in targets:
                        grew, facts, more = self._ingest_one_file_detail(cat, home, tpath)
                        if facts:
                            tkey = str(tpath)
                            file_facts_delta[tkey] = file_facts_delta.get(tkey, 0) + facts
                            home_facts_delta[hkey] = home_facts_delta.get(hkey, 0) + facts
                        if more:
                            self._enqueue_cold_path(hkey, tpath)
                        if (grew or facts > 0) and not cat.update_session_from_file(tpath):
                            needs_duty_refresh = True
                    if needs_duty_refresh:
                        cat.refresh(0.0)

            # -- Cold lane: bounded historical backfill with cooperative GIL yields ----
            # Evict cold queues for homes that are no longer watched so memory stays bounded.
            for stale_hkey in [k for k in self._cold_queues if k not in seen_homes]:
                self._cold_queues.pop(stale_hkey, None)
            cold_budget = COLD_FILES_PER_TICK
            for hkey, home in seen_homes.items():
                if self._epoch_changed(epoch) or cold_budget <= 0:
                    break
                cat = catalogs.catalog_for(home, generation)
                used, facts = self._cold_backfill_home(cat, home, cold_budget, epoch)
                cold_budget -= used
                if facts:
                    home_facts_delta[hkey] = home_facts_delta.get(hkey, 0) + facts

            # -- Coalesced SSE push notifications --------------------------------------
            push_mono = time.monotonic()
            to_publish: list[dict[str, object]] = []
            for snap_item in snapshots:
                if self._epoch_changed(epoch):
                    return published
                revs: list[tuple[str, int, str]] = []
                live_sigs: list[object] = []
                live_count = 0
                scope_facts = 0
                for home in snap_item.homes:
                    hkey = (home.agent, str(home.path))
                    cat = catalogs.catalog_for(home, generation)
                    rev, _disc_rev, state = cat.status_tuple()
                    revs.append((home.agent, rev, state))
                    lsig = live_by_home.get(hkey, ())
                    live_sigs.append((home.agent, lsig))
                    live_count += len(lsig)
                    if snap_item.key.kind == "home":
                        scope_facts += home_facts_delta.get(hkey, 0)

                entry_targets = resolved_targets.get(snap_item.key, ())
                if snap_item.key.kind == "session":
                    for tpath in entry_targets:
                        scope_facts += file_facts_delta.get(str(tpath), 0)

                file_sig: _StatSig | None = None
                if snap_item.target_path is not None:
                    file_sig = self._stat_signature(snap_item.target_path)
                elif entry_targets:
                    file_sig = self._stat_signature(entry_targets[0])

                rev_tuple = tuple(revs)
                live_tuple = tuple(live_sigs)
                with self._lock:
                    if self._epoch != epoch:
                        return published
                    live_entry = self._watches.get(snap_item.key)
                    if live_entry is None:
                        continue
                    if not live_entry.initialized:
                        # Establish baseline on the first observation without spuriously pushing.
                        live_entry.last_revs = rev_tuple
                        live_entry.last_live = live_tuple
                        live_entry.last_file_sig = file_sig
                        live_entry.initialized = True
                        live_entry.pending_facts = 0
                        live_entry.pending_catalog = False
                        live_entry.pending_live = False
                        live_entry.pending_file = False
                        continue

                    if rev_tuple != live_entry.last_revs:
                        live_entry.pending_catalog = True
                        live_entry.last_revs = rev_tuple
                    if live_tuple != live_entry.last_live:
                        live_entry.pending_live = True
                        live_entry.last_live = live_tuple
                    if file_sig != live_entry.last_file_sig:
                        live_entry.pending_file = True
                        live_entry.last_file_sig = file_sig
                    if scope_facts > 0:
                        live_entry.pending_facts += scope_facts

                    dirty = (
                        live_entry.pending_catalog
                        or live_entry.pending_live
                        or live_entry.pending_file
                        or live_entry.pending_facts > 0
                    )
                    if not dirty:
                        continue
                    if push_mono - live_entry.last_pushed_at < PUSH_COALESCE_SECONDS:
                        continue

                    live_entry.last_pushed_at = push_mono
                    payload: dict[str, object] = {
                        "scope": live_entry.key.kind,
                        "folder": live_entry.key.folder,
                        "agent": live_entry.key.agent,
                        "session_id": live_entry.key.session_id,
                        "path": live_entry.key.path,
                        "revision": sum(r[1] for r in rev_tuple),
                        "live_count": live_count,
                        "facts_delta": live_entry.pending_facts,
                        "catalog_changed": live_entry.pending_catalog,
                        "live_changed": live_entry.pending_live,
                        "file_changed": live_entry.pending_file,
                    }
                    live_entry.pending_facts = 0
                    live_entry.pending_catalog = False
                    live_entry.pending_live = False
                    live_entry.pending_file = False
                    to_publish.append(payload)

            for payload in to_publish:
                if self._epoch_changed(epoch):
                    return published
                if publish_plugin_event("agents", "update", payload):
                    published += 1
            return published

    # -- internals --------------------------------------------------------------------

    def _epoch_changed(self, epoch: int) -> bool:
        with self._lock:
            return self._epoch != epoch

    def _prune_expired_locked(self, now: float) -> None:
        empty_keys: list[WatchKey] = []
        for key, entry in self._watches.items():
            expired_leases = [lid for lid, exp in entry.leases.items() if exp <= now]
            for lid in expired_leases:
                del entry.leases[lid]
            if not entry.leases:
                empty_keys.append(key)
        for key in empty_keys:
            del self._watches[key]
        if not self._watches and self._idle_since is None:
            self._idle_since = now

    def _ensure_worker_locked(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        my_epoch = self._epoch

        def _run() -> None:
            self._loop(my_epoch)

        worker = bound_cache_worker(_run, cancel=self.stop)
        thread = threading.Thread(target=worker, name="agents-monitor", daemon=True)
        self._thread = thread
        thread.start()

    def _loop(self, my_epoch: int) -> None:
        try:
            while True:
                idle_exit_epoch: int | None = None
                with self._cond:
                    if my_epoch != self._epoch:
                        return
                    now = time.monotonic()
                    self._prune_expired_locked(now)
                    empty = not self._watches
                    if empty:
                        if self._idle_since is None:
                            self._idle_since = now
                        if now - self._idle_since >= IDLE_EXIT_SECONDS:
                            if self._thread is threading.current_thread():
                                self._thread = None
                            self._epoch += 1
                            idle_exit_epoch = self._epoch
                if idle_exit_epoch is not None:
                    with self._tick_lock:
                        self._clear_tick_caches(idle_exit_epoch)
                    return
                if not empty:
                    try:
                        self.run_once()
                    except Exception:
                        _LOG.exception("agents session monitor tick failed")
                with self._cond:
                    if my_epoch != self._epoch:
                        return
                    self._cond.wait(HOT_TICK_SECONDS)
        finally:
            with self._lock:
                if self._thread is threading.current_thread():
                    self._thread = None

    @staticmethod
    def _stat_signature(path: Path) -> _StatSig | None:
        try:
            info = os.lstat(path)
        except OSError:
            return None
        if not stat.S_ISREG(info.st_mode):
            return None
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)

    def _ingest_hot_live(
        self,
        cat: catalogs.HomeCatalog,
        home: Home,
        live_items: Sequence[LiveSession],
        file_facts_delta: dict[str, int],
    ) -> int:
        """Advance WAL ledger checkpoints for live sessions inside *home*."""

        if not live_items:
            return 0
        hkey = (home.agent, str(home.path))
        total_facts = 0
        needs_duty_refresh = False
        for item in live_items:
            entry = cat.entry_for(item.session_id)
            if entry is None or not entry.summary.source_paths:
                needs_duty_refresh = True
                continue
            for raw_path in entry.summary.source_paths:
                path = Path(raw_path)
                grew, facts, more = self._ingest_one_file_detail(cat, home, path)
                if facts:
                    file_facts_delta[raw_path] = file_facts_delta.get(raw_path, 0) + facts
                total_facts += facts
                if more:
                    self._enqueue_cold_path(hkey, path)
                if (grew or facts > 0) and not cat.update_session_from_file(path):
                    needs_duty_refresh = True
        if needs_duty_refresh:
            cat.refresh(0.0)
        return total_facts

    def _ingest_one_file(
        self,
        cat: catalogs.HomeCatalog,
        home: Home,
        path: Path,
        *,
        max_bytes: int | None = None,
    ) -> tuple[bool, int]:
        grew, facts, _more = self._ingest_one_file_detail(cat, home, path, max_bytes=max_bytes)
        return grew, facts

    def _ingest_one_file_detail(
        self,
        cat: catalogs.HomeCatalog,
        home: Home,
        path: Path,
        *,
        max_bytes: int | None = None,
    ) -> tuple[bool, int, bool]:
        """Ingest newly appended bytes (or updated Gemini chat) into *home*'s WAL ledger.

        Only permits provider-verified regular transcript files inside *home*. Returns
        ``(disk_file_changed, facts_written, more_slices_remaining)``.
        """

        provider = PROVIDERS[home.agent]
        if not is_within(path, home.path):
            return False, 0, False
        if provider.is_transcript_path is not None and not provider.is_transcript_path(home, path):
            return False, 0, False
        sig = self._stat_signature(path)
        if sig is None:
            return False, 0, False
        key = str(path)
        prev_sig = self._file_sigs.get(key)
        disk_grew = prev_sig is not None and prev_sig != sig
        _lru_put(self._file_sigs, key, sig)

        ledger = cat.open_ledger()
        if ledger is None:
            return disk_grew, 0, False

        if provider.extract_usage_line is not None:
            if path.name.endswith((".jsonl.zst", ".jsonl.gz")):
                res = ledger.ingest_archive_jsonl(path, provider.extract_usage_line)
            else:
                res = (
                    ledger.ingest_jsonl_append(
                        path, provider.extract_usage_line, max_bytes=max_bytes
                    )
                    if max_bytes is not None
                    else ledger.ingest_jsonl_append(path, provider.extract_usage_line)
                )
            if not res.changed and not res.more:
                _lru_put(self._cold_skipped, key, sig)
            else:
                self._cold_skipped.pop(key, None)
            return disk_grew, res.facts_written, res.more

        if provider.extract_usage_document is not None:
            rel_path = _home_relative(path, home.path)
            existing = ledger.get_source(rel_path)
            dev, ino, size, mtime_ns = sig
            if (
                existing is not None
                and existing.dev == dev
                and existing.ino == ino
                and existing.size == size
                and existing.mtime_ns == mtime_ns
            ):
                return disk_grew, 0, False
            now_mono = time.monotonic()
            if size >= GEMINI_LARGE_BYTES:
                last_read = self._gemini_last_read.get(key, 0.0)
                if now_mono - last_read < GEMINI_LARGE_CADENCE_SECONDS:
                    return disk_grew, 0, True
            _lru_put(self._gemini_last_read, key, now_mono)
            delta = provider.extract_usage_document(path)
            if delta is None:
                # Checkpoint malformed/oversized Gemini file at this stat so cold backfill
                # does not re-parse it every tick.
                ledger.replace_source_facts(
                    path, dev=dev, ino=ino, size=size, mtime_ns=mtime_ns, facts=(), invalid=1
                )
                return disk_grew, 0, False
            ok = ledger.replace_source_facts(
                path,
                dev=dev,
                ino=ino,
                size=size,
                mtime_ns=mtime_ns,
                facts=delta.facts,
                turn_models=delta.turn_models,
                rate_limits=delta.rate_limits,
            )
            return disk_grew, len(delta.facts) if ok else 0, False
        return disk_grew, 0, False

    def _cold_backfill_home(
        self, cat: catalogs.HomeCatalog, home: Home, max_files: int, epoch: int
    ) -> tuple[int, int]:
        """Advance up to *max_files* historical source files using a revision-keyed queue.

        Builds the pending queue once per ``discovery_revision`` using one bulk SQLite
        checkpoint read (:meth:`.ledger.AgentLedger.all_source_checkpoints`). Once every
        historical file in a home is checkpointed, subsequent ticks return ``(0, 0)``
        immediately with zero ``os.lstat`` calls and zero SQLite queries.
        """

        hkey = (home.agent, str(home.path))
        _rev, discovery_rev, _state = cat.status_tuple()
        queue = self._cold_queues.get(hkey)
        if queue is not None and queue.discovery_revision == discovery_rev and not queue.pending:
            return 0, 0

        ledger = cat.open_ledger()
        if ledger is None:
            return 0, 0

        if queue is None or queue.discovery_revision != discovery_rev:
            snap = cat.snapshot()
            checkpoints = ledger.all_source_checkpoints()
            pending: deque[Path] = deque()
            seen_paths: set[str] = set()
            for entry in snap.entries:
                if self._epoch_changed(epoch):
                    return 0, 0
                for raw_path in entry.summary.source_paths:
                    if raw_path in seen_paths:
                        continue
                    seen_paths.add(raw_path)
                    path = Path(raw_path)
                    if not is_within(path, home.path):
                        continue
                    sig = self._stat_signature(path)
                    if sig is None:
                        continue
                    if self._cold_skipped.get(raw_path) == sig:
                        continue
                    rel = _home_relative(path, home.path)
                    cp = checkpoints.get(rel)
                    dev, ino, size, mtime_ns = sig
                    if (
                        cp is not None
                        and cp[0] == dev
                        and cp[1] == ino
                        and cp[2] == size
                        and cp[3] == mtime_ns
                        and cp[4] >= size
                    ):
                        continue
                    pending.append(path)
            if self._epoch_changed(epoch):
                return 0, 0
            queue = _ColdHomeQueue(discovery_revision=snap.discovery_revision, pending=pending)
            self._cold_queues[hkey] = queue
            self._cold_queues.move_to_end(hkey)
            while len(self._cold_queues) > MAX_ACTIVE_WATCHES:
                self._cold_queues.popitem(last=False)

        processed = 0
        total_facts = 0
        requeue: list[Path] = []
        while processed < max_files and queue.pending and not self._epoch_changed(epoch):
            path = queue.pending.popleft()
            _grew, facts, more = self._ingest_one_file_detail(
                cat, home, path, max_bytes=COLD_SLICE_BYTES
            )
            if more:
                # Defer multi-slice files (or cadence-deferred large Gemini chats) to the
                # next tick so one large file never burns multiple slots in the same tick.
                requeue.append(path)
            processed += 1
            total_facts += facts
            # Cooperatively yield the GIL so interactive HTTP routes stay snappy.
            catalogs.cooperative_pause(skip=catalogs.SYNC_SLOT.locked())
        if requeue:
            queue.pending.extend(requeue)
        return processed, total_facts


_MONITOR = SessionMonitor()


def monitor() -> SessionMonitor:
    """Return the process-wide :class:`SessionMonitor` singleton."""

    return _MONITOR


def reset() -> None:
    """Stop the session monitor and clear all watches when the served root changes."""

    _MONITOR.stop()


catalogs.register_before_reset(reset)
register_root_callback(reset)

__all__ = [
    "COLD_FILES_PER_TICK",
    "COLD_SLICE_BYTES",
    "DEFAULT_LEASE_ID",
    "DEFAULT_WATCH_TTL_SECONDS",
    "GEMINI_LARGE_BYTES",
    "GEMINI_LARGE_CADENCE_SECONDS",
    "HOT_TICK_SECONDS",
    "IDLE_EXIT_SECONDS",
    "MAX_ACTIVE_WATCHES",
    "MAX_LEASES_PER_WATCH",
    "MAX_TRACKED_FILES",
    "MAX_WATCH_TTL_SECONDS",
    "MIN_WATCH_TTL_SECONDS",
    "PUSH_COALESCE_SECONDS",
    "ScopeKind",
    "SessionMonitor",
    "WatchKey",
    "monitor",
    "reset",
]
