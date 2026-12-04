"""Bounded conversation pages of provider records and their projected content."""

from __future__ import annotations

import binascii
import hashlib
import json
import os
import sqlite3
from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path
from typing import Final

from metabrowser.plugin_api import (
    FOLLOW_ANCHOR_BYTES,
    FOLLOW_PAGE_BYTES,
    ArtifactPath,
    UnsupportedSourceCapabilityError,
    open_follow_file,
    stat_result_generation,
)

from . import codex
from .model import Home, SessionSummary, parse_timestamp
from .readers import as_dict, as_list, as_str, open_readonly, table_columns

DEFAULT_LIMIT: Final = 40
MAX_LIMIT: Final = 200
_INDEX_COLUMNS: Final = frozenset(
    {"thread_id", "rollout_ordinal", "created_at_ms", "item_json", "item_type"}
)


def _digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()[:24]


@dataclass(frozen=True, slots=True)
class Cursor:
    scope: str
    direction: str
    origin: str
    incarnation: str
    offset: int
    anchor: str
    size: int = 0
    generation: str = ""

    def encode(self) -> str:
        value = [
            1,
            self.scope,
            self.direction,
            self.origin,
            self.incarnation,
            self.offset,
            self.anchor,
            self.size,
            self.generation,
        ]
        return urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode()

    @classmethod
    def decode(cls, token: str, scope: str, direction: str) -> Cursor:
        try:
            version, expected_scope, side, origin, incarnation, offset, anchor, size, generation = (
                json.loads(urlsafe_b64decode(token))
            )
        except (binascii.Error, UnicodeError, ValueError, TypeError, RecursionError) as exc:
            raise ValueError("Invalid conversation cursor") from exc
        if (
            version != 1
            or expected_scope != scope
            or side != direction
            or origin not in ("rollout", "indexed")
            or not isinstance(incarnation, str)
            or not isinstance(anchor, str)
            or type(offset) is not int
            or not 0 <= offset <= (1 << 63) - 1
            or type(size) is not int
            or not 0 <= size <= (1 << 63) - 1
            or not isinstance(generation, str)
        ):
            raise ValueError("Invalid conversation cursor")
        return cls(scope, direction, origin, incarnation, offset, anchor, size, generation)


@dataclass(frozen=True, slots=True)
class Record:
    position: int
    raw: bytes | str | None
    timestamp: float | None = None
    item_type: str | None = None
    omitted: str | None = None


@dataclass(frozen=True, slots=True)
class Page:
    kind: str
    path: str | None
    generation: str | None
    records: tuple[Record, ...] = ()
    before: str | None = None
    after: str | None = None
    more: bool = False
    reset: bool = False
    notices: tuple[str, ...] = ()

    def source(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "path": self.path,
            "watch_path": self.path if self.kind == "rollout" else None,
            "generation": self.generation,
            "notices": list(self.notices),
        }


def cursor_scope(home: Home, session: SessionSummary, path: str | None) -> str:
    return _digest(repr((home.agent, home.path, session.session_id, path)).encode())


def _line_records(block: bytes, start: int, *, reverse: bool) -> Iterator[Record]:
    if reverse:
        end = block.rfind(b"\n")
        while end >= 0:
            begin = block.rfind(b"\n", 0, end) + 1
            line = block[begin:end].removesuffix(b"\r")
            if line.strip():
                yield Record(start + begin, line)
            end = begin - 1
        return
    begin = 0
    while (end := block.find(b"\n", begin)) >= 0:
        line = block[begin:end].removesuffix(b"\r")
        if line.strip():
            yield Record(start + begin, line)
        begin = end + 1


def _anchor(fd: int, offset: int) -> str:
    head = os.pread(fd, min(offset, FOLLOW_ANCHOR_BYTES), 0)
    left = max(0, offset - FOLLOW_ANCHOR_BYTES)
    return _digest(head + os.pread(fd, offset - left, left))


