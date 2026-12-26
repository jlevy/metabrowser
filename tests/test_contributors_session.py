"""Contributors (`C`) folder view, contributor identity unification, and profile panel invariants.

``tests/dom/contributors-session.js`` runs the production
``builtin_plugins/folder/contributors-model.js``,
``builtin_plugins/folder/contributors-view.js``,
``builtin_plugins/folder/repo-pulse-panel.js``, and
``static/plugin-sdk-views.js`` browserlessly, and
``tests/golden/cli-ui-contributors.tryscript.md`` pins its record. Its ``identities``
part tells what the tab asks GitHub about its rows' accounts, as stories against
``tests/dom/contributors-recorded-server.js``, its ``failures`` part what the tab and
Overview's panel ask together when requests fail, and its ``reader`` part what a reader's
Refresh, Retry and reset of saved data do to the tab's standing question
(``tests/golden/cli-ui-contributors-reader.tryscript.md``).
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.contributors import ContributorsEnvelope
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from metabrowser.settings import CONTRIBUTOR_PROFILES_TTL_S
from tests.contributor_identity_stories import (
    UNJUDGED,
    PagePost,
    Story,
    assert_a_question_is_put_once_until_something_changes,
    assert_asks_follow_the_view,
    assert_nothing_is_asked_under_a_hold,
    assert_one_answer_never_repeats_its_ask,
    github_answers,
    lost_reads,
    page_posts,
    waits_for_github,
)
from tests.golden_harness import run_session
from tests.js_literal_extract import extract_last_refresh_literals
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "contributors-session.js"
SESSION_TIMEOUT_S = 30


def test_contributors_session_refresh_stamps_match_backend_contract() -> None:
    stamps = extract_last_refresh_literals(SESSION)
    assert stamps, "expected at least one last_refresh fixture in contributors-session.js"
    for stamp in stamps:
        validated = PullRefreshStamp.model_validate(stamp)
        assert validated.outcome
    assert "last_refresh" in ContributorsEnvelope.__annotations__


@pytest.fixture(scope="module")
def steps() -> dict[str, dict[str, Any]]:
    require_node()
    result = subprocess.run(
        ["node", str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return {step["step"]: step for step in json.loads(result.stdout)["steps"]}


def test_pure_model_merges_multi_email_identities_sorts_searches_and_describes_profile(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure model: multi-email GitHub merge, sorts, search, enrichment targets, profile, Overview merge"
    ]
    merged = step["mergedOrder"]
    assert [row["id"] for row in merged] == [
        "gh:OctoAlice",
        "git:bbbbbbbbbbbb",
        "gh:dependabot[bot]",
    ]
    alice = merged[0]
    assert alice["name"] == "Alice Octocat"
    assert alice["login"] == "OctoAlice"
    assert alice["commits"] == 7
    assert alice["coauthored"] == 3
    assert alice["gitIds"] == ["git:aaaaaaaaaaaa", "git:cccccccccccc"]
    assert alice["emailsCount"] == 2
    assert alice["identity"] == "linked"
    assert alice["sparklineCounts"] == [3, 0, 2, 2]

    # GitHub answered for Bob's commit and linked its author to no account.
    bob = merged[1]
    assert bob["identity"] == "unlinked"
    assert bob["login"] is None

    assert step["noBotsIds"] == ["gh:OctoAlice", "git:bbbbbbbbbbbb"]
    assert step["sortPullsIds"] == ["gh:dependabot[bot]", "gh:OctoAlice", "git:bbbbbbbbbbbb"]
    assert step["sortNameIds"] == ["gh:OctoAlice", "git:bbbbbbbbbbbb", "gh:dependabot[bot]"]
    assert step["searchLoginIds"] == ["gh:OctoAlice"]
    assert step["hasGitHubQueryMatch"] == {
        "atHandle": True,
        "profileName": True,
        "unknown": False,
    }
    assert step["fragmentRoundTrip"]["resolvedMergedFromGitId"] == "gh:OctoAlice"
    # OID_BOB was cached as null (definitively unlinked) so it is NOT re-requested.
    assert step["enrichmentTargets"] == {
        "sampleOids": ["5555555555555555555555555555555555555555"],
        "logins": ["dependabot[bot]"],
    }

    profile = step["profile"]
    assert profile["avatarUrlLarge"] == "https://avatars.githubusercontent.com/u/583231?s=80"
    assert profile["githubProfileUrl"] == "https://github.com/OctoAlice"
    assert profile["identitiesClosedCount"] == 0
    assert profile["identitiesOpenEmails"] == ["alice@work.example", "alice@home.example"]
    # A skeleton only while the detail listing them is on its way; never beside a failure.
    assert profile["identitiesStatus"] == {
        "listed": "ready",
        "detailInFlight": "loading",
        "detailIndexing": "loading",
        "detailFailed": "unavailable",
        "progressFailed": "unavailable",
        "answeredWithout": "unavailable",
    }
    assert profile["areas"] == ["src:5:71%", "docs:2:29%"]
    assert profile["areasTruncated"] is True
    assert profile["recentCommits"][0].startswith("1111111:/commit/")
    assert profile["recentPulls"] == [
        "#42:open:Ready to merge",
        "#41:merged:none",
    ]
    assert profile["unsafeWebsiteRejected"] is True

    overview = step["overviewTopMerged"]
    assert overview["mergedDuplicates"] == 1
    assert overview["adjustedTotal"] == 3
    assert overview["rows"][0]["id"] == "gh:OctoAlice"
    assert overview["rows"][0]["commits"] == 7


def test_shared_projections_and_counterpart_view_routing(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["shared projections and mountCounterpart view routing"]
    assert step["preferredView"] == {
        "rootContributor": "contributors",
        "rootContributors": "contributors",
        "subfolderContributor": None,
        "subfolderContributors": None,
    }
    assert step["counterpart"]["defaultHref"] == "https://github.com/octo/demo"
    assert (
        step["counterpart"]["contributorsHref"]
        == "https://github.com/octo/demo/graphs/contributors"
    )
    assert step["counterpart"]["restoredHref"] == "https://github.com/octo/demo"
    assert any("view=contributors" in url for url in step["counterpart"]["fetches"])

    assert step["gitContributors"] == {
        "polls": 2,
        "freshness": "current",
        "rowCount": 4,
        "seededGitContributorTitle": "Alice Work",
    }
    assert step["gitContributor"] == {
        "okCommitsCount": 2,
        "missingErrorCode": "contributor_not_found",
    }
    assert step["githubContributors"]["beforeRefresh"] == "absent"
    assert step["githubContributors"]["afterRefresh"] == "current"
    assert step["githubContributors"]["seededGhProfileTitle"] == "Alice Octocat"
    assert step["githubContributors"]["pin409Code"] == "pin_changed"


def test_mounted_contributors_view_lifecycle_pagination_disclosure_and_local_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mounted contributors view: fragment handoff, identities disclosure, pagination, avatar preservation, counterpart, local-only"
    ]
    assert step["sheetInjected"] is True
    assert step["toolbarHasRefreshBtn"] is False
    assert step["initialSelected"] == "gh:OctoAlice"
    assert len(step["disclosedEmails"]) == 2
    assert any("alice@work.example" in line for line in step["disclosedEmails"])
    assert step["includedIdentitiesRequested"] is True
    assert step["pagination"] == {"beforePageCount": 3, "afterPageCount": 4}
    assert step["refresh"] == {
        "returnedTrue": True,
        "dirImgPreserved": True,
        "profileImgPreserved": True,
        "profileImgWidth": "48",
    }
    assert step["afterLiveFragSelected"] == "git:bbbbbbbbbbbb"
    assert step["counterpartCalls"] == [
        {"page": "/view/", "view": "contributors"},
        {"page": "/view/", "view": ""},
    ]
    assert step["listenersAddedOnMount"] == 2
    assert step["listenersLeakedAfterDispose"] == 0
    assert step["localOnly"] == {"githubCalls": 0, "noticeCount": 0, "rowCount": 4}


def test_review_regressions_pagination_cold_load_deep_link_errors_filter_and_id_cap(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "regressions A1-A7: Layer 1 pagination, cold-cache race, deep link & identities reset, cold POST errors, client filter pagination, 16-ID detail cap"
    ]
    # A1: Layer 1 ready page (`complete: true` + non-null `next_after`) exposes `hasMore: true`.
    assert step["layer1Pagination"] == {"nextAfter": "v1:gen-1:2", "hasMore": True}

    # A2 + A3: Cold-cache direct mount triggers one batch POST (zero aborts) and binds
    # `#contributor=gh:BobGH`. The tab is the one in view, so it asks as the reader's page.
    assert step["coldCacheDirectMount"] == {
        "totalPosts": 1,
        "abortedPosts": 0,
        "postSpeculative": False,
        "postOidCount": 2,
        "ghState": "current",
        "ghFreshness": "current",
        "ghError": None,
        "mergedRowIds": ["gh:AliceGH", "gh:BobGH"],
        "deepLinkSelected": "gh:BobGH",
    }
    assert step["reentrantRunProjection"] == {
        "invokedBatches": ["b", "abort"],
        "reentrantWinner": "b",
        "abortPoisonedError": None,
        "abortFreshness": "stale",
    }

    # A3: Fallback selection after filter change resets `identitiesExpanded` and avoids `include_identities=1`.
    assert step["fallbackIdentitiesReset"] == {
        "fallbackSelected": "gh:AliceGH",
        "fallbackIdentitiesExpanded": "false",
        "leakedAliceIdentities": False,
    }
    # A failed identities request leaves the disclosure saying so, with no skeleton.
    assert step["failedIdentities"] == {
        "loading": False,
        "note": "Git author identities are unavailable.",
        "items": 0,
    }

    # A4: Cold-cache POST HTTP 500 and HTTP 429 `too_many` errors stay quiet inline over
    # healthy local Git contributors (Tier 1 -> Cloud Status health), and surface inline with
    # Retry when there are no local rows to show (Tier 2).
    assert step["coldPostErrors"]["http500"]["show"] is False
    assert step["coldPostErrors"]["http500Health"]["level"] == "degraded"
    assert step["coldPostErrors"]["http429"]["show"] is False
    assert step["coldPostErrors"]["http429Health"]["level"] == "degraded"
    assert step["coldPostErrors"]["emptyHttp500"]["show"] is True
    assert step["coldPostErrors"]["emptyHttp500"]["severity"] == "error"
    assert step["coldPostErrors"]["emptyHttp500"]["actionLabel"] == "Retry"
    assert step["coldPostErrors"]["emptyHttp429"]["show"] is True
    assert step["coldPostErrors"]["emptyHttp429"]["severity"] == "warning"
    assert step["coldPostErrors"]["emptyHttp429"]["actionLabel"] == "Retry"

    # A5: Client-filtered `@login` search with `hasMore: true` never shows "0 of 0".
    assert step["clientFilterPagination"]["modelPagination"] == {
        "hasMore": True,
        "nextAfter": "v1:gen-1:2",
        "loadedCount": 0,
        "totalMatching": 60,
        "scannedCount": 2,
        "clientFiltered": True,
    }
    assert step["clientFilterPagination"]["emptyText"] == (
        'No matches for "@zaradev" in the first 2 loaded contributors.'
    )
    assert step["clientFilterPagination"]["paginationText"] == (
        "Showing 0 matches across first 2 of 60 contributors"
    )

    # A7: Merged contributors with > 16 historical emails cap `/api/git/contributor` IDs at 16.
    assert step["detailIdCap"] == {
        "mergedGitIdsTotal": 20,
        "topGitId": "git:000000000020",
        "cappedLength": 16,
        "allRequestsWithinCap": True,
        "finalRequestedIdCount": 16,
        "requestedTopId": "git:000000000020",
    }


def test_contributors_timeline_30d_non_duplicate_ticks_and_aligned_sparkline_guides(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "timeline axes: 30d non-duplicate day ticks, multi-month bucket_step, and aligned per-row sparkline guides"
    ]
    w30 = step["window30d"]
    assert w30["caption"] == "Commits per day · Last 30d"
    assert w30["startLabel"] == "Dec 1"
    assert w30["endLabel"] == "Dec 30"
    assert w30["startDiffersFromEnd"] is True
    assert w30["tickCounts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert w30["allDensitiesUnique"] is True

    two_m = step["twoMonthAll"]
    assert two_m["bucketStep"] == 2
    assert two_m["caption"] == "Commits per 2 months · All time"
    assert two_m["firstTooltip"] == "Jan – Feb 2020 · 4 commits (2 authors)"

    dom = step["domCheck"]
    assert dom["caption"] == "Commits per day · Last 30d"
    assert dom["aggGuideCount"] >= 7
    assert dom["guidesMatchRowSparkline"] is True


def test_contributor_aliases_override_precedence_and_deduped_summary(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["contributor_aliases override precedence and deduplicated summary tallies"]
    assert step["mergedIds"] == ["gh:OctoAlice", "gh:dependabot[bot]"]
    assert step["aliceMergedCommits"] == 10
    assert step["aliceMergedGitIds"] == [
        "git:aaaaaaaaaaaa",
        "git:bbbbbbbbbbbb",
        "git:cccccccccccc",
    ]
    assert step["dedupedSummary"] == {
        "contributorsTotal": 2,
        "contributorsActive30d": 2,
    }


def test_contributors_flicker_kill_preserves_loading_node(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mb-qdt9 Contributors flicker kill: loading node preserved across subscriber ticks"
    ]
    assert step["recreatedLoading"] == 0
    assert step["stylesheetRetrySucceeded"] is True


def test_a_row_is_unlinked_only_on_githubs_own_answer(
    steps: dict[str, dict[str, Any]],
) -> None:
    identities = steps[
        "pure model: multi-email GitHub merge, sorts, search, enrichment targets, profile, Overview merge"
    ]["identities"]
    assert identities["answered"]["rows"] == [
        "Alice Octocat: linked",
        "Bob Local: unlinked",
        "Dependabot: linked",
    ]
    # Not asked, being asked, held, failed, or no GitHub at all: nothing is known.
    for case in ("notAsked", "beingAsked", "heldWithNoneShown", "failedWithNoneShown"):
        assert all(row.endswith(": unknown") for row in identities[case]["rows"]), case
    assert all(row.endswith(": unknown") for row in identities["notOnGitHub"])
    assert "unlinked" in identities["profileLabel"]["unlinked"]
    assert "unlinked" not in identities["profileLabel"]["unknown"]

    # The mark is for an answer on its way: GitHub being asked about a row that lacks one.
    cases = [name for name, case in identities.items() if isinstance(case, dict) and "rows" in case]
    assert [name for name in cases if identities[name]["onTheirWay"]] == ["beingAsked"]

    # A hold or a failure is said while no account is on screen, and not over one.
    assert {name: identities[name]["notice"] is not None for name in cases} == {
        "answered": False,
        "answeredWhileAsking": False,
        "notAsked": False,
        "beingAsked": False,
        "heldWithNoneShown": True,
        "heldWithSomeShown": False,
        "failedWithNoneShown": True,
    }
    for case in ("heldWithNoneShown", "failedWithNoneShown"):
        assert identities[case]["notice"].endswith("[Retry]"), case

    # A capped batch names the selected contributor's commit, which the cap had left out.
    selected = identities["cappedBatchWithSelection"][0]
    assert selected not in identities["cappedBatch"]
    assert len(identities["cappedBatchWithSelection"]) == len(identities["cappedBatch"])


@pytest.fixture(scope="module")
def stories() -> dict[str, Story]:
    """What the tab asks GitHub about its rows' accounts, story by story."""

    record = run_session(SESSION.name, "identities")
    # The recorded server's copy of the window a failed job backs off for and an absent
    # commit is remembered for, and of how long a profile stays fresh.
    assert record["freshnessWindowSeconds"] == FRESHNESS_WINDOW_S
    assert record["profileFreshSeconds"] == CONTRIBUTOR_PROFILES_TTL_S
    return {story["story"]: story["scenes"] for story in record["stories"]}


