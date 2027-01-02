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
        ["node", str(SESSION), "all"],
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
    assert by_name["mirror offline via navigator"]["label"] == "Offline"
    assert by_name["mirror working offline manually"]["level"] == "offline"
    assert by_name["mirror working offline manually"]["manualOffline"] is True
    assert by_name["mirror working offline manually"]["label"] == "Offline"
    assert (
        by_name["mirror working offline manually"]["summary"]
        == "Working offline. Local files stay available."
    )

    # Degraded or SSE reconnecting opens on Errors by default.
    assert by_name["mirror degraded subsystem"]["level"] == "degraded"
    assert by_name["mirror degraded subsystem"]["label"] == "Degraded"
    assert by_name["mirror degraded subsystem"]["defaultTab"] == "errors"
    assert by_name["SSE reconnecting degrades plane A"]["level"] == "degraded"

    # Plane A unreachable overrides everything, including manual offline.
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["level"]
        == "disconnected"
    )
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["label"] == "No server"
    )
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["summary"]
        == "The local Metabrowser server is not responding."
    )
    assert (
        by_name["Plane A unreachable overrides online and manual offline"]["defaultTab"] == "errors"
    )

    # Local external-tool degradation (`depends_on_remote: false`) surfaces local copy instead
    # of misleading remote-update copy on both plain folders and online checkouts.
    folder_tool = by_name["folder degraded local tool (depends_on_remote: false)"]
    assert folder_tool["level"] == "degraded"
    assert folder_tool["label"] == "Degraded"
    assert folder_tool["defaultTab"] == "errors"
    assert folder_tool["summary"] == "fdu failed (2 consecutive failures)."
    assert "remote" not in folder_tool["summary"].lower()
    assert folder_tool["detailLines"] == []

    checkout_tool = by_name["checkout degraded local tool only (depends_on_remote: false)"]
    assert checkout_tool["level"] == "degraded"
    assert checkout_tool["summary"] == "fdu failed (2 consecutive failures)."
    assert "remote" not in checkout_tool["summary"].lower()

    fallback_tool = by_name["folder degraded local tool without summary falls back to local copy"]
    assert fallback_tool["level"] == "degraded"
    assert fallback_tool["summary"] == "A local tool reported errors."


