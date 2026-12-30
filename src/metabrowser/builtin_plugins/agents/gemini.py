"""The Gemini CLI provider: single-document JSON chats from ``~/.gemini``.

What it reads, and nothing else, every file bounded and inside the home root:

- ``tmp/<project-slug>/chats/session-*.json``: single-document JSON chats with
  ``sessionId``, ``startTime``, ``lastUpdated``, and ``messages[]``.
- ``projects.json`` (optional, small JSON): maps project working directories to the
  ``<project-slug>`` directory names under ``tmp/``.

Never reads ``oauth_creds.json`` or ``google_accounts.json``, and handles a symlinked or
dangling ``tmp`` entry safely without raising or following links outside the home.
"""

from __future__ import annotations

import dataclasses
import json
import os
import stat
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Final

from .homes import is_within
from .kinds import GEMINI_RULES, classify, tool_family
from .model import (
    DriftCollector,
    DriftSummary,
    Event,
    Home,
    LiveSession,
    SessionSummary,
    Status,
    parse_timestamp,
)
from .readers import (
    as_dict,
    as_int,
    as_list,
    as_str,
    clip,
    open_regular,
    read_small_json,
)

if TYPE_CHECKING:
    from .catalog import CatalogEntry

AGENT: Final = "gemini"

# The measure families a Gemini CLI summary holds, each with its schema version.
FAMILY_VERSIONS: Final = {"session": 1, "drift": 1}

# The most chat files one discovery reads, newest first.
DISCOVER_LIMIT: Final = 5_000

# The most bytes of one JSON chat document read into memory. A single Gemini CLI chat is
# one JSON object rather than a stream; 32 MiB admits long multi-turn chats while bounding
# hostile or corrupted files.
MAX_CHAT_BYTES: Final = 32 * 1024 * 1024

# Tool argument keys whose value best summarizes a Gemini CLI tool call.
_TOOL_ARGUMENT_KEYS: Final = ("command", "file_path", "path", "pattern", "query", "url")


def _project_slug_map(home: Home) -> dict[str, str]:
    """Invert ``projects.json`` (``{projects: {<cwd>: <slug>}}``) into ``slug -> cwd``."""

    path = home.path / "projects.json"
    if not is_within(path, home.path):
        return {}
    data = read_small_json(path)
    if data is None:
        return {}
    projects = as_dict(data.get("projects"))
    if projects is None:
        return {}
    by_slug: dict[str, str] = {}
    for cwd, slug_raw in projects.items():
        slug = as_str(slug_raw)
        if slug and cwd:
            by_slug.setdefault(slug, cwd)
    return by_slug


def _read_chat_json(path: Path, drift: DriftCollector | None = None) -> dict[str, object] | None:
    """Read one regular ``session-*.json`` chat within :data:`MAX_CHAT_BYTES`."""

    try:
        fd = open_regular(path)
    except OSError:
        if drift is not None:
            drift.read_error("chat")
        return None
    try:
        with os.fdopen(fd, "rb") as handle:
            raw = handle.read(MAX_CHAT_BYTES + 1)
    except OSError:
        if drift is not None:
            drift.read_error("chat")
        return None
    if len(raw) > MAX_CHAT_BYTES:
        if drift is not None:
            drift.truncated = True
        return None
    try:
        return as_dict(json.loads(raw))
    except (ValueError, RecursionError):
        if drift is not None:
            drift.unknown("invalid-json")
        return None


def _text_from_content(value: object) -> str:
    """Extract plain text from a Gemini CLI message ``content`` string or part list."""

    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            else:
                obj = as_dict(item)
                if obj is not None:
                    text = as_str(obj.get("text"))
                    if text:
                        parts.append(text)
        return " ".join(parts)
    return ""


def _tool_summary(name: str, args: dict[str, object] | None) -> str:
    if not args:
        return name
    for key in _TOOL_ARGUMENT_KEYS:
        value = as_str(args.get(key))
        if value:
            return clip(f"{name} {value}")
    return name


def _is_chat_path(path: Path, home: Home) -> bool:
    """True only when *path* is a regular ``tmp/<slug>/chats/session-*.json`` inside *home*."""

    if not (path.name.startswith("session-") and path.suffix == ".json"):
        return False
    chats_dir = path.parent
    slug_dir = chats_dir.parent
    tmp_dir = home.path / "tmp"
    if chats_dir.name != "chats":
        return False
    for directory in (tmp_dir, slug_dir, chats_dir):
        try:
            if directory.is_symlink() or not directory.is_dir():
                return False
        except OSError:
            return False
    try:
        if slug_dir.parent.resolve() != tmp_dir.resolve():
            return False
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and is_within(path, home.path)


