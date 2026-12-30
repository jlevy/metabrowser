"""The Antigravity provider: conversations from ``~/.gemini/antigravity``.

What it reads, and nothing else, every file bounded and inside the home root:

- ``conversation_summaries.db`` (read-only SQLite, hardened via :func:`open_readonly`):
  the fast catalog of conversations, titles, workspace URIs, and parent/child nesting
  (``parent_conversation_id``, ``nesting_depth``). Never reads ``raw_summary`` BLOBs.
- ``brain/<uuid>/.system_generated/logs/transcript_full.jsonl`` (preferred) or
  ``transcript.jsonl`` (fallback): the per-step JSONL transcript for summaries and event
  streaming. Never double-counts both files for one conversation.
- ``presence/<uuid>.lock``: advisory ``flock`` files probed non-blockingly with
  ``LOCK_SH | LOCK_NB`` to detect live conversations without holding or breaking locks.

Never reads ``daemon/hub_*.json`` (which holds ``csrfToken``) or ``conversations/*.db``
protobuf blobs.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import sqlite3
import stat
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Final
from urllib.parse import unquote, urlparse

from .homes import is_within
from .kinds import ANTIGRAVITY_RULES, classify, tool_family
from .model import (
    DriftCollector,
    DriftSummary,
    Event,
    Home,
    LiveSession,
    SessionSummary,
    Status,
    merge_drift,
    parse_timestamp,
)
from .readers import (
    SQLITE_VALUE_MAX_BYTES,
    JsonlReader,
    as_dict,
    as_int,
    as_list,
    as_str,
    check_table,
    clip,
    edge_records,
    open_readonly,
    open_regular,
    refresh_progress,
)

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms
    fcntl = None  # type: ignore[assignment]

if TYPE_CHECKING:
    from .catalog import CatalogEntry

AGENT: Final = "antigravity"

# The measure families an Antigravity summary holds, each with its schema version.
FAMILY_VERSIONS: Final = {"session": 1, "drift": 1}

# The most conversations one discovery reads, newest first. Matches Codex's catalog cap.
DISCOVER_LIMIT: Final = 30_000

# The most characters of free-text SQLite columns read per row in SQL.
TITLE_READ_CHARS: Final = 4000

# The most presence lock files probed in one liveness check.
MAX_PRESENCE_FILES: Final = 500

# Tool argument keys whose value best summarizes an Antigravity tool invocation.
_TOOL_ARGUMENT_KEYS: Final = (
    "CommandLine",
    "Path",
    "TargetFile",
    "command",
    "path",
    "query",
    "Prompt",
    "Role",
    "focus",
)

SUMMARIES_EXPECTED: Final = frozenset(
    {
        "conversation_id",
        "title",
        "preview",
        "step_count",
        "last_modified_time",
        "workspace_uris",
        "status",
        "source",
        "project_id",
        "agent_name",
        "parent_conversation_id",
        "nesting_depth",
        "battle_id",
        "winning_conversation_id",
        "not_fully_idle",
        "killed",
        "last_user_input_time",
        "last_user_input_step_index",
        "app_data_dir",
        "raw_summary",
        "group_id",
    }
)
SUMMARIES_REQUIRED: Final = frozenset({"conversation_id"})

_SUMMARY_COLUMNS: Final = (
    "conversation_id",
    "title",
    "preview",
    "last_modified_time",
    "workspace_uris",
    "parent_conversation_id",
    "nesting_depth",
    "killed",
)
_FREE_TEXT_COLUMNS: Final = frozenset({"title", "preview", "workspace_uris"})


def _is_safe_id(value: str) -> bool:
    """True when *value* is a single safe path segment (no separators, traversal, or NUL)."""

    return (
        bool(value)
        and value not in (".", "..")
        and "/" not in value
        and "\\" not in value
        and "\x00" not in value
    )


def _select_list(columns: Iterable[str]) -> str:
    """*columns* as a SQL SELECT list with free-text columns bounded via ``octet_length``."""

    return ", ".join(
        f"CASE WHEN octet_length({c}) <= {SQLITE_VALUE_MAX_BYTES} "
        f"THEN substr({c}, 1, {TITLE_READ_CHARS}) ELSE NULL END"
        if c in _FREE_TEXT_COLUMNS
        else c
        for c in columns
    )


def _query(
    conn: sqlite3.Connection,
    sql: str,
    args: tuple[object, ...] = (),
    drift: DriftCollector | None = None,
    label: str = "",
) -> list[tuple[object, ...]]:
    try:
        refresh_progress(conn)
        return [tuple(row) for row in conn.execute(sql, args).fetchall()]  # pyright: ignore[reportAny]
    except sqlite3.Error:
        if drift is not None:
            drift.read_error(label or "query")
        return []


def _workspace_cwd(raw_uris: object) -> str | None:
    """The first ``file://`` workspace path from ``workspace_uris`` JSON, if any."""

    text = as_str(raw_uris)
    if text is None:
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = [text] if text.startswith("file://") else []
    if not isinstance(parsed, list):
        return None
    for item in parsed:
        if isinstance(item, str) and item.startswith("file://"):
            url = urlparse(item)
            if url.path:
                return unquote(url.path)
    return None


