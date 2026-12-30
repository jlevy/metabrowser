// Exact browserless integration session for Commits (git) surface retention.
//
// Runs the production modules (`navigation.js`, `formatters.js`, `inert-html.js`,
// `surface-store.js`, `git-graph.js`, `git-history-window.js`, `git-panel.js`,
// `refresh-plan.js`) over `key-reveal-dom.js` and verifies:
// - Commit A -> Files -> Commits (`landOnNewestCommit`) resumes with 0 detail/comparison fetches,
//   identical `.git-commit-stage` node, preserved `scrollTop`, and symmetric diff handle
//   `suspend()`/`resume()`.
// - Commit A -> Commit B -> Commit A LRU retention and `stage.dataset.revision` update.
// - `/commit/<shaA>/<file>` resume suppresses scroll restore, calls `scrollToFile(file)`, and
//   updates the `View on GitHub` counterpart.
// - `historyGeneration` advance reconciles/revalidates summary refs on resume without rebuilding
//   the retained diff.
// - `preferDetached` stays `false` (Tier 1) for plain code commits and upgrades to `true` (Tier 2)
//   when async rendered Markdown body introduces heading/SVG IDs; retained `linkedBodies` survive
//   switching away and dispose only when their entry disposes.
// - Manual Refresh on local folder evicts suspended `git` surfaces and reloads the active commit
//   with `forceReload`; `refresh-plan.js` evicts retained `git` surfaces when `MetabrowserGitPanel`
//   is absent; scope/trust mismatches evict fail-closed; `teardown()` evicts all `git` surfaces.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const { FakeDocument, FakeElement, element } = require("./key-reveal-dom.js");

if (typeof FakeElement.prototype.replaceWith !== "function") {
  FakeElement.prototype.replaceWith = function replaceWith(...nodes) {
    const parent = this.parentNode;
    if (!parent) {
      return;
    }
    for (const node of nodes) {
      parent.insertBefore(
        typeof node === "string" ? this.ownerDocument.createTextNode(node) : node,
        this,
      );
    }
    this.remove();
  };
}

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

const SHA_A = "aa".repeat(20);
const SHA_B = "bb".repeat(20);
const SHA_C = "cc".repeat(20);

function makeCommit(id, subject, refs = [], parents = []) {
  return {
    id,
    short_id: id.slice(0, 7),
    parent_ids: parents,
    subject,
    author: { name: "Ada Lovelace", email: "ada@example.com" },
    committed_at: 1_700_000_000,
    refs,
  };
}

function makeDetail(commit, body = "") {
  return {
    is_repo: true,
    commit,
    body,
    stats: {
      files_changed: 2,
      files_added: 1,
      files_deleted: 0,
      files_modified: 1,
      additions: 12,
      deletions: 3,
    },
    files: [],
    files_truncated: false,
  };
}

