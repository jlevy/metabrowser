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


def test_issues_page_clear_filters_from_filtered_closed_keeps_closed_state() -> None:
    """Clearing filters on filtered Closed /issues keeps Closed active and renders closed rows (A2)."""
    require_node()
    script = r"""
const assert = require("node:assert/strict");
const { collectByClass, makeIssueObject, openPage } = require("./tests/dom/github-issues-page-session.js");

const settle = async (turns = 16) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
};

(async () => {
  const page = await openPage();
  const { doc, sandbox, pageMod, panelMod } = page;
  const closedRows = [
    makeIssueObject(20, { state: "closed", state_reason: "completed" }),
    makeIssueObject(19, { state: "closed", state_reason: "completed" }),
  ];

  page.serve(async (url) => {
    const parsed = new URL(url, "http://localhost");
    const state = parsed.searchParams.get("state") ?? "open";
    const q = parsed.searchParams.get("q") ?? "";
    const rows = q === "zzzz_no_match" ? [] : state === "closed" ? closedRows : [];
    return {
      ok: true,
      status: 200,
      headers: { get: () => `"etag-${state}-${q}"` },
      json: async () => ({
        state: "current",
        reason: null,
        source: "https://github.com/octo/demo",
        has_issues_enabled: true,
        list: state,
        refreshing: false,
        last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
        total: state === "closed" ? 2 : 0,
        matched: rows.length,
        repository_total: 2,
        filter_totals: { open: 0, closed: 2, all: 2 },
        facets: { authors: ["ada"], labels: [], assignees: [], milestones: [], types: [] },
        catalog_fetched: 2,
        backfill_capped: false,
        complete: true,
        generation: "1:1",
        limit: 100,
        next_after: null,
        rows,
      }),
    };
  });

  // Mount live sidebar Issues panel on Open (0 open / 2 closed).
  const panelHost = doc.createElement("div");
  const panelHandle = panelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    sandbox.metabrowser,
  );
  await settle();

  // Mount /issues sharing the sidebar panel's activeSession.
  const pageHost = doc.createElement("div");
  doc.body.appendChild(pageHost);
  const pageHandle = pageMod.mountIssuesPage(pageHost, {}, sandbox.metabrowser);
  await settle();

  // Search for a non-matching term via Enter on search input -> spawns filteredController.
  const searchInput = collectByClass(pageHost, "github-list-search-input")[0];
  searchInput.value = "zzzz_no_match";
  searchInput.dispatch("keydown", { key: "Enter" });
  await settle();

  // Switch to Closed tab while filtered -> URL becomes /issues?state=closed&q=zzzz_no_match.
  const closedTab = collectByClass(pageHost, "tab-btn").find(
    (btn) =>
      btn.dataset?.issuesFilter === "closed" ||
      btn.getAttribute("data-issues-filter") === "closed",
  );
  closedTab.dispatch("click");
  await settle();
  assert.equal(sandbox.location.pathname + sandbox.location.search, "/issues?state=closed&q=zzzz_no_match");

  // Click Clear filters inside the empty state -> must stay on /issues?state=closed with both closed rows!
  const clearBtn = collectByClass(pageHost, "btn").find((btn) => btn.textContent === "Clear filters");
  assert.ok(clearBtn, "Clear filters button must render on filtered empty state");
  clearBtn.dispatch("click");
  await settle();

  const openTab = collectByClass(pageHost, "tab-btn").find(
    (btn) =>
      btn.dataset?.issuesFilter === "open" || btn.getAttribute("data-issues-filter") === "open",
  );
  const numbersAfterClear = collectByClass(pageHost, "github-issue-wide-number").map((el) => el.textContent);
  assert.equal(sandbox.location.pathname + sandbox.location.search, "/issues?state=closed");
  assert.equal(closedTab.classList.contains("active"), true);
  assert.equal(openTab.classList.contains("active"), false);
  assert.deepEqual(numbersAfterClear, ["#20", "#19"]);

  // Direct activeSession replacement while on /issues?state=closed also preserves Closed state.
  const panelHost2 = doc.createElement("div");
  const panelHandle2 = panelMod.mountIssuesPanel(
    panelHost2,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: false,
        checkout: false,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost2,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    sandbox.metabrowser,
  );
  await settle();
  const numbersAfterReplace = collectByClass(pageHost, "github-issue-wide-number").map((el) => el.textContent);
  assert.equal(closedTab.classList.contains("active"), true);
  assert.deepEqual(numbersAfterReplace, ["#20", "#19"]);

  pageHandle.dispose();
  panelHandle2.dispose();
  panelHandle.dispose();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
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
    assert result.stdout.strip() == "OK"


def test_issues_page_cancel_pending_blocks_debounced_search_and_controller_repaints() -> None:
    """cancelPending() cancels search debounce timers and unsubscribes controller repaints (A3)."""
    require_node()
    script = r"""
