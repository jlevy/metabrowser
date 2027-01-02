"""A synthetic ``~/.claude`` and ``~/.codex`` for the ``agents`` provider tests.

Real homes hold private data, so they are never fixtures. :func:`build` writes both homes
under a directory, SQLite databases included, from schemas pinned here. Every id, time,
and count is a constant below, so a test states its expectation from the construction:

Claude Code (``projects/-work-alpha/``):

- ``S1``: 17 records. Lines 1 and 2 are resumed history, naming another ``sessionId``.
  The 15 own records yield 21 events covering every kind; 2 are ``unknown``.
- ``agent-aaa`` and ``agent-bbb``, subagents of ``S1`` (``bbb`` is a child of ``aaa``).
- ``S2``: a scheduled session that ends in an API error stub.
- ``S3``: a ``.jsonl.zst`` transcript written as a deterministic raw Zstandard frame.
- ``sessions/4242.json`` names ``S1`` (alive in tests); ``sessions/4343.json`` names ``S2``
  and is a stale pid file.

Codex:

- ``T1`` (parent) has 11 history items and a failed turn; ``T2`` is its child by a spawn
  edge; ``T3`` is an automatic review; ``T4`` has a second segment under history id
  ``H4``; ``T5`` was updated seconds ago; ``T6`` has a fresh ``active_chat_turns`` row;
  ``T7`` has an orphaned ``inProgress`` turn and a stale ``active_chat_turns`` row; ``T8``
  has no history rows, only a plain rollout of 20 events and one invalid line.
- ``state_5.sqlite`` carries one unexpected column, ``threads.zz_future``, and
  ``thread_history_1.sqlite`` one, ``thread_items.zz_new_col``.
"""

from __future__ import annotations

import json
import os
import sqlite3
import struct
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from metabrowser.builtin_plugins.agents.model import Home

NOW: Final = 1_800_000_000.0
T0: Final = NOW - 86_400.0

S1: Final = "11111111-1111-4111-8111-111111111111"
S2: Final = "22222222-2222-4222-8222-222222222222"
S3: Final = "33333333-3333-4333-8333-333333333333"
OTHER: Final = "99999999-9999-4999-8999-999999999999"
AGENT_A: Final = "agent-aaa"
AGENT_B: Final = "agent-bbb"
PID_LIVE: Final = 4242
PID_STALE: Final = 4343

T1: Final = "00000000-0000-4000-8000-000000000001"
T2: Final = "00000000-0000-4000-8000-000000000002"
T3: Final = "00000000-0000-4000-8000-000000000003"
T4: Final = "00000000-0000-4000-8000-000000000004"
T5: Final = "00000000-0000-4000-8000-000000000005"
T6: Final = "00000000-0000-4000-8000-000000000006"
T7: Final = "00000000-0000-4000-8000-000000000007"
T8: Final = "00000000-0000-4000-8000-000000000008"
H4: Final = "00000000-0000-4000-8000-0000000000a4"

AG1: Final = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1"
AG2: Final = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
AG3: Final = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3"
G1: Final = "session-2026-11-18T10-00-gemini1"
G2: Final = "session-2026-11-18T11-00-gemini2"

ANTIGRAVITY_SUMMARIES_SCHEMA: Final = (
    ("conversation_id", "TEXT PRIMARY KEY"),
    ("title", "TEXT NOT NULL DEFAULT ''"),
    ("preview", "TEXT NOT NULL DEFAULT ''"),
    ("step_count", "INTEGER NOT NULL DEFAULT 0"),
    ("last_modified_time", "TEXT NOT NULL"),
    ("workspace_uris", "TEXT NOT NULL"),
    ("status", "TEXT NOT NULL DEFAULT ''"),
    ("source", "TEXT NOT NULL DEFAULT ''"),
    ("project_id", "TEXT NOT NULL DEFAULT ''"),
    ("agent_name", "TEXT NOT NULL DEFAULT ''"),
    ("parent_conversation_id", "TEXT NOT NULL DEFAULT ''"),
    ("nesting_depth", "INTEGER NOT NULL DEFAULT 0"),
    ("battle_id", "TEXT NOT NULL DEFAULT ''"),
    ("winning_conversation_id", "TEXT NOT NULL DEFAULT ''"),
    ("not_fully_idle", "NUMERIC NOT NULL DEFAULT 0"),
    ("killed", "NUMERIC NOT NULL DEFAULT 0"),
    ("last_user_input_time", "TEXT NOT NULL DEFAULT ''"),
    ("last_user_input_step_index", "INTEGER NOT NULL DEFAULT -1"),
    ("app_data_dir", "TEXT NOT NULL DEFAULT ''"),
    ("raw_summary", "BLOB"),
    ("group_id", "TEXT NOT NULL DEFAULT ''"),
)