def _file_page(fd: int, path: str, scope: str, cursor: Cursor | None, limit: int) -> Page:
    stat = os.fstat(fd)
    size = stat.st_size
    generation = stat_result_generation(stat)
    incarnation = _digest(f"{path}:{stat.st_dev}:{stat.st_ino}".encode())
    reset = cursor is not None and (
        cursor.origin != "rollout"
        or cursor.incarnation != incarnation
        or cursor.offset > size
        or size < cursor.size
        or (size == cursor.size and cursor.generation != generation)
        or cursor.anchor != _anchor(fd, cursor.offset)
    )
    if reset:
        cursor = None

    after = cursor is not None and cursor.direction == "after"
    end = cursor.offset if cursor is not None and not after else size
    start = cursor.offset if after and cursor is not None else max(0, end - FOLLOW_PAGE_BYTES)
    block = os.pread(fd, min(end - start, FOLLOW_PAGE_BYTES), start)
    previous = os.pread(fd, 1, start - 1) if start else b"\n"
    skip = block.find(b"\n") + 1 if previous != b"\n" else 0
    notices: list[str] = []
    if previous != b"\n" and skip == 0:
        records: list[Record] = []
    else:
        records = list(
            islice(_line_records(block[skip:], start + skip, reverse=not after), limit + 1)
        )
    if after:
        visible = records[:limit]
        complete_end = start + block.rfind(b"\n") + 1
        next_at = records[limit].position if len(records) > limit else complete_end
        if next_at == start and len(block) == FOLLOW_PAGE_BYTES:
            # Do not repeatedly reread a line larger than one page. The next
            # page discards its continuation through the first newline.
            next_at = start + len(block)
            notices.append("A record larger than the read window was omitted.")
        more = len(records) > limit or (next_at < end and len(block) == FOLLOW_PAGE_BYTES)
        before_at = None
    else:
        visible = list(reversed(records[:limit]))
        next_at = start + block.rfind(b"\n") + 1
        if next_at == start and len(block) == FOLLOW_PAGE_BYTES:
            next_at = end
            notices.append("A record larger than the read window was omitted.")
        before_at = visible[0].position if visible else start
        more = False

    def token(side: str, offset: int) -> str:
        return Cursor(
            scope, side, "rollout", incarnation, offset, _anchor(fd, offset), size, generation
        ).encode()

    lower = token("before", before_at) if before_at else None
    upper = token("after", next_at)
    current = os.fstat(fd)
    # The same bytes and adjacent preceding byte are still coherent if a
    # writer only appended while this page was being read.
    if stat_result_generation(current) != generation and (
        current.st_size <= size
        or os.pread(fd, len(block), start) != block
        or (start > 0 and os.pread(fd, 1, start - 1) != previous)
        or (cursor is not None and _anchor(fd, cursor.offset) != cursor.anchor)
    ):
        raise OSError("conversation source changed during a read")
    if reset:
        notices.append("Source changed; this page restarts the conversation window.")
    return Page(
        "rollout", path, generation, tuple(visible), lower, upper, more, reset, tuple(notices)
    )


def _indexed_page(
    home: Home,
    session: SessionSummary,
    scope: str,
    cursor: Cursor | None,
    limit: int,
    allowed: Callable[[Path], str | None],
) -> Page | None:
    path = codex.history_db(home)
    # Even a provider-selected database must remain inside the authorized home.
    relative = allowed(path) if path is not None else None
    if path is None or relative is None:
        return None
    conn = open_readonly(path)
    if conn is None:
        return None
    with closing(conn):
        columns = table_columns(conn, "thread_items")
        if not columns or not columns >= _INDEX_COLUMNS:
            return None
        # Require an index ordered by (thread, ordinal) to bound work on every
        # page. Older catalogs without it continue to use their rollout files.
        unique = conn.execute(
            "SELECT name FROM pragma_index_list('thread_items') WHERE \"unique\"=1 AND partial=0"
        )
        if not any(
            [
                col[0]
                for col in conn.execute(
                    "SELECT name FROM pragma_index_info(?) ORDER BY seqno", (name,)
                )
            ]
            == ["thread_id", "rollout_ordinal"]
            for (name,) in unique
        ):
            return None
        if (
            conn.execute(
                "SELECT 1 FROM thread_items WHERE thread_id=? LIMIT 1", (session.session_id,)
            ).fetchone()
            is None
        ):
            return None
        stat = path.stat()
        incarnation = _digest(f"{path.name}:{stat.st_dev}:{stat.st_ino}".encode())
        reset = cursor is not None and (
            cursor.origin != "indexed" or cursor.incarnation != incarnation
        )
        if reset:
            cursor = None
        after = cursor is not None and cursor.direction == "after"
        sign = ">" if after else "<"
        order = "ASC" if after else "DESC"
        point = cursor.offset if cursor else (1 << 63) - 1
        rows = conn.execute(
            f"SELECT rollout_ordinal, created_at_ms, item_type, CASE WHEN length(CAST(item_json AS BLOB)) <= ? THEN item_json END "
            f"FROM thread_items WHERE thread_id=? AND rollout_ordinal {sign} ? ORDER BY rollout_ordinal {order} LIMIT ?",
            (FOLLOW_PAGE_BYTES, session.session_id, point, limit + 1),
        )
        records: list[Record] = []
        spent = 0
        overflow = False
        for ordinal, created, item_type, raw in rows:
            omitted = "record_too_large" if raw is None else None
            if isinstance(raw, str):
                try:
                    raw = raw.encode("utf-8")
                except UnicodeError:
                    raw, omitted = None, "invalid_json"
            elif raw is not None and not isinstance(raw, bytes):
                raw, omitted = None, "invalid_json"
            size = len(raw) if raw is not None else 0
            if len(records) == limit or (records and spent + size > FOLLOW_PAGE_BYTES):
                overflow = True
                break
            spent += size
            records.append(
                Record(
                    ordinal,
                    raw,
                    parse_timestamp(created),
                    as_str(item_type) or "",
                    omitted,
                )
            )
    if not after:
        records.reverse()

    def token(direction: str, offset: int) -> str:
        return Cursor(scope, direction, "indexed", incarnation, offset, "").encode()

    lower = token("before", records[0].position) if records and overflow and not after else None
    upper = token("after", records[-1].position if records else (point if after else 0))
    notices = ("Source changed; this page restarts the conversation window.",) if reset else ()
    return Page(
        "indexed", relative, None, tuple(records), lower, upper, after and overflow, reset, notices
    )


