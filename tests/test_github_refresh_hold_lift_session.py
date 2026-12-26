"""A GitHub refresh hold is read again when it lifts, and never blocks another kind of ask.

``tests/dom/github-refresh-hold-lift-session.js`` runs the production object store and
GitHub projections against a recorded server on a recorded clock, and
``cli-ui-github-refresh-hold-lift.tryscript.md`` pins its record. These tests hold the
record to the contract in ``arch-plugin-github.md`` (Refresh Holds) and
``arch-object-model.md`` (Revalidation): the envelope's hold answers the page's own
automatic ask; a hold is read again at its ``retry_at`` while a surface holds it and the
page is shown, and whenever a surface takes it; an answer that leaves it stale is read again
after a wait that widens; and nothing reads again in a loop.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from typing import Any, Final

import pytest

from tests.golden_harness import run_session

NAMES: Final = ("repo-metadata", "github-activity", "github-releases", "github-contributors")


@pytest.fixture(scope="module")
def record() -> dict[str, Any]:
    return run_session("github-refresh-hold-lift-session.js")


def _stories(record: dict[str, Any], story: str) -> list[dict[str, Any]]:
    found = [entry for entry in record["stories"] if entry["story"] == story]
    assert found, story
    return found


def _looks(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [value for value in entry.values() if isinstance(value, dict) and "asked" in value]


def _method(line: str) -> str:
    """The method of a logged request: ``"<time> <method> <path> [body] [-> answer]"``."""
    return line.split(" ", 2)[1]


def _gets(asked: list[str]) -> list[str]:
    return [line for line in asked if _method(line) == "GET"]


def _posts(asked: list[str]) -> list[str]:
    return [line for line in asked if _method(line) == "POST"]


def _body(post: str) -> dict[str, Any]:
    return json.loads(post.split(" ", 3)[3].rsplit(" -> ", 1)[0])


def _seconds(clock_time: str) -> int:
    parsed = datetime.strptime(clock_time, "%H:%M:%S")
    return parsed.hour * 3600 + parsed.minute * 60 + parsed.second


def test_a_warm_up_refused_by_its_own_share_leaves_the_pages_ask_free(
    record: dict[str, Any],
) -> None:
    stories = _stories(record, "a warm-up refused by its own share leaves the page's ask free")
    assert {entry["name"] for entry in stories} == {"github-activity", "github-releases"}
    for entry in stories:
        warmed, opened = entry["warmed"], entry["opened"]
        assert [_body(post) for post in _posts(warmed["asked"])] == [{"speculative": True}]
        assert warmed["asked"][-1].endswith("-> not_due"), entry
        assert warmed["work"] != "held" and warmed["said"] is None, entry
        # The page that opens next asks as itself, and the server lets it.
        first_post = _posts(opened["asked"])[0]
        assert _body(first_post) == {} and first_post.endswith("-> started"), entry
        assert opened["work"] != "held", entry


def test_a_hold_asks_nothing_until_its_time_then_reads_and_asks(record: dict[str, Any]) -> None:
    stories = _stories(record, "a hold lifts at its time")
    assert {entry["name"] for entry in stories} == set(NAMES)
    for entry in stories:
        held, before, lifted = entry["held"], entry["before"], entry["lifted"]
        assert len(_gets(held["asked"])) == 1 and _posts(held["asked"]) == [], entry
        assert held["work"] == "held" and held["armed"] == [record["lift"]], entry
        assert before["asked"] == [] and before["armed"] == [record["lift"]], entry
        # At its time the projection reads first, then makes the automatic ask it held.
        assert _method(lifted["asked"][0]) == "GET", entry
        assert [post.endswith("-> started") for post in _posts(lifted["asked"])] == [True], entry
        assert lifted["work"] != "held" and lifted["armed"] == [], entry


@pytest.mark.parametrize(
    "story",
    [
        "a server whose clock is behind is read again until it lets the ask through",
        "a read at the lift that fails is tried again",
    ],
)
def test_an_answer_that_leaves_a_lift_stale_is_read_again_after_a_wait(
    record: dict[str, Any], story: str
) -> None:
    (entry,) = _stories(record, story)
    at_lift, later = entry["atLift"], entry["minuteLater"]
    # The lift's answer still names a hold already due, or failed: one read, one wait armed.
    assert len(_gets(at_lift["asked"])) == 1 and len(_posts(at_lift["asked"])) <= 1, entry
    assert len(at_lift["armed"]) == 1, entry
    # It is read again later, not at once, until the server lets the ask through.
    first_again = later["asked"][0]
    assert _method(first_again) == "GET", entry
    assert _seconds(first_again.split(" ")[0]) > _seconds(at_lift["asked"][0].split(" ")[0])
    assert _posts(later["asked"])[-1].endswith("-> started"), entry
    assert later["work"] != "held" and later["armed"] == [], entry


def test_a_server_naming_a_time_a_moment_ahead_cannot_drive_reads(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(
        record, "a server naming a time a moment ahead is read at a widening interval"
    )
    gaps = [
        later - earlier
        for earlier, later in zip(
            map(_seconds, entry["readsAt"]), map(_seconds, entry["readsAt"][1:]), strict=False
        )
    ]
    assert gaps, entry
    # A floor between reads, a wait that only widens, and a bound it settles at.
    assert min(gaps) >= 1 and gaps == sorted(gaps) and gaps[-1] > gaps[0], entry
    assert len(set(gaps[-3:])) == 1, entry
    assert entry["posts"] == 0 and entry["armed"] == 1, entry
    # The reads are quiet: a surface is never shown the projection loading.
    assert entry["seen"] == ["held"], entry


def test_a_hold_naming_no_time_is_read_again_only_when_a_surface_takes_it(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold naming no time is read again when a surface takes it")
    assert entry["held"]["said"] is not None and entry["held"]["armed"] == [], entry
    assert entry["hoursLater"]["asked"] == [], entry
    # A second surface reads it again, offline: still held, so nothing is asked of GitHub.
    assert entry["secondTaken"]["asked"] == _gets(entry["secondTaken"]["asked"]) != [], entry
    after = entry["takenAfterLift"]
    assert _method(after["asked"][0]) == "GET" and len(_posts(after["asked"])) == 1, entry
    assert after["work"] != "held", entry


def test_a_revalidation_lives_while_a_surface_holds_it_and_for_its_run(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a revalidation belongs to a held surface and its run")
    lift = record["lift"]
    assert entry["held"]["armed"] == [lift], entry
    assert entry["released"]["armed"] == [], entry
    # Taking it again reads it again, offline, and arms the one timer anew.
    assert entry["taken"]["asked"] == _gets(entry["taken"]["asked"]) != [], entry
    assert entry["taken"]["armed"] == [lift], entry
    assert entry["duringRestart"] == [], entry
    assert entry["afterRestart"]["armed"] == [lift], entry
    assert entry["invalidated"]["armed"] == [], entry


def test_a_hold_that_lifts_on_a_hidden_page_is_read_when_it_is_shown(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold that lifts on a hidden page is read when the page is shown")
    assert entry["hidden"]["asked"] == [] and entry["hidden"]["waiting"] == 1, entry
    assert _method(entry["shown"]["asked"][0]) == "GET", entry
    assert len(_posts(entry["shown"]["asked"])) == 1, entry
    assert entry["releasedWhileHidden"] == {"waiting": 0, "asked": []}, entry


def test_a_contributors_own_lookup_is_the_servers_to_hold(record: dict[str, Any]) -> None:
    stories = _stories(record, "a contributor's own lookup is the server's to hold")
    assert {entry["reason"] for entry in stories} == {"budget_floor", "rate_limit"}
    for entry in stories:
        posts = _posts(entry["taken"]["asked"])
        # The ask says a reader selected the contributor; a body's shape says nothing.
        assert [_body(post) for post in posts] == [{"logins": ["octocat"], "selected": True}], entry
        assert posts[0].endswith("-> not_due" if entry["reason"] == "rate_limit" else "-> started")


def test_a_lift_asks_as_eagerly_as_the_surfaces_that_hold_it(record: dict[str, Any]) -> None:
    stories = _stories(record, "a lift asks as eagerly as its holders")
    assert {entry["name"] for entry in stories} == {"github-activity", "github-releases"}
    for entry in stories:
        (post,) = _posts(entry["lifted"]["asked"])
        # A holder that left before the lift has no say in it.
        speculative_only = "eager" not in entry["holders"]
        assert (_body(post).get("speculative") is True) == speculative_only, entry


def test_a_hold_weeks_ahead_is_not_read_until_the_timer_can_wait_no_longer(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold weeks ahead waits within the platform's timer")
    held, day_later, at_bound = entry["held"], entry["dayLater"], entry["atBound"]
    assert held["work"] == "held" and len(held["armed"]) == 1, entry
    assert day_later["asked"] == [] and day_later["armed"] == held["armed"], entry
    # At the timer's bound it reads, offline, still held, and waits again.
    assert at_bound["asked"] == _gets(at_bound["asked"]) and len(at_bound["asked"]) == 1, entry
    assert at_bound["work"] == "held" and len(at_bound["armed"]) == 1, entry


def test_no_projection_arms_more_than_one_revalidation_or_reads_in_a_loop(
    record: dict[str, Any],
) -> None:
    for entry in record["stories"]:
        for look in _looks(entry):
            assert len(look.get("armed", [])) <= 1, entry
            # At any one time a projection reads at most twice, around its one ask.
            at = Counter((line.split(" ")[0], _method(line)) for line in look["asked"])
            assert all(count <= (2 if method == "GET" else 1) for (_, method), count in at.items())