function createHarness(options = {}) {
  const document = new FakeDocument();
  document.createElementNS = (_ns, tag) => document.createElement(tag);
  const navBar = element(document, "div", { class: "nav-tab-bar" });
  const filesBtn = element(document, "button", {
    class: "tab-btn",
    "data-tab": "files",
    "aria-selected": "false",
  });
  const gitBtn = element(document, "button", {
    class: "tab-btn active",
    "data-tab": "git",
    "aria-selected": "true",
  });
  navBar.append(filesBtn, gitBtn);

  const treeContent = element(document, "div", { id: "tree-content" });
  treeContent.scrollTop = 0;
  treeContent.clientHeight = 600;
  const tabFiles = element(document, "div", { id: "tab-files", "data-tab-content": "files" });
  tabFiles.style.display = "none";
  const tabGit = element(document, "div", { id: "tab-git", "data-tab-content": "git" });
  treeContent.append(tabFiles, tabGit);

  const preview = element(document, "div", { class: "preview-pane", id: "preview-pane" });
  preview.scrollTop = 0;

  const refreshBtn = element(document, "button", { id: "nav-refresh", type: "button" });
  document.body.append(navBar, refreshBtn, treeContent, preview);

  const location = {
    pathname: "/view/",
    search: "",
    hash: "",
    get href() {
      return `http://localhost${this.pathname}${this.search}${this.hash}`;
    },
  };
  const history = {
    state: null,
    pushState(state, _title, url) {
      this.state = state;
      const parsed = new URL(String(url), "http://localhost");
      location.pathname = parsed.pathname;
      location.search = parsed.search;
      location.hash = parsed.hash;
    },
    replaceState(state, _title, url) {
      this.pushState(state, _title, url);
    },
  };

  /** @type {Array<{path: string}>} */
  const detailFetches = [];
  /** @type {Array<{revision: string}>} */
  const comparisonFetches = [];
  /** @type {Array<{revision: string}>} */
  const sizeFetches = [];
  /** @type {Array<{revision: string}>} */
  const markdownFetches = [];
  /** @type {Array<string>} */
  const assetLoads = [];
  /** @type {Array<{revision?: string, signal?: AbortSignal}>} */
  const preloadChangesCalls = [];
  /** @type {Map<string, (options?: {signal?: AbortSignal}) => Promise<object>>} */
  const comparisonHandlers = new Map();
  let repoFetches = 0;
  /** @type {(() => Promise<object>) | null} */
  let repoFetchHandler = null;
  let nowMs = 1_700_000_000_000;
  /** @type {Array<{page: string}>} */
  const counterpartCalls = [];
  /** @type {Array<Element>} */
  const disposedPreviewRoots = [];
  /** @type {Array<object>} */
  const diffHandles = [];
  /** @type {Map<string, ReturnType<typeof makeDetail>>} */
  const detailsBySha = new Map();
  /** @type {Map<string, () => Promise<object>>} */
  const markdownHandlers = new Map();

  let gitHistoryLanding = false;
  let headRevision = SHA_A;
  const headRef = "main";
  let commitsList = [
    makeCommit(
      SHA_A,
      "feat: commit A",
      [{ name: "main", kind: "head", is_head: true, id: SHA_A }],
      [SHA_B],
    ),
    makeCommit(SHA_B, "fix: commit B", [], [SHA_C]),
    makeCommit(SHA_C, "docs: commit C", [], []),
  ];

  detailsBySha.set(SHA_A, makeDetail(commitsList[0], ""));
  detailsBySha.set(SHA_B, makeDetail(commitsList[1], ""));
  detailsBySha.set(
    SHA_C,
    makeDetail(commitsList[2], "## Overview\n\nSee [link](https://example.com)"),
  );

  const listeners = new Map();
  let syncPaneCalls = 0;
  const activatedKeys = [];

  const sandbox = {
    AbortController,
    Array,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    Date: Object.assign(
      function FakeDate(...args) {
        return new Date(...args);
      },
      { now: () => nowMs, parse: Date.parse, UTC: Date.UTC },
    ),
    Element: FakeElement,
    Error,
    HTMLElement: FakeElement,
    Map,
    Number,
    Object,
    Promise,
    Set,
    String,
    TypeError,
    URL,
    URLSearchParams,
    clearTimeout,
    console,
    document,
    history,
    location,
    performance: { now: () => Date.now() },
    setTimeout,
    addEventListener(type, fn) {
      if (!listeners.has(type)) {
        listeners.set(type, new Set());
      }
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(event) {
      for (const fn of listeners.get(event.type) ?? []) {
        fn(event);
      }
      return true;
    },
    METABROWSER_SOURCE_KIND: "filesystem",
    METABROWSER_SOURCE_PIN: undefined,
    METABROWSER_REPOSITORY_CONTEXT: {
      host: "github.com",
      owner: "example",
      name: "repo",
      branch: "main",
      revision: SHA_A,
      served_prefix: "",
    },
    METABROWSER_SETTINGS: {
      CAPABILITIES: { active_content: false, mutations: false },
      ...(options.settings ?? {}),
    },
    MetabrowserPageLabels: {
      addressChanged() {},
      surfaceActivated(host) {
        activatedKeys.push(host?.dataset?.surfaceKey ?? "unmanaged");
      },
    },
    fetch: async (url) => {
      const parsed = new URL(String(url), "http://localhost");
      const pathname = parsed.pathname;
      if (pathname === "/api/git/repo") {
        repoFetches += 1;
        if (repoFetchHandler) {
          const payload = await repoFetchHandler();
          return { ok: true, status: 200, json: async () => payload };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            head: { revision: headRevision, ref: headRef, unborn: false },
          }),
        };
      }
      if (pathname === "/api/git/refs") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            refs: [{ name: headRef, kind: "head", is_head: true, id: headRevision }],
          }),
        };
      }
      if (pathname === "/api/git/summary") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            commit_count: commitsList.length,
            first_commit_at: 1_700_000_000,
          }),
        };
      }
      if (pathname === "/api/git/log") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            page: 0,
            commits: commitsList,
            cursor: null,
            scope_fingerprint: "scope-1",
            graph_checkpoint: {
              version: 1,
              scope_fingerprint: "scope-1",
              head_revision: headRevision,
              color_index: 0,
              prior_swimlanes: [],
            },
          }),
        };
      }
      if (pathname.startsWith("/api/git/commit/")) {
        const rev = pathname.slice("/api/git/commit/".length);
        detailFetches.push({ path: pathname });
        const detail = detailsBySha.get(rev) ?? null;
        if (!detail) {
          return {
            ok: false,
            status: 404,
            json: async () => ({ code: "commit_not_found" }),
          };
        }
        return { ok: true, status: 200, json: async () => detail };
      }
      if (pathname.startsWith("/api/git/commit-size/")) {
        const rev = pathname.slice("/api/git/commit-size/".length);
        sizeFetches.push({ revision: rev });
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            size: { state: "measured", pushed_bytes: 1200, diff_bytes: 3400, commits: 1 },
          }),
        };
      }
      if (pathname.startsWith("/api/git/commit-markdown/")) {
        const rev = pathname.slice("/api/git/commit-markdown/".length);
        markdownFetches.push({ revision: rev });
        const handler = markdownHandlers.get(rev);
        if (handler) {
          const body = await handler();
          return { ok: true, status: 200, json: async () => body };
        }
        return {
          ok: true,
          status: 200,
          json: async () => ({
            is_repo: true,
            html: "",
            trailers: "",
            link_base: "https://github.com/example/repo/commit/",
            assets: {},
          }),
        };
      }
      return { ok: false, status: 404, json: async () => ({}) };
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  for (const script of [
    "navigation.js",
    "formatters.js",
    "surface-store.js",
    "git-graph.js",
    "git-history-window.js",
  ]) {
    const scriptPath = path.join(staticDir, script);
    vm.runInContext(fs.readFileSync(scriptPath, "utf8"), sandbox, { filename: scriptPath });
  }
  sandbox.MetabrowserInertHtml = {
    sanitizeHtml(html) {
      const box = document.createElement("div");
      box.innerHTML = String(html);
      return [...box.childNodes];
    },
    kpressProse(nodes, doc) {
      const prose = doc.createElement("div");
      prose.className = "kpress-prose";
      prose.append(...nodes);
      return prose;
    },
  };

  const previewPane = sandbox.MetabrowserNavigationRoute.createPreviewPaneLifecycle();
  const store = sandbox.MetabrowserSurfaceStore.shell({
    pane: preview,
    previewPane,
    onActivated: (entry) => {
      sandbox.MetabrowserPageLabels.surfaceActivated(entry.host);
    },
    onSyncPane: () => {
      syncPaneCalls += 1;
    },
  });

  // Minimal MetabrowserShell bridge matching app.js ownership semantics.
  let registeredPanel = null;
  const pendingRelinquished = [];
  sandbox.MetabrowserShell = {
    claimPreview(owner, selection) {
      if (owner !== "git") {
        const retired = sandbox.MetabrowserGitPanel?.cancelPending?.();
        if (typeof retired === "function") {
          pendingRelinquished.push(retired);
        }
      }
      const claim = previewPane.claim(owner, selection);
      preview.dataset.previewOwner = owner;
      return claim;
    },
    isPreviewClaimCurrent: (claim) => previewPane.isCurrent(claim),
    beginPreviewNavigation: () => Boolean(store.active() || preview.children.length > 0),
    endPreviewNavigation: () => {},
    rememberMainTabAddress: () => {},
    isGitHistoryLanding: () => gitHistoryLanding,
    activateNavPanel(panelId) {
      tabFiles.style.display = panelId === "files" ? "" : "none";
      tabGit.style.display = panelId === "git" ? "" : "none";
    },
    registerNavPanel(spec) {
      registeredPanel = spec;
    },
    removeNavPanel() {
      registeredPanel = null;
    },
    renderPreviewHtml(html, claim) {
      if (!previewPane.isCurrent(claim)) {
        return null;
      }
      store.mountUnmanaged(preview, html, "html");
      previewPane.settle(claim, "content");
      return preview;
    },
    renderPreviewNode(node, claim) {
      if (!previewPane.isCurrent(claim)) {
        return null;
      }
      store.mountUnmanaged(preview, node, "node");
      previewPane.settle(claim, "content");
      return preview;
    },
    stagePreviewNode(node, claim) {
      if (!previewPane.isCurrent(claim)) {
        return null;
      }
      preview.appendChild(node);
      return () => node.remove();
    },
    rereadFiles: async () => {},
    sourceFreshness: async () => null,
  };

  sandbox.metabrowser = {
    repository: sandbox.METABROWSER_REPOSITORY_CONTEXT,
    icons: { copy: "<svg></svg>" },
    delegateOwnerAttribute: () => "",
    ensureAsset: async (name) => {
      assetLoads.push(String(name));
    },
    ensureKindAssets: async () => {},
    loadKpressAssets: async () => {},
    loadRepositoryLinks: async () => null,
    previewLink() {},
    disposePreviews(root) {
      disposedPreviewRoots.push(root);
    },
    decorateExternalLink() {},
    actorIdentityHtml: (name) =>
      `<span class="actor-identity"><span class="git-commit-author">${name}</span></span>`,
    refChipHtml: (name) => `<span class="git-ref-chip">${name}</span>`,
    mountRefMenus: () => () => {},
    changeSizeLine: ({ files }) => ({ files }),
    changeSizeLineHtml: ({ files }) => `<span>${files ?? 0} files</span>`,
    mountCounterpart(_slot, page) {
      counterpartCalls.push({ page });
      return Promise.resolve();
    },
    tooltip: {
      show() {},
      hide() {},
    },
    fetchPluginData: async (_plugin, _route, params, fetchOpts) => {
      comparisonFetches.push({ revision: params.revision, signal: fetchOpts?.signal });
      const handler = comparisonHandlers.get(params.revision);
      if (handler) {
        return handler(fetchOpts);
      }
      return { revision: params.revision, files: [{ path: "src/app.py" }] };
    },
    getRegisteredView: (kind, viewId) => {
      if (kind !== "diff" || viewId !== "diff") {
        return null;
      }
      return {
        preloadChanges(target, signal) {
          preloadChangesCalls.push({ ...(target ?? {}), signal });
          return Promise.resolve();
        },
        render: async (host, ctx) => {
          const box = element(document, "div", { class: "diff-view-root" });
          box.textContent = `diff:${ctx.revision}`;
          host.appendChild(box);
          const record = {
            revision: ctx.revision,
            suspendCalls: 0,
            resumeCalls: 0,
            disposeCalls: 0,
            cancelPendingCalls: 0,
            scrolledFiles: [],
          };
          diffHandles.push(record);
          return {
            suspend() {
              record.suspendCalls += 1;
            },
            resume() {
              record.resumeCalls += 1;
            },
            scrollToFile(file) {
              record.scrolledFiles.push(file);
            },
            cancelPending() {
              record.cancelPendingCalls += 1;
            },
            dispose() {
              record.disposeCalls += 1;
              box.remove();
            },
          };
        },
      };
    },
  };

  for (const script of ["git-panel.js", "refresh-plan.js"]) {
    const scriptPath = path.join(staticDir, script);
    vm.runInContext(fs.readFileSync(scriptPath, "utf8"), sandbox, { filename: scriptPath });
  }

  function commitFileSurface(filePath) {
    const claim = sandbox.MetabrowserShell.claimPreview("file", { folder: false, path: filePath });
    const key = `file:fs:${filePath}`;
    const stage = store.stage({
      key,
      tab: "files",
      kind: "text",
      claim,
      retainable: true,
    });
    const node = element(document, "div", { class: "file-view" });
    node.textContent = filePath;
    stage.host.appendChild(node);
    const entry = store.commit(stage, {
      validator: { sourceScope: "fs", trustMode: "inert" },
      paneAttrs: { renderedPath: filePath, scrollAddress: `/view/${filePath}` },
      previewOwner: "file",
      retainable: true,
    });
    assert.ok(entry, `file surface ${filePath} committed`);
    return entry;
  }

  return {
    sandbox,
    document,
    preview,
    treeContent,
    tabGit,
    store,
    location,
    history,
    detailFetches,
    comparisonFetches,
    sizeFetches,
    markdownFetches,
    assetLoads,
    preloadChangesCalls,
    counterpartCalls,
    disposedPreviewRoots,
    diffHandles,
    detailsBySha,
    comparisonHandlers,
    markdownHandlers,
    pendingRelinquished,
    activatedKeys,
    get repoFetches() {
      return repoFetches;
    },
    setRepoFetchHandler(fn) {
      repoFetchHandler = fn;
    },
    setHeadRevision(rev) {
      headRevision = rev;
    },
    advanceTime(ms) {
      nowMs += ms;
    },
    get syncPaneCalls() {
      return syncPaneCalls;
    },
    setGitHistoryLanding(on) {
      gitHistoryLanding = on;
    },
    setCommitsList(next) {
      commitsList = next;
    },
    getRegisteredPanel: () => registeredPanel,
    commitFileSurface,
  };
}