def read_page(
    home: Home,
    session: SessionSummary,
    paths: Sequence[str],
    scope: str,
    cursor: Cursor | None,
    limit: int,
    allowed: Callable[[Path], str | None],
) -> Page:
    """Read the newest accessible plain segment, or Codex's ordered item index."""
    notices: list[str] = []
    for path in reversed(paths):
        if ArtifactPath(Path(path)).is_compressed or Path(path).suffix in (".zst", ".zstd"):
            continue
        try:
            with open_follow_file(path) as fd:
                page = _file_page(fd, path, scope, cursor, limit)
            if len(paths) > 1:
                return replace(
                    page, notices=(*page.notices, "Showing the selected rollout segment.")
                )
            return page
        except (OSError, UnsupportedSourceCapabilityError):
            notices.append("A rollout segment was unavailable during the read.")
    if home.agent == "codex":
        try:
            page = _indexed_page(home, session, scope, cursor, limit, allowed)
            if page is not None:
                return page
        except (OSError, sqlite3.Error):
            notices.append("The Codex history index was unavailable during the read.")
    if not notices:
        notices.append("No readable plain rollout or supported Codex history index was found.")
    return Page("unavailable", None, None, notices=tuple(notices))


def _non_json_number(_: str) -> object:
    raise ValueError("invalid JSON number")


def decode_json_object(raw: bytes | str) -> dict[str, object] | None:
    """Decode an object only if it can be represented as finite UTF-8 wire JSON."""
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        value: object = json.loads(text, parse_constant=_non_json_number)
        obj = as_dict(value)
        if obj is not None:
            json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
            return obj
    except (ValueError, UnicodeError, RecursionError):
        pass
    return None


def _decode(record: Record) -> tuple[dict[str, object] | None, str | None]:
    if record.raw is None:
        return None, record.omitted
    obj = decode_json_object(record.raw)
    return (obj, None) if obj is not None else (None, "invalid_json")


def _body(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2) if value is not None else ""


def _text_blocks(value: object) -> str:
    if isinstance(value, str):
        return value
    return "\n\n".join(
        text
        for part in as_list(value)
        if (text := as_str(part) or as_str((as_dict(part) or {}).get("text")))
    )


@dataclass(frozen=True, slots=True)
class Presentation:
    kind: str
    role: str | None = None
    heading: str | None = None
    text: str | None = None
    tool: str | None = None
    child_ids: tuple[str, ...] = ()
    spawn: bool = False


def _message(role: str, text: str) -> Presentation:
    return Presentation("prompt" if role == "user" else "text", role, text=text)


def _name(value: object) -> str:
    return (as_str(value) or "").replace("_", "").lower()


