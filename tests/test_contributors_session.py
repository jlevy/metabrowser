"""Contributors (`C`) folder view, contributor identity unification, and profile panel invariants.

``tests/dom/contributors-session.js`` runs the production
``builtin_plugins/folder/contributors-model.js``,
``builtin_plugins/folder/contributors-view.js``,
``builtin_plugins/folder/repo-pulse-panel.js``, and
``static/plugin-sdk-views.js`` browserlessly, and
``tests/golden/cli-ui-contributors.tryscript.md`` pins its record. Its ``identities``
part tells what the tab asks GitHub about its rows' accounts, as stories against
``tests/dom/contributors-recorded-server.js``.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.contributors import ContributorsEnvelope
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.mirror_refresh import FRESHNESS_WINDOW_S
from tests.contributor_identity_stories import (
    Story,
    assert_asks_follow_the_view,
    assert_nothing_is_asked_under_a_hold,
    assert_one_answer_never_repeats_its_ask,
    github_answers,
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

    # A4: Cold-cache POST HTTP 500 and HTTP 429 `too_many` errors surface `githubNotice` with Retry.
    assert step["coldPostErrors"]["http500"]["show"] is True
    assert step["coldPostErrors"]["http500"]["severity"] == "error"
    assert step["coldPostErrors"]["http500"]["actionLabel"] == "Retry"
    assert step["coldPostErrors"]["http429"]["show"] is True
    assert step["coldPostErrors"]["http429"]["severity"] == "warning"
    assert step["coldPostErrors"]["http429"]["actionLabel"] == "Retry"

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
    # commit is remembered for.
    assert record["freshnessWindowSeconds"] == FRESHNESS_WINDOW_S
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
        assert mounted == waits_for_github(story), name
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


def test_stories_ask_as_the_view_says_and_never_under_a_hold_or_twice(
    stories: dict[str, Story],
) -> None:
    for story in stories.values():
        assert_asks_follow_the_view(story)
        assert_nothing_is_asked_under_a_hold(story)
        assert_one_answer_never_repeats_its_ask(story)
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