# The columns of `threads` as the research survey saw them, in order.
THREADS_SCHEMA: Final = (
    ("id", "TEXT PRIMARY KEY"),
    ("rollout_path", "TEXT"),
    ("created_at", "INTEGER"),
    ("updated_at", "INTEGER"),
    ("source", "TEXT"),
    ("model_provider", "TEXT"),
    ("cwd", "TEXT"),
    ("title", "TEXT"),
    ("sandbox_policy", "TEXT"),
    ("approval_mode", "TEXT"),
    ("tokens_used", "INTEGER"),
    ("has_user_event", "INTEGER"),
    ("archived", "INTEGER"),
    ("archived_at", "INTEGER"),
    ("git_sha", "TEXT"),
    ("git_branch", "TEXT"),
    ("git_origin_url", "TEXT"),
    ("cli_version", "TEXT"),
    ("first_user_message", "TEXT"),
    ("agent_nickname", "TEXT"),
    ("agent_role", "TEXT"),
    ("memory_mode", "TEXT"),
    ("model", "TEXT"),
    ("reasoning_effort", "TEXT"),
    ("agent_path", "TEXT"),
    ("created_at_ms", "INTEGER"),
    ("updated_at_ms", "INTEGER"),
    ("thread_source", "TEXT"),
    ("preview", "TEXT"),
    ("recency_at", "INTEGER"),
    ("recency_at_ms", "INTEGER"),
    ("history_mode", "TEXT"),
    ("name", "TEXT"),
    ("is_pinned", "INTEGER"),
    ("project_id", "TEXT"),
    ("originator", "TEXT"),
)
EDGES_SCHEMA: Final = (
    ("parent_thread_id", "TEXT"),
    ("child_thread_id", "TEXT"),
    ("status", "TEXT"),
)
TURNS_SCHEMA: Final = (
    ("thread_id", "TEXT"),
    ("turn_id", "TEXT"),
    ("rollout_ordinal", "INTEGER"),
    ("status", "TEXT"),
    ("error_json", "TEXT"),
    ("started_at", "INTEGER"),
    ("completed_at", "INTEGER"),
    ("duration_ms", "INTEGER"),
)
ITEMS_SCHEMA: Final = (
    ("thread_id", "TEXT"),
    ("turn_id", "TEXT"),
    ("item_id", "TEXT"),
    ("rollout_ordinal", "INTEGER"),
    ("created_at_ms", "INTEGER"),
    ("item_json", "TEXT"),
    ("item_type", "TEXT"),
    ("started_at_ms", "INTEGER"),
    ("completed_at_ms", "INTEGER"),
)
ACTIVE_SCHEMA: Final = (
    ("profile", "TEXT"),
    ("account_id", "TEXT"),
    ("user_id", "TEXT"),
    ("thread_id", "TEXT"),
    ("launch_id", "TEXT"),
    ("observed_at_ms", "INTEGER"),
)

# The Codex history items of T1, as (ordinal, item type, item body). Ordinal 8 is the
# failed turn's error event, which the stream merges in by ordinal.
T1_ITEMS: Final[tuple[tuple[int, str, Mapping[str, object]], ...]] = (
    (2, "userMessage", {"content": [{"type": "text", "text": "hello codex"}]}),
    (3, "reasoning", {"summary": ["thinking it over"]}),
    (4, "agentMessage", {"text": "hello human"}),
    (5, "commandExecution", {"command": "ls -l", "exitCode": 0, "durationMs": 12}),
    (6, "mcpToolCall", {"server": "srv", "tool": "lookup"}),
    (7, "fileChange", {"changes": [{"path": "a.txt"}]}),
    (9, "webSearch", {"query": "synthetic query"}),
    (10, "collabAgentToolCall", {"tool": "spawn_agent"}),
    (11, "contextCompaction", {}),
    (12, "holographicThing", {"x": 1}),
    (13, "error", {"message": "item failed"}),
)


def iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True, slots=True)
class SyntheticHomes:
    root: Path
    claude: Home
    codex: Home


@dataclass(frozen=True, slots=True)
class SyntheticGeminiHomes:
    root: Path
    antigravity: Home
    gemini: Home