def _transcript_path(home: Home, conversation_id: str) -> tuple[Path | None, int, float | None]:
    """Preferred regular transcript path, size, and mtime for *conversation_id* inside *home*."""

    if not _is_safe_id(conversation_id):
        return None, 0, None
    brain = home.path / "brain"
    conv_dir = brain / conversation_id
    sys_dir = conv_dir / ".system_generated"
    logs_dir = sys_dir / "logs"
    for directory in (brain, conv_dir, sys_dir, logs_dir):
        try:
            if directory.is_symlink() or not directory.is_dir():
                return None, 0, None
        except OSError:
            return None, 0, None
    for name in ("transcript_full.jsonl", "transcript.jsonl"):
        candidate = logs_dir / name
        try:
            info = os.lstat(candidate)
        except OSError:
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        if not is_within(candidate, home.path):
            continue
        return candidate, info.st_size, info.st_mtime
    return None, 0, None


def _summaries_db(home: Home) -> Path | None:
    db = home.path / "conversation_summaries.db"
    try:
        info = os.lstat(db)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or not is_within(db, home.path):
        return None
    return db


def discover(
    home: Home, limit: int = DISCOVER_LIMIT, drift: DriftCollector | None = None
) -> list[SessionSummary]:
    """Fast pass: read ``conversation_summaries.db`` or fall back to walking ``brain/``."""

    drift = drift if drift is not None else DriftCollector()
    db_path = _summaries_db(home)
    if db_path is not None:
        conn = open_readonly(db_path, drift)
        if conn is None:
            return []
        try:
            actual = check_table(
                conn,
                "summaries",
                "conversation_summaries",
                SUMMARIES_EXPECTED,
                SUMMARIES_REQUIRED,
                drift,
            )
            if actual is None:
                return []
            wanted = [c for c in _SUMMARY_COLUMNS if c in actual]
            order = "last_modified_time" if "last_modified_time" in actual else "rowid"
            rows = _query(
                conn,
                f"SELECT {_select_list(wanted)} FROM conversation_summaries "
                f"ORDER BY {order} DESC LIMIT ?",
                (limit,),
                drift,
                "summaries.conversation_summaries",
            )
        finally:
            conn.close()
        return _sessions_from_rows(home, wanted, rows)
    return _discover_brain(home, limit)


