"""The catalog: every session of a home, kept current by a background worker.

A request never reads a transcript. It takes a :class:`Snapshot` of what the catalog
holds now and may start a pass, which runs on a worker thread and has three stages:

1. **Warm overlay:** On the first pass of a process, the worker loads every valid session
   row from the home's unified SQLite WAL ledger (:mod:`.ledger`) in one query and makes
   it readable immediately (setting ``_fast_ready`` in milliseconds on warm multi-thousand
   session homes) while discovery reconciles on disk in the background.
2. **The fast pass** is the provider's ``discover`` (or incremental ``discover_since`` on
   warm Codex refreshes, with periodic full reconciliation): a ``stat`` walk of Claude
   Code and Gemini CLI sessions, or indexed reads of Codex and Antigravity SQLite stores.
3. **The summary pass** runs the provider's ``summarize`` on each session whose cache key
   changed, newest first, and persists newly summarized rows in batches to the WAL ledger.
   A session whose key is unchanged keeps its summary, and one already loaded from the
   warm ledger counts as a cache hit without rereading its transcript. The pass ends when
   it has read :data:`SUMMARY_PASS_BUDGET_BYTES` of transcripts, so one pass is bounded
   work and the next continues where it stopped.

One worker serves one home at a time (single-flight): a request that arrives while a pass
runs joins it, and a request that needs a pass newer than the running one asks for one
more. The worker is a daemon thread tied to the served root: :func:`reset` runs when the
root changes, drops every catalog, closes pooled ledgers, and tells each worker to stop
at its next session. Nothing here runs on the event loop.

The cache directory may be unavailable. The catalog then holds summaries in memory only,
reports ``cache: unavailable``, and every route still answers.

A request that cannot wait for a pass (``metab --api``, a test, a golden) asks for
:meth:`HomeCatalog.complete`, which waits, bounded by :data:`SYNC_TIMEOUT_SECONDS`, until
the catalog is fully summarized.
"""

from __future__ import annotations

import contextlib
import logging
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Generator
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from metabrowser.plugin_api import bound_cache_worker, register_root_callback

from .ledger import AgentLedger
from .model import (
    DriftCollector,
    DriftSummary,
    Home,
    LiveSession,
    PidProbe,
    SessionSummary,
    default_pid_probe,
    merge_drift,
)
from .providers import PROVIDERS
from .readers import clip
from .store import session_key

_LOG = logging.getLogger(__name__)

# Measurements. Every limit in this package was set from one run over the maintainer's real
# homes, read-only, on an Apple M1 Pro (10 cores, 32 GB) whose load average was 18 to 115
# throughout, so every time below is pessimistic. Only aggregates are recorded.
#
# Claude Code: 2,404 transcripts, 7.2 GB; median 1.9 MB, 99th percentile 20 MB, largest
# 144 MB; 1.7 million records; the largest session holds 47,749 records.
#   fast pass (`discover`)      4.3 to 6.8 s     peak memory 51 MB
#   summary pass, every session 198.6 s          peak memory 236 MB
#   one summary, largest        4.6 to 11.4 s    20 to 36 MB/s on sessions over 1 MB
#   whole catalog through the routes (`sync=1`, 2,190 sessions): cold 370 s; warm, with
#   2,189 of 2,190 summaries loaded from the cache, 20 s (fast pass plus cache loads)
# Codex: 22,302 threads, rollouts 9.5 GB, largest 514 MB; 16,125 threads have 2.0 million
# history items, the largest thread 27,682; a thread's title can be 647,106 characters.
#   fast pass, newest 5,000     1.8 to 2.3 s     peak memory 66 MB
#   fast pass, all 22,302       23.8 s           peak memory 618 MB before titles were cut
#   summary pass, newest 5,000  487.8 s          peak memory 132 MB; 15 MB/s over 1 MB
#   one summary, largest        32.7 to 56.9 s
# A cache entry (one summary as JSON) is 8.5 KB at most; a session row 1.3 KB at the 99th
# percentile.
#
# The limits follow:
# - `readers.MAX_READ_BYTES`, `codex.DISCOVER_LIMIT`, `codex.MAX_ITEMS`, and
#   `codex.TITLE_READ_CHARS` bound one read.
# - `store.MAX_ENTRY_BYTES` is 7.5 times the largest entry.
# - `routes.PAGE_MAX` keeps a page under a megabyte at the 99th-percentile row, and
#   `routes.RECORDS_SCAN_MAX` is 1.6 times the largest session's records.
# - The fast pass is bounded by `REFRESH_DUTY_FACTOR`, and the summary pass by its byte
#   budget.

