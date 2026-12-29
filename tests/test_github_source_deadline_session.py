"""A GitHub source's request that is never answered ends at its deadline, and no sooner.

``tests/dom/github-source-deadline-session.js`` runs the production object store, GitHub
sources, and request deadline against a recorded server on a recorded clock, each
request's deadline armed on that clock, and ``cli-ui-github-source-deadline.tryscript.md``
pins its record. These tests hold the record to what must be true however its details
change: every request a source sends has the one deadline; a request with no answer, or
with an answer whose body never comes, is given up when that deadline passes and not a
second before; the surface then says a failure and asks nothing by itself, as it does
for a connection that was refused, though it follows a job that runs to its end; a
reader's Retry is sent and answered; an answer inside the deadline is taken; and a server
that answers nothing is read no faster than its requests are given up, and asked nothing.
"""

from __future__ import annotations

import re
from datetime import datetime
from itertools import pairwise
from typing import Any, Final

import pytest

from tests.golden_harness import run_session
from tests.test_github_source_deadline import ROUTES, page_deadline_ms

SESSION: Final = "github-source-deadline-session.js"
NAMES: Final = ("repo-metadata", "github-activity", "github-releases", "github-contributors")
LOST: Final = ("never answered", "body never arrives")
_SENT: Final = re.compile(r"^(\d\d:\d\d:\d\d) (GET|POST) (\S+)")
_GIVEN_UP: Final = re.compile(r"^(\d\d:\d\d:\d\d) given up (GET|POST) (\S+).*: (\w+)$")


@pytest.fixture(scope="module")
def unanswered() -> dict[str, Any]:
    """The session's first part: each kind of request, never answered."""
    return run_session(SESSION)


@pytest.fixture(scope="module")
def bounds() -> dict[str, Any]:
    """The session's second part: what a deadline leaves alone, and a server gone silent."""
    return run_session(SESSION, "bounds")


def _stories(record: dict[str, Any], story: str) -> list[dict[str, Any]]:
    found = [entry for entry in record["stories"] if entry["story"] == story]
    assert found, story
    return found


def _seconds(clock_time: str) -> int:
    parsed = datetime.strptime(clock_time, "%H:%M:%S")
    return parsed.hour * 3600 + parsed.minute * 60 + parsed.second


def _sent(asked: list[str]) -> list[tuple[int, str, str]]:
    """When each request among *asked* was sent, its method, and its path."""
    found = [_SENT.match(line) for line in asked]
    return [(_seconds(match[1]), match[2], match[3]) for match in found if match]


def _given_up(asked: list[str]) -> list[tuple[int, str, str, str]]:
    """When the page gave each request among *asked* up, its method and path, and why."""
    found = [_GIVEN_UP.match(line) for line in asked]
    return [(_seconds(match[1]), match[2], match[3], match[4]) for match in found if match]


def _deadline_s(record: dict[str, Any]) -> int:
    (deadline_ms,) = record["deadlines_ms"]
    return deadline_ms // 1000


def _lines(value: object) -> list[str]:
    """Every logged line anywhere in *value*."""
    if isinstance(value, str):
        return [value] if _SENT.match(value) or _GIVEN_UP.match(value) else []
    if isinstance(value, dict):
        return [line for inner in value.values() for line in _lines(inner)]
    if isinstance(value, list):
        return [line for inner in value for line in _lines(inner)]
    return []


def test_every_request_a_source_sends_has_the_one_deadline(
    unanswered: dict[str, Any], bounds: dict[str, Any]
) -> None:
    for record in (unanswered, bounds):
        # One length, and the one the server's waits are held under
        # (tests/test_github_source_deadline.py).
        assert record["deadlines_ms"] == [page_deadline_ms()]
        lines = _lines(record["stories"])
        assert lines
        assert not [line for line in lines if "(no deadline)" in line]


