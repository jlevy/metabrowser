"""Activity (`Y`) folder view, unified feed model, shared projections, and Overview/Contributors handoffs.

``tests/dom/activity-session.js`` runs the production
``builtin_plugins/folder/activity-model.js``,
``builtin_plugins/folder/activity-view.js``,
``builtin_plugins/folder/repo-pulse-panel.js``,
``builtin_plugins/folder/contributors-view.js``,
``static/plugin-sdk-views.js``,
``static/view-header.js``, and
``static/object-list.js`` browserlessly, and
``tests/golden/cli-ui-activity.tryscript.md`` pins its record.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from metabrowser.builtin_plugins.github.activity import ActivityEnvelope
from metabrowser.builtin_plugins.github.pull_record import PullRefreshStamp
from tests.js_literal_extract import extract_last_refresh_literals
from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "activity-session.js"
SESSION_TIMEOUT_S = 30


def test_activity_session_refresh_stamps_match_backend_contract() -> None:
    stamps = extract_last_refresh_literals(SESSION)
    assert stamps, "expected at least one last_refresh fixture in activity-session.js"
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


def test_pure_activity_model_fragments_day_sections_kpis_and_notices(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure activity-model: fragments, day sections, feed rows, KPIs, churn gating, weekday pending, offline tags & notices"
    ]
    assert step["parsedFragments"]["plain"] == {
        "matched": True,
        "section": None,
        "actor": None,
    }
    assert step["parsedFragments"]["releases"]["section"] == "releases"
    assert step["parsedFragments"]["refs"]["section"] == "refs"
    assert step["parsedFragments"]["actorAmp"]["actor"] == "gh:OctoAlice"
    assert step["parsedFragments"]["actorQuery"]["actor"] == "git:aaaaaaaaaaaa"
    assert step["parsedFragments"]["unrelated"]["matched"] is False

    assert step["formattedFragments"] == {
        "base": "activity",
        "releases": "activity-releases",
        "refs": "activity-refs",
        "actor": "activity&actor=gh%3AOctoAlice",
    }
    assert step["daySections"] == {
        "today": {"id": "2026-12-20", "label": "Today", "collapsible": False},
        "yesterday": {"id": "2026-12-19", "label": "Yesterday", "collapsible": False},
        "older": {"id": "2026-12-09", "label": "Dec 9, 2026", "collapsible": False},
    }
    assert step["forcePushBadge"] == "History rewrite"
    assert step["updateCountsText"] == "3 pushes, 2 comments"
    assert step["updateCountsSingular"] == "1 push, 1 comment"
    assert step["clumpedRow"] == {
        "kind": "push",
        "badge": "Push",
        "pill": "3 pushes",
        "refPill": {"name": "main", "label": "main", "kind": "local", "ref": "refs/heads/main"},
        "detailText": "main",
        "expandable": True,
        "memberCount": 3,
    }
    assert step["feedRefAndShaPills"] == {
        "commitSha": "1111111",
        "releaseTagPill": {
            "name": "v2.0.0",
            "label": "v2.0.0",
            "kind": "tag",
            "ref": "refs/tags/v2.0.0",
        },
    }
    assert step["activeBranchNames"] == ["main", "feat/activity", "release/1,2"]
    assert step["overviewClumpedKinds"] == [
        {"id": "update:pull-request/52@2026-12-20T15:00:00Z", "kind": "pull", "icon": "pull"},
        {"id": "update:issue/9@2026-12-20T14:00:00Z", "kind": "issue", "icon": "issue"},
        {
            "id": "update:ref/refs/heads/main@2026-12-20T13:00:00Z",
            "kind": "commit",
            "icon": "gitCommitHorizontal",
        },
    ]
    assert step["enrichedGitActorLabels"] == {
        "withName": "Alice Octocat (@OctoAlice)",
        "loginOnly": "@OctoAlice",
    }
    assert step["unsafeRowHref"] == "#"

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
    assert gh["cadenceSelectedCount"] == 1
    assert gh["weekdaysReady"] is True
    assert gh["weekdaysPendingWhileIndexing"] is True
    assert gh["releaseTags"] == ["v2.0.0:latest", "v2.0.0-rc.1:pre"]
    assert gh["branchPrChips"] == ["main:", "feat/activity:#52"]
    assert gh["hasMore"] is True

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
    assert "sign in with gh" in step["offlineSignedOut"]["coverageSummary"]
    assert step["localNonGithub"] == {
        "releaseCount": 0,
        "tagColumnCount": 1,
        "coverageSummary": "Local Git only",
        "showNotice": False,
    }
    assert step["rateLimitedNotice"]["show"] is True
    assert step["rateLimitedNotice"]["actionLabel"] == "Retry"


def test_shared_projections_preferred_view_header_release_and_counterpart(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "shared projections, preferredView, view-header release link, and counterpart routing"
    ]
    assert step["preferredView"] == {
        "rootActivity": "activity",
        "rootReleases": "activity",
        "rootRefs": "activity",
        "rootActorAmp": "activity",
        "rootActorQuery": "activity",
        "subfolderActivity": None,
    }
    rel = step["viewHeaderRelease"]
    assert rel["descExternalHref"] == "https://github.com/octo/demo/releases/tag/v2.0.0"
    assert rel["htmlPointsToInAppFragment"] is True
    assert rel["clickOpenedTarget"] == {
        "target": {"path": "", "fragment": "activity-releases"},
        "opts": {"viewId": "activity"},
    }
    upd = step["updatesProjection"]
    assert upd["afterInitialPoll"]["rowCount"] == 3
    assert upd["afterInitialPoll"]["seededEventTitle"] == "Merge pull request #52: Add Activity tab"
    assert upd["afterInitialPoll"]["seededUpdateTitle"] == "Pushes to main"
    assert upd["afterStaleRestart"] == {"generation": "upd-gen-2", "rowCount": 3}
    assert upd["afterPage2"] == {"rowCount": 4, "nextAfter": None}
    assert upd["bareRefreshSupersededLoadMore"] == {
        "issuedFreshPage1WhileLoadMoreInFlight": True,
        "genAfterBareRefresh": "upd-gen-superseded-p1",
        "rowsAfterBareRefresh": 3,
        "genAfterLateLoadMoreResolved": "upd-gen-superseded-p1",
        "rowsAfterLateLoadMoreResolved": 3,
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
        "activityHref": "https://github.com/octo/demo/pulse",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewActivity": True,
    }


def test_mounted_activity_view_lifecycle_disclosures_pagination_and_local_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mounted activity view: 4 bands, paginated releases, two-column refs with inline menus, inert release notes, clumped disclosure, load more, cadence click, refresh, fragment handoff, local-only"
    ]
    assert step["sheetInjected"] is True
    assert step["toolbarHasRefreshBtn"] is False
    assert step["releasesScrolled"] is True
    assert step["releasesPagination"] == {
        "previewCount": 5,
        "afterShowAll": 6,
        "afterLoadMore": 7,
    }
    assert step["weekdayBarsCount"] == 7
    assert step["initialSectionHeadings"] == ["Today", "Yesterday"]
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
        "title": "feat: Add Activity tab",
        "number": "#52",
        "more": "+1",
    }
    assert step["feedPillSummary"]["refChips"] == ["main", "v2.0.0"]
    assert step["clumpedDisclosure"]["revealedMembers"] == [
        "feat(activity): add feed pagination",
        "feat(activity): add cadence click filter",
    ]
    assert step["clumpedDisclosure"]["revealedMemberActors"] == [
        {
            "name": "Alice Octocat",
            "login": "@OctoAlice",
            "avatar": "https://avatars.githubusercontent.com/u/1?s=40",
        },
        {
            "name": "Alice Octocat",
            "login": "@OctoAlice",
            "avatar": "https://avatars.githubusercontent.com/u/1?s=40",
        },
    ]
    assert step["kpiStripUsesSharedPrimitive"] is True
    assert step["pagination"] == {"rowsBeforeLoadMore": 3, "rowsAfterLoadMore": 4}
    assert step["cadenceFilter"]["narrowedRowCount"] == 1
    assert step["cadenceFilter"]["requestedBucketStart"] is True
    assert step["refresh"] == {
        "returnedTrue": True,
        "avatarImgPreserved": True,
        "updatesCallsDeltaDuringRefresh": 1,
    }
    assert step["branchQueryLifecycle"] == {
        "coldBranchlessGhActivityCalls": 0,
        "firstGhActivityUrl": (
            "GET /api/plugin/github/activity?window=30d&branch=main&branch=feat%2Factivity"
        ),
        "clearedBranchesQuery": "GET /api/plugin/github/activity?window=30d",
    }
    assert step["actorHandoff"]["actorFilteredRequest"] is True
    assert "OctoAlice" in (step["actorHandoff"]["actorChipText"] or "")
    assert step["counterpartCalls"] == [
        {"page": "/view/", "view": "activity"},
        {"page": "/view/", "view": ""},
        {"page": "/view/", "view": "activity"},
        {"page": "/view/", "view": ""},
    ]
    assert step["listenersAdded"] == 2
    assert step["listenersLeaked"] == 0
    assert step["ghActivityCalled"] is True
    assert step["localOnly"] == {
        "githubCalls": 0,
        "releasesHidden": True,
        "branchChip": "main",
        "tagChip": "v0.9.0",
        "tagHasAgeLabel": True,
        "tagCommitHref": "/commit/3333333333333333333333333333333333333333",
        "coverageSummary": "Local Git only",
        "noticeCount": 0,
    }


def test_overview_shared_updates_upgrade_and_contributors_activity_handoff(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff"
    ]
    overview = step["overview"]
    assert overview["fullActivityHref"] == "/view/#activity"
    assert overview["releasesCountHref"] == "/view/#activity-releases"
    assert overview["railReleaseHref"] == "/view/#activity-releases"
    assert overview["recentHeadingHasTally"] is False
    assert overview["recentTitles"] == [
        "Merge pull request #52: Add Activity tab",
        "Pushes to main",
        "Published release v2.0.0",
    ]
    assert overview["recentRefChips"] == ["main", "v2.0.0"]
    assert overview["zeroExtraUpdatesFetchOnSwitch"] is True
    assert step["contributorsHandoff"] == {
        "firstActivityLinkHref": "/view/#activity&actor=git%3Aaaaaaaaaaaaa",
        "secondActivityLinkHref": "/view/#activity&actor=git%3Abbbbbbbbbbbb",
    }
    assert step["openedTargets"] == [
        {"target": {"path": "", "fragment": "activity-releases"}, "opts": {"viewId": "activity"}},
        {"target": {"path": "", "fragment": "activity-releases"}, "opts": {"viewId": "activity"}},
        {"target": {"path": ""}, "opts": {"viewId": "activity"}},
        {"target": {"path": ""}, "opts": {"viewId": "activity"}},
        {
            "target": {"path": "", "fragment": "contributor=git%3Abbbbbbbbbbbb"},
            "opts": {"replace": True, "viewId": "contributors"},
        },
        {
            "target": {"path": "", "fragment": "activity&actor=git%3Abbbbbbbbbbbb"},
            "opts": {"viewId": "activity"},
        },
    ]


def test_activity_timeline_24h_continuity_bucket_step_and_dom_captions(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "timeline axes: 24h hourly continuity & UTC ticks, multi-month bucket_step, and Activity DOM captions"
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

    dom = step["actDom"]
    assert dom["cadenceCaption"] == "Commits per hour · Last 24h (UTC)"
    assert dom["weekdayCaption"] == "Commits by weekday · Last 24h (UTC)"
    assert dom["slotCount"] == 24
    assert dom["tickCount"] >= 7
    assert ":" in (dom["firstTickLabel"] or "")


def test_activity_identity_normalization_and_deduplicated_kpi_contributors(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "activity identity normalization: deduplicated KPI contributor totals and normalized feed/filter actors"
    ]
    assert step["dedupedContributors"] == {
        "active": 2,
        "total": 7,
        "href": "/view/#contributors",
    }
    assert step["resolvedAliasActorFilterLabel"] == "Alice Octocat (@OctoAlice)"
    assert step["normalizedFeedRowActor"] == {
        "name": "Alice Octocat",
        "login": "OctoAlice",
        "avatarUrl": "https://avatars.githubusercontent.com/u/1?s=40",
    }
    assert step["clumpedDisclosureLiveIdentity"] == {
        "before": {"name": "alice-laptop", "login": None, "avatar": None},
        "after": {
            "name": "Alice Octocat",
            "login": "@OctoAlice",
            "avatar": "https://avatars.githubusercontent.com/u/1?s=40",
        },
        "listeners": {
            "beforeExpand": 1,
            "whileOpen": 2,
            "afterClose": 1,
            "afterReopen": 2,
            "afterDispose": 0,
        },
    }


def test_activity_stacked_commit_bars_pr_stack_brackets_toggle_and_degradation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "stacked per-commit bars on Activity: PR #N & Stack #S hierarchy brackets, mode toggle, local-only fallback, and shallow degradation"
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
