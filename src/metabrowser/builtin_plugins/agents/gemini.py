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
    UsageDelta,
    UsageFactRecord,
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


def is_transcript_path(home: Home, target: Path) -> bool:
    """True only when *target* is a regular ``tmp/<slug>/chats/session-*.json`` inside *home*."""

    return _is_chat_path(target, home)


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
    # Stat-only fast pass: never open or parse `session-*.json` during discovery.
    # Titles, models, timestamps, and status are filled lazily by `summarize()`.
    for mtime, slug, chat_path, size_bytes in candidates[:limit]:
        sessions.append(
            SessionSummary(
                agent=AGENT,
                session_id=chat_path.stem,
                title=None,
                origin="human",
                cwd=slug_to_cwd.get(slug),
                started_at=None,
                ended_at=None,
                last_activity=mtime,
                size_bytes=size_bytes,
                models=(),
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
) -> tuple[list[Event], str | None, str | None, bool, bool]:
    """Normalize one ``messages[]`` item into ``(events, model, prompt_title, is_error, is_interrupted)``."""

    raw_type = as_str(msg.get("type")) or "?"
    stamp = parse_timestamp(msg.get("timestamp"))
    model = as_str(msg.get("model"))
    events: list[Event] = []
    prompt_title: str | None = None
    is_error = raw_type == "error"
    msg_status = as_str(msg.get("status"))
    is_interrupted = msg_status in ("cancelled", "canceled", "interrupted")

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
        return events, model, prompt_title, False, False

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
                or tc_status in ("success", "error", "cancelled", "canceled", "interrupted")
            ):
                display = as_str(tc.get("resultDisplay")) or _text_from_content(tc.get("result"))
                if not display and tc.get("result") is not None:
                    display = str(tc.get("result"))
                if tc_status == "error":
                    is_error = True
                elif tc_status in ("cancelled", "canceled", "interrupted"):
                    is_interrupted = True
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
        return events, model, None, is_error, is_interrupted

    content = _text_from_content(msg.get("content"))
    emit(str(ordinal), None, clip(content) if content.strip() else "")
    return events, model, None, is_error, is_interrupted


def stream_file(path: Path, session_id: str) -> Iterator[Event]:
    """Yield normalized events from one Gemini CLI ``session-*.json`` file."""

    data = _read_chat_json(path)
    if data is None:
        return
    for index, raw_msg in enumerate(as_list(data.get("messages")), start=1):
        msg = as_dict(raw_msg)
        if msg is None:
            continue
        events, _, _, _, _ = _message_events(msg, session_id=session_id, ordinal=index, drift=None)
        yield from events


def stream_session(home: Home, session: SessionSummary, source: Path | None) -> Iterator[Event]:
    """Stream events from the requested *source* or cataloged path, strictly inside ``tmp/*/chats/``."""

    target = source
    if target is None and session.source_paths:
        target = Path(session.source_paths[0])
    if target is None or not _is_chat_path(target, home):
        return
    yield from stream_file(target, session.session_id)


def _token_count(value: object) -> int | None:
    number = as_int(value)
    return number if number is not None and 0 <= number <= 2**53 - 1 else None


def extract_usage_document(path: Path) -> UsageDelta | None:
    """Extract deduplicated message-level token observations from one Gemini CLI chat JSON."""

    try:
        mtime = os.lstat(path).st_mtime
    except OSError:
        mtime = 0.0
    data = _read_chat_json(path)
    if data is None:
        return None
    fallback_at = parse_timestamp(data.get("lastUpdated")) or mtime
    chat_scope = as_str(data.get("sessionId")) or path.stem
    facts: list[UsageFactRecord] = []
    for index, raw_msg in enumerate(as_list(data.get("messages")), start=1):
        msg = as_dict(raw_msg)
        if msg is None:
            continue
        tokens = as_dict(msg.get("tokens"))
        if tokens is None:
            continue
        inp = _token_count(tokens.get("input"))
        out = _token_count(tokens.get("output"))
        if inp is None or out is None:
            continue
        at = parse_timestamp(msg.get("timestamp")) or fallback_at
        cached = _token_count(tokens.get("cached"))
        if cached is not None and cached > inp:
            cached = None
        thoughts = _token_count(tokens.get("thoughts"))
        raw_model = as_str(msg.get("model"))
        model = clip(raw_model, 160) if raw_model else None
        raw_id = as_str(msg.get("id")) or f"msg:{index}"
        response_id = f"{chat_scope}:{raw_id}"
        facts.append(
            UsageFactRecord(
                response_id=response_id,
                at=at,
                model=model,
                input_tokens=inp,
                output_tokens=out,
                cached_input=cached,
                reasoning_output=thoughts,
            )
        )
    return UsageDelta(facts=tuple(facts), primary=bool(facts))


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
    last_status: Status = "finished"
    for index, raw_msg in enumerate(as_list(data.get("messages")), start=1):
        msg = as_dict(raw_msg)
        if msg is None:
            drift.unknown("invalid-message")
            continue
        records += 1
        if as_str(msg.get("type")) == "user":
            turns += 1
        events, model, prompt_title, is_error, is_interrupted = _message_events(
            msg, session_id=session.session_id, ordinal=index, drift=drift
        )
        if model and model not in models:
            models.append(model)
        if title is None and prompt_title:
            title = prompt_title
        saw_substantive = False
        for event in events:
            if event.timestamp is not None:
                first_ts = event.timestamp if first_ts is None else min(first_ts, event.timestamp)
                last_ts = event.timestamp if last_ts is None else max(last_ts, event.timestamp)
            if event.kind not in ("context", "metering"):
                saw_substantive = True
                if event.kind == "error" or event.raw_subtype == "error":
                    last_status = "failed"
                elif event.raw_subtype in ("cancelled", "canceled", "interrupted"):
                    last_status = "interrupted"
                else:
                    last_status = "finished"
        if not saw_substantive:
            if is_error:
                last_status = "failed"
            elif is_interrupted:
                last_status = "interrupted"

    status: Status = "unknown" if records == 0 else last_status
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


def file_summary(home: Home, file: Path) -> SessionSummary | None:
    """Read one addressed Gemini CLI chat's stat metadata without scanning all chats."""

    if not _is_chat_path(file, home):
        return None
    try:
        info = os.lstat(file)
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode):
        return None
    slug = file.parent.parent.name
    slug_to_cwd = _project_slug_map(home)
    return SessionSummary(
        agent=AGENT,
        session_id=file.stem,
        title=None,
        origin="human",
        cwd=slug_to_cwd.get(slug),
        started_at=None,
        ended_at=None,
        last_activity=info.st_mtime,
        size_bytes=info.st_size,
        models=(),
        status="unknown",
        source_paths=(str(file),),
        family_versions={},
    )


def read_chat_json(path: Path) -> dict[str, object] | None:
    """Read one regular ``session-*.json`` chat within :data:`MAX_CHAT_BYTES`."""

    return _read_chat_json(path)