def _sessions_from_rows(
    home: Home, columns: list[str], rows: list[tuple[object, ...]]
) -> list[SessionSummary]:
    records = [dict(zip(columns, row, strict=True)) for row in rows]
    children: dict[str, set[str]] = {}
    for record in records:
        cid = as_str(record.get("conversation_id"))
        parent = as_str(record.get("parent_conversation_id"))
        if cid and parent:
            children.setdefault(parent, set()).add(cid)

    sessions: list[SessionSummary] = []
    for record in records:
        cid = as_str(record.get("conversation_id"))
        if cid is None:
            continue
        transcript, size_bytes, mtime = _transcript_path(home, cid)
        parent = as_str(record.get("parent_conversation_id"))
        depth = as_int(record.get("nesting_depth")) or 0
        title = as_str(record.get("title")) or as_str(record.get("preview"))
        modified = parse_timestamp(record.get("last_modified_time"))
        sessions.append(
            SessionSummary(
                agent=AGENT,
                session_id=cid,
                title=title,
                parent_id=parent,
                child_ids=tuple(sorted(children.get(cid, ()))),
                origin="subagent" if (parent or depth > 0) else "human",
                cwd=_workspace_cwd(record.get("workspace_uris")),
                started_at=None,
                ended_at=None,
                last_activity=modified if modified is not None else mtime,
                size_bytes=size_bytes,
                status="unknown",
                source_paths=(str(transcript),) if transcript is not None else (),
                family_versions={},
            )
        )
    sessions.sort(key=lambda s: (-(s.last_activity or 0.0), s.session_id))
    return sessions


def _discover_brain(home: Home, limit: int) -> list[SessionSummary]:
    """Fallback discovery when ``conversation_summaries.db`` is absent."""

    brain = home.path / "brain"
    try:
        if brain.is_symlink() or not brain.is_dir():
            return []
        entries = sorted(os.scandir(brain), key=lambda e: e.name)
    except OSError:
        return []
    found: list[tuple[float, str, Path, int]] = []
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
            continue
        cid = entry.name
        transcript, size_bytes, mtime = _transcript_path(home, cid)
        if transcript is None:
            continue
        found.append((mtime or 0.0, cid, transcript, size_bytes))
    found.sort(key=lambda item: (-item[0], item[1]))
    sessions: list[SessionSummary] = []
    for mtime, cid, transcript, size_bytes in found[:limit]:
        head, tail = edge_records(transcript)
        first_ts: float | None = None
        last_ts: float | None = None
        title: str | None = None
        models: list[str] = []
        for record in head:
            first_ts = (
                first_ts if first_ts is not None else parse_timestamp(record.get("created_at"))
            )
            if title is None and record.get("type") == "USER_INPUT":
                text = as_str(record.get("content"))
                if text:
                    title = clip(text)
            model = as_str(record.get("model"))
            if model and model not in models:
                models.append(model)
        for record in tail:
            stamp = parse_timestamp(record.get("created_at"))
            last_ts = stamp if stamp is not None else last_ts
        sessions.append(
            SessionSummary(
                agent=AGENT,
                session_id=cid,
                title=title,
                origin="human",
                started_at=first_ts,
                ended_at=last_ts,
                last_activity=mtime or last_ts,
                size_bytes=size_bytes,
                models=tuple(models),
                status="unknown",
                source_paths=(str(transcript),),
                family_versions={},
            )
        )
    return sessions


def _tool_summary(name: str, args: dict[str, object] | None) -> str:
    if not args:
        return name
    for key in _TOOL_ARGUMENT_KEYS:
        value = as_str(args.get(key))
        if value:
            return clip(f"{name} {value}")
    return name


