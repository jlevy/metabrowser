"""Pulse (`L`) folder view, 3-band telemetry/releases/refs model, stacked commit bars,
shared projections, and `.view-header` latest release handoff.

``tests/dom/pulse-session.js`` runs the production
``builtin_plugins/folder/pulse-model.js``,
``builtin_plugins/folder/pulse-view.js``,
``builtin_plugins/folder/pulse-timeline-chart.js``,
``static/plugin-sdk-views.js``, and
``static/view-header.js`` browserlessly, and
``tests/golden/cli-ui-pulse.tryscript.md`` pins its record.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.activity import ActivityEnvelope
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from tests.js_literal_extract import extract_last_refresh_literals
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "pulse-session.js"
SESSION_TIMEOUT_S = 30


def test_pulse_session_refresh_stamps_match_backend_contract() -> None:
    stamps = extract_last_refresh_literals(SESSION)
    assert stamps, "expected at least one last_refresh fixture in pulse-session.js"
    for stamp in stamps:
        validated = PullRefreshStamp.model_validate(stamp)
        assert validated.outcome
    assert "last_refresh" in ActivityEnvelope.__annotations__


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


def test_pure_pulse_model_fragments_kpis_churn_dedup_offline_and_notices(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure pulse-model: fragments, KPIs, churn gating, weekday pending, deduplicated contributors, offline tags & notices"
    ]
    assert step["parsedFragments"]["plain"] == {"matched": True, "section": None}
    assert step["parsedFragments"]["releases"] == {"matched": True, "section": "releases"}
    assert step["parsedFragments"]["refs"] == {"matched": True, "section": "refs"}
    assert step["parsedFragments"]["sectionAmp"] == {"matched": True, "section": "releases"}
    assert step["parsedFragments"]["sectionQuery"] == {"matched": True, "section": "refs"}
    assert step["parsedFragments"]["legacyActivityReleases"]["matched"] is False
    assert step["parsedFragments"]["legacyActivityRefs"]["matched"] is False
    assert step["parsedFragments"]["unrelated"]["matched"] is False

    assert step["formattedFragments"] == {
        "base": "pulse",
        "releases": "pulse-releases",
        "refs": "pulse-refs",
    }
    assert step["activeBranchNames"] == ["main", "feat/activity", "release/1,2"]

    gh = step["ghSummary"]
    assert gh["status"] == "ready"
    assert gh["commitsTotal"] == 14
    assert gh["nonMergeWindow"] == 11
    assert gh["churnRequested30d"] is True
    assert gh["churnState30d"] == "ready"
    assert gh["churnRequested1y"] is False
    assert gh["prMerged"] == 5
    assert gh["prOpenReady"] == 2
    assert gh["issueBounded"] is True
    assert gh["weekdaysReady"] is True
    assert gh["weekdaysPendingWhileIndexing"] is True
    assert gh["releaseTags"] == ["v2.0.0:latest", "v2.0.0-rc.1:pre"]
    assert gh["branchPrChips"] == ["main:", "feat/activity:#52"]

    assert step["dedupedContributors"] == {
        "active": 2,
        "total": 7,
        "href": "/view/#contributors",
    }

    assert step["offlineSignedOut"]["releaseBacking"] == "none"
    assert step["offlineSignedOut"]["releaseCount"] == 0
    assert step["offlineSignedOut"]["tagColumnCount"] == 1
    assert step["offlineSignedOut"]["tagItem"]["name"] == "v1.0.0"
    assert step["offlineSignedOut"]["tagItem"]["updatedAt"] == "2026-12-01T00:00:00Z"
    assert step["offlineSignedOut"]["tagItem"]["updatedEpoch"] == 1796083200
    assert step["offlineSignedOut"]["tagItem"]["commitHref"] == (
        "/commit/3333333333333333333333333333333333333333"
    )
    assert step["offlineSignedOut"]["showNotice"] is False
    assert step["localNonGithub"] == {
        "releaseCount": 0,
        "tagColumnCount": 1,
        "showNotice": False,
    }
    assert step["rateLimitedNotice"]["show"] is True
    assert step["rateLimitedNotice"]["actionLabel"] == "Retry"
    assert step["tier1RateLimitedOverLocal"] == {
        "showNotice": False,
        "health": {
            "level": "degraded",
            "summary": "GitHub rate limit reached.",
            "resetAt": None,
            "refreshing": False,
        },
    }


def test_shared_projections_preferred_view_header_release_and_counterpart(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "shared projections, preferredView, view-header release link, and counterpart routing"
    ]
    assert step["preferredView"] == {
        "rootPulse": "pulse",
        "rootReleases": "pulse",
        "rootRefs": "pulse",
        "rootPulseQuery": "pulse",
        "subfolderPulse": None,
        "legacyActivityReleases": None,
        "legacyActivityRefs": None,
    }
    rel = step["viewHeaderRelease"]
    assert rel == {
        "omitsReleaseLink": True,
        "omitsReleaseItem": True,
        "omitsCiItem": True,
    }

    gh = step["ghActivityProjection"]
    assert gh["state"] == "current"
    assert gh["window"] == "7d"
    assert gh["revision"] == "gh-act-rev-7d"
    assert gh["seededReleaseTitle"] == "Version 2.0"
    assert gh["autoPostIssued"] is True
    assert gh["customQueryIssued"] is True
    assert gh["legacyBranchesParamNeverSent"] is True

    rel_proj = step["ghReleasesProjection"]
    assert rel_proj["afterRelAuto"] == {
        "backing": "releases",
        "rowCount": 2,
        "totalCount": 3,
        "nextAfter": "v1:0123456789abcdef:2",
        "seededTitle": "Version 2.0",
        "autoPostIssued": True,
    }
    assert rel_proj["afterRelStale"] == {"generation": "fedcba9876543210", "rowCount": 2}
    assert rel_proj["afterRelPage2"] == {
        "rowCount": 3,
        "nextAfter": None,
        "seededPage2Title": "Version 1.0",
    }

    assert step["counterpart"] == {
        "defaultHref": "https://github.com/octo/demo",
        "pulseHref": "https://github.com/octo/demo/pulse",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewPulse": True,
    }


def test_mounted_pulse_view_lifecycle_releases_refs_refresh_and_local_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mounted pulse view: 3 bands, paginated releases, two-column refs with inline menus, inert release notes, refresh, fragment handoff, local-only"
    ]
    assert step["sheetInjected"] is True
    assert step["updatesRequestsMade"] == 0
    assert step["toolbarHasRefreshBtn"] is False
    assert step["releasesScrolled"] is True
    assert step["releasesPagination"] == {
        "previewCount": 5,
        "afterShowAll": 6,
        "afterLoadMore": 7,
    }
    assert step["weekdayBarsCount"] == 7
    assert step["kpiStripUsesSharedPrimitive"] is True
    assert step["releaseNotes"] == {
        "inertKpressRendered": True,
        "plainExcerptFallback": "Plain fallback notes for RC1.",
        "refreshedOnRev2": True,
        "fetchesForV2": 2,
    }
    assert step["pin"] == {"holdDelta": 1, "postedRef": "refs/heads/main"}
    assert step["refsSectionSummary"]["branchChips"] == ["main", "feat/activity"]
    assert step["refsSectionSummary"]["tagChips"] == ["v2.0.0"]
    assert step["refsSectionSummary"]["badges"] == ["default"]
    assert "Copy Branch Name" in step["refsSectionSummary"]["refMenuItems"]
    assert "View This Branch" in step["refsSectionSummary"]["refMenuItems"]
    assert step["refsSectionSummary"]["branchPullSummary"] == {
        "href": "/pull/52",
        "title": "feat: Add Pulse tab",
        "number": "#52",
        "more": "+1",
    }
    assert step["refsFragmentHandoff"] == {
        "collapsedBefore": True,
        "expandedAfter": True,
        "scrolled": True,
    }
    assert step["refresh"] == {
        "returnedTrue": True,
        "avatarImgPreserved": True,
    }
    assert step["branchQueryLifecycle"] == {
        "coldBranchlessGhActivityCalls": 0,
        "firstGhActivityUrl": (
            "GET /api/plugin/github/activity?window=30d&branch=main&branch=feat%2Factivity"
        ),
        "clearedBranchesQuery": "GET /api/plugin/github/activity?window=30d",
    }
    assert step["counterpartCalls"] == [
        {"page": "/view/", "view": "pulse"},
        {"page": "/view/", "view": ""},
        {"page": "/view/", "view": "pulse"},
        {"page": "/view/", "view": ""},
    ]
    assert step["listenersAdded"] == 2
    assert step["listenersLeaked"] == 0
    assert step["ghActivityCalled"] is True
    assert step["localOnly"] == {
        "githubCalls": 0,
        "updatesCalls": 0,
        "releasesHidden": True,
        "branchChip": "main",
        "tagChip": "v0.9.0",
        "tagHasAgeLabel": True,
        "tagCommitHref": "/commit/3333333333333333333333333333333333333333",
        "noticeCount": 0,
    }


def test_pulse_timeline_24h_continuity_bucket_step_and_dom_captions(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Pulse DOM captions"
    ]
    h24 = step["h24"]
    assert h24["bucketCount"] == 24
    assert h24["caption"] == "Commits per hour · Last 24h (UTC)"
    assert h24["weekdayCaption"] == "Commits by weekday · Last 24h (UTC)"
    assert h24["tickCounts"] == {"narrow": 3, "medium": 5, "wide": 7}
    assert len(set(h24["mediumLabels"])) == 5
    assert all(":" in lbl for lbl in h24["mediumLabels"])
    assert len(h24["nonZero24h"]) == 3
    assert "02:00–03:00 UTC" in h24["nonZero24h"][0]["tooltip"]

    quarter = step["quarter"]
    assert quarter["bucketStep"] == 3
    assert quarter["caption"] == "Commits per quarter · All time"
    assert quarter["firstTooltip"] == "Jan – Mar 2024 · 4 commits (2 authors)"

    dom = step["pulseDom"]
    assert dom["cadenceCaption"] == "Commits per hour · Last 24h (UTC)"
    assert dom["weekdayCaption"] == "Commits by weekday · Last 24h (UTC)"
    assert dom["slotCount"] == 24
    assert dom["tickCount"] >= 7
    assert ":" in (dom["firstTickLabel"] or "")


def test_pulse_stacked_commit_bars_pr_stack_brackets_toggle_and_degradation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "stacked per-commit bars on Pulse: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation"
    ]
    gh = step["githubStackedDom"]
    assert gh["timelineMode"] == "commits"
    assert gh["hasModeSwitcher"] is True
    assert gh["caption"] == "5 commits · additions / deletions / merges · Last 30d"
    assert gh["barCount"] == 5
    assert gh["addSegs"] == 3
    assert gh["delSegs"] == 3
    assert gh["mergeSegs"] == 1
    assert gh["emptySegs"] == 1
    assert gh["prBrackets"] == [
        {"tag": "A", "href": "/pull/51", "text": "#51", "gridColumn": "1 / 3"},
        {"tag": "A", "href": "/pull/52", "text": "#52", "gridColumn": "3 / 4"},
        {"tag": "A", "href": "/pull/77", "text": "#77", "gridColumn": "5 / 6"},
    ]
    assert gh["stackBrackets"] == [
        {"tag": "A", "href": "/stack/7", "text": "Stack #7", "gridColumn": "1 / 4"}
    ]
    assert gh["openedRoutes"] == [
        "/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "/pull/51",
        "/stack/7",
    ]
    assert step["afterSwitchToPeriod"] == {
        "timelineMode": "bucketed",
        "bucketSlots": 3,
        "stackedBars": 0,
    }
    assert step["afterSwitchBackToCommits"] == {
        "timelineMode": "commits",
        "stackedBars": 5,
    }
    assert step["localFallbackDom"] == {
        "githubCalls": 0,
        "barCount": 1,
        "prBracketTag": "SPAN",
        "prBracketHref": None,
        "prBracketText": "#77",
    }
    assert step["shallowDegraded"] == {
        "commitBarCalls": 0,
        "hasModeSwitcher": False,
        "bucketSlots": 3,
        "stackedBars": 0,
        "noticeCount": 0,
    }


def test_pulse_flicker_kill_304_etag_releases_and_warm_activity_reuse(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mb-qdt9 Pulse flicker kill, 304 ETag releases polling, and warm github-activity reuse"
    ]
    assert step["recreatedLoading"] == 0
    assert step["releasesSpeculativePostBody"] == {"speculative": True}
    assert step["releasesIfNoneMatchCount"] == 3
    assert step["releasesRefreshingNotifications"] == 2
    assert step["releasesSettledState"] == "current"
    assert step["releasesSettledRev"] == "rel-2"
    assert step["pullsKpiImmediatelyAvailable"] is True
    assert step["repoMetadataSpeculativeNoLoopPosts"] == 1
    assert step["releasesMidReadUpgradePosts"] == [{}]
    assert step["pulseStylesheetRetrySucceeded"] is True


def test_a_part_of_a_list_gives_lower_bounds_and_never_a_zero(
    steps: dict[str, dict[str, Any]],
) -> None:
    """A list GitHub is still being read for can only prove what it holds so far."""
    step = steps["counts from a whole list, and from the part of one that is held"]

    def said(shown: dict[str, Any]) -> list[str]:
        """Every figure of the window: the open totals are GitHub's own, whole or not."""
        lines = [line for name in ("pulls", "issues") for line in shown[name] if line is not None]
        for bar in shown["bars"]:
            lines += [bar["said"], bar["spoken"], *bar["tips"]]
        return [line for line in lines if not line.endswith(" open")]

    figures = re.compile(r"[0-9][0-9,]*\+?")
    part = [figure for line in said(step["part"]) for figure in figures.findall(line)]
    assert part and all(figure.endswith("+") and figure != "0+" for figure in part)
    assert said(step["partNone"]) == [], "nothing is known of the window yet"

    whole = [
        figure
        for shown in (step["whole"], step["wholeNone"])
        for line in said(shown)
        for figure in figures.findall(line)
    ]
    assert "0" in whole and not any(figure.endswith("+") for figure in whole)
    # What the part proves is what the whole list says, less the zeros.
    assert {figure.rstrip("+") for figure in part} == {
        figure for line in said(step["whole"]) for figure in figures.findall(line) if figure != "0"
    }
