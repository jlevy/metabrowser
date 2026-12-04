"""Synthetic nested conversations in both provider formats."""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from tests import agents_synthetic_home as syn


def _claude_result(path: Path, child_id: str, use_id: str) -> None:
    record = {
        "type": "user",
        "sessionId": syn.S1,
        "timestamp": syn.iso(syn.T0 + 80),
        "message": {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": use_id, "content": "Child result"},
            ],
        },
        "toolUseResult": {"agentId": child_id, "status": "completed"},
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def build(root: Path) -> syn.SyntheticHomes:
    """Extend the general Agents fixture without changing its other contracts."""
    homes = syn.build(root)
    project = homes.claude.path / "projects" / "-work-alpha"
    _claude_result(project / f"{syn.S1}.jsonl", "aaa", "toolu_task")
    _claude_result(project / syn.S1 / "subagents" / "agent-aaa.jsonl", "bbb", "toolu_nested")

    with closing(sqlite3.connect(homes.codex.path / "state_5.sqlite")) as conn, conn:
        conn.execute("INSERT INTO thread_spawn_edges VALUES (?, ?, 'closed')", (syn.T2, syn.T3))
    with closing(sqlite3.connect(homes.codex.path / "thread_history_1.sqlite")) as conn, conn:
        conn.execute(
            "CREATE UNIQUE INDEX idx_thread_items_page ON thread_items(thread_id, rollout_ordinal)"
        )
        conn.execute(
            "UPDATE thread_items SET item_json=? WHERE thread_id=? AND rollout_ordinal=10",
            (
                json.dumps(
                    {
                        "type": "collabAgentToolCall",
                        "tool": "spawn_agent",
                        "receiverThreadIds": [syn.T2],
                    }
                ),
                syn.T1,
            ),
        )
        for tid, ordinal, kind, body in (
            (syn.T2, 2, "subAgentActivity", {"agent_thread_id": syn.T3, "kind": "spawned"}),
            (syn.T3, 1, "agentMessage", {"text": "nested Codex reply"}),
        ):
            conn.execute(
                "INSERT INTO thread_items (thread_id, turn_id, item_id, rollout_ordinal, created_at_ms, item_json, item_type) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    tid,
                    f"turn-{ordinal}",
                    f"item-{ordinal}",
                    ordinal,
                    int((syn.T0 + 130 + ordinal) * 1000),
                    json.dumps({"type": kind, **body}),
                    kind,
                ),
            )
    return homes


if __name__ == "__main__":
    build(Path(sys.argv[1]))