def discover(
    home: Home, limit: int = DISCOVER_LIMIT, drift: DriftCollector | None = None
) -> list[SessionSummary]:
    """Fast pass: list ``tmp/<slug>/chats/session-*.json`` safely inside *home*."""

    del drift
    tmp_dir = home.path / "tmp"
    try:
        if tmp_dir.is_symlink() or not tmp_dir.is_dir():
            return []
        with os.scandir(tmp_dir) as iterator:
            slug_entries = sorted(iterator, key=lambda e: e.name)
    except OSError:
        return []

    slug_to_cwd = _project_slug_map(home)
    candidates: list[tuple[float, str, Path, int]] = []
    for slug_entry in slug_entries:
        try:
            if slug_entry.is_symlink() or not slug_entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        chats_dir = Path(slug_entry.path) / "chats"
        try:
            if chats_dir.is_symlink() or not chats_dir.is_dir():
                continue
            with os.scandir(chats_dir) as chat_iter:
                chat_entries = list(chat_iter)
        except OSError:
            continue
        for chat_entry in chat_entries:
            name = chat_entry.name
            if not (name.startswith("session-") and name.endswith(".json")):
                continue
            try:
                if chat_entry.is_symlink() or not chat_entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            chat_path = Path(chat_entry.path)
            if not is_within(chat_path, home.path):
                continue
            try:
                info = os.lstat(chat_path)
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode):
                continue
            candidates.append((info.st_mtime, slug_entry.name, chat_path, info.st_size))

    candidates.sort(key=lambda item: (-item[0], item[2].name))
    sessions: list[SessionSummary] = []
    for mtime, slug, chat_path, size_bytes in candidates[:limit]:
        data = _read_chat_json(chat_path)
        session_id = (as_str(data.get("sessionId")) if data else None) or chat_path.stem
        started = parse_timestamp(data.get("startTime")) if data else None
        updated = parse_timestamp(data.get("lastUpdated")) if data else None
        title: str | None = None
        models: list[str] = []
        if data is not None:
            for raw_msg in as_list(data.get("messages")):
                msg = as_dict(raw_msg)
                if msg is None:
                    continue
                if title is None and as_str(msg.get("type")) == "user":
                    text = _text_from_content(msg.get("content"))
                    if text.strip():
                        title = clip(text)
                model = as_str(msg.get("model"))
                if model and model not in models:
                    models.append(model)
        sessions.append(
            SessionSummary(
                agent=AGENT,
                session_id=session_id,
                title=title,
                origin="human",
                cwd=slug_to_cwd.get(slug),
                started_at=started,
                ended_at=updated,
                last_activity=updated if updated is not None else mtime,
                size_bytes=size_bytes,
                models=tuple(models),
                status="unknown",
                source_paths=(str(chat_path),),
                family_versions={},
            )
        )
    sessions.sort(key=lambda s: (-(s.last_activity or 0.0), s.session_id))
    return sessions


def _message_events(
    msg: dict[str, object],
    *,
    session_id: str,
    ordinal: int,
    drift: DriftCollector | None,
) -> tuple[list[Event], str | None, str | None, bool]:
    """Normalize one ``messages[]`` item into ``(events, model, prompt_title, is_error)``."""

    raw_type = as_str(msg.get("type")) or "?"
    stamp = parse_timestamp(msg.get("timestamp"))
    model = as_str(msg.get("model"))
    events: list[Event] = []
    prompt_title: str | None = None
    is_error = raw_type == "error"

    def emit(
        locator: str,
        block: str | None,
        summary: str = "",
        *,
        subtype: str | None = None,
        tool: tuple[str, str] | None = None,
    ) -> None:
        kind = classify(GEMINI_RULES, raw_type, subtype, block)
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

    if raw_type == "user":
        text = _text_from_content(msg.get("content"))
        summary = clip(text) if text.strip() else ""
        prompt_title = summary or None
        emit(str(ordinal), None, summary)
        return events, model, prompt_title, False

    if raw_type == "gemini":
        for idx, raw_thought in enumerate(as_list(msg.get("thoughts"))):
            if isinstance(raw_thought, str) and raw_thought.strip():
                emit(f"{ordinal}:thought:{idx}", "thought", clip(raw_thought))
            else:
                thought = as_dict(raw_thought)
                if thought is not None:
                    subj = as_str(thought.get("subject")) or ""
                    desc = as_str(thought.get("description")) or ""
                    text = f"{subj}: {desc}".strip(": ")
                    if text:
                        emit(f"{ordinal}:thought:{idx}", "thought", clip(text))
        content = _text_from_content(msg.get("content"))
        if content.strip():
            emit(f"{ordinal}:text", "text", clip(content))
        for idx, raw_tc in enumerate(as_list(msg.get("toolCalls"))):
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
            tc_status = as_str(tc.get("status"))
            if (
                "result" in tc
                or "resultDisplay" in tc
                or tc_status in ("success", "error", "cancelled")
            ):
                display = as_str(tc.get("resultDisplay")) or _text_from_content(tc.get("result"))
                if not display and tc.get("result") is not None:
                    display = str(tc.get("result"))
                failed = tc_status == "error"
                if failed:
                    is_error = True
                emit(
                    f"{ordinal}:tool_result:{idx}",
                    "tool_result",
                    clip(display) if display else "",
                    subtype=tc_status,
                    tool=(family, label),
                )
        tokens = as_dict(msg.get("tokens"))
        if tokens is not None:
            inp = as_int(tokens.get("input")) or 0
            out = as_int(tokens.get("output")) or 0
            cached = as_int(tokens.get("cached")) or 0
            emit(f"{ordinal}:tokens", "tokens", f"in={inp} out={out} cache={cached}")
        if not events:
            emit(str(ordinal), "text", "")
        return events, model, None, is_error

    content = _text_from_content(msg.get("content"))
    emit(str(ordinal), None, clip(content) if content.strip() else "")
    return events, model, None, is_error


