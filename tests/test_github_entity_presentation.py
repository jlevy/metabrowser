"""Structural and behavioral parity contract for unified Issue & Pull Request presentation.

Pins `builtin_plugins/github/entity-presentation.js` across all GitHub surfaces:
- `pullCommentsCount` / `pullCommentBreakdown` / `formatCommentBreakdown` parity between
  catalog GraphQL `totalCommentsCount` and loaded `PullRecord` objects (never raw `len(reviews)`).
- Compact nav rows (`issues-panel.js` & `pulls-panel.js`): avatar-only author (zero visible
  author name text) followed immediately by `.github-comment-count` with Lucide
  `message-square` SVG when `N > 0`, hidden when `N === 0`, updating in place without losing
  avatar `<img>` identity.
- Overview wide rows (`issues-page.js` & `pulls-page.js`): `.github-comment-count` with
  `message-square` SVG when `N > 0`, hidden when `0`, preserving semantic review verdicts.
- Detail page headers & sticky scroll bars (`issue-page.js` & `pull-page.js`): `OpenedRow`
  always renders `[💬 0 comments]` / `[💬 1 comment]` / `[💬 N comments]` with Lucide
  `message-square` SVG, breakdown tooltips on PRs, smooth-scroll / tab-switch conversation
  anchor, and compact `[💬 N]` (hidden when `0`) in sticky bars.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.required_tools import require_node

ROOT = Path(__file__).resolve().parents[1]
GITHUB_DIR = ROOT / "src" / "metabrowser" / "builtin_plugins" / "github"
NODE_TIMEOUT_S = 30


def _run_node(script: str) -> dict[str, Any]:
    require_node()
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        timeout=NODE_TIMEOUT_S,
        check=False,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_single_source_message_square_glyph_and_delegation() -> None:
    """Only entity-presentation.js defines the message-square SVG and owns renderCommentTally."""

    entity_js = (GITHUB_DIR / "entity-presentation.js").read_text(encoding="utf-8")
    chrome_js = (GITHUB_DIR / "github-list-chrome.js").read_text(encoding="utf-8")
    issue_page_js = (GITHUB_DIR / "issue-page.js").read_text(encoding="utf-8")
    pull_page_js = (GITHUB_DIR / "pull-page.js").read_text(encoding="utf-8")

    # Single Lucide `message-square` path definition lives in entity-presentation.js.
    message_square_path = "M22 17a2 2 0 0 1-2 2H6.828"
    assert message_square_path in entity_js
    for filename in (
        "github-list-chrome.js",
        "issues-panel.js",
        "pulls-panel.js",
        "issues-page.js",
        "pulls-page.js",
        "issue-page.js",
        "pull-page.js",
    ):
        source = (GITHUB_DIR / filename).read_text(encoding="utf-8")
        assert message_square_path not in source, (
            f"{filename} must not duplicate message-square SVG"
        )

    assert "renderCommentTally(" in chrome_js
    assert "createDetailCommentAnchor(" in issue_page_js
    assert "createDetailCommentAnchor(" in pull_page_js
    ui_js = (GITHUB_DIR / "github-ui.js").read_text(encoding="utf-8")
    for source in (ui_js, issue_page_js, pull_page_js):
        assert "stickyHeaderBar" not in source
        assert "github-sticky-header" not in source


def test_pull_comments_count_breakdown_and_entity_descriptor() -> None:
    """pullCommentsCount matches catalog totalCommentsCount and never counts empty reviews."""

    out = _run_node(
        r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
(async () => {
  const mod = await import(
    pathToFileURL(path.join(process.cwd(), "src/metabrowser/builtin_plugins/github/entity-presentation.js")).href
  );
  const fullRecord = {
    pull: {
      number: 42,
      title: "Unify comment tallies",
      state: "open",
      draft: false,
      merged: false,
      author: "ada",
      author_avatar_url: "https://avatars.githubusercontent.com/u/1?s=40",
      base: { ref: "main", repository: "octo/demo" },
      head: { ref: "feat/entity", sha: "a".repeat(40), repository: "octo/demo" },
      labels: [{ name: "ui", color: "0052cc", description: "UI polish" }],
      created_at: "2026-12-28T10:00:00Z",
      updated_at: "2026-12-29T10:00:00Z",
    },
    issue_comments: [{ id: 1, body: "Looks great" }, { id: 2, body: "One nit" }],
    review_comments: [{ id: 10, body: "Inline 1" }, { id: 11, body: "Inline 2" }],
    reviews: [
      { id: 100, state: "APPROVED", body: "" },
      { id: 101, state: "COMMENTED", body: "   \n  " },
      { id: 102, state: "CHANGES_REQUESTED", body: "Please add tests" },
    ],
  };
  const breakdown = mod.pullCommentBreakdown(fullRecord);
  const recordTotal = mod.pullCommentsCount(fullRecord, { comments_count: 99 });
  const catalogFallback = mod.pullCommentsCount(null, { comments_count: 5 });
  const numericFallback = mod.pullCommentsCount(null, 3);
  const emptyFallback = mod.pullCommentsCount(null, null);

  const issueCatalog = {
    number: 18,
    title: "Track comment parity",
    state: "closed",
    state_reason: "completed",
    actor: { name: "Ada Lovelace", login: "ada", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" },
    comments_count: 4,
    reactions_count: 2,
    labels: [{ name: "bug", color: "d73a4a", description: "Defect" }],
    assignees: [{ login: "ada", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" }],
    milestone: { title: "v1.0" },
    sub_issues: { total: 3, completed: 2, percent_completed: 67 },
    created_at: "2026-12-20T00:00:00Z",
    updated_at: "2026-12-29T00:00:00Z",
    closed_at: "2026-12-29T00:00:00Z",
  };
  const issueDesc = mod.describeGitHubEntity("issue", issueCatalog);
  const pullDesc = mod.describeGitHubEntity("pull", fullRecord, { repoName: "octo/demo" });

  console.log(JSON.stringify({
    breakdown,
    recordTotal,
    catalogFallback,
    numericFallback,
    emptyFallback,
    fmtZero: mod.formatCommentBreakdown(0),
    fmtOne: mod.formatCommentBreakdown(1),
    fmtSingleKind: mod.formatCommentBreakdown({ total: 3, conversation: 3, inlineReview: 0, reviewSummaries: 0 }),
    fmtTwoKinds: mod.formatCommentBreakdown({ total: 5, conversation: 2, inlineReview: 3, reviewSummaries: 0 }),
    fmtThreeKinds: mod.formatCommentBreakdown(breakdown),
    fmtPluralSummaries: mod.formatCommentBreakdown({ total: 4, conversation: 2, inlineReview: 0, reviewSummaries: 2 }),
    issueDesc: {
      kind: issueDesc.kind,
      displayState: issueDesc.displayState,
      commentsCount: issueDesc.commentsCount,
      commentBreakdown: issueDesc.commentBreakdown,
      authorName: issueDesc.author.name,
      milestone: issueDesc.milestone,
      subIssuesTotal: issueDesc.subIssues?.total ?? null,
    },
    pullDesc: {
      kind: pullDesc.kind,
      displayState: pullDesc.displayState,
      commentsCount: pullDesc.commentsCount,
      commentBreakdown: pullDesc.commentBreakdown,
      headLabel: pullDesc.headLabel,
      baseLabel: pullDesc.baseLabel,
    },
    unsafePullHref: mod.describeGitHubEntity("pull", { number: 7, href: "javascript:alert(1)" }).href,
    externalPullHref: mod.describeGitHubEntity("pull", { number: 7, href: "https://evil.example/pull/7" }).href,
    nanPull: {
      number: mod.describeGitHubEntity("pull", { number: Number.NaN }).number,
      href: mod.describeGitHubEntity("pull", { number: Number.NaN }).href,
    },
    negIssue: {
      number: mod.describeGitHubEntity("issue", { number: -5 }).number,
      href: mod.describeGitHubEntity("issue", { number: -5 }).href,
    },
    truncatedPullCount: mod.pullCommentsCount(
      { issue_comments: [{}], review_comments: [], reviews: [], truncated: { issue_comments: true } },
      1250,
    ),
  }));
})();
"""
    )

    assert out["unsafePullHref"] == "/pull/7"
    assert out["externalPullHref"] == "/pull/7"
    assert out["nanPull"] == {"number": 0, "href": "/pull/0"}
    assert out["negIssue"] == {"number": 0, "href": "/issue/0"}
    assert out["truncatedPullCount"] == 1250

    assert out["breakdown"] == {
        "total": 5,
        "conversation": 2,
        "inlineReview": 2,
        "reviewSummaries": 1,
    }
    assert out["recordTotal"] == 5
    assert out["catalogFallback"] == 5
    assert out["numericFallback"] == 3
    assert out["emptyFallback"] == 0
    assert out["fmtZero"] == "0 comments"
    assert out["fmtOne"] == "1 comment"
    assert out["fmtSingleKind"] == "3 comments"
    assert out["fmtTwoKinds"] == "5 comments (2 conversation, 3 inline review)"
    assert out["fmtThreeKinds"] == "5 comments (2 conversation, 2 inline review, 1 review summary)"
    assert out["fmtPluralSummaries"] == "4 comments (2 conversation, 2 review summaries)"
    assert out["issueDesc"] == {
        "kind": "issue",
        "displayState": "completed",
        "commentsCount": 4,
        "commentBreakdown": None,
        "authorName": "Ada Lovelace",
        "milestone": "v1.0",
        "subIssuesTotal": 3,
    }
    assert out["pullDesc"] == {
        "kind": "pull",
        "displayState": "open",
        "commentsCount": 5,
        "commentBreakdown": {
            "total": 5,
            "conversation": 2,
            "inlineReview": 2,
            "reviewSummaries": 1,
        },
        "headLabel": "feat/entity",
        "baseLabel": "main",
    }


