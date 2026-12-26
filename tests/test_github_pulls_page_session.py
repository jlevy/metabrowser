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
    assert step["headerTitle"] == "Pull Requests"
    assert step["headerLineText"] == "3 pull requests · 2 open"
    assert step["headerSummaryNumbers"] == ["3", "2"]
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