def test_every_kind_of_request_is_told_never_answered(unanswered: dict[str, Any]) -> None:
    """The stories lose each request a source sends, both ways a request is lost."""

    lost = set()
    for entry in unanswered["stories"]:
        (line,) = [line for line in entry["sent"]["asked"] if any(how in line for how in LOST)]
        ((_at, method, path),) = _sent([line])
        lost.add((method, path, entry["lost"]))
        assert entry["lost"] in line
    routes = {f"/api/plugin/github/{route}" for route in ROUTES}
    every = {("GET", route) for route in routes} | {
        ("POST", f"{route}-refresh") for route in routes
    }
    paged = {("GET", path) for _method, path, _how in lost if "?after=" in path}
    assert paged, "the releases' next page"
    assert lost == {(*request, how) for request in every | paged for how in LOST}
    told = {(entry["story"], entry["name"]) for entry in unanswered["stories"]}
    for story in (
        "a first read ends at its deadline",
        "an automatic ask ends at its deadline",
        "a read while a job runs ends at its deadline",
        "a reader's Retry ends at its deadline",
    ):
        assert {name for told_story, name in told if told_story == story} == set(NAMES), story


def test_a_request_never_answered_is_given_up_at_its_deadline_and_not_before(
    unanswered: dict[str, Any],
) -> None:
    deadline_s = _deadline_s(unanswered)
    for entry in unanswered["stories"]:
        sent, before, at = entry["sent"], entry["before"], entry["at"]
        sent_at, method, path = _sent(sent["asked"])[-1]
        assert any(how in sent["asked"][-1] for how in LOST), entry
        assert sent["work"] == "in_flight", entry
        # A second before the deadline the request stands, and the surface still waits.
        assert (before["asked"], before["work"]) == ([], "in_flight"), entry
        # At the deadline it is that request the page gives up, for the deadline's reason,
        # and the surface says a failure in place of work that would never end.
        assert _given_up(at["asked"]) == [(sent_at + deadline_s, method, path, "TimeoutError")]
        assert len(at["asked"]) == 1, entry
        assert (at["work"], at["error"]) == ("failed", "TimeoutError"), entry


#: The one story in which something is left to follow a request that was given up.
FOLLOWED: Final = "a read while a job runs ends at its deadline"


def test_nothing_follows_a_request_given_up_until_a_reader_asks(
    unanswered: dict[str, Any],
) -> None:
    for entry in unanswered["stories"]:
        if entry["story"] == FOLLOWED:
            continue
        # An hour on, nothing has been sent and the surface still says the failure.
        assert entry["later"]["asked"] == [] and entry["later"]["work"] == "failed", entry
        retried = entry["retried"]
        assert _sent(retried["asked"]), entry
        assert not _given_up(retried["asked"]), entry
        assert not [line for line in retried["asked"] if any(how in line for how in LOST)]
        assert retried["work"] == "idle" and "error" not in retried, entry


def test_an_ask_given_up_is_sent_once_more_when_the_reader_comes_back(
    unanswered: dict[str, Any],
) -> None:
    for entry in _stories(unanswered, "an automatic ask ends at its deadline"):
        *_, (_, *own) = _sent(entry["sent"]["asked"])
        asks = [sent for sent in _sent(entry["returned"]["asked"]) if sent[1] == "POST"]
        assert [again for _at, *again in asks] == [own] and own[0] == "POST", entry
        assert entry["returned"]["work"] == "idle", entry


def test_a_job_whose_read_was_given_up_is_read_again_and_seen_to_its_end(
    unanswered: dict[str, Any],
) -> None:
    for entry in _stories(unanswered, FOLLOWED):
        later = _sent(entry["later"]["asked"])
        # Reads only, the first of them after a wait, and the job's end is what they find.
        assert later and {method for _at, method, _path in later} == {"GET"}, entry
        assert later[0][0] > _given_up(entry["at"]["asked"])[0][0], entry
        assert entry["later"]["work"] == "idle", entry


