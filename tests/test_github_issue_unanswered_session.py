"""An issue's page asks again for what a failed refresh did not bring, and reads again.

``tests/dom/github-issue-unanswered-session.js`` runs the production page's controller and
its request sender against a recorded server on a recorded clock, and
``cli-ui-github-issue-unanswered.tryscript.md`` pins its record. These tests hold the
record to what must be true however its details change. A page left open on an issue it
could not refresh asks again by itself, no sooner than a freshness window after its last
ask or the last attempt that failed, and no later than the first slow poll past it; it asks
nothing under a rate limit, about a failure that asking again would not mend, of a server
that answers no read, or while nobody looks; and nothing it could not do hides how to ask.
A server that answers no read is read ever less often, the page offers to read it again
meanwhile, and one that is only slow is waited for. Events of the issue that did not come
are asked for again as gently, and never cost the page those it shows.
"""

from __future__ import annotations

import math
import re
from itertools import pairwise
from pathlib import Path
from typing import Any, Final

import pytest

from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from tests.golden_harness import run_session

SESSION: Final = "github-issue-unanswered-session.js"
PLUGIN: Final = Path(__file__).parents[1] / "src/metabrowser/builtin_plugins/github"
FIVE_MINUTES_S: Final = 300.0
#: The recorded job's length and the page's own short wait before an ask, rounded up.
SLACK_S: Final = 3.0

type Scene = dict[str, Any]


def _constant_s(name: str, module: str = "issue-page.js") -> float:
    source = (PLUGIN / module).read_text(encoding="utf-8")
    found = re.search(rf"^(?:export )?const {name} = ([\d_]+);", source, re.MULTILINE)
    assert found is not None, name
    return int(found[1]) / 1000


SLOW_POLL_S: Final = _constant_s("ISSUE_SLOW_POLL_MS")
FAST_POLL_S: Final = _constant_s("ISSUE_FAST_POLL_MS")
WIDEST_WAIT_S: Final = _constant_s("UNANSWERED_READ_MAX_MS", "operational-requests.js")
#: The longest a page may leave a due ask unsent: until the poll that finds it due.
LATEST_S: Final = FRESHNESS_WINDOW_S + SLOW_POLL_S + SLACK_S


@pytest.fixture(scope="module")
def asks() -> dict[str, Any]:
    """What the page asks for by itself, once an ask of its own has brought nothing."""
    return run_session(SESSION)


@pytest.fixture(scope="module")
def reads() -> dict[str, Any]:
    """How the page reads while a read of its own brings no answer."""
    return run_session(SESSION, "reads")


@pytest.fixture(scope="module")
def events() -> dict[str, Any]:
    """When the page asks for the issue's events again, and which it shows meanwhile."""
    return run_session(SESSION, "events")


def _asked_at(scene: Scene) -> list[float]:
    """The second of each ask in *scene*, whether it lists its requests or sums them."""
    if "asked_at_s" in scene:
        return [float(second) for second in scene["asked_at_s"].split()]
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
        assert story["first"]["offers"] == "refresh", story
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
            slow = minutes * 60 / SLOW_POLL_S
            assert scene["reads"] <= slow + len(_asked_at(scene)), story


def test_a_server_that_answers_no_read_is_read_ever_less_often(reads: dict[str, Any]) -> None:
    widening = math.ceil(math.log2(WIDEST_WAIT_S / FAST_POLL_S)) + 1
    for name in ("the first read brings no answer", "the server stops while a refresh runs"):
        for story in reads[name]:
            scene = story["while_it_cannot"]
            assert scene["reads"] <= widening + FIVE_MINUTES_S / WIDEST_WAIT_S, story
            assert _asked_at(scene) == [], story


