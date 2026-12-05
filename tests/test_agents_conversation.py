"""The native conversation route pages real provider shapes without guessed lineage."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from threading import Event

import pytest

from metabrowser import server
from metabrowser.builtin_plugins.agents import catalog, routes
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