def test_compact_nav_rows_avatar_only_and_in_place_comment_tally() -> None:
    """Issues and Pulls compact nav rows render avatar-only + immediate [💬 N] without rebuilding avatars."""

    out = _run_node(
        r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement, FakeNode } = require("./tests/dom/pulls-test-dom.js");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");
const { withOperationalRequests } = require("./tests/dom/operational-requests-fixture.js");

class TestEl extends FakeElement {
  getAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      return this.dataset[key] ?? null;
    }
    return super.getAttribute(name);
  }
  removeAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      delete this.dataset[key];
      return;
    }
    super.removeAttribute(name);
  }
  get children() {
    return this.childNodes.filter((n) => n instanceof FakeElement);
  }
  appendChild(node) {
    this.append(node);
    return node;
  }
  removeEventListener() {}
  get previousElementSibling() {
    if (!this.parentNode) return null;
    const kids = this.parentNode.childNodes.filter((n) => n instanceof FakeElement);
    const idx = kids.indexOf(this);
    return idx > 0 ? kids[idx - 1] : null;
  }
  get nextElementSibling() {
    if (!this.parentNode) return null;
    const kids = this.parentNode.childNodes.filter((n) => n instanceof FakeElement);
    const idx = kids.indexOf(this);
    return idx >= 0 && idx + 1 < kids.length ? kids[idx + 1] : null;
  }
  get nextSibling() {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 && idx + 1 < this.parentNode.childNodes.length
      ? this.parentNode.childNodes[idx + 1]
      : null;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector) {
    const out = [];
    const matches = (node) => {
      if (!(node instanceof FakeElement)) return false;
      if (selector === "svg") return node.localName === "svg";
      if (selector === "img") return node.localName === "img";
      if (selector.startsWith(".")) {
        return node.classList.contains(selector.slice(1));
      }
      return node.localName === selector;
    };
    const walk = (node) => {
      for (const child of node.childNodes ?? []) {
        if (matches(child)) out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
}

const textOf = (node) =>
  node.data !== undefined ? node.data : (node.childNodes ?? []).map(textOf).join("");

const doc = {
  activeElement: null,
  visibilityState: "visible",
  baseURI: "http://localhost/view/",
  cookie: "",
  body: { append() {} },
  head: { append() {} },
  documentElement: { getAttribute: () => null },
  addEventListener() {},
  createElement: (tag) => new TestEl(tag),
  createDocumentFragment: () => new FakeNode("#fragment"),
  importNode: (node) => {
    const clone = new TestEl(node.localName || "svg");
    for (const [k, v] of node.attributes ?? []) clone.setAttribute(k, v);
    Object.assign(clone.dataset, node.dataset ?? {});
    return clone;
  },
};

const frames = [];
globalThis.document = doc;
globalThis.window = {
  addEventListener() {},
  removeEventListener() {},
  setTimeout: () => 0,
  clearTimeout() {},
  setInterval: () => 0,
  clearInterval() {},
  requestAnimationFrame(cb) { frames.push(cb); return frames.length; },
  cancelAnimationFrame() {},
  navigator: { onLine: true },
};
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "24" });
globalThis.HTMLElement = TestEl;
globalThis.Element = TestEl;
globalThis.MouseEvent = class {};
globalThis.DOMParser = class {
  parseFromString(markup) {
    const svg = new TestEl("svg");
    if (markup.includes("M22 17a2 2 0 0 1-2 2H6.828")) {
      svg.setAttribute("data-glyph", "message-square");
    }
    return { body: { firstElementChild: svg } };
  }
};
globalThis.IntersectionObserver = class {
  takeRecords() {}
  observe() {}
  disconnect() {}
};