def _zstd_raw_frame(payload: bytes) -> bytes:
    """Encode *payload* as a deterministic RFC 8878 single raw-block zstd frame.

    Produces identical compressed bytes on every platform and Python version so
    golden fixtures never drift across libzstd versions.
    """
    if len(payload) > 0x1FFFF:
        raise ValueError("deterministic raw zstd fixture helper supports payloads up to 128 KiB")
    header = b"\x28\xb5\x2f\xfd\xa0" + struct.pack("<I", len(payload))
    block_hdr = struct.pack("<I", 1 | (len(payload) << 3))[:3]
    return header + block_hdr + payload


def _write_jsonl_zst(path: Path, lines: Iterable[object], *, mtime: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines)
    path.write_bytes(_zstd_raw_frame(text.encode("utf-8")))
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _write_jsonl(path: Path, lines: Iterable[object], *, mtime: float | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines)
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _usage(inp: int, out: int) -> dict[str, int]:
    return {"input_tokens": inp, "output_tokens": out}


def _env(session: str, offset: float, **extra: object) -> dict[str, object]:
    return {"sessionId": session, "timestamp": iso(T0 + offset), **extra}


def claude_s1_records() -> list[object]:
    """The 17 lines of S1; lines 1 and 2 are resumed history from ``OTHER``."""

    return [
        {
            "type": "user",
            **_env(OTHER, -1000, cwd="/work/other"),
            "message": {"role": "user", "content": "old prompt"},
        },
        {
            "type": "assistant",
            **_env(OTHER, -990),
            "message": {
                "id": "msg_old",
                "model": "claude-old",
                "content": [{"type": "text", "text": "old reply"}],
                "usage": _usage(1, 1),
            },
        },
        {"type": "queue-operation", **_env(S1, 0), "operation": "enqueue"},
        {"type": "custom-title", "sessionId": S1, "customTitle": "Synthetic session"},
        {
            "type": "user",
            **_env(S1, 10, cwd="/work/alpha", gitBranch="main", turnOrigin="human"),
            "message": {"role": "user", "content": "Please list files"},
        },
        {
            "type": "assistant",
            **_env(S1, 12, cwd="/work/alpha"),
            "message": {
                "id": "msg_1",
                "model": "claude-test-1",
                "content": [
                    {"type": "thinking", "thinking": "plan"},
                    {"type": "text", "text": "Listing."},
                    {
                        "type": "tool_use",
                        "id": "toolu_1",
                        "name": "Bash",
                        "input": {"command": "ls"},
                    },
                ],
                "usage": _usage(10, 5),
            },
        },
        {
            "type": "user",
            **_env(S1, 14),
            "message": {
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "a b"}],
            },
            "permissionDecision": {"decision": "allow"},
        },
        {"type": "attachment", **_env(S1, 15), "attachment": {"type": "hook_success"}},
        {"type": "system", **_env(S1, 16), "subtype": "compact_boundary"},
        {"type": "system", **_env(S1, 17), "subtype": "api_error"},
        {
            "type": "assistant",
            **_env(S1, 20),
            "message": {
                "id": "msg_2",
                "model": "claude-test-2",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_task",
                        "name": "Task",
                        "input": {"description": "Explore"},
                    },
                    {
                        "type": "tool_use",
                        "id": "toolu_mcp",
                        "name": "mcp__srv__lookup",
                        "input": {},
                    },
                ],
                "usage": _usage(20, 8),
            },
        },
        {"type": "attachment", **_env(S1, 22), "attachment": {"type": "brand_new_attachment"}},
        {"type": "never-seen-type", **_env(S1, 24)},
        {"type": "cost-state", "sessionId": S1, "totalCostUsd": 0.5},
        {"type": "file-history-snapshot", "sessionId": S1, "snapshot": {}},
        {
            "type": "user",
            **_env(S1, 30, turnOrigin="human"),
            "message": {"role": "user", "content": [{"type": "text", "text": "second prompt"}]},
        },
        {
            "type": "assistant",
            **_env(S1, 31),
            "message": {"id": "msg_3", "model": "claude-test-2", "content": [{"type": "hologram"}]},
        },
    ]


