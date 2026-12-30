"""Streamlined Activity (`Y`) chronological feed view, shared updates projection, and
Overview/Contributors handoffs.

``tests/dom/activity-session.js`` runs the production
``builtin_plugins/folder/activity-model.js``,
``builtin_plugins/folder/activity-view.js``,
``builtin_plugins/folder/repo-pulse-panel.js``,
``builtin_plugins/folder/contributors-view.js``,
``static/plugin-sdk-views.js``, and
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


def test_pure_activity_model_fragments_day_sections_feed_rows_and_notices(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure activity-model: fragments, day sections, feed rows, kind counts, actor labels & notices"
    ]
    assert step["parsedFragments"]["plain"] == {"matched": True, "actor": None}
    assert step["parsedFragments"]["actorAmp"] == {"matched": True, "actor": "gh:OctoAlice"}
    assert step["parsedFragments"]["actorQuery"] == {"matched": True, "actor": "git:aaaaaaaaaaaa"}
    assert step["parsedFragments"]["legacyReleases"]["matched"] is False
    assert step["parsedFragments"]["legacyRefs"]["matched"] is False
    assert step["parsedFragments"]["pulse"]["matched"] is False
    assert step["parsedFragments"]["unrelated"]["matched"] is False

    assert step["formattedFragments"] == {
        "base": "activity",
        "actor": "activity&actor=gh%3AOctoAlice",
    }
    assert step["daySections"] == {
        "live": {"id": "age:live", "label": "Live", "collapsible": False},
        "pastHour": {"id": "age:1h", "label": "Past hour", "collapsible": False},
        "pastDay": {"id": "age:24h", "label": "Past day", "collapsible": False},
        "pastWeek": {"id": "age:7d", "label": "Past week", "collapsible": False},
        "pastMonth": {"id": "age:30d", "label": "Past month", "collapsible": False},
        "older": {"id": "age:older", "label": "Older", "collapsible": False},
    }
    assert step["forcePushBadge"] == "Force-pushed"
    assert step["mergedTone"] == "merged"
    assert step["updateCountsText"] == "3 pushes, 2 comments"
    assert step["updateCountsSingular"] == "1 push, 1 comment"
    assert step["clumpedRow"] == {
        "kind": "push",
        "badge": "Pushed",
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
    assert step["overviewClumpedKinds"] == [
        {
            "id": "update:pull-request/52@2026-12-20T15:00:00Z",
            "kind": "pull",
            "icon": "messageSquare",
        },
        {
            "id": "update:ref/refs/heads/main@2026-12-20T13:00:00Z",
            "kind": "commit",
            "icon": "gitCommitHorizontal",
        },
        {
            "id": "update:issue/9@2026-12-20T14:00:00Z",
            "kind": "issue",
            "icon": "messageSquare",
        },
    ]
    assert step["enrichedGitActorLabels"] == {
        "withName": "Alice Octocat (@OctoAlice)",
        "loginOnly": "@OctoAlice",
    }
    assert step["unsafeRowHref"] == "#"

    gh = step["ghFeedSummary"]
    assert gh["status"] == "ready"
    assert gh["hasMore"] is True
    assert "all:9" in gh["kindChipLabels"]

    assert step["offlineSignedOut"]["showNotice"] is False
    assert "sign in with gh" in step["offlineSignedOut"]["coverageSummary"]
    assert step["localNonGithub"] == {
        "coverageSummary": "Local Git only",
        "showNotice": False,
    }
    assert step["rateLimitedNotice"]["show"] is False
    assert step["rateLimitedHealth"] == {
        "level": "degraded",
        "summary": "GitHub rate limit reached.",
        "resetAt": None,
        "refreshing": False,
    }
    assert step["rateLimitedEmptyNotice"]["show"] is True
    assert step["rateLimitedEmptyNotice"]["actionLabel"] == "Retry"
    # Held GitHub activity is never described as on its way; the notice says why instead.
    held = step["heldGithubActivity"]
    assert "refreshes" not in (held["coverageSummary"] or "")
    assert held["notice"]["show"] is True
    assert held["notice"]["severity"] == "warning"
    assert held["notice"]["message"] == held["expected"]
    assert "cache" not in held["notice"]["message"].lower()
    assert held["notice"]["actionLabel"] == "Retry"
    in_flight = step["inFlightGithubActivity"]
    assert in_flight == {
        "coverageSummary": "Showing local Git activity while GitHub activity refreshes.",
        "showNotice": False,
    }


def test_the_coverage_bar_names_every_source_the_feed_lacks(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "pure activity-model: fragments, day sections, feed rows, kind counts, actor labels & notices"
    ]
    bars = step["coverageBar"]
    # The feed is as empty for a source nobody read as for one that holds nothing, so it
    # says that nothing matches only once every source has answered, and else names each
    # that has not.
    for said, case in bars.items():
        unanswered = {
            label for label, state in case["sources"].items() if state not in ("ready", "stale")
        }
        if not unanswered:
            assert case["feed"] == "No matching activity for the current filters.", said
            continue
        named = {
            label
            for phrase in case["feed"].removesuffix(".").split(". ")
            for ending in (" not loaded yet", " could not be loaded")
            if phrase.endswith(ending)
            for label in phrase.removesuffix(ending).split(", ")
        }
        assert named == unanswered, said
    for said in (
        "nobody signed in",
        "nobody signed in, and Issues were asked for",
        "nobody signed in, and only Issues were asked for",
    ):
        signed_out = bars.pop(said)
        assert signed_out["bar"] == "Local Git only — sign in with gh for PR and GitHub activity"
    on_its_way = bars.pop("nothing of GitHub fetched, and it is on its way")
    assert on_its_way["bar"] == "Showing local Git activity while GitHub activity refreshes."
    for said, case in bars.items():
        phrases = (case["bar"] or "").split(" · ")
        lacking = {
            label
            for phrase in phrases
            for ending in (" not loaded yet", " could not be loaded")
            if phrase.endswith(ending)
            for label in phrase.removesuffix(ending).split(", ")
        }
        unanswered = {
            label for label, state in case["sources"].items() if state not in ("ready", "stale")
        }
        assert lacking == unanswered, said
        assert ("Pull requests since " in (case["bar"] or "")) == (
            case["sources"].get("Pull requests") == "ready"
        ), said
    assert bars["all read"]["bar"] is None


def test_shared_updates_projection_preferred_view_and_counterpart_activity(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["shared updates projection, preferredView, and counterpart /activity routing"]
    assert step["preferredView"] == {
        "rootActivity": "activity",
        "rootActorAmp": "activity",
        "rootActorQuery": "activity",
        "subfolderActivity": None,
        "legacyReleases": None,
        "legacyRefs": None,
    }
    upd = step["updatesProjection"]
    assert upd["afterInitialPoll"]["rowCount"] == 3
    assert upd["afterInitialPoll"]["anchoredNow"] == 1766246399
    assert upd["afterInitialPoll"]["seededEventTitle"] == "Add Activity tab"
    assert upd["afterInitialPoll"]["seededUpdateTitle"] == "Pushes to main"
    assert upd["afterStaleRestart"] == {"generation": "upd-gen-2", "rowCount": 3}
    assert upd["afterPage2"] == {
        "rowCount": 4,
        "nextAfter": None,
        "anchoredNowPinnedOnPage2": True,
    }
    assert upd["preserveOnStaleResult"] == {
        "rowCount": 3,
        "staleUpdateAvailable": True,
    }
    assert upd["bareRefreshSupersededLoadMore"] == {
        "issuedFreshPage1WhileLoadMoreInFlight": True,
        "genAfterBareRefresh": "upd-gen-superseded-p1",
        "rowsAfterBareRefresh": 3,
        "genAfterLateLoadMoreResolved": "upd-gen-superseded-p1",
        "rowsAfterLateLoadMoreResolved": 3,
    }
    assert step["counterpart"] == {
        "defaultHref": "https://github.com/octo/demo",
        "activityHref": "https://github.com/octo/demo/activity",
        "restoredHref": "https://github.com/octo/demo",
        "requestedViewActivity": True,
    }


def test_mounted_streamlined_activity_view_lifecycle_disclosures_pagination_and_local_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mounted streamlined activity view: feed at top, zero telemetry bands, clumped disclosure, load more, refresh, actor handoff, local-only"
    ]
    assert step["sheetInjected"] is True
    assert step["toolbarHasRefreshBtn"] is False
    assert step["telemetryBandsAboveFeed"] == 0
    assert step["pulseOrRefRequests"] == 0
    assert step["initialSectionHeadings"] == ["Past day", "Past week"]
    assert step["feedPillSummary"]["refChips"] == ["main", "main", "v2.0.0"]
    assert step["releaseClickNav"] == {
        "target": {"path": "", "fragment": "pulse-releases"},
        "opts": {"viewId": "pulse"},
    }
    assert step["clumpedDisclosure"]["revealedMembers"] == [
        "feat(activity): add feed pagination",
        "feat(activity): add kind filter chips",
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
    assert step["pagination"] == {"rowsBeforeLoadMore": 3, "rowsAfterLoadMore": 4}
    assert step["refresh"] == {
        "returnedTrue": True,
        "avatarImgPreserved": True,
        "updatesCallsDeltaDuringRefresh": 1,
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
        "pulseCalls": 0,
        "coverageSummary": "Local Git only",
        "noticeCount": 0,
    }
    # The automatic POST that stale GitHub activity sends is in flight between its read
    # and its answer; an answer that leaves the shown revision alone is no new activity,
    # so the feed is not read again for it.
    stale = step["staleNotDue"]
    assert stale["posts"] == 1
    assert stale["whilePosting"]["feedReads"] == 1
    assert stale["feedReadsAfter"] == stale["whilePosting"]["feedReads"]


def test_overview_shared_updates_upgrade_and_contributors_activity_handoff(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "overview shared updates upgrade, clickable sparkline, zero-duplicate switch, and contributors -> activity handoff"
    ]
    overview = step["overview"]
    assert overview["allActivityHref"] == "/view/#activity"
    assert overview["releasesCountHref"] == "/view/#pulse-releases"
    assert overview["railReleaseHref"] == "/view/#pulse-releases"
    assert overview["recentHeadingHasTally"] is False
    assert overview["recentTitles"] == [
        "Add Activity tab",
        "Pushes to main",
        "Version 2.0",
    ]
    assert overview["recentRefChips"] == ["main", "v2.0.0"]
    assert overview["zeroExtraUpdatesFetchOnSwitch"] is True
    assert step["contributorsHandoff"] == {
        "firstActivityLinkHref": "/view/#activity&actor=git%3Aaaaaaaaaaaaa",
        "secondActivityLinkHref": "/view/#activity&actor=git%3Abbbbbbbbbbbb",
    }
    assert step["openedTargets"] == [
        {"target": {"path": "", "fragment": "pulse-releases"}, "opts": {"viewId": "pulse"}},
        {"target": {"path": "", "fragment": "pulse-releases"}, "opts": {"viewId": "pulse"}},
        {"target": {"path": ""}, "opts": {"viewId": "activity"}},
        {"target": {"path": ""}, "opts": {"viewId": "pulse"}},
        {
            "target": {"path": "", "fragment": "contributor=git%3Abbbbbbbbbbbb"},
            "opts": {"replace": True, "viewId": "contributors"},
        },
        {
            "target": {"path": "", "fragment": "activity&actor=git%3Abbbbbbbbbbbb"},
            "opts": {"viewId": "activity"},
        },
    ]


def test_activity_identity_normalization_and_live_clumped_disclosure_hydration(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "activity identity normalization: normalized feed/filter actors and live clumped disclosure hydration"
    ]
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


def test_activity_default_branch_hint_stale_load_more_guard_and_fallback_release_href(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "activity review regressions: default branch hint, stale load-more guard, and fallback release href"
    ]
    assert step["defaultBranchScope"] == {
        "beforeCache": "Default branch",
        "afterRepoMetadata": "Default branch (trunk)",
        "fromCachedPulse": "Default branch (main)",
        "extraPulseFetchesByActivity": 0,
    }
    assert step["staleLoadMoreGuard"] == {
        "disabledAfterStaleResolve": True,
        "allPage2FetchesBeforeResolveB": 1,
        "disabledAfterActiveResolve": False,
        "rowsAfterActiveResolve": 2,
    }
    assert step["fallbackReleaseHref"] == {
        "describedHref": "/view/#pulse-releases",
        "mountedAnchorHref": "/view/#pulse-releases",
    }


def test_activity_flicker_kill_duplicate_updates_race_and_304_etag_polling(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mb-qdt9 flicker kill, zero duplicate updates race, 304 ETag polling, and speculative refresh"
    ]
    assert step["recreatedLoading"] == 0
    assert step["updatesGetsWhileStalePrePost"] == 1
    assert step["updatesGetsAfterGhSettled"] == 2
    assert step["speculativePostBody"] == {"speculative": True}
    assert step["ifNoneMatchCount"] == 3
    assert step["refreshingNotificationCount"] == 2
    assert step["settledState"] == "current"
    assert step["settledRev"] == "rev-2"
    assert step["midReadUpgradePosts"] == [{}]
    assert step["concurrentSpecPostAborted"] is True
    assert step["stylesheetRetrySucceeded"] is True
    assert step["switchedUpdatesKeyRefreshed"] is True


def test_activity_mount_settlement_after_overview_preload_and_stale_load_more_recovery(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mb-05s5 mount settlement after Overview idle preload and Load more stale-cursor recovery"
    ]
    assert step["updatesBeforeMount"] == 1
    assert step["updatesAfterFirstMount"] == 2
    assert step["rowsAfterFirstMount"] == 3
    assert step["updatesAfterSecondMount"] == 2
    assert step["window7dUpdatesCalls"] == 1
    assert step["staleLoadMoreAttempts"] == 1
    assert step["freshPage2Calls"] == 1
    assert step["rowsAfterStaleLoadMore"] == 4
    assert step["spuriousPage2AfterSupersede"] == 0


def test_events_ui_associated_disclosures_chips_raw_provenance_horizon_and_window(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "events UI: verb-first rows, associated events (inline/lazy/stack), chips, Raw toggle, provenance, horizon, and end-of-window"
    ]
    assert step["defaultWindowChipChecked"] is True
    assert "stacks:Stacks 1" in step["chipSummary"]
    assert "comments:Comments 2" in step["chipSummary"]
    # Honest raw counts on auto-ungrouping lower-level chips.
    assert "commits:Commits 4" in step["chipSummary"]
    assert "refs:Branches and Tags 3" in step["chipSummary"]
    assert step["horizonDividerText"] == (
        "GitHub comment and branch events end here; showing commits, pull requests, issues, and releases"
    )
    assert step["pr42MergedCheckGlyph"] is True
    assert step["pr42CommentText"] == "4"
    assert step["stackDisclosureLabel"] == "Associated events (4)"
    assert step["itemCallsAfterInlineExpand"] == 0
    assert step["stackPrTitles"] == [
        "Fix header 2-line title overlap",
        "Polish buttons and guide",
    ]
    assert step["stackSubLabel"] == "1 merge commit, 1 deleted branch"
    assert step["stackSubHasAriaControls"] is True
    assert step["stackSubRevealedCount"] == 2
    assert step["lazyItemRequestPinnedNow"] is True
    assert step["pr42ExpandedChildCount"] == 2
    assert step["pr42CollapsedAfterLeft"] is True
    assert step["pr42FocusKeptAfterLeft"] is True
    assert step["rowsPreservedOnScrolledStale"] == 3
    assert step["commitsAutoUngroupedUrl"] is True
    assert step["commitsProvenanceLabel"] == "via #42"
    assert step["rawProvenanceLabels"] == ["via #42", "via Release v2.0.0"]
    assert step["navigatedRoutes"] == ["/pull/42#conversation", "/pull/42"]
    assert step["endFooterLabel30d"] == "End of 30d window"
    assert step["endExpandButtons30d"] == ["Switch to 90d", "Show all history"]
    assert step["switchedTo90d"] is True


def test_single_source_event_verb_table_matches_python_backend() -> None:
    """Every canonical kind + detail refinement in `updates/verbs.py` matches `activity-model.js`."""
    from metabrowser.updates.models import CANONICAL_UPDATE_KINDS
    from metabrowser.updates.verbs import describe_event_verb

    require_node()
    cases: list[tuple[str, dict[str, Any] | None]] = [
        *((kind, None) for kind in sorted(CANONICAL_UPDATE_KINDS)),
        ("release", {"is_prerelease": True}),
        ("opened", {"action": "reopened"}),
        ("opened", {"draft": True}),
        ("issue-opened", {"action": "reopened"}),
        ("issue-closed", {"state_reason": "completed"}),
        ("issue-closed", {"state_reason": "not_planned"}),
        ("issue-closed", {"state_reason": "duplicate"}),
        ("commit", {"is_merge": True}),
        ("custom-plugin-event", None),
    ]
    model_path = ROOT / "src" / "metabrowser" / "builtin_plugins" / "folder" / "activity-model.js"
    script = (
        f"const cases = {json.dumps(cases)};\n"
        f"import({json.dumps(model_path.as_uri())}).then((m) => {{\n"
        "  const out = cases.map(([kind, detail]) => {\n"
        "    const d = m.describeEventVerb(kind, detail);\n"
        "    return { kind, detail, verb: d.verb, badge: d.badge, tone: d.tone, tier: d.tier, icon: d.icon };\n"
        "  });\n"
        "  process.stdout.write(JSON.stringify(out));\n"
        "});\n"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    js_results = json.loads(result.stdout)
    for (kind, detail), js_desc in zip(cases, js_results, strict=True):
        py_desc = describe_event_verb(kind, detail)
        assert (js_desc["verb"], js_desc["badge"], js_desc["tone"], js_desc["tier"]) == (
            py_desc.verb,
            py_desc.badge,
            py_desc.tone,
            py_desc.tier,
        ), f"verb mismatch for {(kind, detail)!r}: js={js_desc!r} py={py_desc!r}"
        assert js_desc["icon"], f"missing icon for {(kind, detail)!r}"


def test_activity_model_issue_url_localization_verifies_repo_number_and_anchor() -> None:
    require_node()
    model_path = ROOT / "src" / "metabrowser" / "builtin_plugins" / "folder" / "activity-model.js"
    script = (
        f"import({json.dumps(model_path.as_uri())}).then((m) => {{\n"
        "  const base = { type: 'event', kind: 'issue-comment', title: 'Comment', updated_at: '2026-12-20T00:00:00Z', subject: { type: 'issue', id: '42' } };\n"
        "  const repo = { owner: 'octo', name: 'demo' };\n"
        "  const out = {\n"
        "    sameRepo: m.describeFeedRow({ ...base, href: 'https://github.com/octo/demo/issues/42#issuecomment-910001' }, { repository: repo }),\n"
        "    crossRepo: m.describeFeedRow({ ...base, href: 'https://github.com/other/repo/issues/42#issuecomment-910001' }, { repository: repo }),\n"
        "    wrongNumber: m.describeFeedRow({ ...base, href: 'https://github.com/octo/demo/issues/99' }, { repository: repo }),\n"
        "    zeroAnchor: m.describeFeedRow({ ...base, href: 'https://github.com/octo/demo/issues/42#issuecomment-0' }, { repository: repo }),\n"
        "    noRepo: m.describeFeedRow({ ...base, href: 'https://github.com/octo/demo/issues/42' }),\n"
        "  };\n"
        "  process.stdout.write(JSON.stringify(Object.fromEntries(Object.entries(out).map(([k, v]) => [k, { href: v.href, external: v.external }]))));\n"
        "});\n"
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "sameRepo": {"href": "/issue/42#issuecomment-910001", "external": False},
        "crossRepo": {
            "href": "https://github.com/other/repo/issues/42#issuecomment-910001",
            "external": True,
        },
        "wrongNumber": {"href": "https://github.com/octo/demo/issues/99", "external": True},
        "zeroAnchor": {
            "href": "https://github.com/octo/demo/issues/42#issuecomment-0",
            "external": True,
        },
        "noRepo": {"href": "https://github.com/octo/demo/issues/42", "external": True},
    }
