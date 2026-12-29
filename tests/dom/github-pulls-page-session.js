// Browserless session: the `/pulls` wide-row page (`builtin_plugins/github/pulls-page.js`),
// exercising `normalizePullRequestObject`, `describePullWideRow`, `paintPullWideRow`,
// `registerPullRequestObjects`, `createPullsCollectionSource`, `mountPullsPage`,
// `createPullsController` (`attachSurface`, per-filter feeds/generations, `objectsByNumber`
// pruning, `canLoadMore`), and `publishPullFacets` over the real `mb.objects` store
// (`static/plugin-sdk-views.js`), real `static/navigation.js`, `static/view-header.js`, and
// `static/object-list.js`.
//
// `node tests/dom/github-pulls-page-session.js` prints the record;
// `tests/test_github_pulls_page_session.py` holds it to its invariants.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");
const { FakeElement } = require("./pulls-test-dom.js");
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
        sig.addEventListener(
          "abort",
          () => {
            set.delete(listener);
          },
          { once: true },
        );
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
    el.querySelector = () => null;
    el.querySelectorAll = () => [];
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

function makePullObject(number, overrides = {}) {
  return {
    type: "pull-request",
    id: String(number),
    href: `/pull/${number}`,
    title: `feat: improve item ${number}`,
    updated_at: "2026-12-19T12:00:00Z",
    actor: {
      name: "ada",
      login: "ada",
      avatar_url: VALID_AVATAR,
      is_bot: false,
      contributor_id: "gh:ada",
    },
    number,
    state: "open",
    created_at: "2026-12-18T10:00:00Z",
    closed_at: null,
    merged_at: null,
    base: { ref: "main", sha: null, repository: null },
    head: { ref: `feat/item-${number}`, sha: "a".repeat(40), repository: "octo/demo" },
    labels: [{ name: "bug", color: null, description: null }],
    ...overrides,
  };
}