def test_a_press_never_answered_ends_as_a_failure_and_the_next_press_is_sent(
    unanswered: dict[str, Any],
) -> None:
    retries = _stories(unanswered, "a reader's Retry ends at its deadline")
    for entry in retries:
        ((_at, method, path),) = _sent(entry["sent"]["asked"])
        assert method == "POST" and '"retry":true' in entry["sent"]["asked"][0], entry
        assert entry["before"]["pressEnded"] == "not yet", entry
        # The projection tells its asker the run failed, and shows the failure. An abort
        # leaves no error on it, so a deadline that aborted would end with nothing said.
        assert entry["at"]["pressEnded"] == "failed: TimeoutError", entry
        again = entry["retried"]["asked"][0]
        assert _sent([again])[0][1:] == (method, path) and again.endswith("-> started"), entry
    pages = _stories(unanswered, "the releases' next page ends at its deadline")
    assert [entry["lost"] for entry in pages] == list(LOST)
    for entry in pages:
        assert entry["before"]["pressEnded"] == "not yet", entry
        assert entry["at"]["pressEnded"] == "failed: TimeoutError", entry
        # The rows the reader had stay, and the next press reads the page that was lost.
        shown, more = entry["at"]["rows"], entry["retried"]["rows"]
        assert shown and more[: len(shown)] == shown and len(more) > len(shown), entry
        assert _sent(entry["retried"]["asked"])[0][1:] == _sent(entry["sent"]["asked"])[0][1:]


def test_an_answer_inside_its_deadline_is_taken_and_the_deadline_then_changes_nothing(
    bounds: dict[str, Any],
) -> None:
    stories = _stories(bounds, "an answer inside its deadline is taken")
    assert [entry["name"] for entry in stories] == list(NAMES)
    for entry in stories:
        asked = entry["sent"]["asked"] + entry["answered"]["asked"]
        requests = _sent(asked)
        # A read, the ask it found due, and the read of what that ask's job left.
        assert [method for _at, method, _path in requests] == ["GET", "POST", "GET"], entry
        assert len([line for line in asked if " answered " in line]) == len(requests), entry
        assert not _given_up(asked), entry
        assert entry["answered"]["work"] == "idle", entry
        # Every one of those requests' deadlines has passed by now.
        assert entry["later"] == {"asked": [], "work": "idle"}, entry


def test_a_surface_that_goes_ends_its_request_at_once(bounds: dict[str, Any]) -> None:
    stories = _stories(bounds, "a surface that goes ends its request at once")
    assert [entry["name"] for entry in stories] == list(NAMES)
    for entry in stories:
        ((sent_at, method, path),) = _sent(entry["sent"])
        assert _given_up(entry["left"]) == [(sent_at, method, path, "AbortError")], entry
        assert entry["later"] == [], entry


def test_a_server_that_answers_nothing_at_a_lift_is_read_no_faster_than_it_is_given_up(
    bounds: dict[str, Any],
) -> None:
    deadline_s = _deadline_s(bounds)
    stories = _stories(
        bounds, "a server that answers nothing at a lift is read at a widening interval"
    )
    assert [entry["name"] for entry in stories] == list(NAMES)
    for entry in stories:
        silent = entry["silent"]
        assert silent["asks"] == 0, entry
        # Each read is waited out before the next is sent, after a wait that widens.
        gaps = silent["gaps"]
        assert gaps and all(gap > deadline_s for gap in gaps), entry
        assert gaps == sorted(gaps), entry
        assert silent["givenUp"] in (silent["reads"], silent["reads"] - 1), entry
        assert silent["work"] == "failed", entry
        # Once the server answers: one read, then the one ask the lifted hold was owed.
        again = entry["answersAgain"]
        posts = [line for line in again["asked"] if " POST " in line]
        assert len(posts) == 1 and posts[0].endswith("-> started"), entry
        assert again["work"] == "idle", entry


def test_a_retry_pressed_as_a_deadlines_failure_is_shown_is_the_only_request_that_follows(
    bounds: dict[str, Any],
) -> None:
    deadline_s = _deadline_s(bounds)
    stories = _stories(
        bounds,
        "a Retry pressed as a deadline's failure is shown is the only request that follows",
    )
    assert [entry["name"] for entry in stories] == list(NAMES)
    for entry in stories:
        sent = _sent(entry["sent"])
        assert entry["pressed"] == 3 and len(sent) == 1 + entry["pressed"], entry
        assert entry["givenUp"] == len(sent), entry
        # Each press is sent as the request before it is given up, and none sooner.
        times = [at for at, _method, _path in sent]
        assert [later - earlier for earlier, later in pairwise(times)] == [deadline_s] * entry[
            "pressed"
        ], entry
        assert entry["work"] == "failed" and set(entry["shown"]) == {"in_flight", "failed"}, entry