def _item(item: dict[str, object], reported_type: str | None) -> Presentation:
    item_type = _name(reported_type or item.get("type"))
    if item_type in ("usermessage", "agentmessage"):
        role = "user" if item_type == "usermessage" else "assistant"
        return _message(role, _text_blocks(item.get("content")) or as_str(item.get("text")) or "")
    if item_type == "reasoning":
        summary = _text_blocks(
            item.get("summary_text") or item.get("summaryText") or item.get("summary")
        )
        content = _text_blocks(
            item.get("raw_content") or item.get("rawContent") or item.get("content")
        )
        return Presentation(
            "thinking",
            heading="Reasoning summary"
            if summary
            else "Reasoning"
            if content
            else "Reasoning (no readable content)",
            text=summary or content or None,
        )
    if item_type in ("contextcompaction", "compaction"):
        return Presentation("context", heading="Context compacted")
    if item_type == "subagentactivity":
        identifier = as_str(item.get("agent_thread_id") or item.get("agentThreadId"))
        action = as_str(item.get("kind"))
        return Presentation(
            "tool-result",
            heading="Subagent activity",
            text=action,
            child_ids=(identifier,) if identifier else (),
            spawn=action == "spawned",
        )
    if item_type == "collabagenttoolcall":
        tool = as_str(item.get("tool")) or "Agent tool"
        spawn = _name(tool) == "spawnagent"
        ids = (
            tuple(
                v
                for value in as_list(
                    item.get("receiverThreadIds") or item.get("receiver_thread_ids")
                )
                if (v := as_str(value))
            )
            if spawn or _name(tool) in ("wait", "sendinput", "closeagent", "resumeagent")
            else ()
        )
        return Presentation(
            "tool-result",
            heading=tool,
            tool=tool,
            text=_body(item.get("prompt")),
            child_ids=ids,
            spawn=spawn,
        )
    if item_type in (
        "commandexecution",
        "mcptoolcall",
        "dynamictoolcall",
        "websearch",
        "filechange",
        "imageview",
        "imagegeneration",
        "plan",
        "todolist",
    ):
        tool = as_str(item.get("tool")) or as_str(item.get("type")) or reported_type
        details = (
            item.get("aggregatedOutput")
            or item.get("aggregated_output")
            or item.get("result")
            or item.get("changes")
            or item.get("plan")
            or item.get("command")
            or item.get("arguments")
        )
        return Presentation("tool-result", heading=tool, text=_body(details), tool=tool)
    return Presentation("context", heading=reported_type or as_str(item.get("type")))


def _codex(record: dict[str, object], item_type: str | None) -> tuple[Presentation, ...]:
    if item_type is not None:
        return (_item(record, item_type),)
    raw_type = as_str(record.get("type"))
    payload = as_dict(record.get("payload")) or {}
    subtype = as_str(payload.get("type")) or ""
    if raw_type == "response_item":
        if subtype == "agent_message":
            return (
                Presentation(
                    "agent-message",
                    heading="Agent message",
                    text=_text_blocks(payload.get("content")),
                ),
            )
        role = as_str(payload.get("role"))
        if subtype == "message" and role in ("user", "assistant"):
            assert role is not None
            if role == "user":
                content = [
                    part
                    for part in as_list(payload.get("content"))
                    if not _text_blocks([part])
                    .lstrip()
                    .startswith(("<environment_context>", "# AGENTS.md instructions for "))
                ]
                return (_message(role, _text_blocks(content)),) if content else ()
            return (_message(role, _text_blocks(payload.get("content"))),)
        if subtype == "reasoning":
            return (_item(payload, None),)
        if subtype.endswith("_call_output"):
            return (
                Presentation(
                    "tool-result", heading="Tool output", text=_body(payload.get("output"))
                ),
            )
        if subtype.endswith("_call"):
            tool = as_str(payload.get("name")) or subtype
            details = payload.get("arguments") or payload.get("input") or payload.get("action")
            return (Presentation("tool-call", heading=tool, text=_body(details), tool=tool),)
    if raw_type == "event_msg":
        if subtype == "item_completed" and (item := as_dict(payload.get("item"))) is not None:
            return (_item(item, None),)
        if subtype in ("user_message", "agent_message"):
            role = "user" if subtype == "user_message" else "assistant"
            return (_message(role, _text_blocks(payload.get("message"))),)
        if subtype in ("error", "turn_aborted"):
            return (
                Presentation(
                    "error",
                    heading=subtype,
                    text=_body(payload.get("message") or payload.get("reason")),
                ),
            )
        if subtype in ("agent_reasoning", "agent_reasoning_section_break"):
            return ()
    if raw_type == "compacted" or subtype == "context_compacted":
        return (Presentation("context", heading="Context compacted"),)
    if raw_type == "token_usage_record" or subtype == "token_count":
        return (Presentation("metering", heading="Recorded usage"),)
    return (Presentation("context", heading=subtype or raw_type),)