def stream_file(path: Path, session_id: str) -> Iterator[Event]:
    """Yield normalized events from one Gemini CLI ``session-*.json`` file."""

    data = _read_chat_json(path)
    if data is None:
        return
    for index, raw_msg in enumerate(as_list(data.get("messages")), start=1):
        msg = as_dict(raw_msg)
        if msg is None:
            continue
        events, _, _, _ = _message_events(msg, session_id=session_id, ordinal=index, drift=None)
        yield from events


def stream_session(home: Home, session: SessionSummary, source: Path | None) -> Iterator[Event]:
    """Stream events from the requested *source* or cataloged path, strictly inside ``tmp/*/chats/``."""

    target = source
    if target is None and session.source_paths:
        target = Path(session.source_paths[0])
    if target is None or not _is_chat_path(target, home):
        return
    yield from stream_file(target, session.session_id)


def summarize(home: Home, session: SessionSummary) -> tuple[SessionSummary, DriftSummary]:
    """Read one Gemini CLI chat document to fill counts, models, times, and status."""

    drift = DriftCollector()
    source = Path(session.source_paths[0]) if session.source_paths else None
    if source is None:
        return (
            dataclasses.replace(
                session,
                records=0,
                turns=0,
                status="unknown",
                family_versions=dict(FAMILY_VERSIONS),
            ),
            drift.freeze(),
        )
    try:
        info = os.lstat(source)
    except OSError:
        drift.read_error("chat")
        return dataclasses.replace(session, family_versions=dict(FAMILY_VERSIONS)), drift.freeze()
    if not stat.S_ISREG(info.st_mode) or not is_within(source, home.path):
        return dataclasses.replace(session, family_versions=dict(FAMILY_VERSIONS)), drift.freeze()

    data = _read_chat_json(source, drift)
    if data is None:
        return dataclasses.replace(session, family_versions=dict(FAMILY_VERSIONS)), drift.freeze()

    records = 0
    turns = 0
    models: list[str] = list(session.models)
    first_ts = parse_timestamp(data.get("startTime")) or session.started_at
    last_ts = parse_timestamp(data.get("lastUpdated")) or session.ended_at
    title = session.title
    last_error = False
    for index, raw_msg in enumerate(as_list(data.get("messages")), start=1):
        msg = as_dict(raw_msg)
        if msg is None:
            drift.unknown("invalid-message")
            continue
        records += 1
        if as_str(msg.get("type")) == "user":
            turns += 1
        events, model, prompt_title, is_error = _message_events(
            msg, session_id=session.session_id, ordinal=index, drift=drift
        )
        if model and model not in models:
            models.append(model)
        if title is None and prompt_title:
            title = prompt_title
        for event in events:
            if event.timestamp is not None:
                first_ts = event.timestamp if first_ts is None else min(first_ts, event.timestamp)
                last_ts = event.timestamp if last_ts is None else max(last_ts, event.timestamp)
            if event.kind not in ("context", "metering"):
                last_error = event.kind == "error"
        if is_error:
            last_error = True

    status: Status = "unknown" if records == 0 else ("failed" if last_error else "finished")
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
    return updated, drift.freeze()


def live(home: Home, now: float) -> list[LiveSession]:
    """Gemini CLI writes no verified process or lock liveness file; always returns ``[]``."""

    del home, now
    return []


def locate_by_path(
    home: Home, target: Path, entries: Sequence[CatalogEntry]
) -> CatalogEntry | None:
    """Fallback lookup for a verified ``tmp/<slug>/chats/session-*.json`` chat inside *home*."""

    if not _is_chat_path(target, home):
        return None
    try:
        resolved_target = target.resolve()
    except OSError:
        return None
    stem = target.stem
    for entry in entries:
        for raw in entry.summary.source_paths:
            try:
                if Path(raw).resolve() == resolved_target:
                    return entry
            except OSError:
                continue
        if entry.summary.session_id == stem:
            return entry
    return None