def _build_claude(home: Path) -> None:
    project = home / "projects" / "-work-alpha"
    _write_jsonl(project / f"{S1}.jsonl", claude_s1_records(), mtime=T0 + 40)
    subs = project / S1 / "subagents"
    sub_envelope = {"sessionId": S1, "isSidechain": True}
    _write_jsonl(
        subs / "agent-aaa.jsonl",
        [
            {
                "type": "user",
                **sub_envelope,
                "timestamp": iso(T0 + 21),
                "message": {"role": "user", "content": "Explore"},
            },
            {
                "type": "assistant",
                **sub_envelope,
                "timestamp": iso(T0 + 25),
                "message": {
                    "id": "msg_a1",
                    "model": "claude-sub-1",
                    "content": [{"type": "text", "text": "found it"}],
                    "usage": _usage(3, 2),
                },
            },
        ],
        mtime=T0 + 26,
    )
    _write_json(
        subs / "agent-aaa.meta.json",
        {
            "agentType": "Explore",
            "description": "Explore code",
            "toolUseId": "toolu_task",
            "spawnDepth": 1,
            "model": "claude-sub-1",
            "finished": True,
        },
    )
    _write_jsonl(
        subs / "agent-bbb.jsonl",
        [
            {
                "type": "assistant",
                **sub_envelope,
                "timestamp": iso(T0 + 26),
                "message": {
                    "id": "msg_b1",
                    "model": "claude-sub-2",
                    "content": [{"type": "text", "text": "nested"}],
                },
            }
        ],
        mtime=T0 + 27,
    )
    _write_json(
        subs / "agent-bbb.meta.json",
        {
            "agentType": "Explore",
            "description": "Nested",
            "parentAgentId": "aaa",
            "model": "claude-sub-2",
        },
    )
    _write_jsonl(
        project / f"{S2}.jsonl",
        [
            {
                "type": "user",
                **_env(S2, 3600, cwd="/work/beta", gitBranch="dev", turnOrigin="scheduled"),
                "message": {"role": "user", "content": "nightly"},
            },
            {
                "type": "assistant",
                **_env(S2, 3601),
                "isApiErrorMessage": True,
                "message": {
                    "id": "msg_err",
                    "model": "<synthetic>",
                    "content": [{"type": "text", "text": "API Error"}],
                },
            },
        ],
        mtime=T0 + 3601,
    )
    zst = project / f"{S3}.jsonl.zst"
    _write_jsonl_zst(
        zst,
        [
            {
                "type": "user",
                **_env(S3, 5, cwd="/work/alpha", turnOrigin="human"),
                "uuid": "u_s3_1",
                "parentUuid": None,
                "message": {"role": "user", "content": "archived task"},
            },
            {
                "type": "assistant",
                **_env(S3, 9, cwd="/work/alpha"),
                "uuid": "u_s3_2",
                "parentUuid": "u_s3_1",
                "message": {
                    "id": "msg_s3",
                    "model": "claude-test-1",
                    "content": [{"type": "text", "text": "archived reply"}],
                    "usage": {
                        "input_tokens": 15,
                        "output_tokens": 7,
                        "cache_read_input_tokens": 4,
                    },
                },
            },
        ],
        mtime=T0 + 10,
    )
    (project / "memory").mkdir()
    (project / "memory" / "note.md").write_text("not a transcript\n", encoding="utf-8")
    (project / S1 / "tool-results").mkdir()
    _write_json(
        home / "sessions" / f"{PID_LIVE}.json",
        {
            "pid": PID_LIVE,
            "sessionId": S1,
            "cwd": "/work/alpha",
            "procStart": "Thu Nov 19 01:28:41 2026",
            "name": "alpha work",
            "status": "busy",
            "updatedAt": int((NOW - 5) * 1000),
        },
    )
    _write_json(
        home / "sessions" / f"{PID_STALE}.json",
        {"pid": PID_STALE, "sessionId": S2, "cwd": "/work/beta", "status": "idle", "updatedAt": 1},
    )
    (home / "sessions" / "garbage.json").write_text("{not json", encoding="utf-8")


@contextmanager
def _db(path: Path) -> Generator[sqlite3.Connection]:
    conn = sqlite3.connect(path)
    try:
        # Codex's databases are WAL, so the synthetic ones are too.
        conn.execute("PRAGMA journal_mode = WAL")
        yield conn
        conn.commit()
    finally:
        conn.close()


def _create(
    conn: sqlite3.Connection,
    table: str,
    schema: tuple[tuple[str, str], ...],
    extra: tuple[str, ...] = (),
) -> None:
    cols = ", ".join(f"{name} {kind}" for name, kind in (*schema, *((c, "TEXT") for c in extra)))
    conn.execute(f"CREATE TABLE {table} ({cols})")


def _insert(conn: sqlite3.Connection, table: str, row: Mapping[str, object]) -> None:
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))


