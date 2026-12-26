"""An issue's page asks again for what a failed refresh did not bring, once a window.

``tests/dom/github-issue-unanswered-session.js`` runs the production page's controller and
its request sender against a recorded server on a recorded clock, and
``cli-ui-github-issue-unanswered.tryscript.md`` pins its record. These tests hold the
record to what must be true however its details change. A page left open on an issue it
could not refresh asks again by itself, no sooner than a freshness window after its last
ask or the last attempt that failed, and no later than the first slow poll past it; it asks
nothing under a rate limit, about a failure that asking again would not mend, of a server
that answers no read, or while nobody looks; and nothing it could not do hides how to ask.
"""

from __future__ import annotations

import re
from itertools import pairwise
from pathlib import Path
from typing import Any, Final

import pytest

from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from tests.golden_harness import run_session

SESSION: Final = "github-issue-unanswered-session.js"
PAGE: Final = (
    Path(__file__).parents[1] / "src/metabrowser/builtin_plugins/github/issue-page.js"
).read_text(encoding="utf-8")
FIVE_MINUTES_S: Final = 300.0
#: The recorded job's length and the page's own short wait before an ask, rounded up.
SLACK_S: Final = 3.0

type Scene = dict[str, Any]


def _constant_s(name: str) -> float:
    found = re.search(rf"^(?:export )?const {name} = ([\d_]+);", PAGE, re.MULTILINE)
    assert found is not None, name
    return int(found[1]) / 1000


#: The longest a page may leave a due ask unsent: until the poll that finds it due.
LATEST_S: Final = FRESHNESS_WINDOW_S + _constant_s("ISSUE_SLOW_POLL_MS") + SLACK_S


@pytest.fixture(scope="module")
def asks() -> dict[str, Any]:
    """What the page asks for by itself, once an ask of its own has brought nothing."""
    return run_session(SESSION)


def _asked_at(scene: Scene) -> list[float]:
    """The second of each ask in *scene*, whether it lists its requests or sums them."""
    if "asked" in scene:
        sent = (line for line in scene["asked"] if re.search(r" s ask.* -> ", line))
        return [float(line.split(" s ")[0]) for line in sent]
    return [float(second) for second in scene["asks_at_s"].split()]


def _paced(seconds: list[float], *, until: float) -> bool:
    """Whether asks at *seconds* come once a window, and go on until *until*."""
    waits = [later - earlier for earlier, later in pairwise([*seconds, until])]
    return all(wait >= FRESHNESS_WINDOW_S for wait in waits[:-1]) and max(waits) <= LATEST_S


def test_a_stale_issue_is_asked_for_once_a_window_until_a_refresh_succeeds(
    asks: dict[str, Any],
) -> None:
    for story in (
        *asks["GitHub cannot be reached for five minutes"],
        *asks["the ask brings no answer for five minutes"],
    ):
        failing = [*_asked_at(story["first"]), *_asked_at(story["while_it_cannot"])]
        assert _paced(failing, until=FIVE_MINUTES_S), story
        assert story["at_last"]["state"] == "current", story
        assert _asked_at(story["at_last"])[0] - failing[-1] <= LATEST_S, story


def test_a_failed_ask_is_said_and_can_be_made_again(asks: dict[str, Any]) -> None:
    for story in asks["the ask brings no answer for five minutes"]:
        assert story["first"]["says"], story
        assert story["first"]["can_refresh"], story
        assert not story["first"].get("refreshing"), story


def test_a_server_that_answers_no_read_is_asked_nothing(asks: dict[str, Any]) -> None:
    for story in asks["nothing is answered for five minutes"]:
        # The first ask was on its way when the server stopped.
        assert len(_asked_at(story["while_it_cannot"])) == 1, story
        assert story["at_last"]["state"] == "current", story