def _record_events(
    record: dict[str, object],
    *,
    session_id: str,
    ordinal: int,
    drift: DriftCollector | None,
) -> tuple[list[Event], str | None, str | None, str | None]:
    """Normalize one Antigravity step record into ``(events, model, prompt_title, step_status)``."""

    raw_type = as_str(record.get("type")) or "?"
    step_status = as_str(record.get("status"))
    stamp = parse_timestamp(record.get("created_at"))
    events: list[Event] = []
    model = as_str(record.get("model"))
    prompt_title: str | None = None

    def emit(
        locator: str,
        block: str | None,
        summary: str = "",
        *,
        subtype: str | None = None,
        tool: tuple[str, str] | None = None,
    ) -> None:
        kind = classify(ANTIGRAVITY_RULES, raw_type, subtype, block)
        if kind == "unknown" and drift is not None:
            parts = [p for p in (raw_type, subtype, block) if p]
            drift.unknown("/".join(parts))
        events.append(
            Event(
                session_id=session_id,
                ordinal=ordinal,
                locator=locator,
                timestamp=stamp,
                kind=kind,
                raw_type=raw_type,
                raw_subtype=subtype,
                tool_name=tool[1] if tool else None,
                tool_family=tool[0] if tool else None,
                summary=summary,
            )
        )

    if raw_type == "USER_INPUT":
        content = as_str(record.get("content")) or ""
        summary = clip(content) if content else ""
        prompt_title = summary or None
        emit(str(ordinal), None, summary, subtype=as_str(record.get("source")))
        return events, model, prompt_title, step_status

    if raw_type == "PLANNER_RESPONSE":
        thinking = as_str(record.get("thinking"))
        if thinking:
            emit(f"{ordinal}:thinking", "thinking", clip(thinking))
        content = as_str(record.get("content"))
        if content:
            emit(f"{ordinal}:text", "text", clip(content))
        for idx, raw_tc in enumerate(as_list(record.get("tool_calls"))):
            tc = as_dict(raw_tc)
            if tc is None:
                continue
            name = as_str(tc.get("name")) or "?"
            family, label = tool_family(AGENT, name)
            args = as_dict(tc.get("args"))
            emit(
                f"{ordinal}:tool:{idx}",
                "tool_call",
                _tool_summary(label, args),
                tool=(family, label),
            )
        has_tokens = any(
            as_int(record.get(k)) is not None
            for k in ("input_tokens", "output_tokens", "cache_read_tokens")
        )
        if has_tokens:
            inp = as_int(record.get("input_tokens")) or 0
            out = as_int(record.get("output_tokens")) or 0
            cached = as_int(record.get("cache_read_tokens")) or 0
            emit(f"{ordinal}:usage", "usage", f"in={inp} out={out} cache={cached}")
        if not events:
            emit(str(ordinal), "text", "")
        return events, model, None, step_status

    if raw_type == "GENERIC":
        err = as_str(record.get("error"))
        exit_code = as_int(record.get("exit_code"))
        content = as_str(record.get("content")) or ""
        is_error = step_status == "ERROR" or bool(err)
        subtype = "ERROR" if is_error else step_status
        if err:
            summary = clip(err)
        elif exit_code is not None and exit_code != 0:
            summary = clip(f"exit={exit_code} {content}".strip())
        else:
            summary = clip(content) if content else ""
        emit(str(ordinal), None, summary, subtype=subtype)
        return events, model, None, step_status

    if raw_type == "CHECKPOINT":
        content = as_str(record.get("content")) or ""
        emit(str(ordinal), None, clip(content) if content else "")
        has_tokens = any(
            as_int(record.get(k)) is not None
            for k in ("input_tokens", "output_tokens", "cache_read_tokens")
        )
        if has_tokens:
            inp = as_int(record.get("input_tokens")) or 0
            out = as_int(record.get("output_tokens")) or 0
            cached = as_int(record.get("cache_read_tokens")) or 0
            emit(f"{ordinal}:usage", "usage", f"in={inp} out={out} cache={cached}")
        return events, model, None, step_status

    if raw_type == "ERROR_MESSAGE":
        err = as_str(record.get("error")) or as_str(record.get("content")) or ""
        code = as_int(record.get("error_code"))
        prefix = f"code={code} " if code is not None else ""
        emit(str(ordinal), None, clip(f"{prefix}{err}".strip()))
        return events, model, None, "ERROR"

    if raw_type == "SYSTEM_MESSAGE":
        content = as_str(record.get("content")) or ""
        emit(
            str(ordinal),
            None,
            clip(content) if content else "",
            subtype=as_str(record.get("source")),
        )
        return events, model, None, step_status

    emit(str(ordinal), None, "", subtype=step_status)
    return events, model, None, step_status


def stream_file(path: Path, session_id: str) -> Iterator[Event]:
    """Yield normalized events from one Antigravity transcript JSONL file."""

    reader = JsonlReader(path)
    for line_no, record in reader:
        if record is None:
            continue
        events, _, _, _ = _record_events(record, session_id=session_id, ordinal=line_no, drift=None)
        yield from events


