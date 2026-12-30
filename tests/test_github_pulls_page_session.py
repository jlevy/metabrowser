"""The `/pulls` wide-row page (`builtin_plugins/github/pulls-page.js`), held to its invariants.

tests/dom/github-pulls-page-session.js drives the production ES module over the real
`mb.objects` store, real `navigation.js`, SDK view-header frame, and `mountList` host
without a browser, and `tests/golden/cli-ui-github-pulls-page.tryscript.md` pins its
transcript.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
SESSION = ROOT / "tests" / "dom" / "github-pulls-page-session.js"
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


def test_pull_request_normalizer_rejects_malformed_rows(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["strict pull-request normalizer"]
    assert step["acceptedNumber"] == 42
    assert [entry["error"] for entry in step["rejected"]] == ["TypeError"] * 4


def test_describe_pull_wide_row_projects_branches_labels_and_facets(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["pure describePullWideRow projections"]
    same_repo = step["sameRepo"]
    assert same_repo["number"] == 42
    assert same_repo["state"] == "open"
    assert same_repo["headLabel"] == "feat/item-42"
    assert same_repo["baseLabel"] == "main"
    assert same_repo["avatarAccepted"] is True
    assert same_repo["labelColor"] == "d73a4a"
    assert same_repo["labelTip"] == "Something broken"
    assert same_repo["changes"] == {"files": 3, "additions": 24, "deletions": 5, "exact": True}
    assert same_repo["readiness"] == {
        "verdict": "ready",
        "tone": "success",
        "label": "Ready to merge",
    }
    assert same_repo["contributorId"] == "gh:ada"

    fork_draft = step["forkDraft"]
    assert fork_draft["number"] == 41
    assert fork_draft["state"] == "draft"
    assert fork_draft["authorName"] == "ghost"
    assert fork_draft["headLabel"] == "forker/demo:patch-1"
    assert fork_draft["baseLabel"] == "main"
    assert fork_draft["density"] == "compact"

    assert step["staleGating"] == {
        "mergedReadiness": None,
        "headMismatchChanges": None,
        "headMismatchReadiness": None,
    }
    assert step["avatarAllowlist"] == {
        "arbitraryHttpsRejected": True,
        "dataUrlRejected": True,
    }
    assert step["labelTipUpdated"] is True


def test_pulls_page_mounts_counts_activation_facets_and_filter_sync(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "/pulls wide-row page mount, counts, activation, live facets, filter URL sync, and disposal"
    ]
    assert step["headerTitle"] == "Pull requests"
    assert step["headerLineText"] == ""
    assert step["headerSummaryNumbers"] == []
    assert step["headerTabs"] == ["Open 2", "Closed 1", "All 3"]
    assert step["counterpartPage"] == "/pulls"
    assert step["initialRowNumbers"] == ["#42", "#41"]
    assert step["openedRoutes"] == ["/pull/42", "/pull/42"]
    assert step["assignedHrefs"] == []
    assert step["avatarPreserved"] is True
    assert step["imgCreationsDeltaAfterFacets"] == 0
    assert "+31" in step["changesText"]
    assert step["readinessVerdict"] == "ready"
    assert step["readinessTone"] == "success"
    assert step["closedRowNumbers"] == ["#9"]
    assert step["pushedHrefs"] == ["/pulls?state=closed"]
    assert step["retelledAges"] is True
    assert step["labelRetriedAfter500"] is True
    assert step["pendingLabelAborted"] is True
    assert step["emptyAfterDispose"] is True


def test_attach_surface_keeps_polling_and_probes_live_when_hidden(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps["attachSurface keeps polling and probes live across hidden Pulls tab"]
    assert step["refreshesBeforeAttach"] == 0
    assert step["refreshesAfterAttach"] >= 1
    assert step["refreshesAfterProbe"] > step["refreshesAfterAttach"]
    assert "poll" in step["timersKeptAfterHide"]
    assert "probe" in step["timersKeptAfterHide"]
    assert step["timersAfterDetach"] == 0


def test_publish_pull_facets_clears_stale_readiness_and_changes(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "publishPullFacets clears stale readiness/changes on merge, label update, and head push"
    ]
    assert step["initialReadinessLabel"] == "Ready to merge"
    assert step["initialChangesHeadPresent"] is True
    assert step["updatedReadinessLabel"] == "Approved to merge"
    assert step["mergedReadiness"] is None
    assert step["headPushClearedChanges"] is True
    assert step["headPushClearedReadiness"] is True


def test_load_more_paginates_past_display_rows_and_requests_scrolled_facets(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "Load More paginates past DISPLAY_ROWS with stable button node and scrolled facets"
    ]
    assert step["visibleAt500"] is True
    assert step["requestedPastIndex100"] is True
    assert step["stableButtonNode"] is True
    assert step["hiddenAt550"] is True
    assert step["reachedRow550"] is True


def test_cold_state_handoff_deferred_collection_and_generation_isolation(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "cold ?state=closed, panel handoff, deferred pulls collection, and generation/feed isolation"
    ]
    assert step["coldFirstState"] == "closed"
    assert step["closedTabActiveOnColdLoad"] is True
    assert step["deferredInitialCount"] == 0
    assert step["deferredInitialFreshness"] == "pending"
    assert step["deferredWokeUp"] is True
    assert step["panelFilterNotClobbered"] is True
    assert step["sidebarWantNotClobbered"] is True
    assert step["activatedViaShownPanel"] is True
    assert step["activatedViaOpenRouteWhenPanelHidden"] is True
    assert step["fallbackPreservedClosed"] is True
    assert step["titleUpdatedAtSameTimestamp"] is True
    assert step["titleProtectedAcrossFilterSwitch"] is True
    assert step["droppedPrunedFromFallbackMap"] is True


def test_parameterized_pulls_collection_freshness_and_cross_filter_guards(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "parameterized pulls collection reports per-filter freshness and guards cross-filter actions"
    ]
    assert step["invalidCollectionRejected"] is True
    assert step["invalidSourceRejected"] is True
    assert step["openInitialCount"] == 500
    assert step["openInitialFreshness"] == "current"
    assert step["unfetchedClosedCount"] == 0
    assert step["unfetchedClosedFreshness"] == "absent"
    assert step["crossFilterGuarded"] is True
    assert step["closedAfterSwitchCount"] == 1
    assert step["closedAfterSwitchFreshness"] == "stale"
    assert step["openWhileClosedActiveCount"] == 500
    assert step["openWhileClosedActiveFreshness"] == "current"
    assert step["openRefreshBlockedWhileClosedActive"] is True
    assert step["closedRefreshTargetedClosed"] is True
    assert step["emptyFetchedAllCount"] == 0
    assert step["emptyFetchedAllFreshness"] == "current"


def test_hidden_attach_surface_prefetch_watch_completes_listed_files(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "hidden attachSurface prefetch watch reads GET pulls-prefetch and emits listedFiles"
    ]
    assert step["prefetchPosts"] == 1
    assert step["listingCalled"] is True
    assert step["watchScheduled"] is True
    assert step["prefetchGets"] == 1
    assert step["listedCalls"] == [{"numbers": [10], "idle": True}]
    assert step["timersAfterOffline"] == 0


def test_panel_handoff_no_duplicate_history_and_direct_session_replacement(
    steps: dict[str, dict[str, Any]],
) -> None:
    step = steps[
        "panel handoff avoids duplicate history push and handles direct activeSession replacement"
    ]
    assert step["pushedBeforeHandoff"] == ["/pulls?state=closed"]
    assert step["pushedAfterHandoff"] == ["/pulls?state=closed"]
    assert step["panel1FilterChangedCount"] == 0
    assert step["panel1FilterAfterHandoff"] == "closed"
    assert step["rowsOnPanel1"] == ["#90"]
    assert step["rowsAfterDirectReplace"] == ["#99"]
    assert step["rowsAfterPanel2FilterSwitch"] == ["#98"]


def test_object_list_set_density_toggles_item_compact_class() -> None:
    """Dynamic setDensity toggles .mb-object-item--compact on mounted items as well as links."""
    require_node()
    script = r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./tests/dom/pulls-test-dom.js");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
(async () => {
  const doc = {
    createElement(tag) {
      const el = new FakeElement(tag);
      el.ownerDocument = doc;
      el.tagName = String(tag).toUpperCase();
      el.scrollTop = 0;
      el.clientHeight = 600;
      el.appendChild = (c) => { el.append(c); return c; };
      el.removeEventListener = () => {};
      return el;
    },
    createTextNode(text) { return String(text); },
    createDocumentFragment() {
      const f = new FakeElement("fragment");
      f.ownerDocument = doc;
      return f;
    },
    activeElement: null,
  };
  const sandbox = createSdkSandbox({ document: doc });
  global.window = sandbox;
  global.document = doc;
  const listMod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/static/object-list.js")).href
  );
  const host = doc.createElement("div");
  sandbox.metabrowser.objects.registerType("issue", {
    normalize: (x) => x,
    describe: (x) => ({ title: x.title, href: x.href }),
  });
  sandbox.metabrowser.objects.put({ type: "issue", id: "1", title: "One", href: "/issue/1" });
  const rows = [{ type: "issue", id: "1" }];
  const handle = listMod.mountList(host, {
    collection: {
      ref: { name: "issues" },
      rows: () => rows,
      freshness: () => "current",
      subscribe: () => () => {},
      release() {},
    },
    shape: "wide-row",
    density: "default",
    windowed: false,
  });
  const walk = (n, cls) => {
    if (!n || typeof n === "string") return null;
    if (n.classList?.contains(cls)) return n;
    for (const c of n.childNodes ?? []) {
      const hit = walk(c, cls);
      if (hit) return hit;
    }
    return null;
  };
  const itemBefore = walk(host, "mb-object-item");
  const beforeCompact = itemBefore?.classList.contains("mb-object-item--compact") ?? null;
  handle.setDensity("compact");
  const afterCompact = itemBefore?.classList.contains("mb-object-item--compact") ?? null;
  handle.setDensity("default");
  const afterDefault = itemBefore?.classList.contains("mb-object-item--compact") ?? null;
  handle.dispose();
  console.log(JSON.stringify({ beforeCompact, afterCompact, afterDefault }));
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
    assert out == {"beforeCompact": False, "afterCompact": True, "afterDefault": False}


@pytest.fixture(scope="module")
def filtered(steps: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What a page under a filter showed, by what had happened to its list (mb-uuta)."""
    return {entry["when"]: entry for entry in steps["a filtered page follows its list"]["entries"]}


