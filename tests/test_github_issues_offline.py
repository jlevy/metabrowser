"""The Issues routes start nothing while GitHub is known not to be reached.

In manual offline mode (Work offline) no ask starts a job, a reader's own included, so a
view that goes on asking leaves no attempt behind that failed. While the connectivity
coordinator holds ``api.github.com`` offline, an automatic ask waits for its next probe and
a reader's own goes through. Each test asks the same again once GitHub can be reached, so a
refusal is offline's and no other rule's.
"""

from __future__ import annotations

import os
import time
from collections.abc import Generator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Final

import pytest
from starlette.testclient import TestClient

from metabrowser import network_cause
from metabrowser.builtin_plugins.github import issue_timeline, issues, pull_list
from metabrowser.connectivity import connectivity_coordinator
from metabrowser.server import app
from tests.fault_injector import DualClock, FaultInjector, fault_injection
from tests.github_pull_fixture import (
    FETCHED_AT,
    Origin,
    clone_checkout,
    default_issue_items,
    issue_catalog_entries,
    issue_record_entries,
    repo_metadata_entries,
)
from tests.required_tools import needs_git
from tests.test_github_issue_list import (  # pyright: ignore[reportPrivateUsage]
    _gh,
    _serving,
)

pytestmark = [
    needs_git,
    pytest.mark.skipif(os.name != "posix", reason="owner-only cache and fake gh require POSIX"),
]

_JSON: Final = {"origin": "http://testserver"}
_ISSUE: Final = 101


@dataclass(frozen=True)
class Stand:
    """A server of a checkout whose GitHub answers through the fake ``gh``."""

    client: TestClient
    github: FaultInjector
    clock: DualClock

    def ask(self, route: str, **body: object) -> str:
        """What the ask is answered with: whether it started a job."""
        answer = self.client.post(f"/api/plugin/github/{route}", json=body, headers=_JSON)
        assert answer.status_code in (200, 202), answer.text
        return answer.json()["refresh"]

    def work_offline(self, on: bool) -> None:
        body = {"manual_offline": on}
        answer = self.client.post("/api/source/connectivity", json=body, headers=_JSON)
        assert answer.json()["manual_offline"] is on, answer.text

    def says(self) -> dict[str, tuple[str, Any]]:
        """What the server has of the list and of the issue, and of its last try at each."""
        deadline = time.monotonic() + 15
        found: dict[str, tuple[str, Any]] = {}
        for name, route in (("list", "issues?state=all"), ("issue", f"issue?number={_ISSUE}")):
            while (body := self.client.get(f"/api/plugin/github/{route}").json())["refreshing"]:
                assert time.monotonic() < deadline, f"the job for {name} did not end"
                time.sleep(0.02)
            found[name] = (body["state"], body["last_refresh"])
        return found

    def prefetch(self, *numbers: int) -> tuple[list[tuple[int, str]], int]:
        """What came of fetching *numbers* ahead of their reader, and the hour's count."""
        route = "/api/plugin/github/issues-prefetch"
        answer = self.client.post(route, json={"records": numbers}, headers=_JSON).json()
        assert answer["prefetch"] == "started", answer
        known, deadline = len(answer["lane"]["recent"]), time.monotonic() + 15
        # Between taking an issue and starting its job the lane reads as idle.
        while (lane := self.client.get(route).json())["state"] == "running" or len(
            lane["recent"]
        ) == known:
            assert time.monotonic() < deadline, "the prefetch did not end"
            time.sleep(0.02)
        came = [(each["number"], each["outcome"]) for each in lane["recent"][known:]]
        return came, lane["caps"]["records_used_hour"]


@pytest.fixture
def stand(pull_origin: Origin, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Stand]:
    clock = DualClock(start_wall=FETCHED_AT)
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "home"))
    for module in (pull_list, issues):
        monkeypatch.setattr(module, "utc_now", clock.now)
    answers = {
        **issue_catalog_entries(default_issue_items()),
        **issue_record_entries(),
        **repo_metadata_entries(pull_origin),
    }
    _gh(tmp_path, monkeypatch, answers)
    checkout = clone_checkout(pull_origin, tmp_path / "checkout")
    with fault_injection(monkeypatch) as github, _serving(checkout) as client:
        yield Stand(client, github, clock)


def test_work_offline_nothing_unsaved_is_fetched_or_said_to_have_failed(stand: Stand) -> None:
    stand.work_offline(True)
    nothing_tried = {"list": ("absent", None), "issue": ("absent", None)}
    assert stand.says() == nothing_tried
    for retry in (False, True):
        assert stand.ask("issues-refresh", retry=retry) == "not_due"
        assert stand.ask("issue-refresh", number=_ISSUE, retry=retry) == "not_due"
    assert stand.ask("issues-refresh", reconnect=True) == "not_due"
    assert stand.says() == nothing_tried
    stand.github.assert_zero_spawns("gh")

    stand.work_offline(False)
    assert stand.ask("issues-refresh") == "started"
    assert stand.ask("issue-refresh", number=_ISSUE, retry=True) == "started"
    assert {name: state for name, (state, _) in stand.says().items()} == {
        "list": "current",
        "issue": "current",
    }


