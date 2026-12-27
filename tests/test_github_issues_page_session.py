"""The `/issues` wide-row page, Issues sidebar panel, and shared list chrome, held to invariants.

tests/dom/github-issues-page-session.js drives the production ES modules
(`github-list-chrome.js`, `issues-page.js`, `issues-panel.js`) over the real SDK and
`static/object-list.js` without a browser, and
`tests/golden/cli-ui-github-issues-page.tryscript.md` pins its transcript.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-issues-page-session.js"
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


def test_shared_list_query_codec_label_partition_and_empty_states(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["shared list query codec, label partition, and empty states"]
    parsed = step["parsedIssue"]
    assert parsed["state"] == "closed"
    assert parsed["substate"] == "not_planned"
    assert parsed["q"] == "crash"
    assert parsed["author"] == "ada"
    assert parsed["labels"] == ["bug", "ui"]
    assert parsed["assignee"] == "none"
    assert parsed["milestone"] == "v1.0"
    assert parsed["type"] == "Bug"
    assert parsed["sort"] == "comments"
    assert parsed["order"] == "asc"
    assert parsed["density"] == "compact"
    assert step["pullQueryIncludesWindowMode"] is True
    assert step["pullReview"] == "approved"
    assert step["partitionedVisible"] == ["bug", "ui", "perf"]
    assert step["partitionedOverflowCount"] == 2
    assert step["partitionedOverflowTip"] == "docs, p1"
    assert step["emptyDisabled"] == {
        "text": "Issues are disabled for this repository.",
        "canClearFilters": False,
    }
    assert step["emptyFiltered"]["canClearFilters"] is True
    assert "Refresh to fetch" in step["emptyNotCached"]["text"]


def test_issue_normalizer_and_describe_wide_row(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["issue normalizer and pure describeIssueWideRow"]
    assert step["acceptedNumber"] == 10
    assert [entry["error"] for entry in step["rejected"]] == ["TypeError"] * 3
    assert step["openState"] == "open"
    assert step["openAgeVerb"] == "opened"
    assert step["openIssueType"] == "Bug"
    assert step["openMilestone"] == "v1.0"
    assert step["openSubIssues"] == {"total": 5, "completed": 2, "percent_completed": 40}
    assert step["completedState"] == "completed"
    assert step["completedAgeVerb"] == "closed"
    assert step["completedBot"] is True
    assert step["completedEvilAvatarBlocked"] is True
    assert step["notPlannedState"] == "not_planned"


def test_issues_page_mount_filtering_advisory_pagination_and_disposal(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "/issues wide-row page mount, toolbar filtering, advisory, pagination, and disposal"
    ]
    assert step["headerTitle"] == "Issues"
    assert step["counterpartPage"] == "/issues"
    assert step["initialRowNumbers"] == ["#10", "#9"]
    assert step["overflowBadge"] == "+1"
    assert step["openedRoutes"] == ["/issue/10"]
    assert step["afterAuthorNumbers"] == ["#10"]
    assert "/issues?author=ada" in step["pushedHrefs"]
    assert step["advisoryVisible"] is True
    assert step["loadMoreVisibleBefore"] is True
    assert step["closedAfterLoadMore"] == ["#8", "#7"]
    assert step["loadMoreHiddenAfter"] is True
    assert step["compactDensityApplied"] is True
    assert step["densityRefetched"] is False
    assert step["refreshRegistered"] == ["page"]
    assert step["refreshReleased"] == ["page"]
    assert step["emptyAfterDispose"] is True


def test_issues_sidebar_panel_deferred_start_keyboard_and_disabled(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["issues sidebar panel deferred start, keyboard nav, and disabled callback"]
    assert step["requestsBeforeOverviewSettled"] == 0
    assert step["requestsAfterOverviewSettled"] == 1
    assert step["statusUsesNavMetadata"] is True
    assert step["statusSummaryNumbers"] == ["4", "2"]
    assert step["toolbarUsesNavRow"] is True
    assert step["toolbarHasTabBar"] is False
    assert step["moved"] is True
    assert step["activated"] is True
    assert step["openedFromPanel"] == [20]
    assert step["staleReturned"] is True
    assert step["requestsAfterStaleReload"] == 3
    assert step["disabledCalls"] == 1


def test_issues_saved_data_coordinator_and_compact_item_class() -> None:
    """Issues controller delegates reset_data via savedData and subscribes to external resets."""
    require_node()
    script = r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
(async () => {
  const sandbox = createSdkSandbox({});
  global.window = sandbox;
  global.document = sandbox.document;
  const panelMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issues-panel.js")).href
  );
  const subscribers = new Set();
  let resetCalls = 0;
  let nextResetOk = false;
  const posted = [];
  const savedData = {
    async reset() {
      resetCalls += 1;
      if (nextResetOk) {
        for (const fn of [...subscribers]) fn();
      }
      return nextResetOk;
    },
    subscribe(fn) {
      subscribers.add(fn);
      return () => subscribers.delete(fn);
    },
  };
  const ctrl = panelMod.createIssuesController({
    savedData,
    async request(method, route) {
      posted.push([method, route]);
      if (method === "GET") {
        return {
          status: 200,
          etag: "e1",
          body: {
            state: "absent",
            reason: "newer_cache",
            has_issues_enabled: true,
            refreshing: false,
            rows: [],
            last_refresh: { outcome: "newer_cache", at: "2026-12-25T00:00:00Z" },
          },
        };
      }
      return {
        status: 202,
        etag: null,
        body: { refresh: "started", issues: { refreshing: true, has_issues_enabled: true } },
      };
    },
    schedule: () => 1,
    cancel: () => {},
    now: () => Date.now(),
    isVisible: () => true,
  });
  ctrl.start({ shown: true });
  await new Promise((r) => setTimeout(r, 10));
  const beforeAction = ctrl.model().connection?.action;
  await ctrl.resetSavedData();
  const failedText = ctrl.model().connection?.text;
  nextResetOk = true;
  await ctrl.resetSavedData();
  await new Promise((r) => setTimeout(r, 10));
  const refreshAfterReset = posted.some(([m, u]) => m === "POST" && u.includes("issues-refresh"));
  ctrl.dispose();
  console.log(JSON.stringify({ beforeAction, resetCalls, failedText, refreshAfterReset, remainingSubs: subscribers.size }));
})();
"""
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["beforeAction"] == "reset_data"
    assert out["resetCalls"] == 2
    assert isinstance(out["failedText"], str) and "reset" in out["failedText"].lower()
    assert out["refreshAfterReset"] is True
    assert out["remainingSubs"] == 0