const assert = require("node:assert/strict");
const { collectByClass, makeIssueObject, openPage } = require("./tests/dom/github-issues-page-session.js");

const settle = async (turns = 16) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
};

(async () => {
  const page = await openPage();
  const { doc, sandbox, pageMod, panelMod } = page;
  const requests = [];
  page.serve(async (url) => {
    requests.push(url);
    const parsed = new URL(url, "http://localhost");
    const state = parsed.searchParams.get("state") ?? "open";
    const rows =
      state === "closed"
        ? [makeIssueObject(8, { state: "closed", state_reason: "completed" })]
        : [makeIssueObject(10)];
    return {
      ok: true,
      status: 200,
      headers: { get: () => `"etag-${state}"` },
      json: async () => ({
        state: "current",
        reason: null,
        source: "https://github.com/octo/demo",
        has_issues_enabled: true,
        list: state,
        refreshing: false,
        last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
        total: 1,
        matched: 1,
        repository_total: 2,
        filter_totals: { open: 1, closed: 1, all: 2 },
        facets: { authors: ["ada"], labels: [], assignees: [], milestones: [], types: [] },
        catalog_fetched: 2,
        backfill_capped: false,
        complete: true,
        generation: "1:1",
        limit: 100,
        next_after: null,
        rows,
      }),
    };
  });

  const panelHost = doc.createElement("div");
  const panelHandle = panelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    sandbox.metabrowser,
  );
  await settle();

  const pageHost = doc.createElement("div");
  doc.body.appendChild(pageHost);
  const pageHandle = pageMod.mountIssuesPage(pageHost, {}, sandbox.metabrowser);
  await settle();
  assert.deepEqual(
    collectByClass(pageHost, "github-issue-wide-number").map((el) => el.textContent),
    ["#10"],
  );

  // Arm the 180ms search debounce timer, then enter staged handoff via cancelPending().
  const searchInput = collectByClass(pageHost, "github-list-search-input")[0];
  searchInput.value = "bug";
  searchInput.dispatch("input");
  pageHandle.cancelPending();

  // Trigger a controller filter change while the outgoing page is inert during handoff.
  panelHandle.setFilter("closed");
  await new Promise((r) => setTimeout(r, 260));
  await settle();

  // Inert departing DOM must stay frozen on #10 and zero filtered q=bug fetches may fire.
  assert.deepEqual(
    collectByClass(pageHost, "github-issue-wide-number").map((el) => el.textContent),
    ["#10"],
  );
  assert.deepEqual(
    requests.filter((u) => u.includes("q=bug")),
    [],
  );

  pageHandle.dispose();
  await new Promise((r) => setTimeout(r, 60));
  assert.deepEqual(
    requests.filter((u) => u.includes("q=bug")),
    [],
  );

  panelHandle.dispose();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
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
    assert result.stdout.strip() == "OK"


def test_issues_page_nav_refresh_sends_single_post_when_sharing_panel() -> None:
    """Clicking #nav-refresh on unfiltered /issues sends strictly 1 POST when sharing panel (A6)."""
    require_node()
    script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { makeIssueObject, openPage } = require("./tests/dom/github-issues-page-session.js");

const settle = async (turns = 16) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
};