# A pass that a request starts waits until the last one's fast pass, times this factor,
# has gone by, so the worker spends at most one tenth of its time on fast passes however
# large the home is (about 24 s for the largest measured home, so one every four minutes
# when the machine is as loaded as it was).
REFRESH_DUTY_FACTOR: Final = 10.0

# The shortest time between two passes that a request starts, however quick a pass was.
REFRESH_MIN_INTERVAL_SECONDS: Final = 5.0

# How long the first request for a home waits for the fast pass (or warm ledger overlay)
# before it answers with an empty, scanning catalog. A warm WAL ledger overlay loads in
# a few milliseconds; cold small homes finish inside it and answer complete; large cold
# homes show progress and stream in updates.
FIRST_PASS_WAIT_SECONDS: Final = 0.25

# How long one synchronous request (`sync=1`) waits, in all, for the catalog to be fully
# summarized, across every home and as many passes as that takes, before it answers with
# what it has and `progress.complete` false. It is about what a person waits at a command
# line. The measured Claude Code home took 199 s to summarize cold, so only a warm cache
# or a small home completes inside it; the goldens rely on the synthetic homes (13
# sessions) completing well within it.
SYNC_TIMEOUT_SECONDS: Final = 60.0

# How many passes a failed read waits before it is tried again with the same key.
FAILED_RETRY_PASSES: Final = 5

# How many newly summarized session rows are batched into one WAL ledger transaction.
LEDGER_SAVE_BATCH_SIZE: Final = 32

# Cooperative GIL pacing for background summarization, cold backfill, and WAL metering.
# On a real 1.59 GB / 2,380-session Antigravity home, unpaced Python JSONL parsing threads
# starved uvicorn's event loop for up to 33 s (/api/tree) and 28 s (/api/health).
# Sleeping 4 ms between disk-reading slices keeps core routes (/api/health, /api/tree)
# responsive on the shared GIL; interactive (non-sync) agents routes additionally enter
# ``foreground_request()`` to widen the pause to 25 ms, while ``sync=1`` waiters pass
# ``skip=True`` so synchronous callers run unthrottled.
BACKGROUND_SLICE_PAUSE_SECONDS: Final = 0.004
FOREGROUND_YIELD_PAUSE_SECONDS: Final = 0.025

_fg_lock = threading.Lock()
_fg_inflight = 0


@contextlib.contextmanager
def foreground_request() -> Generator[None]:
    """Mark a foreground HTTP route active so background index workers yield the GIL."""

    global _fg_inflight
    with _fg_lock:
        _fg_inflight += 1
    try:
        yield
    finally:
        with _fg_lock:
            _fg_inflight = max(0, _fg_inflight - 1)


def cooperative_pause(*, skip: bool = False) -> None:
    """Release the GIL briefly between background indexing units unless a sync waiter blocks."""

    if skip:
        return
    with _fg_lock:
        busy = _fg_inflight > 0
    time.sleep(FOREGROUND_YIELD_PAUSE_SECONDS if busy else BACKGROUND_SLICE_PAUSE_SECONDS)


# Run a full provider discovery every N incremental delta passes so deleted threads and
# removed spawn edges converge cleanly even when incremental queries run in between.
FULL_RECONCILE_EVERY_PASSES: Final = 10

# Overlap window subtracted from the watermark on incremental Codex delta queries so
# rows written within the same second as the prior watermark are never skipped.
DELTA_WATERMARK_OVERLAP_SECONDS: Final = 2.0

# One synchronous request waits at a time: a request holds this for its whole wait, and
# one that cannot take it answers at once with the progress so far. Handlers share a
# threadpool with every other route, so unbounded waiters would starve the server.
SYNC_SLOT: Final = threading.Lock()

# How many bytes of transcripts one summary pass reads before it ends. Sessions loaded
# from the cache do not count. A pass that ends here continues at once while a request is
# watching, and otherwise waits for the next request. At the slowest measured rate
# (15 MB/s) this is about two minutes of reading, so the fast pass that begins each pass
# (4 to 24 s) is a small part of it, and the measured homes take a handful of passes.
SUMMARY_PASS_BUDGET_BYTES: Final = 2 * 1024 * 1024 * 1024