def test_work_offline_what_is_saved_keeps_its_last_refresh(stand: Stand) -> None:
    assert stand.ask("issues-refresh") == "started"
    assert stand.ask("issue-refresh", number=_ISSUE, retry=True) == "started"
    stand.says()
    stand.clock.advance(timedelta(days=2).total_seconds())
    stale = stand.says()
    assert {state for state, _ in stale.values()} == {"stale"}

    stand.work_offline(True)
    for retry in (False, True):
        assert stand.ask("issues-refresh", retry=retry) == "not_due"
        assert stand.ask("issue-refresh", number=_ISSUE, retry=retry) == "not_due"
    assert stand.says() == stale

    stand.work_offline(False)
    # Ask the issue before the list: a completed list refresh vouches for an unchanged
    # catalog row as current, which makes an automatic issue refresh return not_due.
    assert stand.ask("issue-refresh", number=_ISSUE) == "started"
    assert stand.ask("issues-refresh") == "started"
    assert {name: state for name, (state, _) in stand.says().items()} == {
        "list": "current",
        "issue": "current",
    }


def test_work_offline_no_visible_issue_is_fetched_ahead(stand: Stand) -> None:
    stand.work_offline(True)
    assert stand.prefetch(_ISSUE, 102) == ([(_ISSUE, "deferred:offline")], 0)
    assert stand.says()["issue"] == ("absent", None)

    stand.work_offline(False)
    assert stand.prefetch(_ISSUE) == ([(_ISSUE, "refreshed:started")], 1)
    assert stand.says()["issue"][1]["outcome"] == "succeeded"


def test_an_outage_holds_automatic_asks_and_not_the_readers(stand: Stand) -> None:
    coordinator = connectivity_coordinator(app)
    assert coordinator is not None
    coordinator.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    coordinator.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    assert stand.ask("issues-refresh") == "not_due"
    assert stand.ask("issue-refresh", number=_ISSUE, retry=False) == "not_due"
    stand.github.assert_zero_spawns("gh")
    assert stand.ask("issues-refresh", retry=True) == "started"
    assert stand.ask("issue-refresh", number=_ISSUE, retry=True) == "started"
    stand.says()


def test_work_offline_defers_issue_timeline_without_spawning_gh(stand: Stand) -> None:
    assert stand.ask("issue-refresh", number=_ISSUE, retry=True) == "started"
    stand.says()
    rev = stand.client.get(f"/api/plugin/github/issue?number={_ISSUE}").json()["record_revision"]
    assert isinstance(rev, str) and len(rev) == 64
    stand.github.take_calls("gh")

    def ask_timeline() -> dict[str, Any]:
        res = stand.client.post(
            "/api/plugin/github/issue-timeline",
            json={"number": _ISSUE, "record_revision": rev},
            headers=_JSON,
        )
        assert res.status_code == 200, res.text
        return res.json()

    stand.work_offline(True)
    offline_body = ask_timeline()
    assert offline_body["state"] == "unavailable"
    assert offline_body["retryable"] is True
    assert offline_body["retry_after_s"] == issue_timeline.HELD_RETRY_S
    stand.github.assert_zero_spawns("gh")

    stand.work_offline(False)
    live_body = ask_timeline()
    assert live_body["state"] == "complete"
    assert live_body["events"]


def test_outage_defers_issue_timeline_without_spawning_gh(stand: Stand) -> None:
    assert stand.ask("issue-refresh", number=_ISSUE, retry=True) == "started"
    stand.says()
    rev = stand.client.get(f"/api/plugin/github/issue?number={_ISSUE}").json()["record_revision"]
    assert isinstance(rev, str) and len(rev) == 64
    stand.github.take_calls("gh")

    def ask_timeline() -> dict[str, Any]:
        res = stand.client.post(
            "/api/plugin/github/issue-timeline",
            json={"number": _ISSUE, "record_revision": rev},
            headers=_JSON,
        )
        assert res.status_code == 200, res.text
        return res.json()

    coordinator = connectivity_coordinator(app)
    assert coordinator is not None
    coordinator.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    coordinator.record_failure(network_cause.GITHUB_API_HOST, "dns_failed")
    outage_body = ask_timeline()
    assert outage_body["state"] == "unavailable"
    assert outage_body["retryable"] is True
    assert outage_body["retry_after_s"] == issue_timeline.HELD_RETRY_S
    stand.github.assert_zero_spawns("gh")

    coordinator.record_success(network_cause.GITHUB_API_HOST)
    live_body = ask_timeline()
    assert live_body["state"] == "complete"
    assert live_body["events"]
