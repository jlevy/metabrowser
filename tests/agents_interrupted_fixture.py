"""Synthetic homes with an interruption, an unknown source, and an orphaned turn."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from metabrowser.builtin_plugins.agents import codex
from tests import agents_synthetic_home as syn


def build(root: Path) -> syn.SyntheticHomes:
    homes = syn.build(root)
    history = codex.history_db(homes.codex)
    assert history is not None
    with sqlite3.connect(history) as conn:
        conn.execute(
            "UPDATE thread_turns SET status = 'interrupted', error_json = NULL "
            "WHERE thread_id = ? AND rollout_ordinal = "
            "(SELECT max(rollout_ordinal) FROM thread_turns WHERE thread_id = ?)",
            (syn.T1, syn.T1),
        )
    state = codex.state_db(homes.codex)
    assert state is not None
    with sqlite3.connect(state) as conn:
        conn.execute(
            "UPDATE threads SET thread_source = 'future-agent-origin' WHERE id = ?", (syn.T3,)
        )
    return homes


if __name__ == "__main__":
    build(Path(sys.argv[1]))
