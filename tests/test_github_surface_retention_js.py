"""Invariants for GitHub surface retention (list chrome, /pulls, /issues, /issue/<n>).

tests/dom/github-surface-retention-session.js drives the production ES modules
(`github-list-chrome.js`, `pulls-page.js`, `issues-page.js`, `issue-page.js`) over
the real SDK view-header frame and `object-list.js` without a browser.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-surface-retention-session.js"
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


def test_list_toolbar_suspend_and_resume_invariants(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["github-list-chrome toolbar suspend and resume"]
    assert step["menuClosedOnSuspend"] is True
    assert step["changesWhileSuspended"] == 0
    assert step["changesAfterEnterSuspended"] == 0
    assert step["inputWhileSuspended"] == "stale-typing"
    assert step["inputAfterResumeSync"] == "resumed"
    assert step["authorAfterResumePick"] == "ada"
    assert step["activeBindingsAfterDispose"] == 0


def test_pulls_page_suspend_resume_and_query_reconciliation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["pulls-page suspend, resume, and URL query-param reconciliation"]
    assert step["initialNumbers"] == ["#42", "#41"]
    assert step["popstateWhileSuspended"] == 0
    assert step["scrollBeforeSuspend"] >= 2
    assert step["scrollWhileSuspended"] == 0
    assert step["intervalsWhileSuspended"] == 0
    assert step["idleHandlesWhileSuspended"] == 0
    assert step["queryChangedSameUrl"] is False
    assert step["refreshActiveInitial"] == 1
    assert step["tooltipActiveInitial"] == 1
    assert step["healthActiveInitial"] == 1
    assert step["focusWhileSuspended"] == 0
    assert step["pageshowWhileSuspended"] == 0
    assert step["visibilityWhileSuspended"] == 0
    assert step["onlineWhileSuspended"] == 0
    assert step["offlineWhileSuspended"] == 0
    assert step["refreshActiveWhileSuspended"] == 0
    assert step["tooltipActiveWhileSuspended"] == 0
    assert step["healthActiveWhileSuspended"] == 0
    assert step["fetchesFromSuspendedWakeEvents"] == 0
    assert step["numbersWhileSuspended"] == ["#42", "#41"]
    assert step["sameQueryPreservedRoot"] is True
    assert step["sameQueryPreservedRow"] is True
    assert step["sameQueryPreservedScroll"] == 320
    assert step["popstateAfterResume"] == 1
    assert step["scrollAfterResume"] == step["scrollBeforeSuspend"]
    assert step["intervalsAfterResume"] == 1
    assert step["focusAfterResume"] == 1
    assert step["pageshowAfterResume"] == 1
    assert step["visibilityAfterResume"] == 1
    assert step["refreshActiveAfterResume"] == 1
    assert step["tooltipActiveAfterResume"] == 1
    assert step["healthActiveAfterResume"] == 1
    assert step["hiddenPageshowFetches"] == 0
    assert step["retelledOnResume"] is True
    assert step["queryChangedAfterUrlChange"] is True
    assert step["reconciledNumbers"] == ["#9"]
    assert step["scrollAfterQueryChange"] == 0
    assert step["queryChangedAfterReconcile"] is False
    assert step["rootPreservedAfterQueryChange"] is True
    assert step["refreshReleasedDeltaOnDisposeFromSuspended"] == 0
    assert step["refreshActiveAfterDispose"] == 0
    assert step["tooltipActiveAfterDispose"] == 0
    assert step["healthActiveAfterDispose"] == 0
    assert step["focusAfterDispose"] == 0
    assert step["pageshowAfterDispose"] == 0
    assert step["visibilityAfterDispose"] == 0
    assert step["emptyAfterDispose"] is True
    assert step["intervalsAfterDispose"] == 0
    assert step["popstateAfterDispose"] == 0
    assert step["scrollAfterDispose"] == 0


def test_issues_page_suspend_resume_query_reconciliation_and_refresh_part(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["issues-page suspend, resume, query reconciliation, and refresh-part lifecycle"]
    assert step["initialNumbers"] == ["#10", "#9"]
    assert step["refreshActiveInitial"] == 1
    assert step["refreshActiveWhileSuspended"] == 0
    assert step["refreshActiveAfterResume"] == 1
    assert step["visibilityWhileSuspended"] == 0
    assert step["popstateWhileSuspended"] == 0
    assert step["scrollBeforeSuspend"] >= 2
    assert step["scrollWhileSuspended"] == 0
    assert step["scrollAfterResume"] == step["scrollBeforeSuspend"]
    assert step["intervalsWhileSuspended"] == 0
    assert step["queryChangedSameUrl"] is False
    assert step["sameQueryPreservedRoot"] is True
    assert step["sameQueryPreservedRow"] is True
    assert step["sameQueryPreservedScroll"] == 260
    assert step["queryChangedAfterUrlChange"] is True
    assert step["reconciledNumbers"] == ["#8"]
    assert step["scrollAfterQueryChange"] == 0
    assert step["densityAfterQueryChange"] == "compact"
    assert step["queryChangedAfterReconcile"] is False
    assert step["refreshReleasedDeltaOnDisposeFromSuspended"] == 0
    assert step["refreshActiveAfterDispose"] == 0
    assert step["emptyAfterDispose"] is True
    assert step["intervalsAfterDispose"] == 0


def test_issues_page_pending_panel_async_handoff_rebinds_live_controller(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["issues-page resume with pending sidebar panel completes async handoff cleanly"]
    assert step["initialNumbers"] == ["#10", "#9"]
    assert step["numbersWhilePanelPending"] == ["#10", "#9"]
    assert step["numbersAfterAsyncHandoff"] == ["#25", "#24"]
    assert step["numbersAfterLivePanelUpdate"] == ["#30"]
    assert step["emptyAfterDispose"] is True


def test_issue_page_suspend_resume_saved_data_reset_and_single_disposal(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["issue-page suspend, resume, savedGitHubData reset, and single disposal"]
    ctrl = step["controller"]
    assert ctrl["requestsAfterStart"] >= 1
    assert ctrl["activeResetEtag"] is None
    assert ctrl["timersWhilePaused"] == 0
    assert ctrl["pausedResetWasQuiet"] is True
    assert ctrl["resumeDirtyEtag"] is None
    assert ctrl["resumeDirtyPolled"] is True
    assert ctrl["freshResumeSkippedImmediatePoll"] is True
    assert ctrl["staleResumePolled"] is True
    assert ctrl["savedDataSubsAfterCtrlDispose"] == 0

    dom = step["dom"]
    assert dom["drawsInitial"] == 1
    assert dom["suspendsInitial"] == 0
    assert dom["resumesInitial"] == 0
    assert dom["disposesInitial"] == 0
    assert dom["visibilityWhileSuspended"] == 0
    assert dom["hashchangeWhileSuspended"] == 0
    assert dom["onlineWhileSuspended"] == 0
    assert dom["suspendsAfterFirstSuspend"] == 1
    assert dom["disposesWhileSuspended"] == 0
    assert dom["drawsAfterSameThemeResume"] == 1
    assert dom["resumesAfterSameThemeResume"] == 1
    assert dom["descSlotPreserved"] is True
    assert dom["railChildPreserved"] is True
    assert dom["hashchangeAfterResume"] == 1
    assert dom["suspendsAfterSecondSuspend"] == 2
    assert dom["drawsAfterThemeChange"] == 2
    assert dom["resumesAfterThemeChange"] == 1
    assert dom["disposesAfterThemeChange"] == 1
    assert dom["themeResumeEvents"] == ["dispose", "draw"]
    assert dom["scrolledAnchorId"] == "issuecomment-501"
    assert dom["diagramsBalancedAfterDispose"] is True
    assert dom["savedDataSubsAfterDispose"] == 0
    assert dom["hashchangeAfterDispose"] == 0