def _identities(scene: dict[str, Any]) -> list[str]:
    return [row for row in scene["rows"] if "@" in row or "[" in row]


def test_no_row_is_called_unlinked_before_github_says_so(stories: dict[str, Story]) -> None:
    for name, story in stories.items():
        bob_answered = False
        for scene in story:
            bob_answered = bob_answered or any(
                answered and "b0b0000" in targets for targets, answered in github_answers(scene)
            )
            unlinked = [row for row in scene["rows"] if "[Unlinked]" in row]
            # Only Bob's commit is on GitHub with no account; Fae's is not there at all.
            assert unlinked == (["Bob [Unlinked]"] if bob_answered else []), (name, scene["when"])


def test_the_mark_is_mounted_exactly_while_the_tab_waits_for_github(
    stories: dict[str, Story],
) -> None:
    for name, story in stories.items():
        mounted = [scene["identitiesOnTheirWay"] for scene in story]
        # It waits for an account some row lacks, until it gives up and its notice or
        # Cloud Status health reports the failure.
        waits = [
            waiting
            and len(_identities(scene)) < len(scene["rows"])
            and scene["notice"] is None
            and scene.get("health") is None
            for scene, waiting in zip(story, waits_for_github(story), strict=True)
        ]
        assert mounted == waits, name
    assert any(any(scene["identitiesOnTheirWay"] for scene in story) for story in stories.values())


