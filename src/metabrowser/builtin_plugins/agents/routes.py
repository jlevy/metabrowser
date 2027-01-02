"""The ``agents`` plugin's catalog routes: ``catalog``, ``sessions``, ``session``,
``records``, and ``live``.

Each is a synchronous data-hook handler, so it runs in the server's threadpool, and none
reads a transcript to answer except ``records``, which streams one session within its
scan bound. Every other route answers from the catalog's snapshot (see :mod:`.catalog`)
and starts a background pass when the last one is old.

Parameters name a folder (``folder``, a served-root-relative directory that is or holds a
home) and, for one session, either ``agent`` with ``id`` or ``path``, the session's source
file. ``sync=1`` waits until the catalog is fully summarized, for the command line and
tests; ``now`` (Unix seconds) replaces the clock of the response and its liveness checks,
never the catalog's own pass times. One ``sync=1`` request waits at a time, for one
deadline across its homes; another answers at once with the progress so far.

Every response is a JSON object with a fixed key order. Every file path in it (``folder``,
``home``, ``source_paths``) is relative to the served root. A ``project`` is the working
directory the agent recorded, an absolute path on the machine that ran it, with the
current user's home directory shown as ``~`` and no other user's. A failure is
``{"error", "code", "param"}`` with status 400 for a bad parameter and 404 for a folder or
session that is not there.
"""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import json
import math
import os
import stat
import time
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final
from uuid import UUID

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from metabrowser.plugin_api import (
    UnsupportedSourceCapabilityError,
    build_scoped_etag,
    etag_headers,
    matches_if_none_match,
    prewarm_markdown_worker,
    relativize_path,
    resolve_directory,
    resolve_path,
    served_root,
)

from . import antigravity, claude, codex, conversation, usage, usage_history, usage_sources
from . import catalog as catalogs
from . import monitor as monitors
from .homes import home_of, homes_in
from .kinds import KINDS
from .model import (
    ORIGINS,
    Agent,
    DriftSummary,
    Event,
    Home,
    LiveSession,
    RateLimitRecord,
    SessionSummary,
    merge_drift,
    parse_timestamp,
)
from .providers import AGENTS, PROVIDERS
from .readers import as_dict, as_str, clip

# The limits below were set from the measurements recorded in :mod:`.catalog`.

# Rows a `sessions` page returns by default, and the most it will.
PAGE_DEFAULT: Final = 100
PAGE_MAX: Final = 500

# The overview's recent roster stays short; every active session is shown separately.
RECENT_ROWS: Final = 8

# Events a `records` page returns by default, and the most it will.
RECORDS_DEFAULT: Final = 200
RECORDS_MAX: Final = 2000

# The most events one `records` request examines, matching or not. A filter that matches
# rarely stops here with `truncated` and a `next_cursor` to continue from.
RECORDS_SCAN_MAX: Final = 100_000

# The most live sessions and children one response lists.
LIVE_MAX: Final = 200
CHILDREN_MAX: Final = 200

# The most characters of a live session's name or project, which come from a pid file.
LIVE_TEXT_MAX_CHARS: Final = 200

# The projects and the models a `sessions` response lists as facets, most sessions first.
PROJECT_FACET_MAX: Final = 50
MODEL_FACET_MAX: Final = 50

# The most days `catalog` reports sessions for, newest.
PER_DAY_MAX: Final = 400

# The lower bound of each session-size bucket, in bytes: 0, then 1 KiB times powers of 4
# up to 4 GiB. The last bucket has no upper bound.
SIZE_BUCKET_LOWER_BOUNDS: Final = (0, *(1024 * 4**k for k in range(12)))

# The most characters of any one parameter value read.
MAX_PARAM_CHARS: Final = 1024

SORTS: Final = (
    "activity",
    "start",
    "duration",
    "turns",
    "records",
    "size",
    "title",
    "agent",
    "origin",
    "project",
    "status",
    "model",
)
STATUSES: Final = ("running", "finished", "failed", "interrupted", "unknown")

# Maximum JSON body accepted by POST /api/plugin/agents/watch.
MAX_WATCH_BODY_BYTES: Final = 16 * 1024

# Which measure families each engine computes. Only the built-in engine exists yet.
ENGINES: Final = {"session": "builtin", "drift": "builtin"}


class _Refusal(Exception):
    """A request the route turns into a typed JSON error."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        param: str | None = None,
        progress: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.param = param
        self.progress = progress

    def response(self) -> JSONResponse:
        body: dict[str, object] = {"error": self.message, "code": self.code, "param": self.param}
        if self.progress is not None:
            body["progress"] = self.progress
        headers = {"Retry-After": "1"} if self.status == 503 else None
        return JSONResponse(body, status_code=self.status, headers=headers)


def _bad(param: str, message: str) -> _Refusal:
    return _Refusal(400, "bad_param", message, param)


# -- parameters -----------------------------------------------------------------------


def _text(request: Request, name: str) -> str | None:
    value = request.query_params.get(name)
    if value is None or value == "":
        return None
    if len(value) > MAX_PARAM_CHARS:
        raise _bad(name, f"{name} is longer than {MAX_PARAM_CHARS} characters")
    return value


def _integer(request: Request, name: str, default: int, low: int, high: int) -> int:
    raw = _text(request, name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise _bad(name, f"{name} must be an integer") from None
    if not low <= value <= high:
        raise _bad(name, f"{name} must be between {low} and {high}")
    return value


def _choice(request: Request, name: str, allowed: Sequence[str]) -> str | None:
    raw = _text(request, name)
    if raw is None:
        return None
    if raw not in allowed:
        raise _bad(name, f"{name} must be one of: {', '.join(allowed)}")
    return raw


def _choices(request: Request, name: str, allowed: Sequence[str]) -> tuple[str, ...]:
    raw = _text(request, name)
    if raw is None:
        return ()
    values = tuple(dict.fromkeys(part for part in raw.split(",") if part))
    for value in values:
        if value not in allowed:
            raise _bad(name, f"{name} values must be among: {', '.join(allowed)}")
    return values


def _moment(request: Request, name: str) -> float | None:
    raw = _text(request, name)
    if raw is None:
        return None
    try:
        seconds = float(raw)
        if not math.isfinite(seconds):
            raise _bad(name, f"{name} must be finite")
        return seconds
    except ValueError:
        pass
    parsed = parse_timestamp(raw)
    if parsed is None:
        raise _bad(name, f"{name} must be Unix seconds or an ISO 8601 time")
    return parsed


def _flag(request: Request, name: str) -> bool:
    return (_text(request, name) or "").lower() in ("1", "true", "yes")


# -- folders and sessions -------------------------------------------------------------


def _relative(path: Path) -> str | None:
    """*path* relative to the served root, ``""`` for the root, ``None`` outside it."""

    relative = relativize_path(str(path))
    if relative is None:
        return None
    if relative == ".":
        return ""
    if os.path.isabs(relative):
        return None
    return relative


def _clipped(text: str | None) -> str | None:
    """A free-text field from a file the agent wrote, as one redacted line."""

    return clip(text, LIVE_TEXT_MAX_CHARS) if text else None


def _project(cwd: str | None) -> str | None:
    """The working directory with the user's home directory shown as ``~``."""

    if cwd is None:
        return None
    user_home = os.path.expanduser("~")
    if user_home not in ("~", "/") and (cwd == user_home or cwd.startswith(user_home + os.sep)):
        return "~" + cwd[len(user_home) :]
    return cwd