def test_what_asking_again_would_not_mend_is_asked_about_once(asks: dict[str, Any]) -> None:
    for story in asks["asking again would not mend what failed"]:
        assert len(_asked_at(story["ten_minutes"])) == 1, story
        assert story["ten_minutes"]["says"], story
        assert story["ten_minutes"]["can_refresh"], story
        assert story["refreshed"]["state"] == "current", story


def test_a_page_that_opens_asks_about_a_failure_from_before(asks: dict[str, Any]) -> None:
    """Its reader may have mended it since, and the page has not asked yet."""
    story = asks["it opens after nobody was signed in"]
    assert len(_asked_at(story["opened"])) == 1, story
    assert story["opened"]["state"] == "current", story


def test_a_rate_limit_is_waited_out(asks: dict[str, Any]) -> None:
    story = asks["GitHub limits the rate for ten minutes"]
    assert len(_asked_at(story["until_it_lifts"])) == 1, story
    lifted = 2 * FIVE_MINUTES_S
    assert lifted <= _asked_at(story["at_last"])[0] <= lifted + LATEST_S - FRESHNESS_WINDOW_S
    assert story["at_last"]["state"] == "current", story


def test_an_attempt_of_the_readers_puts_the_pages_own_off(asks: dict[str, Any]) -> None:
    """Within a window of it the server would refuse the ask, however old the page's own is."""
    story = asks["the reader's own Refresh fails later than the page's ask"]
    assert _paced(_asked_at(story["after_it"]), until=FIVE_MINUTES_S), story


def test_an_unsaved_issue_is_fetched_until_an_attempt_fails(asks: dict[str, Any]) -> None:
    failed, *unanswered = asks["an issue that is not saved"]
    assert len(_asked_at(failed["while_it_cannot"])) == 1, failed
    assert _asked_at(failed["once_it_can"]) == [], failed
    assert failed["once_it_can"]["can_refresh"], failed
    for story in unanswered:
        assert _paced(_asked_at(story["while_it_cannot"]), until=FIVE_MINUTES_S), story
        assert story["once_it_can"]["state"] == "current", story


def test_nothing_is_asked_while_nobody_looks_or_there_is_no_network(asks: dict[str, Any]) -> None:
    for story in asks["nothing is asked"]:
        assert _asked_at(story["ten_minutes"]) == [], story
        assert len(_asked_at(story["back"])) == 1, story
        assert story["back"]["state"] == "current", story


def test_a_change_after_an_ask_that_succeeded_is_asked_for_at_once(asks: dict[str, Any]) -> None:
    story = asks["it changes again soon after the page's ask"]
    assert story["first"]["state"] == story["again"]["state"] == "current", story
    earlier, later = (*_asked_at(story["first"]), *_asked_at(story["again"]))
    assert later - earlier < FRESHNESS_WINDOW_S, story


def test_a_refresh_is_followed_to_its_end_past_an_older_answer(asks: dict[str, Any]) -> None:
    """A read sent before the refresh began knows nothing of it, and arrives after it has."""
    story = asks["a read is on its way when the reader presses Refresh"]
    assert story["pressed"]["refreshing"], story
    assert story["at_last"]["issue"] != story["pressed"]["issue"], story


def test_an_issue_that_can_be_refreshed_is_asked_for_no_more_often(asks: dict[str, Any]) -> None:
    story = asks["ten minutes with nothing wrong"]["ten_minutes"]
    assert _paced(_asked_at(story), until=2 * FIVE_MINUTES_S), story


def test_only_a_job_the_page_started_is_read_fast(asks: dict[str, Any]) -> None:
    """A read more for each ask, which may start a job, is all a failure adds to the pace."""
    for name, minutes in {
        "GitHub cannot be reached for five minutes": 5,
        "the ask brings no answer for five minutes": 5,
        "nothing is answered for five minutes": 5,
        "an issue that is not saved": 5,
    }.items():
        for story in asks[name]:
            scene = story["while_it_cannot"]
            slow = minutes * 60 / _constant_s("ISSUE_SLOW_POLL_MS")
            assert scene["reads"] <= slow + len(_asked_at(scene)), story
