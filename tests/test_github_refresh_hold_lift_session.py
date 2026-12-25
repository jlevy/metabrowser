"""A GitHub refresh hold is read again when it lifts, and never blocks another kind of ask.

``tests/dom/github-refresh-hold-lift-session.js`` runs the production object store and
GitHub projections against a recorded server on a recorded clock, and
``cli-ui-github-refresh-hold-lift.tryscript.md`` pins its record. These tests hold the
record to the contract in ``arch-plugin-github.md`` (Refresh Holds) and
``arch-object-model.md`` (Revalidation): the envelope's hold answers the page's own
automatic ask; a hold is read again at its ``retry_at`` while a surface holds it and the
page is shown, and whenever a surface takes it; and nothing reads again in a loop.
"""

from __future__ import annotations

import json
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


def _gets(asked: list[str]) -> list[str]:
    return [line for line in asked if line.startswith("GET ")]


def _posts(asked: list[str]) -> list[str]:
    return [line for line in asked if line.startswith("POST ")]


def _body(post: str) -> dict[str, Any]:
    return json.loads(post.split(" ", 2)[2].rsplit(" -> ", 1)[0])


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
        assert lifted["asked"][0].startswith("GET "), entry
        assert [post.endswith("-> started") for post in _posts(lifted["asked"])] == [True], entry
        assert lifted["work"] != "held" and lifted["armed"] == [], entry


def test_an_answer_naming_a_hold_already_due_is_not_read_again_at_once(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "an answer naming a hold already due is not read again at once")
    at_lift = entry["atLift"]
    assert len(_gets(at_lift["asked"])) == 1 and len(_posts(at_lift["asked"])) == 1, entry
    assert at_lift["armed"] == [], entry
    assert entry["minuteLater"]["asked"] == [], entry
    # A surface that takes it again reads it again, once.
    assert entry["retaken"]["asked"][0].startswith("GET "), entry
    assert len(_posts(entry["retaken"]["asked"])) == 1, entry


def test_a_hold_naming_no_time_is_read_again_only_when_a_surface_takes_it(
    record: dict[str, Any],
) -> None:
    (entry,) = _stories(record, "a hold naming no time is read again when a surface takes it")
    assert entry["held"]["said"] is not None and entry["held"]["armed"] == [], entry
    assert entry["hoursLater"]["asked"] == [], entry
    # A second surface reads it again, offline: still held, so nothing is asked of GitHub.
    assert entry["secondTaken"]["asked"] == _gets(entry["secondTaken"]["asked"]) != [], entry
    after = entry["takenAfterLift"]
    assert after["asked"][0].startswith("GET ") and len(_posts(after["asked"])) == 1, entry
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
    assert entry["shown"]["asked"][0].startswith("GET "), entry
    assert len(_posts(entry["shown"]["asked"])) == 1, entry
    assert entry["releasedWhileHidden"] == {"waiting": 0, "asked": []}, entry


def test_a_contributors_own_lookup_is_the_servers_to_hold(record: dict[str, Any]) -> None:
    stories = _stories(record, "a contributor's own lookup is the server's to hold")
    assert {entry["reason"] for entry in stories} == {"budget_floor", "rate_limit"}
    for entry in stories:
        posts = _posts(entry["taken"]["asked"])
        assert [_body(post) for post in posts] == [{"logins": ["octocat"]}], entry
        assert posts[0].endswith("-> not_due" if entry["reason"] == "rate_limit" else "-> started")


def test_no_projection_arms_more_than_one_revalidation_or_reads_in_a_loop(
    record: dict[str, Any],
) -> None:
    for entry in record["stories"]:
        for look in _looks(entry):
            assert len(look.get("armed", [])) <= 1, entry
            assert len(_gets(look["asked"])) <= 2, entry
            assert len(_posts(look["asked"])) <= 1, entry