def test_issues_controller_holds_another_across_third_filter_and_hides_stale_reason() -> None:
    """B -> C switch never resurrects A's rows/counts in flight, and failed B drops A's reason."""
    require_node()
    script = r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
(async () => {
  const sandbox = createSdkSandbox({});
  global.window = sandbox;
  global.document = sandbox.document;
  const panelMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issues-panel.js")).href
  );
  // Part 1: A (open) loaded rows -> B (closed) failed 500 -> C (all) in flight must not show A's rows/counts;
  // returning to A restores A's held rows immediately.
  let resolveAll = null;
  const ctrl1 = panelMod.createIssuesController({
    async request(method, route) {
      if (method === "GET" && route.includes("state=open")) {
        return {
          status: 200,
          etag: "e1",
          body: {
            state: "current",
            reason: null,
            has_issues_enabled: true,
            refreshing: false,
            matched: 2,
            total: 2,
            rows: [{ number: 12 }, { number: 11 }],
          },
        };
      }
      if (method === "GET" && route.includes("state=closed")) {
        return { status: 500, etag: null, body: null };
      }
      if (method === "GET" && route.includes("state=all")) {
        return new Promise((resolve) => {
          resolveAll = resolve;
        });
      }
      return { status: 200, etag: null, body: { refresh: "not_due", issues: { refreshing: false, has_issues_enabled: true } } };
    },
    schedule: () => 1,
    cancel: () => {},
    now: () => Date.now(),
    isVisible: () => true,
  });
  ctrl1.start({ shown: true });
  await new Promise((r) => setTimeout(r, 10));
  ctrl1.setFilter("closed");
  await new Promise((r) => setTimeout(r, 10));
  ctrl1.setFilter("all");
  const allInFlight = ctrl1.model();
  ctrl1.setFilter("open");
  const backToOpen = ctrl1.model();
  ctrl1.dispose();

  // Part 2: A (open) answered absent with reason=not_cached -> B (closed) fails 500 -> empty.text is "".
  const ctrl2 = panelMod.createIssuesController({
    async request(method, route) {
      if (method === "GET" && route.includes("state=open")) {
        return {
          status: 200,
          etag: "e1",
          body: {
            state: "absent",
            reason: "not_cached",
            has_issues_enabled: true,
            refreshing: false,
            rows: [],
          },
        };
      }
      if (method === "GET" && route.includes("state=closed")) {
        return { status: 500, etag: null, body: null };
      }
      return { status: 200, etag: null, body: { refresh: "not_due", issues: { refreshing: false, has_issues_enabled: true } } };
    },
    schedule: () => 1,
    cancel: () => {},
    now: () => Date.now(),
    isVisible: () => true,
  });
  ctrl2.start({ shown: true });
  await new Promise((r) => setTimeout(r, 10));
  const openEmpty = ctrl2.model().empty.text;
  ctrl2.setFilter("closed");
  await new Promise((r) => setTimeout(r, 10));
  const closedModel = ctrl2.model();
  ctrl2.dispose();
  console.log(JSON.stringify({
    allInFlight: {
      state: allInFlight.state,
      rows: allInFlight.rows.length,
      matched: allInFlight.matched,
      total: allInFlight.total,
    },
    backToOpenRows: backToOpen.rows.map((r) => r.number),
    openEmpty,
    closedEmpty: closedModel.empty.text,
    closedState: closedModel.state,
    closedRows: closedModel.rows.length,
  }));
})();
"""
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=SESSION_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["allInFlight"] == {"state": "absent", "rows": 0, "matched": None, "total": None}
    assert out["backToOpenRows"] == [12, 11]
    assert "No issues saved yet" in out["openEmpty"]
    assert out["closedEmpty"] == ""
    assert out["closedState"] == "absent"
    assert out["closedRows"] == 0
