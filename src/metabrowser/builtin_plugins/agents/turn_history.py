"""Background queries for recorded Codex turn concurrency via isolated guest SQLite reads.

One process-wide query owns the database/aggregation budget. An overlapping request for
a different range receives ``indexing`` until that range can start. Finished answers retain
only chart buckets and coverage; session IDs and turn rows do not enter the cache.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Final

from cachetools import TTLCache

from metabrowser.plugin_api import bound_cache_worker, register_root_callback

from . import codex, usage
from .model import Home
from .readers import GuestSqliteConnection, as_str, open_readonly, refresh_progress, table_columns
from .turn_activity import TurnSpan, activity_buckets, codex_turn_spans

# A 90-day read across 176,069 terminal turns used 61.6 MiB beyond baseline, with
# one 5.78 s cold read and sweep (2026-12-04). Stop within that measured row envelope.
MAX_TURNS: Final = 176_069
# Two such cold reads allow for transient I/O contention; slower stores report partial coverage.
QUERY_SECONDS: Final = 12
# Reuse a moving chart for one short inspection, then include newly completed turns.
REFRESH_SECONDS: Final = 30

type Answer = dict[str, object]
type CacheKey = tuple[Path, str, str, float | None]
type Allowed = Callable[[Path, Home], str | None]


@dataclass(slots=True)
class Work:
    done: threading.Event = field(default_factory=threading.Event)
    stop: threading.Event = field(default_factory=threading.Event)
    failed: bool = False


_lock = threading.Lock()
_active: Work | None = None
_cache: TTLCache[CacheKey, Answer] = TTLCache[CacheKey, Answer](
    maxsize=len(usage.RANGES) + 2, ttl=REFRESH_SECONDS
)


def _connection(path: Path | None, home: Home, allowed: Allowed) -> GuestSqliteConnection | None:
    if path is None or allowed(path, home) is None:
        return None
    return open_readonly(path)


def _sessions(
    conn: GuestSqliteConnection,
    home: Home,
    start: float,
    interrupted: Callable[[], bool],
    remaining_seconds: float,
) -> tuple[dict[str, str], bool]:
    """Read only indexed candidate IDs and their segment filenames, without session summaries."""
    refresh_progress(conn, deadline_seconds=max(0.2, remaining_seconds))
    columns = table_columns(conn, "threads", strict=True) or frozenset()
    if {"updated_at_ms", "updated_at"} <= columns:
        predicate = "updated_at_ms >= ? OR (updated_at_ms IS NULL AND updated_at >= ?)"
        bounds: tuple[object, ...] = (start * 1000, start)
    elif "updated_at_ms" in columns:
        predicate, bounds = "updated_at_ms >= ?", (start * 1000,)
    else:
        predicate, bounds = "updated_at >= ?", (start,)
    path_max = os.pathconf(home.path, "PC_PATH_MAX") if hasattr(os, "pathconf") else 4096
    rows = conn.execute(
        f"SELECT id, substr(rollout_path, 1, ?) FROM threads WHERE {predicate} LIMIT ?",
        (path_max, *bounds, codex.DISCOVER_LIMIT + 1),
        max_rows=codex.DISCOVER_LIMIT + 1,
    )
    sessions: dict[str, str] = {}
    directories: set[Path] = set()
    partial = False
    for index, row in enumerate(rows):
        if interrupted() or index == codex.DISCOVER_LIMIT:
            partial = True
            break
        session = as_str(row[0])
        if session is None:
            continue
        raw = as_str(row[1])
        sessions[session] = f"{home.path}\0{session}"
        if raw:
            candidate = Path(raw)
            parent = (candidate if candidate.is_absolute() else home.path / candidate).parent
            if any(
                parent.is_relative_to(home.path / part)
                for part in ("sessions", "archived_sessions")
            ):
                directories.add(parent)
    for directory in directories:
        if interrupted():
            return sessions, True
        try:
            if directory.resolve(strict=True) != directory:
                partial = True
                continue
            with os.scandir(directory) as entries:
                for entry in entries:
                    if interrupted():
                        return sessions, True
                    owner = codex.rollout_thread_id(entry.name)
                    if (
                        owner is not None
                        and owner in sessions
                        and entry.is_file(follow_symlinks=False)
                    ):
                        for alias in codex.history_ids(owner, (entry.name,)):
                            sessions[alias] = sessions[owner]
        except OSError:
            partial = True
    return sessions, partial


def _read(
    period: str,
    now: float,
    homes: Sequence[Home],
    allowed: Allowed,
    stop: threading.Event | None,
) -> Answer:
    duration, width = usage.RANGES["90d"] if period == "all" else usage.RANGES[period]
    start = now - duration
    out: Answer = {
        "metric": "codex-turn-concurrency",
        "range": period,
        "start": start,
        "now": now,
        "bucket_seconds": width,
        "buckets": [],
    }
    notes: list[str] = []
    read = 0
    turns_read = 0
    limited = False
    deadline = time.monotonic() + QUERY_SECONDS
    timed_out = False
    catalog_partial = False

    def turns() -> Iterator[TurnSpan]:
        nonlocal read, turns_read, limited, timed_out, catalog_partial
        assert stop is not None
        cancelled = stop.is_set

        def interrupted() -> bool:
            return cancelled() or time.monotonic() >= deadline

        for home in homes:
            if interrupted():
                timed_out = not cancelled()
                return
            try:
                catalog_conn = _connection(codex.state_db(home), home, allowed)
                if catalog_conn is None:
                    continue
                with closing(catalog_conn):
                    sessions, partial = _sessions(
                        catalog_conn,
                        home,
                        start,
                        interrupted,
                        deadline - time.monotonic(),
                    )
                    catalog_partial |= partial
                conn = _connection(codex.history_db(home), home, allowed)
                if conn is None:
                    continue
                with closing(conn):
                    refresh_progress(conn, deadline_seconds=max(0.2, deadline - time.monotonic()))
                    for turn in codex_turn_spans(
                        conn, sessions, start, now, max_rows=MAX_TURNS - turns_read + 1
                    ):
                        if stop.is_set():
                            return
                        if turns_read == MAX_TURNS:
                            limited = True
                            read += 1
                            return
                        turns_read += 1
                        yield turn
                    read += 1
            except (OSError, sqlite3.Error):
                if time.monotonic() >= deadline:
                    timed_out = True
                    return
                if stop.is_set():
                    return

    state = "indexing"
    if not homes:
        state = "unavailable"
        notes.append("No Codex home in this folder.")
    elif stop is not None:
        buckets = activity_buckets(turns(), start, now, width)
        if read or turns_read:
            state = "ready"
            out["buckets"] = [asdict(bucket) for bucket in buckets]
        else:
            state = "unavailable"
        if read < len(homes) and not (limited or timed_out):
            notes.append("Some Codex turn stores were unavailable or lacked timing columns.")
        if limited:
            notes.append("The turn read limit was reached.")
        if timed_out:
            notes.append("The database time budget was reached.")
        if catalog_partial:
            notes.append("Session discovery was incomplete.")
        notes.append(
            "Only recorded terminal Codex turns with both timestamps are counted. "
            "Open turns and subsecond intervals with equal endpoints are excluded."
        )
    out["coverage"] = {
        "state": state,
        "partial": True,
        "notes": notes,
        "codex_homes": len(homes),
        "read_homes": read,
        "turn_intervals": turns_read,
    }
    return out


def query(
    root: Path,
    folder: str,
    period: str,
    now: float,
    fixed: bool,
    selected: Sequence[Home],
    allowed: Allowed,
    wait: float,
) -> Answer:
    global _active
    homes = [home for home in selected if home.agent == "codex"]
    pending = _read(period, now, homes, allowed, None)
    if not homes:
        return pending
    key: CacheKey = (root, folder, period, now if fixed else None)
    deadline = time.monotonic() + wait

    def run(work: Work) -> None:
        def fill() -> None:
            try:
                answer = _read(period, now, homes, allowed, work.stop)
            except Exception:
                work.failed = True
                return
            with _lock:
                if not work.stop.is_set():
                    _cache[key] = answer

        bound = bound_cache_worker(fill, cancel=work.stop.set)

        def finish() -> None:
            global _active
            try:
                bound()
            except Exception:
                work.failed = True
            finally:
                with _lock:
                    if _active is work:
                        _active = None
                work.done.set()

        threading.Thread(target=finish, name="agents-turn-history", daemon=True).start()

    while True:
        with _lock:
            cached = _cache.get(key)
            if cached is not None:
                return cached
            work = _active
            if work is None:
                work = Work()
                _active = work
                run(work)
        if wait <= 0 or not work.done.wait(max(0.0, deadline - time.monotonic())):
            return pending
        if work.stop.is_set() or work.failed:
            return pending
        if time.monotonic() >= deadline:
            with _lock:
                return _cache.get(key, pending)


def reset() -> None:
    global _active
    with _lock:
        if _active is not None:
            _active.stop.set()
            _active.done.set()
        _active = None
        _cache.clear()


register_root_callback(reset)