def test_a_wait_with_no_account_on_screen_says_why_and_offers_retry(
    stories: dict[str, Story],
) -> None:
    for name, story in stories.items():
        for scene in story:
            last_read = next(
                (line for line in reversed(scene["asked"]) if " GET contributors -> " in line), ""
            )
            if scene["notice"] is not None:
                assert scene["notice"].endswith("[Retry]"), (name, scene["when"])
                assert _identities(scene) == [], (name, scene["when"])
                assert not scene["identitiesOnTheirWay"], (name, scene["when"])
            elif "held" in last_read:
                # A hold is said unless an account is already on screen.
                assert _identities(scene) != [], (name, scene["when"])
    failed = stories["a job fails: the tab says so, and asks again when the backoff lifts"]
    ceiling = stories["over the hourly ceiling: the tab says why it waits, and Retry asks"]
    assert failed[0]["notice"] is not None and ceiling[0]["notice"] is not None
    # Retry is the reader's own ask, which the ceiling does not hold.
    (retry,) = page_posts(ceiling[1])
    assert retry.body.get("retry") is True and retry.fate == "started"
    assert ceiling[1]["notice"] is None and "Alice @octo-alice" in ceiling[1]["rows"]


def test_the_tab_asks_again_when_a_failed_jobs_backoff_lifts(stories: dict[str, Story]) -> None:
    for name in (
        "a job fails: the tab says so, and asks again when the backoff lifts",
        "a server whose clock is behind: nothing is asked until its own hold lifts",
    ):
        failed, waiting, lifted = stories[name]
        (first,) = page_posts(failed)
        assert github_answers(failed) == [(first.body["sample_oids"], False)], name
        assert page_posts(waiting) == [], name
        again = page_posts(lifted)[0]
        assert (again.targets, again.fate) == (first.targets, "started"), name
        assert _identities(lifted) == ["Alice @octo-alice", "Bob [Unlinked]"], name
    # The page's clock alone does not lift a hold the server still names.
    behind = stories["a server whose clock is behind: nothing is asked until its own hold lifts"]
    assert any("held" in line for line in behind[1]["asked"])


