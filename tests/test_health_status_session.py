"""Cloud Status & Activity popover (static/health-status.js), held to its invariants.

``tests/dom/health-status-session.js`` runs the unmodified production ``static/health-status.js``
alongside ``static/refresh-plan.js`` and ``builtin_plugins/event_log/event-log-views.js``
without a browser, and ``tests/golden/cli-ui-health-status.tryscript.md`` pins its transcript.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "health-status-session.js"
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


def test_describe_health_preserves_two_plane_precedence_and_plain_folder_invariant(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["describeHealth aggregates Plane A and Plane B with plain-folder invariant"]
    by_name = {case["name"]: case for case in step["cases"]}

    # Plain local folder stays online even when the browser has no internet connection.
    assert (
        by_name["plain local folder invariant (navigator offline stays online)"]["level"]
        == "online"
    )
    assert (
        by_name["plain local folder invariant (navigator offline stays online)"]["defaultTab"]
        == "timeline"
    )

    # A remote provider on a folder or any mirror/checkout honors Plane B offline signals.
    assert by_name["folder with remote provider offline"]["level"] == "offline"
    assert by_name["mirror offline via navigator"]["level"] == "offline"
    assert by_name["mirror working offline manually"]["level"] == "offline"
    assert by_name["mirror working offline manually"]["manualOffline"] is True

    # Degraded or SSE reconnecting opens on Errors by default.
    assert by_name["mirror degraded subsystem"]["level"] == "degraded"
    assert by_name["mirror degraded subsystem"]["defaultTab"] == "errors"
    assert by_name["SSE reconnecting degrades plane A"]["level"] == "degraded"

    # Plane A unreachable overrides everything, including manual offline.
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["level"]
        == "disconnected"
    )
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["defaultTab"] == "errors"
    )


def test_scale_activity_bars_bounds_heights_and_prioritizes_errors(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "scaleActivityBars pads to barCount and computes stacked shares and byte breakdown"
    ]
    assert step["headerCount"] == 12
    assert step["wideCount"] == 24
    trailing = step["trailingFive"]
    assert [bar["kind"] for bar in trailing] == ["idle", "local", "upstream", "error", "upstream"]
    assert trailing[0]["height"] == 0
    assert trailing[0]["shares"] == {"local": 0, "upstream": 0, "error": 0}
    for bar in trailing[1:]:
        assert 0.15 <= bar["height"] <= 1.0
        assert abs(sum(bar["shares"].values()) - 1.0) <= 0.002
    assert trailing[-1]["height"] == 1
    assert trailing[2]["shares"]["local"] > 0 and trailing[2]["shares"]["upstream"] > 0
    assert trailing[2]["bytesIn"] == 65536 and trailing[2]["bytesOut"] == 4096
    assert step["onlineSummary"]["text"].startswith("2m:")
    assert step["onlineSummary"]["rateWindowSeconds"] == 10
    assert step["onlineSummary"]["bucketSeconds"] == 5
    assert step["onlineSummary"]["rateInLabel"].startswith("↓ ") and step["onlineSummary"][
        "rateInLabel"
    ].endswith("/s")
    assert step["onlineSummary"]["rateOutLabel"].startswith("↑ ") and step["onlineSummary"][
        "rateOutLabel"
    ].endswith("/s")
    assert "2m ↓ " in step["onlineSummary"]["totalsLabel"]
    assert "2m total:" in step["onlineSummary"]["bandwidthTip"]
    assert step["offlineSummary"]["text"].startswith("Local only · 2m:")
    assert step["liveTip"].startswith("Now (live 5s):")
    assert "↓ " in step["liveTip"] and "↑ " in step["liveTip"]


def test_activity_conveyor_phase_locks_wraps_cleanly_and_pauses_when_idle(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "createActivityConveyor phase-locks to server slots, hands off live bar seamlessly, "
        "respects reduced motion, and pauses rAF when idle or hidden"
    ]
    assert step["initial"] == {
        "slot": 100,
        "phase": 0.25,
        "liveKind": "upstream",
        "lastHistoryKind": "local",
        "running": True,
    }
    assert step["midBucket"] == {"slot": 100, "phase": 0.75}
    assert step["afterWrap"] == {
        "slot": 101,
        "phase": 0,
        "liveKind": "idle",
        "lastHistoryKind": "upstream",
        "secondLastHistoryKind": "local",
    }
    assert step["reducedMotion"] == {"phase": 0, "running": False}
    assert step["runningWhileHidden"] is False
    assert step["afterIdle"] == {"active": False, "phase": 0, "running": False}
    assert step["boundedSlotCount"] <= 32


def test_render_health_tooltip_escapes_html_and_avoids_internal_jargon(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["renderHealthTooltipHtml emits escaped .tip-name and .tip-detail copy"]
    banned = ("cache", "queue", "SSE", "subprocess", "worker", "HTTP ", "Failed to", "Error:")
    for item in step["tooltips"]:
        html = item["html"]
        assert 'class="tip-name"' in html
        assert 'class="tip-detail"' in html
        for word in banned:
            assert word not in html, (item["level"], word)
    degraded = next(item["html"] for item in step["tooltips"] if item["level"] == "degraded")
    assert "&lt;paused&gt; &amp; slow." in degraded


def test_health_monitor_etag_cadence_visibility_pause_and_plane_a_hooks(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "createHealthMonitor polls with ETag 304, parses activity clock headers, switches "
        "10s/500ms/250ms cadence, pauses when hidden, and tracks Plane A/B actions"
    ]
    assert step["afterInitial"] == {
        "level": "degraded",
        "drainedProviders": True,
        "idleDelayMs": 10000,
        "activitySlot": 100,
    }
    assert step["afterProviderRelease"] == "online"
    assert step["after304"] == {
        "level": "online",
        "delayMs": 10000,
        "activitySlot": 110,
        "slotOffsetMs": 340,
    }
    assert step["afterGlide"] == {"delayMs": 500}
    assert step["afterOpen"] == {"delayMs": 250, "inFlightUpstream": 1}
    assert step["timersWhileHidden"] == 0
    assert step["afterManualOffline"] == {"level": "offline", "manualOffline": True}
    assert step["planeA"] == {
        "afterFetchError": "disconnected",
        "afterFetchOk": "online",
        "afterSseReconnecting": "degraded",
        "afterSseUnreachable": "disconnected",
        "afterSseOk": "online",
    }

    requests = step["requests"]
    assert requests[0]["method"] == "GET" and requests[0]["ifNoneMatch"] is None
    assert requests[1]["method"] == "GET" and requests[1]["ifNoneMatch"] == '"h-1"'
    posts = [req for req in requests if req["method"] == "POST"]
    assert [post["body"] for post in posts] == [
        {"manual_offline": True, "reason": "user_manual_offline"},
        {"manual_offline": False, "reason": "user_manual_online"},
        {"hint": "online", "reason": "user_check"},
    ]


def test_mounted_control_lazy_loads_event_log_and_keeps_tooltip_pointer_only(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "mountNetworkStatusControl wires button, pointer-only tooltip, dismissible popover, lazy event-log minibrowser, GitHub API tab, and full-logs overlay"
    ]
    before = step["beforeOpen"]
    assert before["dataTipRemoved"] is True
    assert before["healthAttr"] == "degraded"
    assert before["manualOfflineAttr"] == "false"
    assert before["pluginLoadsBeforeOpen"] == 0
    assert before["hasStateDot"] is False
    assert before["meterBeforeIcon"] is True
    # Header thumbnail shows exactly 12 completed history bars (no sliced 13th bar, no live
    # bar, no divider) so newly completed bars fade in whole cleanly at rollover.
    assert before["headerHistoryCount"] == 12
    assert before["headerLiveCount"] == 0
    assert before["headerDividerCount"] == 0
    assert before["headerTrailingBarKinds"] == ["idle", "local"]

    # Popover header pairs status badge + Work offline cleanly (no redundant Check now button).
    assert step["headerGrouping"] == {
        "headerTopChildren": ["network-status-status-group"],
        "statusGroupChildren": [
            "file-header-badge network-status-badge",
            "network-status-offline-host",
        ],
    }
    assert [t["id"] for t in step["tabLabels"]] == [
        "timeline",
        "errors",
        "kinds",
        "latency",
        "github",
    ]
    assert step["legendOnline"]["offlineAttr"] == "false"
    assert step["legendOnline"]["legendKeys"] == ["local", "upstream", "error"]
    assert step["legendOnline"]["apiLabel"] == "Remote API"
    assert step["legendOnline"]["inflightInLegend"] is True
    assert step["legendOnline"]["inflightInMeterRow"] is False
    assert step["legendOnline"]["inflightText"] == "3 active"
    assert step["legendOnline"]["inflightTip"] == "1 remote · 2 local active"
    assert step["legendOnline"]["summary"].startswith("2m:")
    assert step["legendOnline"]["bwOrder"] == [
        "network-status-bw-totals",
        "network-status-bw-down",
        "network-status-bw-up",
    ]
    assert step["legendOnline"]["bwDown"].startswith("↓ ") and step["legendOnline"][
        "bwDown"
    ].endswith("/s")
    assert step["legendOnline"]["bwUp"].startswith("↑ ") and step["legendOnline"]["bwUp"].endswith(
        "/s"
    )
    assert step["legendOnline"]["bwTotals"].startswith("2m ↓ ")
    assert "2m total:" in step["legendOnline"]["bwTip"]
    assert step["legendOnline"]["footer"] == {
        "writerHidden": True,
        "logPath": "~/.local/state/metabrowser/events",
        "hasFailuresJsonLink": False,
        "hasCliPill": False,
        "hasOpenFullBtn": True,
    }
    assert step["legendOnline"]["wideDividerCount"] == 0
    assert step["legendOnline"]["wideLiveTip"].startswith("Now (live 5s):")
    assert step["legendOnline"]["wideLiveSegments"] == {
        "local": "true",
        "upstream": "true",
        "error": "true",
    }
    assert step["legendOnline"]["badgeHasClonedCloud"] is True

    assert step["legendOffline"]["headerMeterOffline"] == "true"
    assert step["legendOffline"]["buttonManualOffline"] == "true"
    assert step["legendOffline"]["badgeManualOffline"] == "true"
    assert step["legendOffline"]["legendOfflineAttr"] == "true"
    assert step["legendOffline"]["apiPaused"] == "true"
    assert step["legendOffline"]["apiLabel"] == "Remote API (paused)"
    assert step["legendOffline"]["summary"].startswith("Local only · 2m:")
    assert step["liveStreaming"] == {
        "refreshedOnActivityChange": True,
        "pausedWhileScrolled": True,
        "flushedOnScrollTop": True,
        "refreshedOnReopen": True,
    }

    # Pointer-only tooltip: exactly one show on mouseenter (not re-fired on focus or update).
    assert [ev["type"] for ev in step["tooltipEvents"]] == ["show", "hide", "hide", "hide"]
    assert step["pluginLoadsAfterOpen"] == 1
    assert step["panelClassName"] == "menu network-status-panel"
    assert [ev["type"] for ev in step["menuEvents"]] == [
        "register",
        "opened",
        "closed",
        "opened",
        "closed",
        "dispose",
    ]
    assert step["githubHasTotals"] is True
    assert step["fullOverlay"] == {"opened": True, "closedOnEscape": True}


def test_refresh_probes_when_offline_and_live_minibrowser_switches_routes_and_filters(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "refresh-plan probes connectivity while offline and event-log live minibrowser queries live routes"
    ]
    assert step["refreshEvents"] == [
        "notifyRefresh:true",
        "network.checkNow",
        "rereadFiles",
        "notifyRefresh:false",
    ]
    assert step["liveRequests"] == [
        {"route": "errors", "params": {"filter": "network", "limit": "40"}},
        {"route": "slowest", "params": {"filter": "network", "limit": "40"}},
        {"route": "slowest", "params": {"kind": "probe", "filter": "network", "limit": "40"}},
        {"route": "slowest", "params": {"kind": "probe", "filter": "all", "limit": "40"}},
        {
            "route": "timeline",
            "params": {"kind": "probe", "order": "newest", "filter": "all", "limit": "40"},
        },
        {
            "route": "timeline",
            "params": {"kind": "probe", "order": "newest", "filter": "all", "limit": "40"},
        },
    ]
    assert step["liveViewChanges"] == ["latency", "timeline"]
    assert step["liveFilterChanges"] == ["all"]
    assert step["silentRefreshCheck"] == {
        "rowKeysAfter": ["1:11", "1:10", "1:9"],
        "unchangedRowDomReused": True,
        "runningToneBefore": "unfinished",
        "runningToneAfter": "ok",
    }
