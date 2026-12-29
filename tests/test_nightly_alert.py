"""Tests for ``devtools/nightly_alert.py``."""

from __future__ import annotations

import json

import pytest

from devtools.nightly_alert import ISSUE_TITLE, failed_jobs, format_alert_body, notify_failure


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


def test_notify_creates_issue_when_none_open() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps([])
        return "https://github.com/jlevy/metabrowser/issues/42\n"

    rc = notify_failure(
        _env({"chrome": {"result": "failure"}, "serial": {"result": "success"}}), ask=ask
    )
    assert rc == 0
    assert calls[1][:4] == ("issue", "create", "--repo", "jlevy/metabrowser")
    assert ISSUE_TITLE in calls[1]
    assert "chrome" in calls[1][-1]


def test_notify_comments_on_existing_open_issue() -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": 77, "title": ISSUE_TITLE}])
        return ""

    rc = notify_failure(_env({"time-limits": {"result": "failure"}}), ask=ask)
    assert rc == 0
    assert calls[1][:5] == ("issue", "comment", "77", "--repo", "jlevy/metabrowser")
    assert "time-limits" in calls[1][-1]


def test_notify_skips_when_all_jobs_passed_and_fails_on_bad_input(
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[tuple[str, ...]] = []

    def ask(*args: str) -> str:
        calls.append(args)
        return "[]"

    assert notify_failure(_env({"serial": {"result": "success"}}), ask=ask) == 0
    assert calls == []

    bad = _env({})
    bad["RESULTS"] = "{not-json"
    assert notify_failure(bad, ask=ask) == 1
    assert "invalid RESULTS JSON" in capsys.readouterr().err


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