def test_a_page_whose_read_failed_offers_to_read_again(reads: dict[str, Any]) -> None:
    for story in (
        *reads["the first read brings no answer"],
        *reads["the server stops while a refresh runs"],
    ):
        assert story["while_it_cannot"]["says"], story
        assert story["while_it_cannot"]["offers"] == "read", story
    for story in reads["the first read brings no answer"]:
        assert len(story["pressed"]["asked"]) == 1, story
        if story["fault"].startswith("never"):
            # Its read is on its way, so it is not said to have failed.
            assert "says" not in story["pressed"], story
    # The press is answered at once, however long the page would still have waited.
    story = reads["Retry is pressed once the server answers"]
    assert story["pressed"]["issue"], story
    assert "offers" not in story["pressed"], story


def test_the_page_heals_by_itself_within_its_longest_wait(reads: dict[str, Any]) -> None:
    for story in reads["the first read brings no answer"]:
        assert story["by_itself"]["issue"], story
        assert "says" not in story["by_itself"], story
    for story in reads["the server stops while a refresh runs"]:
        assert story["at_last"]["issue"] != story["while_it_cannot"]["issue"], story
        assert "says" not in story["at_last"], story


def test_an_answer_ends_the_long_waits(reads: dict[str, Any]) -> None:
    """So a refresh that runs then, or is asked for later, is followed as closely as ever."""
    for story in reads["the server stops while a refresh runs"]:
        assert story["changed_again"]["issue"] != story["at_last"]["issue"], story
    story = reads["a refresh runs on after the server was away"]
    assert story["at_last"]["issue"] != story["while_it_runs"]["issue"], story


def _seconds(scene: Scene, pattern: str) -> list[float]:
    """The second of each line of *scene* that *pattern* finds."""
    return [float(line.split(" s ")[0]) for line in scene["asked"] if re.search(pattern, line)]


def test_an_answered_ask_leaves_no_failed_read_beside_its_issue(reads: dict[str, Any]) -> None:
    """It brings the issue as a read does: it replaces any read on its way and no read is
    sent while it is on its way."""
    story = reads["a read would fail while the reader's Refresh is on its way"]
    assert len(story) == 2
    for entry in story:
        scene = entry["answered"]
        [asked] = _seconds(scene, r" s ask.* -> ")
        [answered] = _seconds(scene, r"the answer arrives: ask")
        sent = _seconds(scene, r" s read -> ")
        if entry["the_read"] == "comes due during the ask":
            # The page's last read was answered as it opened.
            assert asked < SLOW_POLL_S < answered, entry
            assert not sent, entry
        else:
            [read] = sent
            [given_up] = _seconds(scene, r"given up: read")
            assert read < given_up == asked < answered, entry
        assert scene["issue"], entry
        assert "says" not in scene, entry


def test_a_slow_answer_is_waited_for(reads: dict[str, Any]) -> None:
    """Longer than the page's fast poll takes to come round."""
    for story in reads["a server is slow to answer"]:
        scene = story["ten_seconds"]
        assert scene["issue"], story
        given_up = [line for line in scene["asked"] if "given up" in line]
        # Coming back to the tab or pressing Refresh replaces the read on its way.
        replaced = not story["and"].startswith("the reader presses Retry")
        assert len(given_up) == int(replaced), story


def test_read_failures_and_refusals_take_precedence_over_older_refresh_state(
    reads: dict[str, Any],
) -> None:
    by_case = {
        entry["case"]: entry["failed"]
        for entry in reads[
            "a read or refused Refresh fails over an absent issue or prior refresh failure"
        ]
    }
    absent = by_case["absent issue, read fails"]
    assert absent["state"] == "absent", absent
    assert absent["can_refresh"] is True, absent
    assert absent["says"] == "Could not load this issue from the server.", absent
    assert absent["offers"] == "read", absent

    saved_read = by_case["saved issue with prior refresh failure, read fails"]
    assert saved_read["says"] == "Could not load this issue from the server.", saved_read
    assert saved_read["offers"] == "read", saved_read

    refused = by_case["saved issue with prior refresh failure, Refresh returns 429"]
    assert (
        refused["says"]
        == "The refresh could not start while other pull requests are being fetched."
    ), refused
    assert refused["offers"] == "refresh", refused