@dataclass(slots=True)
class _Scope:
    """What a request resolved: its folder, its homes' snapshots, and its clock."""

    folder: str
    now: float
    snapshots: list[catalogs.Snapshot]
    homes: dict[tuple[str, str], str]  # (agent, absolute path) -> relative path
    live: list[tuple[Home, LiveSession]]

    def relative(self, home: Home) -> str:
        return self.homes[(home.agent, str(home.path))]

    def rows(self, snap: catalogs.Snapshot) -> list[tuple[SessionSummary, str, bool]]:
        """One home's sessions with its relative path and whether each is summarized.

        A session a liveness check vouched for is ``running``.
        """

        running = {item.session_id for home, item in self.live if home == snap.home}
        relative = self.relative(snap.home)
        return [
            (
                replace(e.summary, status="running")
                if e.summary.session_id in running
                else e.summary,
                relative,
                e.summarized,
            )
            for e in snap.entries
        ]

    def sessions(self) -> list[tuple[SessionSummary, str, bool]]:
        """Every session of every home, with ``running`` applied."""

        return [row for snap in self.snapshots for row in self.rows(snap)]


def _resolve_homes(folder_param: str) -> tuple[str, list[Home]]:
    try:
        resolved = resolve_directory(folder_param)
    except UnsupportedSourceCapabilityError:
        raise _Refusal(
            400, "unsupported_source", "Agent homes are read from a served folder", "folder"
        ) from None
    if resolved is None:
        raise _Refusal(404, "not_found", "No such folder", "folder")
    homes = list(homes_in(resolved))
    if not homes:
        raise _Refusal(
            404,
            "no_agent_homes",
            "This folder holds no Claude Code, Codex, or Gemini home",
            "folder",
        )
    folder = _relative(resolved)
    return ("" if folder is None else folder), homes


def _scope(
    request: Request,
    *,
    homes: list[Home] | None = None,
    folder: str | None = None,
    wait: bool = True,
    include_live: bool = True,
    summaries: bool = True,
) -> _Scope:
    if homes is None or folder is None:
        folder, homes = _resolve_homes(_text(request, "folder") or "")
    now = _moment(request, "now")
    sync = _flag(request, "sync")
    clock = now if now is not None else catalogs.CLOCK()
    snapshots: list[catalogs.Snapshot] = []
    relative: dict[tuple[str, str], str] = {}
    live: list[tuple[Home, LiveSession]] = []
    generation = catalogs.generation()
    # One request waits at a time, for one deadline shared by all its homes; a request
    # that cannot take the slot answers at once with the progress so far.
    waiting = sync and catalogs.SYNC_SLOT.acquire(blocking=False)
    deadline = time.monotonic() + catalogs.SYNC_TIMEOUT_SECONDS
    try:
        for home in homes:
            catalog = catalogs.catalog_for(home, generation)
            if waiting and not summaries:
                catalog.refresh(0.0)
            elif waiting:
                catalog.complete(max(0.0, deadline - time.monotonic()))
            else:
                catalog.refresh(catalogs.FIRST_PASS_WAIT_SECONDS if wait else 0.0)
            snapshots.append(catalog.snapshot())
            if include_live:
                live.extend((home, item) for item in catalog.live(clock, cache=(now is None)))
            home_relative = _relative(home.path)
            relative[(home.agent, str(home.path))] = "" if home_relative is None else home_relative
    finally:
        if waiting:
            catalogs.SYNC_SLOT.release()
    return _Scope(folder, clock, snapshots, relative, live)


# -- JSON shapes ----------------------------------------------------------------------


def _day(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).strftime("%Y-%m-%d")


def _source_files(paths: Iterable[str]) -> list[str]:
    files: list[str] = []
    for raw in paths:
        relative = _relative(Path(raw))
        if relative:
            files.append(relative)
    return files


def _started(session: SessionSummary) -> float | None:
    return session.started_at if session.started_at is not None else session.last_activity


def _duration(session: SessionSummary) -> float | None:
    if session.started_at is None or session.ended_at is None:
        return None
    return max(0.0, session.ended_at - session.started_at)


def _row(session: SessionSummary, home: str, summarized: bool) -> dict[str, object]:
    return {
        "agent": session.agent,
        "session_id": session.session_id,
        "home": home,
        "title": session.title,
        "parent_id": session.parent_id,
        "child_ids": list(session.child_ids),
        "origin": session.origin,
        "project": _project(session.cwd),
        "git_branch": session.git_branch,
        "started_at": session.started_at,
        "ended_at": session.ended_at,
        "last_activity": session.last_activity,
        "duration_seconds": _duration(session),
        "size_bytes": session.size_bytes,
        "records": session.records,
        "replayed_records": session.replayed_records,
        "turns": session.turns,
        "models": list(session.models),
        "status": session.status,
        "summarized": summarized,
        "source_paths": _source_files(session.source_paths),
    }


def _drift_json(drift: DriftSummary) -> dict[str, object]:
    return {"clean": drift.is_clean, **drift.to_json()}


_STATE_ORDER: Final = ("error", "scanning", "summarizing", "idle")