(async () => {
  const page = await openPage();
  const { doc, sandbox, pageMod, panelMod } = page;
  doc.getElementById = () => null;
  doc.querySelector = () => null;
  vm.runInContext(
    fs.readFileSync(path.join(process.cwd(), "src/metabrowser/static/refresh-plan.js"), "utf8"),
    sandbox,
    { filename: "refresh-plan.js" },
  );
  const plan = sandbox.MetabrowserRefreshPlan.createPlan({
    shown: (id) =>
      sandbox.MetabrowserRefreshPlan.isShown(id, { front: "issues", owner: "issue" }),
    waiting() {},
  });

  const refreshPosts = [];
  page.serve(async (url, init) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method === "POST" && url.includes("issues-refresh")) {
      refreshPosts.push(url);
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          refresh: "not_due",
          issues: {
            state: "current",
            reason: null,
            source: "https://github.com/octo/demo",
            has_issues_enabled: true,
            list: "open",
            refreshing: false,
            last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
            total: 1,
            matched: 1,
            repository_total: 1,
            filter_totals: { open: 1, closed: 0, all: 1 },
            facets: {},
            catalog_fetched: 1,
            backfill_capped: false,
            complete: true,
            generation: "1:1",
            limit: 100,
            next_after: null,
            rows: [makeIssueObject(10)],
          },
        }),
      };
    }
    return {
      ok: true,
      status: 200,
      headers: { get: () => '"e1"' },
      json: async () => ({
        state: "current",
        reason: null,
        source: "https://github.com/octo/demo",
        has_issues_enabled: true,
        list: "open",
        refreshing: false,
        last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
        total: 1,
        matched: 1,
        repository_total: 1,
        filter_totals: { open: 1, closed: 0, all: 1 },
        facets: {},
        catalog_fetched: 1,
        backfill_capped: false,
        complete: true,
        generation: "1:1",
        limit: 100,
        next_after: null,
        rows: [makeIssueObject(10)],
      }),
    };
  });

  const panelHost = doc.createElement("div");
  const panelHandle = panelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: { provide: (id, fn) => plan.provide(id, fn) },
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    sandbox.metabrowser,
  );
  await settle();

  const pageMb = {
    ...sandbox.metabrowser,
    objects: {
      ...sandbox.metabrowser.objects,
      registerRefreshPart: (id, fn) => plan.provide(id, fn),
    },
  };
  const pageHost = doc.createElement("div");
  doc.body.appendChild(pageHost);
  const pageHandle = pageMod.mountIssuesPage(pageHost, {}, pageMb);
  await settle();

  await plan.press();
  await settle();
  assert.equal(refreshPosts.length, 1, `expected 1 POST issues-refresh, got ${refreshPosts.length}`);

  pageHandle.dispose();
  panelHandle.dispose();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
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
    assert result.stdout.strip() == "OK"


