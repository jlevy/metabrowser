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
    assert ready["ci"]["tone"] == "success"
    assert step["unsafeAndFailure"]["forkUrl"] is None
    assert step["unsafeAndFailure"]["releaseHref"] is None
    assert step["unsafeAndFailure"]["licenseSpdx"] is None
    assert step["unsafeAndFailure"]["ci"]["tone"] == "error"
    assert step["provisionalModes"]["pendingCounters"] == 0
    assert step["provisionalModes"]["quietCounters"] == 0
    assert step["provisionalModes"]["hiddenLocal"] == "hidden"
    assert step["renderedContainsSvgAndSummaryNumber"] is True


def test_panel_order_and_describe_repo_pulse_across_local_and_github(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["panel order and pure describeRepoPulse (local Git vs GitHub)"]
    assert step["ordered"] == ["repo.pulse", "folder.file-overview", "folder.readme"]
    assert step["rejectedOrder"] is True
    assert len(step["communityFiles"]) == 4
    local = step["local"]
    assert local["state"] == "ready"
    assert local["showAllCommits"] is True
    assert local["metadataNotice"] is False
    github = step["github"]
    assert github["hasRail"] is True
    assert "releases:3:/view/#activity-releases" in github["counts"]
    assert "pulls:2:/pulls" in github["counts"]
    assert "issues:5:https://github.com/octo/demo/issues" in github["counts"]
    assert github["recentKinds"][0] == "pull:/pull/41"
    assert "release:/view/#activity-releases" in github["recentKinds"]
    assert step["failureNotice"] == {
        "showNotice": True,
        "severity": "error",
        "actionLabel": "Retry",
        "noticeText": "Could not reach GitHub.",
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
    assert by_key["branches"]["href"] == "/view/#activity-refs"
    assert by_key["releases"]["href"] == "/view/#activity-releases"
    assert by_key["contributors"]["href"] == "/view/#contributors"
    assert by_key["contributors"]["value"] == "4"
    assert step["openedNav"] == [
        {"route": "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
        {"target": {"path": ""}, "opts": {"viewId": "contributors"}},
        {"route": "/pulls"},
        {"target": {"path": "", "fragment": "activity-refs"}, "opts": {"viewId": "activity"}},
        {"target": {"path": "", "fragment": "activity-releases"}, "opts": {"viewId": "activity"}},
    ]
    assert step["fallbackRecentActor"] == "Alice Octocat"
    assert step["fallbackRecentAvatar"] == "https://avatars.githubusercontent.com/u/1?s=40"