# The one story with three askers of one account: the page's own ask for a stale profile,
# speculative wherever the tab is (`autoRefreshTargets`), the tab's, and the open
# profile's. The rules of one view's asks are not theirs; the story's own test holds them.
THREE_ASKERS = (
    "an hour on a profile is stale: the tab asks for that one account as a batch, "
    "which is no reader's choice"
)
# The one story whose reader leaves the tab and comes back within a scene, which is what
# lets a question be put again there; its own test holds what coming back asks.
COMES_BACK = "a commit not pushed yet is asked about once, and again when the reader comes back"


def test_a_hold_that_came_and_went_since_a_request_failed_is_not_missed(
    stories: dict[str, Story],
) -> None:
    stopped, retried, lifted = stories[
        "the tab's ask gets no answer, then Retry's job fails: "
        "the tab asks again when that backoff lifts"
    ]
    sent, lost = page_posts(stopped)
    assert (sent.fate, lost.fate) == ("on its way", "no answer")
    (retry,) = page_posts(retried)
    assert retry.body.get("retry") is True
    assert github_answers(retried) == [(retry.body["sample_oids"], False)]
    # The snapshot names no hold again, as it did when the request failed. The backoff
    # between the two is what makes the question due, though no ask of the tab's met it.
    again = page_posts(lifted)[0]
    assert (again.targets, again.fate) == (lost.targets, "started")
    assert "retry" not in again.body
    assert _identities(lifted) == ["Alice @octo-alice", "Bob [Unlinked]"]