const sdkSandbox = createSdkSandbox({ document: doc });
const mb = {
  ...sdkSandbox.metabrowser,
  formatInteger: (n) => n.toLocaleString("en-US"),
  titleNodes: (t) => [t],
  ageLabel: (epoch, opts = {}) => {
    const s = doc.createElement("span");
    s.className = opts.className ? `age ${opts.className}` : "age";
    if (opts.tip) s.setAttribute("data-tip-text", opts.tip);
    s.textContent = epoch ? "2h" : "";
    return s;
  },
  retellAge: (el) => el.textContent ?? "",
  actorIdentity: (name, opts = {}) => {
    const el = doc.createElement("span");
    el.className = `actor-identity${opts.iconOnly ? " actor-identity-icon-only" : ""}${opts.className ? ` ${opts.className}` : ""}`;
    if (opts.iconOnly) {
      el.setAttribute("role", "img");
      el.setAttribute("aria-label", name);
    }
    const box = doc.createElement("span");
    box.className = "actor-avatar";
    if (opts.avatar) {
      const img = doc.createElement("img");
      img.setAttribute("src", opts.avatar);
      box.append(img);
    }
    el.append(box);
    if (!opts.iconOnly) {
      const strong = doc.createElement("strong");
      strong.className = `actor-name${opts.nameClass ? ` ${opts.nameClass}` : ""}`;
      strong.textContent = name;
      el.append(strong);
    }
    return el;
  },
  perf: { measure: (_n, fn) => fn(), measureAsync: (_n, fn) => fn(), span: () => ({ end() {} }) },
  errors: { withRequestDeadline: (fn) => fn(new AbortController().signal), waitForSignal: () => Promise.resolve() },
  highlightChange() {},
  clearChangeHighlight() {},
  countPartsNodes: (parts) => parts.map((p) => (typeof p === "string" ? p : p.number ?? p.separator ?? "")),
  icons: { chevron: "<svg></svg>" },
  createLoadingProgress: () => doc.createElement("span"),
  loadChangedFilesTree: () => Promise.resolve(null),
  whenIdle: () => () => {},
};
globalThis.window.metabrowser = mb;

const settle = async () => {
  for (let i = 0; i < 15; i += 1) await new Promise((r) => setImmediate(r));
  for (const fn of frames.splice(0)) fn();
  for (let i = 0; i < 10; i += 1) await new Promise((r) => setImmediate(r));
};