async function flushMicrotasks(turns = 6) {
  for (let i = 0; i < turns; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

async function runAllScenarios() {
  const h = createHarness();
  const { sandbox, preview, store } = h;
  const panel = sandbox.MetabrowserGitPanel;
  const internals = panel._internals;

  await panel.init();
  assert.ok(h.getRegisteredPanel(), "Commits panel registered");

  // ── 1. Commit A -> Files -> Commits (`landOnNewestCommit`) resumes with 0 fetches! ──
  h.setGitHistoryLanding(true);
  await panel.restoreCommitLanding();
  await flushMicrotasks();

  assert.equal(h.detailFetches.length, 1, "initial Commit A fetches detail once");
  assert.equal(h.comparisonFetches.length, 1, "initial Commit A fetches comparison once");
  const entryA = store.active();
  assert.ok(entryA, "Commit A committed to surface store");
  assert.equal(entryA.key, `git:fs:${SHA_A}`);
  assert.equal(entryA.tab, "git", "tab ID is 'git' so surface-store pins it per-tab");
  assert.equal(store.stats().pinnedKeys.git, `git:fs:${SHA_A}`);
  assert.equal(entryA.preferDetached, false, "plain code commit stays Tier 1");
  const stageA = entryA.host.querySelector(".git-commit-stage");
  assert.ok(stageA, "Commit A has .git-commit-stage");
  assert.equal(stageA.dataset.revision, SHA_A);
  const handleA = h.diffHandles[0];
  assert.equal(handleA.revision, SHA_A);

  // Scroll Commit A and switch to Files tab.
  preview.scrollTop = 420;
  h.setGitHistoryLanding(false);
  h.location.pathname = "/view/README.md";
  h.commitFileSurface("README.md");

  assert.equal(
    h.pendingRelinquished.length,
    0,
    "cancelPending returns null for managed git surface",
  );
  assert.equal(handleA.cancelPendingCalls, 0, "managed git surface does not call cancelPending()");
  assert.equal(handleA.disposeCalls, 0, "managed git surface is retained, not disposed");
  assert.equal(handleA.suspendCalls, 1, "surfaceStore calls handle.suspend() atomically");
  assert.equal(entryA.tier, "connected-hidden", "plain code commit suspends in Tier 1");
  assert.equal(entryA.scrollTop, 420, "Commit A scrollTop captured on suspend");

  // Switch back to Commits via neutral landing (`landOnNewestCommit` -> `selectCommit(SHA_A)`).
  preview.scrollTop = 0;
  h.setGitHistoryLanding(true);
  await panel.restoreCommitLanding();
  await flushMicrotasks();

  assert.equal(h.detailFetches.length, 1, "Commits revisit makes 0 detail fetches");
  assert.equal(h.comparisonFetches.length, 1, "Commits revisit makes 0 comparison fetches");
  assert.equal(store.active(), entryA, "same SurfaceEntry resumed");
  assert.equal(
    store.active().host.querySelector(".git-commit-stage"),
    stageA,
    "exact .git-commit-stage DOM node preserved",
  );
  assert.equal(preview.scrollTop, 420, "Commit A scrollTop restored on resume");
  assert.equal(handleA.suspendCalls, 1);
  assert.equal(handleA.resumeCalls, 1, "handle.resume() called symmetrically with suspend()");
  assert.equal(handleA.disposeCalls, 0);

  // ── 2. Commit A -> Commit B -> Commit A LRU retention & `stage.dataset.revision` update ──
  h.setGitHistoryLanding(false);
  await internals.selectCommit(SHA_B);
  await flushMicrotasks();

  assert.equal(h.detailFetches.length, 2, "Commit B fetched detail once");
  assert.equal(h.comparisonFetches.length, 2, "Commit B fetched comparison once");
  const entryB = store.active();
  assert.equal(entryB.key, `git:fs:${SHA_B}`);
  assert.equal(preview.scrollTop, 0, "new unretained commit starts at top");
  assert.equal(entryA.tier, "connected-hidden", "Commit A suspended in LRU");
  assert.equal(handleA.suspendCalls, 2);
  const handleB = h.diffHandles[1];
  assert.equal(handleB.revision, SHA_B);

  // Re-select Commit A with an explicit displayRevision (e.g. ref alias) -> 0 fetches!
  await internals.selectCommit(SHA_A, { displayRevision: "main" });
  await flushMicrotasks();

  assert.equal(h.detailFetches.length, 2, "LRU revisit to Commit A makes 0 detail fetches");
  assert.equal(h.comparisonFetches.length, 2, "LRU revisit to Commit A makes 0 comparison fetches");
  assert.equal(store.active(), entryA);
  assert.equal(stageA.dataset.revision, "main", "stage.dataset.revision updated on resume");
  assert.equal(preview.scrollTop, 420, "Commit A scrollTop restored");
  assert.equal(handleA.resumeCalls, 2);
  assert.equal(handleB.suspendCalls, 1, "Commit B suspended cleanly in LRU");
  assert.ok(store.acquire(`git:fs:${SHA_B}`), "Commit B retained in store");

  // ── 3. `/commit/<shaA>/<file>` resume suppresses scroll restore, calls scrollToFile, updates counterpart ──
  await internals.selectCommit(SHA_B);
  await flushMicrotasks();
  preview.scrollTop = 99;
  const counterpartsBeforeFile = h.counterpartCalls.length;
  h.location.pathname = `/commit/${SHA_A}/src/app.py`;
  await panel.restoreCommitLanding();
  await flushMicrotasks();

  assert.equal(h.detailFetches.length, 2, "/commit/<shaA>/<file> resume makes 0 detail fetches");
  assert.equal(
    h.comparisonFetches.length,
    2,
    "/commit/<shaA>/<file> resume makes 0 comparison fetches",
  );
  assert.equal(store.active(), entryA);
  assert.equal(preview.scrollTop, 99, "/commit/<shaA>/<file> suppresses saved scrollTop restore");
  assert.deepEqual(handleA.scrolledFiles, ["src/app.py"], "resume calls handle.scrollToFile(file)");
  assert.equal(h.counterpartCalls.length, counterpartsBeforeFile + 1);
  assert.equal(
    h.counterpartCalls.at(-1).page,
    `/commit/${SHA_A}/src/app.py`,
    "View on GitHub counterpart updated for /commit/<shaA>/<file>",
  );

  // Same-commit file jump while already active updates scrollToFile and counterpart without refetch.
  h.location.pathname = `/commit/${SHA_A}/README.md`;
  await panel.restoreCommitLanding();
  await flushMicrotasks();
  assert.deepEqual(handleA.scrolledFiles, ["src/app.py", "README.md"]);
  assert.equal(h.counterpartCalls.at(-1).page, `/commit/${SHA_A}/README.md`);
  assert.equal(h.detailFetches.length, 2);

  // ── 4. `historyGeneration` advance triggers summary ref revalidation on resume ──
  // Switch to Commit B so Commit A is suspended, then advance historyGeneration under
  // pinned git_revision mode (so Commit A stays retained while historyGeneration advances).
  h.location.pathname = `/commit/${SHA_B}`;
  await internals.selectCommit(SHA_B, { fromRoute: true });
  await flushMicrotasks();
  const updatedCommitA = makeCommit(
    SHA_A,
    "feat: commit A",
    [
      { name: "main", kind: "head", is_head: true, id: SHA_A },
      { name: "v2.0", kind: "tag", is_head: false, id: SHA_A },
    ],
    [SHA_B],
  );
  h.detailsBySha.set(SHA_A, makeDetail(updatedCommitA, ""));
  // Omit Commit A from page 0 so Commit A's refs must be revalidated on resume via fetchCommitDetail!
  h.setCommitsList([
    makeCommit(
      SHA_B,
      "fix: commit B",
      [{ name: "main", kind: "head", is_head: true, id: SHA_B }],
      [SHA_C],
    ),
    makeCommit(SHA_C, "docs: commit C", [], []),
  ]);
  sandbox.METABROWSER_SOURCE_KIND = "git_revision";
  const fetchesBeforeGenAdvance = h.detailFetches.length;
  // Advance historyGeneration via refresh() without local-folder eviction of suspended
  // surfaces by temporarily switching to git_revision mode, then restoring filesystem scope.
  await panel.refresh();
  await flushMicrotasks();
  sandbox.METABROWSER_SOURCE_KIND = "filesystem";
  // Resume Commit A -> its summary.generation lags historyGeneration, triggering revalidateMountedSummary()!
  h.location.pathname = `/commit/${SHA_A}`;
  await internals.selectCommit(SHA_A, { fromRoute: true });
  await flushMicrotasks();

  assert.equal(
    store.active().host.querySelector(".git-commit-stage"),
    stageA,
    "revalidating refs on resume keeps retained .git-commit-stage intact",
  );
  assert.equal(
    h.comparisonFetches.length,
    2,
    "ref revalidation on resume does NOT refetch comparison or rebuild diff",
  );
  assert.ok(
    h.detailFetches.length > fetchesBeforeGenAdvance,
    "historyGeneration advance triggered detail ref revalidation on resume",
  );
  const refsText = stageA.querySelector(".git-commit-refs")?.textContent ?? "";
  assert.ok(refsText.includes("v2.0"), `revalidated refs include new tag v2.0 (got ${refsText})`);

  // Restore full commit list.
  h.setCommitsList([
    updatedCommitA,
    makeCommit(SHA_B, "fix: commit B", [], [SHA_C]),
    makeCommit(SHA_C, "docs: commit C", [], []),
  ]);

  // ── 5. `preferDetached` upgrades to Tier 2 when async rendered Markdown introduces IDs ──
  /** @type {(value: object) => void} */
  let resolveMarkdownC = () => {};
  h.markdownHandlers.set(
    SHA_C,
    () =>
      new Promise((resolve) => {
        resolveMarkdownC = resolve;
      }),
  );
  await internals.selectCommit(SHA_C);
  await flushMicrotasks();

  const entryC = store.active();
  assert.equal(entryC.key, `git:fs:${SHA_C}`);
  assert.equal(
    entryC.preferDetached,
    false,
    "before async Markdown body resolves, preferDetached is false",
  );
  resolveMarkdownC({
    is_repo: true,
    html: '<h2 id="user-content-overview">Overview</h2><p><a href="https://example.com">link</a></p>',
    trailers: "",
    link_base: "https://github.com/example/repo/commit/",
    assets: {},
  });
  await flushMicrotasks();

  assert.equal(
    entryC.preferDetached,
    true,
    "async placeCommitBody upgrades preferDetached to true for heading IDs",
  );
  // Suspend Commit C by switching back to Commit A -> Commit C demotes to Tier 2 detached,
  // and its linkedBodies stay alive until Commit C is actually disposed!
  const disposedBodiesBeforeLeave = h.disposedPreviewRoots.length;
  await internals.selectCommit(SHA_A);
  await flushMicrotasks();

  assert.equal(entryC.tier, "detached", "Markdown/ID commit suspends to Tier 2 detached");
  assert.equal(entryC.host.isConnected, false, "Tier 2 host is detached from DOM");
  assert.equal(
    h.disposedPreviewRoots.length,
    disposedBodiesBeforeLeave,
    "linkedBodies inside retained git: surface are NOT unlinked on leave",
  );

  // ── 6. Manual Refresh on local folder evicts suspended git surfaces & reloads active commit ──
  const handleC = h.diffHandles.find((d) => d.revision === SHA_C);
  assert.ok(handleC, "Commit C mounted a diff handle");
  const detailFetchesBeforeRefresh = h.detailFetches.length;
  const comparisonFetchesBeforeRefresh = h.comparisonFetches.length;
  const diffHandlesBeforeRefresh = h.diffHandles.length;

  await panel.refresh();
  await flushMicrotasks();

  assert.equal(
    store.acquire(`git:fs:${SHA_B}`),
    null,
    "local-folder Refresh evicts suspended Commit B",
  );
  assert.equal(
    store.acquire(`git:fs:${SHA_C}`),
    null,
    "local-folder Refresh evicts suspended Commit C",
  );
  assert.equal(handleB.disposeCalls, 1, "evicted Commit B diff handle disposed once");
  assert.equal(handleC.disposeCalls, 1, "evicted Commit C diff handle disposed once");
  assert.ok(
    h.disposedPreviewRoots.length > disposedBodiesBeforeLeave,
    "Commit C linkedBodies disposed when Commit C entry was evicted",
  );
  assert.equal(
    handleA.disposeCalls,
    1,
    "old active Commit A diff handle disposed after forceReload commit",
  );
  assert.ok(
    h.detailFetches.length > detailFetchesBeforeRefresh,
    "active Commit A refetched detail on local-folder Refresh",
  );
  assert.ok(
    h.comparisonFetches.length > comparisonFetchesBeforeRefresh,
    "active Commit A refetched comparison on local-folder Refresh",
  );
  assert.equal(
    h.diffHandles.length,
    diffHandlesBeforeRefresh + 1,
    "fresh diff handle mounted for reloaded active Commit A",
  );
  assert.notEqual(
    store.active().host.querySelector(".git-commit-stage"),
    stageA,
    "reloaded Commit A committed a fresh stage",
  );

  // ── 7. Scope & trust mismatch evict fail-closed ──
  const activeAfterRefresh = store.active();
  assert.equal(activeAfterRefresh.key, `git:fs:${SHA_A}`);
  sandbox.METABROWSER_SOURCE_PIN = { pin: "deadbeef" };
  await internals.selectCommit(SHA_B);
  await flushMicrotasks();
  assert.equal(
    store.acquire(`git:fs:${SHA_A}`),
    null,
    "scope mismatch evicts prior-scope git surfaces fail-closed",
  );
  assert.equal(store.active().key, `git:git:deadbeef:${SHA_B}`);

  // Trust mode flip evicts prior-trust-mode git surfaces fail-closed.
  sandbox.METABROWSER_SETTINGS.CAPABILITIES.active_content = true;
  await internals.selectCommit(SHA_A);
  await flushMicrotasks();
  assert.equal(
    store.acquire(`git:git:deadbeef:${SHA_B}`),
    null,
    "trustMode mismatch evicts prior-trust git surfaces fail-closed",
  );
  assert.equal(store.active().validator.trustMode, "active");

  // ── 8. refresh-plan.js fallback evicts retained git surfaces when MetabrowserGitPanel is absent ──
  sandbox.METABROWSER_SOURCE_PIN = undefined;
  sandbox.METABROWSER_SETTINGS.CAPABILITIES.active_content = false;
  sandbox.METABROWSER_SOURCE_KIND = "filesystem";
  const savedGitPanel = sandbox.MetabrowserGitPanel;
  sandbox.MetabrowserGitPanel = undefined;
  try {
    assert.ok(store.active()?.tab === "git");
    await sandbox.MetabrowserRefreshPlan.plan().press();
    await flushMicrotasks();
    assert.equal(
      store.active(),
      null,
      "refresh-plan.js evicts retained git surfaces on local folder when MetabrowserGitPanel is absent",
    );
  } finally {
    sandbox.MetabrowserGitPanel = savedGitPanel;
  }

  // ── 9. teardown() evicts all git surfaces ──
  await internals.selectCommit(SHA_A);
  await flushMicrotasks();
  assert.ok(store.acquire(`git:fs:${SHA_A}`), "Commit A retained before teardown");
  internals.teardown();
  assert.equal(store.acquire(`git:fs:${SHA_A}`), null, "teardown() evicts all git surfaces");

  // ── 10. Zero-delay idle warmup (top-5 + HEAD!==commits[0] + hidden DOM) & checkRepoHead dedup/cooldown ──
  {
    const w = createHarness();
    const wPanel = w.sandbox.MetabrowserGitPanel;
    const wInternals = wPanel._internals;
    const SHAS = Array.from({ length: 7 }, (_, i) =>
      `${(i + 1).toString(16)}${(i + 1).toString(16)}`.repeat(20),
    );
    const commits7 = SHAS.map((id, i) =>
      makeCommit(
        id,
        `commit ${i}`,
        i === 2 ? [{ name: "main", kind: "head", is_head: true, id }] : [],
        i + 1 < SHAS.length ? [SHAS[i + 1]] : [],
      ),
    );
    w.setCommitsList(commits7);
    // Deliberately make HEAD (SHAS[2]) differ from commits[0] (SHAS[0]) to verify HEAD !== commits[0] warming!
    w.setHeadRevision(SHAS[2]);
    for (let i = 0; i < SHAS.length; i += 1) {
      w.detailsBySha.set(
        SHAS[i],
        makeDetail(commits7[i], i === 1 ? "Body markdown for commit 1" : ""),
      );
    }

    // Commits tab starts hidden while Files is active and scrolled down.
    w.tabGit.style.display = "none";
    w.treeContent.scrollTop = 320;
    const scheduled = [];
    w.sandbox.metabrowser.whenIdle = (cb, opts) => {
      const rec = { cb, opts, canceled: false };
      scheduled.push(rec);
      return () => {
        rec.canceled = true;
      };
    };

    await wPanel.init();
    assert.equal(w.repoFetches, 1, "init() performs 1 /api/git/repo read");
    assert.equal(scheduled.length, 1, "idle warmup scheduled on init");
    assert.equal(scheduled[0].opts.timeout, 2000, "initial pre-settle timeout is 2000ms");

    // Dispatching metabrowser:first-view-settled reschedules warmup to fast 200ms timeout.
    w.sandbox.dispatchEvent(new w.sandbox.CustomEvent("metabrowser:first-view-settled"));
    assert.equal(scheduled[0].canceled, true, "first-view-settled cancels slow 2000ms idle timer");
    assert.equal(scheduled.length, 2, "first-view-settled schedules fast warmup");
    assert.equal(scheduled[1].opts.timeout, 200, "post-settle idle warmup uses 200ms timeout");

    // Run idle warmup while Commits tab stays hidden, draining `mb.whenIdle` yields between entries.
    let nextIdleIdx = 1;
    for (let guard = 0; guard < 20; guard += 1) {
      let ran = false;
      while (nextIdleIdx < scheduled.length) {
        const rec = scheduled[nextIdleIdx];
        nextIdleIdx += 1;
        if (!rec.canceled) {
          rec.cb();
          ran = true;
        }
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
      if (!ran && nextIdleIdx >= scheduled.length) {
        break;
      }
    }
    assert.ok(
      scheduled.length > 2,
      "warmCommitsSequentially yields between entries via mb.whenIdle",
    );

    assert.ok(w.assetLoads.includes("sdk-views"), "idle warmup preloads sdk-views");
    assert.ok(w.assetLoads.includes("inert-html"), "idle warmup preloads inert-html");
    assert.ok(
      w.tabGit.querySelector(".git-graph-list"),
      "idle warmup pre-renders hidden #tab-git commit list DOM",
    );
    assert.equal(
      w.tabGit.querySelectorAll(".git-graph-row").length,
      7,
      "idle warmup pre-renders commit rows into hidden #tab-git",
    );
    assert.equal(
      w.treeContent.scrollTop,
      320,
      "hidden #tab-git pre-render never mutates Files' shared scroller offset",
    );
    assert.equal(
      w.store.active(),
      null,
      "hidden idle warmup never mutates or steals #preview-pane",
    );

    // Top 5 commits (SHAS[0..4]) must ALL be warmed (including SHAS[0] even though HEAD was SHAS[2]!).
    const warmedDetails = new Set(
      w.detailFetches.map((f) => f.path.slice("/api/git/commit/".length)),
    );
    const warmedComps = new Set(w.comparisonFetches.map((f) => f.revision));
    const warmedSizes = new Set(w.sizeFetches.map((f) => f.revision));
    const warmedPreloads = new Set(w.preloadChangesCalls.map((t) => t?.revision));
    for (let i = 0; i < 5; i += 1) {
      assert.ok(warmedDetails.has(SHAS[i]), `top-5 warmup fetched detail for commits[${i}]`);
      assert.ok(warmedComps.has(SHAS[i]), `top-5 warmup fetched comparison for commits[${i}]`);
      assert.ok(warmedSizes.has(SHAS[i]), `top-5 warmup fetched size for commits[${i}]`);
      assert.ok(
        warmedPreloads.has(SHAS[i]),
        `top-5 warmup called preloadChanges for commits[${i}]`,
      );
    }
    assert.ok(
      w.preloadChangesCalls.some((call) => call.revision === SHAS[1] && call.signal !== undefined),
      "warmCommitInBackground passes optional AbortSignal to preloadChanges",
    );
    assert.ok(
      w.markdownFetches.some((f) => f.revision === SHAS[1]),
      "top-5 warmup prefetched commit body Markdown for commits[1]",
    );
    assert.ok(!warmedDetails.has(SHAS[5]), "top-5 warmup stopped before commits[5]");

    // Clicking Commits within <5000ms cooldown triggers BOTH onShow() AND restoreCommitLanding()
    // with ZERO extra /api/git/repo, detail, comparison, size, or markdown requests!
    const repoBeforeClick = w.repoFetches;
    const detailsBeforeClick = w.detailFetches.length;
    const compsBeforeClick = w.comparisonFetches.length;
    w.tabGit.style.display = "";
    w.setGitHistoryLanding(true);
    w.getRegisteredPanel().onShow();
    await wPanel.restoreCommitLanding();
    await flushMicrotasks();

    assert.equal(
      w.repoFetches,
      repoBeforeClick,
      "checkRepoHead cooldown suppresses redundant /api/git/repo within 5000ms",
    );
    assert.equal(
      w.detailFetches.length,
      detailsBeforeClick,
      "first Commits click lands on commits[0] with 0 detail fetches",
    );
    assert.equal(
      w.comparisonFetches.length,
      compsBeforeClick,
      "first Commits click lands on commits[0] with 0 comparison fetches",
    );
    assert.equal(
      w.store.active()?.key,
      `git:fs:${SHAS[0]}`,
      "landed on commits[0] (not HEAD SHAS[2])",
    );

    // Clicking commits[1..3] also makes 0 detail and 0 comparison fetches!
    w.setGitHistoryLanding(false);
    for (let i = 1; i <= 3; i += 1) {
      await wInternals.selectCommit(SHAS[i]);
      await flushMicrotasks();
    }
    assert.equal(
      w.detailFetches.length,
      detailsBeforeClick,
      "selecting warmed commits[1..3] makes 0 detail fetches",
    );
    assert.equal(
      w.comparisonFetches.length,
      compsBeforeClick,
      "selecting warmed commits[1..3] makes 0 comparison fetches",
    );

    // Selecting commits[4] schedules idle warming for uncached neighbor commits[5]!
    const idleCountBeforeRow4 = scheduled.length;
    await wInternals.selectCommit(SHAS[4]);
    await flushMicrotasks();
    assert.equal(
      scheduled.length,
      idleCountBeforeRow4 + 1,
      "selecting row 4 schedules adjacent warmup",
    );
    scheduled.at(-1).cb();
    for (let turn = 0; turn < 6; turn += 1) {
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assert.ok(
      w.detailFetches.some((f) => f.path.endsWith(SHAS[5])),
      "adjacent idle warmup warmed neighbor commits[5]",
    );

    // After cooldown expires (>= 5000ms), concurrent onShow() + restoreCommitLanding()
    // coalesce onto ONE in-flight /api/git/repo request!
    w.advanceTime(5001);
    let releaseRepo = () => {};
    w.setRepoFetchHandler(
      () =>
        new Promise((resolve) => {
          releaseRepo = () =>
            resolve({
              is_repo: true,
              head: { revision: SHAS[2], ref: "main", unborn: false },
            });
        }),
    );
    const repoBeforeDedup = w.repoFetches;
    w.setGitHistoryLanding(true);
    w.getRegisteredPanel().onShow();
    const landingPromise = wPanel.restoreCommitLanding();
    await flushMicrotasks();
    assert.equal(
      w.repoFetches,
      repoBeforeDedup + 1,
      "concurrent onShow() + restoreCommitLanding() deduplicate onto 1 in-flight /api/git/repo",
    );
    releaseRepo();
    await landingPromise;
    await flushMicrotasks();
    w.setRepoFetchHandler(null);

    // Explicit panel.refresh() bypasses the 5000ms cooldown and always reads /api/git/repo fresh!
    const repoBeforeManualRefresh = w.repoFetches;
    await wPanel.refresh();
    await flushMicrotasks();
    assert.equal(
      w.repoFetches,
      repoBeforeManualRefresh + 1,
      "explicit refresh() bypasses checkRepoHead cooldown and reads /api/git/repo fresh",
    );

    wInternals.teardown();
  }

  // ── 11. B1: Hidden `renderVirtualRows()` unchanged-range fast path preserves #tree-content.scrollTop ──
  {
    const b1 = createHarness();
    const b1Panel = b1.sandbox.MetabrowserGitPanel;
    const b1Internals = b1Panel._internals;
    await b1Panel.init();
    b1.setGitHistoryLanding(true);
    await b1Panel.restoreCommitLanding();
    await flushMicrotasks();

    // Switch to Files and scroll #tree-content down; Commits tab is now hidden behind Files.
    b1.tabGit.style.display = "none";
    b1.treeContent.scrollTop = 415;
    // Trigger renderVirtualRows() on the unchanged range fast path while Commits is hidden.
    b1Internals.renderVirtualRows();
    assert.equal(
      b1.treeContent.scrollTop,
      415,
      "B1: hidden renderVirtualRows() unchanged-range fast path never resets #tree-content.scrollTop",
    );
    b1Internals.teardown();
  }

  // ── 12. B5: Local-folder refresh() early-return clears detail, body & comparison caches ──
  {
    const b5 = createHarness();
    const b5Panel = b5.sandbox.MetabrowserGitPanel;
    const b5Internals = b5Panel._internals;
    b5.markdownHandlers.set(SHA_C, async () => ({
      is_repo: true,
      html: "<p>Initial body</p>",
      trailers: "",
      link_base: "https://github.com/example/repo/commit/",
      assets: {},
    }));
    await b5Panel.init();
    await b5Internals.selectCommit(SHA_C);
    await new Promise((resolve) => setTimeout(resolve, 0));
    await flushMicrotasks();

    assert.equal(b5Internals.stateForTests().rowCount, 0, "history rows not yet loaded");
    assert.equal(b5.detailFetches.length, 1);
    assert.equal(b5.comparisonFetches.length, 1);
    assert.equal(b5.markdownFetches.length, 1);
    assert.equal(b5Internals.comparisonCacheStats().entries, 1);

    await b5Panel.refresh();
    await new Promise((resolve) => setTimeout(resolve, 0));
    await flushMicrotasks();

    assert.equal(
      b5.detailFetches.length,
      2,
      "B5: refresh() early-return cleared detailCache before forceReload",
    );
    assert.equal(
      b5.comparisonFetches.length,
      2,
      "B5: refresh() early-return cleared comparisonCache before forceReload",
    );
    assert.equal(
      b5.markdownFetches.length,
      2,
      "B5: refresh() early-return cleared bodyCache before forceReload",
    );
    b5Internals.teardown();
  }

  // ── 13. C2: comparisonInFlight zero-gap handoff & shared prepareRevision joining warmup ──
  {
    const c2 = createHarness();
    const c2Panel = c2.sandbox.MetabrowserGitPanel;
    const c2Internals = c2Panel._internals;
    await c2Panel.init();

    // Part A: Zero-gap handoff between promise resolution and setTimeout(0) keepComparison.
    /** @type {(value: object) => void} */
    let releaseA = () => {};
    c2.comparisonHandlers.set(
      SHA_A,
      () =>
        new Promise((resolve) => {
          releaseA = resolve;
        }),
    );
    const prep1 = c2Internals.prepareRevision(SHA_A, true);
    assert.equal(c2.comparisonFetches.length, 1, "C2: hover starts 1 comparison fetch");
    releaseA({ revision: SHA_A, files: [] });
    // Wait for microtask resolution ONLY (before setTimeout(0) runs keepComparison).
    await prep1.comparison;
    const prep2 = c2Internals.beginDiffPreparation(SHA_A, null);
    await prep2.comparison;
    assert.equal(
      c2.comparisonFetches.length,
      1,
      "C2: concurrent caller after microtask resolution joins flight with 0 duplicate fetches",
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(c2Internals.comparisonCacheStats().entries, 1, "C2: kept in cache after tick");

    // Part B: Clicking a commit whose background warmup comparison fetch is in flight joins it
    // without aborting when warmup is preempted, issuing 0 duplicate comparison fetches.
    /** @type {(value: object) => void} */
    let releaseB = () => {};
    c2.comparisonHandlers.set(
      SHA_B,
      (fetchOpts) =>
        new Promise((resolve, reject) => {
          fetchOpts?.signal?.addEventListener(
            "abort",
            () => reject(new Error("aborted shared fetch")),
            { once: true },
          );
          releaseB = resolve;
        }),
    );
    const scheduled = [];
    c2.sandbox.metabrowser.whenIdle = (cb, opts) => {
      const rec = { cb, opts, canceled: false };
      scheduled.push(rec);
      return () => {
        rec.canceled = true;
      };
    };
    c2.tabGit.style.display = "none";
    c2.setGitHistoryLanding(false);
    // Load page 0 so scheduleTopCommitsWarmup warms SHA_B in the background.
    await c2Internals.loadNextPage(true);
    await flushMicrotasks();
    const warmupRec = scheduled.find((r) => !r.canceled);
    assert.ok(warmupRec, "C2: top commits warmup scheduled");
    warmupRec.cb();
    await flushMicrotasks();

    const compsForB = () => c2.comparisonFetches.filter((f) => f.revision === SHA_B);
    assert.equal(compsForB().length, 1, "C2: background warmup started 1 comparison fetch for B");
    assert.equal(compsForB()[0].signal?.aborted, false);

    // User clicks SHA_B while warmup fetch is still in flight: selectCommit joins the shared
    // flight and preempts the warmup loop without cancelling the shared fetch!
    c2.tabGit.style.display = "";
    const selectingB = c2Internals.selectCommit(SHA_B);
    await flushMicrotasks();
    assert.equal(
      compsForB().length,
      1,
      "C2: selectCommit joined in-flight warmup comparison with 0 duplicate fetches",
    );
    assert.equal(
      compsForB()[0].signal?.aborted,
      false,
      "C2: preempting warmup did not abort shared comparison fetch joined by selectCommit",
    );
    releaseB({ revision: SHA_B, files: [{ path: "src/b.py" }] });
    await selectingB;
    await flushMicrotasks();
    assert.equal(c2.store.active()?.key, `git:fs:${SHA_B}`, "C2: joined commit mounted cleanly");
    c2Internals.teardown();
  }

  // ── 14. C3: Warmup visibility pause, failure retry, preemption, & HEAD eviction protection ──
  {
    const c3 = createHarness({
      settings: { GIT_COMPARISON_CACHE_BYTES: 4000 },
    });
    const c3Panel = c3.sandbox.MetabrowserGitPanel;
    const c3Internals = c3Panel._internals;
    const SHAS = Array.from({ length: 6 }, (_, i) =>
      `${(i + 10).toString(16)}${(i + 10).toString(16)}`.repeat(20),
    );
    const commits6 = SHAS.map((id, i) =>
      makeCommit(
        id,
        `c3 commit ${i}`,
        i === 0 ? [{ name: "main", kind: "head", is_head: true, id }] : [],
        i + 1 < SHAS.length ? [SHAS[i + 1]] : [],
      ),
    );
    c3.setCommitsList(commits6);
    c3.setHeadRevision(SHAS[0]);
    for (let i = 0; i < SHAS.length; i += 1) {
      c3.detailsBySha.set(SHAS[i], makeDetail(commits6[i], ""));
    }

    const scheduled = [];
    c3.sandbox.metabrowser.whenIdle = (cb, opts) => {
      const rec = { cb, opts, canceled: false };
      scheduled.push(rec);
      return () => {
        rec.canceled = true;
      };
    };

    // Part A: document.hidden === true skips idle warmup.
    c3.tabGit.style.display = "none";
    c3.document.hidden = true;
    await c3Panel.init();
    scheduled.at(-1).cb();
    await flushMicrotasks();
    assert.equal(
      c3.detailFetches.length,
      0,
      "C3: document.hidden === true skips background idle warmup",
    );
    c3.document.hidden = false;

    // Part B: Failed warmup revision is NOT permanently latched and retries after cooldown.
    let failFirstB = true;
    c3.comparisonHandlers.set(SHAS[1], async () => {
      if (failFirstB) {
        failFirstB = false;
        throw new Error("transient comparison failure");
      }
      return { revision: SHAS[1], padding: "x".repeat(400) };
    });
    // Make HEAD and neighbor payloads ~900 bytes each under 4000-byte cache so >3 entries
    // would exceed 75% (3000 bytes) and trigger eviction protection!
    for (const rev of [SHAS[0], SHAS[2], SHAS[3], SHAS[4], SHAS[5]]) {
      c3.comparisonHandlers.set(rev, async () => ({
        revision: rev,
        padding: "p".repeat(880),
      }));
    }

    c3.tabGit.style.display = "";
    await c3Internals.loadNextPage(true);
    await flushMicrotasks();
    // Select HEAD so HEAD is cached and protected.
    await c3Internals.selectCommit(SHAS[0]);
    await new Promise((resolve) => setTimeout(resolve, 0));
    await flushMicrotasks();

    // Drain idle warmup for neighbors (SHAS[1..4]); SHAS[1] fails transiently, and cache
    // stops warming before evicting HEAD (SHAS[0])!
    let idx = 0;
    for (let guard = 0; guard < 16; guard += 1) {
      while (idx < scheduled.length) {
        const rec = scheduled[idx];
        idx += 1;
        if (!rec.canceled) {
          rec.cb();
        }
      }
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    assert.ok(
      c3Internals.comparisonCacheStats().keys.includes(`revision=${SHAS[0]}`),
      "C3: neighbor warmup never evicts HEAD from comparisonCache",
    );

    // Advance past WARMUP_RETRY_COOLDOWN_MS and clear comparison cache pressure so SHAS[1] retries!
    c3.advanceTime(30_001);
    c3Internals.clearComparisonCache();
    const bCompsBeforeRetry = c3.comparisonFetches.filter((f) => f.revision === SHAS[1]).length;
    await c3Internals.selectCommit(SHAS[0]);
    await new Promise((resolve) => setTimeout(resolve, 0));
    while (idx < scheduled.length) {
      const rec = scheduled[idx];
      idx += 1;
      if (!rec.canceled) {
        rec.cb();
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 0));
    await flushMicrotasks();
    const bCompsAfterRetry = c3.comparisonFetches.filter((f) => f.revision === SHAS[1]).length;
    assert.equal(
      bCompsAfterRetry,
      bCompsBeforeRetry + 1,
      "C3: failed revision is not permanently latched and retries after cooldown",
    );
    c3Internals.teardown();
  }

  // ── 15. A5 + C1: Post-mount async diff markdown/SVG IDs demote to Tier 2 on suspend() ──
  {
    const a5 = createHarness();
    const a5Panel = a5.sandbox.MetabrowserGitPanel;
    const a5Internals = a5Panel._internals;
    await a5Panel.init();
    await a5Internals.selectCommit(SHA_A);
    await flushMicrotasks();

    const entryA = a5.store.active();
    assert.equal(entryA.preferDetached, false, "A5: plain commit starts with preferDetached=false");
    // Simulate async diff markdown hydration inserting a `.diff-markdown` heading ID after commit().
    const mdBlock = element(a5.document, "div", { class: "diff-markdown" });
    const heading = element(a5.document, "h2", { id: "diff-md-heading" });
    heading.textContent = "Rendered Diff Doc";
    mdBlock.appendChild(heading);
    entryA.host.querySelector(".diff-view-root").appendChild(mdBlock);

    // Switching away triggers lifecycle.suspend(), which scans host and calls updateEntryMeta!
    await a5Internals.selectCommit(SHA_B);
    await flushMicrotasks();

    assert.equal(
      entryA.preferDetached,
      true,
      "A5+C1: suspend() detects post-mount .diff-markdown [id] and upgrades preferDetached",
    );
    assert.equal(
      entryA.tier,
      "detached",
      "A5+C1: commit with post-mount .diff-markdown [id] demotes safely to Tier 2 detached",
    );
    assert.equal(entryA.host.isConnected, false, "A5+C1: Tier 2 host is detached from DOM");
    a5Internals.teardown();
  }

  process.stdout.write("OK git surface retention\n");
}

runAllScenarios().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