def stream(home: Home, session_id: str) -> Iterator[Event]:
    """Yield normalized events for *session_id* under *home*."""

    transcript, _, _ = _transcript_path(home, session_id)
    if transcript is None:
        return
    yield from stream_file(transcript, session_id)


def stream_session(home: Home, session: SessionSummary, source: Path | None) -> Iterator[Event]:
    """Stream events from the requested *source* or cataloged path, strictly inside *home*."""

    target = source
    if target is None and session.source_paths:
        target = Path(session.source_paths[0])
    if target is None:
        return
    try:
        info = os.lstat(target)
    except OSError:
        return
    if not stat.S_ISREG(info.st_mode) or not is_within(target, home.path):
        return
    yield from stream_file(target, session.session_id)


def schema_drift(home: Home) -> DriftSummary:
    """Check ``conversation_summaries.db`` columns once without scanning rows."""

    drift = DriftCollector()
    db_path = _summaries_db(home)
    if db_path is None:
        return drift.freeze()
    conn = open_readonly(db_path, drift)
    if conn is None:
        return drift.freeze()
    try:
        check_table(
            conn,
            "summaries",
            "conversation_summaries",
            SUMMARIES_EXPECTED,
            SUMMARIES_REQUIRED,
            drift,
        )
    finally:
        conn.close()
    return drift.freeze()


def summarize(home: Home, session: SessionSummary) -> tuple[SessionSummary, DriftSummary]:
    """Read one conversation's transcript once to fill counts, models, times, and status."""

    drift = DriftCollector()
    source = Path(session.source_paths[0]) if session.source_paths else None
    if source is None:
        updated = dataclasses.replace(
            session,
            records=0,
            turns=0,
            status="unknown",
            family_versions=dict(FAMILY_VERSIONS),
        )
        return updated, merge_drift([drift.freeze(), schema_drift(home)])
    try:
        info = os.lstat(source)
    except OSError:
        drift.read_error("transcript")
        return dataclasses.replace(session, family_versions=dict(FAMILY_VERSIONS)), drift.freeze()
    if not stat.S_ISREG(info.st_mode) or not is_within(source, home.path):
        return dataclasses.replace(session, family_versions=dict(FAMILY_VERSIONS)), drift.freeze()

    reader = JsonlReader(source)
    records = 0
    turns = 0
    models: list[str] = list(session.models)
    first_ts = session.started_at
    last_ts = session.ended_at
    title = session.title
    last_status: str | None = None
    last_raw_type: str | None = None
    for line_no, record in reader:
        if record is None:
            drift.unknown("invalid-json")
            continue
        records += 1
        raw_type = as_str(record.get("type"))
        if raw_type == "USER_INPUT":
            turns += 1
        events, model, prompt_title, step_status = _record_events(
            record, session_id=session.session_id, ordinal=line_no, drift=drift
        )
        if model and model not in models:
            models.append(model)
        if title is None and prompt_title:
            title = prompt_title
        for event in events:
            if event.timestamp is not None:
                first_ts = event.timestamp if first_ts is None else min(first_ts, event.timestamp)
                last_ts = event.timestamp if last_ts is None else max(last_ts, event.timestamp)
        last_status = step_status
        last_raw_type = raw_type
    if reader.truncated:
        drift.truncated = True

    status: Status
    if records == 0:
        status = "unknown"
    elif last_status == "ERROR" or last_raw_type == "ERROR_MESSAGE":
        status = "failed"
    else:
        status = "finished"

    updated = dataclasses.replace(
        session,
        title=title,
        started_at=first_ts,
        ended_at=last_ts,
        last_activity=last_ts if last_ts is not None else session.last_activity,
        records=records,
        turns=turns,
        models=tuple(models),
        status=status,
        family_versions=dict(FAMILY_VERSIONS),
    )
    return updated, merge_drift([drift.freeze(), schema_drift(home)])