(async () => {
  const githubDir = path.join(process.cwd(), "src/metabrowser/builtin_plugins/github");

  // --- 1. Issues sidebar panel (`issues-panel.js`) ---
  let issueCommentCount = 5;
  const makeIssueEnvelope = () => ({
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    has_issues_enabled: true,
    refreshing: false,
    complete: true,
    matched: 2,
    total: 2,
    repository_total: 2,
    filter_totals: { open: 2, closed: 0, all: 2 },
    rows: [
      {
        type: "issue",
        id: "101",
        number: 101,
        title: "Issue with active discussion",
        state: "open",
        actor: { name: "Ada Lovelace", login: "ada", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" },
        comments_count: issueCommentCount,
        created_at: "2026-12-28T10:00:00Z",
        updated_at: "2026-12-29T10:00:00Z",
      },
      {
        type: "issue",
        id: "102",
        number: 102,
        title: "Quiet issue with zero comments",
        state: "open",
        actor: { name: "Grace Hopper", login: "grace", avatar_url: "https://avatars.githubusercontent.com/u/2?s=40" },
        comments_count: 0,
        created_at: "2026-12-28T10:00:00Z",
        updated_at: "2026-12-29T10:00:00Z",
      },
    ],
  });

  globalThis.fetch = async (route) => {
    if (String(route).startsWith("/api/plugin/github/issues?")) {
      return { status: 200, headers: { get: () => null }, json: async () => makeIssueEnvelope() };
    }
    return { status: 200, headers: { get: () => null }, json: async () => ({}) };
  };

  const issuesPanelMod = await import(pathToFileURL(path.join(githubDir, "issues-panel.js")).href).then(
    withOperationalRequests,
  );
  const issuesContainer = doc.createElement("div");
  const issuesHandle = issuesPanelMod.mountIssuesPanel(
    issuesContainer,
    {
      issuesNav: {
        shown: true,
        filter: "open",
        current: null,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: issuesContainer,
        open() {},
        filterChanged() {},
        onIssuesDisabled() {},
      },
    },
    mb,
  );
  await settle();

  const issueRows = issuesContainer.querySelectorAll(".github-issues-row");
  const row101 = issueRows.find((r) => r.dataset.issueNumber === "101");
  const row102 = issueRows.find((r) => r.dataset.issueNumber === "102");
  const meta101 = row101.querySelector(".github-issues-row-meta");
  const author101 = row101.querySelector(".github-issues-row-author");
  const avatarImg101Before = author101.querySelector("img");
  const tally101 = row101.querySelector(".github-comment-count");
  const tally101TextBefore = textOf(tally101);
  const tally102 = row102.querySelector(".github-comment-count");

  // Update comments_count 5 -> 8 via refresh/re-read and verify avatar <img> node stays identical.
  issueCommentCount = 8;
  issuesPanelMod.getActiveIssuesPanel().controller.setFilter("all");
  await settle();
  const row101After = issuesContainer.querySelectorAll(".github-issues-row").find((r) => r.dataset.issueNumber === "101");
  const avatarImg101After = row101After.querySelector(".github-issues-row-author").querySelector("img");
  const tally101AfterText = textOf(row101After.querySelector(".github-comment-count"));

  issuesHandle.dispose();

  // --- 2. Pulls sidebar panel (`pulls-panel.js`) ---
  let prCommentCount = 6;
  const makePullsEnvelope = () => ({
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    list: "open",
    fetched_at: "2026-12-29T10:00:00Z",
    reader: "ada",
    fresh_for_s: 30,
    refreshing: false,
    last_refresh: null,
    fetched: 2,
    complete: true,
    truncated: false,
    total: 2,
    repository_total: 2,
    filter_totals: { open: 2, closed: 0, all: 2 },
    catalog_fetched: 2,
    generation: `gen-${prCommentCount}`,
    count_at: "2026-12-29T10:00:00Z",
    limit: 100,
    next_after: null,
    rows: [
      {
        type: "pull-request",
        id: "201",
        href: "/pull/201",
        number: 201,
        title: "PR with active comments",
        state: "open",
        actor: { name: "Ada Lovelace", login: "ada", avatar_url: "https://avatars.githubusercontent.com/u/1?s=40" },
        comments_count: prCommentCount,
        created_at: "2026-12-28T10:00:00Z",
        updated_at: "2026-12-29T10:00:00Z",
        base: { ref: "main", sha: null, repository: "octo/demo" },
        head: { ref: "feat/a", sha: "a".repeat(40), repository: "octo/demo" },
        labels: [],
      },
      {
        type: "pull-request",
        id: "202",
        href: "/pull/202",
        number: 202,
        title: "PR with zero comments",
        state: "open",
        actor: { name: "Grace Hopper", login: "grace", avatar_url: "https://avatars.githubusercontent.com/u/2?s=40" },
        comments_count: 0,
        created_at: "2026-12-28T10:00:00Z",
        updated_at: "2026-12-29T10:00:00Z",
        base: { ref: "main", sha: null, repository: "octo/demo" },
        head: { ref: "feat/b", sha: "b".repeat(40), repository: "octo/demo" },
        labels: [],
      },
    ],
  });

  globalThis.fetch = async (route) => {
    const url = String(route);
    if (url.startsWith("/api/plugin/github/pulls?")) {
      return {
        status: 200,
        headers: { get: (k) => (k.toLowerCase() === "etag" ? `"pr-${prCommentCount}"` : null) },
        json: async () => makePullsEnvelope(),
      };
    }
    if (url === "/api/plugin/github/pulls-refresh") {
      return {
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", pulls: makePullsEnvelope() }),
      };
    }
    if (url === "/api/plugin/github/stacks") {
      return { status: 200, headers: { get: () => null }, json: async () => ({ state: "absent", stacks: [] }) };
    }
    return { status: 200, headers: { get: () => null }, json: async () => ({}) };
  };

  const pullsPanelMod = await import(pathToFileURL(path.join(githubDir, "pulls-panel.js")).href).then(
    withOperationalRequests,
  );
  const pullsContainer = doc.createElement("div");
  const pullsHandle = pullsPanelMod.mountPullsPanel(
    pullsContainer,
    {
      pullsNav: {
        shown: true,
        filter: "open",
        current: null,
        toolbar: doc.createElement("div"),
        metadata: doc.createElement("div"),
        operationalStatus: null,
        refreshParts: null,
        scrollRoot: null,
        open() {},
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
      },
    },
    mb,
  );
  await settle();

  const prRows = pullsContainer.querySelectorAll(".github-pulls-row");
  const pullRowA = prRows.find((r) => r.dataset.number === "201");
  const pullRowB = prRows.find((r) => r.dataset.number === "202");
  const pullRowAHeading = pullRowA.querySelector(".github-pulls-heading");
  const pullRowATail = pullRowA.querySelector(".github-pulls-tail");
  const pullRowABy = pullRowATail.querySelector(".github-pulls-by");
  const pullRowAAge = pullRowATail.querySelector(".github-pulls-age");
  const pullRowAChange = pullRowATail.querySelector(".github-pulls-change");
  const pullRowAAvatarBefore = pullRowABy.querySelector("img");
  const pullRowATally = pullRowATail.querySelector(".github-comment-count");
  const pullRowATallyAfterAge =
    pullRowAAge.previousElementSibling === pullRowABy &&
    pullRowATally.previousElementSibling === pullRowAAge &&
    pullRowATally.nextElementSibling === pullRowAChange;
  const pullRowANumberInHeading =
    pullRowAHeading.querySelector(".github-pulls-number")?.textContent === "#201" &&
    pullRowATail.querySelector(".github-pulls-number") === null;
  const pullRowATallyHasSvg = pullRowATally.querySelector("svg")?.getAttribute("data-glyph") === "message-square";
  const pullRowATallyTip = pullRowATally.getAttribute("data-tip-text");
  const pullRowATallyTextBefore = textOf(pullRowATally);
  const pullRowBTally = pullRowB.querySelector(".github-comment-count");
  const rowSaidOf = (r) => textOf(r.childNodes.find((n) => n.className === "sr-only"));
  const pullRowASaidBefore = rowSaidOf(pullRowA);
  const pullRowBSaid = rowSaidOf(pullRowB);

  // Live update: comments_count 6 -> 9 in place on same open filter.
  prCommentCount = 9;
  pullsPanelMod.getActivePullsPanel().controller.onFocus();
  await settle();
  const pullRowAAfter = pullsContainer.querySelectorAll(".github-pulls-row").find((r) => r.dataset.number === "201");
  const pullRowAAvatarAfter = pullRowAAfter.querySelector(".github-pulls-by").querySelector("img");
  const pullRowATallyAfterText = textOf(pullRowAAfter.querySelector(".github-comment-count"));
  const pullRowASaidAfter = rowSaidOf(pullRowAAfter);

  // Live update: comments_count 9 -> 0 removes tally while preserving avatar <img>.
  prCommentCount = 0;
  pullsPanelMod.getActivePullsPanel().controller.onFocus();
  await settle();
  const pullRowAZeroTally = pullsContainer
    .querySelectorAll(".github-pulls-row")
    .find((r) => r.dataset.number === "201")
    .querySelector(".github-comment-count");
  const pullRowAAvatarAtZero = pullsContainer
    .querySelectorAll(".github-pulls-row")
    .find((r) => r.dataset.number === "201")
    .querySelector(".github-pulls-by")
    .querySelector("img");

  pullsHandle.dispose();

  console.log(JSON.stringify({
    issues: {
      authorIconOnly: author101.classList.contains("actor-identity-icon-only"),
      authorVisibleText: textOf(author101),
      authorAriaLabel: author101.getAttribute("aria-label"),
      authorTip: author101.getAttribute("data-tip-text"),
      numberInTop:
        row101.querySelector(".github-issues-row-top").querySelector(".github-issue-row-number")?.textContent === "#101" &&
        meta101.querySelector(".github-issue-row-number") === null,
      tallyAfterAge:
        meta101.querySelector(".github-issues-row-age")?.previousElementSibling === author101 &&
        tally101.previousElementSibling === meta101.querySelector(".github-issues-row-age"),
      tallyHasSvg: tally101.querySelector("svg")?.getAttribute("data-glyph") === "message-square",
      tallyText: tally101TextBefore,
      tallyHiddenWhenZero: tally102 === null || tally102.hidden === true,
      avatarPreservedOnCommentUpdate: avatarImg101Before !== null && avatarImg101Before === avatarImg101After,
      tallyUpdatedText: tally101AfterText,
      metaTextHasNoFullName: !textOf(meta101).includes("Ada"),
    },
    pulls: {
      numberInHeading: pullRowANumberInHeading,
      tallyAfterAgeBeforeChange: pullRowATallyAfterAge,
      tallyHasSvg: pullRowATallyHasSvg,
      tallyTip: pullRowATallyTip,
      tallyText: pullRowATallyTextBefore,
      tallyHiddenWhenZero: pullRowBTally === null || pullRowBTally.hidden === true,
      saidBefore: pullRowASaidBefore,
      saidZero: pullRowBSaid,
      saidAfter: pullRowASaidAfter,
      tallyUpdatedText: pullRowATallyAfterText,
      avatarPreservedOnCommentUpdate: pullRowAAvatarBefore !== null && pullRowAAvatarBefore === pullRowAAvatarAfter,
      tallyRemovedAtZero: pullRowAZeroTally === null,
      avatarPreservedAtZero: pullRowAAvatarBefore === pullRowAAvatarAtZero,
    },
  }));
})();
"""
    )

    assert out["issues"] == {
        "authorIconOnly": True,
        "authorVisibleText": "",
        "authorAriaLabel": "Ada Lovelace",
        "authorTip": "Ada Lovelace",
        "numberInTop": True,
        "tallyAfterAge": True,
        "tallyHasSvg": True,
        "tallyText": "5",
        "tallyHiddenWhenZero": True,
        "avatarPreservedOnCommentUpdate": True,
        "tallyUpdatedText": "8",
        "metaTextHasNoFullName": True,
    }
    assert out["pulls"] == {
        "numberInHeading": True,
        "tallyAfterAgeBeforeChange": True,
        "tallyHasSvg": True,
        "tallyTip": None,
        "tallyText": "6",
        "tallyHiddenWhenZero": True,
        "saidBefore": "ada · #201 · 6 comments · 2h",
        "saidZero": "grace · #202 · 2h",
        "saidAfter": "ada · #201 · 9 comments · 2h",
        "tallyUpdatedText": "9",
        "avatarPreservedOnCommentUpdate": True,
        "tallyRemovedAtZero": True,
        "avatarPreservedAtZero": True,
    }


def test_overview_wide_rows_and_detail_headers_and_sticky_bars() -> None:
    """Overview wide rows, /issue/<N> & /pull/<N> headers, conversation anchors, and sticky bars align."""

    out = _run_node(
        r"""
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement, FakeNode } = require("./tests/dom/pulls-test-dom.js");
const { createSdkSandbox } = require("./tests/dom/sdk-sandbox.js");

