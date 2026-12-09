"""Range-driven background indexing, shared by the home view and CLI."""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections import Counter, deque
from collections.abc import Callable, Generator, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
    UnsupportedSourceCapabilityError,
    bound_cache_worker,
    register_root_callback,
)

from . import catalog, codex, usage, usage_index
from .catalog import Snapshot
from .model import DriftCollector, Home
from .usage_sources import FILES_PER_HOME, coverage_json

_LOG = logging.getLogger(__name__)
# Historic ranges are snapshots. Reuse one briefly when a user switches ranges;
# the next pass checks each authorized file generation, resuming plain appends.
REFRESH_SECONDS: Final = 30
# An unattended archive scan can decompress many gigabytes. Checkpoint at each
# file so choosing this range again can resume after its last viewer has left.
IDLE_SECONDS: Final = 90

Allowed = Callable[[Path, Home], str | None]


@dataclass(slots=True)
class Job:
    period: str
    now: float
    snapshots: Sequence[Snapshot]
    running: set[tuple[Home, str]]
    allowed: Allowed
    counts: Counter[str]
    result: dict[str, object] = field(init=False)
    state: str = "indexing"
    cache_mode: str = "opening"
    stop: threading.Event = field(default_factory=threading.Event)
    processed: int = 0
    total: int = 0
    seen: set[str] = field(default_factory=set)
    touched: float = field(default_factory=time.monotonic)
    completed: float | None = None
    finished: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.result = usage.reduce_usage((), self.period, self.now)

    def wire(self) -> dict[str, object]:
        with self.lock:
            self.touched = time.monotonic()
            coverage = coverage_json(self.counts, self.seen)
            notes = list(cast_notes(coverage["notes"]))
            if self.state == "indexing":
                notes.insert(0, "Indexing sources for this time range.")
            if self.state == "error":
                notes.insert(0, "The historical index could not finish this pass.")
            if self.counts["undecoded_archives"]:
                notes.append("Zstandard metering requires Python with compression.zstd.")
            if self.counts["large_archives"]:
                notes.append("Some decompressed archives exceeded the per-file read limit.")
            if self.counts["index_full"]:
                notes.append("The private metering index reached its storage limit.")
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
                    "undecoded_archives": self.counts["undecoded_archives"],
                    "large_archives": self.counts["large_archives"],
                    "sources_omitted": max(0, self.counts["sampled_files"] - len(self.seen)),
                }
            )
            return {**self.result, "coverage": coverage}


def cast_notes(value: object) -> list[str]:
    return [n for n in value if isinstance(n, str)] if isinstance(value, list) else []


def _candidates(root: Path, job: Job, snapshots: Sequence[Snapshot]) -> list[usage_index.Source]:
    start = job.now - usage.RANGES[job.period][0]
    found: dict[str, usage_index.Source] = {}
    counts: Counter[str] = Counter()
    for snap in snapshots:
        home = snap.home
        directories = ("projects",) if home.agent == "claude" else ("sessions", "archived_sessions")
        if snap.fast_at is None and home.agent == "codex":
            drift = DriftCollector()
            rows = codex.discover(home, since=start, allowed=job.allowed, drift=drift)
            counts["pending_homes"] -= 1
            counts["limited_homes"] += int(len(rows) >= codex.DISCOVER_LIMIT)
            counts["discovery_errors"] += int(bool(drift.read_errors))
            counts["empty_codex_catalogs"] += int(not rows and bool(drift.missing_columns))
        else:
            rows = [entry.summary for entry in snap.entries]
        for s in rows:
            if (
                s.last_activity is not None
                and s.last_activity < start
                and (home, s.session_id) not in job.running
            ):
                continue
            if not s.source_paths:
                counts["unavailable_sessions"] += 1
            for raw in s.source_paths:
                path = Path(raw)
                if not path.name.endswith((".jsonl", ".jsonl.zst", ".jsonl.gz")):
                    counts["unsupported_files"] += 1
                    continue
                relative = (
                    job.allowed(path, home)
                    if any(path.is_relative_to(home.path / d) for d in directories)
                    else None
                )
                if relative is None:
                    counts["unavailable_files"] += 1
                    continue
                found[relative] = usage_index.Source(
                    relative, str(home.path.relative_to(root)), home.agent, s.last_activity or 0
                )
    with job.lock:
        job.counts.update(counts)
        job.total += len(found)
    # Alternate ends of the activity interval. A cold pass can show evidence
    # several hours back before it finishes indexing the most active sessions.
    pending = deque(sorted(found.values(), key=lambda s: (s.activity, s.path)))
    order: list[usage_index.Source] = []
    while pending:
        order.append(pending.popleft())
        if pending:
            order.append(pending.pop())
    return order


def _add_discovered(
    root: Path,
    job: Job,
    waiting: dict[Home, catalog.HomeCatalog],
    sources: deque[usage_index.Source],
) -> None:
    for home, home_catalog in list(waiting.items()):
        # With known files, take a nonblocking snapshot. When no files remain,
        # wait on the catalog's discovery event for one scheduler turn.
        home_catalog.refresh(0 if sources else catalog.FIRST_PASS_WAIT_SECONDS)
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
            sources.extendleft(reversed(_candidates(root, job, (snap,))))


