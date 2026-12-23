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

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "repo-pulse-session.js"
SESSION_TIMEOUT_S = 30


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
    assert step["compactSamples"] == [
        [0, "0"],
        [42, "42"],
        [999, "999"],
        [1000, "1k"],
        [12400, "12.4k"],
        [1250000, "1.3M"],
    ]
    ready = step["ready"]
    assert ready["mode"] == "ready"
    assert ready["badges"] == ["Public:muted", "Archived:warning", "Template:muted"]
    assert ready["forkParent"] == {
        "name": "upstream/demo",
        "url": "https://github.com/upstream/demo",
    }
    assert ready["counters"] == [
        {"key": "stars", "display": "12.4k", "label": "stars", "tooltip": "12,400 stars"},
        {"key": "forks", "display": "342", "label": "forks", "tooltip": None},
        {"key": "watchers", "display": "1.1k", "label": "watchers", "tooltip": "1,050 watchers"},
    ]
    assert ready["license"]["label"] == "MIT"
    assert ready["license"]["href"] == "/view/LICENSE"
    assert ready["latestReleaseTag"] == "v1.2.0"
    assert ready["ci"] == {
        "state": "success",
        "label": "Passing",
        "tone": "success",
        "icon": "circleCheck",
    }
    assert step["unsafeAndFailure"]["forkUrl"] is None
    assert step["unsafeAndFailure"]["releaseHref"] is None
    assert step["unsafeAndFailure"]["licenseSpdx"] is None
    assert step["unsafeAndFailure"]["ci"]["tone"] == "error"
    assert step["unsafeAndFailure"]["singularStar"] == "star"
    assert step["pendingCiTone"] == "warning"
    assert step["provisionalModes"] == {
        "pendingCold": "pending",
        "pendingCounters": 0,
        "quietSignedOut": "quiet",
        "quietCounters": 0,
        "hiddenLocal": "hidden",
    }
    assert step["renderedContainsSvgAndSummaryNumber"] is True


def test_panel_order_and_describe_repo_pulse_across_local_and_github(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["panel order and pure describeRepoPulse (local Git vs GitHub)"]
    assert step["ordered"] == ["repo.pulse", "folder.file-overview", "folder.readme"]
    assert step["rejectedOrder"] is True
    assert step["timeframeSample"] == {"label": "Nov 2024 – Dec 2024", "duration": "43 days"}
    assert step["communityFiles"] == [
        ["License", "/view/LICENSE"],
        ["Contributing", "/view/CONTRIBUTING.md"],
        ["Security", "/view/SECURITY.md"],
        ["Code of Conduct", "/view/CODE_OF_CONDUCT.md"],
    ]
    local = step["local"]
    assert local["state"] == "ready"
    assert local["commitsDefault"] == 10
    assert local["commitsAll"] == 14
    assert local["showAllCommits"] is True
    assert local["shallowSince"] == "2024-06-01"
    assert local["counts"] == ["branches:3", "tags:2"]
    assert local["cadenceHeights"] == [67, 0, 100]
    assert local["contributorCount"] == 5
    assert local["contributorsTotal"] == 7
    assert local["metadataNotice"] is False

    github = step["github"]
    assert github["description"] == "Fast offline-first repository browser."
    assert github["homepage"] == {"url": "https://example.com/demo", "label": "example.com/demo"}
    assert github["topics"] == ["git", "python"]
    assert github["hasRail"] is True
    assert "pulls:2:/pulls" in github["counts"]
    assert "issues:5:https://github.com/octo/demo/issues" in github["counts"]
    assert github["recentKinds"][0] == "pull:/pull/41"
    assert step["failureNotice"] == {
        "showNotice": True,
        "severity": "error",
        "actionLabel": "Retry",
        "noticeText": "Could not reach GitHub.",
    }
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
