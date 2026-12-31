"""Nested tool metadata uses the same wire validation as its source record."""

from __future__ import annotations

import json

import pytest

from metabrowser.builtin_plugins.agents import conversation
from metabrowser.builtin_plugins.agents.model import SessionSummary


@pytest.mark.parametrize(
    "arguments",
    [
        json.dumps({"command": ["wc", chr(0xD800)]}),
        json.dumps({"workdir": chr(0xD800)}),
        '{"command": 1e400}',
        "{",
    ],
)
def test_invalid_nested_tool_metadata_keeps_original_text(arguments: str) -> None:
    record = {
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "exec_command",
            "call_id": "unit-call",
            "arguments": arguments,
        },
    }
    page = conversation.Page(
        "rollout", "rollout.jsonl", None, (conversation.Record(0, json.dumps(record)),)
    )
    [row] = conversation.project_rows(page, SessionSummary("codex", "unit"), lambda *_: None)
    assert row["text"] == arguments and row["raw"] == record
    assert row["tool_activity"] == {"id": "codex:call:unit-call", "phase": "call"}
    json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8")


def test_valid_nested_tool_metadata_preserves_unicode_and_command_arguments() -> None:
    arguments = json.dumps({"command": ["wc", "Café notes"], "workdir": "/fixture"})
    record = {
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "exec_command",
            "call_id": "unit-call",
            "arguments": arguments,
        },
    }
    page = conversation.Page(
        "rollout", "rollout.jsonl", None, (conversation.Record(0, json.dumps(record)),)
    )
    [row] = conversation.project_rows(page, SessionSummary("codex", "unit"), lambda *_: None)
    assert row["text"] == arguments and row["raw"] == record
    assert row["tool_activity"] == {
        "id": "codex:call:unit-call",
        "phase": "call",
        "command": "wc 'Café notes'",
        "cwd": "/fixture",
    }