# The most characters of a session title the catalog keeps. A title is the first line of
# a name or prompt, redacted; the display is one line.
TITLE_MAX_CHARS: Final = 200

# How long one liveness check is reused. `live` runs an in-process kernel check per Claude
# Code pid file, presence lock probe, or active-turn lookup, so a burst of requests within
# two seconds shares one check.
LIVE_TTL_SECONDS: Final = 2.0

# Replaceable by tests: the clock every pass stamps with, and the pid-liveness probe.
CLOCK: Callable[[], float] = time.time
PROBE: PidProbe = default_pid_probe

CacheState = Literal["unknown", "ok", "unavailable"]
CatalogState = Literal["idle", "scanning", "summarizing", "error"]


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """One session: its summary so far, the key it was computed under, and its drift.

    ``summarized`` is False until the summary pass has read the session (or loaded it
    from the cache), and ``summary`` is then the fast pass's. ``failed`` marks a read
    that raised, which the next pass tries again.
    """

    summary: SessionSummary
    key: str
    summarized: bool = False
    failed: bool = False
    failed_pass: int = 0
    drift: DriftSummary = field(default_factory=DriftSummary)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What a catalog holds at one moment. ``entries`` is newest first."""

    home: Home
    entries: tuple[CatalogEntry, ...]
    drift: DriftSummary
    state: CatalogState
    total: int
    summarized: int
    from_cache: int
    read: int
    failed: int
    pending_budget: bool
    fast_at: float | None
    summary_at: float | None
    cache: CacheState
    cache_write_errors: int
    passes: int
    revision: int = 0
    nonce: str = ""


class HomeCatalog:
    """The sessions of one home, with the worker that keeps them current."""

    def __init__(self, home: Home) -> None:
        self.home = home
        self._nonce = secrets.token_hex(6)
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._fast_ready = threading.Event()
        self._by_id: dict[str, CatalogEntry] = {}
        self._warm_ids: set[str] = set()
        self._warm_loaded = False
        self._fast_drift = DriftSummary()
        self._thread: threading.Thread | None = None
        self._cancelled = False
        self._again = False
        self._force_full = False
        self._started = 0
        self._completed = 0
        self._completed_budget_hit = False
        self._completed_error = False
        self._last_start: float | None = None
        self._last_watermark: float | None = None
        self._delta_passes = 0
        self._prune_ok = True
        self._state: CatalogState = "idle"
        self._cache: CacheState = "unknown"
        self._ledger: AgentLedger | None = None
        self._summarized = 0
        self._from_cache = 0
        self._read = 0
        self._failed = 0
        self._budget_hit = False
        self._watched = False
        self._fast_seconds = 0.0
        self._fast_at: float | None = None
        self._summary_at: float | None = None
        self._revision = 0
        self._live: tuple[float, list[LiveSession]] | None = None
        self._live_lock = threading.Lock()

    # -- requests ---------------------------------------------------------------------

    def snapshot(self) -> Snapshot:
        """The catalog as it is now; never waits for a pass."""

        with self._lock:
            entries = list(self._by_id.values())
            drifts = [e.drift for e in entries if e.summarized]
            return Snapshot(
                home=self.home,
                entries=tuple(entries),
                drift=merge_drift([self._fast_drift, *drifts]),
                state=self._state,
                total=len(entries),
                summarized=self._summarized,
                from_cache=self._from_cache,
                read=self._read,
                failed=self._failed,
                pending_budget=self._budget_hit,
                fast_at=self._fast_at,
                summary_at=self._summary_at,
                cache=self._cache,
                cache_write_errors=self._ledger.write_errors if self._ledger else 0,
                passes=self._completed,
                revision=self._revision,
                nonce=self._nonce,
            )

    def refresh(
        self, first_pass_wait: float = FIRST_PASS_WAIT_SECONDS, *, force: bool = False
    ) -> None:
        """Start a pass when none runs and the last one is old; wait briefly on a first one.

        A request calls this and then :meth:`snapshot`. It never waits for more than
        *first_pass_wait*, and only while neither a warm ledger overlay nor a fast pass
        has populated the session list yet. When *force* is True (used by the session
        monitor after observing a file growth), starts a pass immediately if idle.
        """

        with self._lock:
            if self._cancelled:
                return
            self._watched = True
            if self._thread is None and (force or self._should_start()):
                self._spawn()
        if not self._fast_ready.is_set() and first_pass_wait > 0:
            self._fast_ready.wait(first_pass_wait)

    def complete(self, timeout: float = SYNC_TIMEOUT_SECONDS) -> bool:
        """Run passes until every session is summarized or *timeout* passes.

        Returns True when the catalog is fully summarized. The first pass this starts is
        newer than the call, so a change made before the call is seen. A request's own
        ``now`` is never given to the catalog: passes stamp with :data:`CLOCK`.
        """

        deadline = time.monotonic() + timeout
        first = True
        while True:
            with self._cond:
                if self._cancelled:
                    return False
                self._watched = True
                self._force_full = True
                if self._thread is None:
                    self._spawn()
                    target = self._started
                elif first:
                    self._again = True
                    target = self._started + 1
                else:
                    target = self._started
                first = False
                while self._completed < target and not self._cancelled:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return False
                    self._cond.wait(remaining)
                if self._cancelled:
                    return False
                if not self._completed_budget_hit and not self._completed_error:
                    return True
                if self._completed_error or time.monotonic() >= deadline:
                    return False

    def live(self, now: float, *, cache: bool = True) -> list[LiveSession]:
        """Sessions something vouches for at *now*, reused for :data:`LIVE_TTL_SECONDS`.

        The reuse is timed on the monotonic clock, so a request's own *now* neither
        defeats nor poisons it. Concurrent callers share one probe via ``_live_lock``.
        When *cache* is False (an explicit request-supplied ``now``), the probe runs
        against *now* without reading or replacing the shared live cache.
        """

        provider = PROVIDERS[self.home.agent]
        if not cache:
            return provider.live(self.home, now, PROBE)
        with self._lock:
            cached = self._live
        if cached is not None and time.monotonic() - cached[0] < LIVE_TTL_SECONDS:
            return cached[1]
        with self._live_lock:
            with self._lock:
                cached = self._live
            if cached is not None and time.monotonic() - cached[0] < LIVE_TTL_SECONDS:
                return cached[1]
            found = provider.live(self.home, now, PROBE)
            with self._lock:
                prev = self._live[1] if self._live is not None else None
                self._live = (time.monotonic(), found)
                if prev != found:
                    self._revision += 1
            return found

    def open_ledger(self) -> AgentLedger | None:
        """Return this home's opened WAL ledger, opening it lazily on a worker thread."""

        with self._lock:
            if self._cancelled:
                return None
            existing = self._ledger
        if existing is not None:
            return existing
        opened = AgentLedger.open(self.home.agent, self.home.path)
        close_after = False
        with self._lock:
            if self._cancelled:
                close_after = opened is not None
                result = None
            elif self._ledger is None:
                self._ledger = opened
                self._cache = "ok" if self._ledger is not None else "unavailable"
                result = self._ledger
            else:
                # Another worker opened the exact same pooled SQLite slot first; keep its
                # wrapper and never close the shared pool slot out from under it.
                result = self._ledger
        if close_after and opened is not None:
            opened.close()
        return result

    def cancel(self) -> None:
        """Stop the worker at its next session, refuse new passes, and close idle ledger."""

        ledger_to_close: AgentLedger | None = None
        with self._cond:
            self._cancelled = True
            if self._thread is None and self._ledger is not None:
                ledger_to_close = self._ledger
                self._ledger = None
            self._cond.notify_all()
        if ledger_to_close is not None:
            ledger_to_close.close()

    # -- the worker -------------------------------------------------------------------

    def _should_start(self) -> bool:
        if self._last_start is None:
            return True
        wait = max(REFRESH_MIN_INTERVAL_SECONDS, REFRESH_DUTY_FACTOR * self._fast_seconds)
        return time.monotonic() - self._last_start >= wait

    def _spawn(self) -> None:
        """Start the worker. The caller holds the lock and has seen no worker."""

        self._started += 1
        self._last_start = time.monotonic()
        self._state = "scanning"
        worker = bound_cache_worker(self._run, cancel=self.cancel)
        thread = threading.Thread(target=worker, name="agents-catalog", daemon=True)
        self._thread = thread
        thread.start()

    def _load_warm_overlay(self) -> None:
        """Populate memory in one SQLite read before the first slow discovery runs."""

        if self._warm_loaded:
            return
        self._warm_loaded = True
        ledger = self._ledger
        if ledger is None:
            return
        warm = ledger.load_all_sessions()
        if not warm:
            return
        ordered = sorted(
            warm.items(),
            key=lambda kv: (-(kv[1][1].last_activity or 0.0), kv[0]),
        )
        fresh: dict[str, CatalogEntry] = {}
        for session_id, (key, summary, drift) in ordered:
            fresh[session_id] = CatalogEntry(
                summary=_bounded(summary),
                key=key,
                summarized=True,
                drift=drift,
            )
        with self._cond:
            if not self._by_id and not self._cancelled:
                self._by_id = fresh
                self._warm_ids = set(fresh)
                self._summarized = len(fresh)
                self._from_cache = len(fresh)
                self._revision += 1
        self._fast_ready.set()

    def _run(self) -> None:
        ledger_to_close: AgentLedger | None = None
        try:
            self.open_ledger()
            self._load_warm_overlay()
            while True:
                pass_error = False
                try:
                    self._pass()
                except (OSError, sqlite3.Error):
                    _LOG.exception("agents catalog pass failed")
                    pass_error = True
                    with self._lock:
                        self._state = "error"
                        self._revision += 1
                    self._fast_ready.set()
                with self._cond:
                    self._completed = self._started
                    self._completed_error = pass_error
                    self._completed_budget_hit = False if pass_error else self._budget_hit
                    self._cond.notify_all()
                    # A pass that ended at its byte budget continues while a request is
                    # watching; otherwise the next request continues it.
                    if (self._again or (self._budget_hit and self._watched)) and (
                        not self._cancelled
                    ):
                        self._again = False
                        self._started += 1
                        self._last_start = time.monotonic()
                        self._state = "scanning"
                        continue
                    if self._state != "error":
                        self._state = "idle"
                    self._thread = None
                    if self._cancelled and self._ledger is not None:
                        ledger_to_close = self._ledger
                        self._ledger = None
                    return
        finally:
            self._fast_ready.set()
            with self._cond:
                if self._thread is threading.current_thread():
                    # Only an unexpected error leaves the worker registered at this point.
                    self._thread = None
                    self._state = "error"
                    self._completed = self._started
                    self._completed_error = True
                    self._completed_budget_hit = False
                    self._revision += 1
                    self._cond.notify_all()
                if self._cancelled and self._ledger is not None:
                    ledger_to_close = self._ledger
                    self._ledger = None
            if ledger_to_close is not None:
                ledger_to_close.close()

    def _pass(self) -> None:
        provider = PROVIDERS[self.home.agent]
        with self._lock:
            stamp = CLOCK()
            self._watched = False
            force_full = self._force_full
            self._force_full = False
            self._cache = "ok" if self._ledger is not None else "unavailable"
            can_delta = (
                not force_full
                and provider.discover_since is not None
                and self._fast_at is not None
                and self._last_watermark is not None
                and bool(self._by_id)
                and self._delta_passes < FULL_RECONCILE_EVERY_PASSES
            )
            watermark = self._last_watermark
        drift = DriftCollector()
        began = time.monotonic()
        used_delta = False
        if can_delta and provider.discover_since is not None and watermark is not None:
            since = max(0.0, watermark - DELTA_WATERMARK_OVERLAP_SECONDS)
            found = provider.discover_since(self.home, since, drift)
            used_delta = True
        else:
            found = provider.discover(self.home, drift)
        keyed = [(s, session_key(s, self.home.path)) for s in map(_bounded, found)]
        with self._lock:
            self._fast_seconds = time.monotonic() - began
        if used_delta:
            self._publish_delta(keyed, drift.freeze(), stamp)
        else:
            self._publish(keyed, drift.freeze(), stamp)
        self._summarize(stamp)

    def _publish(
        self, keyed: list[tuple[SessionSummary, str]], drift: DriftSummary, stamp: float
    ) -> None:
        """Replace the session list with the fast pass's, keeping summaries whose key held."""

        with self._cond:
            previous = self._by_id
            warm_ids = self._warm_ids
            self._warm_ids = set()
            fresh: dict[str, CatalogEntry] = {}
            warm_hits = 0
            max_activity: float | None = None
            for session, key in keyed:
                if session.session_id in fresh:
                    # `keyed` is newest first, so keep the newest file when two files share an id.
                    continue
                if session.last_activity is not None:
                    max_activity = (
                        session.last_activity
                        if max_activity is None
                        else max(max_activity, session.last_activity)
                    )
                old = previous.get(session.session_id)
                if old is not None and old.key == key:
                    # A read that failed waits FAILED_RETRY_PASSES passes before a retry;
                    # a changed key is a new entry and is tried at once.
                    retry = old.failed and self._started - old.failed_pass >= FAILED_RETRY_PASSES
                    fresh[session.session_id] = replace(old, failed=False) if retry else old
                    if old.summarized and session.session_id in warm_ids:
                        warm_hits += 1
                else:
                    fresh[session.session_id] = CatalogEntry(session, key)
            # A scan that found nothing where there was something, or that reported read
            # errors, may be transient, so it must not delete what the cache holds.
            self._prune_ok = not (previous and not fresh) and not drift.read_errors
            self._by_id = fresh
            self._fast_drift = drift
            self._fast_at = stamp
            self._last_watermark = max_activity
            self._delta_passes = 0
            self._summarized = sum(1 for e in fresh.values() if e.summarized)
            self._failed = sum(1 for e in fresh.values() if e.failed)
            self._from_cache = warm_hits
            self._read = 0
            self._budget_hit = False
            self._state = "summarizing"
            self._revision += 1
        self._fast_ready.set()

    def _publish_delta(
        self, keyed: list[tuple[SessionSummary, str]], drift: DriftSummary, stamp: float
    ) -> None:
        """Merge incremental delta sessions into the existing catalog without pruning."""

        with self._cond:
            merged = dict(self._by_id)
            max_activity = self._last_watermark
            for session, key in keyed:
                if session.last_activity is not None:
                    max_activity = (
                        session.last_activity
                        if max_activity is None
                        else max(max_activity, session.last_activity)
                    )
                old = merged.get(session.session_id)
                if old is not None and old.key == key:
                    retry = old.failed and self._started - old.failed_pass >= FAILED_RETRY_PASSES
                    merged[session.session_id] = replace(old, failed=False) if retry else old
                else:
                    merged[session.session_id] = CatalogEntry(session, key)
                # Keep an unmodified parent's child_ids current when a new child arrives in delta.
                if session.parent_id and session.parent_id in merged:
                    parent_entry = merged[session.parent_id]
                    if session.session_id not in parent_entry.summary.child_ids:
                        updated_children = tuple(
                            sorted((*parent_entry.summary.child_ids, session.session_id))
                        )
                        updated_parent = replace(parent_entry.summary, child_ids=updated_children)
                        merged[session.parent_id] = replace(
                            parent_entry,
                            summary=updated_parent,
                            key=session_key(updated_parent, self.home.path),
                        )
            ordered = dict(
                sorted(
                    merged.items(),
                    key=lambda kv: (-(kv[1].summary.last_activity or 0.0), kv[0]),
                )
            )
            self._prune_ok = False  # incremental delta never sees the full home
            self._by_id = ordered
            # Never sum schema-column drift across delta passes; keep latest schema counts
            # while preserving any read_errors / unknown_types / truncation flags.
            self._fast_drift = DriftSummary(
                unknown_types=drift.unknown_types or self._fast_drift.unknown_types,
                unexpected_columns=drift.unexpected_columns or self._fast_drift.unexpected_columns,
                missing_columns=drift.missing_columns or self._fast_drift.missing_columns,
                read_errors=drift.read_errors or self._fast_drift.read_errors,
                truncated=drift.truncated or self._fast_drift.truncated,
            )
            self._fast_at = stamp
            self._last_watermark = max_activity
            self._delta_passes += 1
            self._summarized = sum(1 for e in ordered.values() if e.summarized)
            self._failed = sum(1 for e in ordered.values() if e.failed)
            self._from_cache = 0
            self._read = 0
            self._budget_hit = False
            self._state = "summarizing"
            self._revision += 1
        self._fast_ready.set()

    def _summarize(self, stamp: float) -> None:
        with self._lock:
            todo = [
                (sid, e.key, e.summary)
                for sid, e in self._by_id.items()
                if not e.summarized and not e.failed
            ]
        ledger = self._ledger
        spent = 0
        pending_saves: list[tuple[str, SessionSummary, DriftSummary]] = []

        def flush_saves() -> None:
            if ledger is not None and pending_saves:
                ledger.save_batch(pending_saves)
                pending_saves.clear()

        for session_id, key, fast in todo:
            with self._lock:
                cancelled = self._cancelled
            if cancelled:
                return
            if spent >= SUMMARY_PASS_BUDGET_BYTES:
                flush_saves()
                with self._lock:
                    self._budget_hit = True
                    self._revision += 1
                return
            loaded = ledger.load(session_id, key) if ledger is not None else None
            if loaded is not None:
                summary, drift = loaded
                from_cache = True
            else:
                from_cache = False
                try:
                    summary, drift = PROVIDERS[fast.agent].summarize(self.home, fast)
                except (OSError, sqlite3.Error):
                    _LOG.exception("agents summary failed for one session")
                    self._record(session_id, key, None, DriftSummary(), False)
                    continue
                spent += fast.size_bytes
                bounded = _bounded(summary)
                if ledger is not None:
                    pending_saves.append((key, bounded, drift))
                    if len(pending_saves) >= LEDGER_SAVE_BATCH_SIZE:
                        flush_saves()
                summary = bounded
                # Yield the GIL cooperatively between disk reads so foreground routes stay
                # responsive while a large cold home is summarized in the background.
                cooperative_pause(skip=SYNC_SLOT.locked())
            self._record(session_id, key, _bounded(summary), drift, from_cache)
        flush_saves()
        with self._lock:
            if self._cancelled:
                return
            self._summary_at = stamp
            self._revision += 1
        if ledger is not None:
            with self._lock:
                keep = list(self._by_id)
                prune = self._prune_ok and not self._cancelled
            if prune:
                ledger.prune_sessions(keep)

    def _record(
        self,
        session_id: str,
        key: str,
        summary: SessionSummary | None,
        drift: DriftSummary,
        from_cache: bool,
    ) -> None:
        with self._lock:
            entry = self._by_id.get(session_id)
            if entry is None or entry.key != key:
                return
            if summary is None:
                self._by_id[session_id] = replace(entry, failed=True, failed_pass=self._started)
                self._failed += 1
                self._revision += 1
                return
            self._by_id[session_id] = replace(entry, summary=summary, drift=drift, summarized=True)
            self._summarized += 1
            if from_cache:
                self._from_cache += 1
            else:
                self._read += 1
            self._revision += 1


