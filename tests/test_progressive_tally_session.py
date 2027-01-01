"""Browserless session invariants for the SDK progressive tally primitives."""

from __future__ import annotations

from tests.golden_harness import run_session


def test_progressive_tally_session_invariants() -> None:
    out = run_session("progressive-tally-session.js")

    tally = out["tally"]
    assert tally["wrapper_identity_preserved"] is True
    assert tally["delayed_added_once_never_removed"] is True
    assert tally["busy_spinner_reused"] is True
    assert tally["dispose_and_clear_noop_after"] is True
    assert tally["texts"] == {
        "zero_of_total": "0 of 861 commits scanned",
        "mid_commits": "480 of 861 commits scanned",
        "phase_graphed": "1,240 of 2,110 files graphed",
        "approx_count": "~1,200 files graphed",
        "empty_verb_total": "18 of 50 records",
        "empty_verb_count_only": "18 records",
        "detail_plural": "1,420 files searched · 38 matches",
        "detail_singular": "1,420 files searched · 1 match",
        "detail_zero": "1,420 files searched · 0 matches",
        "render_index_progress": "18 of 50 records",
    }

    stream = out["stream"]
    assert stream["plain_json"]["accept"] == "application/x-ndjson, application/json"
    assert stream["plain_json"]["result"] == {"ok": True, "files": 42}
    assert stream["ndjson_chunked"]["coalesced_progress_counts"] == [480]
    assert stream["ndjson_chunked"]["batch_count"] == 2
    assert stream["ndjson_chunked"]["result"] == {"summary": "café · —", "commits": 861}
    assert stream["ndjson_chunked"]["raf_cancelled_count"] == 4
    assert stream["mid_stream_error"] == {
        "message": "git log timed out",
        "status": 504,
        "payload": {"error": "git log timed out", "code": "timeout"},
    }
    assert stream["pre_stream_http_503"] == {
        "message": "fetchPluginDataStream code-analysis/graph: 503",
        "status": 503,
        "payload": {"error": "fdu unavailable", "code": "tool_missing"},
    }
    assert stream["abort"] == {"name": "AbortError", "reader_cancelled": True}
    assert "without a terminal frame" in stream["truncated_eof_error"]
    assert stream["no_raf_text_fallback"] == {
        "progress_counts": [7],
        "result": {"fallback": True},
    }
