"""WAL-ledger-backed historical usage rollups across all four coding-agent providers.

Shares a single cooperative background scheduler per served root. Each home ingests its
authorized sources (``.jsonl``, ``.jsonl.gz``, ``.jsonl.zst``, and Gemini CLI ``.json``
chats) into its unified WAL :class:`AgentLedger` (falling back cleanly to an in-memory
reduction when the private plugin cache directory is unavailable).

For cold historical ranges (``7d``, ``30d``, ``90d``, ``all``) when ``include_pricing`` is
requested, optional background ``urollup`` invocation adds offline list-price cost
estimates under a distinct ``pricing`` block with explicit engine provenance; built-in
WAL token totals are never mixed with ``urollup`` totals.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import stat
import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
    ArtifactCompressionError,
    ArtifactDecompressionLimitError,
    ArtifactDecompressionTimeoutError,
    ArtifactPath,
    UnsupportedSourceCapabilityError,
    bound_cache_worker,
    register_root_callback,
)

from . import catalog, codex, gemini, urollup_bridge, usage
from .catalog import Snapshot
from .ledger import ARCHIVE_MAX_DECOMPRESSED_BYTES, AgentLedger
from .model import Agent, Home, RateLimitRecord, SessionSummary
from .providers import PROVIDERS
from .readers import MAX_LINE_BYTES, open_regular
from .usage_sources import (
    FILES_PER_HOME,
    allowed_in_home,
    coverage_json,
    observation_scope_key,
    parse_meter_lines,
)

_LOG = logging.getLogger(__name__)

# Historic ranges are snapshots. Reuse one briefly when a user switches ranges; the next
# pass checks each authorized file generation, resuming plain appends without re-reading
# unchanged files or archives.
REFRESH_SECONDS: Final = 30
# Checkpoint at each file so choosing this range again can resume after its last viewer leaves.
IDLE_SECONDS: Final = 90
# Incremental chart publish cadence during long cold historical scans. Adaptive cooldown
# (`max(PUBLISH_INTERVAL_SECONDS, last_publish_cost * 4)`) caps publish CPU to ~20% of wall
# time so large 100k+ row rollups never enter an O(N^2) per-file republish loop.
PUBLISH_INTERVAL_SECONDS: Final = 1.0
# How many already-fresh warm files (whose lstat matches the WAL ledger checkpoint) are
# validated in one cooperative scheduler turn without per-file SQLite opens or sleeps.
WARM_SKIP_BATCH: Final = 64
# Ranges eligible for optional background urollup pricing enrichment when requested.
PRICING_RANGES: Final[frozenset[str]] = frozenset({"7d", "30d", "90d", "all"})

Allowed = Callable[[Path, Home], str | None]


class _Interrupted(Exception):
    """Raised when a cooperative historical scan is cancelled or idles out."""


@dataclass(frozen=True, slots=True)
class _Source:
    home: Home
    path: Path
    served_rel: str
    home_rel: str
    activity: float


@dataclass(slots=True)
class _HomeSelection:
    home: Home
    rel_paths: list[str] = field(default_factory=list)
    memory_facts: list[tuple[str, usage.Observation]] = field(default_factory=list)
    memory_limits: list[tuple[Agent, RateLimitRecord]] = field(default_factory=list)


@dataclass(slots=True)
class Job:
    period: str
    now: float
    include_pricing: bool
    snapshots: Sequence[Snapshot]
    homes: tuple[Home, ...]
    running: set[tuple[Home, str]]
    allowed: Allowed
    counts: Counter[str]
    result: dict[str, object] = field(init=False)
    pricing: dict[str, object] | None = None
    state: str = "indexing"
    cache_mode: str = "opening"
    stop: threading.Event = field(default_factory=threading.Event)
    processed: int = 0
    total: int = 0
    seen: set[str] = field(default_factory=set)
    touched: float = field(default_factory=time.monotonic)
    completed: float | None = None
    sync_waiters: int = 0
    finished: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.result = usage.reduce_usage((), self.period, self.now)

    def wire(self) -> dict[str, object]:
        with self.lock:
            self.touched = time.monotonic()
            coverage = coverage_json(self.counts, self.seen)
            notes = _cast_notes(coverage["notes"])
            if self.state == "indexing":
                notes.insert(0, "Indexing sources for this time range.")
            if self.state == "error":
                notes.insert(0, "The historical index could not finish this pass.")
            if self.counts["large_archives"]:
                notes.append("Some decompressed archives exceeded the per-file read limit.")
            if self.counts["index_full"]:
                notes.append("The private metering index reached its storage limit.")
            pricing_engine = (
                "urollup"
                if self.pricing is not None and self.pricing.get("available") is True
                else None
            )
            coverage.update(
                {
                    "history_state": self.state,
                    "history_cache": self.cache_mode,
                    "index_full": self.counts["index_full"],
                    "history_files_done": self.processed,
                    "history_files_total": self.total,
                    "oldest_response_at": self.result.get("oldest_response_at"),
                    "partial": bool(notes),
                    "notes": notes,
                    "large_archives": self.counts["large_archives"],
                    "sources_omitted": max(0, self.counts["sampled_files"] - len(self.seen)),
                    "engines": {"usage": "builtin", "pricing": pricing_engine},
                }
            )
            payload: dict[str, object] = {**self.result, "coverage": coverage}
            if self.pricing is not None:
                payload["pricing"] = dict(self.pricing)
            return payload


def _cast_notes(value: object) -> list[str]:
    return [n for n in value if isinstance(n, str)] if isinstance(value, list) else []


def _range_start(period: str, now: float) -> float | None:
    if period == "all":
        return None
    return now - usage.RANGES[period][0]


def _home_relative(path: Path, home: Home) -> str | None:
    try:
        rel = path.relative_to(home.path).as_posix()
    except ValueError:
        try:
            rel = path.resolve().relative_to(home.path.resolve()).as_posix()
        except (OSError, ValueError):
            return None
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        return None
    return rel


def _is_supported_source(home: Home, path: Path) -> bool:
    if home.agent == "gemini":
        return path.name.startswith("session-") and path.suffix == ".json"
    return path.name.endswith((".jsonl", ".jsonl.gz", ".jsonl.zst"))


def _candidates(job: Job, snapshots: Sequence[Snapshot]) -> list[_Source]:
    start = _range_start(job.period, job.now)
    found: dict[str, _Source] = {}
    counts: Counter[str] = Counter()
    for snap in snapshots:
        home = snap.home
        rows: Sequence[SessionSummary]
        if snap.fast_at is None and home.agent == "codex":
            rows = codex.discover(home)
            counts["pending_homes"] -= 1
            counts["limited_homes"] += int(len(rows) >= codex.DISCOVER_LIMIT)
        else:
            rows = [entry.summary for entry in snap.entries]
        for session in rows:
            if (
                start is not None
                and session.last_activity is not None
                and session.last_activity < start
                and (home, session.session_id) not in job.running
            ):
                continue
            if not session.source_paths:
                counts["unavailable_sessions"] += 1
            for raw in session.source_paths:
                path = Path(raw)
                if not _is_supported_source(home, path):
                    counts["unsupported_files"] += 1
                    continue
                served_rel = allowed_in_home(path, home, job.allowed)
                home_rel = _home_relative(path, home) if served_rel is not None else None
                if served_rel is None or home_rel is None:
                    counts["unavailable_files"] += 1
                    continue
                found[served_rel] = _Source(
                    home=home,
                    path=path,
                    served_rel=served_rel,
                    home_rel=home_rel,
                    activity=session.last_activity or 0.0,
                )
    with job.lock:
        job.counts.update(counts)
        job.total += len(found)
    # Alternate ends of the activity interval so a cold pass populates both older and
    # newer buckets before finishing the whole backlog.
    pending = deque(sorted(found.values(), key=lambda s: (s.activity, s.served_rel)))
    order: list[_Source] = []
    while pending:
        order.append(pending.popleft())
        if pending:
            order.append(pending.pop())
    return order


def _add_discovered(
    job: Job,
    waiting: dict[Home, catalog.HomeCatalog],
    sources: deque[_Source],
) -> None:
    for home, home_catalog in list(waiting.items()):
        home_catalog.refresh(0.0 if sources else catalog.FIRST_PASS_WAIT_SECONDS)
        snap = home_catalog.snapshot()
        if snap.fast_at is None and snap.state != "error":
            continue
        del waiting[home]
        with job.lock:
            job.counts["pending_homes"] -= 1
            job.counts["discovery_errors"] += int(
                snap.state == "error" or bool(snap.drift.read_errors)
            )
        if snap.fast_at is not None:
            sources.extendleft(reversed(_candidates(job, (snap,))))


def _ingest_source_into_ledger(
    ledger: AgentLedger,
    source: _Source,
    is_abandoned: Callable[[], bool],
) -> Generator[None, None, Counter[str]]:
    """Ingest one authorized source into *ledger*, yielding between 512 KiB append slices."""

    counters: Counter[str] = Counter()
    provider = PROVIDERS[source.home.agent]
    if source.home.agent == "gemini":
        try:
            fd = open_regular(source.path)
        except OSError:
            counters["unavailable_files"] = 1
            return counters
        try:
            info = os.fstat(fd)
            dev, ino, size, mtime_ns = info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
        finally:
            os.close(fd)
        existing = ledger.get_source(source.home_rel)
        if (
            existing is not None
            and existing.dev == dev
            and existing.ino == ino
            and existing.size == size
            and existing.mtime_ns == mtime_ns
        ):
            counters["sampled_files"] = 1
            return counters
        delta = gemini.extract_usage_document(source.path)
        if delta is None:
            ledger.replace_source_facts(
                source.path, dev=dev, ino=ino, size=size, mtime_ns=mtime_ns, facts=(), invalid=1
            )
        else:
            ledger.replace_source_facts(
                source.path,
                dev=dev,
                ino=ino,
                size=size,
                mtime_ns=mtime_ns,
                facts=delta.facts,
                turn_models=delta.turn_models,
                rate_limits=delta.rate_limits,
            )
        counters["sampled_files"] = 1
        return counters

    extract = provider.extract_usage_line
    if extract is None:
        counters["unsupported_files"] = 1
        return counters

    if source.path.name.endswith((".jsonl.gz", ".jsonl.zst")):
        res = ledger.ingest_archive_jsonl(source.path, extract)
        if res.disk_full:
            counters["index_full"] = 1
        elif res.failed:
            counters["unavailable_files"] = 1
        else:
            counters["sampled_files"] = 1
        return counters

    while True:
        if is_abandoned():
            raise _Interrupted
        res = ledger.ingest_jsonl_append(source.path, extract)
        if res.disk_full:
            counters["index_full"] = 1
            return counters
        if res.failed:
            counters["unavailable_files"] = 1
            return counters
        if not res.more:
            break
        # Yield after every 512 KiB slice so one huge multi-megabyte transcript never
        # monopolizes the scheduler or starves foreground HTTP routes on the GIL.
        yield
    counters["sampled_files"] = 1
    return counters


def _read_source_in_memory(
    source: _Source, selection: _HomeSelection, stop: threading.Event
) -> Counter[str]:
    """Memory-only fallback when the private plugin cache directory is unavailable."""

    counters: Counter[str] = Counter()
    scope_key = observation_scope_key(source.home, source.path)
    if source.home.agent == "gemini":
        delta = gemini.extract_usage_document(source.path)
        if delta is None:
            counters["invalid_records"] = 1
        else:
            for fact in delta.facts:
                selection.memory_facts.append(
                    (scope_key, usage.fact_to_observation("gemini", fact))
                )
            for lim in delta.rate_limits:
                selection.memory_limits.append(("gemini", lim))
        counters["sampled_files"] = 1
        return counters

    models: dict[str, str] = {}
    spent = 0
    limited = False
    invalid = 0
    legacy = False
    facts_found = 0
    try:
        fd = open_regular(source.path)
    except OSError:
        counters["unavailable_files"] = 1
        return counters
    fd_owned = True
    try:
        fd_owned = False
        with os.fdopen(fd, "rb") as raw_handle:
            artifact = ArtifactPath(source.path)
            stream = (
                artifact.open_binary(
                    source=raw_handle, max_output_bytes=ARCHIVE_MAX_DECOMPRESSED_BYTES
                )
                if artifact.is_compressed
                else raw_handle
            )
            with stream as handle:
                while True:
                    if stop.is_set():
                        raise _Interrupted
                    line = handle.readline(MAX_LINE_BYTES + 1)
                    if not line:
                        break
                    spent += len(line)
                    oversize = len(line) > MAX_LINE_BYTES and not line.endswith(b"\n")
                    while oversize:
                        rest = handle.readline(MAX_LINE_BYTES)
                        spent += len(rest)
                        if spent > ARCHIVE_MAX_DECOMPRESSED_BYTES:
                            limited = True
                            break
                        oversize = bool(rest) and not rest.endswith(b"\n")
                    if spent > ARCHIVE_MAX_DECOMPRESSED_BYTES:
                        limited = True
                        break
                    if len(line) > MAX_LINE_BYTES:
                        invalid += 1
                        continue
                    line_facts, line_limits, line_legacy, line_invalid = parse_meter_lines(
                        (line,), source.home.agent, models
                    )
                    for obs in line_facts:
                        selection.memory_facts.append((scope_key, obs))
                    for lim in line_limits:
                        selection.memory_limits.append((source.home.agent, lim))
                    facts_found += len(line_facts)
                    legacy = legacy or line_legacy
                    invalid += line_invalid
    except ArtifactDecompressionLimitError:
        limited = True
    except (ArtifactCompressionError, ArtifactDecompressionTimeoutError, OSError, EOFError):
        counters["unavailable_files"] = 1
        return counters
    finally:
        if fd_owned:
            os.close(fd)

    counters["sampled_files"] = 1
    counters["invalid_records"] = invalid
    counters["legacy_files"] = int(legacy and facts_found == 0)
    counters["large_archives"] = int(limited)
    return counters


def _reduce_from_selections(
    selections: dict[Home, _HomeSelection],
    ledgers: dict[Home, AgentLedger | None],
    period: str,
    now: float,
) -> tuple[dict[str, object], Counter[str]]:
    start = _range_start(period, now)
    observations: list[tuple[str, usage.Observation]] = []
    rate_limits: list[tuple[Agent, RateLimitRecord]] = []
    stats_total: Counter[str] = Counter()

    for home, sel in selections.items():
        ledger = ledgers.get(home)
        if ledger is not None:
            if sel.rel_paths:
                rows, stats = ledger.query_usage_facts_for_sources(
                    sel.rel_paths, since=start, until=now
                )
                if stats.get("query_failed"):
                    raise RuntimeError("WAL ledger usage query failed")
                for fact, revision, rel_path in rows:
                    scope_key = observation_scope_key(home, home.path / rel_path)
                    observations.append(
                        (
                            scope_key,
                            usage.fact_to_observation(home.agent, fact, revisions=revision),
                        )
                    )
                stats_total["invalid_records"] += stats["invalid"]
                stats_total["legacy_files"] += stats["legacy_only"]
                stats_total["large_archives"] += stats["limited"]
                for lim in ledger.query_latest_rate_limits(
                    rel_paths=sel.rel_paths, since=start, until=now
                ):
                    rate_limits.append((home.agent, lim))
        else:
            observations.extend(sel.memory_facts)
            rate_limits.extend(sel.memory_limits)

    reduced = usage.reduce_usage(observations, period, now, rate_limits=rate_limits)
    return reduced, stats_total


def _compute_optional_pricing(job: Job) -> dict[str, object] | None:
    if not job.include_pricing or job.period not in PRICING_RANGES:
        return None
    eligible = [home for home in job.homes if home.agent in urollup_bridge.UROLLUP_AGENTS]
    if not eligible:
        return None
    avail, ver = urollup_bridge.probe_urollup()
    if not avail.enabled:
        return {
            "engine": "urollup",
            "available": False,
            "version": ver,
            "reason": avail.summary,
            "remedy": avail.to_remedy_json(),
        }
    start = _range_start(job.period, job.now)
    summary = urollup_bridge.run_urollup_report(eligible, since=start, until=job.now)
    if summary is None:
        return {
            "engine": "urollup",
            "available": False,
            "version": ver,
            "reason": "urollup did not return a validated schema v2 report for this range.",
            "remedy": None,
        }
    return {"available": True, **summary.to_json()}


def _scan(job: Job) -> Generator[None]:
    generation = catalog.generation()
    waiting: dict[Home, catalog.HomeCatalog] = {}
    initial: list[Snapshot] = []
    ledgers: dict[Home, AgentLedger | None] = {}
    selections: dict[Home, _HomeSelection] = {}
    checkpoints: dict[Home, dict[str, tuple[int, int, int, int, int]]] = {}
    for snap in job.snapshots:
        home_cat = catalog.catalog_for(snap.home, generation)
        ledger = home_cat.open_ledger()
        ledgers[snap.home] = ledger
        selections[snap.home] = _HomeSelection(snap.home)
        if ledger is not None:
            checkpoints[snap.home] = ledger.all_source_checkpoints()
        if snap.fast_at is None and snap.home.agent != "codex":
            waiting[snap.home] = home_cat
        else:
            initial.append(snap)
    with job.lock:
        job.cache_mode = (
            "disk" if any(ledger is not None for ledger in ledgers.values()) else "memory"
        )
    source_limit = FILES_PER_HOME * max(1, len(job.snapshots))
    job.snapshots = ()
    sources = deque(_candidates(job, initial))
    initial.clear()
    in_memory_extra: Counter[str] = Counter()
    last_publish = 0.0
    last_publish_cost = 0.0
    published_processed = -1

    def _is_abandoned() -> bool:
        return job.stop.is_set() or (time.monotonic() - job.touched > IDLE_SECONDS)

    def _publish() -> None:
        nonlocal last_publish, last_publish_cost, published_processed
        t0 = time.monotonic()
        reduced, ledger_stats = _reduce_from_selections(selections, ledgers, job.period, job.now)
        with job.lock:
            job.result = reduced
            # Keep ledger-backed stats authoritative instead of double-counting on publish.
            job.counts["invalid_records"] = (
                ledger_stats["invalid_records"] + in_memory_extra["invalid_records"]
            )
            job.counts["legacy_files"] = (
                ledger_stats["legacy_files"] + in_memory_extra["legacy_files"]
            )
            job.counts["large_archives"] = (
                ledger_stats["large_archives"] + in_memory_extra["large_archives"]
            )
            published_processed = job.processed
        finished_at = time.monotonic()
        last_publish = finished_at
        last_publish_cost = max(0.0, finished_at - t0)

    warm_streak = 0
    while sources or waiting:
        if _is_abandoned():
            raise _Interrupted
        if waiting:
            _add_discovered(job, waiting, sources)
        if not sources:
            warm_streak = 0
            yield
            continue
        source = sources.popleft()
        i = job.processed + 1
        ledger = ledgers.get(source.home)
        sel = selections[source.home]
        counters: Counter[str] = Counter()
        fast_warm_hit = False
        try:
            if ledger is not None:
                cp = checkpoints.get(source.home, {}).get(source.home_rel)
                if cp is not None:
                    try:
                        st = os.lstat(source.path)
                    except OSError:
                        st = None
                    if (
                        st is not None
                        and stat.S_ISREG(st.st_mode)
                        and (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_size) == cp
                    ):
                        fast_warm_hit = True
                        counters["sampled_files"] = 1
                        sel.rel_paths.append(source.home_rel)
                if not fast_warm_hit:
                    counters = yield from _ingest_source_into_ledger(ledger, source, _is_abandoned)
                    if counters["sampled_files"]:
                        sel.rel_paths.append(source.home_rel)
            else:
                counters = _read_source_in_memory(source, sel, job.stop)
                in_memory_extra["invalid_records"] += counters["invalid_records"]
                in_memory_extra["legacy_files"] += counters["legacy_files"]
                in_memory_extra["large_archives"] += counters["large_archives"]
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_FULL:
                raise
            counters["index_full"] = 1
        except (OSError, UnsupportedSourceCapabilityError):
            counters["unavailable_files"] = 1

        with job.lock:
            job.processed = i
            job.counts["sampled_files"] += counters["sampled_files"]
            job.counts["unavailable_files"] += counters["unavailable_files"]
            job.counts["unsupported_files"] += counters["unsupported_files"]
            job.counts["index_full"] += counters["index_full"]
            if counters["sampled_files"] and len(job.seen) < source_limit:
                job.seen.add(source.served_rel)
            sync_waiting = job.sync_waiters > 0

        if fast_warm_hit:
            warm_streak += 1
            if warm_streak < WARM_SKIP_BATCH and sources:
                continue
            warm_streak = 0
        else:
            warm_streak = 0

        # Skip intermediate publishes for sync=1 callers (nobody reads partial snapshots) and
        # enforce an adaptive cooldown so large 100k+ row rollups stay bounded in CPU share.
        if not sync_waiting and sources:
            now_mono = time.monotonic()
            cooldown = max(PUBLISH_INTERVAL_SECONDS, last_publish_cost * 4.0)
            if i == 1 or (now_mono - last_publish) >= cooldown:
                _publish()
        yield

    # Publish the exact final state once if not already published at job.processed.
    if published_processed != job.processed:
        _publish()
    if job.include_pricing and job.period in PRICING_RANGES and not job.stop.is_set():
        pricing = _compute_optional_pricing(job)
        if pricing is not None:
            with job.lock:
                job.pricing = pricing


class Scheduler:
    """One cooperative worker per served root. Each folder/range gets one source per turn."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.jobs: dict[tuple[str, str, bool, float | None], Job] = {}
        self.queue: deque[tuple[Job, Generator[None]]] = deque()
        self.stop = threading.Event()
        self.started = False

    def request(
        self,
        folder: str,
        period: str,
        now: float,
        fixed: bool,
        include_pricing: bool,
        snapshots: Sequence[Snapshot],
        running: set[tuple[Home, str]],
        allowed: Allowed,
        counts: Counter[str],
        *,
        sync: bool = False,
    ) -> Job:
        with self.lock:
            key = (folder, period, include_pricing, now if fixed else None)
            job = self.jobs.get(key)
            if job and (
                job.completed is None or time.monotonic() - job.completed < REFRESH_SECONDS
            ):
                if sync:
                    with job.lock:
                        job.sync_waiters += 1
                return job
            if job and job.completed is None:
                job.stop.set()
            job = Job(
                period=period,
                now=now,
                include_pricing=include_pricing,
                snapshots=snapshots,
                homes=tuple(snap.home for snap in snapshots),
                running=running,
                allowed=allowed,
                counts=counts,
                sync_waiters=1 if sync else 0,
            )
            self.jobs[key] = job
            for old, entry in list(self.jobs.items()):
                if (
                    entry.completed is not None
                    and time.monotonic() - entry.completed >= REFRESH_SECONDS
                ):
                    del self.jobs[old]
            self.queue.appendleft((job, _scan(job)))
            if not self.started:
                self.started = True
                run = bound_cache_worker(self.run, cancel=self.cancel)
                threading.Thread(target=run, name="agents-meter-history", daemon=True).start()
            return job

    def cancel(self) -> None:
        with self.lock:
            self.stop.set()
            for job in self.jobs.values():
                job.stop.set()

    def run(self) -> None:
        try:
            while True:
                with self.lock:
                    if not self.queue:
                        self.started = False
                        return
                    job, scan = self.queue.popleft()
                try:
                    if self.stop.is_set() or job.stop.is_set():
                        raise _Interrupted
                    next(scan)
                except StopIteration:
                    scan.close()
                    job.snapshots = ()
                    with job.lock:
                        job.state = "ready"
                        job.completed = time.monotonic()
                        job.finished.set()
                except Exception as exc:
                    scan.close()
                    if not isinstance(exc, _Interrupted):
                        _LOG.warning("Agent history index could not finish", exc_info=True)
                    job.snapshots = ()
                    with job.lock:
                        job.state = "error"
                        job.completed = time.monotonic()
                        job.finished.set()
                else:
                    with self.lock:
                        self.queue.append((job, scan))
                        queued_jobs = [j for j, _ in self.queue]
                    sync_waiting = False
                    for qj in queued_jobs:
                        with qj.lock:
                            if qj.sync_waiters > 0:
                                sync_waiting = True
                                break
                    catalog.cooperative_pause(skip=sync_waiting)
        finally:
            with self.lock:
                self.started = False
                while self.queue:
                    pending_job, pending_scan = self.queue.popleft()
                    pending_scan.close()
                    pending_job.snapshots = ()
                    with pending_job.lock:
                        pending_job.state = "error"
                        pending_job.completed = time.monotonic()
                        pending_job.finished.set()


_schedulers: dict[Path, Scheduler] = {}
_lock = threading.Lock()


def query(
    root: Path,
    folder: str,
    period: str,
    now: float,
    fixed: bool,
    snapshots: Sequence[Snapshot],
    running: set[tuple[Home, str]],
    allowed: Allowed,
    counts: Counter[str],
    wait: float,
    *,
    include_pricing: bool = False,
) -> dict[str, object]:
    with _lock:
        if root not in _schedulers or _schedulers[root].stop.is_set():
            _schedulers[root] = Scheduler(root)
        scheduler = _schedulers[root]
    sync = wait > 0
    job = scheduler.request(
        folder,
        period,
        now,
        fixed,
        include_pricing,
        snapshots,
        running,
        allowed,
        counts,
        sync=sync,
    )
    if sync:
        try:
            job.finished.wait(wait)
        finally:
            with job.lock:
                job.sync_waiters = max(0, job.sync_waiters - 1)
    return job.wire()


def reset() -> None:
    with _lock:
        for scheduler in _schedulers.values():
            scheduler.cancel()
        _schedulers.clear()


register_root_callback(reset)
