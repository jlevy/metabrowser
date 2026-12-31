"""Native source identity, revisions and bounded clock-aligned metering."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from metabrowser import server
from metabrowser.builtin_plugins.agents import catalog, codex, routes, usage, usage_sources
from metabrowser.builtin_plugins.agents.model import DriftCollector, Home, SessionSummary
from metabrowser.builtin_plugins.agents.readers import as_dict, as_list
from tests import agents_synthetic_home as syn
from tests import agents_usage_fixture as fixture
from tests.test_agents_catalog import call, ok


def test_revisions_keep_first_completion_and_home_identity() -> None:
    response = usage.Response(90, "codex", None, 50, 15, None, None, None)
    rows = [
        ("one", usage.Observation("shared", r))
        for r in [
            response,
            replace(response, at=99, model="observed"),
            replace(response, at=101, input=60),
        ]
    ]
    rows.append(("two", usage.Observation("shared", replace(response, at=100, model="different"))))
    result = usage.reduce_usage(rows, "live", 150)
    assert result == usage.reduce_usage(reversed(rows), "live", 150)
    assert [g["model"] for item in as_list(result["groups"]) if (g := as_dict(item))] == [
        "different"
    ]
    within = usage.reduce_usage(rows, "live", 149)
    assert within["revised_responses"] == 1
    assert within["latest"] == {
        "at": 100,
        "agent": "codex",
        "model": "different",
        "input": 50,
        "output": 15,
        "cached_input": None,
        "cache_write_input": None,
        "reasoning_output": None,
    }
    assert [
        (g["model"], g["input"]) for item in as_list(within["groups"]) if (g := as_dict(item))
    ] == [("different", 50), ("observed", 60)]


def test_recent_metered_requests_outlive_chart_bins_and_include_capped_segments() -> None:
    now = 1000.0
    response = usage.Response(now - 1, "codex", "meter", 0, 5, None, None, None)
    total = usage.LIVE_SEGMENTS_PER_BUCKET + 6
    observations = [
        ("home", usage.Observation(f"{index:04}", replace(response, input=index)))
        for index in range(total)
    ]
    live = usage.reduce_usage(observations, "live", now)
    recent = [row for item in as_list(live["recent"]) if (row := as_dict(item)) is not None]
    assert [row["input"] for row in recent] == list(range(total - usage.RECENT_REQUESTS, total))
    assert len({row["id"] for row in recent}) == usage.RECENT_REQUESTS
    after = usage.reduce_usage(reversed(observations), "live", now + 60)
    assert after["buckets"] == []
    assert after["recent"] == recent


@pytest.mark.parametrize("choice", usage.LIVE_BUCKETS)
def test_live_bucket_ignores_its_left_boundary_and_conserves_totals(choice: str) -> None:
    width = usage.LIVE_BUCKETS[choice]
    now = 1800.5
    start = now - width * usage.LIVE_INTERVALS
    response = usage.Response(now, "codex", "example", 11, 5, None, None, None)
    observations = [
        ("home", usage.Observation(str(index), replace(response, at=at)))
        for index, at in enumerate((start - 0.1, start, start + 0.1, now - width, now, now + 0.1))
    ]
    result = usage.reduce_usage(observations, "live", now, live_bucket=choice)
    assert result["start"] == start
    assert result["bucket_seconds"] == width
    buckets = [bucket for row in as_list(result["buckets"]) if (bucket := as_dict(row))]
    assert [(bucket["start"], bucket["responses"], bucket["input"]) for bucket in buckets] == [
        (int(start // width) * width, 1, 11),
        (int(now // width - 1) * width, 1, 11),
        (int(now // width) * width, 1, 11),
    ]
    assert all(len(as_list(bucket["segments"])) == 1 for bucket in buckets)


def test_claude_measured_subclasses_and_error_stubs() -> None:
    message: dict[str, object] = {
        "type": "assistant",
        "timestamp": 100,
        "message": {
            "id": "x",
            "model": "m",
            "usage": {
                "input_tokens": 4,
                "output_tokens": 9,
                "cache_read_input_tokens": 25,
                "cache_creation_input_tokens": 3,
                "output_tokens_details": {"thinking_tokens": 0},
            },
        },
    }
    fact = usage.claude_response(message)
    assert fact and (fact.response.input, fact.response.output) == (32, 9)
    assert (
        fact.response.cached_input,
        fact.response.cache_write_input,
        fact.response.reasoning_output,
    ) == (25, 3, 0)
    assert usage.claude_response({**message, "isApiErrorMessage": True}) is None


def test_alias_rewrite_and_scope_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = fixture.build(tmp_path / "served")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    try:
        first = ok(routes.usage_handler, range="live", folder=".codex")
        latest = as_dict(first["latest"])
        assert latest and latest["model"] == "codex-synthetic"
        path = next(homes.codex.path.glob(f"sessions/**/*{syn.T8}.jsonl"))
        path.write_text("", encoding="utf-8")
        assert ok(routes.usage_handler, range="live", folder=".codex")["latest"] is None
        outside = homes.root / path.name
        outside.write_text(
            json.dumps(
                {
                    "timestamp": syn.NOW,
                    "type": "token_usage_record",
                    "payload": {
                        "response_id": "forged",
                        "usage": {"input_tokens": 99, "output_tokens": 999},
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        path.unlink()
        path.symlink_to(outside)
        assert ok(routes.usage_handler, range="live", folder=".codex")["latest"] is None
        assert call(routes.usage_handler, range="yesterday")[0] == 400
        assert call(routes.usage_handler, range="live", bucket="2s")[0] == 400
        assert call(routes.usage_handler, range="6h", bucket="1m")[0] == 400
        assert call(routes.usage_handler, now="nan")[0] == 400
    finally:
        catalog.reset()


def test_cold_codex_meter_returns_records_while_the_catalog_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    homes = fixture.build(tmp_path / "served")
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    server._set_root_dir(homes.root)  # pyright: ignore[reportPrivateUsage]
    full_pass = threading.Event()
    release = threading.Event()
    discover = codex.discover

    def hold_catalog(
        home: Home,
        limit: int = codex.DISCOVER_LIMIT,
        drift: DriftCollector | None = None,
        *,
        since: float | None = None,
        allowed: Callable[[Path, Home], str | None] | None = None,
    ) -> list[SessionSummary]:
        if since is None:
            full_pass.set()
            release.wait()
        return discover(home, limit, drift, since=since, allowed=allowed)

    monkeypatch.setattr(codex, "discover", hold_catalog)
    try:
        status, early = call(
            routes.usage_handler, range="live", bucket="5s", folder=".codex", now=syn.NOW
        )
        assert status == 200, early
        assert full_pass.wait(5)
        coverage = as_dict(early["coverage"])
        assert coverage and coverage["pending_homes"] == 1 and coverage["partial"]
        assert isinstance(coverage["sampled_files"], int) and coverage["sampled_files"] > 0
        latest = as_dict(early["latest"])
        assert latest and latest["model"] == "codex-synthetic"
    finally:
        release.set()
        catalog.reset()


def test_verified_turn_index_recovers_model_beyond_tail(tmp_path: Path) -> None:
    home = Home("codex", tmp_path)
    path = home.path / "sessions" / f"rollout-2026-11-18T04-00-00-{syn.T8}.jsonl"
    path.parent.mkdir()
    lines = [
        {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "exact"}},
        {"type": "turn_context", "payload": {"turn_id": "exact", "model": "verified"}},
        {"padding": " " * usage_sources.TAIL_BYTES},
        {
            "type": "token_usage_record",
            "timestamp": 100,
            "payload": {
                "turn_id": "exact",
                "thread_id": syn.T8,
                "response_id": "r",
                "usage": {"input_tokens": 23, "output_tokens": 5},
            },
        },
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    database = home.path / "thread_history_1.sqlite"
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute(
            "CREATE TABLE thread_turns(thread_id TEXT, turn_id TEXT, rollout_byte_offset INTEGER, PRIMARY KEY(thread_id,turn_id))"
        )
        conn.execute("INSERT INTO thread_turns VALUES(?,?,?)", (syn.T8, "exact", 0))
    server._set_root_dir(home.path)  # pyright: ignore[reportPrivateUsage]
    session = SessionSummary(agent="codex", session_id=syn.T8, source_paths=(str(path),))
    counts: Counter[str] = Counter()
    samples = usage_sources.sample_home(home, [session], set(), routes._home_source, counts, set())  # pyright: ignore[reportPrivateUsage]
    assert [fact.response.model for _, fact in samples] == ["verified"]
    assert counts["partial_files"] == 1
    # A stale index hint landing on a different record cannot label this response.
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("UPDATE thread_turns SET rollout_byte_offset=1")
    with path.open("a", encoding="utf-8") as stream:
        stream.write("{}\n")
    samples = usage_sources.sample_home(home, [session], set(), routes._home_source, counts, set())  # pyright: ignore[reportPrivateUsage]
    assert [fact.response.model for _, fact in samples] == [None]