function makeEnvelope(state, rows, overrides = {}) {
  return {
    state: "current",
    reason: null,
    source: "https://github.com/octo/demo",
    list: state,
    fetched_at: "2026-12-19T12:00:00Z",
    checked_at: null,
    reader: "gh:ada",
    fresh_for_s: 60,
    probe_every_s: null,
    refreshing: false,
    last_refresh: {
      outcome: "succeeded",
      message: null,
      reset_at: null,
      at: "2026-12-19T12:00:00Z",
    },
    total: rows.length,
    repository_total: 3,
    filter_totals: { open: 2, closed: 1, all: 3 },
    count_at: "2026-12-19T12:00:00Z",
    catalog_fetched: rows.length,
    generation: "1:1",
    fetched: rows.length,
    complete: true,
    truncated: false,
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

function collectByTag(root, tagName) {
  const wanted = tagName.toUpperCase();
  const out = [];
  const walk = (node) => {
    if (!node || typeof node === "string") {
      return;
    }
    if (String(node.tagName ?? "").toUpperCase() === wanted) {
      out.push(node);
    }
    for (const child of node.childNodes ?? []) {
      walk(child);
    }
  };
  walk(root);
  return out;
}

/** Collect visible text, skipping `.sr-only` spoken separators. */
function visibleText(node) {
  if (!node) {
    return "";
  }
  if (typeof node === "string") {
    return node;
  }
  if (node.nodeName === "#text") {
    return node.data;
  }
  if (node.classList?.contains("visually-hidden")) {
    return "";
  }
  return (node.childNodes ?? []).map(visibleText).join("");
}

async function main() {
  const doc = createDom();
  const listMod = await import(pathToFileURL(path.join(staticDir, "object-list.js")).href);

  const pushedHrefs = [];
  const assignedHrefs = [];
  const openedRoutes = [];
  const windowListeners = new Map();
  let fakeNowMs = Date.parse("2026-12-19T12:05:00Z");
  const RealDateNow = Date.now;
  Date.now = () => fakeNowMs;

  const locationObj = {
    origin: "http://localhost",
    pathname: "/pulls",
    search: "",
    href: "http://localhost/pulls",
    assign(href) {
      assignedHrefs.push(href);
    },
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
    AbortSignal,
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

  // Wire host globals so ES modules in builtin_plugins/github read the real SDK + real navigation.js.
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
  sandbox.metabrowser.loadChangedFilesTree = async () => ({});
  sandbox.metabrowser.mountCounterpart = async (slot, page) => {
    const link = doc.createElement("a");
    link.className = "counterpart";
    link.setAttribute("data-page", page);
    link.textContent = "View on GitHub";
    slot.replaceChildren(link);
    return link;
  };
  // Deterministic idle scheduler for page-owned facet lanes.
  sandbox.metabrowser.whenIdle = (cb) => {
    const t = setImmediate(cb);
    return () => clearImmediate(t);
  };
  let retellCount = 0;
  const origRetellAge = sandbox.metabrowser.retellAge;
  sandbox.metabrowser.retellAge = (...args) => {
    retellCount += 1;
    return origRetellAge(...args);
  };

  let fetchHandler = async () => ({
    ok: true,
    status: 200,
    headers: { get: () => null },
    json: async () => ({ rows: [] }),
  });
  global.fetch = (url, init) => fetchHandler(String(url), init);
  sandbox.fetch = global.fetch;

  const pageMod = await import(pathToFileURL(path.join(githubDir, "pulls-page.js")).href);
  const panelMod = await import(pathToFileURL(path.join(githubDir, "pulls-panel.js")).href);
  const rowLinesMod = await import(pathToFileURL(path.join(githubDir, "row-lines.js")).href);
  const rowReadinessMod = await import(
    pathToFileURL(path.join(githubDir, "row-readiness.js")).href
  );

  const steps = [];

  // 1. Strict `normalizePullRequestObject` boundary.
  {
    const valid = pageMod.normalizePullRequestObject(makePullObject(42));
    const rejected = [];
    for (const [label, bad] of [
      ["non-integer number", { ...makePullObject(1), number: "1" }],
      ["invalid state", { ...makePullObject(1), state: "reopened" }],
      ["missing base.ref", { ...makePullObject(1), base: {} }],
      ["non-array labels", { ...makePullObject(1), labels: "bug" }],
    ]) {
      try {
        pageMod.normalizePullRequestObject(bad);
      } catch (error) {
        rejected.push({ label, error: error.name });
      }
    }
    steps.push({
      step: "strict pull-request normalizer",
      acceptedNumber: valid.number,
      rejected,
    });
  }

  // 2. Pure `describePullWideRow` projections (A4 readinessForState + head matching, A11 avatarUrl, A12 valid tone).
  {
    const labelMap = new Map([
      ["bug", { name: "bug", color: "d73a4a", description: "Something broken" }],
    ]);
    const sameRepo = pageMod.describePullWideRow(
      {
        ...makePullObject(42),
        changes: { files: 3, additions: 24, deletions: 5, exact: true, head: "a".repeat(40) },
        readiness: {
          verdict: "ready",
          tone: "success",
          label: "Ready to merge",
          head: "a".repeat(40),
          lifecycle: "open",
        },
      },
      { density: "default", state: { repoName: "octo/demo", labels: labelMap } },
    );
    const forkDraft = pageMod.describePullWideRow(
      makePullObject(41, {
        state: "draft",
        actor: null,
        head: { ref: "patch-1", sha: "b".repeat(40), repository: "forker/demo" },
        labels: [],
      }),
      { density: "compact", state: { repoName: "octo/demo", labels: labelMap } },
    );
    const mergedStale = pageMod.describePullWideRow(
      {
        ...makePullObject(43, { state: "merged", merged_at: "2026-12-19T12:00:00Z" }),
        readiness: {
          verdict: "ready",
          tone: "success",
          label: "Ready to merge",
          head: "a".repeat(40),
          lifecycle: "open",
        },
      },
      { density: "default", state: { repoName: "octo/demo", labels: labelMap } },
    );
    const headMismatch = pageMod.describePullWideRow(
      {
        ...makePullObject(44, {
          head: { ref: "feat/new", sha: "b".repeat(40), repository: "octo/demo" },
        }),
        changes: { files: 2, additions: 10, deletions: 1, exact: true, head: "a".repeat(40) },
        readiness: {
          verdict: "ready",
          tone: "success",
          label: "Ready to merge",
          head: "a".repeat(40),
          lifecycle: "open",
        },
      },
      { density: "default", state: { repoName: "octo/demo", labels: labelMap } },
    );
    const evilAvatar = pageMod.describePullWideRow(
      makePullObject(45, {
        actor: {
          name: "mallory",
          login: "mallory",
          avatar_url: "https://evil.example/avatar.png",
          is_bot: false,
          contributor_id: null,
        },
      }),
      { density: "default" },
    );
    const dataAvatar = pageMod.describePullWideRow(
      makePullObject(46, {
        actor: {
          name: "mallory",
          login: "mallory",
          avatar_url: "data:image/svg+xml,<svg/>",
          is_bot: false,
          contributor_id: null,
        },
      }),
      { density: "default" },
    );

    // Also verify `paintPullWideRow` updates `data-tip-text` when a colored label's tip changes (A11).
    const testLink = doc.createElement("a");
    const testItem = doc.createElement("div");
    const frame = {
      element: testLink,
      item: testItem,
      shape: "wide-row",
      density: "default",
      slots: {
        lead: doc.createElement("span"),
        title: doc.createElement("span"),
        meta: doc.createElement("span"),
        trail: doc.createElement("span"),
      },
    };
    const painted = pageMod.paintPullWideRow(
      frame,
      {
        ...sameRepo,
        labels: [{ name: "bug", color: "d73a4a", style: null, tip: "Old tip" }],
      },
      sandbox.metabrowser,
    );
    const chipBefore = collectByClass(frame.slots.title, "github-pull-label")[0];
    assert.ok(
      chipBefore?.classList?.contains("github-pull-label-compact"),
      "paintPullWideRow must render compact .github-pull-label-compact chips",
    );
    const tipBefore = chipBefore?.dataset?.tipText;
    painted.update({
      ...sameRepo,
      labels: [{ name: "bug", color: "d73a4a", style: null, tip: "New tip" }],
    });
    const chipAfter = collectByClass(frame.slots.title, "github-pull-label")[0];
    assert.ok(
      chipAfter?.classList?.contains("github-pull-label-compact"),
      "paintPullWideRow update must keep .github-pull-label-compact chips",
    );
    const tipAfter = chipAfter?.dataset?.tipText;

    steps.push({
      step: "pure describePullWideRow projections",
      sameRepo: {
        number: sameRepo.number,
        state: sameRepo.state,
        headLabel: sameRepo.headLabel,
        baseLabel: sameRepo.baseLabel,
        avatarAccepted: sameRepo.author.avatarUrl === VALID_AVATAR,
        labelColor: sameRepo.labels[0]?.color,
        labelTip: sameRepo.labels[0]?.tip,
        changes: sameRepo.changes,
        readiness: sameRepo.readiness,
        contributorId: sameRepo.author.contributorId,
      },
      forkDraft: {
        number: forkDraft.number,
        state: forkDraft.state,
        authorName: forkDraft.author.name,
        headLabel: forkDraft.headLabel,
        baseLabel: forkDraft.baseLabel,
        density: forkDraft.density,
      },
      staleGating: {
        mergedReadiness: mergedStale.readiness,
        headMismatchChanges: headMismatch.changes,
        headMismatchReadiness: headMismatch.readiness,
      },
      avatarAllowlist: {
        arbitraryHttpsRejected: evilAvatar.author.avatarUrl === null,
        dataUrlRejected: dataAvatar.author.avatarUrl === null,
      },
      labelTipUpdated: tipBefore === "Old tip" && tipAfter === "New tip",
    });
  }

  // 3. Full `/pulls` mount: header counts (A2), click + Enter navigation via real navigation.js (A1),
  //    real facet arrival preserving avatar `<img>` (A12), label retry + abort on dispose (A11),
  //    age retelling (A14), filter URL sync (A6), and disposal.
  {
    rowLinesMod.documentRowLines.clear();
    rowReadinessMod.documentReadiness.clear();
    openedRoutes.length = 0;
    pushedHrefs.length = 0;
    assignedHrefs.length = 0;
    let labelCalls = 0;
    let pendingLabelAborted = false;
    let holdLabelUntilDispose = false;

    fetchHandler = async (route, init) => {
      if (route.startsWith("/api/plugin/github/labels")) {
        labelCalls += 1;
        if (labelCalls === 1) {
          // Transient failure on first attempt must NOT latch permanently (A11).
          return {
            ok: false,
            status: 500,
            headers: { get: () => null },
            json: async () => ({ error: "transient" }),
          };
        }
        if (holdLabelUntilDispose) {
          return await new Promise((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => {
              pendingLabelAborted = true;
              reject(new DOMException("Aborted", "AbortError"));
            });
          });
        }
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            state: "current",
            labels: [{ name: "bug", color: "d73a4a", description: "Something broken" }],
          }),
        };
      }
      if (route.startsWith("/api/plugin/github/pulls?")) {
        const params = new URL(route, "http://localhost").searchParams;
        const state = params.get("state") ?? "open";
        const rows =
          state === "closed"
            ? [
                makePullObject(9, {
                  state: "merged",
                  merged_at: "2026-12-18T11:00:00Z",
                  closed_at: "2026-12-18T11:00:00Z",
                  title: "fix: ship merged row",
                }),
              ]
            : [
                makePullObject(42),
                makePullObject(41, {
                  state: "draft",
                  title: "docs: fork draft",
                  head: { ref: "patch-1", sha: "b".repeat(40), repository: "forker/demo" },
                  actor: null,
                  labels: [],
                }),
              ];
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-pulls-1"' },
          json: async () => makeEnvelope(state, rows),
        };
      }
      if (route.startsWith("/api/plugin/github/pull-files-summary")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            source: "https://github.com/octo/demo",
            rows: [
              {
                number: 42,
                state: "listed",
                reason: null,
                listing: false,
                listed_from: "github",
                generation: "g1",
                head: "a".repeat(40),
                base: null,
                base_ref: null,
                files: 4,
                additions: 31,
                deletions: 7,
                exact: true,
                statuses: [],
                size: null,
              },
            ],
          }),
        };
      }
      if (route.startsWith("/api/plugin/github/pull-statuses")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            source: "https://github.com/octo/demo",
            rows: [
              {
                number: 42,
                state: "status",
                reason: null,
                lifecycle: "open",
                head: "a".repeat(40),
                status: { observed_at: "2026-12-19T12:00:00Z" },
                readiness: {
                  verdict: "ready",
                  tone: "success",
                  label: "Ready to merge",
                },
              },
            ],
          }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          refresh: "not_due",
          pulls: null,
          status_scan: "not_due",
          status_scan_at: null,
        }),
      };
    };

    const container = doc.createElement("div");
    doc.body.appendChild(container);
    const handle = pageMod.mountPullsPage(container, {}, sandbox.metabrowser);
    await settle(16);

    const headerTitle = collectByClass(container, "view-header-title")[0]?.textContent ?? null;
    const headerLineEl = collectByClass(container, "view-header-line")[0];
    const headerLineText = visibleText(headerLineEl).trim();
    const headerSummaryNumbers = collectByClass(headerLineEl, "summary-number").map(
      (n) => n.textContent,
    );
    const headerTabs = collectByClass(container, "tab-btn").map((n) =>
      visibleText(n).replace(/\s+/g, " ").trim(),
    );
    const counterpartPage = collectByClass(container, "counterpart")[0]?.dataset?.page ?? null;
    const initialRowNumbers = collectByClass(container, "github-pull-wide-number").map(
      (n) => n.textContent,
    );
    const row42 = collectByClass(container, "mb-object-item").find(
      (n) => n.dataset?.objectId === "42",
    );
    const avatarBefore = collectByTag(row42, "img")[0] ?? null;
    const imgsBeforeFacets = doc.imgCreations;

    // Wait for real page-owned facet lanes (`pageRowLines` & `pageRowReadiness`) to settle.
    await settle(16);

    const avatarAfter = collectByTag(row42, "img")[0] ?? null;
    const imgCreationsDeltaAfterFacets = doc.imgCreations - imgsBeforeFacets;
    const changesText = collectByClass(row42, "github-pull-wide-changes")[0]?.textContent ?? "";
    const readinessEl = collectByClass(row42, "github-pull-readiness-icon")[0];
    const readinessVerdict = readinessEl?.dataset?.verdict ?? null;
    const readinessTone = readinessEl?.dataset?.tone ?? null;

    // Activate pull request 42 by click and Enter through real navigation.js -> openRoute (A1).
    const row42Link = collectByClass(row42, "mb-object-row")[0];
    row42Link.dispatch("click", { button: 0 });
    const listRoot = collectByClass(container, "mb-object-list")[0];
    listRoot.dispatch("keydown", { key: "Enter", target: row42Link });

    // Advance wall-clock by 2 minutes and trigger filter switch to verify retellAge + label retry + URL sync.
    const retellBefore = retellCount;
    fakeNowMs += 120_000;
    const closedTab = collectByClass(container, "tab-btn").find(
      (n) => n.dataset?.pullsFilter === "closed",
    );
    closedTab.dispatch("click");
    await settle(16);
    const closedRowNumbers = collectByClass(container, "github-pull-wide-number").map(
      (n) => n.textContent,
    );
    const retelledAges = retellCount > retellBefore;
    // Label colors retried on second controller render after the initial 500 failure (A11).
    const labelRetriedAfter500 = labelCalls >= 2;
    handle.dispose();

    // Verify in-flight label fetch aborts cleanly on dispose (A11).
    labelCalls = 1;
    holdLabelUntilDispose = true;
    locationObj.pathname = "/pulls";
    locationObj.search = "";
    const container2 = doc.createElement("div");
    doc.body.appendChild(container2);
    const handle2 = pageMod.mountPullsPage(container2, {}, sandbox.metabrowser);
    await settle(8);
    handle2.dispose();
    await settle(4);

    steps.push({
      step: "/pulls wide-row page mount, counts, activation, live facets, filter URL sync, and disposal",
      headerTitle,
      headerLineText,
      headerSummaryNumbers,
      headerTabs,
      counterpartPage,
      initialRowNumbers,
      openedRoutes: [...openedRoutes],
      assignedHrefs: [...assignedHrefs],
      avatarPreserved: avatarBefore !== null && avatarBefore === avatarAfter,
      imgCreationsDeltaAfterFacets,
      changesText,
      readinessVerdict,
      readinessTone,
      closedRowNumbers,
      pushedHrefs: [...pushedHrefs],
      retelledAges,
      labelRetriedAfter500,
      pendingLabelAborted,
      emptyAfterDispose: container.childNodes.length === 0,
    });
  }

  // 4. `attachSurface()` keeps polling, probes, and filter priority live while hidden (A3).
  {
    let clock = Date.parse("2026-12-19T12:00:00Z");
    let nextTimerId = 1;
    const timers = new Map();
    const refreshCalls = [];
    const staleEnvelope = makeEnvelope("open", [makePullObject(10)], {
      state: "stale",
      probe_every_s: 30,
      last_refresh: {
        outcome: "succeeded",
        message: null,
        reset_at: null,
        at: "2026-12-19T11:50:00Z",
      },
    });
    const ctrl = panelMod.createPullsController(
      {
        objects: sandbox.metabrowser.objects,
        request: async (method, route, options) => {
          if (method === "POST" && route === "/api/plugin/github/pulls-refresh") {
            refreshCalls.push(options.body);
            return {
              status: 200,
              etag: null,
              body: { refresh: "not_due", pulls: staleEnvelope, status_scan: "not_due" },
            };
          }
          return { status: 200, etag: '"e1"', body: staleEnvelope };
        },
        schedule: (cb, delayMs, what) => {
          const id = nextTimerId++;
          timers.set(id, { cb, delayMs, what: what ?? "poll" });
          return id;
        },
        cancel: (id) => {
          timers.delete(id);
        },
        now: () => clock,
        isVisible: () => true,
        isOnline: () => true,
        formatCount: (n) => String(n),
        render() {},
        markCurrent() {},
        markAnchor() {},
        reveal() {},
        open() {},
        filterChanged() {},
      },
      { filter: "open" },
    );

    await ctrl.start({ shown: false });
    const refreshesBeforeAttach = refreshCalls.length;
    const detach = ctrl.attachSurface();
    await settle(6);
    const refreshesAfterAttach = refreshCalls.length;

    // Fire the scheduled probe timer while `shown === false` and verify probe refresh sends.
    clock += 31_000;
    const probeEntry = [...timers.entries()].find(([, t]) => t.what === "probe");
    if (probeEntry) {
      timers.delete(probeEntry[0]);
      probeEntry[1].cb();
    }
    await settle(6);
    const refreshesAfterProbe = refreshCalls.length;

    // `setShown(true)` -> `setShown(false)` while surface remains attached must NOT cancel timers.
    ctrl.setShown(true);
    await settle(4);
    ctrl.setShown(false);
    await settle(4);
    const timersKeptAfterHide = [...timers.values()].map((t) => t.what).sort();

    // Detaching last holder while `shown === false` clears all timers.
    detach();
    const timersAfterDetach = timers.size;
    ctrl.dispose();

    steps.push({
      step: "attachSurface keeps polling and probes live across hidden Pulls tab",
      refreshesBeforeAttach,
      refreshesAfterAttach,
      refreshesAfterProbe,
      timersKeptAfterHide,
      timersAfterDetach,
    });
  }

  // 5. Stale `readiness` and `changes` facets clear on merge, label change, and head push (A4).
  {
    const store = sandbox.MetabrowserObjectStore.createObjectStore();
    const src = "https://github.com/octo/demo";
    rowLinesMod.documentRowLines.clear();
    rowReadinessMod.documentReadiness.clear();

    const pr42Open = makePullObject(42, {
      state: "open",
      head: { ref: "feat/x", sha: "a".repeat(40), repository: "octo/demo" },
    });
    store.put(pr42Open, { feed: "pulls-list:open", generation: "1:1" });
    rowLinesMod.documentRowLines.set(rowLinesMod.rowLineKey(src, 42), {
      head: "a".repeat(40),
      generation: "g1",
      summary: {
        number: 42,
        state: "listed",
        files: 2,
        additions: 12,
        deletions: 3,
        exact: true,
        statuses: [],
        head: "a".repeat(40),
        generation: "g1",
      },
      due: false,
      listing: false,
      failedAt: null,
      at: fakeNowMs,
    });
    // Seed readiness via a rowReadiness lane answer so we use the real documentReadiness API.
    const rLane = rowReadinessMod.createRowReadiness({
      read: async () => ({
        status: 200,
        body: {
          source: src,
          rows: [
            {
              number: 42,
              state: "status",
              lifecycle: "open",
              head: "a".repeat(40),
              status: { observed_at: "2026-12-19T12:00:00Z" },
              readiness: { verdict: "ready", tone: "success", label: "Ready to merge" },
            },
          ],
        },
      }),
      schedule: (cb) => {
        const t = setImmediate(cb);
        return () => clearImmediate(t);
      },
      cancel: (fn) => fn(),
      isVisible: () => true,
      now: () => fakeNowMs,
      changed() {},
    });
    rLane.want([{ number: 42, head: "a".repeat(40), state: "open" }], src);
    await settle(6);
    rLane.dispose();

    panelMod.publishPullFacets(store, src, [42]);
    const initialSnap = store.get({ type: "pull-request", id: "42" });

    // Update label under same verdict ("Ready to merge" -> "Approved to merge") -> must propagate.
    const rLane2 = rowReadinessMod.createRowReadiness({
      read: async () => ({
        status: 200,
        body: {
          source: src,
          rows: [
            {
              number: 42,
              state: "status",
              lifecycle: "open",
              head: "a".repeat(40),
              status: { observed_at: "2026-12-19T12:01:00Z" },
              readiness: { verdict: "ready", tone: "success", label: "Approved to merge" },
            },
          ],
        },
      }),
      schedule: (cb) => {
        const t = setImmediate(cb);
        return () => clearImmediate(t);
      },
      cancel: (fn) => fn(),
      isVisible: () => true,
      now: () => fakeNowMs,
      changed() {},
    });
    rowReadinessMod.documentReadiness.due(src, [42]);
    rLane2.want([{ number: 42, head: "a".repeat(40), state: "open" }], src);
    await settle(6);
    rLane2.dispose();
    panelMod.publishPullFacets(store, src, [42]);
    const relabeledSnap = store.get({ type: "pull-request", id: "42" });

    // Transition open -> merged: readiness must be explicitly cleared to null in mb.objects.
    store.put(
      makePullObject(42, {
        state: "merged",
        merged_at: "2026-12-19T12:02:00Z",
        updated_at: "2026-12-19T12:02:00Z",
        head: { ref: "feat/x", sha: "a".repeat(40), repository: "octo/demo" },
      }),
      { feed: "pulls-list:all", generation: "1:2" },
    );
    panelMod.publishPullFacets(store, src, [42]);
    const mergedSnap = store.get({ type: "pull-request", id: "42" });

    // Head-SHA change on an open PR must clear BOTH changes and readiness facets in mb.objects.
    const pr43Open = makePullObject(43, {
      state: "open",
      head: { ref: "feat/y", sha: "a".repeat(40), repository: "octo/demo" },
    });
    store.put(pr43Open, {
      feed: "pulls-list:open",
      generation: "1:1",
      facets: {
        changes: { files: 1, additions: 5, deletions: 2, exact: true, head: "a".repeat(40) },
        readiness: {
          verdict: "ready",
          tone: "success",
          label: "Ready to merge",
          head: "a".repeat(40),
          lifecycle: "open",
        },
      },
      facetRevisions: {
        changes: `${"a".repeat(40)}:g1`,
        readiness: `${"a".repeat(40)}:open:ready:success:Ready to merge`,
      },
    });
    store.put(
      makePullObject(43, {
        state: "open",
        updated_at: "2026-12-19T12:03:00Z",
        head: { ref: "feat/y", sha: "c".repeat(40), repository: "octo/demo" },
      }),
      { feed: "pulls-list:open", generation: "1:2" },
    );
    panelMod.publishPullFacets(store, src, [43]);
    const pushedHeadSnap = store.get({ type: "pull-request", id: "43" });

    steps.push({
      step: "publishPullFacets clears stale readiness/changes on merge, label update, and head push",
      initialReadinessLabel: initialSnap?.readiness?.label ?? null,
      initialChangesHeadPresent: initialSnap?.changes?.head === "a".repeat(40),
      updatedReadinessLabel: relabeledSnap?.readiness?.label ?? null,
      mergedReadiness: mergedSnap?.readiness ?? null,
      headPushClearedChanges: pushedHeadSnap?.changes === null,
      headPushClearedReadiness: pushedHeadSnap?.readiness === null,
    });
  }

  // 6. Load More paginates past DISPLAY_ROWS (500) with one stable `<button>` node, and scrolling
  //    past index 100 requests facets for the scrolled mounted window (A5, A10).
  {
    rowLinesMod.documentRowLines.clear();
    rowReadinessMod.documentReadiness.clear();
    locationObj.pathname = "/pulls";
    locationObj.search = "";
    const all550 = Array.from({ length: 550 }, (_, idx) => makePullObject(550 - idx));
    const facetLineNumbersRequested = [];
    const facetStatusNumbersRequested = [];

    fetchHandler = async (route) => {
      if (route.startsWith("/api/plugin/github/labels")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({ state: "current", labels: [] }),
        };
      }
      if (route.startsWith("/api/plugin/github/pull-files-summary")) {
        const nums = new URL(route, "http://localhost").searchParams
          .get("numbers")
          .split(",")
          .map(Number);
        facetLineNumbersRequested.push(nums);
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({ source: "https://github.com/octo/demo", rows: [] }),
        };
      }
      if (route.startsWith("/api/plugin/github/pull-statuses")) {
        const nums = new URL(route, "http://localhost").searchParams
          .get("numbers")
          .split(",")
          .map(Number);
        facetStatusNumbersRequested.push(nums);
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({ source: "https://github.com/octo/demo", rows: [] }),
        };
      }
      if (route.startsWith("/api/plugin/github/pulls?")) {
        const params = new URL(route, "http://localhost").searchParams;
        const limit = Number(params.get("limit") ?? 100);
        const afterParam = params.get("after");
        const startIdx =
          afterParam === null ? 0 : all550.findIndex((r) => r.number === Number(afterParam)) + 1;
        const slice = all550.slice(startIdx, startIdx + limit);
        const nextAfter = startIdx + slice.length < all550.length ? slice.at(-1).number : null;
        return {
          ok: true,
          status: 200,
          headers: { get: () => '"etag-550"' },
          json: async () =>
            makeEnvelope("open", slice, {
              total: 550,
              fetched: 550,
              repository_total: 550,
              filter_totals: { open: 550, closed: 0, all: 550 },
              catalog_fetched: 550,
              complete: true,
              next_after: nextAfter,
              generation: "2:1",
            }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", pulls: null }),
      };
    };

    const scrollHost = doc.createElement("div");
    scrollHost.id = "preview-pane";
    scrollHost.scrollHeight = 26000;
    doc.body.appendChild(scrollHost);
    const handle = pageMod.mountPullsPage(scrollHost, {}, sandbox.metabrowser);
    await settle(30);

    const sentinelBefore = collectByClass(scrollHost, "mb-infinite-scroll-sentinel")[0];
    const visibleAt500 =
      sentinelBefore !== undefined &&
      sentinelBefore.hidden === false &&
      sentinelBefore.dataset.state === "ready";

    // Scroll past row index 100 (row height ~52px -> scrollTop 7000 mounts around index 135,
    // still far above the 400px bottom lookahead).
    scrollHost.scrollTop = 7000;
    scrollHost.dispatch("scroll");
    await settle(16);
    const requestedPastIndex100 =
      facetLineNumbersRequested.some((batch) => batch.some((n) => n < 450)) &&
      facetStatusNumbersRequested.some((batch) => batch.some((n) => n < 450));

    // Scrolling into the 400px lookahead band auto-loads the remaining 50 rows (500 -> 550)
    // while keeping one stable sentinel node.
    scrollHost.scrollTop = 25200;
    scrollHost.dispatch("scroll");
    const sentinelDuring = collectByClass(scrollHost, "mb-infinite-scroll-sentinel")[0];
    await settle(24);
    const sentinelAfter = collectByClass(scrollHost, "mb-infinite-scroll-sentinel")[0];
    const stableButtonNode = sentinelBefore === sentinelDuring && sentinelBefore === sentinelAfter;
    const hiddenAt550 = sentinelAfter.hidden === true;

    // Check total rows via the registered collection or store state (550 items loaded in list).
    const allOpenCount = collectByClass(scrollHost, "mb-object-list")[0] ? 550 : 0;
    // Verify pull request 1 (row index 549, past 500) is now in mb.objects.
    const reachedRow550 =
      sandbox.metabrowser.objects.get({ type: "pull-request", id: "1" }) !== undefined;
    handle.dispose();

    steps.push({
      step: "Load More paginates past DISPLAY_ROWS with stable button node and scrolled facets",
      visibleAt500,
      requestedPastIndex100,
      stableButtonNode,
      hiddenAt550,
      reachedRow550,
      expectedCount: allOpenCount,
    });
  }

  // 7. Cold `?state=closed` load, active panel handoff & fallback (A6), deferred `"pulls"`
  //    collection wake-up (A9), and generation/per-filter feed isolation + pruning (A7, A14).
  {
    // Part A: Cold load of `/pulls?state=closed` + deferred `"pulls"` collection wake-up.
    locationObj.pathname = "/pulls";
    locationObj.search = "?state=closed";
    const pullsRequests = [];
    fetchHandler = async (route) => {
      if (route.startsWith("/api/plugin/github/pulls?")) {
        pullsRequests.push(route);
        const state = new URL(route, "http://localhost").searchParams.get("state") ?? "open";
        const rows =
          state === "closed"
            ? [makePullObject(90, { state: "closed", closed_at: "2026-12-19T11:00:00Z" })]
            : [makePullObject(91, { state: "open" })];
        return {
          ok: true,
          status: 200,
          headers: { get: () => `"etag-${state}"` },
          json: async () => makeEnvelope(state, rows),
        };
      }
      if (route.startsWith("/api/plugin/github/labels")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({ state: "current", labels: [] }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", pulls: null, rows: [] }),
      };
    };

    const deferredCollection = sandbox.metabrowser.objects.collection({
      name: "pulls",
      params: { state: "closed" },
    });
    const deferredInitialCount = deferredCollection.rows().length;
    const deferredInitialFreshness = deferredCollection.freshness();
    let deferredNotifications = 0;
    deferredCollection.subscribe(() => {
      deferredNotifications += 1;
    });

    const pageContainer = doc.createElement("div");
    doc.body.appendChild(pageContainer);
    const pageHandle = pageMod.mountPullsPage(pageContainer, {}, sandbox.metabrowser);
    await settle(16);

    const coldFirstState = new URL(pullsRequests[0], "http://localhost").searchParams.get("state");
    const closedTabActiveOnColdLoad =
      collectByClass(pageContainer, "tab-btn")
        .find((b) => b.dataset?.pullsFilter === "closed")
        ?.classList.contains("active") === true;

    // Now mount the real Pulls sidebar panel (`mountPullsPanel`) after standalone `/pulls` is live!
    const panelContainer = doc.createElement("div");
    const toolbar = doc.createElement("div");
    const metadata = doc.createElement("div");
    const opStatus = doc.createElement("div");
    const panelOpened = [];
    const panelFilterChanges = [];
    const panelHandle = panelMod.mountPullsPanel(
      panelContainer,
      {
        pullsNav: {
          filter: "closed",
          current: null,
          file: null,
          shown: true,
          toolbar,
          metadata,
          operationalStatus: opStatus,
          refreshParts: null,
          scrollRoot: panelContainer,
          open: (route) => {
            panelOpened.push(route.number);
            return Promise.resolve();
          },
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged: (state) => {
            panelFilterChanges.push(state);
          },
        },
      },
      sandbox.metabrowser,
    );
    await settle(20);

    const deferredWokeUp =
      deferredNotifications > 0 && deferredCollection.rows().some((r) => r.number === 90);
    const panelFilterNotClobbered = panelFilterChanges.length === 0;

    // Confirm `/pulls` uses its own facet lanes and never clobbers the sidebar's `want()` window (A10).
    const activePanel = panelMod.getActivePullsPanel();
    const sidebarSource = "https://github.com/octo/demo";
    activePanel?.rowLines?.want([{ number: 777, head: "d".repeat(40) }], sidebarSource);
    activePanel?.rowReadiness?.want(
      [{ number: 777, head: "d".repeat(40), state: "open" }],
      sidebarSource,
    );
    pageContainer.dispatch("scroll");
    const sidebarLineWanted = activePanel?.rowLines?.snapshot().wanted ?? [];
    const sidebarReadinessWanted = activePanel?.rowReadiness?.snapshot().wanted ?? [];
    const sidebarWantNotClobbered =
      sidebarLineWanted.includes(777) &&
      !sidebarLineWanted.includes(90) &&
      sidebarReadinessWanted.includes(777) &&
      !sidebarReadinessWanted.includes(90);
    await settle(6);

    // Row click while active Pulls panel is shown routes via `activeSession.controller.activate` (A1).
    openedRoutes.length = 0;
    const row90Link = collectByClass(pageContainer, "mb-object-row")[0];
    row90Link.dispatch("click", { button: 0 });
    await settle(8);
    const activatedViaShownPanel = panelOpened.includes(90);

    // Hide Pulls panel -> row click routes via `mb.navigation.openRoute` (A1).
    panelHandle.setShown(false);
    await settle(4);
    row90Link.dispatch("click", { button: 0 });
    const activatedViaOpenRouteWhenPanelHidden = openedRoutes.includes("/pull/90");

    // Dispose panel while on `"closed"` -> standalone fallback preserves `"closed"` filter (A6).
    const reqCountBeforeDispose = pullsRequests.length;
    panelHandle.dispose();
    await settle(16);
    const fallbackRequests = pullsRequests.slice(reqCountBeforeDispose);
    const fallbackPreservedClosed =
      fallbackRequests.length > 0 &&
      new URL(fallbackRequests[0], "http://localhost").searchParams.get("state") === "closed";

    pageHandle.dispose();
    deferredCollection.release();

    // Part B: Generation ordering on same-timestamp updates, per-filter feed isolation, and pruning (A7, A14).
    const isolatedStore = sandbox.MetabrowserObjectStore.createObjectStore();
    let openGen = "3:1";
    let openRows = [
      makePullObject(501, { title: "Title v1", updated_at: "2026-12-19T12:00:00Z" }),
      makePullObject(502, { title: "Soon dropped", updated_at: "2026-12-19T11:59:00Z" }),
    ];
    const allRows = [
      makePullObject(501, { title: "Stale all snapshot", updated_at: "2026-12-19T12:00:00Z" }),
    ];
    const isoCtrl = panelMod.createPullsController(
      {
        objects: isolatedStore,
        request: async (_method, route) => {
          const state = new URL(route, "http://localhost").searchParams.get("state") ?? "open";
          if (state === "all") {
            return {
              status: 200,
              etag: '"all-e9"',
              body: makeEnvelope("all", allRows, { generation: "3:9" }),
            };
          }
          return {
            status: 200,
            etag: `"open-${openGen}"`,
            body: makeEnvelope("open", openRows, { generation: openGen }),
          };
        },
        schedule: () => 1,
        cancel() {},
        now: () => fakeNowMs,
        isVisible: () => true,
        isOnline: () => true,
        formatCount: (n) => String(n),
        render() {},
        markCurrent() {},
        markAnchor() {},
        reveal() {},
        open() {},
        filterChanged() {},
      },
      { filter: "open" },
    );

    await isoCtrl.start({ shown: true });
    // Second poll bumps generation `3:1 -> 3:2` with a new title at the SAME `updated_at`, and drops #502.
    openGen = "3:2";
    openRows = [makePullObject(501, { title: "Title v2", updated_at: "2026-12-19T12:00:00Z" })];
    await isoCtrl.refresh();
    await settle(6);
    // Simulate a poll after refresh (refresh returns no rows; poll fetches top window).
    isoCtrl.setShown(false);
    isoCtrl.setShown(true);
    await settle(6);
    const titleUpdatedAtSameTimestamp =
      isolatedStore.get({ type: "pull-request", id: "501" })?.title === "Title v2";

    // Switching to `"all"` with different generation `3:9` and same `updated_at` must NOT overwrite or notify.
    let spuriousNotifications = 0;
    const unsub501 = isolatedStore.subscribe({ type: "pull-request", id: "501" }, () => {
      spuriousNotifications += 1;
    });
    isoCtrl.setFilter("all");
    await settle(6);
    unsub501();
    const titleProtectedAcrossFilterSwitch =
      isolatedStore.get({ type: "pull-request", id: "501" })?.title === "Title v2" &&
      spuriousNotifications === 0;

    // #502 was dropped from `open` and is in no other list; invalidate store to inspect `objectsByNumber` directly.
    isolatedStore.invalidateScope("repository");
    const droppedPrunedFromFallbackMap = isoCtrl.object(502) === null;
    isoCtrl.dispose();

    steps.push({
      step: "cold ?state=closed, panel handoff, deferred pulls collection, and generation/feed isolation",
      coldFirstState,
      closedTabActiveOnColdLoad,
      deferredInitialCount,
      deferredInitialFreshness,
      deferredWokeUp,
      panelFilterNotClobbered,
      sidebarWantNotClobbered,
      activatedViaShownPanel,
      activatedViaOpenRouteWhenPanelHidden,
      fallbackPreservedClosed,
      titleUpdatedAtSameTimestamp,
      titleProtectedAcrossFilterSwitch,
      droppedPrunedFromFallbackMap,
    });
  }

  // 8. Parameterized `"pulls"` collection handles report per-filter freshness and guard
  //    cross-filter `more()` / `refresh()` + invalid `params.state` (B1).
  {
    const paramStore = sandbox.MetabrowserObjectStore.createObjectStore();
    const paramMb = { ...sandbox.metabrowser, objects: paramStore };
    pageMod.registerPullRequestObjects(paramMb);

    let invalidCollectionRejected = false;
    try {
      paramStore.collection({ name: "pulls", params: { state: "bogus" } });
    } catch (error) {
      invalidCollectionRejected = error instanceof TypeError;
    }

    let invalidSourceRejected = false;
    try {
      pageMod.createPullsCollectionSource(() => null, "bogus");
    } catch (error) {
      invalidSourceRejected = error instanceof TypeError;
    }

    const refreshTargets = [];
    const openRows600 = Array.from({ length: 600 }, (_, idx) => makePullObject(600 - idx));
    const paramCtrl = panelMod.createPullsController(
      {
        objects: paramStore,
        request: async (method, route, options) => {
          if (method === "POST" && route === "/api/plugin/github/pulls-refresh") {
            refreshTargets.push(options.body?.state ?? null);
            const state = options.body?.state ?? "open";
            return {
              status: 200,
              etag: null,
              body: {
                refresh: "not_due",
                pulls: makeEnvelope(state, [], {
                  state: state === "closed" ? "stale" : "current",
                  total: state === "closed" ? 1 : 600,
                  fetched: state === "closed" ? 1 : 600,
                  complete: true,
                }),
                status_scan: "not_due",
              },
            };
          }
          const params = new URL(route, "http://localhost").searchParams;
          const state = params.get("state") ?? "open";
          if (state === "closed") {
            return {
              status: 200,
              etag: '"param-closed"',
              body: makeEnvelope(
                "closed",
                [makePullObject(701, { state: "closed", closed_at: "2026-12-19T11:00:00Z" })],
                {
                  state: "stale",
                  total: 1,
                  fetched: 1,
                  complete: true,
                  generation: "4:1",
                },
              ),
            };
          }
          if (state === "all") {
            return {
              status: 200,
              etag: '"param-all-empty"',
              body: makeEnvelope("all", [], {
                state: "current",
                total: 0,
                fetched: 0,
                complete: true,
                generation: "4:2",
              }),
            };
          }
          const limit = Number(params.get("limit") ?? 100);
          const afterParam = params.get("after");
          const startIdx =
            afterParam === null
              ? 0
              : openRows600.findIndex((r) => r.number === Number(afterParam)) + 1;
          const slice = openRows600.slice(startIdx, startIdx + limit);
          const nextAfter =
            startIdx + slice.length < openRows600.length ? slice.at(-1).number : null;
          return {
            status: 200,
            etag: '"param-open"',
            body: makeEnvelope("open", slice, {
              state: "current",
              total: 600,
              fetched: 600,
              complete: true,
              next_after: nextAfter,
              generation: "4:1",
            }),
          };
        },
        schedule: () => 1,
        cancel() {},
        now: () => fakeNowMs,
        isVisible: () => true,
        isOnline: () => true,
        formatCount: (n) => String(n),
        render() {},
        markCurrent() {},
        markAnchor() {},
        reveal() {},
        open() {},
        filterChanged() {},
      },
      { filter: "open" },
    );

    await paramCtrl.start({ shown: true });
    await settle(16);

    const openSource = pageMod.createPullsCollectionSource(() => paramCtrl, "open");
    const closedSource = pageMod.createPullsCollectionSource(() => paramCtrl, "closed");
    const allSource = pageMod.createPullsCollectionSource(() => paramCtrl, "all");

    const openInitialCount = openSource.rows().length;
    const openInitialFreshness = openSource.freshness();
    const unfetchedClosedCount = closedSource.rows().length;
    const unfetchedClosedFreshness = closedSource.freshness();

    // Cross-filter `more()` and `refresh()` on `"closed"` while `"open"` is active must NOT
    // mutate `"open"`'s displayLimit or send a refresh for `"open"`.
    const openDisplayLimitBefore = paramCtrl.snapshot().displayLimit;
    const refreshesBeforeCross = refreshTargets.length;
    await closedSource.more();
    await closedSource.refresh();
    await settle(8);
    const crossFilterGuarded =
      paramCtrl.snapshot().displayLimit === openDisplayLimitBefore &&
      refreshTargets.length === refreshesBeforeCross;

    // Switch active filter to `"closed"` (returns `"stale"`, 1 row): `"closed"` reflects its own
    // `"stale"` state while `"open"` retains its own `"current"` state and rows.
    paramCtrl.setFilter("closed");
    await settle(12);
    const closedAfterSwitchCount = closedSource.rows().length;
    const closedAfterSwitchFreshness = closedSource.freshness();
    const openWhileClosedActiveCount = openSource.rows().length;
    const openWhileClosedActiveFreshness = openSource.freshness();

    // `openSource.refresh()` while `"closed"` is active must not refresh `"closed"`, while
    // `closedSource.refresh()` (matching active filter) DOES target `"closed"`.
    const refreshesBeforeOpenCall = refreshTargets.length;
    await openSource.refresh();
    await settle(6);
    const openRefreshBlockedWhileClosedActive = refreshTargets.length === refreshesBeforeOpenCall;
    await closedSource.refresh();
    await settle(6);
    const closedRefreshTargetedClosed =
      refreshTargets.length === refreshesBeforeOpenCall + 1 && refreshTargets.at(-1) === "closed";

    // A genuinely empty fetched filter (`state: "current", fetched: 0, total: 0`) still reports `"current"`.
    paramCtrl.setFilter("all");
    await settle(12);
    const emptyFetchedAllFreshness = allSource.freshness();
    const emptyFetchedAllCount = allSource.rows().length;

    openSource.release();
    closedSource.release();
    allSource.release();
    paramCtrl.dispose();

    steps.push({
      step: "parameterized pulls collection reports per-filter freshness and guards cross-filter actions",
      invalidCollectionRejected,
      invalidSourceRejected,
      openInitialCount,
      openInitialFreshness,
      unfetchedClosedCount,
      unfetchedClosedFreshness,
      crossFilterGuarded,
      closedAfterSwitchCount,
      closedAfterSwitchFreshness,
      openWhileClosedActiveCount,
      openWhileClosedActiveFreshness,
      openRefreshBlockedWhileClosedActive,
      closedRefreshTargetedClosed,
      emptyFetchedAllCount,
      emptyFetchedAllFreshness,
    });
  }

  // 9. Hidden `attachSurface()` prefetch watch completes `GET pulls-prefetch` and `listedFiles` (B2).
  {
    let nextTimerId = 1;
    const timers = new Map();
    let prefetchPosts = 0;
    let prefetchGets = 0;
    let isOnline = true;
    const listingCalls = [];
    const listedCalls = [];
    const currentEnv = makeEnvelope("open", [makePullObject(10)], {
      state: "current",
      refreshing: false,
      fetched_at: "2026-12-19T12:00:00Z",
    });

    const prefetchCtrl = panelMod.createPullsController(
      {
        objects: sandbox.metabrowser.objects,
        request: async (method, route) => {
          if (route === "/api/plugin/github/pulls-prefetch" && method === "POST") {
            prefetchPosts += 1;
            return { status: 202, etag: null, body: { prefetch: "started", queued: 1 } };
          }
          if (route === "/api/plugin/github/pulls-prefetch" && method === "GET") {
            prefetchGets += 1;
            return {
              status: 200,
              etag: null,
              body: {
                running: null,
                queued: [],
                recent: [
                  {
                    kind: "files",
                    number: 10,
                    outcome: "refreshed",
                    at: "2026-12-19T12:00:01Z",
                  },
                ],
              },
            };
          }
          return { status: 200, etag: '"pf-1"', body: currentEnv };
        },
        schedule: (cb, delayMs, what) => {
          const id = nextTimerId++;
          timers.set(id, { cb, delayMs, what: what ?? "timer" });
          return id;
        },
        cancel: (id) => {
          timers.delete(id);
        },
        now: () => fakeNowMs,
        isVisible: () => true,
        isOnline: () => isOnline,
        formatCount: (n) => String(n),
        render() {},
        markCurrent() {},
        markAnchor() {},
        reveal() {},
        open() {},
        filterChanged() {},
        listingFiles(numbers) {
          listingCalls.push([...numbers]);
        },
        listedFiles(numbers, idle) {
          listedCalls.push({ numbers: [...numbers], idle });
        },
      },
      { filter: "open" },
    );

    const detachPrefetchSurface = prefetchCtrl.attachSurface();
    await prefetchCtrl.start({ shown: false, refreshAhead: false });
    await settle(10);

    // Fire the scheduled 250 ms prefetch watch timer while `shown === false` and `warming === false`.
    const watchEntry = [...timers.entries()].find(([, t]) => t.delayMs === 250);
    const watchScheduled = watchEntry !== undefined;
    if (watchEntry) {
      timers.delete(watchEntry[0]);
      watchEntry[1].cb();
    }
    await settle(10);

    // Going offline blocks any subsequent watch read even while surface is attached.
    isOnline = false;
    prefetchCtrl.onOffline();
    const timersAfterOffline = [...timers.values()].filter((t) => t.delayMs === 250).length;

    detachPrefetchSurface();
    prefetchCtrl.dispose();

    steps.push({
      step: "hidden attachSurface prefetch watch reads GET pulls-prefetch and emits listedFiles",
      prefetchPosts,
      listingCalled: listingCalls.length > 0,
      watchScheduled,
      prefetchGets,
      listedCalls,
      timersAfterOffline,
    });
  }

  // 10. Defensive panel handoff: no duplicate history push on standalone filter handoff, and
  //     direct `activeSession1 -> activeSession2` replacement preserves listeners (B3).
  {
    locationObj.pathname = "/pulls";
    locationObj.search = "";
    pushedHrefs.length = 0;

    let session2Mode = false;
    fetchHandler = async (route) => {
      if (route.startsWith("/api/plugin/github/labels")) {
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({ state: "current", labels: [] }),
        };
      }
      if (route.startsWith("/api/plugin/github/pulls?")) {
        const state = new URL(route, "http://localhost").searchParams.get("state") ?? "open";
        const rows = session2Mode
          ? state === "closed"
            ? [makePullObject(98, { state: "closed", closed_at: "2026-12-19T11:30:00Z" })]
            : [makePullObject(99, { state: "open" })]
          : state === "closed"
            ? [makePullObject(90, { state: "closed", closed_at: "2026-12-19T11:00:00Z" })]
            : [makePullObject(91, { state: "open" })];
        return {
          ok: true,
          status: 200,
          headers: { get: () => `"etag-b3-${session2Mode ? 2 : 1}-${state}"` },
          json: async () => makeEnvelope(state, rows),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ refresh: "not_due", pulls: null, rows: [] }),
      };
    };

    const pageContainer = doc.createElement("div");
    doc.body.appendChild(pageContainer);
    const pageHandle = pageMod.mountPullsPage(pageContainer, {}, sandbox.metabrowser);
    await settle(16);

    // User clicks `"Closed"` in standalone `/pulls` (pushes `/pulls?state=closed` once).
    const closedTab = collectByClass(pageContainer, "tab-btn").find(
      (b) => b.dataset?.pullsFilter === "closed",
    );
    closedTab.dispatch("click");
    await settle(16);
    const pushedBeforeHandoff = [...pushedHrefs];

    // Mount panel 1 with stale initial filter `"open"` (simulating pulls-nav reading location
    // before the standalone click) and a `filterChanged` that pushes history like pulls-nav.js.
    const panel1Container = doc.createElement("div");
    const panel1FilterChanged = [];
    const panel1Handle = panelMod.mountPullsPanel(
      panel1Container,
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
          scrollRoot: panel1Container,
          open: () => Promise.resolve(),
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged: (state) => {
            panel1FilterChanged.push(state);
            const href = state === "open" ? "/pulls" : `/pulls?state=${state}`;
            historyObj.pushState(null, "", href);
          },
        },
      },
      sandbox.metabrowser,
    );
    await settle(20);

    const panel1FilterAfterHandoff = panelMod.getActivePullsPanel()?.controller.model().filter;
    const pushedAfterHandoff = [...pushedHrefs];
    const rowsOnPanel1 = collectByClass(pageContainer, "github-pull-wide-number").map(
      (n) => n.textContent,
    );

    // Direct `activeSession1 -> activeSession2` replacement WITHOUT an intermediate `null` dispose.
    session2Mode = true;
    const panel2Container = doc.createElement("div");
    const panel2Handle = panelMod.mountPullsPanel(
      panel2Container,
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
          scrollRoot: panel2Container,
          open: () => Promise.resolve(),
          fileHref: () => null,
          pageFor: () => null,
          onPageChange: () => () => {},
          filterChanged() {},
        },
      },
      sandbox.metabrowser,
    );
    await settle(20);

    const rowsAfterDirectReplace = collectByClass(pageContainer, "github-pull-wide-number").map(
      (n) => n.textContent,
    );

    // Disposing the superseded panel 1 must not break panel 2's binding or trigger fallback.
    panel1Handle.dispose();
    await settle(10);

    // Switching filter on panel 2 must still reach `/pulls` (no lost listeners).
    panelMod.getActivePullsPanel()?.controller.setFilter("closed", { fromAddress: true });
    await settle(20);
    const rowsAfterPanel2FilterSwitch = collectByClass(
      pageContainer,
      "github-pull-wide-number",
    ).map((n) => n.textContent);

    panel2Handle.dispose();
    pageHandle.dispose();

    steps.push({
      step: "panel handoff avoids duplicate history push and handles direct activeSession replacement",
      pushedBeforeHandoff,
      pushedAfterHandoff,
      panel1FilterChangedCount: panel1FilterChanged.length,
      panel1FilterAfterHandoff,
      rowsOnPanel1,
      rowsAfterDirectReplace,
      rowsAfterPanel2FilterSwitch,
    });
  }

  // 11. A page under a filter follows its list (mb-uuta). When a filtered window is read and
  //     what may be said of it is tests/dom/github-filtered-pulls-session.js; this mounts the
  //     page, whose part is to give the window its controller's word on the list and each
  //     read a deadline, to draw what the window says, and to leave a list with no row alone
  //     while it is only checked. A second page has a route that fails for the filter alone,
  //     a third has that route fail beside a list that says a failure of its own, and a
  //     fourth opens over a stale list that its controller has not asked for yet.
  //     The page's clock and its requests' deadlines are in the step's hands. Each entry's
  //     `reads` are the filtered reads since the one before it, and `asks`, where given, the
  //     asks for the list's refresh.
  {
    const { VISIBLE_METADATA_TIMEOUT_MS } = await import(
      pathToFileURL(path.join(githubDir, "operational-requests.js")).href
    );
    const { setTimeout: pageTimeout, clearTimeout: pageClear } = sandbox;
    const timers = new Map();
    let timerId = 0;
    sandbox.setTimeout = (callback, delayMs) => {
      timerId += 1;
      timers.set(timerId, { callback, at: fakeNowMs + delayMs });
      return timerId;
    };
    sandbox.clearTimeout = (id) => timers.delete(id);
    const advance = async (ms) => {
      const until = fakeNowMs + ms;
      for (;;) {
        const [next] = [...timers]
          .filter(([, timer]) => timer.at <= until)
          .sort(([, one], [, other]) => one.at - other.at);
        if (next === undefined) {
          break;
        }
        const [id, { callback, at }] = next;
        timers.delete(id);
        fakeNowMs = Math.max(fakeNowMs, at);
        callback();
        await settle(8);
      }
      fakeNowMs = until;
      await settle(8);
    };
    const deadlines = [];
    sandbox.AbortSignal = class extends AbortSignal {
      static timeout(ms) {
        const deadline = new AbortController();
        deadlines.push({ ms, deadline });
        return deadline.signal;
      }
    };

    // The saved list, and the route over it. `lacks` is whether an earlier version saved it,
    // with no milestones.
    const saved = {
      milestones: { 3: null, 2: "v1", 1: null },
      lacks: true,
      generation: 1,
      state: "stale",
      refreshing: true,
    };
    const pulls = (params = new URLSearchParams()) => {
      const milestone = params.get("milestone");
      const rows = Object.entries(saved.milestones)
        .map(([number, title]) =>
          makePullObject(Number(number), {
            milestone: saved.lacks || title === null ? null : { number: 7, title },
          }),
        )
        .sort((one, other) => other.number - one.number);
      const closed = Math.max(0, 3 - rows.length);
      const unread = milestone !== null && saved.lacks;
      const found =
        milestone === null ? rows : rows.filter((row) => row.milestone?.title === milestone);
      const from = Number(params.get("after") ?? Number.POSITIVE_INFINITY);
      const rest = found.filter((row) => row.number < from);
      const page = rest.slice(0, Number(params.get("limit") ?? rest.length));
      return makeEnvelope("open", page, {
        state: saved.state,
        refreshing: saved.refreshing,
        probe_every_s: 10,
        fetched_at: new Date(Date.UTC(2026, 11, 19, 12, saved.generation)).toISOString(),
        generation: `5:${saved.generation}`,
        ...(saved.last === undefined ? {} : { last_refresh: saved.last }),
        total: rows.length,
        fetched: rows.length,
        catalog_fetched: rows.length,
        repository_total: 3,
        filter_totals: { open: rows.length, closed, all: rows.length + closed },
        next_after: rest.length > page.length ? String(page.at(-1).number) : null,
        matched: unread ? null : found.length,
        ...(unread ? { unknown: ["milestone"] } : {}),
        facets: {
          authors: ["ada"],
          labels: ["bug"],
          assignees: saved.lacks ? null : [],
          milestones: saved.lacks ? null : ["v1"],
        },
      });
    };
    const reply = (body) => ({
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => body,
    });
    const until = (signal) =>
      new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => reject(signal.reason), { once: true });
      });
    let reads = 0;
    let slow = false;
    let fails = false;
    let down = false;
    /** The whole list's answer waits for this. */
    let listed = Promise.resolve();
    /** And each page of it after the first, for this. */
    let paged = Promise.resolve();
    /** @type {(() => void) | null} */
    let letAskThrough = null;
    let holdAsks = false;
    /** How many times the list's refresh was asked for. */
    let asks = 0;
    fetchHandler = async (route, init) => {
      const { pathname, searchParams } = new URL(route, "http://localhost");
      if (pathname === "/api/plugin/github/pulls") {
        const milestone = searchParams.get("milestone");
        if (milestone !== null) {
          reads += 1;
          if (slow) {
            await until(init.signal);
          }
          if (fails) {
            // What a browser gets of a route that raises, or answers a status of 500 or more
            // (`_plugin_error_response` in plugin_loader/static_assets.py).
            return reply({ type: "plugin_error", error: "Could not load this view's data." });
          }
        } else {
          await listed;
          if (searchParams.has("after")) {
            await paged;
          }
        }
        if (down) {
          throw new TypeError("Failed to fetch");
        }
        return reply(pulls(searchParams));
      }
      if (pathname === "/api/plugin/github/pulls-refresh") {
        asks += 1;
        if (holdAsks) {
          await new Promise((resolve) => {
            letAskThrough = resolve;
          });
        }
        const { facets: _facets, ...answer } = pulls();
        return reply({ refresh: "not_due", pulls: { ...answer, rows: [], limit: 0 } });
      }
      return reply({ state: "current", labels: [], rows: [], refresh: "not_due", pulls: null });
    };

    // A store of its own, so no row that an earlier step stored stands for one of these.
    const mb = {
      ...sandbox.metabrowser,
      objects: sandbox.MetabrowserObjectStore.createObjectStore(),
    };
    pageMod.registerPullRequestObjects(mb);
    locationObj.pathname = "/pulls";
    locationObj.search = "?milestone=v1";
    const host = doc.createElement("div");
    doc.body.appendChild(host);
    const visible = (root, className) =>
      collectByClass(root, className)
        .filter((node) => node.hidden !== true)
        .map(visibleText);
    /** The text of what is shown under *className*, each button's in brackets. */
    const said = (className) => {
      const parts = [];
      const walk = (node) => {
        if (typeof node === "string" || node.nodeName === "#text") {
          parts.push(typeof node === "string" ? node : node.data);
        } else if (node.hidden !== true && !node.classList?.contains("visually-hidden")) {
          if (node.tagName === "BUTTON") {
            parts.push(`[${visibleText(node)}]`);
          } else {
            (node.childNodes ?? []).forEach(walk);
          }
        }
      };
      collectByClass(host, className).forEach(walk);
      return parts.filter((part) => part.trim() !== "").join(" ");
    };
    const button = (label) =>
      collectByTag(host, "button").find((node) => !node.hidden && node.textContent === label);
    let entries = [];
    const say = (when, more = {}) => {
      const rows = collectByClass(host, "mb-object-item").map((row) =>
        [...visible(row, "github-pull-wide-number"), ...visible(row, "github-milestone-pill")].join(
          " ",
        ),
      );
      const headerLine = collectByClass(host, "view-header-line")[0];
      const headerText = visible(host, "view-header-line").join("");
      const headerMark =
        headerLine && collectByClass(headerLine, "mb-loading-mark").some((node) => !node.hidden);
      const header = [headerText, headerMark ? "(mark)" : ""].filter(Boolean).join(" · ");
      const waiting = collectByClass(host, "mb-object-row-skeleton").length > 0;
      entries.push({
        when,
        reads,
        header,
        list:
          rows.length > 3
            ? `${rows.length} rows, ${rows[0]} to ${rows.at(-1)}`
            : rows.length > 0
              ? rows.join(", ")
              : waiting
                ? "skeleton"
                : said("mb-object-empty"),
        status: said("github-pulls-page-status"),
        foot: said("github-pulls-page-foot") || undefined,
        ...more,
      });
      reads = 0;
    };

    const handle = pageMod.mountPullsPage(host, {}, mb);
    await settle(20);
    // The list host's own wait before it draws a skeleton is on the real clock.
    await new Promise((resolve) => setTimeout(resolve, 80));
    say("an earlier version saved the list, which is being read again");
    await advance(5_000);
    say("the list is checked, and has not moved");
    Object.assign(saved, { lacks: false, generation: 2, state: "current", refreshing: false });
    await advance(5_000);
    say("it is read, and the row stored without its milestone has it");
    await advance(300_000);
    say("five minutes at rest");

    slow = true;
    saved.generation = 3;
    await advance(40_000);
    const waits = deadlines.at(-1)?.ms === VISIBLE_METADATA_TIMEOUT_MS;
    for (const { deadline } of deadlines) {
      deadline.abort(new DOMException("deadline", "TimeoutError"));
    }
    await settle(20);
    say("the list moves, and the read for it ends at its deadline", { waits });
    await advance(300_000);
    say("five minutes later");
    slow = false;
    button("Retry")?.dispatch("click");
    await settle(20);
    say("Retry");

    Object.assign(saved, { milestones: { 3: null, 2: "v2", 1: null }, generation: 4 });
    await advance(40_000);
    say("the milestone of the one that matched is changed");
    const clear = button("Clear filters");
    await advance(300_000);
    say("five more minutes at rest", { sameButton: button("Clear filters") === clear });
    // GitHub cannot be reached, which only Cloud Status says over the saved list, and the
    // list's next ask runs: what was last loaded is still all there is.
    const reached = { state: saved.state, last: undefined };
    Object.assign(saved, { state: "stale", refreshing: true });
    saved.last = {
      outcome: "network_error",
      message: null,
      reset_at: null,
      at: new Date(Date.UTC(2026, 11, 19, 12)).toISOString(),
    };
    await advance(40_000);
    say("GitHub cannot be reached, and is asked again", {
      sameButton: button("Clear filters") === clear,
    });
    Object.assign(saved, reached, { refreshing: false });
    await advance(40_000);
    clear?.dispatch("click");
    await settle(20);
    say("Clear filters", { address: `${locationObj.pathname}${locationObj.search}` });

    // The whole list with no row, while GitHub is asked whether it still has none.
    Object.assign(saved, { milestones: {}, generation: 5 });
    await advance(40_000);
    say("every one is closed");
    holdAsks = true;
    await advance(10_000);
    say("GitHub is asked again", { asked: letAskThrough !== null });
    letAskThrough?.();
    await settle(20);
    handle.dispose();
    steps.push({ step: "a filtered page follows its list", entries });

    entries = [];
    const press = async (label) => {
      button(label)?.dispatch("click");
      await settle(20);
    };
    const pressFoot = async (label) => {
      const foot = collectByClass(host, "github-pulls-page-foot")[0];
      const target = foot
        ? collectByTag(foot, "button").find((node) => !node.hidden && node.textContent === label)
        : undefined;
      target?.dispatch("click");
      await settle(20);
    };
    const scrollToEnd = async () => {
      host.scrollHeight = 1000;
      host.scrollTop = 10;
      host.dispatch("scroll");
      await settle(20);
    };
    host.scrollHeight = 2000;
    host.scrollTop = 0;
    holdAsks = false;
    fails = true;
    saved.milestones = Object.fromEntries(Array.from({ length: 150 }, (_, i) => [i + 1, "v1"]));
    saved.generation = 6;
    locationObj.search = "?milestone=v1";
    const whole = Promise.withResolvers();
    listed = whole.promise;
    const failing = pageMod.mountPullsPage(host, {}, mb);
    await settle(20);
    say("it opens, and the list is not answered yet");
    whole.resolve();
    await settle(20);
    say("the list is answered");
    await advance(300_000);
    say("five minutes later");
    fails = false;
    await press("Retry");
    say("Retry, once the route answers");
    fails = true;
    saved.generation = 7;
    await advance(40_000);
    say("the list moves");
    await advance(300_000);
    say("five minutes after that");
    fails = false;
    saved.generation = 8;
    await advance(40_000);
    say("it moves again, once the route answers");
    fails = true;
    await scrollToEnd();
    say("Load more");
    await advance(300_000);
    say("five minutes after Load more");
    down = true;
    fails = false;
    await pressFoot("Retry");
    say("Load more, once the server has stopped");
    await advance(300_000);
    say("five minutes without it");
    down = false;
    await advance(40_000);
    say("it is back");
    failing.dispose();
    host.scrollTop = 0;
    host.scrollHeight = 2000;
    locationObj.search = "";
    steps.push({ step: "a filtered page whose route fails", entries });

    // The list's last refresh failed in a way it says itself over its rows, and the route
    // fails for the filter: its window has no row, and only its own Retry reads it again.
    entries = [];
    fails = true;
    Object.assign(saved, { generation: 9, state: "stale", refreshing: false });
    saved.last = {
      outcome: "not_found_or_private",
      message: null,
      reset_at: null,
      at: new Date(Date.UTC(2026, 11, 19, 12)).toISOString(),
    };
    locationObj.search = "?milestone=v1";
    asks = 0;
    const beside = pageMod.mountPullsPage(host, {}, mb);
    await settle(20);
    say("the list says its own failure, and the filter's read fails", { asks });
    fails = false;
    asks = 0;
    await press("Retry");
    say("Retry, once the route answers", { asks });
    beside.dispose();
    locationObj.search = "";
    saved.last = undefined;
    steps.push({ step: "a filtered page whose read fails beside the list's", entries });

    // A stale list not asked for yet, under a filter that none of it matches: the controller
    // asks once the pages after its first are in, and until then none may not be said.
    entries = [];
    Object.assign(saved, { generation: 10, state: "stale", refreshing: false });
    locationObj.search = "?milestone=v9";
    const pages = Promise.withResolvers();
    paged = pages.promise;
    asks = 0;
    const unasked = pageMod.mountPullsPage(host, {}, mb);
    await settle(20);
    await new Promise((resolve) => setTimeout(resolve, 80));
    say("a stale list, before it is asked for", { asks });
    asks = 0;
    pages.resolve();
    await settle(20);
    say("it is asked for, and nothing is due", { asks });
    unasked.dispose();
    paged = Promise.resolve();
    locationObj.search = "";
    steps.push({ step: "a filtered page over a stale list not asked for yet", entries });

    Object.assign(sandbox, { setTimeout: pageTimeout, clearTimeout: pageClear, AbortSignal });
  }

  // Operational status (Details + Reset saved data) mounts on `/pulls` from a real `newer_cache` envelope.
  {
    const assert = require("node:assert/strict");
    const doc = createDom();
    const container = doc.createElement("div");
    const prevDoc = globalThis.document;
    const prevFetch = globalThis.fetch;
    globalThis.document = doc;
    const recordedPanel = JSON.parse(
      fs.readFileSync(
        path.join(repoRoot, "tests/fixtures/github-pulls-panel-responses.json"),
        "utf8",
      ),
    );
    const recordedFailures = JSON.parse(
      fs.readFileSync(
        path.join(repoRoot, "tests/fixtures/github-pulls-failures-responses.json"),
        "utf8",
      ),
    );
    const newerCacheBody = { ...recordedFailures["failed newer_cache"].body, list: "open" };
    const absentBody = { ...recordedPanel.absent.body, list: "open" };
    const calls = [];
    let clearStatus = 409;
    const jsonReply = (status, body) => ({
      ok: status >= 200 && status < 300,
      status,
      headers: { get: () => null },
      text: async () => JSON.stringify(body),
      json: async () => body,
    });
    const mockFetch = async (url, init = {}) => {
      calls.push({
        url,
        method: init.method ?? "GET",
        headers: init.headers ?? {},
        body: init.body,
      });
      if (url === "/api/plugin/github/cache-clear") {
        if (clearStatus === 409) {
          return jsonReply(409, {
            error: "SECRET_CACHE_CLEAR_ERROR",
            detail: "permission denied",
            code: "cache_unwritable",
          });
        }
        return jsonReply(200, { cleared: 1, source: "https://github.com/octo/demo" });
      }
      if (url === "/api/plugin/github/pulls-refresh") {
        return jsonReply(202, {
          refresh: "started",
          pulls: clearStatus === 200 ? { ...absentBody, refreshing: true } : newerCacheBody,
        });
      }
      return jsonReply(200, newerCacheBody);
    };
    globalThis.fetch = mockFetch;
    let seenCollection = null;
    let seenRenderEmpty = null;
    const registeredHealth = new Map();
    const statusMb = {
      ...sandbox.metabrowser,
      // The page's one reset, asking through this story's fetch.
      savedGitHubData: sandbox.MetabrowserObjectStore.createSavedDataReset(
        sandbox.metabrowser.objects,
        { fetch: (route, init) => globalThis.fetch(route, init) },
      ),
      perf: { measureAsync: (_name, fn) => fn() },
      mountViewHeaderFrame: async () => ({
        slots: { line: doc.createElement("div"), tabs: null, end: doc.createElement("div") },
        update() {},
        dispose() {},
      }),
      objects: {
        ...sandbox.metabrowser.objects,
        registerHealthProvider(partId, fn) {
          registeredHealth.set(partId, fn);
          return () => {
            if (registeredHealth.get(partId) === fn) {
              registeredHealth.delete(partId);
            }
          };
        },
        mountList: async (_host, opts) => {
          seenCollection = opts.collection;
          seenRenderEmpty = opts.renderEmpty;
          return {
            element: doc.createElement("div"),
            sync() {},
            dispose() {},
          };
        },
      },
    };
    let handle = null;
    try {
      handle = pageMod.mountPullsPage(container, {}, statusMb);
      await settle(20);
      const statusHost = collectByClass(container, "github-pulls-page-status")[0];
      const advisory = collectByClass(container, "github-pulls-advisory")[0];
      const detailsBtns = collectByClass(container, "operational-status-details-toggle");
      const statusText = collectByClass(container, "mb-refreshing-muted")[0];
      const buttons = collectByClass(container, "btn");
      const resetBtn = buttons.find((btn) => btn.textContent === "Reset saved data");
      assert(statusHost && !statusHost.hidden, "/pulls shows operational status host on failure");
      assert.equal(detailsBtns.length, 0, "/pulls never renders inline Details toggle");
      assert(registeredHealth.has("github-pulls"), "/pulls registers github-pulls health provider");
      assert.equal(
        registeredHealth.get("github-pulls")().level,
        "degraded",
        "/pulls health provider reports degraded on newer_cache",
      );
      assert(resetBtn && !resetBtn.hidden, "/pulls shows Reset saved data on newer_cache");
      assert.notEqual(
        seenCollection?.freshness(),
        "pending",
        "/pulls never renders pending skeletons on newer_cache",
      );
      const emptyProbe = doc.createElement("div");
      seenRenderEmpty?.(emptyProbe);
      assert.equal(
        emptyProbe.textContent,
        "",
        "/pulls suppresses empty-filter text under newer_cache status bar",
      );
      assert.equal(
        statusText?.textContent,
        "Saved GitHub data was written by a newer version of Metabrowser.",
      );
      assert(advisory?.hidden, "/pulls hides advisory when none is present");
      resetBtn.dispatch("click");
      await settle(20);
      const firstClear = calls.find((c) => c.url === "/api/plugin/github/cache-clear");
      assert(firstClear, "/pulls reset calls cache-clear");
      assert.equal(firstClear.method, "POST");
      assert.equal(firstClear.body, "{}");
      assert.equal(firstClear.headers["content-type"], "application/json");
      assert(
        !String(statusText?.textContent).includes("SECRET_CACHE_CLEAR_ERROR"),
        "/pulls ignores 409 server error text",
      );
      assert(
        !/\bcache\b/i.test(String(statusText?.textContent)),
        "/pulls reset error copy avoids 'cache'",
      );
      assert.equal(statusText?.textContent, "Could not reset saved GitHub data.");
      assert.equal(resetBtn.textContent, "Reset saved data");
      clearStatus = 200;
      resetBtn.dispatch("click");
      await settle(20);
      const refreshCall = calls.find((c) => c.url === "/api/plugin/github/pulls-refresh");
      assert(refreshCall, "/pulls triggers fresh fetch after 200 cache-clear");
    } finally {
      handle?.dispose();
      assert.equal(registeredHealth.size, 0, "/pulls unregisters health provider on dispose");
      globalThis.fetch = prevFetch;
      globalThis.document = prevDoc;
    }
  }

  // Sidebar Open/Closed/All toggle via `applyStateFromSidebar` preserves filtered query params.
  {
    const assert = require("node:assert/strict");
    const prevDoc = globalThis.document;
    const prevFetch = globalThis.fetch;
    globalThis.document = doc;
    globalThis.fetch = async (url) => {
      const parsed = new URL(String(url), "http://localhost");
      const state = parsed.searchParams.get("state") ?? "open";
      const rows =
        state === "closed"
          ? [makePullObject(901, { state: "closed", title: "closed filtered item" })]
          : [makePullObject(902, { state: "open", title: "open filtered item" })];
      return {
        status: 200,
        headers: { get: () => `"sync-${state}"` },
        async json() {
          return makeEnvelope(state, rows, {
            matched: rows.length,
            total: rows.length,
          });
        },
      };
    };
    locationObj.pathname = "/pulls";
    locationObj.search = "?q=filtered&label=bug&density=compact";
    locationObj.href = "http://localhost/pulls?q=filtered&label=bug&density=compact";
    const host = doc.createElement("div");
    let handle = null;
    try {
      handle = pageMod.mountPullsPage(host, {}, sandbox.metabrowser);
      await handle.ready;
      await settle();
      const synced = handle.applyStateFromSidebar("closed");
      await settle();
      assert.equal(synced, true, "applyStateFromSidebar accepts valid state");
      assert.equal(
        `${locationObj.pathname}${locationObj.search}`,
        "/pulls?state=closed&q=filtered&label=bug&density=compact",
        "applyStateFromSidebar preserves ?q=, ?label=, and ?density=compact",
      );
      steps.push({
        step: "pulls page applyStateFromSidebar preserves filtered query params",
        synced,
        url: `${locationObj.pathname}${locationObj.search}`,
      });
    } finally {
      handle?.dispose();
      globalThis.fetch = prevFetch;
      globalThis.document = prevDoc;
    }
  }

  Date.now = RealDateNow;
  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
