"""Synthetic metered completions, including the echoes each provider writes."""

from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from tests import agents_synthetic_home as syn


def build(root: Path) -> syn.SyntheticHomes:
    homes = syn.build(root)
    claude = homes.claude.path / "projects" / "-work-alpha" / f"{syn.S1}.jsonl"
    codex = next(homes.codex.path.glob(f"sessions/**/*{syn.T8}.jsonl"))
    token = {
        "input_tokens": 100,
        "output_tokens": 22,
        "cached_input_tokens": 80,
        "reasoning_output_tokens": 5,
    }
    message = {
        "id": "same-id",
        "model": "claude-synthetic",
        "usage": {
            "input_tokens": 4,
            "output_tokens": 9,
            "cache_read_input_tokens": 10,
            "cache_creation_input_tokens": 3,
        },
    }
    with claude.open("a", encoding="utf-8") as stream:
        for seconds in (5, 3):
            stream.write(
                json.dumps(
                    {
                        "type": "assistant",
                        "timestamp": syn.iso(syn.NOW - seconds),
                        "message": message,
                    }
                )
                + "\n"
            )
    with codex.open("a", encoding="utf-8") as stream:
        for seconds, kind, payload in [
            (10801, "turn_context", {"turn_id": "earlier", "model": "earlier-model"}),
            (
                10800,
                "token_usage_record",
                {"turn_id": "earlier", "response_id": "earlier-response", "usage": token},
            ),
            (10799, "response_item", {"text": " " * (520 * 1024)}),
            (80, "turn_context", {"turn_id": "old", "model": "old-model"}),
            (
                75,
                "token_usage_record",
                {"turn_id": "old", "response_id": "old-response", "usage": token},
            ),
            (12, "turn_context", {"turn_id": "current", "model": "codex-synthetic"}),
            (10, "turn_context", {"turn_id": "different", "model": "unused-model"}),
            (
                2,
                "token_usage_record",
                {"turn_id": "current", "response_id": "same-id", "usage": token},
            ),
            (2, "event_msg", {"type": "token_count", "info": {"last_token_usage": token}}),
        ]:
            stream.write(
                json.dumps(
                    {"type": kind, "timestamp": syn.iso(syn.NOW - seconds), "payload": payload}
                )
                + "\n"
            )
    with closing(sqlite3.connect(homes.codex.path / "state_5.sqlite")) as db, db:
        db.execute("UPDATE threads SET updated_at_ms=? WHERE id=?", (int(syn.NOW * 1000), syn.T8))
    return homes


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
