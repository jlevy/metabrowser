"""Tests for ``devtools/nightly_alert.py``."""

from __future__ import annotations

import json

import pytest

from devtools.nightly_alert import (
    ISSUE_TITLE,
    failed_jobs,
    format_alert_body,
    format_recovery_body,
    reconcile_alert,
)


def _env(results: dict[str, dict[str, str]]) -> dict[str, str]:
    return {
        "GH_REPO": "jlevy/metabrowser",
        "RUN_ID": "999001",
        "RUN_URL": "https://github.com/jlevy/metabrowser/actions/runs/999001",
        "COMMIT_SHA": "abcdef1234567890" + "0" * 24,
        "RESULTS": json.dumps(results),
    }


def test_failed_jobs_ignores_success_and_skipped() -> None:
    found = failed_jobs(
        json.dumps(
            {
                "serial": {"result": "success"},
                "chrome": {"result": "failure"},
                "macos-tier": {"result": "cancelled"},
                "live-github": {"result": "skipped"},
            }
        )
    )
    assert found == [("chrome", "failure"), ("macos-tier", "cancelled")]


def test_reconcile_creates_issue_when_none_open() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps([])
        return "https://github.com/jlevy/metabrowser/issues/42\n"

    rc = reconcile_alert(
        _env({"chrome": {"result": "failure"}, "serial": {"result": "success"}}), ask=ask
    )
    assert rc == 0
    assert len(calls) == 2
    assert calls[1][:4] == ("issue", "create", "--repo", "jlevy/metabrowser")
    assert ISSUE_TITLE in calls[1]
    assert "chrome" in calls[1][-1]


def test_reconcile_comments_on_existing_open_issue_on_failure() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps(
                [
                    {"number": 76, "title": "Unrelated [Nightly] CI failure follow-up"},
                    {"number": 77, "title": ISSUE_TITLE},
                ]
            )
        return ""

    rc = reconcile_alert(_env({"time-limits": {"result": "failure"}}), ask=ask)
    assert rc == 0
    assert len(calls) == 2
    assert calls[1][:5] == ("issue", "comment", "77", "--repo", "jlevy/metabrowser")
    assert "time-limits" in calls[1][-1]


def test_reconcile_comments_and_closes_open_issue_on_green_recovery() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps(
                [
                    {"number": 1100, "title": "Other issue"},
                    {"number": 1187, "title": ISSUE_TITLE},
                ]
            )
        return ""

    rc = reconcile_alert(
        _env({"serial": {"result": "success"}, "time-limits": {"result": "success"}}),
        ask=ask,
    )
    assert rc == 0
    assert len(calls) == 3
    assert calls[0][:4] == ("issue", "list", "--repo", "jlevy/metabrowser")
    assert calls[1][:5] == ("issue", "comment", "1187", "--repo", "jlevy/metabrowser")
    assert "[999001](https://github.com/jlevy/metabrowser/actions/runs/999001)" in calls[1][-1]
    assert "`abcdef1`" in calls[1][-1]
    assert calls[2] == (
        "issue",
        "close",
        "1187",
        "--repo",
        "jlevy/metabrowser",
        "--reason",
        "completed",
    )


def test_reconcile_noops_on_green_run_when_no_open_issue_exists() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": 1200, "title": "Some other issue"}])
        raise AssertionError(f"unexpected gh call: {args}")

    rc = reconcile_alert(_env({"serial": {"result": "success"}}), ask=ask)
    assert rc == 0
    assert len(calls) == 1
    assert calls[0][:4] == ("issue", "list", "--repo", "jlevy/metabrowser")


def test_reconcile_leaves_issues_alone_when_all_upstream_jobs_skipped() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        return "[]"

    rc = reconcile_alert(_env({"serial": {"result": "skipped"}}), ask=ask)
    assert rc == 0
    assert calls == []


def test_reconcile_rejects_bad_or_empty_results_and_missing_env(
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        return "[]"

    bad = _env({})
    bad["RESULTS"] = "{not-json"
    assert reconcile_alert(bad, ask=ask) == 1
    assert "invalid RESULTS JSON" in capsys.readouterr().err

    assert reconcile_alert(_env({}), ask=ask) == 1
    assert "invalid RESULTS JSON" in capsys.readouterr().err

    missing = _env({"serial": {"result": "success"}})
    del missing["RUN_URL"]
    assert reconcile_alert(missing, ask=ask) == 1
    assert "missing environment variable" in capsys.readouterr().err
    assert calls == []


def test_reconcile_returns_error_when_gh_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def ask(*_args: str) -> str:
        raise RuntimeError("gh failed")

    rc = reconcile_alert(_env({"serial": {"result": "success"}}), ask=ask)
    assert rc == 1
    assert "failed to reconcile issue" in capsys.readouterr().err


def test_format_alert_body_includes_run_link_and_table() -> None:
    body = format_alert_body(
        run_id="123",
        run_url="https://example.invalid/runs/123",
        commit_sha="1234567890" + "a" * 30,
        failures=[("macos-tier", "failure")],
    )
    assert "[123](https://example.invalid/runs/123)" in body
    assert "`1234567`" in body
    assert "| `macos-tier` | `failure` |" in body


def test_format_recovery_body_includes_run_link_and_short_sha() -> None:
    body = format_recovery_body(
        run_id="456",
        run_url="https://example.invalid/runs/456",
        commit_sha="fedcba9876" + "0" * 30,
    )
    assert "[456](https://example.invalid/runs/456)" in body
    assert "`fedcba9`" in body

    unknown = format_recovery_body(
        run_id="456",
        run_url="https://example.invalid/runs/456",
        commit_sha="",
    )
    assert "`unknown`" in unknown