def _scan(index: usage_index.Index, job: Job) -> Generator[None]:
    generation = catalog.generation()
    waiting: dict[Home, catalog.HomeCatalog] = {}
    initial: list[Snapshot] = []
    for snap in job.snapshots:
        if snap.fast_at is None and snap.home.agent != "codex":
            waiting[snap.home] = catalog.catalog_for(snap.home, generation)
        else:
            initial.append(snap)
    source_limit = FILES_PER_HOME * len(job.snapshots)
    job.snapshots = ()
    sources = deque(_candidates(index.root, job, initial))
    initial.clear()
    # Each job owns its connection and temporary source selection; the root
    # scheduler advances just one job at a time, serializing all index writes.
    with closing(index.connect()) as db:
        db.set_progress_handler(lambda: int(job.stop.is_set()), 25000)
        job.cache_mode = "disk" if db.execute("PRAGMA database_list").fetchone()[2] else "memory"
        while sources or waiting:
            if job.stop.is_set() or time.monotonic() - job.touched > IDLE_SECONDS:
                raise usage_index.Interrupted
            if waiting:
                _add_discovered(index.root, job, waiting, sources)
            if not sources:
                yield
                continue
            source = sources.popleft()
            i = job.processed + 1
            counters: Counter[str] = Counter()
            try:
                scan = usage_index.index_source(db, source, job.stop)
                counters["sampled_files"] = 1
                counters["invalid_records"] = scan.invalid
                counters["legacy_files"] = int(scan.legacy and not scan.primary)
                counters["large_archives"] = int(scan.limited)
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_FULL:
                    raise
                counters["index_full"] = 1
            except usage_index.UnsupportedArchive:
                counters["undecoded_archives"] = 1
            except (OSError, UnsupportedSourceCapabilityError, *usage_index.archive_errors()):
                counters["unavailable_files"] = 1
            # Full aggregation reads only metering rows. Space partial snapshots
            # geometrically so a long backfill avoids quadratic work.
            publish = i & (i - 1) == 0 or i == job.total
            result = (
                usage.reduce_ordered(usage_index.ordered(db), job.period, job.now)
                if publish
                else None
            )
            with job.lock:
                job.processed = i
                job.counts.update(counters)
                if counters["sampled_files"] and len(job.seen) < source_limit:
                    job.seen.add(source.path)
                if result is not None:
                    job.result = result
            yield


class Scheduler:
    """One writer per root. Each folder and range gets one source per turn."""

    def __init__(self, root: Path) -> None:
        self.index = usage_index.Index(root)
        self.lock = threading.Lock()
        self.jobs: dict[tuple[str, str], Job] = {}
        self.queue: deque[tuple[Job, Generator[None]]] = deque()
        self.stop = threading.Event()
        self.started = False

    def request(
        self,
        folder: str,
        period: str,
        now: float,
        fixed: bool,
        snapshots: Sequence[Snapshot],
        running: set[tuple[Home, str]],
        allowed: Allowed,
        counts: Counter[str],
    ) -> Job:
        with self.lock:
            key = folder, period
            job = self.jobs.get(key)
            if (
                job
                and (not fixed or job.now == now)
                and (job.completed is None or time.monotonic() - job.completed < REFRESH_SECONDS)
            ):
                return job
            if job and job.completed is None:
                job.stop.set()
            job = Job(period, now, snapshots, running, allowed, counts)
            self.jobs[key] = job
            # Explicit CLI clocks are arbitrary; retain only recent completed jobs.
            for old, entry in list(self.jobs.items()):
                if (
                    entry.completed is not None
                    and time.monotonic() - entry.completed >= REFRESH_SECONDS
                ):
                    del self.jobs[old]
            self.queue.appendleft((job, _scan(self.index, job)))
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
            self.index.close()

    def run(self) -> None:
        while True:
            with self.lock:
                if not self.queue:
                    self.started = False
                    return
                job, scan = self.queue.popleft()
            try:
                if self.stop.is_set() or job.stop.is_set():
                    raise usage_index.Interrupted
                next(scan)
            except (
                StopIteration,
                usage_index.Interrupted,
                OSError,
                sqlite3.Error,
                ValueError,
                RuntimeError,
            ) as exc:
                scan.close()
                if not isinstance(exc, (StopIteration, usage_index.Interrupted)):
                    _LOG.warning("Agent history index could not finish", exc_info=True)
                job.snapshots = ()
                with job.lock:
                    job.state = "ready" if isinstance(exc, StopIteration) else "error"
                    job.completed = time.monotonic()
                    job.finished.set()
            else:
                with self.lock:
                    self.queue.append((job, scan))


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
) -> dict[str, object]:
    with _lock:
        if root not in _schedulers or _schedulers[root].stop.is_set():
            _schedulers[root] = Scheduler(root)
        scheduler = _schedulers[root]
    job = scheduler.request(folder, period, now, fixed, snapshots, running, allowed, counts)
    if wait > 0:
        job.finished.wait(wait)
    return job.wire()


def reset() -> None:
    with _lock:
        for scheduler in _schedulers.values():
            scheduler.cancel()
        _schedulers.clear()


register_root_callback(reset)