def test_stories_ask_as_the_view_says_and_never_under_a_hold_or_twice(
    stories: dict[str, Story],
) -> None:
    for name, story in stories.items():
        assert_nothing_is_asked_under_a_hold(story)
        if name != THREE_ASKERS:
            assert_asks_follow_the_view(story)
            assert_one_answer_never_repeats_its_ask(story)
        if name not in (THREE_ASKERS, COMES_BACK):
            assert_a_question_is_put_once_until_something_changes(story)
    hidden, opened = stories[
        "behind another tab the ask is speculative, and in view it is the reader's page asking"
    ]
    (refused,) = page_posts(hidden)
    assert refused.body.get("speculative") is True and refused.fate == "not_due"
    # Refused without a word: the tab kept behind another says nothing of it.
    assert hidden["notice"] is None and not hidden["identitiesOnTheirWay"]
    asked = page_posts(opened)[0]
    assert (asked.targets, asked.fate) == (refused.targets, "started")


def test_an_ask_another_job_dropped_or_the_page_abandoned_is_sent_again(
    stories: dict[str, Story],
) -> None:
    for name, lost in (
        ("an ask that joins another page's job is sent again when that job ends", "joined"),
        ("an ask abandoned on its way is asked again", "abandoned"),
    ):
        posts = [post for scene in stories[name] for post in page_posts(scene)]
        dropped = next(post for post in posts if post.fate == lost)
        later = posts[posts.index(dropped) + 1 :]
        assert [post.fate for post in later if post.targets == dropped.targets] == ["started"], name
        assert _identities(stories[name][-1]) == ["Alice @octo-alice", "Bob [Unlinked]"], name


def test_an_ask_other_pages_jobs_keep_dropping_ends_as_a_job_that_never_ends_does(
    stories: dict[str, Story],
) -> None:
    *joining, after = stories[
        "other pages keep the repository busy: the tab's ask is sent again after each job, "
        "and the wait ends as it does for a job that never ends"
    ]
    waiting, spent, later = stories[
        "a job that never ends: the tab stops waiting, says so, and offers Retry"
    ]
    for scene in joining:
        # Sent once more for each job that dropped it, when a read has shown that job ended.
        assert [post.fate for post in page_posts(scene)] == ["on its way", "joined"]
    assert len({post.targets for scene in joining for post in page_posts(scene)}) == 1
    # Its polls are spent when one job's would be, and both waits surface identically via
    # Cloud Status health (Tier 1 stays quiet inline over rendered local Git contributors).
    assert joining[-1]["asked"][-1].split()[0] == spent["asked"][-1].split()[0]
    assert joining[-2]["notice"] is None and waiting["notice"] is None
    assert joining[-2].get("health") is None and waiting.get("health") is None
    assert joining[-1]["notice"] is None and spent["notice"] is None
    assert joining[-1].get("health") == spent.get("health")
    assert spent.get("health", "").startswith("offline:")
    # Nothing follows either: the ask stays asked, and recovery is the reader's.
    assert page_posts(after) == [] and later["asked"] == []
    assert after.get("health") == later.get("health") == spent.get("health")


def test_a_readers_refresh_that_joins_the_open_contributors_lookup_is_not_sent_again(
    stories: dict[str, Story],
) -> None:
    _answered, refreshed = stories[
        "a reader's Refresh joins the lookup of the contributor they have open, "
        "and is not sent again"
    ]
    chosen = [post for post in page_posts(refreshed) if post.body.get("selected") is True]
    # The lookup it joined reads what it asked for, so nothing of it is left to send.
    assert [post.fate for post in chosen] == ["joined"]
    assert [targets for targets, _ in github_answers(refreshed)].count(["octo-alice"]) == 1