def _bounded(summary: SessionSummary) -> SessionSummary:
    """*summary* with its title cut to one redacted line of :data:`TITLE_MAX_CHARS`."""

    if summary.title is None:
        return summary
    title = clip(summary.title[: 10 * TITLE_MAX_CHARS], TITLE_MAX_CHARS) or None
    return summary if title == summary.title else replace(summary, title=title)


# -- the registry ---------------------------------------------------------------------

_registry: dict[tuple[str, str], HomeCatalog] = {}
_registry_lock = threading.Lock()


_generation = 0


def generation() -> int:
    """The registry's generation, which :func:`reset` advances; a request reads it once."""

    with _registry_lock:
        return _generation


def catalog_for(home: Home, expected_generation: int | None = None) -> HomeCatalog:
    """The one catalog of *home*, created on first use.

    A request that read :func:`generation` and finds the root has changed since gets a
    cancelled catalog that is not registered, so it cannot outlive the root it was for.
    """

    key = (home.agent, str(home.path))
    with _registry_lock:
        if expected_generation is not None and expected_generation != _generation:
            stale = HomeCatalog(home)
            stale.cancel()
            return stale
        catalog = _registry.get(key)
        if catalog is None:
            catalog = HomeCatalog(home)
            _registry[key] = catalog
        return catalog


_before_reset_callbacks: list[Callable[[], None]] = []


def register_before_reset(callback: Callable[[], None]) -> None:
    """Run *callback* (e.g. stopping SessionMonitor) before catalog ledgers close on reset."""

    with _registry_lock:
        if callback not in _before_reset_callbacks:
            _before_reset_callbacks.append(callback)


def reset() -> None:
    """Stop dependent monitors, drop every catalog, and stop its worker."""

    global _generation
    with _registry_lock:
        _generation += 1
        callbacks = list(_before_reset_callbacks)
        catalogs = list(_registry.values())
        _registry.clear()
    for cb in callbacks:
        cb()
    for catalog in catalogs:
        catalog.cancel()


register_root_callback(reset)
