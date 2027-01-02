// Browserless session: shared GitHub list chrome (`github-list-chrome.js`), Issues sidebar
// panel (`issues-panel.js`), and the `/issues` wide-row page (`issues-page.js`), exercising
// query/URL codecs, faceted filter toolbar, strict `issue` object normalization,
// `describeIssueWideRow`, `paintIssueWideRow`, deferred hidden panel start, disabled-issues
// callback, pagination, and disposal over the real SDK and `static/object-list.js`.
//
// `node tests/dom/github-issues-page-session.js` prints the record;
// `tests/test_github_issues_page_session.py` holds it to its invariants.
//
// `github-issues-unanswered-session.js` opens the same page on a recorded clock.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { FakeElement } = require("./pulls-test-dom.js");
const { clockDeadlines } = require("./request-deadlines.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...args) => {
  if (!String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    emitWarning.call(process, warning, ...args);
  }
};

const repoRoot = path.resolve(__dirname, "../..");
const githubDir = path.join(repoRoot, "src/metabrowser/builtin_plugins/github");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

const VALID_AVATAR = "https://avatars.githubusercontent.com/u/1?s=40";
const turn = () => new Promise((resolve) => setImmediate(resolve));
async function settle(turns = 14) {
  for (let i = 0; i < turns; i += 1) {
    await turn();
  }
}

function createDom() {
  let imgCreations = 0;
  function wrapElement(tag) {
    const el = new FakeElement(tag);
    el.ownerDocument = doc;
    el.tagName = String(tag).toUpperCase();
    el.scrollTop = 0;
    el.clientHeight = 600;
    /** @type {Map<string, Set<Function>>} */
    const multiListeners = new Map();
    el.addEventListener = (type, listener, options) => {
      let set = multiListeners.get(type);
      if (!set) {
        set = new Set();
        multiListeners.set(type, set);
      }
      set.add(listener);
      el.listeners.set(type, listener);
      const sig = options && typeof options === "object" ? options.signal : null;
      if (sig && typeof sig.addEventListener === "function") {
        sig.addEventListener("abort", () => set.delete(listener), { once: true });
      }
    };
    el.removeEventListener = (type, listener) => {
      multiListeners.get(type)?.delete(listener);
      if (el.listeners.get(type) === listener) {
        el.listeners.delete(type);
      }
    };
    el.dispatch = (type, event = {}) => {
      const ev = {
        type,
        target: el,
        defaultPrevented: false,
        preventDefault() {
          this.defaultPrevented = true;
        },
        stopPropagation() {},
        ...event,
      };
      for (const listener of [...(multiListeners.get(type) ?? [])]) {
        listener(ev);
      }
      return ev;
    };
    el.focus = () => {
      doc.activeElement = el;
      el.dispatch("focus");
    };
    el.blur = () => {
      if (doc.activeElement === el) {
        doc.activeElement = null;
      }
    };
    el.appendChild = (child) => {
      el.adopt(child);
      return child;
    };
    el.removeChild = (child) => {
      el.drop(child);
      return child;
    };
    el.closest = (selector) => {
      for (let at = el; at; at = at.parentNode) {
        if (selector.startsWith("[") && selector.endsWith("]")) {
          const attr = selector.slice(1, -1);
          if (at.getAttribute?.(attr) !== null) {
            return at;
          }
        } else if (selector.startsWith("#")) {
          if (at.id === selector.slice(1)) {
            return at;
          }
        } else if (selector.startsWith(".")) {
          if (at.classList?.contains(selector.slice(1))) {
            return at;
          }
        }
      }
      return null;
    };
    el.cloneNode = () => wrapElement(tag);
    el.querySelector = (sel) => el.querySelectorAll(sel)[0] ?? null;
    el.querySelectorAll = (sel) => {
      const out = [];
      const walk = (node) => {
        for (const child of node.childNodes ?? []) {
          if (!child || typeof child === "string") {
            continue;
          }
          if (sel.startsWith(".") && child.classList?.contains(sel.slice(1))) {
            out.push(child);
          }
          walk(child);
        }
      };
      walk(el);
      return out;
    };
    el.getBoundingClientRect = () => ({ top: 0, bottom: 52, height: 52, width: 600 });
    return el;
  }
  const doc = {
    activeElement: null,
    defaultView: null,
    visibilityState: "visible",
    addEventListener() {},
    removeEventListener() {},
    importNode(node) {
      return node.cloneNode ? node.cloneNode(true) : wrapElement("svg");
    },
    createElement(tag) {
      if (String(tag).toLowerCase() === "img") {
        imgCreations += 1;
      }
      return wrapElement(tag);
    },
    createElementNS(_ns, tag) {
      return wrapElement(tag);
    },
    createDocumentFragment() {
      return wrapElement("#fragment");
    },
    createTextNode(text) {
      return String(text);
    },
    get imgCreations() {
      return imgCreations;
    },
  };
  doc.body = doc.createElement("body");
  return doc;
}