def _t8_rollout() -> list[object]:
    def line(n: int, kind: str, payload: Mapping[str, object] | None = None) -> dict[str, object]:
        record: dict[str, object] = {"timestamp": iso(T0 + 7000 + n), "ordinal": n, "type": kind}
        if payload is not None:
            record["payload"] = dict(payload)
        return record

    return [
        line(1, "session_meta", {"id": T8}),
        line(2, "turn_context", {"model": "gpt-test-1"}),
        line(3, "world_state", {}),
        line(4, "event_msg", {"type": "task_started", "turn_id": "t"}),
        line(5, "response_item", {"type": "message", "role": "user", "content": []}),
        line(6, "response_item", {"type": "reasoning", "summary": []}),
        line(
            7,
            "response_item",
            {"type": "function_call", "name": "exec_command", "call_id": "c1", "arguments": "{}"},
        ),
        line(8, "response_item", {"type": "function_call_output", "call_id": "c1", "output": "ok"}),
        line(9, "response_item", {"type": "message", "role": "assistant", "content": []}),
        line(10, "event_msg", {"type": "token_count", "info": {}}),
        line(11, "token_usage_record", {"total": 1}),
        line(12, "event_msg", {"type": "exec_approval_request"}),
        line(
            13,
            "event_msg",
            {
                "type": "item_completed",
                "item": {"type": "mcpToolCall", "server": "srv", "tool": "lookup"},
            },
        ),
        line(14, "event_msg", {"type": "turn_aborted"}),
        line(15, "event_msg", {"type": "novel_event"}),
        line(16, "novel_record", {}),
        line(17, "compacted", {}),
        line(18, "event_msg", {"type": "task_complete"}),
        line(
            19,
            "response_item",
            {"type": "custom_tool_call", "name": "apply_patch", "call_id": "c2"},
        ),
        "{{{ not json",
        line(21, "event_msg", {"type": "error"}),
        # One message written twice, as `response_item` and as `event_msg`: counted once.
        line(
            22,
            "response_item",
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "dup"}]},
        ),
        line(23, "event_msg", {"type": "user_message", "message": "dup"}),
    ]