def test_only_a_contributors_open_profile_says_a_reader_chose_them(
    stories: dict[str, Story],
) -> None:
    opened, answered = stories[THREE_ASKERS]
    asks = page_posts(opened)
    assert {post.targets for post in asks} == {json.dumps({"logins": ["octo-alice"]})}
    # The page's own ask, refused; the tab's, a batch though it names one account and no
    # commit; and her open profile's, the one a reader chose.
    assert [
        (post.body.get("speculative", False), post.body.get("selected", False), post.fate)
        for post in asks
    ] == [(True, False, "not_due"), (False, False, "started"), (False, True, "started")]
    assert page_posts(answered) == []


def test_a_commit_github_lacks_is_asked_about_once_until_a_reader_looks_again(
    stories: dict[str, Story],
) -> None:
    def queries_naming_fae(story: Story) -> int:
        return sum("fae0000" in targets for scene in story for targets, _ in github_answers(scene))

    slow = stories["GitHub is slow: no row is called unlinked before GitHub says so"]
    assert queries_naming_fae(slow) == 1
    assert slow[-1]["asked"] == [] and "Fae" in slow[-1]["rows"]

    answered, at_once, _aged, later = stories[
        "a commit not pushed yet is asked about once, and again when the reader comes back"
    ]
    # Coming back inside the server's window asks, and the server remembers its answer.
    assert [post.fate for post in page_posts(at_once)] == ["not_due"]
    assert github_answers(at_once) == [] and "Fae" in at_once["rows"]
    assert queries_naming_fae([answered, at_once]) == 1
    assert github_answers(later) == [(["fae0000"], True)]
    assert "Fae @octo-fae" in later["rows"]

    # A reader's Refresh does not wait for the window.
    refreshed = stories["a reader's Refresh asks about a commit pushed since at once"][-1]
    assert "Fae @octo-fae" in refreshed["rows"]


@pytest.fixture(scope="module")
def failures_record() -> dict[str, Any]:
    """The session's ``failures`` part, as it prints it."""

    return run_session(SESSION.name, "failures")


@pytest.fixture(scope="module")
def failures(failures_record: dict[str, Any]) -> dict[str, Story]:
    """What Overview's panel and the tab ask, on the page's one projection, when requests fail.

    The recorded server fails the session when a page asks without end, so a view that
    takes a failed request for its cue to ask again fails every test that reads this.
    """

    return {story["story"]: story["scenes"] for story in failures_record["stories"]}


def _unjudged(*scenes: dict[str, Any]) -> list[PagePost]:
    """The asks in *scenes* that the routes never judged."""

    return [post for scene in scenes for post in page_posts(scene) if post.fate in UNJUDGED]


def _is_the_tabs(post: PagePost) -> bool:
    """Whether the tab sent *post*: Fae is its row alone, and Overview lists the other two."""

    return any(oid.startswith("fae") for oid in post.body.get("sample_oids", []))


def test_neither_view_asks_again_when_its_request_fails(failures: dict[str, Story]) -> None:
    for name, story in failures.items():
        asked = Counter(post.targets for post in _unjudged(*story))
        # Each view's question is its own, and is put once however its request ends.
        assert asked and set(asked.values()) == {1}, (name, asked)
        assert len(asked) <= 2, (name, asked)
        assert_a_question_is_put_once_until_something_changes(story)
        # The view in front asks as the reader's page and the other speculatively.
        for scene in story:
            for post in page_posts(scene):
                in_front = _is_the_tabs(post) is scene["inView"]
                assert (post.body.get("speculative") is True) is (not in_front), (name, post)
        assert _identities(story[-1]) == ["Alice @octo-alice", "Bob [Unlinked]"], name


def test_a_server_that_stops_costs_each_view_one_request(failures: dict[str, Story]) -> None:
    asking = failures["the server stops as Overview asks: each view's ask fails once"]
    running = failures["the server stops while a job runs: each view's request fails once"]
    for story in (asking, running):
        *_before, stopped, later, _back = story
        # Tier 1 suppresses the inline banner over rendered local Git rows and reports
        # disconnection to Cloud Status; nothing is requested until someone acts.
        assert stopped["notice"] is None
        assert stopped.get("health", "").startswith("offline:")
        assert later["asked"] == [] and later.get("health") == stopped.get("health")
        assert not later["identitiesOnTheirWay"]
    # Overview's ask, and the tab's, which Overview's failure made way for.
    assert (len(lost_reads(asking[1])), len(_unjudged(asking[1]))) == (0, 2)
    # The read of the job Overview's ask started, and the ask the tab then made.
    assert (len(lost_reads(running[2])), len(_unjudged(running[2]))) == (1, 1)