function makeIssueObject(number, overrides = {}) {
  return {
    type: "issue",
    id: String(number),
    href: `/issue/${number}`,
    title: `fix: handle issue ${number}`,
    updated_at: "2026-12-19T12:00:00Z",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    actor: {
      name: "ada",
      login: "ada",
      avatar_url: VALID_AVATAR,
      is_bot: false,
      contributor_id: "gh:ada",
    },
    number,
    state: "open",
    state_reason: null,
    labels: [
      { name: "bug", color: "d73a4a", description: "Something broken" },
      { name: "ui", color: "0e8a16", description: "Interface work" },
    ],
    assignees: [{ name: "grace", login: "grace", avatar_url: VALID_AVATAR }],
    milestone: { title: "v1.0" },
    issue_type: { name: "Bug", color: "red", description: "Defect report" },
    sub_issues: { total: 5, completed: 2, percent_completed: 40 },
    comments_count: 3,
    reactions_count: 4,
    ...overrides,
  };
}

function makeIssuesEnvelope(state, rows, overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    has_issues_enabled: true,
    list: state,
    refreshing: false,
    last_refresh: { outcome: "succeeded", message: null, at: "2026-12-19T12:00:00Z" },
    total: rows.length,
    matched: rows.length,
    repository_total: 4,
    filter_totals: { open: 2, closed: 2, all: 4 },
    facets: {
      authors: ["ada", "grace"],
      labels: [
        { name: "bug", color: "d73a4a", description: "Something broken" },
        { name: "ui", color: "0e8a16", description: "Interface work" },
      ],
      assignees: ["grace"],
      milestones: ["v1.0"],
      types: [{ name: "Bug", color: "red", description: "Defect report" }],
    },
    catalog_fetched: 4,
    backfill_capped: false,
    complete: true,
    generation: "1:1",
    limit: 100,
    next_after: null,
    rows,
    ...overrides,
  };
}

function collectByClass(root, className) {
  const out = [];
  const walk = (node) => {
    if (!node || typeof node === "string") {
      return;
    }
    if (node.classList?.contains(className)) {
      out.push(node);
    }
    for (const child of node.childNodes ?? []) {
      walk(child);
    }
  };
  walk(root);
  return out;
}

/**
 * The page both Issues views are mounted on: the DOM, the real SDK, and the two modules,
 * with `serve` naming what answers its requests. On *clock* (`createClock` in
 * github-refresh-recorded-server.js), the page's time, its timers, and the deadline of each
 * request are that clock's; without it the time stands still.
 */
async function openPage(clock = null) {
  const doc = createDom();
  const listMod = await import(pathToFileURL(path.join(staticDir, "object-list.js")).href);

  const pushedHrefs = [];
  const openedRoutes = [];
  const windowListeners = new Map();
  const fakeNowMs = Date.parse("2026-12-19T12:05:00Z");
  const deadlines = clock === null ? null : clockDeadlines(clock);
  Date.now = clock === null ? () => fakeNowMs : clock.now;

  const locationObj = {
    origin: "http://localhost",
    pathname: "/issues",
    search: "",
    href: "http://localhost/issues",
    assign() {},
  };
  const historyObj = {
    state: null,
    pushState(_state, _title, url) {
      pushedHrefs.push(String(url));
      const parsed = new URL(String(url), "http://localhost");
      locationObj.pathname = parsed.pathname;
      locationObj.search = parsed.search;
      locationObj.href = parsed.href;
    },
    replaceState(_state, _title, url) {
      const parsed = new URL(String(url), "http://localhost");
      locationObj.pathname = parsed.pathname;
      locationObj.search = parsed.search;
      locationObj.href = parsed.href;
    },
  };

  const sandbox = createSdkSandbox({
    AbortSignal: deadlines?.signals ?? AbortSignal,
    ...(clock === null ? {} : { setTimeout: clock.setTimeout, clearTimeout: clock.clearTimeout }),
    performance,
    document: doc,
    location: locationObj,
    history: historyObj,
    addEventListener(type, fn, opts) {
      let set = windowListeners.get(type);
      if (!set) {
        set = new Set();
        windowListeners.set(type, set);
      }
      set.add(fn);
      const sig = opts && typeof opts === "object" ? opts.signal : null;
      if (sig && typeof sig.addEventListener === "function") {
        sig.addEventListener("abort", () => set.delete(fn), { once: true });
      }
    },
    removeEventListener(type, fn) {
      windowListeners.get(type)?.delete(fn);
    },
    requestAnimationFrame(fn) {
      return setImmediate(fn);
    },
    cancelAnimationFrame(id) {
      clearImmediate(id);
    },
    METABROWSER_REPOSITORY_CONTEXT: { host: "github.com", owner: "octo", name: "demo" },
  });
  vm.runInContext(fs.readFileSync(path.join(staticDir, "view-header.js"), "utf8"), sandbox, {
    filename: path.join(staticDir, "view-header.js"),
  });

  global.document = doc;
  global.window = sandbox;
  global.HTMLElement = FakeElement;
  global.Element = FakeElement;
  sandbox.HTMLElement = FakeElement;
  sandbox.Element = FakeElement;
  global.DOMParser = class {
    parseFromString() {
      return {
        body: { firstElementChild: doc.createElement("svg") },
        documentElement: doc.createElement("svg"),
      };
    }
  };
  sandbox.DOMParser = global.DOMParser;
  sandbox.document = doc;
  sandbox.MetabrowserMainTabs = {
    openRoute(href) {
      openedRoutes.push(href);
      return true;
    },
  };
  sandbox.metabrowser.ensureModule = async (name) => {
    if (name === "object-list") {
      return listMod;
    }
    throw new Error(`unexpected module ${name}`);
  };
  sandbox.metabrowser.ensureAsset = async () => {};
  sandbox.metabrowser.mountCounterpart = async (slot, page) => {
    const link = doc.createElement("a");
    link.className = "counterpart";
    link.setAttribute("data-page", page);
    link.textContent = "View on GitHub";
    slot.replaceChildren(link);
    return link;
  };
  // Minimal deterministic filterControls stub exercising real toolbar bindings.
  let boundHandlers = null;
  sandbox.metabrowser.filterControls = {
    groupHtml(spec) {
      return `<span data-group="${spec.key}" data-val="${spec.value}"></span>`;
    },
    menuGroupHtml(spec) {
      return `<span data-menu="${spec.key}" data-open="${spec.open === true}"></span>`;
    },
    clearHtml(spec) {
      return `<button data-clear>${spec?.label ?? "Clear"}</button>`;
    },
    keepFocus() {
      return () => {};
    },
    bind(_root, handlers) {
      boundHandlers = handlers;
      return () => {
        if (boundHandlers === handlers) {
          boundHandlers = null;
        }
      };
    },
  };

  let fetchHandler = async () => ({
    ok: true,
    status: 200,
    headers: { get: () => null },
    json: async () => ({ rows: [] }),
  });
  global.fetch = (url, init) => fetchHandler(String(url), init);
  sandbox.fetch = global.fetch;

  const chromeMod = await import(pathToFileURL(path.join(githubDir, "github-list-chrome.js")).href);
  const pageMod = await import(pathToFileURL(path.join(githubDir, "issues-page.js")).href);
  const panelMod = await import(pathToFileURL(path.join(githubDir, "issues-panel.js")).href);

  return {
    doc,
    sandbox,
    deadlines,
    chromeMod,
    pageMod,
    panelMod,
    pushedHrefs,
    openedRoutes,
    windowListeners,
    filterHandlers: () => boundHandlers,
    serve(handler) {
      fetchHandler = handler;
    },
  };
}