def _build_codex(home: Path, omit_thread_columns: tuple[str, ...]) -> None:
    day = home / "sessions" / "2026" / "11" / "18"
    day.mkdir(parents=True)

    def rollout(
        thread: str,
        hour: int,
        *,
        history: str | None = None,
        model: str = "gpt-test-1",
        response_id: str,
        offset: float,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int | None = None,
    ) -> Path:
        tail = f"_{history}" if history else ""
        path = day / f"rollout-2026-11-18T{hour:02d}-00-00-{thread}{tail}.jsonl.zst"
        turn_id = f"turn-{response_id}"
        usage_body: dict[str, object] = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }
        if cached_input_tokens is not None:
            usage_body["cached_input_tokens"] = cached_input_tokens
        lines: list[object] = [
            {
                "timestamp": iso(T0 + offset - 2),
                "ordinal": 1,
                "type": "session_meta",
                "payload": {"id": history or thread},
            },
            {
                "timestamp": iso(T0 + offset - 1),
                "ordinal": 2,
                "type": "turn_context",
                "payload": {"turn_id": turn_id, "model": model},
            },
            {
                "timestamp": iso(T0 + offset),
                "ordinal": 3,
                "type": "token_usage_record",
                "payload": {
                    "response_id": response_id,
                    "thread_id": history or thread,
                    "turn_id": turn_id,
                    "usage": usage_body,
                },
            },
        ]
        _write_jsonl_zst(path, lines, mtime=T0 + offset)
        return path

    rollout(
        T1,
        0,
        model="gpt-test-1",
        response_id="resp_t1",
        offset=201,
        input_tokens=100,
        output_tokens=40,
        cached_input_tokens=20,
    )
    rollout(
        T3,
        1,
        model="gpt-test-1",
        response_id="resp_t3",
        offset=301,
        input_tokens=60,
        output_tokens=25,
    )
    rollout(
        T4,
        2,
        model="gpt-test-2",
        response_id="resp_t4a",
        offset=401,
        input_tokens=80,
        output_tokens=30,
    )
    rollout(
        T4,
        3,
        history=H4,
        model="gpt-test-2",
        response_id="resp_t4b",
        offset=405,
        input_tokens=50,
        output_tokens=18,
    )
    t8_path = day / f"rollout-2026-11-18T04-00-00-{T8}.jsonl"
    _write_jsonl(t8_path, _t8_rollout())

    def uncompressed(thread: str, hour: int) -> str:
        return str(day / f"rollout-2026-11-18T{hour:02d}-00-00-{thread}.jsonl")

    threads: list[Mapping[str, object]] = []

    def thread(tid: str, hour: int, updated: float, **fields: object) -> None:
        row: dict[str, object] = {
            "id": tid,
            "rollout_path": uncompressed(tid, hour),
            "created_at": int(updated) - 600,
            "updated_at": int(updated),
            "created_at_ms": (int(updated) - 600) * 1000,
            "updated_at_ms": int(updated) * 1000,
            "cwd": "/work/gamma",
            "git_branch": "main",
            "model": "gpt-test-1",
            "thread_source": "vscode",
            "title": f"title {tid[-1]}",
            "zz_future": "x",
        }
        row.update(fields)
        threads.append({k: v for k, v in row.items() if k not in omit_thread_columns})

    thread(T1, 0, NOW - 3600, name="Gamma thread")
    thread(T2, 5, NOW - 3500)
    thread(T3, 1, NOW - 3000, thread_source="guardian_review")
    thread(T4, 2, NOW - 1800, model="gpt-test-2")
    thread(T5, 6, NOW - 30)
    thread(T6, 7, NOW - 600)
    thread(T7, 8, NOW - 90_000)
    thread(T8, 4, NOW - 5000)
    with _db(home / "state_5.sqlite") as conn:
        schema = tuple(c for c in THREADS_SCHEMA if c[0] not in omit_thread_columns)
        _create(conn, "threads", schema, ("zz_future",))
        for row in threads:
            _insert(conn, "threads", row)
        _create(conn, "thread_spawn_edges", EDGES_SCHEMA)
        _insert(
            conn,
            "thread_spawn_edges",
            {"parent_thread_id": T1, "child_thread_id": T2, "status": "closed"},
        )
        conn.commit()

    def item(
        thread_id: str, ordinal: int, kind: str, body: Mapping[str, object]
    ) -> dict[str, object]:
        return {
            "thread_id": thread_id,
            "turn_id": f"turn-{ordinal}",
            "item_id": f"item-{thread_id[-2:]}-{ordinal}",
            "rollout_ordinal": ordinal,
            "created_at_ms": int((T0 + 100 + ordinal) * 1000),
            "item_json": json.dumps({"type": kind, **body}),
            "item_type": kind,
            "zz_new_col": "x",
        }

    def turn(
        thread_id: str, ordinal: int, status: str, error: str | None = None
    ) -> dict[str, object]:
        return {
            "thread_id": thread_id,
            "turn_id": f"turn-{ordinal}",
            "rollout_ordinal": ordinal,
            "status": status,
            "error_json": error,
            "started_at": int(T0 + 150 + ordinal),
            "completed_at": None if status == "inProgress" else int(T0 + 200 + ordinal),
        }

    with _db(home / "thread_history_1.sqlite") as conn:
        _create(conn, "thread_turns", TURNS_SCHEMA)
        _create(conn, "thread_items", ITEMS_SCHEMA, ("zz_new_col",))
        conn.execute(
            "CREATE UNIQUE INDEX idx_thread_items_unique "
            "ON thread_items(thread_id, rollout_ordinal)"
        )
        _insert(conn, "thread_turns", turn(T1, 1, "completed"))
        _insert(conn, "thread_turns", turn(T1, 8, "failed", json.dumps({"message": "boom"})))
        for ordinal, kind, body in T1_ITEMS:
            _insert(conn, "thread_items", item(T1, ordinal, kind, body))
        _insert(conn, "thread_items", item(T2, 1, "agentMessage", {"text": "child reply"}))
        _insert(conn, "thread_turns", turn(T4, 1, "completed"))
        _insert(
            conn,
            "thread_items",
            item(T4, 1, "userMessage", {"content": [{"type": "text", "text": "seg one"}]}),
        )
        _insert(conn, "thread_items", item(T4, 2, "agentMessage", {"text": "seg one reply"}))
        _insert(conn, "thread_turns", turn(H4, 3, "completed"))
        _insert(conn, "thread_items", item(H4, 3, "agentMessage", {"text": "seg two"}))
        _insert(
            conn,
            "thread_items",
            item(H4, 4, "commandExecution", {"command": ["echo", "hi"], "exitCode": 1}),
        )
        _insert(conn, "thread_turns", turn(T7, 1, "inProgress"))
        conn.commit()

    (home / "sqlite").mkdir()
    with _db(home / "sqlite" / "codex.db") as conn:
        _create(conn, "active_chat_turns", ACTIVE_SCHEMA)
        _insert(
            conn, "active_chat_turns", {"thread_id": T6, "observed_at_ms": int((NOW - 20) * 1000)}
        )
        _insert(
            conn, "active_chat_turns", {"thread_id": T7, "observed_at_ms": int((NOW - 5000) * 1000)}
        )
        conn.commit()


