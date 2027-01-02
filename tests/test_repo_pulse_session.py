"""Root header repository standing, shared pulse projections, and Repository Pulse panel invariants.

``tests/dom/repo-pulse-session.js`` runs the production ``static/view-header.js``,
``static/plugin-sdk-views.js``, ``builtin_plugins/folder/overview-registry.js``, and
``builtin_plugins/folder/repo-pulse-panel.js`` browserlessly, and
``tests/golden/cli-ui-repo-pulse.tryscript.md`` pins its record.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from metabrowser.builtin_plugins.github.repo_metadata import RepoMetadataEnvelope
from tests.contributor_identity_stories import (
    assert_a_question_is_put_once_until_something_changes,
    assert_asks_follow_the_view,
    assert_nothing_is_asked_under_a_hold,
    assert_one_answer_never_repeats_its_ask,
    github_answers,
    page_posts,
)
from tests.golden_harness import run_session
from tests.js_literal_extract import extract_last_refresh_literals
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "repo-pulse-session.js"
SESSION_TIMEOUT_S = 30


def test_repo_pulse_session_refresh_stamps_match_backend_contract() -> None:
    stamps = extract_last_refresh_literals(SESSION)
    assert stamps, "expected at least one last_refresh fixture in repo-pulse-session.js"
    for stamp in stamps:
        validated = PullRefreshStamp.model_validate(stamp)
        assert validated.outcome
    assert "last_refresh" in RepoMetadataEnvelope.__annotations__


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


def test_root_header_standing_model_and_provisional_honesty(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["root header describeRepoStanding and compact counts"]
    assert step["githubRootCheck"] == {"root": True, "subfolder": False, "none": False}
    assert step["compactSamples"][0] == [0, "0"]
    assert step["compactSamples"][-1] == [1250000, "1.3M"]
    ready = step["ready"]
    assert ready["mode"] == "ready"
    assert len(ready["counters"]) == 3
    assert ready["forkParent"]["url"].startswith("https://")
    assert ready["license"]["href"].startswith("/")
    assert step["unsafeAndFailure"]["forkUrl"] is None
    assert step["unsafeAndFailure"]["licenseSpdx"] is None
    # Loading only while the caller says its request is in flight, never from absence.
    assert step["provisionalModes"]["pendingCold"] == "pending"
    assert step["provisionalModes"]["absentIdle"] == "quiet"
    assert step["provisionalModes"]["absentHeld"] == "quiet"
    assert step["provisionalModes"]["pendingCounters"] == 0
    assert step["provisionalModes"]["quietCounters"] == 0
    assert step["provisionalModes"]["hiddenLocal"] == "hidden"
    assert step["renderedContainsSvgAndSummaryNumber"] is True


def test_panel_order_and_describe_repo_pulse_across_local_and_github(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["panel order and pure describeRepoPulse (local Git vs GitHub)"]
    assert step["ordered"] == [
        "repo.pulse",
        "repo.recent-activity",
        "folder.file-overview",
        "folder.readme",
    ]
    assert step["rejectedOrder"] is True
    assert len(step["communityFiles"]) == 4
    local = step["local"]
    assert local["state"] == "ready"
    assert local["showAllCommits"] is True
    assert local["metadataNotice"] is False
    github = step["github"]
    assert github["hasRail"] is True
    assert github["fallbackRecentReleaseTags"] == ["v1.2.0"]
    assert github["fallbackReleasesTotal"] == 3
    assert [r["tagName"] for r in github["multiRecentReleases"]] == [
        "v1.2.0",
        "v1.1.0",
        "v1.0.0",
        "v0.9.0-rc.1",
    ]
    assert github["multiRecentReleases"][3]["isPrerelease"] is True
    assert all(r["hasPublishedEpoch"] for r in github["multiRecentReleases"])
    assert github["multiLatestMatchesFirst"] is True
    assert github["multiReleasesTotal"] == 8
    assert "releases:3:/view/#pulse-releases" in github["counts"]
    assert "pulls:2:/pulls" in github["counts"]
    assert "issues:5:/issues" in github["counts"]
    assert github["recentKinds"][0] == "pull:/pull/41"
    assert "release:/view/#pulse-releases" in github["recentKinds"]
    assert step["failureNotice"] == {
        "showNotice": False,
        "level": "offline",
        "summary": "Could not reach GitHub.",
        "withoutLocalShow": True,
        "withoutLocalAction": "Retry",
    }
    assert github["homepage"]["url"].startswith("https://")
    assert step["signedOutNotice"] is False


def test_live_projections_idempotent_repaint_image_preservation_and_plain_folder(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "live shared projections, polling, idempotent repaint, image preservation, pin switch, plain folder"
    ]
    assert step["sharedNoDuplicatePost"] is True
    assert step["initialGetBeforeAutoPost"] is True
    assert step["gitPulsePolledToReady"] is True
    assert step["idempotentSameRevisionDelta"] == 0
    assert step["standingContains124kBefore"] is True
    assert step["standingContains125kAfter"] is True
    assert step["avatarImgPreserved"] is True
    assert step["repoStillCachedAfterPin"] == 12500
    assert step["contributorEvictedAfterPin"] is True
    assert step["pulseRefetchedAfterPin"] is True
    assert step["metaNotRefetchedAfterPin"] is True
    assert step["subfolderResolved"] is None
    assert step["plainFolderResolved"] is None
    assert step["plainFolderExtraRequests"] == 0


def test_pin_changed_409_does_not_loop_and_deduplicates_events(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "A1: 409 pin_changed stops unbounded fetch loop and deduplicates pin-changed events"
    ]
    assert step["requestsAfterInitial409"] == 1
    assert step["requestsAfterDuplicateEvent"] == 1
    assert step["hasChangedFlag"] is True
    assert step["renderedErrorWithoutLoading"] is True
    assert step["errorHasRetryButton"] is False
    assert step["duplicatePinInvalidationNotifications"] == 0


def test_repo_metadata_refresh_wakes_on_idle_cancel_mid_poll(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "A2: repo-metadata refresh() wakes on cancelWork() during poll sleep and next refresh succeeds"
    ]
    assert step["firstOutcome"] == "settled"
    assert step["secondOutcome"] == "settled"
    assert step["starsAfterSecondRefresh"] == 250
    assert step["freshnessAfterSecondRefresh"] == "current"


def test_on_idle_and_reacquire_resumes_all_three_unsettled_states(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "A3: onIdle()/re-acquire handles aborted read, mid-poll indexing/refreshing, and aborted cold POST"
    ]
    assert step["sub1Settled"] == {
        "calls": 2,
        "freshnessOnReacquire": "pending",
        "freshnessAfterSettled": "current",
        "commits": 10,
    }
    assert step["sub2Resumed"] == {
        "idlePollsWhileAway": {"git": 1, "meta": 1},
        "gitStateAfterReturn": "ready",
        "metaStarsAfterReturn": 777,
    }
    assert step["sub3Recovered"] == {"postAttempts": 2, "starsAfterReturn": 999}


def test_http_500_surfaces_error_retry_and_quiet_standing_fallback(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "A4: HTTP 500 surfaces error+Retry on Repository Pulse and quiet fallback on standing, recovering on retry"
    ]
    assert step["during500"] == {
        "standingMode": "quiet",
        "hasLoadingSkeleton": False,
        "hasPulseError": True,
        "pulseRetryText": "Retry",
        "hasMetaNotice": True,
        "metaRetryText": "Retry",
    }
    assert step["afterRecovery"] == {
        "standingMode": "ready",
        "standingHas124k": True,
        "hasPulseError": False,
        "hasMetaNotice": False,
        "hasCommitsBtn": True,
    }


def test_topic_cap_treemap_refresh_href_tally_and_row_replacement(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "A5-A9: topic cap, Treemap standing refresh & coalescing, href/tally/openCount hygiene, row replacement"
    ]
    assert step["a7"] == {
        "latestCommitFallbackHref": "/commit/deadbeefdeadbeefdeadbeefdeadbeefdeadbeef",
        "contributorFallbackHref": "/view/#contributor=git%3Au1",
        "safePullHrefsOnly": ["/pull/4"],
        "openPullsOmittedWithoutStanding": True,
        "contributorsHeadingHasTally": True,
        "activityHeadingHasTally": False,
    }
    assert step["a5"] == {
        "totalTopicChipsRendered": 7,
        "moreChipText": "+4 more",
        "moreChipTip": "topic-7, topic-8, topic-9, topic-10",
    }
    assert step["a6"] == {
        "standingBefore124k": True,
        "standingAfter125k": True,
        "vcRefreshOutcome": True,
        "treemapRefreshes": 2,
        "postsAfterTreemapOnlyRefresh": 1,
        "coalescedAddedOnePost": True,
    }
    assert step["a9"] == {
        "rowOrderIds": ["git:u1", "git:u2"],
        "secondContributorImgPreserved": True,
    }


def test_unsettled_refresh_failure_and_max_polls_exhaustion(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "B1-B2: failed refresh on unsettled snapshots preserves Retry/quiet fallback and maxPolls fails cleanly"
    ]
    assert step["afterRetryStill500"] == {
        "calls": {"git": 2, "metaGet": 1, "metaPost": 2},
        "pulseFreshness": "stale",
        "pulseErrorHas500": True,
        "metaFreshness": "stale",
        "metaErrorHas500": True,
        "standingMode": "quiet",
        "hasMetaNotice": True,
        "metaRetryText": "Retry",
        "hasLoadingSkeleton": False,
        "hasPulseError": True,
        "pulseRetryText": "Retry",
    }
    assert step["afterRefreshPoll500"] == {
        "calls": {"git": 3, "metaGet": 2, "metaPost": 3},
        "metaFreshness": "stale",
        "metaErrorHas500": True,
        "standingMode": "quiet",
        "hasMetaNotice": True,
        "metaRetryText": "Retry",
    }
    assert step["afterMaxPolls"] == {
        "calls": {"git": 3, "metaGet": 3, "metaPost": 0},
        "pulseFreshness": "error",
        "pulseErrorTimedOut": True,
        "metaFreshness": "error",
        "metaErrorTimedOut": True,
        "standingMode": "quiet",
        "hasLoadingSkeleton": False,
        "hasPulseError": True,
        "pulseRetryText": "Retry",
        "hasMetaNotice": True,
        "metaRetryText": "Retry",
    }
    assert step["afterRefreshMaxPolls"] == {
        "calls": {"git": 3, "metaGet": 5, "metaPost": 1},
        "metaFreshness": "stale",
        "metaErrorTimedOut": True,
        "standingMode": "quiet",
        "hasMetaNotice": True,
        "metaRetryText": "Retry",
    }


def test_shared_timeline_captions_responsive_ticks_and_overview_dom(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "shared pulse-timeline-chart: describeBucketUnit, responsive pickAxisTicks, and Overview timeline DOM"
    ]
    assert step["captions"] == {
        "h24": "Commits per hour · Last 24h (UTC)",
        "d7": "Commits per day · Last 7d",
        "d30": "Commits per day · Last 30d",
        "w90d": "Commits per week · Last 90d",
        "w1y": "Commits per week · Last 1y",
        "m1All": "Commits per month · All time",
        "m2All": "Commits per 2 months · All time",
        "m3All": "Commits per quarter · All time",
        "m6All": "Commits per 6 months · All time",
        "inferredQuarter": "Commits per quarter · All time",
        "inferredTwoMonth": "Commits per 2 months · All time",
    }
    assert step["ticks24h"]["counts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert step["ticks24h"]["mediumLabels"] == ["00:00", "06:00", "12:00", "18:00", "23:00"]
    assert step["ticks24h"]["allUnique"] is True
    assert step["ticks7d"]["counts"] == {"narrow": 3, "medium": 4, "wide": 7}
    assert step["ticks7d"]["allUnique"] is True
    assert step["ticks30dSameMonth"]["counts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert step["ticks30dSameMonth"]["allUnique"] is True
    assert step["ticks1y"]["counts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert step["ticks1y"]["allUnique"] is True
    assert step["ticksQuarters"]["counts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert step["ticksQuarters"]["allUnique"] is True
    dom = step["overviewDom"]
    assert dom["caption"] == "Commits per quarter · All time"
    assert dom["sparkBucketsVar"] == "20"
    assert dom["tickCount"] >= 7
    assert dom["firstTick"]["align"] == "start"
    assert dom["lastTick"]["align"] == "end"


def test_shared_kpi_strip_and_digest_rows_overview_navigation_and_identity(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "shared pulse-kpi-strip and pulse-digest-rows: Overview KPI navigation and alias identity normalization"
    ]
    assert step["aliasNormalized"] == {
        "id": "gh:OctoAlice",
        "name": "Alice Octocat",
        "login": "OctoAlice",
        "avatarUrl": "https://avatars.githubusercontent.com/u/1?s=40",
        "isBot": False,
    }
    assert step["deduped"] == {
        "active": 2,
        "total": 4,
        "mergedWindowDuplicates": 1,
        "mergedTotalDuplicates": 1,
    }
    assert step["fallbackTopContributors"] == {
        "total": 3,
        "rows": [
            {
                "id": "gh:OctoAlice",
                "name": "Alice Octocat",
                "login": "OctoAlice",
                "commits": 12,
                "sharePct": 60,
                "barPct": 100,
                "lastActiveAt": "2026-12-20T12:00:00Z",
            },
            {
                "id": "git:cccccccccccc",
                "name": "Bob Local",
                "login": None,
                "commits": 8,
                "sharePct": 40,
                "barPct": 67,
                "lastActiveAt": "2026-12-17T08:00:00Z",
            },
        ],
    }
    assert step["hasCompactStripClass"] is True
    assert step["standaloneHasClasses"] is True
    keys = [c["key"] for c in step["kpiCards"]]
    assert keys == ["commits", "contributors", "pulls", "issues", "branches", "releases"]
    # Branches and Releases are separate KPI boxes, never bundled together.
    by_key = {c["key"]: c for c in step["kpiCards"]}
    assert by_key["branches"]["href"] == "/view/#pulse-refs"
    assert by_key["releases"]["href"] == "/view/#pulse-releases"
    assert by_key["contributors"]["href"] == "/view/#contributors"
    assert by_key["contributors"]["value"] == "4"
    assert step["openedNav"] == [
        {"route": "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
        {"target": {"path": ""}, "opts": {"viewId": "contributors"}},
        {"route": "/pulls"},
        {"target": {"path": "", "fragment": "pulse-refs"}, "opts": {"viewId": "pulse"}},
        {"target": {"path": "", "fragment": "pulse-releases"}, "opts": {"viewId": "pulse"}},
    ]
    assert step["fallbackRecentActor"] == "Alice Octocat"
    assert step["fallbackRecentActorTip"] == "Alice Octocat (@OctoAlice)"
    assert step["fallbackRecentAvatar"] == "https://avatars.githubusercontent.com/u/1?s=40"


def test_stacked_commit_bars_grouping_scaling_and_overview_compact_chart(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "stacked per-commit bars: assignCommitGroups, PR/stack hierarchy, scaling, and Overview compact chart + graceful fallback"
    ]
    assert step["eligibility"] == {
        "readyBounded": True,
        "atCap200": True,
        "overCap201": False,
        "zeroCommits": False,
        "shallow": False,
        "truncated": False,
        "indexing": False,
    }
    summary = step["assignedSummary"]
    assert summary["caption"] == "8 commits · additions / deletions / merges · Last 30d"
    assert summary["stats"] == {
        "totalCommits": 8,
        "mergeCount": 1,
        "totalAdditions": 5043,
        "totalDeletions": 1023,
    }
    bars = {b["shortOid"]: b for b in summary["bars"]}
    # Log-balanced scaling keeps a 15-line commit clearly visible beside a 5,000-line commit.
    assert bars["1111111"]["totalHeightPct"] >= 25
    assert bars["2222222"]["totalHeightPct"] == 100
    assert bars["2222222"]["addPctOfBar"] == 80 and bars["2222222"]["delPctOfBar"] == 20
    assert bars["3333333"]["addPctOfBar"] == 100 and bars["3333333"]["delPctOfBar"] == 0
    assert bars["4444444"]["addPctOfBar"] == 0 and bars["4444444"]["delPctOfBar"] == 100
    assert bars["5555555"]["addPctOfBar"] == 92 and bars["5555555"]["delPctOfBar"] == 8
    assert bars["6666666"]["barKind"] == "empty" and bars["6666666"]["totalHeightPct"] == 12
    assert bars["8888888"]["barKind"] == "merge" and bars["8888888"]["totalHeightPct"] == 40
    assert bars["8888888"]["prNumber"] == 12 and bars["8888888"]["stackNumber"] == 3
    assert bars["1111111"]["authorName"] == "Alice Octocat"
    assert bars["1111111"]["authorLogin"] == "OctoAlice"
    assert bars["9999999"]["prNumber"] == 99 and bars["9999999"]["prFromCatalog"] is False
    assert summary["prBrackets"] == [
        {
            "number": 11,
            "label": "#11",
            "startIndex": 0,
            "endIndex": 1,
            "fromCatalog": True,
            "linkable": True,
            "stackNumber": 3,
        },
        {
            "number": 12,
            "label": "#12",
            "startIndex": 2,
            "endIndex": 2,
            "fromCatalog": True,
            "linkable": True,
            "stackNumber": 3,
        },
        {
            "number": 13,
            "label": "#13",
            "startIndex": 3,
            "endIndex": 3,
            "fromCatalog": True,
            "linkable": True,
            "stackNumber": None,
        },
        {
            "number": 99,
            "label": "#99",
            "startIndex": 7,
            "endIndex": 7,
            "fromCatalog": False,
            "linkable": True,
            "stackNumber": None,
        },
    ]
    assert summary["stackBrackets"] == [
        {
            "number": 3,
            "label": "Stack #3",
            "startIndex": 0,
            "endIndex": 2,
            "linkable": True,
            "pullNumbers": [11, 12],
        }
    ]
    assert step["degraded"] == {
        "overCap": {"available": False, "mode": "bucketed", "reason": "over_cap"},
        "shallow": {"available": False, "mode": "bucketed", "reason": "shallow"},
        "indexing": {"available": False, "mode": "bucketed", "reason": "indexing"},
        "empty": {"available": False, "mode": "bucketed", "reason": None},
    }
    ov = step["overviewCompactDom"]
    assert ov["polledToReady"] is True
    assert ov["barCount"] == 8
    assert ov["mergeSegCount"] == 1
    assert ov["emptySegCount"] == 1
    assert ov["bracketCount"] == 0
    assert ov["navCalls"] == [
        {"route": "/commit/1111111111111111111111111111111111111111"},
        {"target": {"path": ""}, "opts": {"viewId": "pulse"}},
    ]
    assert step["busyOverviewFallback"] == {
        "commitBarCalls": 0,
        "bucketedBarCount": 2,
        "stackedBarCount": 0,
        "caption": "Commits per week · All time",
    }
    assert step["dense200AndLinkable"] == {
        "prBracketCount": 200,
        "prTrackDensity": "dense",
        "allMicroTier": True,
        "microLabelCount": 0,
        "nonLinkableStackLinkable": False,
        "nonLinkableStackTag": "SPAN",
    }


def test_overview_two_section_split_persisted_collapse_and_zero_duplicate_fetches(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "Overview two-section split: sibling Pulse Overview & Recent Activity, independent persisted collapse, heading actions, zero duplicate fetches"
    ]
    assert step["panelOrderIds"] == [
        "repo.pulse",
        "repo.recent-activity",
        "folder.file-overview",
        "folder.readme",
    ]
    assert step["sectionNames"] == ["pulse-overview", "recent-activity", None, None]
    assert step["siblingSectionsNotNested"] is True
    assert step["headingActions"] == {
        "pulseLabel": "Full pulse",
        "pulseHref": "/view/#pulse",
        "pulseActionInsideToggle": False,
        "recentLabel": "All activity",
        "recentHref": "/view/#activity",
        "recentActionInsideToggle": False,
    }
    assert step["pulseHasNoActivityRows"] is True
    assert step["pulseDigestHasNoReleaseRows"] is True
    assert step["pulseBranchRows"] == 3
    rail_releases = step["railReleases"]
    assert rail_releases["hasTally7"] is True
    assert rail_releases["allReleasesHref"] == "/view/#pulse-releases"
    assert [r["tag"] for r in rail_releases["rows"]] == [
        "v2.0.0",
        "v1.9.0",
        "v1.8.0",
        "v1.7.0-rc.1",
    ]
    assert all(r["href"] == "/view/#pulse-releases" for r in rail_releases["rows"])
    assert all(r["hasAgeText"] and r["ageHasTip"] for r in rail_releases["rows"])
    assert rail_releases["rows"][0]["rowTip"] == "Release 2.0"
    assert rail_releases["rows"][2]["rowTip"] is None
    assert rail_releases["rows"][3]["rowTip"] == "Release 1.7 RC1 (Pre-release)"
    assert step["recentActivityTitles"] == [
        "Split Pulse and Activity tabs",
        "Published release v2.0.0",
    ]
    # Shared mb.objects projections fetch each endpoint once across BOTH sibling panels.
    assert step["sharedFetchCounts"] == {
        "pulse": 1,
        "updates": 1,
        "meta": 1,
        "ghContrib": 1,
    }
    assert step["navCalls"] == [
        {"target": {"path": ""}, "opts": {"viewId": "pulse"}},
        {"target": {"path": ""}, "opts": {"viewId": "activity"}},
        {"target": {"path": "", "fragment": "pulse-refs"}, "opts": {"viewId": "pulse"}},
        {"target": {"path": "", "fragment": "pulse-releases"}, "opts": {"viewId": "pulse"}},
        {"target": {"path": "", "fragment": "pulse-releases"}, "opts": {"viewId": "pulse"}},
    ]
    assert step["afterCollapsePulse"] == {"pulseExpanded": "false", "recentExpanded": "true"}
    assert step["afterRemount1"] == {"pulseExpanded": "false", "recentExpanded": "true"}
    assert step["afterRemount2"] == {"pulseExpanded": "true", "recentExpanded": "false"}


def test_overview_decoupled_recent_activity_loading_preservation_and_idle_preload_gates(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mb-qdt9 decoupled Recent Activity, Overview loading preservation, and root idle preloading gates"
    ]
    assert step["recreatedOverviewLoading"] == 0
    assert step["updatesStartedWhilePulseIndexing"] is True
    assert step["recentPaintedWhilePulseIndexing"] == [
        "Early updates row painted while git-pulse indexes"
    ]
    assert step["ghManyReleases"] == {
        "preloadedSheets": ["pulse-tab.css", "activity.css", "contributors.css"],
        "warmedPulse30dChurn": True,
        "warmedContributors": True,
        "activityPostBody": {"speculative": True},
        "releasesPostBody": {"speculative": True},
        "githubRequestCount": 9,
    }
    assert step["ghFewReleases"]["activityPostBody"] == {"speculative": True}
    assert step["ghFewReleases"]["releasesPostBody"] == {"speculative": True}
    assert step["ghRateLimited"]["activityPostBody"] is None
    assert step["ghRateLimited"]["releasesPostBody"] is None
    assert step["ghRateLimited"]["githubRequestCount"] == 2
    assert step["localGitRoot"] == {
        "preloadedSheets": ["pulse-tab.css", "activity.css", "contributors.css"],
        "warmedPulse30dChurn": True,
        "warmedContributors": True,
        "activityPostBody": None,
        "releasesPostBody": None,
        "githubRequestCount": 0,
    }
    assert step["subfolderCheck"]["preloadedSheets"] == []
    assert step["subfolderCheck"]["warmedPulse30dChurn"] is False
    assert step["subfolderCheck"]["warmedContributors"] is False
    assert step["subfolderCheck"]["activityPostBody"] is None
    assert step["subfolderCheck"]["releasesPostBody"] is None
    assert step["plainFolderCheck"] == {
        "preloadedSheets": [],
        "warmedPulse30dChurn": False,
        "warmedContributors": False,
        "activityPostBody": None,
        "releasesPostBody": None,
        "githubRequestCount": 0,
    }


@pytest.mark.parametrize("post_answer", ["held", "job"])
def test_get_absent_then_automatic_post_never_lapses_loading(
    steps: dict[str, dict[str, Any]], post_answer: str
) -> None:
    step = steps[
        "Interleaving: GET absent then automatic POST keeps loading; a hold paints quiet and says why"
    ]
    run = step[post_answer]
    assert run["calls"]["metaPost"] == 1
    # From the GET answering absent until the POST answers, every notification and the
    # header read loading: there is no instant that paints nothing.
    assert run["beforePostAnswered"]
    for seen in run["beforePostAnswered"]:
        assert seen == {
            "work": "in_flight",
            "standingMode": "pending",
            "hasData": False,
            "descriptionHidden": False,
        }
    # Afterwards the header leaves loading only for what the answer says: data, or a hold.
    for seen in run["seenAfter"]:
        if seen["work"] == "in_flight":
            assert seen["standingMode"] == "pending"
            assert seen["descriptionHidden"] is False
        elif post_answer == "held":
            assert seen == {
                "work": "held",
                "standingMode": "quiet",
                "hasData": False,
                "descriptionHidden": True,
            }
        else:
            assert seen["hasData"] is True
            assert seen["standingMode"] == "ready"
            assert seen["descriptionHidden"] is False
    after = run["afterPostAnswered"]
    if post_answer == "held":
        assert after["work"] == "held"
        assert after["standingMode"] == "quiet"
        assert after["noticeText"].startswith(step["heldNoticeExpected"])
        assert "cache" not in after["noticeText"].lower()
        assert after["noticeButton"] == "Retry"
        assert after["descriptionHidden"] is True
        assert after["descriptionText"] == ""
        assert after["descriptionTip"] is None
    else:
        assert after["work"] == "idle"
        assert after["standingMode"] == "ready"
        assert after["noticeText"] is None
        assert after["noticeButton"] is None
        assert after["descriptionHidden"] is False
        assert bool(after["descriptionText"])
        assert after["descriptionTip"] == after["descriptionText"]


def test_overview_asks_whose_accounts_its_top_contributors_are() -> None:
    record = run_session(SESSION.name, "identities")
    stories = {story["story"]: story["scenes"] for story in record["stories"]}
    for story in stories.values():
        assert_asks_follow_the_view(story)
        assert_nothing_is_asked_under_a_hold(story)
        assert_one_answer_never_repeats_its_ask(story)
        assert_a_question_is_put_once_until_something_changes(story)

    opened, answered = stories["in view, Overview asks as the reader's page"]
    assert [post.fate for post in page_posts(opened)] == ["started"]
    assert opened["rows"] == ["Alice", "Bob", "Fae"]
    assert answered["rows"] == ["Alice @octo-alice", "Bob", "Fae"]

    # After a failed job nothing is asked until the backoff lifts, and then the same ask is.
    failed, waiting, lifted = stories["a job fails, and Overview asks again when the backoff lifts"]
    (first,) = page_posts(failed)
    assert github_answers(failed) == [(first.body["sample_oids"], False)]
    assert page_posts(waiting) == []
    again = page_posts(lifted)[0]
    assert (again.targets, again.fate) == (first.targets, "started")
    assert lifted["rows"] == answered["rows"]

    # A request that fails stays asked, and a hold that comes and goes after it is noticed.
    stopped, refreshed, lifted = stories[
        "Overview's ask gets no answer, then the reader's Refresh fails at GitHub: "
        "Overview asks again when that backoff lifts"
    ]
    lost = page_posts(stopped)[-1]
    assert lost.fate == "no answer"
    (retry,) = page_posts(refreshed)
    assert retry.body.get("retry") is True
    assert github_answers(refreshed) == [(retry.body["sample_oids"], False)]
    again = page_posts(lifted)[0]
    assert (again.targets, again.fate) == (lost.targets, "started")
    assert lifted["rows"] == answered["rows"]

    hidden, shown = stories[
        "behind another tab Overview asks speculatively, and in view as the reader's page"
    ]
    (refused,) = page_posts(hidden)
    assert refused.body.get("speculative") is True and refused.fate == "not_due"
    asked = page_posts(shown)[0]
    assert (asked.targets, asked.fate) == (refused.targets, "started")
    assert shown["rows"] == answered["rows"]


def test_overview_tier_selection_verb_rows_comment_tallies_and_avatar_preservation() -> None:
    step = run_session(SESSION.name, "highlights")
    assert step["tier1Selection"] == [
        "stack-merged:pull-stack/12/stack-merged@2026-12-29T12:08:00Z",
        "merged:pull-request/42/merged@2026-12-29T12:06:00Z",
        "opened:pull-request/43/opened@2026-12-29T12:03:00Z",
        "release:release/RE_2/release@2026-12-29T12:02:00Z",
    ]
    assert step["sparseSelection"] == [
        "tag-created@2026-12-29T12:09:00Z",
        "merged@2026-12-29T12:06:00Z",
        "commit@2026-12-29T12:00:00Z",
    ]
    assert step["localGitMixedSelection"] == [
        "tag-created:v1.0.0",
        "commit:Local commit on trunk",
    ]
    assert step["branchOnlyFallback"] == [
        "branch-created:feat/a",
        "branch-deleted:feat/old",
    ]
    rows = step["renderedRows"]
    assert len(rows) == 4
    assert [r["badgeText"] for r in rows] == ["Stack landed", "Merged", "Draft", "Released"]
    assert rows[0]["entityRef"] == "Stack #12"
    assert rows[0]["trailRef"] == "main"
    assert rows[0]["actorIconOnly"] is True
    assert rows[0]["actorHasAvatarImg"] is True
    assert rows[0]["commentVisible"] is True and rows[0]["commentText"] == "6"
    assert rows[1]["entityRef"] == "#42"
    assert rows[1]["iconHasCheckmark"] is True
    assert "pulse-digest-tone-merged" in rows[1]["iconClass"]
    assert "pulse-digest-badge-merged" in rows[1]["badgeClass"]
    assert rows[1]["actorIconOnly"] is True
    assert rows[1]["actorAriaLabel"] == "Alice Octocat"
    assert rows[1]["actorTip"] == "Alice Octocat (@OctoAlice)"
    assert rows[1]["actorHasAvatarImg"] is True
    assert rows[1]["commentVisible"] is True
    assert rows[1]["commentText"] == "4"
    assert rows[1]["commentTip"] == "4 comments"
    # D3/D4: 0 comments stays hidden on Overview list rows.
    assert rows[2]["entityRef"] == "#43"
    assert rows[2]["actorIconOnly"] is True
    assert rows[2]["actorAriaLabel"] == "Bob"
    assert rows[2]["actorTip"] == "Bob"
    assert rows[2]["actorHasAvatarImg"] is False
    assert rows[2]["actorHasFallbackGlyph"] is True
    assert rows[2]["commentVisible"] is False
    assert rows[3]["href"] == "/view/#pulse-releases"
    assert rows[3]["leadRef"] == "v2.0.0"
    assert rows[3]["title"] == "Demo 2.0"
    assert rows[3]["actorIconOnly"] is True
    assert rows[3]["actorAriaLabel"] == "Alice Octocat"
    assert rows[3]["actorTip"] == "Alice Octocat (@OctoAlice)"
    assert rows[3]["actorHasFallbackGlyph"] is True
    assert step["commentClick"] == {
        "defaultPrevented": True,
        "propagationStopped": True,
        "navCalls": ["/pull/42#conversation"],
    }
    assert step["pr42AvatarPreserved"] is True
