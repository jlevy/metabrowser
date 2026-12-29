"""Layer 2 browserless two-plane connectivity scenario runner (``mb-m01n``).

``tests/dom/connectivity-scenario.js`` executes unmodified production shell and GitHub
plugin modules under a deterministic virtual clock, independent Plane A (browser <->
``metab``) and Plane B (``metab`` <-> Git origin / GitHub API) fault controls, synthetic
``EventSource`` streams (including silent half-open ``freeze()`` sockets), and a
route-aware fetch recorder separating ``planeALocal`` from ``planeBUpstream``.

These tests run the standalone CLI baseline suite, verify structured JSON output and
per-scenario invariants, confirm every required production module is exercised, enforce
the sub-two-second execution budget, and verify both CommonJS and ESM module reuse.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any, Final, TypedDict

import pytest

from tests.required_tools import require_node

ROOT: Final = Path(__file__).resolve().parents[1]
SESSION: Final = ROOT / "tests" / "dom" / "connectivity-scenario.js"
# Well under MAX_INNER_BOUND_S (tests/test_suite_gates.py); the suite itself finishes in < 0.5 s.
SESSION_TIMEOUT_S: Final = 20
MAX_WALL_DURATION_S: Final = 2.0

REQUIRED_PRODUCTION_MODULES: Final[frozenset[str]] = frozenset(
    {
        "static/app.js",
        "static/refresh-plan.js",
        "static/source-freshness.js",
        "static/source-ref-selector.js",
        "static/file-watches.js",
        "static/catalog-feed.js",
        "static/navigation.js",
        "static/plugin-sdk.js",
        "static/plugin-sdk-views.js",
        "builtin_plugins/diff/index.js",
        "builtin_plugins/github/guide-reads.js",
        "builtin_plugins/github/pull-page.js",
        "builtin_plugins/github/pulls-panel.js",
        "builtin_plugins/github/pulls-page.js",
        "builtin_plugins/github/row-lines.js",
        "builtin_plugins/github/pull-files-tree.js",
        "builtin_plugins/github/pull-stacks.js",
        "builtin_plugins/github/stack-page.js",
    }
)

EXPECTED_SCENARIOS: Final[tuple[str, ...]] = (
    "harness_primitives_and_two_plane_routing",
    "source_freshness_online_offline_reconnect",
    "navigation_connections_and_root_summary_backoff",
    "refresh_plan_partial_failure_resilience",
    "github_pull_page_two_plane_lifecycle",
    "github_pulls_panel_cached_offline_and_recovery",
    "github_stack_page_pending_and_plane_a_recovery",
    "sdk_views_object_store_and_outcome_policies",
    "shell_offline_resilience_invariants",
    "github_offline_resilience_invariants",
    "sse_watchdog_wake_and_stream_recovery",
    "client_request_deadlines_and_watch_catalog_recovery",
    "projection_store_connectivity_visibility_and_deadlines",
    "github_refresh_reconnect_and_standing_ask_invariants",
)


class ScenarioEntry(TypedDict):
    name: str
    passed: bool
    modules: list[str]
    metrics: dict[str, Any]


class ScenarioReport(TypedDict):
    ok: bool
    durationMs: float
    scenarios: list[ScenarioEntry]


class SuiteRun(TypedDict):
    report: ScenarioReport
    wall_seconds: float
    stderr: str


@pytest.fixture(scope="module")
def suite_run() -> SuiteRun:
    node = require_node()
    started = time.monotonic()
    completed = subprocess.run(
        [node, str(SESSION)],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    wall_seconds = time.monotonic() - started
    assert completed.returncode == 0, (
        f"connectivity-scenario.js exited with {completed.returncode}:\n"
        f"stdout: {completed.stdout!r}\nstderr: {completed.stderr!r}"
    )
    parsed: Any = json.loads(completed.stdout)
    assert isinstance(parsed, dict)
    report: ScenarioReport = parsed  # pyright: ignore[reportAssignmentType]
    return {
        "report": report,
        "wall_seconds": wall_seconds,
        "stderr": completed.stderr,
    }


def _by_name(suite_run: SuiteRun) -> dict[str, ScenarioEntry]:
    return {entry["name"]: entry for entry in suite_run["report"]["scenarios"]}


def test_baseline_connectivity_scenarios_pass_under_two_seconds(suite_run: SuiteRun) -> None:
    report = suite_run["report"]
    assert suite_run["stderr"] == ""
    assert report["ok"] is True
    assert suite_run["wall_seconds"] < MAX_WALL_DURATION_S, (
        f"baseline connectivity suite took {suite_run['wall_seconds']:.3f}s "
        f"(budget: {MAX_WALL_DURATION_S:.1f}s)"
    )
    assert report["durationMs"] < MAX_WALL_DURATION_S * 1000
    names = tuple(entry["name"] for entry in report["scenarios"])
    assert names == EXPECTED_SCENARIOS
    for entry in report["scenarios"]:
        assert entry["passed"] is True, entry


def test_every_required_production_module_is_exercised(suite_run: SuiteRun) -> None:
    exercised = {
        module for entry in suite_run["report"]["scenarios"] for module in entry["modules"]
    }
    missing = REQUIRED_PRODUCTION_MODULES - exercised
    assert missing == frozenset(), f"missing production modules: {sorted(missing)}"


def test_two_plane_metrics_and_eventsource_accounting(suite_run: SuiteRun) -> None:
    by_name = _by_name(suite_run)

    primitives = by_name["harness_primitives_and_two_plane_routing"]["metrics"]
    assert primitives["localCount"] == 3
    assert primitives["upstreamCount"] == 4
    assert primitives["eventsDispatched"] == 7
    assert primitives["eventSourceStats"] == {
        "created": 2,
        "open": 2,
        "close": 2,
        "reconnect": 1,
        "error": 1,
        "freeze": 1,
        "heartbeat": 1,
        "active": 0,
    }

    freshness = by_name["source_freshness_online_offline_reconnect"]["metrics"]
    assert freshness["localCount"] >= 6
    assert freshness["upstreamCount"] == 2

    navigation = by_name["navigation_connections_and_root_summary_backoff"]["metrics"]
    assert navigation["reconnects"] == 1
    assert navigation["finalFailures"] == 0

    refresh_plan = by_name["refresh_plan_partial_failure_resilience"]["metrics"]
    assert refresh_plan["upstreamCount"] == 1
    assert refresh_plan["localCount"] == 2

    pull_page = by_name["github_pull_page_two_plane_lifecycle"]["metrics"]
    assert pull_page["localCount"] >= 4
    assert pull_page["markdownPartsRendered"] == 1

    pulls_panel = by_name["github_pulls_panel_cached_offline_and_recovery"]["metrics"]
    assert pulls_panel["localCount"] >= 4
    assert pulls_panel["upstreamCount"] >= 1

    stack_page = by_name["github_stack_page_pending_and_plane_a_recovery"]["metrics"]
    assert stack_page["localCount"] >= 3
    assert stack_page["upstreamCount"] >= 1

    sdk_views = by_name["sdk_views_object_store_and_outcome_policies"]["metrics"]
    assert sdk_views["localCount"] >= 2
    assert sdk_views["starsAfterReconnect"] == 1205

    shell_invariants = by_name["shell_offline_resilience_invariants"]["metrics"]
    assert shell_invariants["invariantsVerified"] == 6

    github_invariants = by_name["github_offline_resilience_invariants"]["metrics"]
    assert github_invariants["invariantsVerified"] == 5

    sse_watchdog = by_name["sse_watchdog_wake_and_stream_recovery"]["metrics"]
    assert sse_watchdog["reconnects"] >= 4
    assert sse_watchdog["indexProgressRecovered"] is True

    deadlines = by_name["client_request_deadlines_and_watch_catalog_recovery"]["metrics"]
    assert deadlines == {
        "markdownRendered": 1,
        "guideRetriesSucceeded": True,
        "diffSignalPropagated": True,
        "freshnessPinRecovered": True,
        "refPinDeadlinesVerified": True,
        "fileWatchRecovered": True,
        "catalogFeedPausedHidden": True,
    }

    projections = by_name["projection_store_connectivity_visibility_and_deadlines"]["metrics"]
    assert projections == {
        "githubProjectionsRecovered": 4,
        "localProjectionsWorkedOffline": 5,
        "pollBackoffVerified": True,
        "deadlineVerified": True,
    }

    refresh_invariants = by_name["github_refresh_reconnect_and_standing_ask_invariants"]["metrics"]
    assert refresh_invariants == {
        "inFlightPollReconnectChecked": 5,
        "waitStepReconnectChecked": 5,
        "revalidationGetReconnectChecked": 4,
        "releasesRetryReconnectChecked": True,
        "offlineAbortChecked": 5,
        "contributorLeaveReturnChecked": True,
        "standingAskHoldInvariantsChecked": True,
        "trackedRetryFreshnessChecked": 4,
    }


def test_harness_is_importable_as_commonjs_and_esm() -> None:
    node = require_node()
    script = (
        'const assert = require("node:assert/strict");\n'
        'const cjs = require("./tests/dom/connectivity-scenario.js");\n'
        'import("./tests/dom/connectivity-scenario.js").then(async (esm) => {\n'
        "  for (const name of [\n"
        '    "createConnectivityHarness",\n'
        '    "loadProductionScript",\n'
        '    "loadProductionModule",\n'
        '    "classifyRoute",\n'
        '    "runBaselineScenarios",\n'
        "  ]) {\n"
        '    assert.equal(typeof cjs[name], "function", `CJS missing ${name}`);\n'
        '    assert.equal(typeof esm[name], "function", `ESM missing ${name}`);\n'
        "  }\n"
        '  const h = esm.createConnectivityHarness({ planeB: "manual_offline" });\n'
        '  h.onRoute("GET /api/updates", () => ({ status: 200, body: { items: [] } }));\n'
        '  const local = await h.fetch("/api/updates");\n'
        '  const upstream = await h.fetch("/api/source/refresh", { method: "POST", body: "{}" });\n'
        "  assert.equal(local.status, 200);\n"
        "  assert.equal(upstream.status, 503);\n"
        "  assert.equal(h.localCount(), 1);\n"
        "  assert.equal(h.upstreamCount(), 1);\n"
        "  process.stdout.write(JSON.stringify({ ok: true }));\n"
        "}).catch((err) => { console.error(err); process.exitCode = 1; });\n"
    )
    completed = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {"ok": True}


def test_sdk_stack_dispose_restores_global_window_and_forwards_browser_globals() -> None:
    node = require_node()
    script = (
        'const assert = require("node:assert/strict");\n'
        'const { createConnectivityHarness, loadProductionSdkStack } = require("./tests/dom/connectivity-scenario.js");\n'
        "const sentinel = { tag: 'prior-window' };\n"
        "globalThis.window = sentinel;\n"
        "const h1 = createConnectivityHarness();\n"
        "const ctx1 = loadProductionSdkStack(h1);\n"
        "assert.notEqual(globalThis.window, sentinel);\n"
        "assert.equal(globalThis.window.navigator, h1.navigator);\n"
        "assert.equal(globalThis.window.document, h1.document);\n"
        "const seen = [];\n"
        "const onOffline = () => seen.push('offline');\n"
        "globalThis.window.addEventListener('offline', onOffline);\n"
        "h1.transitionNavigatorOnline(false);\n"
        "assert.deepEqual(seen, ['offline']);\n"
        "assert.equal(globalThis.window.navigator.onLine, false);\n"
        "globalThis.window.removeEventListener('offline', onOffline);\n"
        "h1.transitionNavigatorOnline(false);\n"
        "assert.deepEqual(seen, ['offline']);\n"
        "ctx1.dispose();\n"
        "assert.equal(globalThis.window, sentinel);\n"
        "ctx1.dispose();\n"
        "assert.equal(globalThis.window, sentinel);\n"
        "delete globalThis.window;\n"
        "const h2 = createConnectivityHarness();\n"
        "loadProductionSdkStack(h2);\n"
        "assert.ok('window' in globalThis);\n"
        "h2.dispose();\n"
        "assert.equal('window' in globalThis, false);\n"
        "process.stdout.write(JSON.stringify({ ok: true }));\n"
    )
    completed = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {"ok": True}