def _progress(scope: _Scope) -> dict[str, object]:
    snaps = scope.snapshots
    states = [s.state for s in snaps]
    state = next((s for s in _STATE_ORDER if s in states), "idle")
    total = sum(s.total for s in snaps)
    summarized = sum(s.summarized for s in snaps)
    first_pass = any(s.fast_at is None for s in snaps)
    return {
        "state": "scanning" if first_pass and state == "idle" else state,
        "total": total,
        "summarized": summarized,
        "from_cache": sum(s.from_cache for s in snaps),
        "read": sum(s.read for s in snaps),
        "failed": sum(s.failed for s in snaps),
        "complete": not first_pass
        and summarized + sum(s.failed for s in snaps) >= total
        and not any(s.pending_budget for s in snaps),
    }


def _freshness(scope: _Scope) -> dict[str, object]:
    fast = [s.fast_at for s in scope.snapshots if s.fast_at is not None]
    summary = [s.summary_at for s in scope.snapshots]
    complete = all(t is not None for t in summary)
    return {
        "fast_pass_at": min(fast) if len(fast) == len(scope.snapshots) and fast else None,
        "summary_pass_at": min(t for t in summary if t is not None)
        if complete and summary
        else None,
        "passes": sum(s.passes for s in scope.snapshots),
    }


def _cache(scope: _Scope) -> dict[str, object]:
    states = {s.cache for s in scope.snapshots}
    state = "unavailable" if "unavailable" in states else "ok" if "ok" in states else "unknown"
    return {"state": state, "write_errors": sum(s.cache_write_errors for s in scope.snapshots)}


# -- routes ---------------------------------------------------------------------------