class TestEl extends FakeElement {
  constructor(tag) {
    super(tag);
    this.scrollCalls = [];
    this.listeners = new Map();
  }
  getAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      return this.dataset[key] ?? null;
    }
    return super.getAttribute(name);
  }
  removeAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
      delete this.dataset[key];
      return;
    }
    super.removeAttribute(name);
  }
  get children() {
    return this.childNodes.filter((n) => n instanceof FakeElement);
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  dispatchClick() {
    let prevented = false;
    const ev = { button: 0, preventDefault() { prevented = true; } };
    for (const fn of this.listeners.get("click") ?? []) fn(ev);
    return prevented;
  }
  scrollIntoView(opts) {
    this.scrollCalls.push(opts);
  }
  closest() { return null; }
  after(...nodes) {
    if (!this.parentNode) return;
    const idx = this.parentNode.childNodes.indexOf(this);
    for (let i = 0; i < nodes.length; i += 1) {
      const n = nodes[i];
      if (typeof n !== "string") {
        n.remove();
        n.parentNode = this.parentNode;
      }
      this.parentNode.childNodes.splice(idx + 1 + i, 0, n);
    }
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
  querySelectorAll(selector) {
    const out = [];
    const parts = selector.split(",").map((s) => s.trim());
    const matchesOne = (node, sel) => {
      if (!(node instanceof FakeElement)) return false;
      if (sel.startsWith('[id^="') && sel.endsWith('"]')) {
        const prefix = sel.slice(6, -2);
        return (node.getAttribute("id") ?? "").startsWith(prefix);
      }
      if (sel.startsWith(".")) return node.classList.contains(sel.slice(1));
      return node.localName === sel;
    };
    const walk = (node) => {
      for (const child of node.childNodes ?? []) {
        if (parts.some((sel) => matchesOne(child, sel))) out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
}

const textOf = (node) =>
  node.data !== undefined ? node.data : (node.childNodes ?? []).map(textOf).join("");

const doc = {
  activeElement: null,
  visibilityState: "visible",
  baseURI: "http://localhost/view/",
  cookie: "",
  body: { append() {} },
  head: { append() {} },
  documentElement: { getAttribute: () => null },
  addEventListener() {},
  createElement: (tag) => new TestEl(tag),
  createDocumentFragment: () => new FakeNode("#fragment"),
  importNode: (node) => {
    const clone = new TestEl(node.localName || "svg");
    for (const [k, v] of node.attributes ?? []) clone.setAttribute(k, v);
    Object.assign(clone.dataset, node.dataset ?? {});
    return clone;
  },
};

globalThis.document = doc;
globalThis.window = {
  location: { pathname: "/issue/42", search: "", hash: "" },
  history: { state: null, pushState() {}, replaceState() {} },
  addEventListener() {},
  removeEventListener() {},
  setTimeout: () => 0,
  clearTimeout() {},
  matchMedia: () => ({ matches: false }),
  navigator: { onLine: true },
};
globalThis.HTMLElement = TestEl;
globalThis.Element = TestEl;
globalThis.MouseEvent = class {};
globalThis.DOMParser = class {
  parseFromString(markup) {
    const svg = new TestEl("svg");
    if (markup.includes("M22 17a2 2 0 0 1-2 2H6.828")) {
      svg.setAttribute("data-glyph", "message-square");
    }
    return { body: { firstElementChild: svg } };
  }
};
globalThis.IntersectionObserver = class {
  observe() {}
  disconnect() {}
};

const sdkSandbox = createSdkSandbox({ document: doc });
const storedObjects = new Map();
const mb = {
  ...sdkSandbox.metabrowser,
  formatInteger: (n) => n.toLocaleString("en-US"),
  formatTimestamp: (s) => new Date(s * 1000).toISOString(),
  shortCommit: (oid) => String(oid).slice(0, 7),
  titleNodes: (t) => [t],
  ageLabel: (_epoch, opts = {}) => {
    const s = doc.createElement("span");
    s.className = opts.className || "age";
    if (opts.tip) s.setAttribute("data-tip-text", opts.tip);
    s.textContent = "2h ago";
    return s;
  },
  retellAge: () => "2h ago",
  actorIdentity: (name) => {
    const s = doc.createElement("span");
    s.className = "actor-identity";
    s.textContent = name;
    return s;
  },
  mergeRefs: () => doc.createElement("span"),
  decorateExternalLink: (a) => a,
  ownDelegate: (el) => el,
  ensureAsset: () => Promise.resolve(),
  loadRepositoryLinks: () => Promise.resolve(null),
  loadKpressAssets: () => Promise.resolve(),
  sourceKind: () => "filesystem",
  navigation: { href: () => "/view/", open: () => Promise.resolve(), openRoute: () => true },
  perf: { measure: (_n, fn) => fn(), measureAsync: (_n, fn) => fn(), span: () => ({ end() {} }) },
  errors: { withRequestDeadline: (fn) => fn(new AbortController().signal), waitForSignal: () => Promise.resolve() },
  whenIdle: (cb) => { cb(); return () => {}; },
  objects: {
    get: (ref) => storedObjects.get(`${ref.type}:${ref.id}`) ?? null,
    registerHealthProvider: () => () => {},
  },
  pulseGlyph: () => "<svg></svg>",
  icons: { copy: "<svg></svg>" },
  createLoadingProgress: () => doc.createElement("span"),
};
globalThis.window.metabrowser = mb;

const makeFrame = () => {
  const element = doc.createElement("div");
  const slots = {
    lead: doc.createElement("span"),
    title: doc.createElement("span"),
    meta: doc.createElement("span"),
    trail: doc.createElement("span"),
  };
  element.append(slots.lead, slots.title, slots.meta, slots.trail);
  return { element, slots };
};

const settle = async () => {
  for (let i = 0; i < 15; i += 1) await new Promise((r) => setImmediate(r));
};

(async () => {
  const githubDir = path.join(process.cwd(), "src/metabrowser/builtin_plugins/github");
  const issuesPageMod = await import(pathToFileURL(path.join(githubDir, "issues-page.js")).href);
  const pullsPageMod = await import(pathToFileURL(path.join(githubDir, "pulls-page.js")).href);
  const issuePageMod = await import(pathToFileURL(path.join(githubDir, "issue-page.js")).href);
  const pullPageMod = await import(pathToFileURL(path.join(githubDir, "pull-page.js")).href);

  // --- 1. Overview wide rows (`issues-page.js` & `pulls-page.js`) ---
  const issueFrame = makeFrame();
  const issueDesc5 = issuesPageMod.describeIssueWideRow({
    number: 10,
    title: "Wide issue",
    state: "open",
    labels: [],
    comments_count: 5,
    actor: { name: "Ada Lovelace", login: "ada" },
    created_at: "2026-12-28T00:00:00Z",
  });
  const issuePainted = issuesPageMod.paintIssueWideRow(issueFrame, issueDesc5, mb);
  const issueAgeHost = issueFrame.slots.meta.querySelector(".github-pull-wide-age");
  const issueAgeSpan = issueAgeHost?.querySelector(".age");
  const issueOverviewVisible = {
    hidden: issueFrame.slots.meta.querySelector(".github-comment-count").hidden,
    text: textOf(issueFrame.slots.meta.querySelector(".github-comment-count")),
    svg: issueFrame.slots.meta.querySelector(".github-comment-count").querySelector("svg")?.getAttribute("data-glyph") === "message-square",
    numberInTrail: issueFrame.slots.trail.querySelector(".github-issue-wide-number")?.textContent ?? null,
    numberInTitle: issueFrame.slots.title.querySelector(".github-issue-wide-number") !== null,
    hasAgeVerb: issueFrame.slots.meta.querySelector(".github-age-verb") !== null,
    ageText: textOf(issueAgeHost),
    openAgeTip: issueAgeSpan?.getAttribute("data-tip-text") ?? null,
  };
  const closedIssueDesc = issuesPageMod.describeIssueWideRow({
    number: 11,
    title: "Closed wide issue",
    state: "closed",
    labels: [],
    comments_count: 0,
    actor: { name: "Ada Lovelace", login: "ada" },
    created_at: "2026-12-28T00:00:00Z",
    closed_at: "2026-12-29T00:00:00Z",
  });
  issuePainted.update(closedIssueDesc);
  const issueOverviewZeroHidden = issueFrame.slots.meta.querySelector(".github-comment-count").hidden;
  const issueOverviewClosedAge = {
    hasAgeVerb: issueFrame.slots.meta.querySelector(".github-age-verb") !== null,
    ageText: textOf(issueAgeHost),
    closedAgeTip: issueAgeHost?.querySelector(".age")?.getAttribute("data-tip-text") ?? null,
  };
  issuePainted.dispose();

  const pullFrame = makeFrame();
  const pullDesc3 = pullsPageMod.describePullWideRow({
    number: 20,
    title: "Wide PR",
    state: "open",
    labels: [],
    comments_count: 3,
    review_decision: "APPROVED",
    actor: { name: "Ada Lovelace", login: "ada" },
    base: { ref: "main" },
    head: { ref: "feat/x", sha: "a".repeat(40) },
    updated_at: "2026-12-29T00:00:00Z",
  });
  const pullPainted = pullsPageMod.paintPullWideRow(pullFrame, pullDesc3, mb);
  const pullOverviewVisible = {
    hidden: pullFrame.slots.meta.querySelector(".github-comment-count").hidden,
    text: textOf(pullFrame.slots.meta.querySelector(".github-comment-count")),
    svg: pullFrame.slots.meta.querySelector(".github-comment-count").querySelector("svg")?.getAttribute("data-glyph") === "message-square",
    reviewPill: textOf(pullFrame.slots.meta.querySelector(".github-review-decision-pill")),
    numberInTrail: pullFrame.slots.trail.querySelector(".github-pull-wide-number")?.textContent ?? null,
    numberInTitle: pullFrame.slots.title.querySelector(".github-pull-wide-number") !== null,
  };
  pullPainted.update({ ...pullDesc3, commentsCount: 0 });
  const pullOverviewZeroHidden = pullFrame.slots.meta.querySelector(".github-comment-count").hidden;
  pullPainted.dispose();

  // --- 2. `/issue/<N>` detail header (`issue-page.js`) ---
  const mountIssueWithCount = async (count) => {
    const comments = Array.from({ length: count }, (_, idx) => ({
      id: 500 + idx,
      timeline_id: String(500 + idx),
      author: "grace",
      body: `Comment ${idx + 1}`,
      body_truncated: false,
      created_at: "2026-12-29T01:00:00Z",
    }));
    const envelope = {
      state: "current",
      reason: null,
      source: "https://github.com/octo/demo",
      number: 42,
      has_issues_enabled: true,
      fetched_at: "2026-12-29T10:00:00Z",
      verified_at: "2026-12-29T10:00:00Z",
      verified_by: "fetch",
      record_revision: "a".repeat(64),
      fresh_for_s: 30,
      refreshing: false,
      last_refresh: null,
      record: {
        issue: {
          number: 42,
          title: "Consistent issue header",
          body: "Description",
          body_truncated: false,
          state: "open",
          author: "ada",
          comments_count: count,
          labels: [],
          assignees: [],
          created_at: "2026-12-28T10:00:00Z",
          updated_at: "2026-12-29T10:00:00Z",
          html_url: "https://github.com/octo/demo/issues/42",
        },
        comments,
        truncated: {},
      },
    };
    globalThis.fetch = async (route) => {
      if (String(route).startsWith("/api/plugin/github/issue?")) {
        return { status: 200, headers: { get: () => null }, json: async () => envelope };
      }
      return { status: 200, headers: { get: () => null }, json: async () => ({ state: "unavailable" }) };
    };
    const host = doc.createElement("div");
    const handle = issuePageMod.mountIssuePage(host, { number: 42 }, mb);
    await handle.ready;
    await settle();
    const metaRow = host.querySelector(".github-pull-meta");
    const commentsRow = host.querySelector(".github-pull-comments");
    const headerTally = commentsRow.querySelector(".github-comment-count");
    const stateRowText = textOf(host.querySelector(".github-pull-meta-details"));
    const metaHasCommentTally = metaRow.querySelector(".github-comment-count") !== null;
    const hasStickyHeadroom =
      host.querySelector(".github-sticky-slot") !== null ||
      host.querySelector(".github-sticky-header") !== null;
    const prevented = headerTally.dispatchClick();
    const targetCard = count > 0
      ? host.querySelector('[id^="issuecomment-"]')
      : host.querySelector(".github-pull-body").childNodes[0];
    const scrolled = targetCard?.scrollCalls?.length ?? 0;
    handle.dispose();
    return {
      headerText: textOf(headerTally),
      headerSvg: headerTally.querySelector("svg")?.getAttribute("data-glyph") === "message-square",
      headerHref: headerTally.getAttribute("href"),
      stateRowHasPlainCommentText: /comment/i.test(stateRowText),
      metaHasCommentTally,
      hasStickyHeadroom,
      clickedPrevented: prevented,
      scrolled,
    };
  };

  const issue0 = await mountIssueWithCount(0);
  const issue1 = await mountIssueWithCount(1);
  const issue5 = await mountIssueWithCount(5);

  // --- 3. `/pull/<N>` detail header, breakdown tooltip, tab switch, core preview & sticky bar ---
  window.location.pathname = "/pull/77/files";
  const makePullEnvelope = ({ issueComments, reviewComments, reviews, coreOnly = false }) => ({
    state: coreOnly ? "absent" : "current",
    reason: coreOnly ? "not_cached" : null,
    source: "https://github.com/octo/demo",
    number: 77,
    fetched_at: coreOnly ? null : "2026-12-29T10:00:00Z",
    verified_at: coreOnly ? null : "2026-12-29T10:00:00Z",
    verified_by: coreOnly ? null : "fetch",
    record_revision: coreOnly ? null : "b".repeat(64),
    fresh_for_s: 30,
    refreshing: false,
    last_refresh: null,
    pin: "a".repeat(40),
    core_preview: coreOnly
      ? {
          source: "https://github.com/octo/demo",
          number: 77,
          reader: "gh:ada",
          observed_at: "2026-12-29T09:59:00Z",
          revision: "c".repeat(64),
          comparison_state: "no_store",
          pull: {
            number: 77,
            title: "Unified PR presentation",
            body: "Body",
            body_truncated: false,
            state: "open",
            draft: false,
            merged: false,
            author: "ada",
            base: { ref: "main", sha: "0".repeat(40), repository: "octo/demo" },
            head: { ref: "feat/p0b", sha: "a".repeat(40), repository: "octo/demo" },
            labels: [],
            created_at: "2026-12-28T10:00:00Z",
            updated_at: "2026-12-29T10:00:00Z",
            html_url: "https://github.com/octo/demo/pull/77",
          },
        }
      : null,
    record: coreOnly
      ? null
      : {
          fetched_at: "2026-12-29T10:00:00Z",
          pull: {
            number: 77,
            title: "Unified PR presentation",
            body: "Body",
            body_truncated: false,
            state: "open",
            draft: false,
            merged: false,
            author: "ada",
            base: { ref: "main", sha: "0".repeat(40), repository: "octo/demo" },
            head: { ref: "feat/p0b", sha: "a".repeat(40), repository: "octo/demo" },
            labels: [],
            created_at: "2026-12-28T10:00:00Z",
            updated_at: "2026-12-29T10:00:00Z",
            html_url: "https://github.com/octo/demo/pull/77",
          },
          issue_comments: issueComments,
          review_comments: reviewComments,
          reviews,
          comparison: null,
          truncated: {},
          unavailable: {},
        },
  });

  const mountPullCase = async (cfg, initialTab = "") => {
    const envelope = makePullEnvelope(cfg);
    globalThis.fetch = async (route) => {
      if (String(route).startsWith("/api/plugin/github/pull?")) {
        return { status: 200, headers: { get: () => null }, json: async () => envelope };
      }
      return { status: 200, headers: { get: () => null }, json: async () => ({ state: "absent", stacks: [] }) };
    };
    const pane = doc.createElement("div");
    pane.id = "preview-pane";
    pane.scrollTop = 240;
    pane.scrollHeight = 1200;
    pane.clientHeight = 600;
    const host = doc.createElement("div");
    host.closest = (sel) => (sel === "#preview-pane" ? pane : null);
    pane.append(host);
    const openedRoutes = [];
    let handle = null;
    handle = pullPageMod.mountPullPage(
      host,
      {
        number: 77,
        tab: initialTab,
        open(route) {
          openedRoutes.push(route);
          window.location.pathname = `/pull/${route.number}${route.tab ? `/${route.tab}` : ""}`;
          handle.setTab(route.tab);
        },
      },
      mb,
    );
    await settle();
    const metaRow = host.querySelector(".github-pull-meta");
    const commentsRow = host.querySelector(".github-pull-comments");
    const headerTally = commentsRow.querySelector(".github-comment-count");
    const metaHasCommentTally = metaRow.querySelector(".github-comment-count") !== null;
    const headerChildren = host.querySelector(".github-pull-header").childNodes.map((n) => n.className);
    const linkTexts = commentsRow.childNodes.filter((n) => n instanceof FakeElement).map(textOf);
    const branchesRow = host.querySelector(".github-pull-branches");
    const browseControlText = [...branchesRow.querySelectorAll("a, button")]
      .map(textOf)
      .find((t) => t === "Browse code") ?? null;
    const hasStickyHeadroom =
      host.querySelector(".github-sticky-slot") !== null ||
      host.querySelector(".github-sticky-header") !== null;
    const convTab = host.querySelectorAll("a").find((b) => b.getAttribute("href") === "/pull/77");
    const convTabCount = convTab?.getAttribute("data-count") ?? null;

    let clickedPrevented = false;
    let scrolledAfterClick = 0;
    let paneScrollTopAfterClick = pane.scrollTop;
    if (initialTab !== "") {
      pane.scrollTop = 240;
      clickedPrevented = headerTally.dispatchClick();
      await settle();
      const firstComment =
        host.querySelector('[id^="issuecomment-"]') ??
        host.querySelector(".github-pull-body").childNodes[0];
      scrolledAfterClick = firstComment?.scrollCalls?.length ?? 0;
      paneScrollTopAfterClick = pane.scrollTop;
    }
    handle.dispose();
    return {
      headerText: textOf(headerTally),
      headerSvg: headerTally.querySelector("svg")?.getAttribute("data-glyph") === "message-square",
      headerTip: headerTally.getAttribute("data-tip-text"),
      headerAriaLabel: headerTally.getAttribute("aria-label"),
      metaHasCommentTally,
      commentsBeforeSize:
        headerChildren.findIndex((c) => c.includes("github-pull-comments")) + 1 ===
        headerChildren.findIndex((c) => c.includes("github-pull-size")),
      linkOrder: linkTexts,
      browseControlText,
      convTabCount,
      hasStickyHeadroom,
      openedRoutes,
      clickedPrevented,
      scrolledAfterClick,
      paneScrollTopAfterClick,
    };
  };

  const pull0 = await mountPullCase({ issueComments: [], reviewComments: [], reviews: [{ id: 1, state: "APPROVED", body: "" }] });
  const pull5FromChanges = await mountPullCase(
    {
      issueComments: [
        { id: 1, author: "bob", body: "c1", body_truncated: false, created_at: "2026-12-29T01:00:00Z" },
        { id: 2, author: "bob", body: "c2", body_truncated: false, created_at: "2026-12-29T02:00:00Z" },
      ],
      reviewComments: [
        { id: 11, path: "a.js", line: 1, author: "carol", body: "rc1", body_truncated: false, diff_hunk: "", created_at: "2026-12-29T03:00:00Z" },
        { id: 12, path: "a.js", line: 2, author: "carol", body: "rc2", body_truncated: false, diff_hunk: "", created_at: "2026-12-29T04:00:00Z" },
      ],
      reviews: [
        { id: 21, state: "COMMENTED", author: "carol", body: "", submitted_at: "2026-12-29T03:00:00Z" },
        { id: 22, state: "CHANGES_REQUESTED", author: "carol", body: "Please adjust", submitted_at: "2026-12-29T04:00:00Z" },
      ],
    },
    "files",
  );

  // Core preview falls back to catalog `comments_count` from `mb.objects`.
  storedObjects.set("pull-request:77", { type: "pull-request", id: "77", number: 77, comments_count: 7 });
  const pullCorePreview = await mountPullCase({
    issueComments: [],
    reviewComments: [],
    reviews: [],
    coreOnly: true,
  });

  // Direct `#conversation` fragment scrolls to the first comment on load/hashchange.
  const convMod = await import(pathToFileURL(path.join(githubDir, "conversation-view.js")).href);
  const fragRoot = doc.createElement("div");
  const fragComment = doc.createElement("div");
  fragComment.setAttribute("id", "issuecomment-99");
  fragRoot.append(fragComment);
  window.location.hash = "#conversation";
  const conversationHashMatched = convMod.scrollToCommentFragment(fragRoot, mb);
  const conversationHashScrolled = fragComment.scrollCalls.length;
  window.location.hash = "";

  console.log(JSON.stringify({
    issueOverviewVisible,
    issueOverviewZeroHidden,
    issueOverviewClosedAge,
    pullOverviewVisible,
    pullOverviewZeroHidden,
    issue0,
    issue1,
    issue5,
    pull0,
    pull5FromChanges,
    pullCorePreview,
    conversationHashMatched,
    conversationHashScrolled,
  }));
})();
"""
    )

    assert out["issueOverviewVisible"] == {
        "hidden": False,
        "text": "5",
        "svg": True,
        "numberInTrail": "#10",
        "numberInTitle": False,
        "hasAgeVerb": False,
        "ageText": "2h ago",
        "openAgeTip": "Opened 2026-12-28T00:00:00.000Z",
    }
    assert out["issueOverviewZeroHidden"] is True
    assert out["issueOverviewClosedAge"] == {
        "hasAgeVerb": False,
        "ageText": "2h ago",
        "closedAgeTip": "Closed 2026-12-29T00:00:00.000Z",
    }
    assert out["pullOverviewVisible"] == {
        "hidden": False,
        "text": "3",
        "svg": True,
        "reviewPill": "Approved",
        "numberInTrail": "#20",
        "numberInTitle": False,
    }
    assert out["pullOverviewZeroHidden"] is True

    assert out["issue0"]["headerText"] == "0 comments"
    assert out["issue0"]["headerSvg"] is True
    assert out["issue0"]["stateRowHasPlainCommentText"] is False
    assert out["issue0"]["metaHasCommentTally"] is False
    assert out["issue0"]["hasStickyHeadroom"] is False

    assert out["issue1"]["headerText"] == "1 comment"
    assert out["issue1"]["headerSvg"] is True
    assert out["issue1"]["hasStickyHeadroom"] is False

    assert out["issue5"]["headerText"] == "5 comments"
    assert out["issue5"]["headerSvg"] is True
    assert out["issue5"]["stateRowHasPlainCommentText"] is False
    assert out["issue5"]["metaHasCommentTally"] is False
    assert out["issue5"]["hasStickyHeadroom"] is False
    assert out["issue5"]["clickedPrevented"] is True
    assert out["issue5"]["scrolled"] == 1

    # PR with 0 discussion comments and 1 empty APPROVED review -> still 0 comments (never raw len(reviews))!
    assert out["pull0"]["headerText"] == "0 comments"
    assert out["pull0"]["metaHasCommentTally"] is False
    assert out["pull0"]["commentsBeforeSize"] is True
    assert out["pull0"]["convTabCount"] is None
    assert out["pull0"]["headerSvg"] is True
    assert out["pull0"]["hasStickyHeadroom"] is False
    assert out["pull0"]["linkOrder"] == ["0 comments"]
    assert out["pull0"]["browseControlText"] == "Browse code"

    # PR with 2 issue comments, 2 inline review comments, 1 empty review, 1 summary review -> 5 comments + breakdown!
    assert out["pull5FromChanges"]["headerText"] == "5 comments"
    assert out["pull5FromChanges"]["convTabCount"] == "5"
    assert out["pull5FromChanges"]["headerSvg"] is True
    assert (
        out["pull5FromChanges"]["headerTip"]
        == "5 comments (2 conversation, 2 inline review, 1 review summary)"
    )
    assert (
        out["pull5FromChanges"]["headerAriaLabel"]
        == "5 comments (2 conversation, 2 inline review, 1 review summary)"
    )
    assert out["pull5FromChanges"]["linkOrder"] == ["5 comments"]
    assert out["pull5FromChanges"]["browseControlText"] == "Browse code"
    assert out["pull5FromChanges"]["hasStickyHeadroom"] is False
    assert out["pull5FromChanges"]["clickedPrevented"] is True
    assert out["pull5FromChanges"]["openedRoutes"] == [{"number": 77, "tab": ""}]
    assert out["pull5FromChanges"]["scrolledAfterClick"] == 1
    assert out["pull5FromChanges"]["paneScrollTopAfterClick"] == 240
    assert out["conversationHashMatched"] is True
    assert out["conversationHashScrolled"] == 1

    # Core preview falls back to catalog `comments_count` (7) from `mb.objects`.
    assert out["pullCorePreview"]["headerText"] == "7 comments"
    assert out["pullCorePreview"]["hasStickyHeadroom"] is False
