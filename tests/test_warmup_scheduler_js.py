"""Browserless state-machine, invariant, and bundle tests for warmup-scheduler.js."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, cast

from devtools import check_startup_scripts
from tests.required_tools import require_node

SESSION = Path(__file__).resolve().parent / "dom" / "warmup-scheduler-session.js"


def _run_session(session_path: Path = SESSION) -> dict[str, Any]:
    require_node()
    result = subprocess.run(
        ["node", str(session_path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return cast(dict[str, Any], json.loads(result.stdout))


def test_warmup_scheduler_state_machine_and_invariants() -> None:
    report = _run_session()
    assert report["tierOrderingAndPriority"]["ok"] is True
    assert report["singleSlotConcurrencyAndIdleYield"]["ok"] is True
    assert report["idempotentReplacementAndCancelHandles"]["ok"] is True
    assert report["pausePreemptionGenerationAndHardFlag"]["ok"] is True
    assert report["visibilityGating"]["ok"] is True
    assert report["visibilityGating"]["hiddenT2Aborted"] is True
    assert report["visibilityGating"]["hiddenT3Aborted"] is True
    assert report["visibilityGating"]["hiddenT1Aborted"] is False
    assert report["syncWhenIdleReentrancy"]["ok"] is True
    assert report["cancelScope"]["ok"] is True
    assert report["pauseSafetyWatchdog"]["ok"] is True
    assert report["t4InteractivePreemptionAndListeners"]["ok"] is True
    assert report["t4InteractivePreemptionAndListeners"]["sharedFlightAborted"] is False
    assert report["t4InteractivePreemptionAndListeners"]["resumedBeforeMicrotaskAborted"] is False
    assert report["retriesAndSingletonAttachment"]["ok"] is True
    assert report["gitPanelWarmupIntegration"]["ok"] is True
    assert report["gitPanelWarmupIntegration"]["t1HeldSlotUntilSettled"] is True
    assert report["gitPanelWarmupIntegration"]["t2ComparisonAbortedOnT4"] is True
    assert report["gitPanelWarmupIntegration"]["sha2DetailFetchCount"] == 1
    assert report["gitPanelWarmupIntegration"]["hoverJoinedInFlightComparison"] is True
    assert report["gitPanelWarmupIntegration"]["pointerCancelResumed"] is True
    assert report["gitPanelIdleWarmupSkipsBatchWhenPanelOpenedMidFlight"]["ok"] is True


def test_warmup_scheduler_bundle_registration_and_zero_startup_cost() -> None:
    folder_html = check_startup_scripts.render_folder_shell()
    startup_paths = check_startup_scripts.startup_script_paths(folder_html)
    assert "/static/warmup-scheduler.js" not in startup_paths

    bundles = json.loads(
        folder_html.split("window.METABROWSER_ASSET_BUNDLES=", 1)[1].split(";</script>", 1)[0]
    )
    shell_tools = bundles["shell-tools"]
    shell_tools_srcs = [entry["src"].partition("?")[0] for entry in shell_tools]

    warmup_idx = shell_tools_srcs.index("/static/warmup-scheduler.js")
    assert shell_tools[warmup_idx].get("provides") == "MetabrowserWarmup"
    assert warmup_idx == shell_tools_srcs.index("/static/main-tabs.js") + 1
    assert shell_tools_srcs.index("/static/surface-store.js") < warmup_idx
    assert warmup_idx < shell_tools_srcs.index("/static/git-panel.js")
    assert warmup_idx < shell_tools_srcs.index("/static/health-status.js")

    # On a GitHub checkout shell, warmup-scheduler.js also precedes pulls-nav.js and issues-nav.js.
    github_html = check_startup_scripts.render_shells("/view/", github=True)[0]
    gh_bundles = json.loads(
        github_html.split("window.METABROWSER_ASSET_BUNDLES=", 1)[1].split(";</script>", 1)[0]
    )
    gh_srcs = [entry["src"].partition("?")[0] for entry in gh_bundles["shell-tools"]]
    gh_warmup_idx = gh_srcs.index("/static/warmup-scheduler.js")
    assert gh_warmup_idx < gh_srcs.index("/static/pulls-nav.js")
    assert gh_warmup_idx < gh_srcs.index("/static/issues-nav.js")