async function main() {
  const RealDateNow = Date.now;
  const page = await openPage();
  const { doc, sandbox, chromeMod, pageMod, panelMod } = page;
  const { pushedHrefs, openedRoutes, windowListeners } = page;
  const steps = [];

  // 1. Shared list query codec, label overflow partitioning, and truthful empty states.
  {
    const parsedIssue = chromeMod.parseListQueryFromSearch(
      "issue",
      "?state=closed&substate=not_planned&q=crash&author=ada&label=bug&label=BUG&label=ui&assignee=none&milestone=v1.0&type=Bug&sort=comments&order=asc&density=compact",
    );
    const parsedPull = chromeMod.parseListQueryFromSearch(
      "pull",
      "?state=open&substate=draft&q=auth&review=approved&sort=updated&order=desc",
    );
    const pullParams = chromeMod.formatListQueryParams("pull", parsedPull, { limit: 100 });
    const issueHref = chromeMod.formatListPageHref("issue", parsedIssue);
    const partitioned = chromeMod.partitionRowLabels([
      { name: "bug" },
      { name: "ui" },
      { name: "perf" },
      { name: "docs" },
      { name: "p1" },
    ]);
    steps.push({
      step: "shared list query codec, label partition, and empty states",
      parsedIssue,
      issueHref,
      pullQueryIncludesWindowMode: pullParams.get("mode") === "window",
      pullReview: pullParams.get("review"),
      partitionedVisible: partitioned.visible.map((l) => l.name),
      partitionedOverflowCount: partitioned.overflowCount,
      partitionedOverflowTip: partitioned.overflowTip,
      emptyDisabled: chromeMod.describeListEmptyState("issue", {
        state: "open",
        hasIssuesEnabled: false,
      }),
      emptyFiltered: chromeMod.describeListEmptyState("issue", {
        state: "open",
        hasFilters: true,
      }),
      emptyNotCached: chromeMod.describeListEmptyState("issue", {
        state: "open",
        reason: "not_cached",
      }),
    });
  }

  // 2. Strict `normalizeIssueObject` and pure `describeIssueWideRow` projections.
  {
    const valid = pageMod.normalizeIssueObject(makeIssueObject(10));
    const rejected = [];
    for (const [label, bad] of [
      ["non-integer number", { ...makeIssueObject(1), number: "1" }],
      ["invalid state", { ...makeIssueObject(1), state: "merged" }],
      ["non-array labels", { ...makeIssueObject(1), labels: "bug" }],
    ]) {
      try {
        pageMod.normalizeIssueObject(bad);
      } catch (error) {
        rejected.push({ label, error: error.name });
      }
    }
    const openRow = pageMod.describeIssueWideRow(makeIssueObject(10), { density: "default" });
    const completedRow = pageMod.describeIssueWideRow(
      makeIssueObject(11, {
        state: "closed",
        state_reason: "completed",
        closed_at: "2026-12-19T11:00:00Z",
        actor: {
          name: "dependabot[bot]",
          login: "dependabot[bot]",
          avatar_url: "https://evil.example/a.png",
          is_bot: true,
          contributor_id: "gh:dependabot[bot]",
        },
      }),
      { density: "compact" },
    );
    const notPlannedRow = pageMod.describeIssueWideRow(
      makeIssueObject(12, { state: "closed", state_reason: "not_planned" }),
      { density: "default" },
    );
    steps.push({
      step: "issue normalizer and pure describeIssueWideRow",
      acceptedNumber: valid.number,
      rejected,
      openState: openRow.state,
      openAgeVerb: openRow.ageVerb,
      openIssueType: openRow.issueType?.name ?? null,
      openMilestone: openRow.milestone,
      openSubIssues: openRow.subIssues,
      completedState: completedRow.state,
      completedAgeVerb: completedRow.ageVerb,
      completedBot: completedRow.author.isBot,
      completedEvilAvatarBlocked: completedRow.author.avatarUrl === null,
      notPlannedState: notPlannedRow.state,
    });
  }

  // 3. Full `/issues` wide-row page mount, toolbar filtering, advisory, Load more, and disposal.
  {
    const seenUrls = [];
    const openRows = [
      makeIssueObject(10, {
        labels: [
          { name: "bug", color: "d73a4a", description: null },
          { name: "ui", color: "0e8a16", description: null },
          { name: "perf", color: "1d76db", description: null },
          { name: "docs", color: "5319e7", description: null },
        ],
      }),
      makeIssueObject(9, { comments_count: 0, assignees: [] }),
    ];
    const closedRowsPage1 = [makeIssueObject(8, { state: "closed", state_reason: "completed" })];
    const closedRowsPage2 = [makeIssueObject(7, { state: "closed", state_reason: "not_planned" })];
    page.serve(async (url) => {
      seenUrls.push(url);
      const parsed = new URL(url, "http://localhost");
      const state = parsed.searchParams.get("state") ?? "open";
      const author = parsed.searchParams.get("author");
      const after = parsed.searchParams.get("after");
      if (state === "closed" && after === "8") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-c2"' },
          json: async () =>
            makeIssuesEnvelope("closed", closedRowsPage2, {
              backfill_capped: true,
              catalog_fetched: 2000,
              next_after: null,
            }),
        };
      }
      if (state === "closed") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-c1"' },
          json: async () =>
            makeIssuesEnvelope("closed", closedRowsPage1, {
              backfill_capped: true,
              catalog_fetched: 2000,
              next_after: "8",
            }),
        };
      }
      if (author === "ada") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-a"' },
          json: async () => makeIssuesEnvelope("open", [openRows[0]], { matched: 1 }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"etag-o"' },
        json: async () => makeIssuesEnvelope("open", openRows),
      };
    });

    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const refreshRegistered = [];
    const refreshReleased = [];
    const pageMb = {
      ...sandbox.metabrowser,
      objects: {
        ...sandbox.metabrowser.objects,
        registerRefreshPart(name, fn) {
          refreshRegistered.push(name);
          const release = sandbox.metabrowser.objects.registerRefreshPart(name, fn);
          return () => {
            refreshReleased.push(name);
            release();
          };
        },
      },
      getRegisteredView(kind, name) {
        return kind === "issue" && name === "issue" ? { kind: "issue", name: "issue" } : null;
      },
    };
    const handle = pageMod.mountIssuesPage(container, {}, pageMb);
    await settle();

    const headerTitle = collectByClass(container, "view-header-title")[0]?.textContent ?? "";
    const counterpartPage = collectByClass(container, "counterpart")[0]?.dataset?.page ?? null;
    const initialRowNumbers = collectByClass(container, "github-issue-wide-number").map(
      (el) => el.textContent,
    );
    const wideLabelChips = collectByClass(container, "github-pull-label");
    assert.ok(wideLabelChips.length > 0, "expected rendered wide-row issue label chips");
    for (const chip of wideLabelChips) {
      assert.ok(
        chip.classList.contains("github-pull-label-compact"),
        "paintIssueWideRow must render compact .github-pull-label-compact chips",
      );
    }
    const overflowBadge =
      collectByClass(container, "github-label-overflow")[0]?.textContent ?? null;

    // Activate first issue row -> opens `/issue/10` via `mb.navigation.openRoute`.
    const firstRow = collectByClass(container, "mb-object-row")[0];
    firstRow?.dispatch("click", { button: 0 });

    // Pick author=ada via toolbar filter -> updates URL and narrows rows to #10.
    page.filterHandlers()?.onMenuPick?.("author", "ada");
    await settle();
    const afterAuthorNumbers = collectByClass(container, "github-issue-wide-number").map(
      (el) => el.textContent,
    );

    // Clear filters -> restores full open window.
    page.filterHandlers()?.onClear?.();
    await settle();

    // Switch to Closed tab -> shows backfill_capped advisory and Load more button.
    const closedTab = collectByClass(container, "tab-btn").find(
      (btn) =>
        btn.dataset?.issuesFilter === "closed" ||
        btn.getAttribute("data-issues-filter") === "closed",
    );
    closedTab?.dispatch("click");
    await settle();
    const advisory = collectByClass(container, "github-pulls-advisory")[0];
    const advisoryVisible = advisory ? !advisory.hidden : false;
    const sentinel = collectByClass(container, "mb-infinite-scroll-sentinel")[0];
    const loadMoreVisibleBefore =
      sentinel !== undefined && !sentinel.hidden && sentinel.dataset.state === "ready";
    container.scrollHeight = 2000;
    container.scrollTop = 1200;
    container.dispatch("scroll");
    await settle();
    const closedAfterLoadMore = collectByClass(container, "github-issue-wide-number").map(
      (el) => el.textContent,
    );
    const loadMoreHiddenAfter = sentinel ? sentinel.hidden : false;

    // Live density toggle -> updates page dataset and repaints rows without refetching.
    const fetchesBeforeDensity = seenUrls.length;
    page.filterHandlers()?.onChange?.("density", "compact");
    await settle();
    const fetchesAfterDensity = seenUrls.length;
    const pageEl = collectByClass(container, "github-pulls-page")[0];
    const compactDensityApplied =
      pageEl?.dataset?.density === "compact" &&
      collectByClass(container, "mb-object-row").every((row) =>
        row.classList?.contains("mb-object-row--compact"),
      );

    handle.dispose();
    steps.push({
      step: "/issues wide-row page mount, toolbar filtering, advisory, pagination, and disposal",
      headerTitle,
      counterpartPage,
      initialRowNumbers,
      overflowBadge,
      openedRoutes: [...openedRoutes],
      afterAuthorNumbers,
      pushedHrefs: [...pushedHrefs],
      advisoryVisible,
      loadMoreVisibleBefore,
      closedAfterLoadMore,
      loadMoreHiddenAfter,
      compactDensityApplied,
      densityRefetched: fetchesAfterDensity !== fetchesBeforeDensity,
      refreshRegistered,
      refreshReleased,
      emptyAfterDispose: container.childNodes.length === 0,
    });
  }

  // 4. Issues sidebar panel deferred hidden start, keyboard nav, and `has_issues_enabled: false`.
  {
    const prevPath = sandbox.location.pathname;
    sandbox.location.pathname = "/view/";
    let requests = 0;
    let disabledCalls = 0;
    const openedFromPanel = [];
    let staleReturned = false;
    page.serve(async (url) => {
      requests += 1;
      const parsed = new URL(url, "http://localhost");
      if (parsed.searchParams.get("after") === "20" && !staleReturned) {
        staleReturned = true;
        return {
          ok: false,
          status: 409,
          headers: { get: () => null },
          json: async () => ({ code: "catalog_stale" }),
        };
      }
      if (parsed.searchParams.get("state") === "closed") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-p2"' },
          json: async () => makeIssuesEnvelope("closed", [], { has_issues_enabled: false }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"etag-p1"' },
        json: async () =>
          makeIssuesEnvelope("open", [makeIssueObject(21), makeIssueObject(20)], {
            next_after: staleReturned ? null : "20",
          }),
      };
    });

    const panelHost = doc.createElement("div");
    const toolbarEl = doc.createElement("div");
    const metadataEl = doc.createElement("div");
    const panelMb = {
      ...sandbox.metabrowser,
      getRegisteredView(kind, name) {
        return kind === "issue" && name === "issue" ? { kind: "issue", name: "issue" } : null;
      },
    };
    const handle = panelMod.mountIssuesPanel(
      panelHost,
      {
        issuesNav: {
          filter: "open",
          current: null,
          shown: false,
          checkout: false,
          toolbar: toolbarEl,
          metadata: metadataEl,
          operationalStatus: null,
          refreshParts: null,
          scrollRoot: panelHost,
          open(route) {
            openedFromPanel.push(route.number);
          },
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged() {},
          onIssuesDisabled() {
            disabledCalls += 1;
          },
        },
      },
      panelMb,
    );
    await settle();
    const requestsBeforeOverviewSettled = requests;

    // Fire overview-primary-settled -> starts deferred read!
    for (const listener of [
      ...(windowListeners.get("metabrowser:overview-primary-settled") ?? []),
    ]) {
      listener();
    }
    await settle();
    const requestsAfterOverviewSettled = requests;
    const statusLine = collectByClass(metadataEl, "github-issues-status")[0] ?? null;
    const statusUsesNavMetadata = Boolean(statusLine?.classList?.contains("nav-metadata"));
    const statusSummaryNumbers = statusLine
      ? collectByClass(statusLine, "summary-number").map((el) => el.textContent)
      : [];
    const toolbarUsesNavRow = collectByClass(toolbarEl, "nav-toolbar-row").length === 1;
    const toolbarHasTabBar = collectByClass(toolbarEl, "tab-bar").length > 0;
    const moved = handle.move(1);
    const activated = handle.activateRow();

    // Scroll to end -> receives HTTP 409 catalog_stale -> reloads window cleanly.
    panelHost.scrollHeight = 2000;
    panelHost.scrollTop = 1200;
    panelHost.dispatch("scroll");
    await settle();
    const requestsAfterStaleReload = requests;

    // Switch filter -> receives `has_issues_enabled: false` -> triggers `onIssuesDisabled`.
    handle.setFilter("closed");
    await settle();
    handle.dispose();
    sandbox.location.pathname = prevPath;

    steps.push({
      step: "issues sidebar panel deferred start, keyboard nav, and disabled callback",
      requestsBeforeOverviewSettled,
      requestsAfterOverviewSettled,
      statusUsesNavMetadata,
      statusSummaryNumbers,
      toolbarUsesNavRow,
      toolbarHasTabBar,
      moved,
      activated,
      openedFromPanel,
      staleReturned,
      requestsAfterStaleReload,
      disabledCalls,
    });
  }

  // ── 8. Issues sidebar parity: reveal, aria-current, numbered shortcuts, home(),
  //       and sidebar-to-page state sync preserving filtered query params ────────────
  {
    const assert = require("node:assert/strict");
    const openRows = [
      makeIssueObject(201, { title: "Open alpha" }),
      makeIssueObject(202, { title: "Open beta" }),
    ];
    const closedRows = [
      makeIssueObject(301, { title: "Closed gamma", state: "closed", state_reason: "completed" }),
    ];
    const attachedShortcuts = [];
    const scrolledRows = [];
    const filterChanges = [];
    const prevFetch = globalThis.fetch;

    globalThis.fetch = async (url, init = {}) => {
      const method = init.method ?? "GET";
      const parsed = new URL(String(url), "http://localhost");
      if (parsed.pathname === "/api/plugin/github/issues-prefetch") {
        return {
          status: 202,
          headers: { get: () => null },
          async json() {
            return {};
          },
        };
      }
      if (parsed.pathname === "/api/plugin/github/issue" && method === "GET") {
        const num = Number(parsed.searchParams.get("number"));
        if (num === 301) {
          return {
            status: 200,
            headers: { get: () => null },
            async json() {
              return {
                state: "current",
                number: 301,
                record: { issue: { number: 301, state: "closed", state_reason: "completed" } },
              };
            },
          };
        }
      }
      if (parsed.pathname === "/api/plugin/github/issues" && method === "GET") {
        const state = parsed.searchParams.get("state") ?? "open";
        const rows = state === "closed" ? closedRows : openRows;
        return {
          status: 200,
          headers: { get: () => `"parity-${state}"` },
          async json() {
            return makeIssuesEnvelope(state, rows, {
              filter_totals: { open: 2, closed: 1, all: 3 },
            });
          },
        };
      }
      return {
        status: 200,
        headers: { get: () => null },
        async json() {
          return {};
        },
      };
    };

    const panelHost = doc.createElement("div");
    const toolbarEl = doc.createElement("div");
    const metadataEl = doc.createElement("div");
    const pageHost = doc.createElement("div");
    const origCreateElement = doc.createElement.bind(doc);
    doc.createElement = (tag) => {
      const node = origCreateElement(tag);
      node.scrollIntoView = (opts) => {
        if (node.dataset?.issueNumber) {
          scrolledRows.push({
            number: Number(node.dataset.issueNumber),
            block: opts?.block ?? null,
          });
        }
      };
      // Populate chip buttons when `filtersEl.innerHTML` is written by `controls.groupHtml`.
      let rawHtml = "";
      Object.defineProperty(node, "innerHTML", {
        get() {
          return rawHtml;
        },
        set(value) {
          rawHtml = String(value);
          if (node.classList?.contains("github-pulls-filters")) {
            const buttons = ["open", "closed", "all"].map((chipVal) => {
              const btn = origCreateElement("button");
              btn.dataset.chipValue = chipVal;
              btn.textContent = chipVal;
              return btn;
            });
            node.replaceChildren(...buttons);
            const origQsa = node.querySelectorAll.bind(node);
            node.querySelectorAll = (sel) => (sel === "button" ? buttons : origQsa(sel));
          }
        },
      });
      return node;
    };
    const panelMb = {
      ...sandbox.metabrowser,
      shortcuts: {
        attach(el, spec) {
          attachedShortcuts.push({
            id: spec.id,
            numbered: spec.numbered === true,
            value: el.dataset?.chipValue ?? null,
          });
          return { detach() {}, retarget() {} };
        },
      },
    };

    try {
      const panelHandle = panelMod.mountIssuesPanel(
        panelHost,
        {
          issuesNav: {
            filter: "open",
            current: null,
            shown: true,
            checkout: false,
            toolbar: toolbarEl,
            metadata: metadataEl,
            operationalStatus: null,
            refreshParts: null,
            scrollRoot: panelHost,
            open() {},
            pageFor: () => null,
            onPageChange: () => () => {},
            filterChanged(state) {
              filterChanges.push(state);
            },
            onIssuesDisabled() {},
          },
        },
        panelMb,
      );
      await settle();

      // Reveal in-filter issue #202: sets aria-current="page", updates focusedIndex, scrolls into view.
      panelHandle.setCurrent(202);
      await settle();
      const row202 = collectByClass(panelHost, "github-issues-row").find(
        (r) => r.dataset.issueNumber === "202",
      );
      const ariaCurrent202 = row202?.getAttribute("aria-current") ?? null;
      const tabIndex202 = row202?.tabIndex ?? null;
      assert.equal(ariaCurrent202, "page");
      assert.equal(tabIndex202, 0);
      assert.equal(attachedShortcuts.length, 3);

      // Re-reveal with `again: true` scrolls again.
      const scrollsBeforeAgain = scrolledRows.length;
      panelHandle.setCurrent(202, { again: true });
      await settle();
      const scrollsAfterAgain = scrolledRows.length;
      assert.ok(scrollsAfterAgain > scrollsBeforeAgain);

      // Out-of-filter issue #301 triggers offline lookup and switches sidebar filter to `closed`.
      panelHandle.setCurrent(301);
      await settle();
      const filterAfterOutOfFilter = panelHandle.currentFilter();
      const row301 = collectByClass(panelHost, "github-issues-row").find(
        (r) => r.dataset.issueNumber === "301",
      );
      const ariaCurrent301 = row301?.getAttribute("aria-current") ?? null;
      assert.equal(filterAfterOutOfFilter, "closed");
      assert.equal(ariaCurrent301, "page");

      // Home resets filter to `open`, clears current, and resets focusedIndex to 0.
      panelHandle.home();
      await settle();
      const filterAfterHome = panelHandle.currentFilter();
      const rowsAfterHome = collectByClass(panelHost, "github-issues-row");
      const firstTabIndexAfterHome = rowsAfterHome[0]?.tabIndex ?? null;
      const anySelectedAfterHome = rowsAfterHome.some(
        (r) => r.getAttribute("aria-current") === "page",
      );
      assert.equal(filterAfterHome, "open");
      assert.equal(firstTabIndexAfterHome, 0);
      assert.equal(anySelectedAfterHome, false);

      // Mount filtered `/issues?q=crash&label=bug&density=compact` and toggle sidebar state -> preserves query!
      sandbox.location.pathname = "/issues";
      sandbox.location.search = "?q=crash&label=bug&density=compact";
      sandbox.location.href = "http://localhost/issues?q=crash&label=bug&density=compact";
      const pageHandle = pageMod.mountIssuesPage(pageHost, {}, sandbox.metabrowser);
      await pageHandle.ready;
      await settle();
      const synced = pageHandle.applyStateFromSidebar("closed");
      await settle();
      const urlAfterSidebarSync = `${sandbox.location.pathname}${sandbox.location.search}`;
      const sidebarFilterAfterSync = panelHandle.currentFilter();
      assert.equal(synced, true);
      assert.equal(urlAfterSidebarSync, "/issues?state=closed&q=crash&label=bug&density=compact");
      assert.equal(sidebarFilterAfterSync, "closed");

      pageHandle.dispose();
      panelHandle.dispose();

      // Regression: `issues-page.js` registers `"github-issues-page"` (never clobbering the
      // sidebar panel's `"github-issues"` health provider when `/issues` is left), and passes
      // `checkout: true` to its page-owned controller so local checkouts stay calm on optional
      // `gh` setup outcomes.
      {
        const healthProviders = new Map();
        const healthMb = {
          ...panelMb,
          sourceKind: () => "filesystem",
          shortcuts: {
            attach: () => ({ detach() {}, retarget() {} }),
          },
          objects: {
            ...panelMb.objects,
            registerHealthProvider(partId, fn) {
              healthProviders.set(partId, fn);
              return () => {
                if (healthProviders.get(partId) === fn) {
                  healthProviders.delete(partId);
                }
              };
            },
          },
        };
        const savedFetch = globalThis.fetch;
        const missingGhEnv = {
          state: "absent",
          reason: "not_cached",
          source: "https://github.com/octo/demo",
          has_issues_enabled: true,
          refreshing: false,
          fresh_for_s: 60,
          last_refresh: { outcome: "gh_missing", at: "2026-12-20T12:00:00Z" },
          rows: [],
        };
        globalThis.fetch = async (url, init) => {
          if (String(url).includes("/api/plugin/github/status")) {
            return { ok: false, status: 500, headers: { get: () => null }, json: async () => ({}) };
          }
          return {
            ok: true,
            status: 200,
            headers: { get: () => null },
            json: async () =>
              init?.method === "POST" ? { refresh: "not_due", issues: missingGhEnv } : missingGhEnv,
          };
        };
        const sideHost = doc.createElement("div");
        const sidePanel = panelMod.mountIssuesPanel(
          sideHost,
          {
            issuesNav: {
              filter: "open",
              current: null,
              shown: true,
              checkout: true,
              toolbar: doc.createElement("div"),
              metadata: doc.createElement("div"),
              operationalStatus: null,
              refreshParts: null,
              scrollRoot: sideHost,
              open() {},
              pageFor: () => null,
              onPageChange: () => () => {},
              filterChanged() {},
              onIssuesDisabled() {},
            },
          },
          healthMb,
        );
        sandbox.location.pathname = "/issues";
        sandbox.location.search = "?q=crash";
        sandbox.location.href = "http://localhost/issues?q=crash";
        const filteredPage = pageMod.mountIssuesPage(doc.createElement("div"), {}, healthMb);
        try {
          await settle();
          assert.equal(healthProviders.has("github-issues"), true);
          assert.equal(healthProviders.has("github-issues-page"), true);
          assert.equal(healthProviders.get("github-issues")()?.level, "online");
          assert.equal(healthProviders.get("github-issues-page")()?.level, "online");
          assert.equal(healthProviders.get("github-issues-page")()?.id, "github-issues-page");
          filteredPage.dispose();
          assert.equal(
            healthProviders.has("github-issues"),
            true,
            "disposing /issues must not delete sidebar github-issues health provider",
          );
          assert.equal(healthProviders.has("github-issues-page"), false);
        } finally {
          filteredPage.dispose();
          sidePanel.dispose();
          globalThis.fetch = savedFetch;
        }
      }

      // Direct URL loads / lazy mounts with `host.current` pre-populated must still reveal,
      // focus, scroll, and switch filters on initial mount (including deferred scroll when
      // mounted while hidden and later shown via `setShown(true)`).
      {
        const directMb = {
          ...panelMb,
          shortcuts: {
            attach: () => ({ detach() {}, retarget() {} }),
          },
        };
        const directHost = doc.createElement("div");
        const directToolbar = doc.createElement("div");
        const directMeta = doc.createElement("div");
        const scrollsBeforeDirect = scrolledRows.length;
        const directInFilter = panelMod.mountIssuesPanel(
          directHost,
          {
            issuesNav: {
              filter: "open",
              current: 202,
              shown: true,
              checkout: false,
              toolbar: directToolbar,
              metadata: directMeta,
              operationalStatus: null,
              refreshParts: null,
              scrollRoot: directHost,
              open() {},
              pageFor: () => null,
              onPageChange: () => () => {},
              filterChanged() {},
              onIssuesDisabled() {},
            },
          },
          directMb,
        );
        try {
          // Simulate `issues-nav.js:189` calling `setCurrent(202, { preserveScroll: false })` right after render.
          directInFilter.setCurrent(202, { preserveScroll: false });
          await settle();
          const directRow202 = collectByClass(directHost, "github-issues-row").find(
            (r) => r.dataset.issueNumber === "202",
          );
          assert.equal(directRow202?.getAttribute("aria-current"), "page");
          assert.equal(directRow202?.tabIndex, 0);
          assert.ok(
            scrolledRows.length > scrollsBeforeDirect,
            "direct-load in-filter issue must scroll into view",
          );
        } finally {
          directInFilter.dispose();
        }

        const closedHost = doc.createElement("div");
        const closedToolbar = doc.createElement("div");
        const closedMeta = doc.createElement("div");
        const directClosed = panelMod.mountIssuesPanel(
          closedHost,
          {
            issuesNav: {
              filter: "open",
              current: 301,
              shown: false,
              checkout: false,
              toolbar: closedToolbar,
              metadata: closedMeta,
              operationalStatus: null,
              refreshParts: null,
              scrollRoot: closedHost,
              open() {},
              pageFor: () => null,
              onPageChange: () => () => {},
              filterChanged() {},
              onIssuesDisabled() {},
            },
          },
          directMb,
        );
        try {
          directClosed.setCurrent(301, { preserveScroll: false });
          await settle();
          assert.equal(directClosed.currentFilter(), "closed");
          const directRow301 = collectByClass(closedHost, "github-issues-row").find(
            (r) => r.dataset.issueNumber === "301",
          );
          assert.equal(directRow301?.getAttribute("aria-current"), "page");
          const scrollsBeforeShow = scrolledRows.length;
          directClosed.setShown(true);
          assert.ok(
            scrolledRows.length > scrollsBeforeShow,
            "setShown(true) must re-scroll row revealed while hidden",
          );
        } finally {
          directClosed.dispose();
        }

        // Regression (B6): has_issues_enabled=false transitions controller out of "pending" to "absent".
        let disabledCalled = 0;
        const disabledCtrl = panelMod.createIssuesController({
          request: async () => ({
            status: 200,
            etag: null,
            body: {
              state: "current",
              reason: "issues_disabled",
              source: "https://github.com/octo/demo",
              has_issues_enabled: false,
              refreshing: false,
              rows: [],
            },
          }),
          schedule: () => 1,
          cancel: () => {},
          now: () => Date.now(),
          isVisible: () => true,
          onIssuesDisabled: () => {
            disabledCalled += 1;
          },
        });
        disabledCtrl.start({ shown: true });
        await settle();
        assert.equal(disabledCtrl.model().hasIssuesEnabled, false);
        assert.equal(disabledCtrl.model().state, "absent");
        assert.equal(disabledCalled, 1);
        disabledCtrl.dispose();
      }

      steps.push({
        step: "issues sidebar reveal parity, numbered shortcuts, home, and filtered state sync",
        attachedShortcuts,
        ariaCurrent202,
        tabIndex202,
        scrolledOnAgain: scrollsAfterAgain > scrollsBeforeAgain,
        filterAfterOutOfFilter,
        ariaCurrent301,
        filterChanges,
        filterAfterHome,
        firstTabIndexAfterHome,
        anySelectedAfterHome,
        synced,
        urlAfterSidebarSync,
        sidebarFilterAfterSync,
      });
    } finally {
      globalThis.fetch = prevFetch;
      doc.createElement = origCreateElement;
    }
  }

  Date.now = RealDateNow;
  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

if (require.main === module) {
  main().catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
}

module.exports = { collectByClass, makeIssueObject, openPage };