def test_a_hold_that_lifts_with_no_server_is_asked_about_once_by_each_view(
    failures: dict[str, Story],
) -> None:
    gone = failures[
        "no server answers when a hold lifts: each view asks once, then the page only reads"
    ]
    proxied = failures[
        "a proxy answers HTTP 500 when a hold lifts: each view asks once, then the page only reads"
    ]
    # Aborted with nothing in its place, which no request of the page is today: the
    # projection calls that end `aborted`, not `superseded`, and a view leaves its question
    # asked. Taken for an ask another had overtaken, each view put it again as it heard,
    # without end (mb-euc2).
    aborted = failures[
        "requests are aborted when a hold lifts: each view asks once, then the page only reads"
    ]
    for story in (gone, proxied, aborted):
        _opened, lifted, waiting, answered = story
        assert len(_unjudged(lifted)) == 2 and len(lost_reads(lifted)) == 1
        # While nothing answers, the page only reads, and waits longer before each read.
        assert len(lost_reads(waiting)) == len(waiting["asked"]) > 1
        read_at = lost_reads(lifted) + lost_reads(waiting)
        waits = [later - earlier for earlier, later in pairwise(read_at)]
        assert all(longer > wait for wait, longer in pairwise(waits)), waits
        # A read that is answered names no hold, so the views ask again.
        assert [post.fate for post in page_posts(answered)] == ["started", "started"]
    # A request that fails is a request that fails, whatever it met on its way.
    how = re.compile(r" (?:gets no answer|-> HTTP 500|is aborted)$")
    told = [[how.sub(" fails", line) for line in scene["asked"]] for scene in gone]
    for story in (proxied, aborted):
        assert [[how.sub(" fails", line) for line in scene["asked"]] for scene in story] == told


def test_routes_that_raise_are_asked_once_by_each_view(failures: dict[str, Story]) -> None:
    opened, later, _back = failures[
        "the routes raise: the page takes the server's plugin_error for an answer"
    ]
    assert [post.fate for post in _unjudged(opened)] == ["plugin_error", "plugin_error"]
    assert later["asked"] == []


def test_a_view_that_cannot_repaint_is_told_of_once_and_its_ask_forgotten(
    failures_record: dict[str, Any],
) -> None:
    told = failures_record["aViewThatCannotRepaint"]
    # A reader's Retry overtook the view's ask, so the view was revisited, once.
    assert [line.split(" ", 1)[1] for line in told["overtaken"][1:]] == [
        'POST {"sample_oids":["a11ce00","b0b0000"]} is on its way',
        'POST {"sample_oids":["a11ce00","b0b0000"],"retry":true} -> started',
        'POST {"sample_oids":["a11ce00","b0b0000"]} is abandoned before it arrives',
    ]
    assert told["revisits"] == 1
    # What its repaint threw is said, once, where it would otherwise be nobody's: a
    # rejection nothing handles ends the session before it prints anything.
    (said,) = told["said"]
    assert said.endswith("the view cannot repaint")
    # The ask is forgotten whatever the view did, so its question can be put again.
    (again,) = told["putAgain"]
    assert again.endswith('POST {"sample_oids":["a11ce00","b0b0000"]} -> not_due')


@pytest.fixture(scope="module")
def reader() -> dict[str, Story]:
    """What a reader's Refresh, Retry and reset of saved data do to the tab's question."""

    record = run_session(SESSION.name, "reader")
    return {story["story"]: story["scenes"] for story in record["stories"]}


def test_the_readers_stories_keep_the_rules_every_story_keeps(reader: dict[str, Story]) -> None:
    for story in reader.values():
        assert_nothing_is_asked_under_a_hold(story)
        assert_asks_follow_the_view(story)
        assert_one_answer_never_repeats_its_ask(story)
        assert_a_question_is_put_once_until_something_changes(story)


def _standing(scene: dict[str, Any]) -> list[PagePost]:
    """The tab's own asks in *scene*: those no reader's Refresh, Retry or profile sent."""

    return [
        post
        for post in page_posts(scene)
        if post.body.get("retry") is not True and post.body.get("selected") is not True
    ]


def _batch_asks(scene: dict[str, Any]) -> list[PagePost]:
    """A reader's Refresh or Retry of the tab's rows in *scene*, the open profile's apart."""

    return [
        post
        for post in page_posts(scene)
        if post.body.get("retry") is True and post.body.get("selected") is not True
    ]


def test_a_readers_refresh_has_the_tab_ask_again_about_rows_past_its_first_batch(
    reader: dict[str, Story],
) -> None:
    answered, lacked, pushed, refreshed, again = reader[
        "a commit past the first batch is pushed: the reader's Refresh has the tab ask about "
        "it again"
    ]
    # The tab asks about its first batch of rows, then about the two rows past it, whose
    # commits GitHub does not have, and then about nothing, whatever is pushed since.
    first, past = _standing(answered)
    assert (first.fate, past.fate) == ("started", "started")
    assert not set(past.body["sample_oids"]) & set(first.body["sample_oids"])
    assert lacked["rowsPastTheFirstBatch"] == ["Uma", "Val"]
    assert page_posts(lacked) == [] and page_posts(pushed) == []
    assert pushed["rowsPastTheFirstBatch"] == ["Uma", "Val"]

    # The reader's Refresh names the first batch and nothing past it. Answered, it has the
    # tab put the question it could not name again, which the server now takes.
    (refresh,) = _batch_asks(refreshed)
    assert refresh.body["sample_oids"] == first.body["sample_oids"]
    assert [(post.targets, post.fate) for post in _standing(refreshed)] == [
        (past.targets, "started")
    ]
    assert again["rowsPastTheFirstBatch"] == ["Uma @octo-uma", "Val"]
    # What is left to ask about is another question, put once.
    (rest,) = _standing(again)
    assert set(rest.body["sample_oids"]) < set(past.body["sample_oids"])