def _build_antigravity(home: Path) -> None:
    def step(
        idx: int,
        stype: str,
        offset: float,
        *,
        source: str = "MODEL",
        status: str = "DONE",
        **extra: object,
    ) -> dict[str, object]:
        return {
            "step_index": idx,
            "type": stype,
            "source": source,
            "status": status,
            "created_at": iso(T0 + offset),
            **extra,
        }

    ag1_logs = home / "brain" / AG1 / ".system_generated" / "logs"
    ag1_full = [
        step(0, "SYSTEM_MESSAGE", 100, source="SYSTEM", content="Workspace ready"),
        step(1, "USER_INPUT", 105, source="USER_EXPLICIT", content="Inspect the auth module"),
        step(
            2,
            "PLANNER_RESPONSE",
            108,
            model="gemini-test-pro",
            thinking="Check auth files first",
            content="Reading auth.py now.",
            tool_calls=[
                {"name": "read_file", "args": {"Path": "/work/delta/auth.py"}},
                {"name": "mcp_docs_search", "args": {"query": "oauth"}},
            ],
            input_tokens=120,
            output_tokens=45,
            cache_read_tokens=60,
        ),
        step(3, "GENERIC", 110, content="def verify(): return True", exit_code=0),
        step(
            4,
            "PLANNER_RESPONSE",
            112,
            model="gemini-test-pro",
            tool_calls=[{"name": "invoke_subagent", "args": {"Role": "Security Reviewer"}}],
            input_tokens=180,
            output_tokens=20,
        ),
        step(5, "CHECKPOINT", 115, content="Checkpoint saved", input_tokens=50, output_tokens=10),
        step(6, "FUTURE_STEP_TYPE", 118, content="unknown shape"),
    ]
    _write_jsonl(ag1_logs / "transcript_full.jsonl", ag1_full, mtime=T0 + 120)
    # Compact copy alongside full copy: must never double-count.
    _write_jsonl(
        ag1_logs / "transcript.jsonl",
        [{**ag1_full[1], "truncated_fields": ["content"]}],
        mtime=T0 + 119,
    )

    ag2_logs = home / "brain" / AG2 / ".system_generated" / "logs"
    _write_jsonl(
        ag2_logs / "transcript_full.jsonl",
        [
            step(0, "USER_INPUT", 113, source="USER_EXPLICIT", content="Audit auth.py"),
            step(
                1,
                "PLANNER_RESPONSE",
                114,
                model="gemini-test-flash",
                content="Found token expiry bug.",
                input_tokens=40,
                output_tokens=12,
            ),
        ],
        mtime=T0 + 115,
    )

    # AG3 has only compact `transcript.jsonl` and ends with an error step.
    ag3_logs = home / "brain" / AG3 / ".system_generated" / "logs"
    _write_jsonl(
        ag3_logs / "transcript.jsonl",
        [
            step(0, "USER_INPUT", 200, source="USER_EXPLICIT", content="Run deploy script"),
            step(
                1,
                "GENERIC",
                205,
                status="ERROR",
                error="command exited with code 2",
                exit_code=2,
            ),
        ],
        mtime=T0 + 210,
    )

    with _db(home / "conversation_summaries.db") as conn:
        _create(conn, "conversation_summaries", ANTIGRAVITY_SUMMARIES_SCHEMA)
        _insert(
            conn,
            "conversation_summaries",
            {
                "conversation_id": AG1,
                "title": "Auth inspection",
                "preview": "Inspect the auth module",
                "step_count": 7,
                "last_modified_time": "2027-01-14 08:02:00+00:00",
                "workspace_uris": json.dumps(["file:///work/delta"]),
                "status": "CASCADE_RUN_STATUS_IDLE",
                "parent_conversation_id": "",
                "nesting_depth": 0,
            },
        )
        _insert(
            conn,
            "conversation_summaries",
            {
                "conversation_id": AG2,
                "title": "Security Reviewer",
                "preview": "Audit auth.py",
                "step_count": 2,
                "last_modified_time": "2027-01-14 08:01:55+00:00",
                "workspace_uris": json.dumps(["file:///work/delta"]),
                "status": "CASCADE_RUN_STATUS_IDLE",
                "parent_conversation_id": AG1,
                "nesting_depth": 1,
            },
        )
        _insert(
            conn,
            "conversation_summaries",
            {
                "conversation_id": AG3,
                "title": "Deploy check",
                "preview": "Run deploy script",
                "step_count": 2,
                "last_modified_time": "2027-01-14 08:03:30+00:00",
                "workspace_uris": json.dumps(["file:///work/epsilon"]),
                "status": "CASCADE_RUN_STATUS_IDLE",
                "parent_conversation_id": "",
                "nesting_depth": 0,
            },
        )
        conn.commit()

    # Stale unlocked presence lock file (must not report live).
    (home / "presence").mkdir(parents=True, exist_ok=True)
    stale_lock = home / "presence" / f"{AG3}.lock"
    stale_lock.write_bytes(b"")
    os.utime(stale_lock, (T0 + 210, T0 + 210))

    # Secret daemon metadata file: must never be read or leaked in any response.
    _write_json(
        home / "daemon" / "hub_9999.json",
        {"pid": 9999, "csrfToken": "ag-secret-csrf-0123456789abcdef0123456789"},
    )