def test_a_filtered_page_says_none_match_only_once_that_is_known(
    filtered: dict[str, dict[str, Any]],
) -> None:
    waiting = filtered["an earlier version saved the list, which is being read again"]
    assert (waiting["header"], waiting["list"]) == ("(mark)", "skeleton")
    none = filtered["the milestone of the one that matched is changed"]
    assert none["header"] == "0 matching pull requests"
    assert none["list"].startswith("No pull requests match the current filters.")


def test_a_filtered_page_is_read_once_for_each_change_of_its_list(
    filtered: dict[str, dict[str, Any]],
) -> None:
    for moved in (
        "it is read, and the row stored without its milestone has it",
        "the list moves, and the read for it ends at its deadline",
        "the milestone of the one that matched is changed",
    ):
        assert filtered[moved]["reads"] == 1, moved
    for rested in (
        "the list is checked, and has not moved",
        "five minutes at rest",
        "five minutes later",
        "five more minutes at rest",
    ):
        assert filtered[rested]["reads"] == 0, rested


def test_a_filtered_row_read_again_replaces_the_one_an_earlier_version_saved(
    filtered: dict[str, dict[str, Any]],
) -> None:
    # GitHub's update time is the same on both, so only the feed's generation tells them apart.
    read = filtered["it is read, and the row stored without its milestone has it"]
    assert read["list"] == "#2 v1"


