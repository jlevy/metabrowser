"""A refresh hold explains only missing data, on every folder surface that names one.

``tests/dom/refresh-hold-notices-behavior.js`` runs the production models of the Pulse
panel, Pulse, Activity, and Contributors browserlessly with the real SDK, under every hold
an envelope can name, with nothing saved and with saved data on screen, and the Pulls
list under the rate limit, the one hold its envelope names.
"""

from __future__ import annotations

from typing import Any, Final, get_args

import pytest

from metabrowser.builtin_plugins.github.repository_snapshot import HoldReason
from tests.golden_harness import run_session

SURFACES: Final = frozenset({"pulse panel", "pulse", "activity", "contributors"})
# The Pulls list's envelope names a refused ask's rate limit, and no other hold.
PULLS_LIST: Final = "pulls list"
# Holds of ordinary operation: background updates wait on the budget, the hourly ceiling,
# or a failed ask's backoff. Saved data stays readable meanwhile.
ORDINARY_HOLDS: Final = frozenset({"budget_floor", "self_ceiling", "backoff"})
WITH_DATA: Final = frozenset({"stale", "current"})


@pytest.fixture(scope="module")
def notices() -> dict[str, Any]:
    return run_session("refresh-hold-notices-behavior.js")


def test_every_hold_meets_every_surface_with_and_without_data(notices: dict[str, Any]) -> None:
    assert set(notices["reasons"]) == set(get_args(HoldReason.__value__))
    seen = {(row["reason"], row["state"], row["surface"]) for row in notices["matrix"]}
    assert seen == {
        (reason, state, surface)
        for reason in notices["reasons"]
        for state in WITH_DATA | {"absent"}
        for surface in SURFACES
    } | {("rate_limit", state, PULLS_LIST) for state in WITH_DATA | {"absent"}}


def test_an_ordinary_hold_says_nothing_while_data_is_on_screen(notices: dict[str, Any]) -> None:
    loud = [
        row
        for row in notices["matrix"]
        if row["reason"] in ORDINARY_HOLDS and row["state"] in WITH_DATA and row["show"]
    ]
    assert loud == []


def test_a_rate_limit_keeps_data_on_screen_quiet_too(notices: dict[str, Any]) -> None:
    """What the folder views do today: a rate limit is said only where data is missing."""

    loud = [
        row
        for row in notices["matrix"]
        if row["reason"] == "rate_limit"
        and row["state"] in WITH_DATA
        and row["show"]
        and row["surface"] in SURFACES
    ]
    assert loud == []


def test_a_hold_with_nothing_saved_says_why(notices: dict[str, Any]) -> None:
    absent = [row for row in notices["matrix"] if row["state"] == "absent"]
    assert absent and all(row["show"] for row in absent), absent
    for row in absent:
        if row["reason"] != "backoff":
            # Nothing failed, so the notice is the hold's own sentence; a backoff follows a
            # failed ask, whose sentence comes first.
            assert row["message"] == row["holdText"], row


def test_a_notice_says_the_time_on_the_callers_clock(notices: dict[str, Any]) -> None:
    """Each surface is asked on the hold's own day, so the time it names stands alone."""
    timed = [
        row
        for row in notices["matrix"]
        if row["holdText"]
        and row["reason"] != "self_ceiling"
        and (row["state"] == "absent" or row["surface"] == PULLS_LIST)
    ]
    assert {row["surface"] for row in timed} == SURFACES | {PULLS_LIST}
    for row in timed:
        assert "/" not in row["holdText"], row
        assert row["message"] is not None and "/" not in row["message"], row


def test_no_notice_prints_a_raw_stamp(notices: dict[str, Any]) -> None:
    for row in notices["matrix"]:
        assert notices["retryAt"] not in str(row["message"]), row


def test_contributor_rows_with_no_account_answered_are_missing_data(
    notices: dict[str, Any],
) -> None:
    """The Contributors tab's data is its rows' accounts, whatever else the snapshot holds."""

    rows = notices["contributorRows"]
    assert {(row["reason"], row["identities"]) for row in rows} == {
        (reason, shown) for reason in notices["reasons"] for shown in ("none", "some")
    }
    for row in rows:
        assert row["show"] is (row["identities"] == "none"), row
        if row["show"] and row["reason"] != "backoff":
            # A backoff follows a failed ask, whose sentence comes first.
            assert row["message"] == row["holdText"], row