def test_a_question_the_refreshs_answer_changed_is_put_once(reader: dict[str, Story]) -> None:
    answered, refreshed = reader[
        "the Refresh's own answer changes what the tab lacks: the question that follows is put once"
    ]
    # A row of the first batch lacked its commit too, so the question that stood named it
    # with the rows past the batch.
    first, stood = _standing(answered)
    in_batch = set(stood.body["sample_oids"]) & set(first.body["sample_oids"])
    assert (
        len(in_batch) == 1 and answered["firstBatchAnswered"] == len(first.body["sample_oids"]) - 1
    )
    # The Refresh's answer has that row's account, so the tab's question is another by the
    # time the page has it, and is put as the answer lands. Forgotten after that as the
    # question that stood is, it would be put a second time.
    (refresh,) = _batch_asks(refreshed)
    assert refresh.fate == "started"
    (follows,) = _standing(refreshed)
    assert set(follows.body["sample_oids"]) == set(stood.body["sample_oids"]) - in_batch
    assert refreshed["firstBatchAnswered"] == len(first.body["sample_oids"])


def test_a_refresh_that_named_every_row_the_tab_lacks_is_followed_by_no_question(
    stories: dict[str, Story],
) -> None:
    answered, refreshed = stories[
        "a reader's Refresh joins the lookup of the contributor they have open, "
        "and is not sent again"
    ]
    # Fae's commit is the one the tab still lacks, and its question about it stands.
    (stood,) = _standing(answered)[1:]
    assert answered["rows"][-1] == "Fae" and refreshed["rows"][-1] == "Fae"
    # The Refresh asked GitHub about that commit itself, so the tab's question is not put
    # again behind it: only a question naming what a Refresh could not is.
    (refresh,) = _batch_asks(refreshed)
    assert set(stood.body["sample_oids"]) <= set(refresh.body["sample_oids"])
    assert _standing(refreshed) == []


def test_a_refresh_that_fails_leaves_the_tabs_question_asked(reader: dict[str, Story]) -> None:
    answered, stopped, back = reader[
        "a Refresh that gets no answer leaves the tab's question asked, and the next one is "
        "answered"
    ]
    _first, past = _standing(answered)
    # The Refresh is one request that fails, and nothing follows it for a whole freshness
    # window: forgetting the question there would send it after every failure.
    (lost,) = _batch_asks(stopped)
    assert lost.fate == "no answer"
    assert _standing(stopped) == []
    assert stopped["rowsPastTheFirstBatch"] == ["Uma", "Val"]
    # The next Refresh is answered, and only then is the question put again.
    (refresh,) = _batch_asks(back)
    assert refresh.fate == "started"
    again, *_rest = _standing(back)
    assert (again.targets, again.fate) == (past.targets, "started")
    assert back["rowsPastTheFirstBatch"] == ["Uma @octo-uma", "Val"]


def test_a_retry_leaves_the_tabs_question_asked(reader: dict[str, Story]) -> None:
    stopped, retried, later = reader[
        "the tab's ask gets no answer, and Retry's finds nothing new: the tab's question "
        "stays asked"
    ]
    lost = _standing(stopped)[-1]
    assert lost.fate == "no answer"
    # Tier 1 suppresses the inline banner over rendered local Git rows and reports
    # disconnection to Cloud Status; header Refresh asks GitHub again with retry=True.
    assert stopped["notice"] is None
    assert stopped.get("health", "").startswith("offline:")
    # Refresh asks GitHub about the same commit, which it still lacks. Nothing the server
    # says has changed, so the tab's own question, the same one, is not put again.
    (retry,) = page_posts(retried)
    assert (retry.targets, retry.body.get("retry"), retry.fate) == (lost.targets, True, "started")
    assert github_answers(retried) == [(retry.body["sample_oids"], True)]
    assert retried["rows"] == ["Fae"] and retried["notice"] is None
    assert retried.get("health") is None
    assert page_posts(later) == [] and later["rows"] == ["Fae"]


def test_a_reset_of_saved_data_has_the_tab_ask_again(reader: dict[str, Story]) -> None:
    lacked, pushed, reset = reader[
        "saved GitHub data is reset: the tab asks again about a commit GitHub lacked"
    ]
    (first,) = page_posts(lacked)
    assert first.fate == "started" and lacked["rows"] == ["Fae"]
    assert page_posts(pushed) == [] and pushed["rows"] == ["Fae"]
    # The reset leaves the server nothing of its answers, and the tab its question to put
    # again: the same one, which no answer would otherwise change.
    assert reset["asked"][0].endswith("POST cache-clear -> cleared")
    (again,) = page_posts(reset)
    assert (again.targets, again.fate) == (first.targets, "started")
    assert reset["rows"] == ["Fae @octo-fae"]
