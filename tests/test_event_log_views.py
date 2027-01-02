"""The event log read as spans: nested, timed, and counted (``event_log_views``).

The fixture segment tells the stuck-page story of 2026-11-19 (a refresh that could not
connect, GitHub's 503, a comparison whose job and process never ended before the server was
killed mid-line); the rest build a log line by line to hold each rule: where a span starts,
what a filter keeps, how the distribution is cut, and what a hand-edited file may not do.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from metabrowser import event_log, event_log_views
from metabrowser.event_log_views import ViewError

FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "event-log-views"
    / "events-20261119T220000Z-p7007-000.jsonl"
)


def _stamp(second: float) -> str:
    whole = int(second)
    milli = round((second - whole) * 1000)
    return f"2026-11-19T22:{whole // 60:02d}:{whole % 60:02d}.{milli:03d}Z"


def _line(second: float, event: str, kind: str, name: str, **fields: Any) -> str:
    attrs = fields.pop("attrs", None)
    record: dict[str, Any] = {
        "v": 1,
        "ts": _stamp(second),
        "event": event,
        "kind": kind,
        "name": name,
    }
    record.update(fields)
    record.setdefault("pid", 1)
    if attrs is not None:
        record["attrs"] = attrs
    return json.dumps(record)


def _table(*lines: str) -> event_log_views.Table:
    return event_log_views.build_table(("\n".join(lines) + "\n").encode())


def _roots(table: event_log_views.Table, **params: str) -> dict[str, Any]:
    return event_log_views.timeline(
        table, event_log_views.parse_filter(params), parent=None, offset=0, limit=1000
    )


@pytest.fixture(scope="module")
def story() -> event_log_views.Table:
    return event_log_views.build_table(FIXTURE.read_bytes())


# ── Reading a segment ───────────────────────────────────────────────────────────────


def test_a_segment_is_read_as_spans_marks_and_reports(story: event_log_views.Table) -> None:
    log = event_log_views.log_summary(story)
    assert (log["records"], log["spans"], log["unfinished"]) == (58, 46, 2)
    # The torn last line, and the line of a later schema version, are counted and skipped.
    assert log["skipped"] == 2
    assert log["pids"] == [7007]
    assert story.offset_ms(story.items[-1]) > 199_000
    kinds = {item.type for item in story.items}
    assert kinds == {"span", "mark", "report"}


def test_a_span_starts_where_its_best_record_says(story: event_log_views.Table) -> None:
    # A job's start record is exact; the process under it has only open records, which
    # carry its age so far; a request has only its end record, and its duration.
    job = story.spans["7007:45"]
    assert job.start == pytest.approx(story.first + 199.91, abs=1e-3)
    process = story.spans["7007:46"]
    assert process.start == pytest.approx(story.first + 199.93, abs=1e-3)
    request = story.spans["7007:1"]
    assert (request.start - story.first) * 1000 == pytest.approx(899.2, abs=0.5)


def test_a_span_with_no_end_is_unfinished_and_aged_to_the_logs_last_record(
    story: event_log_views.Table,
) -> None:
    job = story.spans["7007:45"]
    assert job.unfinished and not job.ended
    assert job.opens == 3
    assert story.elapsed_ms(job) == pytest.approx((story.last - job.start) * 1000)
    assert story.elapsed_ms(story.spans["7007:44"]) == 30003.1


def test_a_report_made_while_a_wait_still_ran_is_not_a_time_to_rank(
    story: event_log_views.Table,
) -> None:
    waits = [i for i in story.items if i.name == "wait githubPull:diffSummary"]
    assert [(i.event, story.elapsed_ms(i)) for i in waits] == [("open", None), ("end", 32100.0)]


def test_lines_that_are_not_records_of_this_version_are_counted_not_read() -> None:
    table = event_log_views.build_table(
        b'{"v":2,"ts":"2026-11-19T22:00:00.000Z"}\nnot json\n\n'
        + _line(1, "mark", "lifecycle", "server.start").encode()
        + b'\n{"v":1,"ts":"2026-11'
    )
    assert (table.records, table.skipped) == (1, 3)


@pytest.mark.parametrize(
    ("claimed", "kept"),
    [
        (5.0, 5.0),
        (-3.0, 0.0),
        (1e18, event_log_views.MAX_DURATION_MS),
        (1e300, event_log_views.MAX_DURATION_MS),
        (float("inf"), None),
        (True, None),
        ("5", None),
    ],
)
def test_a_duration_a_file_claims_is_kept_within_what_a_calendar_can_hold(
    claimed: object, kept: float | None
) -> None:
    table = _table(_line(1, "end", "job", "x", span=1, dur_ms=claimed, outcome="ok"))
    assert table.spans["1:1"].dur_ms == kept
    log = event_log_views.log_summary(table)
    assert log["started"] and log["ended"], "a start the calendar can show"


@pytest.mark.parametrize(
    "stamp", ["0001-01-01T00:00:00Z", "1969-12-31T23:59:59Z", "9999-12-31T23:59:59Z", "nonsense"]
)
def test_a_time_outside_the_years_the_writer_could_have_stamped_is_no_time(stamp: str) -> None:
    table = event_log_views.build_table(
        json.dumps(
            {"v": 1, "ts": stamp, "event": "end", "kind": "job", "name": "x", "span": 1, "pid": 1}
        ).encode()
    )
    assert (table.records, table.skipped, table.items) == (0, 1, [])


def test_an_attribute_a_file_nests_past_the_bound_or_makes_not_finite_is_cut() -> None:
    nested: dict[str, Any] = {"deep": 1}
    for _ in range(event_log_views.MAX_ATTR_DEPTH + 3):
        nested = {"in": nested}
    table = _table(
        _line(
            1,
            "end",
            "job",
            "x",
            span=1,
            dur_ms=1.0,
            attrs={"nested": nested, "kept": [1, {"a": 2}]},
        )
    )
    attrs = table.spans["1:1"].attrs
    assert attrs["kept"] == [1, {"a": 2}]
    json.dumps(attrs, allow_nan=False)
    cut = attrs["nested"]
    for _ in range(event_log_views.MAX_ATTR_DEPTH - 2):
        cut = cut["in"]
    assert cut == {"in": None}


def test_a_record_with_no_usable_time_is_left_out() -> None:
    table = _table(
        '{"v":1,"event":"mark","kind":"lifecycle","name":"no time"}',
        '{"v":1,"ts":"yesterday","event":"mark","kind":"lifecycle","name":"bad time"}',
        _line(2, "mark", "lifecycle", "server.start"),
    )
    assert [i.name for i in table.items] == ["server.start"]


def test_an_empty_file_is_an_empty_table() -> None:
    table = event_log_views.build_table(b"")
    assert (table.records, table.items) == (0, [])
    assert event_log_views.log_summary(table)["started"] is None
    assert _roots(table)["rows"] == []


# ── Nesting ─────────────────────────────────────────────────────────────────────────


def test_a_job_nests_under_its_request_and_a_process_under_its_job(
    story: event_log_views.Table,
) -> None:
    answer = _roots(story)
    refresh = next(r for r in answer["rows"] if r["key"] == "7007:22")
    assert (refresh["children"], refresh["below"]) == (1, 3)
    job = event_log_views.timeline(
        story, event_log_views.parse_filter({}), parent="7007:22", offset=0, limit=10
    )["rows"]
    assert [(r["key"], r["children"]) for r in job] == [("7007:23", 2)]
    inner = event_log_views.timeline(
        story, event_log_views.parse_filter({}), parent="7007:23", offset=0, limit=10
    )["rows"]
    assert [(r["kind"], r["name"]) for r in inner] == [
        ("subprocess", "gh api"),
        ("probe", "probe api.github.com:443"),
    ]
    assert all(r["parent"] == "7007:23" for r in inner)


def test_roots_are_in_time_order_with_marks_and_reports_among_them(
    story: event_log_views.Table,
) -> None:
    rows = _roots(story)["rows"]
    starts = [r["start_ms"] for r in rows]
    assert starts == sorted(starts)
    assert rows[0]["type"] == "mark" and rows[0]["name"] == "server.start"
    assert {r["type"] for r in rows} == {"span", "mark", "report"}


def test_a_page_of_roots_says_whether_more_follow() -> None:
    table = _table(
        *[
            _line(i, "end", "request", f"GET /{i}", span=i, dur_ms=1.0, outcome="ok")
            for i in range(1, 8)
        ]
    )
    first = event_log_views.timeline(
        table, event_log_views.parse_filter({}), parent=None, offset=0, limit=3
    )
    assert (first["total"], len(first["rows"]), first["has_more"]) == (7, 3, True)
    last = event_log_views.timeline(
        table, event_log_views.parse_filter({}), parent=None, offset=6, limit=3
    )
    assert (len(last["rows"]), last["has_more"]) == (1, False)


def test_a_span_whose_parent_is_in_an_earlier_segment_is_a_root_marked_orphan() -> None:
    table = _table(
        _line(5, "end", "subprocess", "git fetch", span=9, parent=3, dur_ms=2.0, outcome="ok")
    )
    (row,) = _roots(table)["rows"]
    assert row["orphan"] is True and row["parent"] is None


def test_spans_nested_in_a_circle_are_all_shown() -> None:
    table = _table(
        _line(5, "end", "job", "a", span=1, parent=2, dur_ms=1.0, outcome="ok"),
        _line(6, "end", "job", "b", span=2, parent=1, dur_ms=1.0, outcome="ok"),
        _line(7, "end", "job", "self", span=3, parent=3, dur_ms=1.0, outcome="ok"),
    )
    reachable = {r["name"] for r in _roots(table)["rows"]}
    assert "self" in reachable
    below = [
        r["name"]
        for root in _roots(table)["rows"]
        for r in event_log_views.timeline(
            table, event_log_views.parse_filter({}), parent=root["key"], offset=0, limit=9
        )["rows"]
    ]
    assert sorted(reachable | set(below)) == ["a", "b", "self"]


def test_a_deep_chain_is_put_together_in_time_linear_in_its_length() -> None:
    """A segment holds at most about 8,000 spans, and one chain of them cost 14 s to read
    when each span's depth was walked to the root and each link checked for a circle by
    walking all the way up (review A of #633). Now each is settled once."""

    count = 8_000
    lines = [
        _line(1, "end", "job", f"s{n}", span=n, parent=n - 1 if n > 1 else None, dur_ms=1.0)
        for n in range(1, count + 1)
    ]
    started = time.perf_counter()
    table = _table(*lines)
    answer = _roots(table)
    took = time.perf_counter() - started
    assert took < 3.0, f"{count} spans nested in a chain took {took:.1f} s"
    assert table.depth["1:1"] == 0 and table.depth[f"1:{count}"] == count - 1
    (root,) = answer["rows"]
    assert (root["children"], root["below"]) == (1, count - 1)


def test_a_long_circle_is_cut_once_and_every_span_is_still_shown() -> None:
    count = 4_000
    lines = [
        _line(1, "end", "job", f"s{n}", span=n, parent=n % count + 1, dur_ms=1.0)
        for n in range(1, count + 1)
    ]
    table = _table(*lines)
    roots = [span for span in table.spans.values() if span.parent_key is None]
    assert len(roots) == 1, "one link closes the circle, and only one is cut"
    assert sorted(table.depth.values()) == list(range(count))


def test_two_processes_in_one_file_keep_their_span_numbers_apart() -> None:
    table = _table(
        _line(5, "end", "request", "one", span=1, pid=10, dur_ms=1.0, outcome="ok"),
        _line(6, "end", "job", "child of one", span=2, parent=1, pid=10, dur_ms=1.0, outcome="ok"),
        _line(7, "end", "request", "other", span=1, pid=20, dur_ms=1.0, outcome="ok"),
    )
    assert sorted(table.spans) == ["10:1", "10:2", "20:1"]
    assert table.spans["10:2"].parent_key == "10:1"
    assert table.spans["20:1"].parent_key is None


def test_a_span_that_is_not_in_the_log_is_not_found() -> None:
    table = _table(_line(1, "mark", "lifecycle", "server.start"))
    with pytest.raises(ViewError) as raised:
        event_log_views.timeline(
            table, event_log_views.parse_filter({}), parent="1:99", offset=0, limit=5
        )
    assert (raised.value.code, raised.value.status) == ("span_missing", 404)


# ── Filters ─────────────────────────────────────────────────────────────────────────


def test_a_filter_keeps_the_spans_that_match_and_those_above_them(
    story: event_log_views.Table,
) -> None:
    answer = _roots(story, outcome="timeout,failed")
    assert [(r["key"], r["matched"], r["children"]) for r in answer["rows"]] == [
        ("7007:22", False, 1),
        ("7007:38", False, 1),
    ]
    below = event_log_views.timeline(
        story,
        event_log_views.parse_filter({"outcome": "failed"}),
        parent="7007:23",
        offset=0,
        limit=9,
    )
    # The probe and the gh process both failed; nothing under the job is hidden here, but
    # under the second refresh the process that succeeded is.
    assert {r["name"] for r in below["rows"]} == {"gh api", "probe api.github.com:443"}
    second = event_log_views.timeline(
        story,
        event_log_views.parse_filter({"outcome": "failed"}),
        parent="7007:39",
        offset=0,
        limit=9,
    )
    assert [r["name"] for r in second["rows"]] == ["gh api"]


def test_a_minimum_time_counts_an_unfinished_spans_age(story: event_log_views.Table) -> None:
    answer = _roots(story, min_ms="29000", kind="job,subprocess")
    keys = {r["key"] for r in answer["rows"]}
    assert "7007:44" in keys  # the request that waited for the job that never ended
    inner = event_log_views.timeline(
        story,
        event_log_views.parse_filter({"min_ms": "29000"}),
        parent="7007:44",
        offset=0,
        limit=9,
    )
    assert [(r["key"], r["matched"]) for r in inner["rows"]] == [("7007:45", True)]


def test_a_filter_the_log_has_no_vocabulary_for_is_refused() -> None:
    for params in ({"kind": "bogus"}, {"outcome": "meh"}, {"min_ms": "-1"}, {"cause": "x"}):
        with pytest.raises(ViewError) as raised:
            event_log_views.parse_filter(params)
        assert raised.value.code == "invalid_query"


def test_a_limit_must_be_a_whole_number_in_bounds() -> None:
    assert event_log_views.parse_page({}, default_limit=7) == (0, 7)
    assert event_log_views.parse_page({"offset": "4", "limit": "9"}, default_limit=7) == (4, 9)
    for params in (
        {"limit": "0"},
        {"limit": "x"},
        {"limit": "²"},
        {"offset": "-1"},
        {"limit": str(event_log_views.MAX_LIMIT + 1)},
    ):
        with pytest.raises(ViewError):
            event_log_views.parse_page(params, default_limit=7)


# ── Slowest and the distribution ────────────────────────────────────────────────────


def test_the_slowest_come_first_with_the_spans_above_each(story: event_log_views.Table) -> None:
    answer = event_log_views.slowest(
        story, event_log_views.parse_filter({"kind": "subprocess"}), limit=3
    )
    assert [(r["key"], r["elapsed_ms"]) for r in answer["items"]] == [
        ("7007:24", 30006.4),
        ("7007:46", pytest.approx(29973.0, abs=0.5)),
        ("7007:42", 1810.2),
    ]
    assert answer["items"][1]["state"] == "unfinished"
    assert [s["name"] for s in answer["items"][1]["path"]] == [
        "GET /api/plugin/github/pull-comparison",
        "comparison_cache.manifest",
    ]


def test_every_timed_thing_falls_in_one_bucket_of_the_distribution(
    story: event_log_views.Table,
) -> None:
    answer = event_log_views.slowest(story, event_log_views.parse_filter({}), limit=1)
    assert sum(answer["histogram"]) == answer["timed"]
    assert len(answer["histogram"]) == len(answer["edges_ms"]) + 1
    assert event_log.OPEN_AFTER_MS in answer["edges_ms"]


@pytest.mark.parametrize(
    ("elapsed", "bucket"),
    [
        (0.5, 0),
        (1.0, 1),
        (9.99, 1),
        (10.0, 2),
        (499.0, 3),
        (500.0, 4),
        (1999.0, 4),
        (2000.0, 5),
        (9999.0, 5),
        (10000.0, 6),
    ],
)
def test_a_time_falls_in_the_bucket_between_its_edges(elapsed: float, bucket: int) -> None:
    assert event_log_views._bucket(elapsed) == bucket  # pyright: ignore[reportPrivateUsage]


# ── By kind ─────────────────────────────────────────────────────────────────────────


def test_percentiles_are_nearest_rank() -> None:
    ordered = [float(n) for n in range(1, 21)]
    percentile = event_log_views._percentile  # pyright: ignore[reportPrivateUsage]
    assert (percentile(ordered, 50), percentile(ordered, 95), percentile(ordered, 100)) == (
        10.0,
        19.0,
        20.0,
    )
    assert percentile([4.2], 95) == 4.2
    assert percentile([], 50) is None


def test_each_kind_is_counted_by_outcome_and_timed(story: event_log_views.Table) -> None:
    answer = event_log_views.by_kind(story, event_log_views.parse_filter({}))
    kinds = {k["kind"]: k for k in answer["kinds"]}
    assert [k["kind"] for k in answer["kinds"]] == [
        "request",
        "job",
        "subprocess",
        "browser",
        "lifecycle",
        "loop",
        "probe",
    ]
    assert kinds["request"]["outcomes"] == {"ok": 35, "cancelled": 1}
    assert kinds["job"]["outcomes"] == {"failed": 2, "unfinished": 1}
    assert kinds["request"]["max_ms"] == 30003.1
    names = {n["name"]: n for n in kinds["request"]["names"]}
    assert names["GET /api/file"]["count"] == 10
    assert names["GET /api/file"]["p50_ms"] == 5.2
    # An unfinished job counts as failed work, with the age it reached.
    assert {n["name"]: n["failed"] for n in kinds["job"]["names"]}["comparison_cache.manifest"] == 1
    assert sum(kinds["request"]["histogram"]) == kinds["request"]["timed"]


def test_a_kind_lists_its_names_by_time_and_says_how_many_it_left_out() -> None:
    lines = [
        _line(i, "end", "request", f"GET /r{i}", span=i, dur_ms=float(i), outcome="ok")
        for i in range(1, event_log_views.NAMES_SHOWN + 4)
    ]
    answer = event_log_views.by_kind(_table(*lines), event_log_views.parse_filter({}))
    (group,) = answer["kinds"]
    assert len(group["names"]) == event_log_views.NAMES_SHOWN
    assert group["names_more"] == 3
    assert group["names"][0]["name"] == f"GET /r{event_log_views.NAMES_SHOWN + 3}"


# ── Errors ──────────────────────────────────────────────────────────────────────────


def test_failures_are_grouped_by_cause_with_the_page_apart(story: event_log_views.Table) -> None:
    answer = event_log_views.errors(story, ())
    assert [(c["cause"], c["count"]) for c in answer["causes"]] == [
        ("connect_timeout", 3),
        ("server_error", 2),
    ]
    assert answer["failures"] == 5
    first = answer["causes"][0]
    assert first["addresses"] == ["20.172.24.160"]
    assert first["message"].startswith("GitHub could not be reached because the connection")
    assert {e["key"] for e in first["examples"]} == {"7007:23", "7007:24", "7007:25"}
    assert answer["probe"]["verdict"] == "connect_timeout"
    # A page's never_completed fetch is not counted among the causes.
    assert answer["page_reports"]["count"] == 1
    assert answer["page_reports"]["outcomes"] == {"never_completed": 1}


def test_an_example_is_opened_where_it_happened_when_two_processes_share_a_span_number() -> None:
    """Both processes failed a ``refresh`` numbered 2 under a request numbered 1; the
    examples open the span of their own process, not the first with that number."""

    table = _table(
        _line(1, "end", "request", "GET /a", span=1, pid=1, dur_ms=5.0, outcome="ok"),
        _line(
            2,
            "end",
            "job",
            "refresh",
            span=2,
            parent=1,
            pid=1,
            dur_ms=5.0,
            outcome="failed",
            attrs={"cause": "connect_timeout"},
        ),
        _line(61, "end", "request", "GET /b", span=1, pid=2, dur_ms=5.0, outcome="ok"),
        _line(
            62,
            "end",
            "job",
            "refresh",
            span=2,
            parent=1,
            pid=2,
            dur_ms=5.0,
            outcome="failed",
            attrs={"cause": "connect_timeout"},
        ),
    )
    (group,) = event_log_views.errors(table, ())["causes"]
    assert [(e["pid"], e["span"], e["key"]) for e in group["examples"]] == [
        (2, 2, "2:2"),
        (1, 2, "1:2"),
    ]
    assert [[step["name"] for step in e["path"]] for e in group["examples"]] == [
        ["GET /b"],
        ["GET /a"],
    ]


def test_a_failure_the_page_reported_is_opened_where_it_sits_among_the_roots() -> None:
    table = _table(
        _line(
            1,
            "end",
            "browser",
            "fetch /api/x",
            client="abcd1234-1",
            pid=3,
            dur_ms=4000.0,
            outcome="never_completed",
            attrs={"status": None, "path": "/api/x"},
        ),
    )
    (example,) = event_log_views.errors(table, ())["page_reports"]["examples"]
    assert example["client"] == "abcd1234-1" and example["pid"] == 3 and example["ts"]
    assert table.points[example["key"]].kind == "browser"
    answer = event_log_views.timeline(
        table,
        event_log_views.parse_filter({}),
        parent=None,
        offset=0,
        limit=9,
        focus=example["key"],
    )
    assert answer["focus"]["found"] is True
    assert answer["focus"]["steps"] == [{"parent": None, "key": example["key"], "index": 0}]


def test_work_with_no_end_is_listed_apart_longest_first(story: event_log_views.Table) -> None:
    answer = event_log_views.errors(story, ())
    assert answer["unfinished"]["total"] == 2
    assert [r["key"] for r in answer["unfinished"]["rows"]] == ["7007:45", "7007:46"]
    assert answer["not_failures"] == {"cancelled": 1}


def test_errors_take_the_kinds_the_failures_route_takes(story: event_log_views.Table) -> None:
    kinds = event_log_views.parse_kinds("job")
    answer = event_log_views.errors(story, kinds)
    assert answer["failures"] == 2
    assert [r["key"] for r in answer["unfinished"]["rows"]] == ["7007:45"]


def test_a_log_with_no_failure_says_so() -> None:
    answer = event_log_views.errors(
        _table(_line(1, "end", "request", "GET /", span=1, dur_ms=2.0, outcome="ok")), ()
    )
    assert (answer["failures"], answer["causes"], answer["unfinished"]["total"]) == (0, [], 0)
    assert answer["connectivity"] == []


def test_expected_git_rev_parse_verify_exit_1_is_classified_under_not_failures() -> None:
    """Routine ``git rev-parse --verify --quiet`` exit-1 existence checks move to
    ``not_failures`` while exit 128, non-empty stderr, timeouts, and other subcommands
    stay counted as real failures."""

    from metabrowser.event_log_route import FailureTally, is_expected_git_ref_check

    expected_quiet = {
        "v": 1,
        "ts": _stamp(1),
        "event": "end",
        "kind": "subprocess",
        "name": "git rev-parse",
        "span": 1,
        "dur_ms": 4.2,
        "outcome": "failed",
        "pid": 1,
        "attrs": {
            "args": ["rev-parse", "--verify", "--quiet", "--end-of-options", "HEAD"],
            "exit": 1,
            "stderr_tail": "",
        },
    }
    expected_no_stderr_key = {
        **expected_quiet,
        "span": 2,
        "attrs": {
            "args": ["rev-parse", "--verify", "--quiet", "refs/heads/missing^{commit}"],
            "exit": 1,
        },
    }
    # Negative cases that MUST remain real failures:
    exit_128 = {
        **expected_quiet,
        "span": 3,
        "attrs": {
            "args": ["rev-parse", "--verify", "--quiet", "HEAD"],
            "exit": 128,
            "stderr_tail": "fatal: not a git repository",
        },
    }
    exit_1_with_stderr = {
        **expected_quiet,
        "span": 4,
        "attrs": {
            "args": ["rev-parse", "--verify", "--quiet", "HEAD"],
            "exit": 1,
            "stderr_tail": "error: corrupt loose ref",
        },
    }
    missing_verify_flag = {
        **expected_quiet,
        "span": 5,
        "attrs": {
            "args": ["rev-parse", "--show-toplevel"],
            "exit": 1,
            "stderr_tail": "",
        },
    }
    verify_after_end_of_options = {
        **expected_quiet,
        "span": 6,
        "attrs": {
            "args": ["rev-parse", "--end-of-options", "--verify"],
            "exit": 1,
            "stderr_tail": "",
        },
    }
    timed_out = {
        **expected_quiet,
        "span": 7,
        "outcome": "timeout",
        "attrs": {
            "args": ["rev-parse", "--verify", "--quiet", "HEAD"],
            "exit": 1,
        },
    }
    other_subcommand = {
        **expected_quiet,
        "span": 8,
        "name": "git diff",
        "attrs": {
            "args": ["diff", "--verify"],
            "exit": 1,
            "stderr_tail": "",
        },
    }

    assert is_expected_git_ref_check(expected_quiet) is True
    assert is_expected_git_ref_check(expected_no_stderr_key) is True
    for real_failure in (
        exit_128,
        exit_1_with_stderr,
        missing_verify_flag,
        verify_after_end_of_options,
        timed_out,
        other_subcommand,
    ):
        assert is_expected_git_ref_check(real_failure) is False

    all_records = [
        expected_quiet,
        expected_no_stderr_key,
        exit_128,
        exit_1_with_stderr,
        missing_verify_flag,
        verify_after_end_of_options,
        timed_out,
        other_subcommand,
    ]
    tally = FailureTally(link=None)
    for rec in all_records:
        tally.add(rec, file=None)
    assert tally.total == 6
    assert tally.not_failures == {"expected_ref_check": 2}

    table = _table(*[json.dumps(rec) for rec in all_records])
    answer = event_log_views.errors(table, ())
    assert answer["failures"] == 6
    assert answer["not_failures"] == {"expected_ref_check": 2}

    # Kind filtering keeps expected_ref_check scoped to subprocess.
    job_only = event_log_views.errors(table, ("job",))
    assert job_only["failures"] == 0
    assert job_only["not_failures"] == {}


def test_errors_view_surfaces_correlated_probes_and_connectivity_transitions() -> None:
    """Both reachable and failed probe spans plus connectivity.transition marks appear
    newest-first in ``errors()["connectivity"]`` with Timeline focus keys."""

    table = _table(
        _line(
            1,
            "end",
            "probe",
            "probe api.github.com:443",
            span=10,
            dur_ms=2012.5,
            outcome="failed",
            attrs={
                "target": "api.github.com:443",
                "verdict": "connect_timeout",
                "dns_ms": 5.2,
                "addresses": [{"address": "20.172.24.160", "result": "timeout", "ms": 2001.4}],
                "control": {"target": "captive.apple.com:80", "verdict": "reachable"},
                "cause": "connect_timeout",
                "message": "GitHub could not be reached",
            },
        ),
        _line(
            2,
            "mark",
            "connectivity",
            "connectivity.transition",
            attrs={
                "event": "state_changed",
                "state": "offline",
                "host": "api.github.com",
                "cause": "connect_timeout",
                "recovery_epoch": 0,
                "probe_reachable": False,
                "probe_verdict": "connect_timeout",
                "probe_latency_ms": 2001.4,
                "detail": "TLS handshake timeout",
            },
        ),
        _line(
            15,
            "end",
            "probe",
            "probe api.github.com:443",
            span=11,
            dur_ms=24.1,
            outcome="ok",
            attrs={
                "target": "api.github.com:443",
                "verdict": "reachable",
                "dns_ms": 4.1,
                "connect_ms": 18.3,
                "addresses": [{"address": "140.82.114.5", "result": "connected", "ms": 18.3}],
            },
        ),
        _line(
            16,
            "mark",
            "connectivity",
            "connectivity.transition",
            attrs={
                "event": "recovered",
                "state": "online",
                "host": "api.github.com",
                "recovery_epoch": 1,
                "probe_reachable": True,
                "probe_verdict": "reachable",
                "probe_latency_ms": 18.3,
            },
        ),
    )

    answer = event_log_views.errors(table, ())
    conn = answer["connectivity"]
    assert [(e["kind"], e["key"]) for e in conn] == [
        ("connectivity", "1@4"),
        ("probe", "1:11"),
        ("connectivity", "1@2"),
        ("probe", "1:10"),
    ]
    assert conn[0]["event"] == "recovered"
    assert conn[0]["state"] == "online"
    assert conn[0]["probe_reachable"] is True
    assert conn[0]["probe_latency_ms"] == 18.3
    assert conn[1]["reachable"] is True
    assert conn[1]["verdict"] == "reachable"
    assert conn[1]["latency_ms"] == 18.3
    assert conn[2]["state"] == "offline"
    assert conn[2]["detail"] == "TLS handshake timeout"
    assert conn[3]["reachable"] is False
    assert conn[3]["verdict"] == "connect_timeout"
    assert conn[3]["control"] == {"target": "captive.apple.com:80", "verdict": "reachable"}

    # Kind filtering narrows the connectivity list cleanly.
    probes_only = event_log_views.errors(table, ("probe",))
    assert [e["kind"] for e in probes_only["connectivity"]] == ["probe", "probe"]
    marks_only = event_log_views.errors(table, ("connectivity",))
    assert [e["kind"] for e in marks_only["connectivity"]] == ["connectivity", "connectivity"]

    # Truncation bound keeps the newest CONNECTIVITY_EVENTS_SHOWN (20) entries newest-first.
    many_lines = [
        _line(
            idx + 1,
            "mark" if idx % 2 == 0 else "end",
            "connectivity" if idx % 2 == 0 else "probe",
            "connectivity.transition" if idx % 2 == 0 else "probe api.github.com:443",
            **(
                {"attrs": {"event": "state_changed", "state": "degraded", "host": "api.github.com"}}
                if idx % 2 == 0
                else {
                    "span": idx + 100,
                    "dur_ms": 15.0,
                    "outcome": "ok",
                    "attrs": {
                        "target": "api.github.com:443",
                        "verdict": "reachable",
                        "connect_ms": 15.0,
                    },
                }
            ),
        )
        for idx in range(event_log_views.CONNECTIVITY_EVENTS_SHOWN + 5)
    ]
    bounded = event_log_views.errors(_table(*many_lines), ())["connectivity"]
    assert len(bounded) == event_log_views.CONNECTIVITY_EVENTS_SHOWN
    # Entries are ordered newest-first (strictly descending start_ms).
    start_offsets = [entry["start_ms"] for entry in bounded]
    assert start_offsets == sorted(start_offsets, reverse=True)
    assert start_offsets[0] > start_offsets[-1]


# ── Bounds ──────────────────────────────────────────────────────────────────────────


def test_a_view_reads_a_segment_as_the_log_writes_one() -> None:
    assert event_log_views.MAX_VIEW_BYTES == event_log.MAX_FILE_BYTES + event_log.MAX_LINE_BYTES


def test_the_table_cache_is_keyed_on_what_the_content_is() -> None:
    table = _table(_line(1, "mark", "lifecycle", "server.start"))
    event_log_views.remember("events.jsonl", "fingerprint-1", table)
    assert event_log_views.remembered("events.jsonl", "fingerprint-1") is table
    assert event_log_views.remembered("events.jsonl", "fingerprint-2") is None
    assert event_log_views.remembered("other.jsonl", "fingerprint-1") is None


def test_the_views_vocabulary_is_the_writers(story: event_log_views.Table) -> None:
    log = event_log_views.log_summary(story)
    assert log["kinds"] == list(event_log.KINDS)
    assert log["outcomes"] == list(event_log_views.VIEW_OUTCOMES)
    assert "never_completed" in log["outcomes"]
    assert "in_progress" in log["outcomes"]
    assert log["traffic"] == list(event_log.TRAFFIC_CATEGORIES)


def test_in_progress_and_never_completed_filters_are_strictly_disjoint() -> None:
    """A1: ``outcome=in_progress`` matches genuinely unfinished spans and open browser
    reports (``outcome=None``) and excludes terminal ``never_completed`` failures and
    instantaneous marks; ``outcome=never_completed`` does the exact inverse."""

    table = _table(
        _line(1, "mark", "lifecycle", "server.start"),
        _line(2, "start", "job", "active.sync", span=2, attrs={"network": True}),
        _line(3, "open", "job", "active.sync", span=2, dur_ms=4200.0, attrs={"network": True}),
        _line(
            4,
            "open",
            "browser",
            "wait githubPull:refresh",
            client="abcd1234",
            dur_ms=11000.0,
            attrs={"path": "/pull/1"},
        ),
        _line(
            5,
            "end",
            "browser",
            "fetch /api/plugin/github/pulls",
            client="abcd1234-1",
            dur_ms=5200.0,
            outcome="never_completed",
            attrs={"path": "/pull/1"},
        ),
        _line(6, "end", "request", "GET /api/tree", span=6, dur_ms=12.0, outcome="ok"),
    )

    in_prog_q = event_log_views.parse_filter({"outcome": "in_progress"})
    never_q = event_log_views.parse_filter({"outcome": "never_completed"})

    in_prog_timeline = event_log_views.timeline(table, in_prog_q, parent=None, offset=0, limit=20)[
        "rows"
    ]
    assert {(r["name"], r["outcome"], r["state"]) for r in in_prog_timeline} == {
        ("active.sync", None, "unfinished"),
        ("wait githubPull:refresh", None, "report"),
    }
    assert all(r["outcome"] != "never_completed" for r in in_prog_timeline)

    never_timeline = event_log_views.timeline(table, never_q, parent=None, offset=0, limit=20)[
        "rows"
    ]
    assert [(r["name"], r["outcome"]) for r in never_timeline] == [
        ("fetch /api/plugin/github/pulls", "never_completed"),
    ]

    # Slowest ranks items with elapsed_ms: unfinished spans qualify; open browser reports
    # have elapsed_ms=None until their end record arrives, so only active.sync appears here.
    in_prog_slowest = event_log_views.slowest(table, in_prog_q, limit=20)["items"]
    assert [r["name"] for r in in_prog_slowest] == ["active.sync"]
    never_slowest = event_log_views.slowest(table, never_q, limit=20)["items"]
    assert [r["name"] for r in never_slowest] == ["fetch /api/plugin/github/pulls"]

    in_prog_kinds = event_log_views.by_kind(table, in_prog_q)["kinds"]
    assert {entry["name"] for g in in_prog_kinds for entry in g["names"]} == {
        "active.sync",
        "wait githubPull:refresh",
    }
    never_kinds = event_log_views.by_kind(table, never_q)["kinds"]
    assert [entry["name"] for g in never_kinds for entry in g["names"]] == [
        "fetch /api/plugin/github/pulls"
    ]


def test_untagged_remote_refresh_jobs_classify_before_child_subprocesses_spawn() -> None:
    """A6: In-flight or early-failed ``RefreshCoordinator`` jobs classify as remote
    (``api`` or ``git_sync``) without waiting for a child subprocess, while local
    background jobs and local ``.observe`` stay ``local``."""

    table = _table(
        _line(
            1, "start", "job", "pull_prefetch._run", span=1, attrs={"key": "p:1", "network": True}
        ),
        _line(
            2,
            "end",
            "job",
            "mirror_refresh.StoreSession._refresh_job",
            span=2,
            dur_ms=4.0,
            outcome="failed",
            attrs={"key": "m:1", "network": False},
        ),
        _line(
            3,
            "start",
            "job",
            "checkout_store.CheckoutStore._acquire_job",
            span=3,
            attrs={"key": "c:1", "network": False},
        ),
        _line(
            4,
            "end",
            "job",
            "mirror_refresh.MirrorSession.observe",
            span=4,
            dur_ms=2.0,
            outcome="ok",
            attrs={"key": "m:1:observe", "network": False},
        ),
        _line(
            5,
            "end",
            "job",
            "git.pulse_prepare",
            span=5,
            dur_ms=8.0,
            outcome="ok",
            attrs={"key": "d"},
        ),
    )

    rows = {r["name"]: r["traffic"] for r in _roots(table)["rows"]}
    assert rows["pull_prefetch._run"] == "api"
    assert rows["mirror_refresh.StoreSession._refresh_job"] == "git_sync"
    assert rows["checkout_store.CheckoutStore._acquire_job"] == "git_sync"
    assert rows["mirror_refresh.MirrorSession.observe"] == "local"
    assert rows["git.pulse_prepare"] == "local"

    api_names = {r["name"] for r in _roots(event_log_views.filter_traffic(table, ("api",)))["rows"]}
    assert api_names == {"pull_prefetch._run"}
    git_names = {
        r["name"] for r in _roots(event_log_views.filter_traffic(table, ("git_sync",)))["rows"]
    }
    assert git_names == {
        "mirror_refresh.StoreSession._refresh_job",
        "checkout_store.CheckoutStore._acquire_job",
    }
    local_names = {
        r["name"] for r in _roots(event_log_views.filter_traffic(table, ("local",)))["rows"]
    }
    assert local_names == {"mirror_refresh.MirrorSession.observe", "git.pulse_prepare"}


def test_rows_emit_semantic_traffic_and_provider_and_jobs_inherit_remote_children(
    story: event_log_views.Table,
) -> None:
    # Request stays local even when wrapping remote work; job wrapping gh api inherits "api".
    roots = _roots(story)["rows"]
    refresh_req = next(r for r in roots if r["key"] == "7007:22")
    assert refresh_req["traffic"] == "local"
    assert "provider" not in refresh_req

    job_rows = event_log_views.timeline(
        story, event_log_views.parse_filter({}), parent="7007:22", offset=0, limit=10
    )["rows"]
    assert job_rows[0]["key"] == "7007:23"
    assert job_rows[0]["traffic"] == "api"

    inner = event_log_views.timeline(
        story, event_log_views.parse_filter({}), parent="7007:23", offset=0, limit=10
    )["rows"]
    assert [(r["name"], r["traffic"], r.get("provider")) for r in inner] == [
        ("gh api", "api", "github"),
        ("probe api.github.com:443", "link", None),
    ]
    assert inner[0]["cli"] == "gh api graphql"
    assert inner[0]["caller"]["job"] == "mirror_refresh.MirrorSession._pull_job"
    assert inner[0]["caller"]["job_label"] == "Refresh pull request #615"
    assert inner[0]["caller"]["request"] == "POST /api/plugin/github/pull-refresh"

    # Remote-only traffic filtering promotes `gh` and `probe` calls directly to top-level
    # rows (eliding wrapper jobs `7007:23` and `7007:39`) while preserving caller context.
    api_table = event_log_views.filter_traffic(story, ("api",))
    api_roots = _roots(api_table)["rows"]
    api_root_keys = {r["key"] for r in api_roots}
    assert {"7007:24", "7007:25", "7007:40", "7007:41"} <= api_root_keys
    assert "7007:23" not in api_root_keys
    assert "7007:39" not in api_root_keys
    assert "7007:22" not in api_root_keys
    rest_row = next(r for r in api_roots if r["key"] == "7007:41")
    assert rest_row["cli"] == "gh api repos/octo/demo/pulls/615/files"
    assert rest_row["summary"] == "Fetch pull request #615 files"
    assert rest_row["caller"]["job"] == "pull_files_refresh.refresh_files"

    with pytest.raises(ViewError) as raised:
        event_log_views.parse_traffic("unknown")
    assert raised.value.code == "invalid_query"


def test_wrapper_job_elision_keeps_queued_and_post_subprocess_failed_jobs() -> None:
    """Remote-only views elide wrapper jobs only when kept CLI children represent their
    active/failed state; pre-spawn queued jobs, between-call active jobs, and post-gh
    Python failures stay visible so nothing is hidden."""

    table = _table(
        # 1. Normal completed job wrapping a gh call -> elided, gh promoted.
        _line(1, "start", "job", "pull_cores._prepare", span=1, attrs={"network": True}),
        _line(
            2,
            "end",
            "subprocess",
            "gh api",
            span=2,
            parent=1,
            dur_ms=50.0,
            outcome="ok",
            attrs={"args": ["api", "user"], "host": "api.github.com"},
        ),
        _line(3, "end", "job", "pull_cores._prepare", span=1, dur_ms=60.0, outcome="ok"),
        # 2. Job that succeeded on gh then failed in Python -> kept so Python crash surfaces.
        _line(4, "start", "job", "activity.refresh_repo_activity", span=3, attrs={"network": True}),
        _line(
            5,
            "end",
            "subprocess",
            "gh api",
            span=4,
            parent=3,
            dur_ms=40.0,
            outcome="ok",
            attrs={"args": ["api", "repos/o/r/activity"], "host": "api.github.com"},
        ),
        _line(
            6,
            "end",
            "job",
            "activity.refresh_repo_activity",
            span=3,
            dur_ms=55.0,
            outcome="failed",
            attrs={"error": "ValueError: malformed payload"},
        ),
        # 3. Unfinished job whose child gh call already ended ok -> kept while between calls.
        _line(7, "start", "job", "repo_metadata.refresh", span=5, attrs={"network": True}),
        _line(
            8,
            "end",
            "subprocess",
            "gh api",
            span=6,
            parent=5,
            dur_ms=20.0,
            outcome="ok",
            attrs={"args": ["api", "user"], "host": "api.github.com"},
        ),
        # 4. Unfinished job whose child gh call is ALSO unfinished -> elided, gh shows running.
        _line(9, "start", "job", "pull_cores._prepare", span=7, attrs={"network": True}),
        _line(
            10,
            "open",
            "subprocess",
            "gh api",
            span=8,
            parent=7,
            dur_ms=2100.0,
            attrs={
                "args": ["api", "graphql", "-f", "owner=o", "-f", "name=r"],
                "host": "api.github.com",
            },
        ),
    )

    net = event_log_views.filter_network(table)
    root_keys = {r["key"] for r in _roots(net)["rows"]}
    assert "1:1" not in root_keys  # completed wrapper elided
    assert "1:2" in root_keys  # promoted gh api user
    assert "1:3" in root_keys  # failed post-gh job kept
    assert "1:5" in root_keys  # unfinished between-calls job kept
    assert "1:7" not in root_keys  # unfinished wrapper with active gh child elided
    assert "1:8" in root_keys  # active gh child promoted to root

    # Searching by CLI endpoint or human summary matches rows (keeping kept parent as context).
    matched_roots = _roots(net, name="repos/o/r/activity")["rows"]
    assert [(r["key"], r["matched"]) for r in matched_roots] == [("1:3", False)]
    matched_children = event_log_views.timeline(
        net,
        event_log_views.parse_filter({"name": "repos/o/r/activity"}),
        parent="1:3",
        offset=0,
        limit=10,
    )["rows"]
    assert [(r["key"], r["matched"]) for r in matched_children] == [("1:4", True)]
    # And searching a promoted root CLI row matches it directly at root.
    matched_promoted = _roots(net, name="Verify GitHub account")["rows"]
    assert any(r["key"] == "1:2" and r["matched"] is True for r in matched_promoted)


def test_redacted_git_urls_render_cleanly_through_views_and_live_route(tmp_path: Path) -> None:
    """A1: end-to-end regression feeding `_loggable()` output for `ssh://` and credentialed
    `https://` remotes plus malformed bracketed URLs through `timeline()` and `read_live_view()`."""

    from metabrowser import event_log_route
    from metabrowser.git.process import _loggable  # pyright: ignore[reportPrivateUsage]

    ssh_args = _loggable(["fetch", "ssh://git@github.com/octo/demo.git"], None)["args"]
    https_args = _loggable(
        ["fetch", "https://user:ghp_" + ("a" * 36) + "@github.com/octo/demo.git"], None
    )["args"]
    bad_args = _loggable(["ls-remote", "https://[broken"], None)["args"]
    raw = "\n".join(
        [
            _line(
                1,
                "end",
                "subprocess",
                "git fetch",
                span=1,
                dur_ms=10.0,
                outcome="ok",
                attrs={"args": ssh_args},
            ),
            _line(
                2,
                "end",
                "subprocess",
                "git fetch",
                span=2,
                dur_ms=12.0,
                outcome="ok",
                attrs={"args": https_args},
            ),
            _line(
                3,
                "end",
                "subprocess",
                "git ls-remote",
                span=3,
                dur_ms=8.0,
                outcome="ok",
                attrs={"args": bad_args},
            ),
        ]
    ).encode()

    table = event_log_views.filter_network(event_log_views.build_table(raw))
    rows = _roots(table)["rows"]
    assert [r["summary"] for r in rows] == [
        "Fetch refs from github.com/octo/demo",
        "Fetch refs from github.com/octo/demo",
        "List remote refs on https://[broken",
    ]

    state = tmp_path / "state"
    events_dir = state / event_log.EVENTS_DIRECTORY
    events_dir.mkdir(parents=True)
    state.chmod(0o700)
    events_dir.chmod(0o700)
    seg = "events-20261119T220000Z-p9-000.jsonl"
    seg_path = events_dir / seg
    seg_path.write_bytes(raw)
    seg_path.chmod(0o600)
    status, answer = event_log_route.read_live_view(
        "timeline", {"file": seg, "filter": "network"}, state=state, directory=events_dir
    )
    assert status == 200
    assert len(answer["rows"]) == 3


def test_filter_traffic_only_elides_wrapper_when_kept_category_accounts_for_state() -> None:
    """A5: under `traffic=api`, a failed or unfinished `api` job whose failed/running child is
    `git_sync` must NOT be elided, because the `git_sync` child is filtered out."""

    table = _table(
        # Failed api job with ok gh api + failed git fetch -> kept under traffic=api!
        _line(
            1,
            "start",
            "job",
            "mirror_refresh.MirrorSession._pull_job",
            span=1,
            attrs={"network": True},
        ),
        _line(
            2,
            "end",
            "subprocess",
            "gh api",
            span=2,
            parent=1,
            dur_ms=40.0,
            outcome="ok",
            attrs={"args": ["api", "repos/o/r"], "host": "api.github.com"},
        ),
        _line(
            3,
            "end",
            "subprocess",
            "git fetch",
            span=3,
            parent=1,
            dur_ms=80.0,
            outcome="failed",
            attrs={"args": ["fetch", "origin"], "cause": "connect_timeout"},
        ),
        _line(
            4,
            "end",
            "job",
            "mirror_refresh.MirrorSession._pull_job",
            span=1,
            dur_ms=130.0,
            outcome="failed",
            attrs={"network": True, "cause": "connect_timeout"},
        ),
        # Unfinished api job with ok gh api + running git fetch -> kept under traffic=api!
        _line(
            5,
            "start",
            "job",
            "mirror_refresh.MirrorSession._pull_job",
            span=10,
            attrs={"network": True},
        ),
        _line(
            6,
            "end",
            "subprocess",
            "gh api",
            span=11,
            parent=10,
            dur_ms=25.0,
            outcome="ok",
            attrs={"args": ["api", "user"], "host": "api.github.com"},
        ),
        _line(
            7,
            "open",
            "subprocess",
            "git fetch",
            span=12,
            parent=10,
            dur_ms=900.0,
            attrs={"args": ["fetch", "origin"]},
        ),
    )

    api_only = event_log_views.filter_traffic(table, ("api",))
    api_roots = {r["key"]: r["outcome"] for r in _roots(api_only)["rows"]}
    assert "1:1" in api_roots and api_roots["1:1"] == "failed"
    assert "1:10" in api_roots and api_roots["1:10"] is None

    # When BOTH api and git_sync are selected, both wrappers ARE represented and elided.
    both = event_log_views.filter_traffic(table, ("api", "git_sync"))
    both_roots = {r["key"] for r in _roots(both)["rows"]}
    assert "1:1" not in both_roots and "1:3" in both_roots
    assert "1:10" not in both_roots and "1:12" in both_roots


def test_derive_table_reparents_children_when_intermediate_wrapper_job_is_elided() -> None:
    """A6: eliding an intermediate ok wrapper job inside a kept outer failed job reparents
    kept descendants under the outer job instead of detaching them to root."""

    table = _table(
        _line(1, "start", "job", "outer.refresh", span=1, attrs={"network": True}),
        _line(2, "start", "job", "pull_cores._prepare", span=2, parent=1, attrs={"network": True}),
        _line(
            3,
            "end",
            "subprocess",
            "gh api",
            span=3,
            parent=2,
            dur_ms=45.0,
            outcome="ok",
            attrs={"args": ["api", "user"], "host": "api.github.com"},
        ),
        _line(4, "end", "job", "pull_cores._prepare", span=2, dur_ms=50.0, outcome="ok"),
        _line(
            5,
            "end",
            "job",
            "outer.refresh",
            span=1,
            dur_ms=90.0,
            outcome="failed",
            attrs={"error": "RuntimeError: boom after child"},
        ),
    )

    net = event_log_views.filter_network(table)
    roots = _roots(net)["rows"]
    assert [(r["key"], r["children"], r["outcome"]) for r in roots] == [("1:1", 1, "failed")]
    children = event_log_views.timeline(
        net, event_log_views.parse_filter({}), parent="1:1", offset=0, limit=10
    )["rows"]
    assert [(r["key"], r["parent"], r["cli"]) for r in children] == [("1:3", "1:1", "gh api user")]


def test_graphql_batch_rows_avoid_triple_payload_amplification() -> None:
    """A7: 40 batched 33 KiB GraphQL spans serialize single-source (~1.0x instead of 3.0x)."""

    from metabrowser.builtin_plugins.github import gh as gh_module
    from metabrowser.builtin_plugins.github import pull_cores

    batch_args = gh_module.loggable_args(
        [
            "api",
            "graphql",
            "--hostname",
            "github.com",
            "--method",
            "POST",
            "--include",
            "-f",
            f"query={pull_cores._batch_query(25)}",  # pyright: ignore[reportPrivateUsage]
            "-f",
            "owner=octo",
            "-f",
            "name=demo",
            *[item for i in range(25) for item in ("-F", f"p{i}={100 + i}")],
        ]
    )
    raw_lines = [
        _line(
            i + 1,
            "end",
            "subprocess",
            "gh api",
            span=i + 1,
            dur_ms=40.0,
            outcome="ok",
            attrs={"args": batch_args, "host": "api.github.com", "http_status": 200},
        )
        for i in range(40)
    ]
    raw_bytes = "\n".join(raw_lines).encode()
    table = event_log_views.build_table(raw_bytes)
    answer = event_log_views.timeline(
        table, event_log_views.parse_filter({}), parent=None, offset=0, limit=40
    )
    payload_bytes = len(json.dumps(answer).encode())
    assert payload_bytes < int(len(raw_bytes) * 1.15), (
        f"payload amplification too high: {payload_bytes} B vs {len(raw_bytes)} B raw"
    )
    first_row = answer["rows"][0]
    assert "command" not in first_row
    assert "query" not in (first_row.get("params") or {})
    assert first_row["attrs"]["args"] == batch_args


def test_tool_tag_serialization_traffic_tool_and_filter_tool_promotion() -> None:
    table = _table(
        _line(1, "start", "job", "code_analysis.report", span=1),
        _line(
            2,
            "end",
            "subprocess",
            "fdu",
            span=2,
            parent=1,
            dur_ms=42.0,
            outcome="ok",
            attrs={"tool": "fdu", "traffic": "tool", "args": ["--view=summary", "<root>"]},
        ),
        _line(3, "end", "job", "code_analysis.report", span=1, dur_ms=50.0, outcome="ok"),
        # Job that ran fdu successfully then crashed in Python -> must NOT be elided.
        _line(4, "start", "job", "code_analysis.post_fail", span=3),
        _line(
            5,
            "end",
            "subprocess",
            "fdu",
            span=4,
            parent=3,
            dur_ms=30.0,
            outcome="ok",
            attrs={"tool": "fdu", "traffic": "tool", "args": ["--extract=graph"]},
        ),
        _line(
            6,
            "end",
            "job",
            "code_analysis.post_fail",
            span=3,
            dur_ms=40.0,
            outcome="failed",
            attrs={"error": "ValueError: bad schema"},
        ),
        # Legacy gh subprocess without attrs.tool + connectivity probe.
        _line(
            7,
            "end",
            "subprocess",
            "gh api",
            span=5,
            dur_ms=25.0,
            outcome="ok",
            attrs={"args": ["api", "user"]},
        ),
        _line(8, "end", "probe", "probe api.github.com:443", span=6, dur_ms=10.0, outcome="ok"),
    )

    # traffic=tool promotes completed fdu, keeps post-tool failed wrapper job, and excludes link/gh.
    tool_table = event_log_views.filter_traffic(table, ("tool",))
    tool_roots = _roots(tool_table)["rows"]
    assert [(r["key"], r["name"], r.get("tool")) for r in tool_roots] == [
        ("1:2", "fdu", "fdu"),
        ("1:3", "code_analysis.post_fail", None),
    ]
    assert tool_roots[0]["caller"]["job"] == "code_analysis.report"

    # filter_tool promotes matching tool spans without auto-including link probes.
    fdu_only = event_log_views.filter_tool(table, ("fdu",))
    fdu_roots = _roots(fdu_only, tool="fdu")["rows"]
    assert [(r["key"], r["matched"]) for r in fdu_roots] == [("1:2", True), ("1:3", False)]
    fdu_answer = _roots(fdu_only, tool="fdu")
    assert fdu_answer["query"]["tool"] == ["fdu"]
    assert "tool" not in _roots(table)["query"]

    # Legacy gh row carries "tool": "gh" and matches ?tool=gh.
    gh_only = event_log_views.filter_tool(table, ("gh",))
    gh_rows = _roots(gh_only, tool="gh")["rows"]
    assert [(r["name"], r["tool"]) for r in gh_rows] == [("gh api", "gh")]