def _scope_etag(route: str, request: Request, scope: _Scope, extra: str = "") -> str:
    """Compute a build- and state-scoped ETag for an agents route without scanning transcripts."""

    snap_tokens = [
        (
            f"{s.home.agent}:{scope.relative(s.home)}:{s.nonce}:{s.revision}:{s.state}:"
            f"{s.cache}:{s.cache_write_errors}:{s.fast_at}:{s.summary_at}:{s.passes}"
        )
        for s in scope.snapshots
    ]
    live_tokens = [
        f"{h.agent}:{scope.relative(h)}:{i.session_id}:{i.source}:{i.status}:"
        f"{i.updated_at}:{i.name}:{i.cwd}:{i.pid}"
        for h, i in sorted(scope.live, key=lambda hi: (hi[0].agent, hi[1].session_id, hi[1].source))
    ]
    query_items = sorted((k, v) for k, v in request.query_params.multi_items() if k != "sync")
    # When the caller did not pin `?now=`, fold a 60 s wall-clock bucket into the ETag so
    # relative ages and midnight-rolling activity windows never freeze behind a stale 304.
    clock_bucket = None if request.query_params.get("now") else int(scope.now // 60)
    identity = json.dumps(
        [
            route,
            catalogs.generation(),
            scope.folder,
            query_items,
            clock_bucket,
            snap_tokens,
            live_tokens,
            extra,
        ],
        separators=(",", ":"),
    )
    return build_scoped_etag(identity)


def _conditional_json(
    request: Request, etag: str, payload_fn: Callable[[], dict[str, object]]
) -> Response:
    headers = etag_headers(etag)
    if matches_if_none_match(request, etag):
        return Response(status_code=304, headers=headers)
    return JSONResponse(payload_fn(), headers=headers)


def _guarded(
    handler: Callable[[Request], dict[str, object] | Response],
) -> Callable[[Request], Response]:
    def wrapped(request: Request) -> Response:
        # Synchronous (`sync=1`) requests wait on background workers, so do not mark them as
        # interactive foreground preemption (which would throttle the very workers they wait on).
        scope = (
            contextlib.nullcontext() if _flag(request, "sync") else catalogs.foreground_request()
        )
        with scope:
            try:
                result = handler(request)
                if isinstance(result, Response):
                    return result
                return JSONResponse(result)
            except _Refusal as refusal:
                return refusal.response()

    wrapped.__name__ = handler.__name__
    wrapped.__doc__ = handler.__doc__
    return wrapped


@_guarded
def catalog_handler(request: Request) -> Response:
    """Homes, totals, size-histogram buckets, sessions per day, progress, and freshness."""

    prewarm_markdown_worker()
    scope = _scope(request)
    etag = _scope_etag("agents/catalog", request, scope)

    def build() -> dict[str, object]:
        homes: list[dict[str, object]] = []
        rows: list[tuple[SessionSummary, str, bool]] = []
        for snap in scope.snapshots:
            mine = scope.rows(snap)
            rows.extend(mine)
            times = [s.last_activity for s, _, _ in mine if s.last_activity is not None]
            provider = PROVIDERS[snap.home.agent]
            discover_limit = (
                provider.discover_limit() if provider.discover_limit is not None else None
            )
            homes.append(
                {
                    "agent": snap.home.agent,
                    "path": scope.relative(snap.home),
                    "state": snap.state,
                    "sessions": snap.total,
                    "summarized": snap.summarized,
                    "running": sum(1 for s, _, _ in mine if s.status == "running"),
                    "size_bytes": sum(s.size_bytes for s, _, _ in mine),
                    "oldest_activity": min(times) if times else None,
                    "newest_activity": max(times) if times else None,
                    "discover_limit_reached": discover_limit is not None
                    and snap.total >= discover_limit,
                }
            )
        sessions = [session for session, _, _ in rows]
        counts = [0] * len(SIZE_BUCKET_LOWER_BOUNDS)
        per_day: Counter[str] = Counter()
        for session in sessions:
            index = bisect_right(SIZE_BUCKET_LOWER_BOUNDS, session.size_bytes) - 1
            counts[index] += 1
            moment = _started(session)
            if moment is not None:
                per_day[_day(moment)] += 1
        uppers: list[int | None] = [*SIZE_BUCKET_LOWER_BOUNDS[1:], None]
        drift = merge_drift([s.drift for s in scope.snapshots])
        return {
            "folder": scope.folder,
            "now": scope.now,
            "homes": homes,
            "totals": {
                "sessions": len(sessions),
                "summarized": sum(1 for _, _, done in rows if done),
                "running": sum(1 for s in sessions if s.status == "running"),
                "size_bytes": sum(s.size_bytes for s in sessions),
                "by_agent": _counts(Counter(s.agent for s in sessions), AGENTS),
                "by_origin": _counts(Counter(s.origin for s in sessions), ORIGINS),
            },
            "size_histogram": {
                "unit": "bytes",
                "buckets": [
                    {"lower": lower, "upper": upper, "count": count}
                    for lower, upper, count in zip(
                        SIZE_BUCKET_LOWER_BOUNDS, uppers, counts, strict=True
                    )
                ],
            },
            "per_day": [
                {"day": day, "sessions": per_day[day]} for day in sorted(per_day)[-PER_DAY_MAX:]
            ],
            "progress": _progress(scope),
            "freshness": _freshness(scope),
            "cache": _cache(scope),
            "drift": _drift_json(drift),
            "engines": dict(ENGINES),
        }

    return _conditional_json(request, etag, build)


def _counts(counter: Counter[str], order: Sequence[str]) -> dict[str, int]:
    """Counts in a fixed key order: the *order* given, then anything else sorted."""

    known = {key: counter[key] for key in order if counter[key]}
    known.update({key: counter[key] for key in sorted(counter) if key not in order})
    return known


_SORT_KEYS: Final[dict[str, Callable[[SessionSummary], object]]] = {
    "activity": lambda s: s.last_activity,
    "start": _started,
    "duration": _duration,
    "turns": lambda s: s.turns,
    "records": lambda s: s.records,
    "size": lambda s: s.size_bytes,
    "title": lambda s: s.title.casefold() if s.title else None,
    "agent": lambda s: s.agent,
    "origin": lambda s: s.origin,
    "project": lambda s: _project(s.cwd),
    "status": lambda s: s.status,
    "model": lambda s: s.models[0] if s.models else None,
}


def _sorted(
    rows: list[tuple[SessionSummary, str, bool]], sort: str, descending: bool
) -> list[tuple[SessionSummary, str, bool]]:
    """Rows by *sort*, with rows lacking the value last and ties broken by identity."""

    key = _SORT_KEYS[sort]
    rows = sorted(rows, key=lambda r: (r[0].agent, r[0].session_id))
    present = [r for r in rows if key(r[0]) is not None]
    absent = [r for r in rows if key(r[0]) is None]
    present.sort(key=lambda r: key(r[0]), reverse=descending)  # pyright: ignore[reportArgumentType, reportCallIssue]
    return present + absent


@_guarded
def sessions_handler(request: Request) -> Response:
    """Filtered, sorted, paged session rows, with totals and facets over the whole folder."""

    prewarm_markdown_worker()
    agent = _choice(request, "agent", AGENTS)
    origins = _choices(request, "origin", ORIGINS)
    statuses = _choices(request, "status", STATUSES)
    project = _text(request, "project")
    model = _text(request, "model")
    since = _moment(request, "since")
    until = _moment(request, "until")
    sort = _choice(request, "sort", SORTS) or "activity"
    order = _choice(request, "order", ("asc", "desc")) or ("asc" if sort in _ASCENDING else "desc")
    limit = _integer(request, "limit", PAGE_DEFAULT, 1, PAGE_MAX)
    offset = _integer(request, "offset", 0, 0, 10**9)
    scope = _scope(request)
    etag = _scope_etag("agents/sessions", request, scope)

    def build() -> dict[str, object]:
        everything = scope.sessions()

        def keep(row: tuple[SessionSummary, str, bool]) -> bool:
            session = row[0]
            moment = _started(session)
            return (
                (agent is None or session.agent == agent)
                and (not origins or session.origin in origins)
                and (not statuses or session.status in statuses)
                and (project is None or _project(session.cwd) == project)
                and (model is None or model in session.models)
                and (since is None or (moment is not None and moment >= since))
                and (until is None or (moment is not None and moment < until))
            )

        matched = _sorted([r for r in everything if keep(r)], sort, order == "desc")
        page = matched[offset : offset + limit]
        every = [r[0] for r in everything]
        projects = Counter(p for p in (_project(s.cwd) for s in every) if p is not None)
        models = Counter(name for s in every for name in s.models)
        return {
            "folder": scope.folder,
            "now": scope.now,
            "filters": {
                "agent": agent,
                "origin": list(origins),
                "status": list(statuses),
                "project": project,
                "model": model,
                "since": since,
                "until": until,
            },
            "sort": sort,
            "order": order,
            "offset": offset,
            "limit": limit,
            "next_offset": offset + limit if offset + limit < len(matched) else None,
            "total": len(matched),
            "available": len(everything),
            "totals": {
                "size_bytes": sum(r[0].size_bytes for r in matched),
                "running": sum(1 for r in matched if r[0].status == "running"),
            },
            "facets": {
                "agent": _counts(Counter(s.agent for s in every), AGENTS),
                "origin": _counts(Counter(s.origin for s in every), ORIGINS),
                "status": _counts(Counter(s.status for s in every), STATUSES),
                "project": [
                    [name, count]
                    for name, count in sorted(projects.items(), key=lambda kv: (-kv[1], kv[0]))[
                        :PROJECT_FACET_MAX
                    ]
                ],
                "model": [
                    [name, count]
                    for name, count in sorted(models.items(), key=lambda kv: (-kv[1], kv[0]))[
                        :MODEL_FACET_MAX
                    ]
                ],
            },
            "progress": _progress(scope),
            "freshness": _freshness(scope),
            "cache": _cache(scope),
            "sessions": [_row(s, home, done) for s, home, done in page],
        }

    return _conditional_json(request, etag, build)


# What a sort ascends by default: the text columns. The others default to the largest or
# newest first, which is what a person scanning a history wants.
_ASCENDING: Final = ("title", "agent", "origin", "project", "status", "model")


@dataclass(frozen=True, slots=True)
class _Located:
    """The session a request named, with the snapshot of the home it lives in."""

    scope: _Scope
    snap: catalogs.Snapshot
    session: SessionSummary
    summarized: bool
    drift: DriftSummary
    source: Path | None = None  # the file a `path` request named

    @property
    def home(self) -> Home:
        return self.snap.home

    @property
    def relative(self) -> str:
        return self.scope.relative(self.snap.home)


def _located(scope: _Scope, snap: catalogs.Snapshot, entry: catalogs.CatalogEntry) -> _Located:
    running = any(
        h == snap.home and i.session_id == entry.summary.session_id for h, i in scope.live
    )
    session = replace(entry.summary, status="running") if running else entry.summary
    return _Located(scope, snap, session, entry.summarized, entry.drift)


def _not_found(scope: _Scope, message: str, param: str) -> _Refusal:
    """The refusal for a session the catalog does not hold.

    While a home's first pass has not listed its sessions, an absent session may only be
    one not listed yet, so the answer is the retryable ``catalog_incomplete`` (with the
    progress, so a page can show it), not a ``session_not_found`` that a page reads as
    "not in an agent home".
    """

    if any(snap.fast_at is None for snap in scope.snapshots):
        return _Refusal(
            503,
            "catalog_incomplete",
            "The session catalog is still being read; ask again",
            param,
            _progress(scope),
        )
    return _Refusal(404, "session_not_found", message, param)


def _locate(
    request: Request,
    *,
    qualified: bool = False,
    direct_file: bool = False,
    include_live: bool = True,
) -> _Located:
    """The session a request names, by ``path`` or by ``agent`` and ``id``."""

    path_param = _text(request, "path")
    if path_param is not None:
        if qualified and any(name in request.query_params for name in ("agent", "id", "home")):
            raise _bad("path", "name a session either by path or by agent, id, and home")
        try:
            target = resolve_path(path_param)
        except UnsupportedSourceCapabilityError:
            raise _Refusal(
                400, "unsupported_source", "Agent sessions are read from a served folder", "path"
            ) from None
        if target is None or not target.is_file():
            raise _Refusal(404, "not_found", "No such session file", "path")
        home = home_of(target, served_root())
        if home is None:
            raise _Refusal(404, "no_agent_homes", "This file is not inside an agent home", "path")
        # Plain transcripts (JSONL or Gemini CLI JSON chats) can page directly without waiting
        # for a cold catalog pass; compressed .zst rollouts still need catalog lineage metadata.
        can_direct = direct_file and target.suffix in (".jsonl", ".json")
        scope = _scope(
            request,
            homes=[home],
            folder=_relative(home.path) or "",
            wait=not can_direct,
            include_live=include_live,
        )
        for snap in scope.snapshots:
            for entry in snap.entries:
                if str(target) in entry.summary.source_paths:
                    return replace(_located(scope, snap, entry), source=target)
        # Two files can carry one session id (for example Antigravity's compact and full
        # transcripts, or a moved/differently-spelled Codex rollout), so each provider
        # supplies its fallback path matcher; the request still streams the file it named.
        for snap in scope.snapshots:
            locator = PROVIDERS[snap.home.agent].locate_by_path
            if locator is None:
                continue
            matched = locator(snap.home, target, snap.entries)
            if matched is not None:
                return replace(_located(scope, snap, matched), source=target)
        if can_direct:
            direct_fn = PROVIDERS[home.agent].direct_file_summary
            summary = direct_fn(home, target) if direct_fn is not None else None
            if summary is not None:
                entry = catalogs.CatalogEntry(
                    replace(summary, title=_clipped(summary.title)), key=""
                )
                return replace(_located(scope, scope.snapshots[0], entry), source=target)
        raise _not_found(scope, "No session in the catalog has that file", "path")
    agent = _choice(request, "agent", AGENTS)
    identifier = _text(request, "id")
    if agent is None or identifier is None:
        raise _bad("id", "name a session with path, or with agent and id")
    if qualified:
        if "home" not in request.query_params:
            raise _bad("home", "an agent and id require the served-relative home")
        try:
            target_dir = resolve_directory(_text(request, "home") or "")
        except UnsupportedSourceCapabilityError:
            raise _Refusal(
                400, "unsupported_source", "Agent sessions are read from a served folder", "home"
            ) from None
        matched_home = (
            next(
                (
                    item
                    for item in homes_in(target_dir)
                    if item.path == target_dir and item.agent == agent
                ),
                None,
            )
            if target_dir is not None
            else None
        )
        if matched_home is None:
            raise _Refusal(404, "no_agent_homes", "No matching agent home", "home")
        scope = _scope(
            request,
            homes=[matched_home],
            folder=_relative(matched_home.path) or "",
            include_live=include_live,
        )
    else:
        scope = _scope(request, include_live=include_live)
    for snap in scope.snapshots:
        if snap.home.agent != agent:
            continue
        for entry in snap.entries:
            if entry.summary.session_id == identifier:
                return _located(scope, snap, entry)
    raise _not_found(scope, "No such session", "id")


@_guarded
def session_handler(request: Request) -> Response:
    """One session's summary, its parent and children, and its drift."""

    prewarm_markdown_worker()
    found = _locate(request)
    session, scope = found.session, found.scope
    etag = _scope_etag("agents/session", request, scope, f"{session.agent}:{session.session_id}")

    def build() -> dict[str, object]:
        by_id = {s.session_id: (s, done) for s, _, done in scope.rows(found.snap)}
        children = [by_id[c] for c in session.child_ids if c in by_id]
        parent = by_id.get(session.parent_id) if session.parent_id else None
        relative = found.relative
        return {
            "folder": scope.folder,
            "now": scope.now,
            "session": _row(session, relative, found.summarized),
            "parent": _row(parent[0], relative, parent[1]) if parent else None,
            "children": [_row(c, relative, done) for c, done in children[:CHILDREN_MAX]],
            "children_total": len(session.child_ids),
            "drift": _drift_json(found.drift),
            "provider_sections": [],
            "progress": _progress(scope),
            "freshness": _freshness(scope),
        }

    return _conditional_json(request, etag, build)


@_guarded
def records_handler(request: Request) -> dict[str, object]:
    """One session's normalized events, filtered by kind, tool, or locator, one page."""

    kind = _choice(request, "kind", KINDS)
    tool = _text(request, "tool")
    locator = _text(request, "locator")
    limit = _integer(request, "limit", RECORDS_DEFAULT, 1, RECORDS_MAX)
    cursor = _integer(request, "cursor", 0, 0, RECORDS_SCAN_MAX)
    found = _locate(request, include_live=False)
    scope, session, relative = found.scope, found.session, found.relative

    def wanted(event: Event) -> bool:
        return (
            (kind is None or event.kind == kind)
            and (tool is None or tool in (event.tool_name, event.tool_family))
            and (locator is None or event.locator == locator)
        )

    stream = _open_stream(found)
    events: list[Event] = []
    examined = 0
    exhausted = True
    truncated = False
    try:
        # One request examines at most RECORDS_SCAN_MAX events in all, the ones before
        # the cursor included, since a stream is re-read from its start each time. A
        # scan the bound stopped has no next cursor: the next request would examine the
        # same events and stop at the same place.
        for event in stream:
            if examined >= RECORDS_SCAN_MAX or len(events) >= limit:
                exhausted = False
                truncated = examined >= RECORDS_SCAN_MAX
                break
            examined += 1
            if examined > cursor and wanted(event):
                events.append(event)
    finally:
        close = getattr(stream, "close", None)
        if callable(close):
            close()
    return {
        "folder": scope.folder,
        "session": {"agent": session.agent, "session_id": session.session_id, "home": relative},
        "filters": {"kind": kind, "tool": tool, "locator": locator},
        "cursor": cursor,
        "limit": limit,
        "examined": examined,
        "next_cursor": None if exhausted or truncated else examined,
        "truncated": truncated,
        "events": [event.to_json() for event in events],
    }


def _open_stream(found: _Located) -> Iterator[Event]:
    """The session's events from the file the catalog located, never a rescan of the home."""

    return PROVIDERS[found.home.agent].stream(found.home, found.session, found.source)


def _home_source(path: Path, home: Home) -> str | None:
    if not path.is_absolute() or not path.is_relative_to(home.path):
        return None
    relative = _relative(path)
    if not relative:
        return None
    target = resolve_path(relative)
    return relative if target is not None and target == path and target.is_file() else None


@_guarded
def conversation_handler(request: Request) -> dict[str, object]:
    """Recent, earlier, or appended conversation rows and their observed subagents."""

    prewarm_markdown_worker()
    before, after = _text(request, "before"), _text(request, "after")
    if before is not None and after is not None:
        raise _bad("before", "use either before or after")
    limit = _integer(request, "limit", conversation.DEFAULT_LIMIT, 1, conversation.MAX_LIMIT)
    raw_lookback = request.query_params.get("include_prompt")
    include_prompt = raw_lookback != "0"
    found = _locate(request, qualified=True, direct_file=True)
    session, home, relative = found.session, found.home, found.relative
    selected = _relative(found.source) if found.source else None
    scope = conversation.cursor_scope(home, session, selected)
    cursor = None
    direction = "before" if before is not None else "after"
    if (token := before or after) is not None:
        try:
            cursor = conversation.Cursor.decode(token, scope, direction)
        except ValueError as exc:
            raise _bad(direction, str(exc)) from exc

    def allowed(path: Path) -> str | None:
        return _home_source(path, home)

    candidates = (
        (found.source,) if found.source is not None else tuple(map(Path, session.source_paths))
    )
    paths = tuple(path for candidate in candidates if (path := allowed(candidate)) is not None)
    try:
        page = conversation.read_page(
            home,
            session,
            paths,
            scope,
            cursor,
            limit,
            allowed,
            include_prompt=include_prompt,
        )
    except conversation.TransientReadError:
        raise _Refusal(
            503,
            "source_busy",
            "The conversation source was being updated; ask again",
            "path",
        ) from None
    known = {item.session_id: item for item, _, _ in found.scope.rows(found.snap)}
    direct = frozenset(session.child_ids)
    result_sources: dict[str, Path | None] = {}

    def _direct_child_summary(identifier: str) -> tuple[SessionSummary | None, Path | None]:
        """Resolve an uncatalogued direct child file on disk when safe and authorized."""

        if home.agent == "antigravity" and antigravity.is_safe_id(identifier):
            logs_dir = home.path / "brain" / identifier / ".system_generated" / "logs"
            for name in ("transcript_full.jsonl", "transcript.jsonl"):
                candidate = logs_dir / name
                try:
                    if allowed(candidate) is not None:
                        summary = antigravity.file_summary(home, candidate)
                        if summary is not None:
                            return summary, candidate
                except OSError:
                    continue
        if home.agent == "claude" and found.source is not None:
            candidate = claude.result_child_source(home, found.source, identifier)
            if candidate is not None:
                try:
                    if allowed(candidate) is not None:
                        summary = claude.file_summary(home, candidate)
                        if summary is not None:
                            return summary, candidate
                except OSError:
                    return None, None
        return None, None

    def descriptor(identifier: str, recovered: Path | None = None) -> dict[str, object]:
        summary = known.get(identifier)
        mismatch = (
            recovered is not None
            and summary is not None
            and str(recovered) not in summary.source_paths
        )
        if mismatch:
            summary = None
        if summary is None and recovered is None:
            direct_summary, direct_path = _direct_child_summary(identifier)
            if direct_summary is not None:
                summary = direct_summary
            elif direct_path is not None:
                recovered = direct_path
        sources = summary.source_paths if summary else (str(recovered),) if recovered else ()
        return {
            "agent": home.agent,
            "session_id": identifier,
            "home": relative,
            "title": _clipped(summary.title) if summary else None,
            "status": summary.status if summary else "unknown",
            "last_activity": summary.last_activity if summary else None,
            "source_paths": _source_files(sources),
            "unavailable_reason": None if summary or recovered else "catalog_entry_unavailable",
        }

    def observed_child(identifier: str, spawn: bool) -> dict[str, object] | None:
        if identifier == session.session_id:
            return None
        recovered = None
        if identifier not in direct:
            if home.agent == "claude" and found.source is not None:
                if identifier not in result_sources:
                    candidate = claude.result_child_source(home, found.source, identifier)
                    try:
                        candidate = (
                            candidate if candidate is not None and allowed(candidate) else None
                        )
                    except OSError:
                        candidate = None
                    result_sources[identifier] = candidate
                recovered = result_sources[identifier]
                if recovered is None:
                    return None
            elif home.agent == "antigravity":
                if identifier not in known:
                    return None
            else:
                if home.agent != "codex" or not spawn or identifier in known:
                    return None
                try:
                    if str(UUID(identifier)) != identifier:
                        return None
                except ValueError:
                    return None
        return {
            **descriptor(identifier, recovered),
            "relation_kind": "spawn"
            if spawn
            else "reference"
            if home.agent == "codex"
            else "result",
            "relation_source": "result_record"
            if recovered is not None
            else "spawn_record"
            if spawn
            else "catalog_and_record",
        }

    return {
        "session": _row(session, relative, found.summarized),
        "source": page.source(),
        "before": page.before,
        "after": page.after,
        "more": page.more,
        "reset": page.reset,
        "lookback_pages": page.lookback_pages,
        "rows": conversation.project_rows(page, session, observed_child),
        "family": {
            "parent": descriptor(session.parent_id) if session.parent_id else None,
            "children": [descriptor(identifier) for identifier in session.child_ids[:CHILDREN_MAX]],
            "children_total": len(session.child_ids),
        },
    }


def _overview_group(session: SessionSummary | None, summarized: bool) -> str:
    """Classify recorded origin, never a title or a stale running status.

    Claude's discovery pass cannot distinguish a scheduled first prompt from a human
    prompt. Keep that origin unknown until the summary pass reads it.
    """

    if session is None:
        return "unknown"
    if session.parent_id or session.origin in ("subagent", "review", "scheduled", "automation"):
        return "automated"
    if session.origin == "human" and (session.agent != "claude" or summarized):
        return "human"
    return "unknown"


@_guarded
def live_handler(request: Request) -> Response:
    """Active and recent rosters from one liveness and catalog snapshot."""

    scope = _scope(request, wait=False)
    etag = _scope_etag("agents/live", request, scope)

    def build() -> dict[str, object]:
        sessions = scope.sessions()
        known = {
            (session.agent, session.session_id, rel): (session, done)
            for session, rel, done in sessions
        }
        rows: list[dict[str, object]] = []
        ordered = sorted(
            scope.live, key=lambda hi: (-(hi[1].updated_at or 0.0), hi[1].agent, hi[1].session_id)
        )
        for home, item in ordered:
            relative = scope.homes[(home.agent, str(home.path))]
            found = known.get((item.agent, item.session_id, relative))
            session, done = found if found else (None, False)
            rows.append(
                {
                    "agent": item.agent,
                    "session_id": item.session_id,
                    "home": relative,
                    "group": _overview_group(session, done),
                    "origin": session.origin if session else None,
                    "source": item.source,
                    "status": item.status,
                    "project": _clipped(_project(item.cwd)),
                    "name": _clipped(item.name),
                    "title": session.title if session else None,
                    "models": list(session.models) if session else [],
                    "started_at": session.started_at if session else None,
                    "source_paths": _source_files(session.source_paths) if session else [],
                    "pid": item.pid,
                    "updated_at": item.updated_at,
                }
            )
        active = {(row["agent"], row["session_id"], row["home"]) for row in rows}
        recent = [
            row for row in sessions if (row[0].agent, row[0].session_id, row[1]) not in active
        ]
        # Select the short roster from the existing snapshot without sorting the full
        # catalog or reading any additional source files on the live polling path.
        newest = heapq.nsmallest(
            RECENT_ROWS,
            recent,
            key=lambda row: (
                -(row[0].last_activity if row[0].last_activity is not None else float("-inf")),
                row[0].agent,
                row[0].session_id,
                row[1],
            ),
        )
        return {
            "folder": scope.folder,
            "now": scope.now,
            "total": len(rows),
            "sessions": rows[:LIVE_MAX],
            "recent": {
                "total": len(recent),
                "limit": RECENT_ROWS,
                "sessions": [
                    {**_row(session, home, done), "group": _overview_group(session, done)}
                    for session, home, done in newest
                ],
            },
        }

    return _conditional_json(request, etag, build)


@_guarded
def usage_handler(request: Request) -> dict[str, object]:
    """Metered responses in a trailing time range across all four providers."""

    period = _choice(request, "range", tuple(usage.RANGES)) or "live"
    live_bucket = _choice(request, "bucket", tuple(usage.LIVE_BUCKETS))
    if live_bucket is not None and period != "live":
        raise _bad("bucket", "bucket applies to the live range")
    include_pricing = _flag(request, "pricing")
    requested_now = _moment(request, "now")
    if requested_now is not None and not 0 <= requested_now <= 253402300799:
        raise _bad("now", "expected an epoch time between 1970 and 9999")
    deadline = time.monotonic() + catalogs.SYNC_TIMEOUT_SECONDS
    scope = _scope(request, wait=False, summaries=period == "live")
    covered: Counter[str] = Counter()
    sources: set[str] = set()
    facts: list[tuple[str, usage.Observation]] = []
    rate_limits: list[tuple[Agent, RateLimitRecord]] = []
    for snap in scope.snapshots:
        covered["pending_homes"] += int(snap.fast_at is None)
        covered["empty_codex_catalogs"] += int(
            snap.home.agent == "codex" and snap.fast_at is not None and not snap.entries
        )
        covered["limited_homes"] += int(
            snap.home.agent == "codex" and snap.total >= codex.DISCOVER_LIMIT
        )
        covered["discovery_errors"] += int(snap.state == "error" or bool(snap.drift.read_errors))
        if period != "live":
            continue
        running = {item.session_id for home, item in scope.live if home == snap.home}
        entries = [entry.summary for entry in snap.entries]
        if snap.fast_at is None and snap.home.agent == "codex":
            entries = codex.discover(snap.home, limit=usage_sources.FILES_PER_HOME)
        facts.extend(
            usage_sources.sample_home(
                snap.home,
                entries,
                running,
                _home_source,
                covered,
                sources,
                rate_limits=rate_limits,
            )
        )
    if period != "live":
        result = usage_history.query(
            served_root(),
            scope.folder,
            period,
            scope.now,
            requested_now is not None,
            scope.snapshots,
            {(home, item.session_id) for home, item in scope.live},
            _home_source,
            covered,
            max(0.0, deadline - time.monotonic()) if _flag(request, "sync") else 0.0,
            include_pricing=include_pricing,
        )
        return {"folder": scope.folder, **result}
    result = usage.reduce_usage(
        facts, period, scope.now, live_bucket=live_bucket, rate_limits=rate_limits
    )
    return {
        "folder": scope.folder,
        **result,
        "coverage": usage_sources.coverage_json(covered, sources),
    }


@_guarded
def turn_activity_handler(request: Request) -> dict[str, object]:
    """Peak distinct Codex sessions with a recorded turn underway, by clock interval."""

    from . import turn_history

    period = _choice(request, "range", tuple(usage.RANGES)) or "live"
    folder, homes = _resolve_homes(_text(request, "folder") or "")
    requested = _moment(request, "now")
    now = catalogs.CLOCK() if requested is None else requested
    if not 0 <= now <= 253402300799:
        raise _bad("now", "expected an epoch time between 1970 and 9999")
    result = turn_history.query(
        served_root(),
        folder,
        period,
        now,
        requested is not None,
        homes,
        _home_source,
        turn_history.QUERY_SECONDS if _flag(request, "sync") else 0.0,
    )
    return {"folder": folder, **result}


async def _read_watch_body(request: Request) -> dict[str, object]:
    """Read and parse a bounded JSON body for ``POST /api/plugin/agents/watch``."""

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_WATCH_BODY_BYTES:
            raise _Refusal(
                413,
                "payload_too_large",
                f"Watch request body exceeds {MAX_WATCH_BODY_BYTES} bytes",
            )
        chunks.append(chunk)
    raw = b"".join(chunks).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except ValueError:
        raise _bad("body", "Request body must be valid JSON") from None
    obj = as_dict(parsed)
    if obj is None:
        raise _bad("body", "Request body must be a JSON object")
    return obj


def _body_str(body: dict[str, object], key: str) -> str | None:
    raw = body.get(key)
    if raw is None or raw == "":
        return None
    val = as_str(raw)
    if val is None:
        raise _bad(key, f"{key} must be a string")
    if len(val) > MAX_PARAM_CHARS:
        raise _bad(key, f"{key} is longer than {MAX_PARAM_CHARS} characters")
    return val


def _apply_watch_request(body: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Synchronous watch resolution and lease mutation (run off the event loop)."""

    action = _body_str(body, "action") or "watch"
    if action not in ("watch", "unwatch"):
        raise _bad("action", "action must be one of: watch, unwatch")
    raw_ttl = body.get("ttl")
    ttl = monitors.DEFAULT_WATCH_TTL_SECONDS
    if raw_ttl is not None:
        if isinstance(raw_ttl, bool) or not isinstance(raw_ttl, (int, float)):
            raise _bad("ttl", "ttl must be a finite number of seconds")
        ttl = float(raw_ttl)
        if not math.isfinite(ttl) or ttl <= 0:
            raise _bad("ttl", "ttl must be a finite positive number of seconds")

    lease_id = _body_str(body, "lease_id")
    path_param = _body_str(body, "path")
    folder_param = _body_str(body, "folder")
    agent_param = _body_str(body, "agent")
    session_id_param = _body_str(body, "id") or _body_str(body, "session_id")
    scope_param = _body_str(body, "scope")
    if scope_param is not None and scope_param not in ("home", "session"):
        raise _bad("scope", "scope must be one of: home, session")

    is_session = scope_param == "session" or path_param is not None or session_id_param is not None
    mon = monitors.monitor()
    if is_session:
        target_path: Path | None = None
        rel_path: str | None = None
        resolved_agent = None
        resolved_sid = session_id_param
        if path_param is not None:
            try:
                target = resolve_path(path_param)
            except UnsupportedSourceCapabilityError:
                raise _Refusal(
                    400,
                    "unsupported_source",
                    "Agent sessions are read from a served folder",
                    "path",
                ) from None
            if target is None:
                raise _Refusal(404, "not_found", "No such session file", "path")
            try:
                info = os.lstat(target)
            except OSError:
                raise _Refusal(404, "not_found", "No such session file", "path") from None
            if not stat.S_ISREG(info.st_mode):
                raise _Refusal(404, "not_found", "No such session file", "path")
            home = home_of(target, served_root())
            if home is None:
                raise _Refusal(
                    404, "no_agent_homes", "This file is not inside an agent home", "path"
                )
            provider = PROVIDERS[home.agent]
            if provider.is_transcript_path is not None and not provider.is_transcript_path(
                home, target
            ):
                raise _Refusal(
                    404,
                    "not_found",
                    "This file is not a recognized session transcript",
                    "path",
                )
            homes_tuple = (home,)
            rel_folder = _relative(home.path) or ""
            rel_path = _relative(target)
            target_path = target
            resolved_agent = home.agent
        else:
            if agent_param is None or agent_param not in AGENTS or resolved_sid is None:
                raise _bad("id", "session watch requires path, or agent and id")
            rel_folder, resolved_homes = _resolve_homes(folder_param or "")
            matching = [h for h in resolved_homes if h.agent == agent_param]
            if not matching:
                raise _Refusal(
                    404, "no_agent_homes", f"No {agent_param} home in this folder", "agent"
                )
            homes_tuple = tuple(matching)
            resolved_agent = matching[0].agent
        key = monitors.WatchKey(
            kind="session",
            folder=rel_folder,
            agent=resolved_agent,
            session_id=resolved_sid,
            path=rel_path,
        )
        if action == "unwatch":
            removed = mon.unwatch(key, lease_id=lease_id)
            return 200, {
                "action": "unwatch",
                "scope": "session",
                "folder": rel_folder,
                "agent": resolved_agent,
                "session_id": resolved_sid,
                "path": rel_path,
                "accepted": removed,
                "ttl_seconds": 0.0,
                "active_watches": mon.active_count(),
            }
        accepted, applied_ttl = mon.watch(
            key, homes_tuple, target_path=target_path, ttl_seconds=ttl, lease_id=lease_id
        )
        return (200 if accepted else 429), {
            "action": "watch",
            "scope": "session",
            "folder": rel_folder,
            "agent": resolved_agent,
            "session_id": resolved_sid,
            "path": rel_path,
            "accepted": accepted,
            "ttl_seconds": applied_ttl,
            "active_watches": mon.active_count(),
        }

    rel_folder, resolved_homes = _resolve_homes(folder_param or "")
    key = monitors.WatchKey(kind="home", folder=rel_folder)
    if action == "unwatch":
        removed = mon.unwatch(key, lease_id=lease_id)
        return 200, {
            "action": "unwatch",
            "scope": "home",
            "folder": rel_folder,
            "agent": None,
            "session_id": None,
            "path": None,
            "accepted": removed,
            "ttl_seconds": 0.0,
            "active_watches": mon.active_count(),
        }
    accepted, applied_ttl = mon.watch(
        key, tuple(resolved_homes), ttl_seconds=ttl, lease_id=lease_id
    )
    return (200 if accepted else 429), {
        "action": "watch",
        "scope": "home",
        "folder": rel_folder,
        "agent": None,
        "session_id": None,
        "path": None,
        "accepted": accepted,
        "ttl_seconds": applied_ttl,
        "active_watches": mon.active_count(),
    }


async def watch_handler(request: Request) -> JSONResponse:
    """``POST /api/plugin/agents/watch`` — register, renew, or release a session monitor lease."""

    def _run(body: dict[str, object]) -> tuple[int, dict[str, object]]:
        with catalogs.foreground_request():
            return _apply_watch_request(body)

    try:
        body = await _read_watch_body(request)
        status, payload = await asyncio.to_thread(_run, body)
        return JSONResponse(payload, status_code=status)
    except _Refusal as refusal:
        return refusal.response()