def test_a_filtered_read_with_no_answer_ends_and_waits_for_its_reader(
    filtered: dict[str, dict[str, Any]],
) -> None:
    ended = filtered["the list moves, and the read for it ends at its deadline"]
    assert ended["waits"] is True
    assert ended["status"].startswith("The server did not answer.")
    assert "[Retry]" in ended["status"]
    assert ended["list"] == "#2 v1"
    assert filtered["Retry"]["reads"] == 1
    assert filtered["Retry"]["status"] == ""


@pytest.fixture(scope="module")
def failing(steps: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What a page under a filter showed whose route fails for the filter alone."""
    return {entry["when"]: entry for entry in steps["a filtered page whose route fails"]["entries"]}


def test_a_route_that_fails_is_not_taken_for_a_list_with_no_match(
    failing: dict[str, dict[str, Any]],
) -> None:
    # Its dispatcher answers for it with a 200.
    opened = failing["the list is answered"]
    assert (opened["header"], opened["list"]) == ("", "")
    assert opened["status"].startswith("The list could not be loaded.")
    for failed, before in (
        ("the list moves", "Retry, once the route answers"),
        ("Load more", "it moves again, once the route answers"),
    ):
        shown, kept = failing[before], failing[failed]
        assert shown["list"] != ""
        assert all(kept[part] == shown[part] for part in ("header", "list")), failed
        assert kept["status"].startswith("The list could not be loaded.")
        assert "[Retry]" in kept.get("foot", ""), failed


def test_a_filtered_read_that_fails_waits_for_its_reader_or_its_list(
    failing: dict[str, dict[str, Any]],
) -> None:
    for asked in (
        "it opens, and the list is not answered yet",
        "Retry, once the route answers",
        "the list moves",
        "it moves again, once the route answers",
        "Load more",
        "Load more, once the server has stopped",
        "it is back",
    ):
        assert failing[asked]["reads"] == 1, asked
    for rested in (
        "the list is answered",
        "five minutes later",
        "five minutes after that",
        "five minutes after Load more",
        "five minutes without it",
    ):
        assert failing[rested]["reads"] == 0, rested
    assert failing["it is back"]["status"] == ""


def test_a_list_with_no_row_stays_as_it_is_while_it_is_checked(
    filtered: dict[str, dict[str, Any]],
) -> None:
    # The button would lose a reader's focus if it were made again.
    assert filtered["five more minutes at rest"]["sameButton"] is True
    asked = filtered["GitHub is asked again"]
    assert asked["asked"] is True
    assert asked["list"] == filtered["every one is closed"]["list"] == "No open pull requests."


@pytest.fixture(scope="module")
def beside(steps: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What a page under a filter showed whose read fails beside a failure the list says."""
    entries = steps["a filtered page whose read fails beside the list's"]["entries"]
    return {entry["when"]: entry for entry in entries}


def test_a_filtered_read_that_fails_is_said_whatever_the_list_says(
    beside: dict[str, dict[str, Any]],
) -> None:
    # The list's own failure says its rows are shown, which none of the filter's is.
    failed = beside["the list says its own failure, and the filter's read fails"]
    assert (failed["header"], failed["list"]) == ("", "")
    assert failed["status"] == "The list could not be loaded. [Retry]"
    # One Retry reads the window again, and asks for the list's refresh too.
    retried = beside["Retry, once the route answers"]
    assert (retried["reads"], retried["asks"]) == (1, 1)
    assert retried["header"] == "150 matching pull requests"
    assert retried["status"].startswith("GitHub could not find this repository")


@pytest.fixture(scope="module")
def unasked(steps: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """What a page under a filter that none matches showed over a stale list not asked for."""
    entries = steps["a filtered page over a stale list not asked for yet"]["entries"]
    return {entry["when"]: entry for entry in entries}


def test_a_stale_list_not_asked_for_yet_is_pending_until_it_is(
    unasked: dict[str, dict[str, Any]],
) -> None:
    # Its ask may start a job that reads it again, so none matches only once it answers.
    before = unasked["a stale list, before it is asked for"]
    assert before["asks"] == 0
    assert (before["header"], before["list"]) == ("(mark)", "skeleton")
    after = unasked["it is asked for, and nothing is due"]
    assert after["asks"] == 1
    assert after["header"] == "0 matching pull requests"
    assert after["list"].startswith("No pull requests match the current filters.")


def test_pulls_page_cancel_pending_blocks_debounced_search_and_unfiltered_overwrite() -> None:
    """cancelPending() stops debounced search fetches and blocks unfiltered DOM overwrites (A3)."""
    require_node()
    script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { collectByClass, openPage } = require("./tests/dom/github-issues-page-session.js");

const settle = async (turns = 16) => {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
};

function makePullRow(number, title = `PR ${number}`) {
  return {
    type: "pull-request",
    id: String(number),
    href: `/pull/${number}`,
    title,
    updated_at: "2026-12-19T12:00:00Z",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    merged_at: null,
    actor: { name: "ada", login: "ada", avatar_url: null, is_bot: false, contributor_id: "gh:ada" },
    number,
    state: "open",
    is_draft: false,
    head: { ref: `feat/${number}`, sha: "a".repeat(40), repo: "octo/demo" },
    base: { ref: "main", sha: "b".repeat(40), repo: "octo/demo" },
    labels: [],
    assignees: [],
    milestone: null,
    review_decision: null,
    comments_count: 0,
  };
}

function makePullsEnvelope(state, rows, overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    list: state,
    refreshing: false,
    last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
    total: rows.length,
    matched: rows.length,
    fetched: rows.length,
    repository_total: rows.length,
    filter_totals: { open: rows.length, closed: 0, all: rows.length },
    facets: { authors: ["ada"], labels: [], assignees: [], milestones: [] },
    catalog_fetched: rows.length,
    backfill_capped: false,
    complete: true,
    generation: "1:1",
    limit: 100,
    next_after: null,
    rows,
    ...overrides,
  };
}

(async () => {
  const page = await openPage();
  const { doc, sandbox } = page;
  sandbox.location.pathname = "/pulls";
  sandbox.location.search = "";
  const githubDir = path.join(process.cwd(), "src/metabrowser/builtin_plugins/github");
  const pullsPageMod = await import(pathToFileURL(path.join(githubDir, "pulls-page.js")).href);
  const pullsPanelMod = await import(pathToFileURL(path.join(githubDir, "pulls-panel.js")).href);

  // Track mb.objects.put calls after cancelPending().
  const origPut = sandbox.metabrowser.objects.put.bind(sandbox.metabrowser.objects);
  let trackingPuts = false;
  let putsAfterCancel = 0;
  sandbox.metabrowser.objects.put = (...args) => {
    if (trackingPuts) {
      putsAfterCancel += 1;
    }
    return origPut(...args);
  };

  const requests = [];
  let controllerVersion = 1;
  page.serve(async (url) => {
    requests.push(url);
    const parsed = new URL(url, "http://localhost");
    const q = parsed.searchParams.get("q") ?? "";
    if (q === "only42") {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"e-f1"' },
        json: async () => makePullsEnvelope("open", [makePullRow(42, "Only match")]),
      };
    }
    const rows =
      controllerVersion === 1
        ? [makePullRow(42), makePullRow(41)]
        : [makePullRow(43), makePullRow(42), makePullRow(41)];
    return {
      ok: true,
      status: 200,
      headers: { get: () => `"e-u${controllerVersion}"` },
      json: async () => makePullsEnvelope("open", rows, { generation: `${controllerVersion}:1` }),
    };
  });

  // Part 1: Typing in search, calling cancelPending(), waiting >200ms, then dispose()
  // must spawn ZERO filtered fetches and ZERO post-cancel objects.put() writes.
  {
    const host = doc.createElement("div");
    doc.body.appendChild(host);
    const handle = pullsPageMod.mountPullsPage(host, {}, sandbox.metabrowser);
    await settle();

    const searchInput = collectByClass(host, "github-list-search-input")[0];
    searchInput.value = "needle";
    searchInput.dispatch("input");
    trackingPuts = true;
    handle.cancelPending();

    await new Promise((r) => setTimeout(r, 260));
    await settle();
    handle.dispose();
    await new Promise((r) => setTimeout(r, 40));

    assert.deepEqual(
      requests.filter((u) => u.includes("q=needle")),
      [],
      "debounced search timer must not fire after cancelPending()",
    );
    assert.equal(putsAfterCancel, 0, "no objects.put writes may occur after cancelPending()");
    trackingPuts = false;
  }

  // Part 2: Filtered /pulls sharing activeSession.controller must not overwrite departing
  // filtered rows with unfiltered rows when activeSession updates after cancelPending().
  {
    const panelContainer = doc.createElement("div");
    const panelHandle = pullsPanelMod.mountPullsPanel(
      panelContainer,
      {
        pullsNav: {
          filter: "open",
          current: null,
          file: null,
          shown: true,
          toolbar: doc.createElement("div"),
          metadata: doc.createElement("div"),
          operationalStatus: doc.createElement("div"),
          refreshParts: null,
          scrollRoot: panelContainer,
          open: () => Promise.resolve(),
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged() {},
        },
      },
      sandbox.metabrowser,
    );
    await settle();

    const ctrl = pullsPanelMod.getActivePullsPanel()?.controller;
    assert.ok(ctrl, "mountPullsPanel must register active Pulls panel");
    sandbox.location.pathname = "/pulls";
    sandbox.location.search = "?q=only42";

    const host = doc.createElement("div");
    doc.body.appendChild(host);
    const handle = pullsPageMod.mountPullsPage(host, {}, sandbox.metabrowser);
    await settle();
    assert.deepEqual(
      collectByClass(host, "github-pull-wide-number").map((el) => el.textContent),
      ["#42"],
    );

    handle.cancelPending();

    // Update the shared controller while the outgoing filtered page sits inert during handoff.
    controllerVersion = 2;
    ctrl.setFilter("closed", { fromAddress: true });
    ctrl.setFilter("open", { fromAddress: true });
    await settle();

    // Departing inert DOM must still show only #42 (not overwritten with #43, #42, #41).
    assert.deepEqual(
      collectByClass(host, "github-pull-wide-number").map((el) => el.textContent),
      ["#42"],
    );

    handle.dispose();
    panelHandle.dispose();
  }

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