def test_scale_activity_bars_bounds_heights_and_prioritizes_errors(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "scaleActivityBars pads to barCount and computes stacked shares and byte breakdown"
    ]
    assert step["barSliceMode"] == "fixed"
    assert step["resolvedSliceModes"] == {
        "defaultMode": "fixed",
        "bytesMode": "bytes",
        "latencyMode": "latency",
        "invalidFallback": "fixed",
    }
    assert step["filterRegression"] == {
        "remoteFilteredToLocal": "idle",
        "byteOnlyFilteredToLocal": "local",
        "byteOnlyFilteredToRemote": "idle",
    }
    assert step["headerCount"] == 8
    assert step["wideCount"] == 24
    trailing = step["trailingSix"]
    assert [bar["kind"] for bar in trailing] == [
        "idle",
        "local",
        "git_sync",
        "api",
        "error",
        "api",
    ]
    assert trailing[0]["height"] == 0
    assert trailing[0]["shares"] == {"local": 0, "tool": 0, "gitSync": 0, "api": 0, "error": 0}
    for bar in trailing[1:]:
        assert 0.08 <= bar["height"] <= 1.0
        assert abs(sum(bar["shares"].values()) - 1.0) <= 0.002
    assert trailing[-1]["height"] == 1
    assert (
        trailing[3]["shares"]["local"] > 0
        and trailing[3]["shares"]["gitSync"] > 0
        and trailing[3]["shares"]["api"] > 0
    )
    assert trailing[3]["bytesIn"] == 65536 and trailing[3]["bytesOut"] == 4096
    assert step["onlineSummary"]["text"].startswith("4m:")
    assert "API" in step["onlineSummary"]["text"]
    assert "git sync" in step["onlineSummary"]["text"]
    assert step["onlineSummary"]["rateWindowSeconds"] == 10
    assert step["onlineSummary"]["bucketSeconds"] == 10
    assert step["onlineSummary"]["rateInLabel"].startswith("↓ ") and step["onlineSummary"][
        "rateInLabel"
    ].endswith("/s")
    assert step["onlineSummary"]["rateOutLabel"].startswith("↑ ") and step["onlineSummary"][
        "rateOutLabel"
    ].endswith("/s")
    assert "4m ↑ " in step["onlineSummary"]["totalsLabel"]
    assert step["onlineSummary"]["totalsLabel"].index("↑ ") < step["onlineSummary"][
        "totalsLabel"
    ].index("↓ ")
    assert "4m total:" in step["onlineSummary"]["bandwidthTip"]
    assert step["offlineSummary"]["text"].startswith("Local only · 4m:")
    assert step["liveTip"].startswith("Now (live 10s):")
    assert "↑ " in step["liveTip"] and "↓ " in step["liveTip"]
    assert step["liveTip"].index("↑ ") < step["liveTip"].index("↓ ")

    # 7-tuple tool_ok scaling, bottom-to-top stacking (git_sync -> api -> tool -> error -> local),
    # tie-break priority (error -> api -> gitSync -> tool -> local), 6-tuple backward compat,
    # and per-tool 4m summary formatting.
    assert step["toolTelemetry"] == {
        "legacySixTupleToolOk": 0,
        "toolOnlyKind": "tool",
        "toolOnlyCount": 3,
        "toolOnlyTip": "Now (live 10s): 3 tools · ↓ 8.0 KB",
        "toolFilteredHeader": "tool",
        "toolFilteredRemoteOnly": "idle",
        "mixedStackOrder": ["git_sync", "api", "tool", "tool", "error", "local"],
        "saturatedTieBreakCap4": {
            "error": 1,
            "api": 1,
            "gitSync": 1,
            "tool": 1,
            "local": 0,
        },
        "summaryWithBreakdown": "4m: 3 tools (fdu: 3) · 12 local",
        "summaryWithoutBreakdown": "4m: 3 tools",
        "offlineToolSummary": "Local only · 4m: 2 tools (fdu: 2)",
    }

    # Additive fixed-height request brick planning: 2 px contiguous slices (0 px gap, cap 7)
    # in the compact header thumbnail; 3 px bricks + 2 px gaps (cap 12, 58 px in 62 px track)
    # in the full-size popover chart so bricks and white-space gaps never alias on scaled
    # displays. Saturated bursts NEVER collapse into an unsubdivided solid slab — they fill
    # all `cap` bricks via largest-remainder with >= 1 brick per present category
    # (tie-break: error -> api -> gitSync -> tool -> local) and mark `overflow: True`.
    plans = step["tickPlans"]
    assert plans["idle"]["header"]["mode"] == "idle"
    assert plans["idle"]["popover"]["mode"] == "idle"
    assert plans["1-req"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 1,
        "bricks": 1,
        "overflow": False,
        "heightPx": 2,
        "local": 0,
        "tool": 0,
        "gitSync": 0,
        "api": 1,
        "error": 0,
    }
    assert plans["1-req"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 1,
        "bricks": 1,
        "overflow": False,
        "heightPx": 3,
        "local": 0,
        "tool": 0,
        "gitSync": 0,
        "api": 1,
        "error": 0,
    }
    assert plans["3-req-mixed"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 3,
        "bricks": 3,
        "overflow": False,
        "heightPx": 6,
        "local": 1,
        "tool": 0,
        "gitSync": 0,
        "api": 2,
        "error": 0,
    }
    assert plans["3-req-mixed"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 3,
        "bricks": 3,
        "overflow": False,
        "heightPx": 13,
        "local": 1,
        "tool": 0,
        "gitSync": 0,
        "api": 2,
        "error": 0,
    }
    # 5 requests fill the 5-slice header (10 px, overflow=False) and stack as
    # 5 spaced 3 px bricks + 2 px gaps (23 px) in the popover, independent of byte volume.
    assert plans["5-req-low-bytes"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 5,
        "bricks": 5,
        "overflow": False,
        "heightPx": 10,
        "local": 2,
        "tool": 0,
        "gitSync": 0,
        "api": 3,
        "error": 0,
    }
    assert plans["5-req-low-bytes"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 5,
        "bricks": 5,
        "overflow": False,
        "heightPx": 23,
        "local": 2,
        "tool": 0,
        "gitSync": 0,
        "api": 3,
        "error": 0,
    }
    assert plans["5-req-high-bytes"]["header"] == plans["5-req-low-bytes"]["header"]
    # 12 requests saturate the 5-slice header (10 px, overflow=True) and fit 1:1 in the
    # 12-brick default popover track (58 px, overflow=False).
    assert plans["12-req-all-cats"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 12,
        "bricks": 5,
        "overflow": True,
        "heightPx": 10,
        "local": 1,
        "tool": 0,
        "gitSync": 1,
        "api": 2,
        "error": 1,
    }
    assert plans["12-req-all-cats"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 12,
        "bricks": 12,
        "overflow": False,
        "heightPx": 58,
        "local": 3,
        "tool": 0,
        "gitSync": 3,
        "api": 4,
        "error": 2,
    }
    # 25-req burst: exact proportional 3:1:1 split in the 5-slice header; largest-remainder
    # tie-breaks gitSync over local in the 12-brick popover.
    assert plans["25-req-burst"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 25,
        "bricks": 5,
        "overflow": True,
        "heightPx": 10,
        "local": 1,
        "tool": 0,
        "gitSync": 1,
        "api": 3,
        "error": 0,
    }
    assert plans["25-req-burst"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 25,
        "bricks": 12,
        "overflow": True,
        "heightPx": 58,
        "local": 2,
        "tool": 0,
        "gitSync": 3,
        "api": 7,
        "error": 0,
    }
    # 30-req skewed burst (1 error, 1 API, 1 gitSync, 27 local): >= 1 brick guaranteed for every
    # present category in both header and popover.
    assert plans["30-req-skewed-all-cats"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 30,
        "bricks": 5,
        "overflow": True,
        "heightPx": 10,
        "local": 2,
        "tool": 0,
        "gitSync": 1,
        "api": 1,
        "error": 1,
    }
    assert plans["30-req-skewed-all-cats"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 30,
        "bricks": 12,
        "overflow": True,
        "heightPx": 58,
        "local": 9,
        "tool": 0,
        "gitSync": 1,
        "api": 1,
        "error": 1,
    }
    # Byte-only bucket renders 1 fixed local brick (never a stretched slab).
    assert plans["bytes-only"]["header"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 0,
        "bricks": 1,
        "overflow": False,
        "heightPx": 2,
        "local": 1,
        "tool": 0,
        "gitSync": 0,
        "api": 0,
        "error": 0,
    }
    assert plans["bytes-only"]["popover"] == {
        "mode": "discrete",
        "sliceMode": "fixed",
        "totalOps": 0,
        "bricks": 1,
        "overflow": False,
        "heightPx": 3,
        "local": 1,
        "tool": 0,
        "gitSync": 0,
        "api": 0,
        "error": 0,
    }
    # Live bar stacks slices chronologically as they arrive without reshuffling earlier bricks,
    # preserves earliest arrivals under saturation, and clears cleanly when idle.
    seq = step["liveArrivalSequence"]
    assert seq[0] == ["api"]
    assert seq[1] == ["api", "local", "local"]
    assert seq[2] == ["api", "local", "local", "git_sync"]
    assert seq[3] == ["api", "local", "local", "git_sync", "api"]
    assert seq[4] == ["api", "local", "local", "git_sync", "api", "error"]
    assert len(seq[5]) == 12 and seq[5][:6] == seq[4]
    assert seq[6] == []
    # Popover max stack size starts at 12, steps up monotonically in 4-slice increments,
    # never shrinks back down on quieter traffic, and respects the 24-slice safety ceiling.
    assert step["popoverCapacitySteps"] == [
        {"peak": 4, "cap": 12},
        {"peak": 12, "cap": 12},
        {"peak": 13, "cap": 16},
        {"peak": 8, "cap": 16},
        {"peak": 17, "cap": 20},
        {"peak": 22, "cap": 24},
        {"peak": 5, "cap": 24},
        {"peak": 60, "cap": 24},
    ]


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
        "liveKind": "api",
        "lastHistoryKind": "local",
        "running": True,
    }
    assert step["midBucket"] == {"slot": 100, "phase": 0.75}
    assert step["afterWrap"] == {
        "slot": 101,
        "phase": 0,
        "liveKind": "idle",
        "lastHistoryKind": "api",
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
    assert step["afterOpen"] == {"delayMs": 250, "inFlightApi": 1}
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
    assert step["toolFolderCadence"] == {
        "folderIdleDelayMs": 30000,
        "folderToolInFlightDelayMs": 250,
        "folderToolInFlightSnap": {"tool": 1, "byTool": {"fdu": 1}},
        "folderToolGlideDelayMs": 500,
        "requests": [
            {"method": "GET", "url": "/api/health"},
            {"method": "GET", "url": "/api/health"},
            {"method": "GET", "url": "/api/health"},
        ],
    }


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
    # Header thumbnail shows 8 completed remote-only history bars (skipping Local traffic).
    assert before["headerHistoryCount"] == 8
    assert before["headerLiveCount"] == 0
    assert before["headerDividerCount"] == 0
    assert before["headerConveyorActiveOnLocalOnly"] is False
    assert before["headerConveyorPhaseOnLocalOnly"] == 0
    assert before["headerTrailingBarKinds"] == ["idle", "idle"]
    assert before["headerTrailingBarTicks"] == [
        {"mode": "idle", "count": 0},
        {"mode": "idle", "count": 0},
    ]
    # Closed header conveyor wakes and paints discrete tool bricks for 7-tuple tool_ok > 0.
    assert step["headerClosedToolCheck"] == {
        "conveyorActiveOnTool": True,
        "trailingBarKind": "tool",
        "trailingToolTicks": 2,
    }

    # Popover header pairs fixed-width status badge + Work offline + Refresh on left and
    # active/idle badge on upper right, with the unified interactive category chooser
    # directly above the chart.
    assert step["headerGrouping"] == {
        "headerTopChildren": ["network-status-status-group", "network-status-inflight"],
        "statusGroupChildren": [
            "file-header-badge-slot network-status-badge-slot",
            "network-status-offline-host",
            "btn nav-refresh network-status-refresh-btn",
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
    assert step["legendOnline"]["legendKeys"] == ["api", "git_sync", "tool", "local", "error"]
    assert step["legendOnline"]["legendLabels"] == ["API", "Git Sync", "Tools", "Local", "Errors"]
    assert step["legendOnline"]["legendToggleStates"] == [
        ["api", "true"],
        ["git_sync", "true"],
        ["tool", "true"],
        ["local", "false"],
    ]
    assert step["legendOnline"]["legendAboveMeter"] is True
    assert all(step["legendOnline"]["legendTips"])
    assert step["legendOnline"]["inflightInHeaderTop"] is True
    assert step["legendOnline"]["inflightInLegend"] is False
    assert step["legendOnline"]["inflightInMeterRow"] is False
    assert step["legendOnline"]["inflightText"] == "4 active"
    assert step["legendOnline"]["inflightTip"] == "1 API · 1 git sync · 2 local active"
    assert step["legendOnline"]["summary"].startswith("4m:")
    assert "local" not in step["legendOnline"]["summary"]
    assert step["legendOnline"]["bwOrder"] == [
        "network-status-bw-totals",
        "network-status-bw-up",
        "network-status-bw-down",
    ]
    assert step["legendOnline"]["bwDown"].startswith("↓ ") and step["legendOnline"][
        "bwDown"
    ].endswith("/s")
    assert step["legendOnline"]["bwUp"].startswith("↑ ") and step["legendOnline"]["bwUp"].endswith(
        "/s"
    )
    assert step["legendOnline"]["bwTotals"].startswith("4m ↑ ")
    assert "4m total:" in step["legendOnline"]["bwTip"]
    assert step["legendOnline"]["footer"] == {
        "writerHidden": True,
        "logPath": "~/.local/state/metabrowser/events",
        "hasFailuresJsonLink": False,
        "hasCliPill": False,
        "hasOpenFullBtn": True,
    }
    assert step["legendOnline"]["wideDividerCount"] == 0
    assert step["legendOnline"]["wideLiveTip"].startswith("Now (live 10s):")
    assert step["legendOnline"]["wideLiveOrderMode"] == "chronological"
    assert step["legendOnline"]["wideLiveTickMode"] == "discrete"
    assert step["legendOnline"]["wideLiveOverflow"] == "false"
    assert step["legendOnline"]["wideBarWidthVar"].endswith("px")
    assert step["legendOnline"]["wideLiveTickCounts"] == {
        "local": 0,
        "gitSync": 1,
        "api": 1,
        "error": 2,
    }
    assert step["legendOnline"]["wideLiveOrder"] == [
        "git_sync",
        "api",
        "error",
        "error",
    ]
    assert step["legendAfterEnableLocal"] == {
        "localPressed": "true",
        "summary": "4m: 1 API · 1 git sync · 2 local · 2 errors",
        "wideLiveTickCounts": {
            "local": 1,
            "gitSync": 1,
            "api": 1,
            "error": 2,
        },
        "wideLiveOrder": [
            "git_sync",
            "api",
            "error",
            "error",
            "local",
        ],
    }
    assert step["legendOnline"]["badgeHasClonedCloud"] is True
    assert step["legendOnline"]["badgeLabel"] == "Degraded"
    assert step["legendOnline"]["badgeSizers"] == [
        "Online",
        "Degraded",
        "GitHub slow",
        "Offline",
        "GitHub offline",
        "No server",
        "Reconnecting",
    ]

    assert step["legendOffline"]["headerMeterOffline"] == "true"
    assert step["legendOffline"]["buttonManualOffline"] == "true"
    assert step["legendOffline"]["badgeManualOffline"] == "true"
    assert step["legendOffline"]["badgeLabel"] == "Offline"
    assert step["legendOffline"]["legendOfflineAttr"] == "true"
    assert step["legendOffline"]["apiPaused"] == "true"
    assert step["legendOffline"]["gitSyncPaused"] == "true"
    assert step["legendOffline"]["toolPaused"] == "false"
    assert "paused" in step["legendOffline"]["apiTip"]
    assert "paused" in step["legendOffline"]["gitSyncTip"]
    assert "active while offline" in step["legendOffline"]["toolTip"]
    assert step["legendOffline"]["summary"] == "Local only · 4m: Local hidden"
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
    assert step["githubLatencyClasses"] == {
        "statValues": ["latency-normal", "latency-moderate"],
        "laneMedians": ["latency-normal", "latency-normal"],
    }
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
    # Compact popover removes cluttered raw Kind/Status/At least/Order bar, renders 4 color-coded
    # category chips (never allowing 0), shows semantic traffic badges without noisy "ok", and
    # locks a 4-column summary strip (Records | Spans | Unfinished | Covers, no From column).
    compact = step["compactPopoverCheck"]
    assert compact["hasRawFilterBar"] is False
    assert compact["chipValues"] == ["api", "git_sync", "tool", "local"]
    assert compact["chipLabels"] == ["API", "Git Sync", "Tools", "Local"]
    assert compact["summaryIsCompactGrid"] is True
    assert compact["summaryCoversNodeReused"] is True
    assert [s["label"] for s in compact["summaryStats"]] == [
        "Records",
        "Spans",
        "Unfinished",
        "Covers",
    ]
    assert compact["summaryStats"][2]["zero"] == "false"
    assert compact["summaryStats"][3]["tip"] == "From 2026-12-25 10:00:00 UTC"
    assert compact["summaryStatsAfterInPlaceRefresh"][2] == {
        "label": "Unfinished",
        "value": "0",
        "zero": "true",
        "tip": None,
    }
    assert compact["summaryStatsAfterInPlaceRefresh"][3]["tip"] == "From 2026-12-25 10:00:00 UTC"
    assert [s["label"] for s in compact["summaryStatsZeroUnfinished"]] == [
        "Records",
        "Spans",
        "Unfinished",
        "Covers",
    ]
    assert compact["summaryStatsZeroUnfinished"][2] == {
        "label": "Unfinished",
        "value": "0",
        "zero": "true",
    }
    assert compact["compactRowsBefore"] == [
        {
            "key": "1:10",
            "headline": "Sync repository mirror",
            "headlineProse": True,
            "subtitle": "",
            "badge": "api",
            "traffic": "api",
            "latencyClass": "latency-normal",
            "outcome": "running",
            "runningSpinner": True,
        },
        {
            "key": "1:9",
            "headline": "gh api graphql -f owner=octo -f name=demo -F p0=12 -F p1=13",
            "headlineProse": False,
            "subtitle": "Fetch 2 pull request summaries (VisiblePullCores)",
            "badge": "api",
            "traffic": "api",
            "latencyClass": "latency-fast",
            "outcome": "",
            "runningSpinner": False,
        },
    ]
    cli_detail = compact["cliDetailCheck"]
    assert cli_detail["summary"] == "Fetch 2 pull request summaries (VisiblePullCores)"
    assert "VisiblePullCores" in cli_detail["params"]
    assert "octo" in cli_detail["params"]
    assert "12" in cli_detail["params"]
    assert "query VisiblePullCores" in cli_detail["query"]
    assert "gh api graphql --hostname github.com" in cli_detail["command"]
    assert cli_detail["scrollableRegions"] == [
        {"tabIndex": 0, "role": "region", "label": "GraphQL query"},
        {"tabIndex": 0, "role": "region", "label": "Command"},
        {"tabIndex": 0, "role": "region", "label": "Raw attributes"},
    ]
    assert cli_detail["hasCallerJob"] is True
    assert cli_detail["hasEllipsisValue"] is False
    assert compact["categoriesAfterFinalToggle"] == ["api", "git_sync", "tool", "local"]
    assert compact["compactRequests"] == [
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "api,git_sync,tool", "limit": "40"},
        },
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "api,git_sync,tool", "limit": "40"},
        },
        {"route": "timeline", "params": {"order": "newest", "filter": "network", "limit": "40"}},
        {"route": "timeline", "params": {"order": "newest", "traffic": "api", "limit": "40"}},
        {"route": "timeline", "params": {"order": "newest", "filter": "network", "limit": "40"}},
        {
            "route": "timeline",
            "params": {"order": "newest", "traffic": "api,git_sync,tool", "limit": "40"},
        },
        {"route": "timeline", "params": {"order": "newest", "filter": "all", "limit": "40"}},
    ]

    # Full-page Event Log renames Outcome -> Status with distinct Never completed and In progress chips.
    assert step["fullStatusChips"] == {
        "label": "Status",
        "values": [
            "ok",
            "failed",
            "timeout",
            "cancelled",
            "abandoned",
            "never_completed",
            "in_progress",
        ],
        "options": [
            "Succeeded",
            "Failed",
            "Timed out",
            "Cancelled",
            "Abandoned",
            "Never completed",
            "In progress",
        ],
    }

    assert step["liveRequests"] == [
        {"route": "errors", "params": {"filter": "network", "limit": "40"}},
        {"route": "slowest", "params": {"filter": "network", "limit": "40"}},
        {
            "route": "slowest",
            "params": {"outcome": "in_progress", "filter": "network", "limit": "40"},
        },
        {"route": "slowest", "params": {"filter": "network", "limit": "40"}},
        {
            "route": "slowest",
            "params": {"outcome": "never_completed", "filter": "network", "limit": "40"},
        },
        {"route": "slowest", "params": {"filter": "network", "limit": "40"}},
        {"route": "slowest", "params": {"kind": "probe", "filter": "network", "limit": "40"}},
        {
            "route": "slowest",
            "params": {"kind": "probe", "traffic": "api,git_sync,tool", "limit": "40"},
        },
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
    assert step["liveCategoriesChanges"] == [
        ["api", "git_sync", "tool"],
        ["api", "git_sync", "tool", "local"],
    ]
    assert step["liveFilterChanges"] == ["all"]
    assert step["silentRefreshCheck"] == {
        "rowKeysAfter": ["1:11", "1:10", "1:9"],
        "unchangedRowDomReused": True,
        "runningToneBefore": "unfinished",
        "runningToneAfter": "ok",
        "runningSpinnerBefore": True,
        "runningSpinnerAfter": False,
    }
    # A3: silentRefresh preserves > 40 rows loaded via "Load more" at both root and expanded parent.
    assert step["paginationCheck"] == {
        "rootCountBeforeRefresh": 60,
        "totalRowsAfterSilentRefresh": 105,
        "silentRefreshLimits": [
            {"parent": None, "limit": "60"},
            {"parent": "1:1", "limit": "45"},
        ],
    }


def test_sse_health_update_delta_merges_cleanly_and_idle_304_skips_redundant_emits(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "SSE health.update merges delta without clobbering snapshot and idle 304 avoids "
        "redundant emissions"
    ]
    # A9: idle 304s do not fire redundant subscriber emissions while still updating activityClock.
    assert step["idle304"] == {
        "emits": 0,
        "slotAfterSameSlot304": {"headSlot": 200, "slotOffsetMs": 350},
        "slotAfterRolloverIdle304": {"headSlot": 201, "slotOffsetMs": 50},
    }
    # A1: HealthUpdate delta preserves mode, buckets, subsystems, and event_log.directory.
    assert step["sseDeltaImmediate"] == {
        "mode": "checkout",
        "level": "offline",
        "cause": "connect_timeout",
        "recoveryEpoch": 1,
        "buckets": [[0, 0, 0, 3, 256, 1024]],
        "eventLogDirectory": "~/.local/state/metabrowser/events",
        "subsystemIds": ["watcher"],
    }
    # Immediate revalidation GET /api/health fired without If-None-Match (ETag cleared).
    assert step["sseRequests"] == [
        {"method": "GET", "url": "/api/health", "ifNoneMatch": None},
        {"method": "GET", "url": "/api/health", "ifNoneMatch": None},
    ]


def test_full_logs_overlay_tracks_lazy_tab_click_and_keyboard_navigation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "openFullLogsOverlay tracks tab selection during lazy load and supports tablist "
        "keyboard navigation"
    ]
    assert step["fullEvents"] == [
        {"action": "mount", "view": "kinds"},
        {"action": "setView", "view": "latency"},
        {"action": "setView", "view": "timeline"},
        {"action": "setView", "view": "latency"},
        {"action": "setView", "view": "kinds"},
        {"action": "mount", "view": "timeline"},
        {"action": "popoverSetCategories", "categories": ["api", "git_sync", "tool", "local"]},
    ]
    assert step["selectedAfterKeys"] == ["By kind"]
    assert step["popoverCategoriesInitial"] == ["api", "git_sync", "tool"]
    assert step["popoverCategoriesAfterOverlaySync"] == ["api", "git_sync", "tool", "local"]