def test_ask_aborts_inflight_poll_and_preserves_refusal(reads: dict[str, Any]) -> None:
    story = reads["an ask replaces an in-flight read and keeps its refusal"]
    overlap = story["no_overlap"]
    [asked] = _seconds(overlap, r" s ask.* -> ")
    [answered] = _seconds(overlap, r"the answer arrives: ask")
    reads_during_ask = [s for s in _seconds(overlap, r" s read -> ") if asked <= s < answered]
    assert reads_during_ask == [], overlap
    assert _seconds(overlap, r"given up: read") == [asked], overlap

    kept = story["kept_refusal"]
    assert (
        kept["says"] == "The refresh could not start while other pull requests are being fetched."
    ), kept
    assert kept["offers"] == "refresh", kept


def test_manual_refresh_records_asked_at_before_any_automatic_ask(asks: dict[str, Any]) -> None:
    for entry in asks["a manual Refresh fails before any automatic ask"]:
        assert len(_asked_at(entry["after_refresh"])) == 1, entry


def test_connectivity_recovery_clears_network_error_backoff_immediately(
    asks: dict[str, Any],
) -> None:
    for entry in asks["connectivity recovers soon after network_error"]:
        assert len(_asked_at(entry["recovered"])) == 1, entry
        assert entry["recovered"]["state"] == "current", entry


def test_events_that_did_not_come_are_asked_for_once_a_window(events: dict[str, Any]) -> None:
    deadline_s = _constant_s("RECORD_RESPONSE_TIMEOUT_MS")
    for story in (
        *events["they come in full only after five minutes"],
        *events["the ask for them brings no answer for five minutes"],
    ):
        asked = [*_asked_at(story["until_then"]), *_asked_at(story["at_last"])]
        waits = [later - earlier for earlier, later in pairwise(asked)]
        latest = LATEST_S + (deadline_s if story.get("fault") == "never answered" else 0)
        assert all(FRESHNESS_WINDOW_S <= wait <= latest for wait in waits), story
        assert asked[-1] > FIVE_MINUTES_S, story
        assert story["at_last"]["on_show"] > story["until_then"]["on_show"], story


def test_the_servers_word_on_asking_for_events_again_is_kept(events: dict[str, Any]) -> None:
    held = events["the budget holds them for ten minutes"]
    asked = [*_asked_at(held["until_then"]), *_asked_at(held["at_last"])]
    waits = [later - earlier for earlier, later in pairwise(asked)]
    assert all(wait >= held["wait_named_s"] for wait in waits), held
    assert held["at_last"]["on_show"], held
    assert len(_asked_at(events["asking again would not bring them"]["ten_minutes"])) == 1


def test_events_on_show_stay_until_others_are_in(events: dict[str, Any]) -> None:
    story = events["the issue changes, and its new events cannot be read at first"]
    assert _asked_at(story["at_first"]), story
    assert story["at_first"]["on_show"] == story["before"]["on_show"] > 0, story
    assert story["at_last"]["on_show"] > story["before"]["on_show"], story


def test_events_are_asked_for_only_of_who_could_give_them(events: dict[str, Any]) -> None:
    """Not of a server that answers no read, nor twice of what was saved, without a network."""
    stopped = events["they are due while the server answers no read"]
    assert _asked_at(stopped["while_it_cannot"]) == [], stopped
    assert stopped["at_last"]["on_show"], stopped
    offline = events["the browser is offline when the page opens"]
    assert len(_asked_at(offline["offline"])) == 1, offline
    assert offline["online_again"]["on_show"], offline
    calm = events["ten minutes with nothing wrong"]["ten_minutes"]
    assert len(_asked_at(calm)) == 1, calm