def _claude(
    record: dict[str, object], session_id: str, is_subagent: bool
) -> tuple[Presentation, ...]:
    session = as_str(record.get("sessionId"))
    if not is_subagent and session and session != session_id:
        return ()
    raw_type = as_str(record.get("type"))
    if raw_type not in ("user", "assistant"):
        return (Presentation("context", heading=as_str(record.get("subtype")) or raw_type),)
    message = as_dict(record.get("message")) or {}
    content = message.get("content")
    if isinstance(content, str):
        return (_message(raw_type, content),)
    views: list[Presentation] = []
    for part in as_list(content):
        block = as_dict(part) or {}
        block_type = block.get("type")
        if block_type == "text":
            views.append(_message(raw_type, as_str(block.get("text")) or ""))
        elif block_type == "thinking":
            views.append(
                Presentation("thinking", heading="Reasoning", text=as_str(block.get("thinking")))
            )
        elif block_type == "tool_use":
            tool = as_str(block.get("name"))
            views.append(
                Presentation("tool-call", heading=tool, text=_body(block.get("input")), tool=tool)
            )
        elif block_type in ("tool_result", "server_tool_result"):
            result = as_dict(record.get("toolUseResult")) or {}
            child = as_str(result.get("agentId"))
            child_id = (
                child
                if child and child.startswith("agent-")
                else f"agent-{child}"
                if child
                else None
            )
            views.append(
                Presentation(
                    "tool-result",
                    heading="Tool output",
                    text=_body(block.get("content")),
                    child_ids=(child_id,) if child_id else (),
                )
            )
    return tuple(views)


def project_rows(
    page: Page, session: SessionSummary, child: Callable[[str, bool], dict[str, object] | None]
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    messages: dict[tuple[str, str | None, float | None], str] = {}
    raw_budget = FOLLOW_PAGE_BYTES
    for record in page.records:
        raw, omitted = _decode(record)
        raw_size = (
            len(record.raw.encode() if isinstance(record.raw, str) else record.raw or b"")
            if raw is not None
            else 0
        )
        if raw is None:
            views = (Presentation("unknown", heading="Record unavailable"),)
        elif session.agent == "codex":
            views = _codex(raw, record.item_type)
        else:
            views = _claude(raw, session.session_id, session.origin == "subagent")
        source = (raw or {}).get("type")
        payload = as_dict((raw or {}).get("payload")) or raw or {}
        item = as_dict(payload.get("item")) or payload
        timestamp = (
            record.timestamp
            if record.timestamp is not None
            else parse_timestamp((raw or {}).get("timestamp"))
        )
        for index, view in enumerate(views):
            message_id = as_str(item.get("id")) if view.role else None
            if (
                view.role
                and (message_id is not None or timestamp is not None)
                and source in ("response_item", "event_msg")
            ):
                # Codex's completion and response records share an item ID, but
                # their timestamps differ. Keep both sources without repeating prose.
                key = (
                    (view.role, message_id, None)
                    if message_id is not None
                    else (view.role, view.text, timestamp)
                )
                prior = messages.get(key)
                if prior is not None and prior != source:
                    view = Presentation("context", heading="Additional message source")
                messages[key] = str(source)
            children = [
                descriptor
                for identifier in dict.fromkeys(view.child_ids)
                if (descriptor := child(identifier, view.spawn)) is not None
            ]
            raw_value = raw if raw_size <= raw_budget else None
            if raw_value is not None:
                raw_budget -= raw_size
            rows.append(
                {
                    "id": f"{page.kind}:{page.path or session.session_id}:{record.position}:{index}",
                    "kind": view.kind,
                    "role": view.role,
                    "message_id": message_id,
                    "timestamp": timestamp,
                    "title": view.heading,
                    "text": view.text,
                    "tool_name": view.tool,
                    "locator": {
                        "source": page.kind,
                        "path": page.path,
                        "ordinal": record.position if page.kind == "indexed" else None,
                        "offset": record.position if page.kind == "rollout" else None,
                    },
                    "raw": raw_value,
                    "raw_omitted": "page_raw_budget"
                    if raw is not None and raw_value is None
                    else omitted,
                    "children": children,
                    "replay": False
                    if session.agent == "claude" and session.origin != "subagent"
                    else None,
                }
            )
    return rows
