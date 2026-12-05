"""The native conversation route pages real provider shapes without guessed lineage."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Generator
from contextlib import closing
from pathlib import Path
from threading import Event

import pytest

from metabrowser import server
from metabrowser.builtin_plugins.agents import catalog, claude, routes
from metabrowser.builtin_plugins.agents.model import SessionSummary
from metabrowser.builtin_plugins.agents.readers import as_dict, as_list
from tests import agents_conversation_fixture as fixture
from tests import agents_synthetic_home as syn
from tests.test_agents_catalog import call, ok


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[syn.SyntheticHomes]:
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    homes = fixture.build(tmp_path / "served")
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(catalog, "PROBE", lambda pid, _start: pid == syn.PID_LIVE)
    yield homes
    catalog.reset()


def _rows(page: dict[str, object]) -> list[dict[str, object]]:
    return [row for item in as_list(page["rows"]) if (row := as_dict(item)) is not None]


def _children(page: dict[str, object]) -> list[tuple[object, object]]:
    return [
        (row["title"], child["session_id"])
        for row in _rows(page)
        for item in as_list(row["children"])
        if (child := as_dict(item)) is not None
    ]


@pytest.fixture
def blocked_claude_discovery(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    resume = Event()

    def blocked(*_args: object, **_kwargs: object) -> list[SessionSummary]:
        if not resume.wait(timeout=10):
            raise RuntimeError("test did not release discovery")
        return []

    monkeypatch.setattr(claude, "discover", blocked)
    try:
        yield
    finally:
        resume.set()
        catalog.reset()


@pytest.mark.usefixtures("blocked_claude_discovery")
def test_cold_claude_result_recovers_its_same_bundle_child(served: syn.SyntheticHomes) -> None:
    project = ".claude/projects/-work-alpha"
    parent = f"{project}/{syn.S1}.jsonl"
    child = f"{project}/{syn.S1}/subagents/{syn.AGENT_A}.jsonl"
    status, page = call(routes.conversation_handler, path=parent)
    assert status == 200
    assert _children(page) == [("Tool output", syn.AGENT_A)]
    assert (session := as_dict(page["session"])) is not None and session["child_ids"] == []
    assert (family := as_dict(page["family"])) is not None and family["children_total"] == 0
    descriptors = [item for row in _rows(page) for item in as_list(row["children"])]
    assert len(descriptors) == 1
    assert (descriptor := as_dict(descriptors[0])) is not None
    assert descriptor["source_paths"] == [child]
    assert descriptor["unavailable_reason"] is None
    assert descriptor["relation_source"] == "result_record"
    status, nested = call(routes.conversation_handler, path=child)
    assert status == 200
    assert _children(nested) == [("Tool output", syn.AGENT_B)]
    assert catalog.catalog_for(served.claude).snapshot().state == "scanning"


@pytest.mark.usefixtures("blocked_claude_discovery")
def test_cold_claude_results_reject_invalid_ids_and_missing_bundle_evidence(
    served: syn.SyntheticHomes,
) -> None:
    project = served.claude.path / "projects" / "-work-alpha"
    parent = project / f"{syn.S1}.jsonl"
    relative = parent.relative_to(served.root).as_posix()
    records = [json.loads(line) for line in parent.read_text(encoding="utf-8").splitlines()]
    result = records[-1]
    for identifier in ("../aaa", "aaa/../../agent-aaa", "aaa.jsonl", "missing", "a" * 1000):
        result["toolUseResult"] = {"agentId": identifier}
        parent.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
        status, page = call(routes.conversation_handler, path=relative)
        assert status == 200 and _children(page) == []

    result.pop("toolUseResult")
    parent.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    status, page = call(routes.conversation_handler, path=relative)
    assert status == 200 and _children(page) == []

    child = project / syn.S1 / "subagents" / f"{syn.AGENT_A}.jsonl"
    other_bundle = project / syn.S2 / "subagents"
    other_bundle.mkdir(parents=True)
    child.rename(other_bundle / child.name)
    result["toolUseResult"] = {"agentId": "aaa"}
    parent.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
    status, page = call(routes.conversation_handler, path=relative)
    assert status == 200 and _children(page) == []
    child.symlink_to(other_bundle / child.name)
    status, page = call(routes.conversation_handler, path=relative)
    assert status == 200 and _children(page) == []


def test_claude_result_keeps_only_metadata_for_its_recovered_source(
    served: syn.SyntheticHomes,
) -> None:
    project = served.claude.path / "projects" / "-work-alpha"
    parent = project / f"{syn.S1}.jsonl"
    child = project / syn.S1 / "subagents" / f"{syn.AGENT_A}.jsonl"
    child.with_suffix(".meta.json").write_text(
        json.dumps({"parentAgentId": "unrelated", "description": "Same bundle"}), encoding="utf-8"
    )
    relative = parent.relative_to(served.root).as_posix()
    page = ok(routes.conversation_handler, path=relative)
    [row] = [row for row in _rows(page) if row["children"]]
    [descriptor] = [as_dict(item) for item in as_list(row["children"])]
    assert descriptor is not None and descriptor["title"] == "Same bundle"
    assert descriptor["status"] == "finished"

    duplicate = project / syn.S2 / "subagents" / child.name
    duplicate.parent.mkdir(parents=True)
    duplicate.write_bytes(child.read_bytes())
    earlier = child.stat().st_mtime - 1
    os.utime(duplicate, (earlier, earlier))
    duplicate.with_suffix(".meta.json").write_text(
        json.dumps({"description": "Other bundle"}), encoding="utf-8"
    )
    page = ok(routes.conversation_handler, path=relative)
    known = next(
        entry.summary
        for entry in catalog.catalog_for(served.claude).snapshot().entries
        if entry.summary.session_id == syn.AGENT_A
    )
    assert known.source_paths == (str(duplicate),)
    [row] = [row for row in _rows(page) if row["children"]]
    [descriptor] = [as_dict(item) for item in as_list(row["children"])]
    assert descriptor is not None and descriptor["title"] is None
    assert descriptor["status"] == "unknown"
    exact = child.relative_to(served.root).as_posix()
    assert descriptor["source_paths"] == [exact]
    assert descriptor["unavailable_reason"] is None
    status, addressed = call(routes.conversation_handler, path=exact)
    assert status == 200
    assert (original := as_dict(addressed["session"])) is not None
    assert original["source_paths"] == descriptor["source_paths"]
    assert original["title"] is None


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_addressed_file_opens_while_catalog_discovery_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, agent: str
) -> None:
    provider = catalog.claude if agent == "claude" else catalog.codex
    resume = Event()

    def blocked(*_args: object, **_kwargs: object) -> list[SessionSummary]:
        if not resume.wait(timeout=10):
            raise RuntimeError("test did not release discovery")
        return []

    monkeypatch.setattr(provider, "discover", blocked)
    root = tmp_path / "served"
    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(cache))
    if agent == "claude":
        path = f".claude/projects/-work-alpha/{syn.S1}.jsonl"
        identifier = syn.S1
        marker = root / ".claude/settings.json"
        records = [
            {
                "type": "user",
                "sessionId": identifier,
                "timestamp": syn.iso(syn.T0),
                "message": {"role": "user", "content": "Hello from the transcript"},
            }
        ]
    else:
        identifier = syn.T8
        path = f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{identifier}.jsonl"
        marker = root / ".codex/config.toml"
        records = fixture.codex_messages()

    transcript = root / path
    transcript.parent.mkdir(parents=True)
    transcript.write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )
    marker.touch()
    server._set_root_dir(root)  # pyright: ignore[reportPrivateUsage]
    try:
        status, detail = call(routes.session_handler, path=path)
        assert status == 200
        assert (progress := as_dict(detail["progress"])) is not None
        assert progress["state"] == "scanning"
        assert (session := as_dict(detail["session"])) is not None
        assert session["session_id"] == identifier
        status, page = call(routes.conversation_handler, path=path)
        assert status == 200 and _rows(page)
        assert (source := as_dict(page["source"])) is not None
        assert source["path"] == path
    finally:
        resume.set()
        catalog.reset()


def test_indexed_nested_spawns_stay_on_observed_rows_and_page_backward(
    served: syn.SyntheticHomes,
) -> None:
    params = {"agent": "codex", "home": ".codex", "id": syn.T1}
    latest = ok(routes.conversation_handler, limit=5, **params)
    assert as_dict(latest["source"]) == {
        "kind": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "watch_path": None,
        "generation": None,
        "notices": [],
    }
    assert _children(latest) == [("spawn_agent", syn.T2)]
    older = ok(routes.conversation_handler, limit=5, before=latest["before"], **params)
    latest_ids = {row["id"] for row in _rows(latest)}
    assert latest_ids.isdisjoint(row["id"] for row in _rows(older))
    assert any(row["text"] == "hello human" for row in _rows(older))
    child = ok(routes.conversation_handler, agent="codex", home=".codex", id=syn.T2)
    assert _children(child) == [("Subagent activity", syn.T3)]
    assert any(row["text"] == "child reply" for row in _rows(child))
    nested = ok(routes.conversation_handler, agent="codex", home=".codex", id=syn.T3)
    [reply] = _rows(nested)
    assert reply["text"] == "**nested Codex reply**"
    assert reply["raw"] == {"type": "agentMessage", "text": "**nested Codex reply**"}
    assert reply["locator"] == {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 1,
        "offset": None,
    }


def test_claude_anchors_child_results_and_cursor_is_bound_to_one_session(
    served: syn.SyntheticHomes,
) -> None:
    path = f".claude/projects/-work-alpha/{syn.S1}.jsonl"
    latest = ok(routes.conversation_handler, path=path, limit=2)
    assert _children(latest) == [("Tool output", syn.AGENT_A)]
    family = as_dict(latest["family"])
    assert family is not None and family["children_total"] == 1
    child = ok(routes.conversation_handler, agent="claude", home=".claude", id=syn.AGENT_A)
    assert _children(child) == [("Tool output", syn.AGENT_B)]
    status, error = call(
        routes.conversation_handler,
        agent="claude",
        home=".claude",
        id=syn.AGENT_A,
        before=latest["before"],
    )
    assert status == 400
    assert error["param"] == "before"
    status, error = call(routes.conversation_handler, agent="claude", id=syn.S1)
    assert status == 400 and error["param"] == "home"


def test_rollout_after_holds_an_incomplete_record_and_resets_after_rewrite(
    served: syn.SyntheticHomes,
) -> None:
    target = served.claude.path / "projects" / "-work-alpha" / f"{syn.S2}.jsonl"
    relative = target.relative_to(served.root).as_posix()
    fresh = {"type": "assistant", "sessionId": syn.S2, "message": {"content": "Fresh completion"}}
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(fresh))
    initial = ok(routes.conversation_handler, path=relative)
    empty = ok(routes.conversation_handler, path=relative, after=initial["after"])
    assert not _rows(empty)
    assert empty["after"] == initial["after"]
    with target.open("a", encoding="utf-8") as handle:
        handle.write("\n")
    appended = ok(routes.conversation_handler, path=relative, after=initial["after"])
    [row] = _rows(appended)
    assert row["text"] == "Fresh completion" and row["raw"] == fresh
    replacement = {**fresh, "message": {"content": "Rewritten"}}
    target.write_text(json.dumps(replacement) + "\n", encoding="utf-8")
    reset = ok(routes.conversation_handler, path=relative, after=appended["after"])
    assert reset["reset"] is True
    assert [row["text"] for row in _rows(reset)] == ["Rewritten"]


def test_codex_recorded_messages_keep_readable_text_and_duplicate_sources(
    served: syn.SyntheticHomes,
) -> None:
    path = f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
    records = fixture.codex_messages()
    rows = _rows(ok(routes.conversation_handler, path=path, limit=len(records)))
    assert [row["text"] for row in rows if row["role"] == "assistant"] == ["A recorded reply"]
    assert [row["raw"] for row in rows] == records
    assert rows[0]["message_id"] == rows[1]["message_id"] == "reply-1"
    assert rows[2]["kind"] == "agent-message"
    assert rows[2]["text"] == "The child finished its review"
    assert rows[3]["text"] is None
    assert rows[3]["title"] == "Reasoning (no readable content)"
    assert rows[4]["text"] == "A readable summary"
    assert rows[5]["text"] == "Recorded thinking"


def test_codex_tool_events_keep_identity_across_pages(served: syn.SyntheticHomes) -> None:
    path = f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
    transcript = served.root / path
    opened = {
        "type": "event_msg",
        "payload": {
            "type": "exec_command_begin",
            "call_id": "check-1",
            "command": ["wc", "file name"],
            "cwd": "/fixture",
        },
    }
    with transcript.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(opened) + "\n")
    first = ok(routes.conversation_handler, path=path, limit=1)
    [invocation] = _rows(first)
    assert invocation["kind"] == "tool-call"
    assert invocation["tool_activity"] == {
        "id": "codex:exec:check-1",
        "phase": "call",
        "command": "wc 'file name'",
        "cwd": "/fixture",
    }
    assert invocation["raw"] == opened
    finished = {
        "type": "event_msg",
        "payload": {
            "type": "exec_command_end",
            "call_id": "check-1",
            "aggregated_output": "first\nsecond",
            "status": "failed",
            "exit_code": 2,
            "duration": {"secs": 1, "nanos": 500_000_000},
        },
    }
    other = {"type": "response_item", "payload": {"type": "function_call_output", "output": ""}}
    model_result = {
        "type": "response_item",
        "payload": {"type": "function_call_output", "call_id": "check-1", "output": "model view"},
    }
    markers = [
        {"type": "event_msg", "payload": {"type": "task_started"}},
        {"type": "event_msg", "payload": {"type": "turn_aborted", "reason": "interrupted"}},
        {"type": "event_msg", "payload": {"type": "task_complete"}},
    ]
    with transcript.open("a", encoding="utf-8") as handle:
        handle.writelines(
            json.dumps(record) + "\n" for record in (finished, model_result, other, *markers)
        )
    after = ok(routes.conversation_handler, path=path, after=first["after"])
    result, model_output, unpaired, *lifecycle = _rows(after)
    assert result["kind"] == "tool-result"
    assert result["tool_activity"] == {
        "id": "codex:exec:check-1",
        "phase": "result",
        "status": "failed",
        "exit_code": 2,
        "duration_ms": 1500,
        "output": "first\nsecond",
    }
    assert result["raw"] == finished and result["id"] != invocation["id"]
    assert model_output["tool_activity"] == {
        "id": "codex:call:check-1",
        "phase": "result",
        "output": "model view",
    }
    assert unpaired["tool_activity"] == {"id": None, "phase": "result", "output": ""}
    assert [(row["kind"], row["title"]) for row in lifecycle] == [
        ("context", "Turn started"),
        ("error", "Turn interrupted"),
        ("context", "Turn completed"),
    ]


def test_claude_tool_results_match_block_ids_and_keep_source(served: syn.SyntheticHomes) -> None:
    path = f".claude/projects/-work-alpha/{syn.S2}.jsonl"
    calls = {
        "type": "assistant",
        "sessionId": syn.S2,
        "message": {
            "content": [
                {"type": "tool_use", "name": "Read", "id": "read-a", "input": {"file_path": "a"}},
                {"type": "tool_use", "name": "Read", "id": "read-b", "input": {"file_path": "b"}},
            ]
        },
    }
    outputs = {
        "type": "user",
        "sessionId": syn.S2,
        "message": {
            "content": [
                {"type": "tool_result", "tool_use_id": "read-b", "content": "b text"},
                {
                    "type": "tool_result",
                    "tool_use_id": "read-a",
                    "content": "error",
                    "is_error": True,
                },
            ]
        },
    }
    compact = {"type": "system", "sessionId": syn.S2, "subtype": "compact_boundary"}
    error = {
        "type": "system",
        "sessionId": syn.S2,
        "subtype": "api_error",
        "message": "rate limited",
    }
    (served.root / path).write_text(
        "".join(json.dumps(record) + "\n" for record in (calls, outputs, compact, error)),
        encoding="utf-8",
    )
    call_a, call_b, result_b, result_a, compact_row, error_row = _rows(
        ok(routes.conversation_handler, path=path)
    )
    assert call_a["tool_activity"] == {"id": "claude:tool:read-a", "phase": "call"}
    assert call_b["tool_activity"] == {"id": "claude:tool:read-b", "phase": "call"}
    assert result_b["tool_activity"] == {
        "id": "claude:tool:read-b",
        "phase": "result",
        "output": "b text",
    }
    assert result_a["tool_activity"] == {
        "id": "claude:tool:read-a",
        "phase": "result",
        "output": "error",
        "status": "failed",
    }
    assert result_a["raw"] == result_b["raw"] == outputs
    assert result_a["id"] != result_b["id"]
    assert compact_row["title"] == "Context compacted" and compact_row["raw"] == compact
    assert error_row["kind"] == "error" and error_row["text"] == "rate limited"


def test_codex_indexed_tools_and_task_rows_keep_known_details(served: syn.SyntheticHomes) -> None:
    changes = [{"path": "fixture.txt", "kind": "update", "diff": "saved diff"}]
    items: list[dict[str, object]] = [
        {
            "type": "commandExecution",
            "command": "wc fixture.txt",
            "cwd": "/fixture",
            "status": "completed",
            "exitCode": 0,
            "durationMs": 0,
            "aggregatedOutput": "0",
        },
        {"type": "fileChange", "changes": changes},
        {"type": "plan", "text": "Read fixture"},
        {"type": "todoList", "items": [{"text": "Read fixture", "status": "inProgress"}]},
        {"type": "error", "message": "Task ended"},
        {"type": "commandExecution", "id": "conflicting", "command": "wc other.txt"},
    ]
    with closing(sqlite3.connect(served.codex.path / "thread_history_1.sqlite")) as conn, conn:
        conn.executemany(
            "INSERT INTO thread_items "
            "(thread_id, turn_id, item_id, rollout_ordinal, created_at_ms, item_json, item_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (syn.T3, "turn-1", f"item-{index}", index, 1, json.dumps(item), item["type"])
                for index, item in enumerate(items, start=2)
            ],
        )
    command, file_change, plan, tasks, error, conflict = _rows(
        ok(routes.conversation_handler, agent="codex", home=".codex", id=syn.T3, limit=len(items))
    )
    assert command["tool_activity"] == {
        "id": "codex:item:item-2",
        "phase": "complete",
        "command": "wc fixture.txt",
        "cwd": "/fixture",
        "status": "completed",
        "exit_code": 0,
        "duration_ms": 0,
        "output": "0",
    }
    assert file_change["tool_activity"] == {
        "id": "codex:item:item-3",
        "phase": "complete",
        "paths": ["fixture.txt"],
        "patches": [{"path": "fixture.txt", "text": "saved diff"}],
    }
    assert file_change["raw"] == items[1] and file_change["text"] is None
    assert plan["kind"] == "plan" and plan["text"] == "Read fixture"
    assert tasks["kind"] == "task-list"
    assert tasks["tasks"] == [{"text": "Read fixture", "status": "inProgress"}]
    assert tasks["raw"] == items[3]
    assert error["kind"] == "error" and error["text"] == "Task ended"
    assert conflict["tool_activity"] == {"id": None, "phase": "complete", "command": "wc other.txt"}


@pytest.mark.parametrize(
    ("agent", "record", "attachments"),
    [
        (
            "codex",
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {"type": "input_image", "image_url": "https://example.invalid/private"},
                    ],
                },
            },
            [{"kind": "image"}],
        ),
        (
            "claude",
            {
                "type": "user",
                "message": {
                    "role": "user",
                    "content": [
                        {"type": "document", "title": "Notes.pdf", "source": {"data": "opaque"}},
                        {"type": "image", "source": {"url": "https://example.invalid/private"}},
                    ],
                },
            },
            [{"kind": "document", "name": "Notes.pdf"}, {"kind": "image"}],
        ),
    ],
)
def test_attachment_only_prompt_keeps_descriptors_and_original(
    served: syn.SyntheticHomes,
    agent: str,
    record: dict[str, object],
    attachments: list[dict[str, str]],
) -> None:
    path = (
        f".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
        if agent == "codex"
        else f".claude/projects/-work-alpha/{syn.S2}.jsonl"
    )
    with (served.root / path).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    [row] = _rows(ok(routes.conversation_handler, path=path, limit=1))
    assert row["kind"] == "prompt" and row["text"] == ""
    assert row["attachments"] == attachments
    assert row["raw"] == record