def _is_flock_held(path: Path) -> tuple[bool, float | None]:
    """True when another process holds an exclusive advisory ``flock`` on *path*.

    Probes with non-blocking ``LOCK_SH | LOCK_NB`` so concurrent read-only probes never
    contend with each other or interfere with Antigravity. Immediately unlocks if unheld.
    """

    if fcntl is None:
        return False, None
    try:
        fd = open_regular(path)
    except OSError:
        return False, None
    try:
        mtime = os.fstat(fd).st_mtime
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True, mtime
        except OSError:
            return False, None
        else:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            return False, None
    finally:
        os.close(fd)


def live(home: Home, now: float, drift: DriftCollector | None = None) -> list[LiveSession]:
    """Conversations whose ``presence/<uuid>.lock`` currently has a held advisory lock."""

    del now
    presence_dir = home.path / "presence"
    try:
        if presence_dir.is_symlink() or not presence_dir.is_dir():
            return []
        names = sorted(n for n in os.listdir(presence_dir) if n.endswith(".lock"))[
            :MAX_PRESENCE_FILES
        ]
    except OSError:
        return []

    held: list[tuple[str, float | None]] = []
    for name in names:
        cid = name.removesuffix(".lock")
        if not _is_safe_id(cid):
            continue
        lock_path = presence_dir / name
        if not is_within(lock_path, home.path):
            continue
        locked, mtime = _is_flock_held(lock_path)
        if locked:
            held.append((cid, mtime))
    if not held:
        return []

    details: dict[str, tuple[str | None, str | None]] = {}
    db_path = _summaries_db(home)
    if db_path is not None:
        conn = open_readonly(db_path, drift)
        if conn is not None:
            try:
                actual = check_table(
                    conn,
                    "summaries",
                    "conversation_summaries",
                    SUMMARIES_EXPECTED,
                    SUMMARIES_REQUIRED,
                    drift if drift is not None else DriftCollector(),
                )
                if actual is not None:
                    wanted = [
                        c
                        for c in ("conversation_id", "title", "preview", "workspace_uris")
                        if c in actual
                    ]
                    placeholders = ", ".join("?" for _ in held)
                    rows = _query(
                        conn,
                        f"SELECT {_select_list(wanted)} FROM conversation_summaries "
                        f"WHERE conversation_id IN ({placeholders})",
                        tuple(cid for cid, _ in held),
                        drift,
                        "summaries.conversation_summaries",
                    )
                    for row in rows:
                        rec = dict(zip(wanted, row, strict=True))
                        rcid = as_str(rec.get("conversation_id"))
                        if rcid:
                            details[rcid] = (
                                _workspace_cwd(rec.get("workspace_uris")),
                                as_str(rec.get("title")) or as_str(rec.get("preview")),
                            )
            finally:
                conn.close()

    result: list[LiveSession] = []
    for cid, mtime in held:
        cwd, title = details.get(cid, (None, None))
        result.append(
            LiveSession(
                agent=AGENT,
                session_id=cid,
                source="presence-lock",
                status="running",
                cwd=cwd,
                name=title,
                updated_at=mtime,
            )
        )
    return result


def conversation_id_from_path(target: Path) -> str | None:
    """Extract ``<uuid>`` from ``brain/<uuid>/.system_generated/logs/transcript*.jsonl``."""

    parts = target.parts
    if len(parts) < 5:
        return None
    if (
        parts[-1] in ("transcript.jsonl", "transcript_full.jsonl")
        and parts[-2] == "logs"
        and parts[-3] == ".system_generated"
        and parts[-5] == "brain"
    ):
        cid = parts[-4]
        return cid if _is_safe_id(cid) else None
    return None


def locate_by_path(target: Path, entries: Sequence[CatalogEntry]) -> CatalogEntry | None:
    """Match either ``transcript.jsonl`` or ``transcript_full.jsonl`` to its catalog entry."""

    cid = conversation_id_from_path(target)
    if cid is None:
        return None
    for entry in entries:
        if entry.summary.session_id == cid:
            return entry
    return None