def test_fetch_plugin_data_stream_wakes_menumeter_after_250ms_and_clears_when_fast() -> None:
    """Slow progressive plugin streams nudge MenuMeter at 250 ms; fast streams clear the timer."""
    node = require_node()
    script = r"""
const assert = require("node:assert/strict");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");

(async () => {
  const timers = [];
  let nextId = 1;
  let wakeCalls = 0;
  let releaseSlow = null;

  const sandbox = createSdkSandbox({
    setTimeout(cb, ms) {
      const entry = { id: nextId++, cb, ms, cleared: false };
      timers.push(entry);
      return entry.id;
    },
    clearTimeout(id) {
      const entry = timers.find((t) => t.id === id);
      if (entry) entry.cleared = true;
    },
    MetabrowserNetworkStatus: {
      checkNow() {
        wakeCalls += 1;
      },
    },
    fetch: async (url) => {
      if (url.includes("/fast")) {
        return {
          ok: true,
          status: 200,
          headers: { get: (k) => (k.toLowerCase() === "content-type" ? "application/json" : null) },
          json: async () => ({ ok: true }),
        };
      }
      await new Promise((resolve) => {
        releaseSlow = resolve;
      });
      return {
        ok: true,
        status: 200,
        headers: { get: (k) => (k.toLowerCase() === "content-type" ? "application/json" : null) },
        json: async () => ({ slow: true }),
      };
    },
  });

  // 1. Fast call (<250 ms) arms the 250 ms timer and clears it in finally -> 0 wake calls.
  const fastResult = await sandbox.metabrowser.fetchPluginDataStream("code-analysis", "fast", {});
  assert.deepEqual(fastResult, { ok: true });
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, 250);
  assert.equal(timers[0].cleared, true);
  assert.equal(wakeCalls, 0);

  // 2. Slow call (>250 ms) fires checkNow() once when the 250 ms timer triggers, then clears cleanly.
  const slowPromise = sandbox.metabrowser.fetchPluginDataStream("code-analysis", "slow", {});
  assert.equal(timers.length, 2);
  assert.equal(timers[1].ms, 250);
  assert.equal(timers[1].cleared, false);
  timers[1].cb();
  assert.equal(wakeCalls, 1);
  releaseSlow();
  const slowResult = await slowPromise;
  assert.deepEqual(slowResult, { slow: true });
  assert.equal(timers[1].cleared, true);

  process.stdout.write(JSON.stringify({ ok: true }));
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"ok": True}


def test_diagnostics_strip_distinguishes_local_vs_remote_runs_check_now_and_shows_recent_recovery(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "diagnostics strip distinguishes local vs remote host failures, runs Check now, and shows subtle recent recovery"
    ]
    hosts = step["hostDescriptions"]
    assert hosts["localServerDown"]["label"] == "No server"
    assert "local Metabrowser server" in hosts["localServerDown"]["summary"]
    assert hosts["githubOffline"]["label"] == "GitHub offline"
    assert "api.github.com" in hosts["githubOffline"]["summary"]
    assert "connection timed out" in hosts["githubOffline"]["summary"]
    assert hosts["githubSlowDegraded"]["label"] == "GitHub slow"
    assert "api.github.com" in hosts["githubSlowDegraded"]["summary"]
    assert "TLS handshake timeout" in hosts["githubSlowDegraded"]["summary"]
    assert hosts["nonGithubOffline"]["label"] == "Offline"
    assert "gitlab.example.com" in hosts["nonGithubOffline"]["summary"]
    assert "DNS lookup failed" in hosts["nonGithubOffline"]["summary"]

    helpers = step["helperChecks"]
    assert helpers == {
        "causeTls": "TLS handshake failed",
        "causeTimeout": "connection timed out",
        "probeReachable": "Probe: reachable in 18 ms",
        "probeUnreachable": "Probe: unreachable (connection timed out)",
        "countdownFuture": "Next check in 8s",
        "countdownDue": "Check due now",
        "staleRecoveryIsNull": True,
        "manualRecoveryIsNull": True,
        "userCheckRecoveryFallsBackToOutageDetail": (
            "Recovered 2m ago after 20s degraded (api.github.com · TLS handshake timeout)"
        ),
        "staleEpisodeDetailNotLeaked": None,
    }

    assert step["healthyClean"] == {
        "hidden": True,
        "childCount": 0,
        "hasCheckBtn": False,
        "intervalCount": 0,
    }

    degraded = step["degradedState"]
    assert degraded["hidden"] is False
    assert degraded["mode"] == "active"
    assert degraded["badgeLabel"] == "GitHub slow"
    assert "api.github.com:" in degraded["hostLine"]
    assert "TLS handshake timeout" in degraded["hostLine"]
    assert degraded["probeLine"] == "Probe: reachable in 18 ms"
    assert degraded["countdownBeforeTick"] == "Next check in 8s"
    assert degraded["intervalActive"] is True
    assert step["countdownAfterTick"] == "Next check in 5s"
    assert step["countdownReopen"] == {
        "intervalCountWhileClosed": 0,
        "countdownOnReopen": "Next check in 3s",
        "intervalCountOnReopenFuture": 1,
        "countdownWhenAlreadyDue": "Check due now",
        "intervalCountWhenAlreadyDue": 0,
    }

    assert step["checkNowInFlight"] == {
        "sameButtonNode": True,
        "focusPreserved": True,
        "disabled": True,
        "ariaBusy": "true",
        "refreshingClass": True,
        "text": "Check now",
        "postedCount": 1,
        "postedBody": {"hint": "online", "reason": "user_check"},
    }

    recovered = step["recoveredState"]
    assert recovered["hidden"] is False
    assert recovered["mode"] == "recovered"
    assert recovered["badgeLabel"] == "Online"
    assert recovered["hasCheckBtn"] is False
    assert (
        recovered["summaryText"]
        == "Recovered 2m ago after 14s degraded (api.github.com · TLS handshake timeout)"
    )
    assert recovered["transitionCount"] == 2
    assert recovered["intervalCountAfterRecovery"] == 0

    assert step["disconnectedState"] == {
        "badgeLabel": "No server",
        "hostRowCount": 0,
        "hasCheckBtn": True,
        "intervalCount": 0,
    }

    errors_tab = step["errorsTabCheck"]
    assert errors_tab["headings"][0] == "Connectivity and probes · 4"
    assert errors_tab["headings"][1] == "Failures by cause · 1"
    assert [item["tone"] for item in errors_tab["connItems"]] == ["ok", "ok", "failed", "failed"]
    assert "online (recovered)" in errors_tab["connItems"][0]["text"]
    assert "probe reachable in 18 ms" in errors_tab["connItems"][0]["text"]
    assert "Probe api.github.com:443 · reachable in 18 ms" in errors_tab["connItems"][1]["text"]
    assert "TLS handshake timeout" in errors_tab["connItems"][2]["text"]
    assert "unreachable (connect timeout)" in errors_tab["connItems"][3]["text"]
    assert "other sites reachable" in errors_tab["connItems"][3]["text"]
    assert errors_tab["notFailuresLine"] == "Not failures: 2 expected ref checks."


def test_stack_page_honors_manual_offline_in_header_and_health_provider() -> None:
    """A4: Work offline (`__mbManualOffline`) suppresses Tier 1 stack notices and reports offline."""
    node = require_node()
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { pathToFileURL } = require("node:url");
const { withOperationalRequests } = require("./tests/dom/operational-requests-fixture.js");
const { Element, root, settle } = require("./tests/dom/github-pull-page-mount-behavior.js");

(async () => {
  const recorded = JSON.parse(
    fs.readFileSync(path.join(root, "tests/fixtures/github-stack-responses.json"), "utf8"),
  );
  const routeContext = { atob, btoa, TextDecoder, TextEncoder, Uint8Array };
  routeContext.window = routeContext;
  for (const name of ["navigation.js", "git-path.js"]) {
    const file = path.join(root, "src/metabrowser/static", name);
    vm.runInNewContext(fs.readFileSync(file, "utf8"), routeContext, { filename: file });
  }
  const winListeners = new Map();
  if (!Object.getOwnPropertyDescriptor(Element.prototype, "firstElementChild")) {
    Object.defineProperty(Element.prototype, "firstElementChild", {
      get() {
        return this.children[0] ?? null;
      },
      configurable: true,
    });
  }
  globalThis.Node = Element;
  globalThis.HTMLElement = Element;
  globalThis.document = {
    visibilityState: "visible",
    addEventListener() {},
    removeEventListener() {},
    createElement: (tag) => new Element(tag),
    createTextNode: (data) => String(data),
    importNode: () => new Element("svg"),
  };
  const timers = new Map();
  let nextTimerId = 1;
  globalThis.window = {
    navigator: { onLine: true },
    __mbManualOffline: false,
    location: { pathname: "/stack/70" },
    MetabrowserGitPath: routeContext.MetabrowserGitPath,
    MetabrowserNavigationRoute: routeContext.MetabrowserNavigationRoute,
    addEventListener(type, fn) {
      const set = winListeners.get(type) ?? new Set();
      set.add(fn);
      winListeners.set(type, set);
    },
    removeEventListener(type, fn) {
      winListeners.get(type)?.delete(fn);
    },
    setTimeout(callback) {
      const id = nextTimerId++;
      timers.set(id, callback);
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
  };
  globalThis.DOMParser = class {
    parseFromString() {
      return { body: { firstElementChild: null } };
    }
  };
  globalThis.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  let stackStatus = 200;
  globalThis.fetch = async (url) => {
    if (url.startsWith("/api/plugin/github/stack?")) {
      if (stackStatus !== 200) {
        return {
          ok: false,
          status: stackStatus,
          headers: { get: () => null },
          json: async () => ({ error: "Could not read stack." }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"s-1"' },
        json: async () => recorded.current,
      };
    }
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({ state: "current", stacks: [] }),
    };
  };

  const healthProviders = new Map();
  const baseSdk = require("./tests/dom/changed-files-tree-fixture.js").liveUpdateSdk();
  const refHelpers = require("./tests/dom/sdk-ref-fixture.js").refHelpers(document);
  const ages = require("./tests/dom/sdk-ref-fixture.js").agesFrom(document, () => ({
    label: "now",
    className: "age",
  }));
  const mb = {
    ...baseSdk,
    ...refHelpers,
    ...ages,
    titleNodes: (title) => [title],
    actorIdentity(name, { nameClass = "" } = {}) {
      const el = new Element("span");
      el.className = nameClass;
      el.textContent = name;
      return el;
    },
    formatTimestamp: () => "now",
    formatInteger: (value) => String(value),
    countPartsNodes: (parts) =>
      parts.map((part) => (typeof part === "string" ? part : (part.number ?? part.separator ?? ""))),
    shortCommit: (sha) => sha.slice(0, 7),
    changeSizeLine: ({ files: count }) => ({ text: `${count} files changed` }),
    changeSizeLineNodes: (line) => [line.text],
    mergeRefs(source, target) {
      const el = new Element("span");
      el.textContent = `${source.name} -> ${target.name}`;
      return el;
    },
    objects: {
      ...baseSdk.objects,
      registerHealthProvider(partId, fn) {
        healthProviders.set(partId, fn);
        return () => {
          if (healthProviders.get(partId) === fn) {
            healthProviders.delete(partId);
          }
        };
      },
    },
    getRegisteredView: () => ({
      summary: async () => ({ dispose() {} }),
      render: async () => ({ dispose() {} }),
    }),
    ensureKindAssets: async () => {},
    ensureAsset: async () => {},
    savedGitHubData: { label: "Reset saved data", failed: "Could not reset saved GitHub data.", reset: async () => true },
    shortcuts: { set() {}, clear() {} },
    whenIdle: () => () => {},
  };
  globalThis.window.metabrowser = mb;

  const stackMod = await import(
    pathToFileURL(path.join(root, "src/metabrowser/builtin_plugins/github/stack-page.js")).href
  ).then(withOperationalRequests);

  const host = new Element("div");
  const handle = stackMod.mountStackPage(host, { number: 70, tab: "changes" }, mb);
  await settle();
  const getHealth = healthProviders.get("github-stack");
  assert.equal(typeof getHealth, "function");
  assert.equal(getHealth().level, "online");

  // Trigger a read failure while online -> inline notice renders and health reports degraded.
  stackStatus = 503;
  const scheduled = [...timers.values()];
  timers.clear();
  for (const cb of scheduled) {
    cb();
  }
  await settle();
  assert.equal(getHealth().level, "degraded", "read error reports degraded while online");
  assert.ok(
    [...host.descendants()].some((el) => el.classes.has("github-pull-notice")),
    "inline notice renders while online",
  );

  // Toggle Work offline while navigator.onLine is still true.
  globalThis.window.__mbManualOffline = true;
  for (const fn of winListeners.get("metabrowser:connectivity") ?? []) {
    fn({ type: "metabrowser:connectivity" });
  }
  await settle();
  assert.equal(getHealth().level, "offline", "stackHealthSnapshot reports offline under __mbManualOffline");
  assert.equal(
    [...host.descendants()].filter((el) => el.classes.has("github-pull-notice")).length,
    0,
    "Tier 1 suppresses inline read/failed notices while rendered stack is manually offline",
  );

  handle.dispose();
  process.stdout.write(JSON.stringify({ ok: true }));
})().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
"""
    result = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"ok": True}
