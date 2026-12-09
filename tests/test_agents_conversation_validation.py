"""Conversation records remain representable without losing neighboring entries."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from metabrowser.builtin_plugins.agents import codex, conversation
from metabrowser.builtin_plugins.agents.model import Home, SessionSummary


@pytest.mark.parametrize(
    "raw",
    [
        '{"value": 1e400}',
        '{"value": NaN}',
        '{"value": Infinity}',
        json.dumps({"value": chr(0xD800)}),
        '{"value": "' + chr(0xD800) + '"}',
        b'{"value": "\xff"}',
        '{"value": 1}'.encode("utf-16"),
        "[]",
        "{",
    ],
)
def test_invalid_wire_json_keeps_neighboring_records(raw: bytes | str) -> None:
    valid = {"type": "agentMessage", "text": "A readable reply", "value": 1.5}
    assert conversation.decode_json_object(raw) is None
    page = conversation.Page(
        "indexed",
        "history.sqlite",
        None,
        (
            conversation.Record(1, raw, item_type="agentMessage"),
            conversation.Record(2, json.dumps(valid), item_type="agentMessage"),
        ),
    )
    invalid, neighbor = conversation.project_rows(
        page, SessionSummary("codex", "unit"), lambda *_: None
    )
    assert invalid["raw"] is None and invalid["raw_omitted"] == "invalid_json"
    assert neighbor["text"] == valid["text"] and neighbor["raw"] == valid
    json.dumps([invalid, neighbor], ensure_ascii=False, allow_nan=False).encode("utf-8")


@pytest.mark.parametrize("as_bytes", [False, True])
def test_wire_json_preserves_finite_values_and_unicode(as_bytes: bool) -> None:
    value = {"text": "Café 🌱", "values": [None, True, 42, 1.5, {"amount": -2.25}]}
    text = json.dumps(value, ensure_ascii=False)
    assert conversation.decode_json_object(text.encode("utf-8") if as_bytes else text) == value


def test_indexed_storage_types_preserve_rows_and_paging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "history.sqlite"
    first = json.dumps({"type": "agentMessage", "text": "First"})
    second = json.dumps({"type": "agentMessage", "text": "Second"}).encode("utf-8")
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute(
            "CREATE TABLE thread_items (thread_id, rollout_ordinal, created_at_ms, item_json, item_type)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX ordered_items ON thread_items(thread_id, rollout_ordinal)"
        )
        conn.executemany(
            "INSERT INTO thread_items VALUES ('unit', ?, 1000, ?, ?)",
            [
                (1, first, "agentMessage"),
                (2, second, b"agentMessage"),
                (3, 42, 42),
                (4, b"\xff", None),
            ],
        )
    monkeypatch.setattr(codex, "history_db", lambda _home: database)
    home = Home("codex", tmp_path)
    session = SessionSummary("codex", "unit")

    def page(cursor: conversation.Cursor | None = None) -> conversation.Page:
        return conversation.read_page(home, session, (), "unit", cursor, 2, lambda _: database.name)

    newest = page()
    assert newest.kind == "indexed" and newest.before is not None
    assert [record.position for record in newest.records] == [3, 4]
    rows = conversation.project_rows(newest, session, lambda *_: None)
    assert [row["raw_omitted"] for row in rows] == ["invalid_json", "invalid_json"]
    older = page(conversation.Cursor.decode(newest.before, "unit", "before"))
    assert [record.position for record in older.records] == [1, 2]
    assert [row["text"] for row in conversation.project_rows(older, session, lambda *_: None)] == [
        "First",
        "Second",
    ]