def test_issues_page_disabled_panel_self_disposal_does_not_refetch() -> None:
    """When panel self-disposes on has_issues_enabled=false, /issues does not fire a 2nd GET (A7)."""
    require_node()
    script = r"""
const assert = require("node:assert/strict");
const { collectByClass, openPage } = require("./tests/dom/github-issues-page-session.js");

const settle = async (turns = 16) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
};

(async () => {
  const page = await openPage();
  const { doc, sandbox, pageMod, panelMod } = page;
  const issueGets = [];
  let resolveCold = null;
  page.serve((url, init) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method === "GET" && url.startsWith("/api/plugin/github/issues")) {
      issueGets.push(url);
      if (issueGets.length === 1) {
        return new Promise((resolve) => {
          resolveCold = resolve;
        });
      }
    }
    return Promise.resolve({
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({
        state: "absent",
        reason: "issues_disabled",
        source: "https://github.com/octo/demo",
        has_issues_enabled: false,
        list: "open",
        refreshing: false,
        rows: [],
      }),
    });
  });

  const panelHost = doc.createElement("div");
  let panelHandle = null;
  panelHandle = panelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {
          panelHandle?.dispose();
        },
      },
    },
    sandbox.metabrowser,
  );

  // Mount /issues while the cold panel fetch is still in flight.
  const pageHost = doc.createElement("div");
  doc.body.appendChild(pageHost);
  const pageHandle = pageMod.mountIssuesPage(pageHost, {}, sandbox.metabrowser);
  await settle();
  assert.equal(issueGets.length, 1);

  // Deliver has_issues_enabled: false -> panel self-disposes and notifies /issues.
  resolveCold({
    ok: true,
    status: 200,
    headers: { get: () => null },
    json: async () => ({
      state: "absent",
      reason: "issues_disabled",
      source: "https://github.com/octo/demo",
      has_issues_enabled: false,
      list: "open",
      refreshing: false,
      rows: [],
    }),
  });
  await settle();

  assert.equal(issueGets.length, 1, `expected 1 GET /issues, got ${issueGets.length}`);
  const emptyText = collectByClass(pageHost, "github-list-empty-text")[0]?.textContent ?? "";
  assert.equal(emptyText, "Issues are disabled for this repository.");

  pageHandle.dispose();

  // Transitioning from a filtered /issues?q=... view into issuesDisabled must clear
  // stale "0 matching issues" text from .view-header-line without refiring GET /issues (B2).
  const page2 = await openPage();
  const filteredGets = [];
  let disableOnNextPanelGet = false;
  page2.serve(async (url, init) => {
    const method = (init?.method ?? "GET").toUpperCase();
    if (method === "GET" && url.startsWith("/api/plugin/github/issues")) {
      filteredGets.push(url);
      const parsed = new URL(url, "http://localhost");
      const q = parsed.searchParams.get("q") ?? "";
      if (q) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"e-filtered"' },
          json: async () => ({
            state: "current",
            reason: null,
            source: "https://github.com/octo/demo",
            has_issues_enabled: true,
            list: "open",
            refreshing: false,
            last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
            total: 1,
            matched: 0,
            repository_total: 1,
            filter_totals: { open: 1, closed: 0, all: 1 },
            facets: {},
            catalog_fetched: 1,
            backfill_capped: false,
            complete: true,
            generation: "1:1",
            limit: 100,
            next_after: null,
            rows: [],
          }),
        };
      }
      if (disableOnNextPanelGet) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            state: "absent",
            reason: "issues_disabled",
            source: "https://github.com/octo/demo",
            has_issues_enabled: false,
            list: "open",
            refreshing: false,
            rows: [],
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"e-open"' },
        json: async () => ({
          state: "current",
          reason: null,
          source: "https://github.com/octo/demo",
          has_issues_enabled: true,
          list: "open",
          refreshing: false,
          last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
          total: 1,
          matched: 1,
          repository_total: 1,
          filter_totals: { open: 1, closed: 0, all: 1 },
          facets: {},
          catalog_fetched: 1,
          backfill_capped: false,
          complete: true,
          generation: "1:1",
          limit: 100,
          next_after: null,
          rows: [],
        }),
      };
    }
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({}),
    };
  });

  const panelHost2 = page2.doc.createElement("div");
  let panelHandle2 = null;
  panelHandle2 = page2.panelMod.mountIssuesPanel(
    panelHost2,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: true,
        checkout: false,
        toolbar: page2.doc.createElement("div"),
        metadata: page2.doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost2,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {
          panelHandle2?.dispose();
        },
      },
    },
    page2.sandbox.metabrowser,
  );
  await settle();

  page2.sandbox.location.search = "?q=zzzz_no_match";
  page2.sandbox.location.href = "http://localhost/issues?q=zzzz_no_match";
  const pageHost2 = page2.doc.createElement("div");
  page2.doc.body.appendChild(pageHost2);
  const pageHandle2 = page2.pageMod.mountIssuesPage(pageHost2, {}, page2.sandbox.metabrowser);
  await settle();

  const headerLine2 = collectByClass(pageHost2, "view-header-line")[0];
  assert.ok(headerLine2, "expected .view-header-line in /issues header frame");
  assert.equal(headerLine2.textContent, "0 matching issues");

  const getsBeforeDisable = filteredGets.length;
  disableOnNextPanelGet = true;
  panelHandle2.setFilter("closed");
  await settle();

  assert.equal(
    filteredGets.length,
    getsBeforeDisable + 1,
    `expected 1 panel GET and no /issues refetch after issuesDisabled, got ${filteredGets.length - getsBeforeDisable}`,
  );
  assert.equal(
    collectByClass(pageHost2, "github-list-empty-text")[0]?.textContent ?? "",
    "Issues are disabled for this repository.",
  );
  assert.equal(
    headerLine2.textContent,
    "",
    "transitioning from filtered /issues?q=... into issuesDisabled must clear stale header line",
  );
  assert.equal(headerLine2.childNodes.length, 0);

  pageHandle2.dispose();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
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
    assert result.stdout.strip() == "OK"


def test_issues_panel_overview_settled_non_overview_start_and_t2_t4_warmup() -> None:
    """issues-panel checks isOverviewPrimarySettled(), skips deferral on non-Overview routes,
    registers T2 top-row warming even while hidden, and pauses warmup on pointerdown."""
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { openPage } = require("./tests/dom/github-issues-page-session.js");

const makeRow = (n) => ({
  type: "issue",
  id: String(n),
  number: n,
  title: `Issue ${n}`,
  state: "open",
  state_reason: null,
  href: `/issue/${n}`,
  created_at: "2026-12-24T11:00:00Z",
  updated_at: "2026-12-24T11:00:00Z",
  closed_at: null,
  actor: { login: "alice", avatar_url: null },
  labels: [],
  assignees: [],
  comments_count: 0,
});
const makeEnv = (rows) => ({
  state: "current",
  reason: null,
  source: "https://github.com/octo/demo",
  has_issues_enabled: true,
  list: "open",
  refreshing: false,
  last_refresh: { outcome: "succeeded", message: null, at: "2026-12-24T12:00:00Z" },
  total: rows.length,
  matched: rows.length,
  repository_total: rows.length,
  filter_totals: { open: rows.length, closed: 0, all: rows.length },
  facets: {},
  catalog_fetched: rows.length,
  backfill_capped: false,
  complete: true,
  generation: "1:1",
  limit: 100,
  next_after: null,
  rows,
});

(async () => {
  const panelMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issues-panel.js")).href
  );
  const issuePageMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/issue-page.js")).href
  );
  issuePageMod.issueKeep.clear();

  // 1. Pure deferral predicate: only unsettled Overview (/view/ or /view) defers.
  const unsettled = { peekProjection: () => undefined };
  const settled = {
    peekProjection: ({ name }) =>
      name === "git-pulse" ? { is_repo: true, progress: { state: "ready" } } : { ok: true },
  };
  assert.equal(panelMod.shouldDeferHiddenIssuesStart("/view/", false, null, unsettled), true);
  assert.equal(panelMod.shouldDeferHiddenIssuesStart("/view/", false, null, settled), false);
  assert.equal(
    panelMod.shouldDeferHiddenIssuesStart("/view/README.md", false, null, unsettled),
    false,
    "non-Overview route must not stall hidden Issues panel startup",
  );

  // 2. Hidden mount on /view/ with Overview ALREADY settled starts immediately and registers T2 top-row warmup!
  const page = await openPage();
  page.sandbox.location.pathname = "/view/";
  const warmups = [];
  const paused = [];
  const fetched = [];
  const panelObjects = Object.create(page.sandbox.metabrowser.objects, {
    peekProjection: {
      value: ({ name }) =>
        name === "git-pulse" ? { is_repo: true, progress: { state: "ready" } } : { ok: true },
    },
  });
  const panelMb = Object.create(page.sandbox.metabrowser, {
    objects: { value: panelObjects },
    warmup: {
      value: {
        registerWarmup(tier, id, fn, options) {
          warmups.push({ tier, id, fn, options });
          return () => {};
        },
        pauseForNavigation(reason) {
          paused.push(reason);
          return paused.length;
        },
        cancelScope() {},
      },
    },
  });

  page.serve(async (url, init = {}) => {
    const method = init.method ?? "GET";
    fetched.push(`${method} ${url}`);
    if (String(url).startsWith("/api/plugin/github/issues?")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"e1"' },
        json: async () => makeEnv([makeRow(101), makeRow(102)]),
      };
    }
    if (String(url).startsWith("/api/plugin/github/issue?")) {
      const n = Number(new URL(url, "http://localhost").searchParams.get("number"));
      return {
        ok: true,
        status: 200,
        headers: { get: () => `"ie-${n}"` },
        json: async () => ({
          state: "current",
          reason: null,
          source: "https://github.com/octo/demo",
          number: n,
          has_issues_enabled: true,
          fetched_at: "2026-12-24T12:00:00Z",
          verified_at: "2026-12-24T12:00:00Z",
          verified_by: "record",
          record_revision: "a".repeat(64),
          fresh_for_s: 300,
          refreshing: false,
          last_refresh: { outcome: "succeeded", at: "2026-12-24T12:00:00Z" },
          record: {
            issue: { number: n, title: `Issue ${n}`, body: "", state: "open", author: "alice", created_at: "2026-12-24T11:00:00Z", updated_at: "2026-12-24T11:00:00Z", labels: [], assignees: [], reactions: [], participants: [], comments_count: 0, html_url: `https://github.com/octo/demo/issues/${n}` },
            comments: [],
          },
        }),
      };
    }
    if (String(url).startsWith("/api/plugin/github/issue-timeline")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ state: "complete", record_revision: "a".repeat(64), events: [] }),
      };
    }
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({}) };
  });

  const panelHost = page.doc.createElement("div");
  const handle = page.panelMod.mountIssuesPanel(
    panelHost,
    {
      issuesNav: {
        filter: "open",
        current: null,
        shown: false,
        checkout: false,
        toolbar: page.doc.createElement("div"),
        metadata: page.doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: panelHost,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    panelMb,
  );
  for (let i = 0; i < 12; i += 1) await new Promise((r) => setImmediate(r));

  assert.ok(
    fetched.some((r) => r.startsWith("GET /api/plugin/github/issues?")),
    "already-settled Overview must start Issues panel immediately",
  );
  const t2 = warmups.find((w) => w.tier === "T2" && w.id === "issues:top-rows");
  assert.ok(t2, "hidden Issues panel must register T2 issues:top-rows warmup");

  // Run T2 warmup -> populates issueKeep for top rows 101 and 102!
  await t2.fn({ signal: new AbortController().signal, generation: 1 });
  assert.ok(issuePageMod.issueKeep.get(101), "T2 warmup must populate issueKeep for #101");
  assert.ok(issuePageMod.issueKeep.get(102), "T2 warmup must populate issueKeep for #102");

  // T4 pointerdown on row triggers pauseForNavigation.
  const rows = [];
  const walk = (n) => {
    if (n?.classList?.contains?.("github-issues-row")) rows.push(n);
    for (const c of n?.childNodes ?? []) walk(c);
  };
  walk(panelHost);
  assert.ok(rows.length >= 1);
  const listEl = rows[0].parentNode?.parentNode;
  if (listEl?.dispatch) {
    rows[0].closest = (sel) => (sel.includes("github-issues-row") ? rows[0] : null);
    globalThis.Element = rows[0].constructor;
    listEl.dispatch("pointerdown", { target: rows[0] });
    assert.ok(paused.includes("issue-row-intent"));
  }

  handle.dispose();
  issuePageMod.issueKeep.clear();
  process.stdout.write("OK\n");
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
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
    assert result.stdout.strip() == "OK"