def _build_gemini_cli(home: Path) -> None:
    _write_json(home / "settings.json", {"ui": {"theme": "default"}})
    _write_json(home / "projects.json", {"projects": {"/work/zeta": "proj-zeta"}})
    # Secret OAuth credentials file: must never be read or leaked in any response.
    _write_json(
        home / "oauth_creds.json",
        {"access_token": "ya29.gemini-secret-token-0123456789abcdef0123456789"},
    )
    chats = home / "tmp" / "proj-zeta" / "chats"
    g1_path = chats / f"{G1}.json"
    _write_json(
        g1_path,
        {
            "sessionId": G1,
            "projectHash": "proj-zeta",
            "startTime": iso(T0 + 500),
            "lastUpdated": iso(T0 + 540),
            "messages": [
                {
                    "id": "m1",
                    "timestamp": iso(T0 + 500),
                    "type": "user",
                    "content": "Summarize the build scripts",
                },
                {
                    "id": "m2",
                    "timestamp": iso(T0 + 520),
                    "type": "gemini",
                    "model": "gemini-cli-2.5",
                    "thoughts": [{"subject": "Plan", "description": "Read Makefile first"}],
                    "content": "The Makefile drives formatting and tests.",
                    "toolCalls": [
                        {
                            "id": "tc1",
                            "name": "read_file",
                            "args": {"file_path": "Makefile"},
                            "status": "success",
                            "resultDisplay": "all: test",
                        }
                    ],
                    "tokens": {"input": 90, "output": 30, "cached": 10},
                },
                {
                    "id": "m3",
                    "timestamp": iso(T0 + 530),
                    "type": "info",
                    "content": "Context compacted",
                },
            ],
        },
    )
    os.utime(g1_path, (T0 + 540, T0 + 540))

    g2_path = chats / f"{G2}.json"
    _write_json(
        g2_path,
        {
            "sessionId": G2,
            "projectHash": "proj-zeta",
            "startTime": iso(T0 + 600),
            "lastUpdated": iso(T0 + 610),
            "messages": [
                {
                    "id": "m1",
                    "timestamp": iso(T0 + 600),
                    "type": "user",
                    "content": "Run failing shell command",
                },
                {
                    "id": "m2",
                    "timestamp": iso(T0 + 610),
                    "type": "error",
                    "content": "Quota exceeded",
                },
            ],
        },
    )
    os.utime(g2_path, (T0 + 610, T0 + 610))

    # Dangling symlink inside tmp/ must be tolerated cleanly.
    (home / "tmp" / "dangling-project").symlink_to(home / "nonexistent-mount-target")


def build_gemini(root: Path) -> SyntheticGeminiHomes:
    """Write synthetic ``.gemini`` (Gemini CLI) and ``.gemini/antigravity`` homes under *root*."""

    gem = root / ".gemini"
    ag = gem / "antigravity"
    ag.mkdir(parents=True, exist_ok=True)
    _build_antigravity(ag)
    _build_gemini_cli(gem)
    return SyntheticGeminiHomes(root, Home("antigravity", ag), Home("gemini", gem))


def build(root: Path, *, omit_thread_columns: tuple[str, ...] = ()) -> SyntheticHomes:
    """Write both homes under *root* and return them.

    *omit_thread_columns* leaves columns out of ``threads``, to test missing-column drift.
    """

    claude = root / ".claude"
    codex = root / ".codex"
    claude.mkdir(parents=True)
    codex.mkdir(parents=True)
    _build_claude(claude)
    _build_codex(codex, omit_thread_columns)
    return SyntheticHomes(root, Home("claude", claude), Home("codex", codex))


if __name__ == "__main__":
    # `python tests/agents_synthetic_home.py DIR [--with-gemini | --gemini-only]`
    import sys

    target = Path(sys.argv[1]).resolve()
    flags = set(sys.argv[2:])
    if "--gemini-only" in flags:
        build_gemini(target)
    else:
        build(target)
        if "--with-gemini" in flags:
            build_gemini(target)
