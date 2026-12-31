// Exact browserless integration session for file and folder surface retention.
//
// Runs the production modules (`navigation.js`, `view-state.js`, `surface-store.js`,
// `view-composition.js`, `main-tabs.js`) together with the verbatim `app.js` shell
// functions (`selectFile`, `renderFile`, `suspendMainTabPreview`, `clearSurfacePins`,
// `invalidateFilePreviews`, `clearBrowserFileCache`, `renderPreviewNode`, `openHomeRoot`,
// etc.) over `key-reveal-dom.js`.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const { FakeDocument, FakeElement, element } = require("./key-reveal-dom.js");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const appSource = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");

/** @param {RegExp} pattern @param {string} label */
function appDeclaration(pattern, label) {
  const match = appSource.match(pattern);
  if (!match) {
    throw new Error(`app.js ${label} is not extractable`);
  }
  return match[0];
}

const SHELL_FUNCTIONS = [
  "esc",
  "queryHtml",
  "queryHtmlAll",
  "filePerfMeta",
  "previewErrorHtml",
  "responseErrorDetail",
  "responseErrorSummary",
  "boundMapSize",
  "activePreviewRoot",
  "getSurfaceStore",
  "ensureSavedGitHubDataSubscription",
  "mountUnmanagedPreviewHost",
  "clearSurfacePins",
  "cancelPendingFilePreviewStage",
  "clearPreviewNavigationState",
  "claimPreview",
  "isPreviewClaimCurrent",
  "previewPlaceholderHtml",
  "beginPreviewNavigation",
  "endPreviewNavigation",
  "isGitHistoryLanding",
  "suspendMainTabPreview",
  "attachMainTabs",
  "openHomeRoot",
  "disposeRetainedPullPage",
  "finishRetainedPullPage",
  "startPreviewAtTop",
  "renderPreviewHtml",
  "renderPreviewNode",
  "fileSelectionFailureOutcome",
  "beginViewCompositionLoad",
  "selectFile",
  "textChunkRequestOwnsPreview",
  "loadMoreCurrentText",
  "openedFileOutcome",
  "renderFile",
  "showPreviewTab",
  "selectPreviewTab",
  "addressedView",
  "applyNavigationTarget",
  "deliverNavigationFragment",
  "closeLiveStream",
  "maybeOpenLiveStream",
  "openLiveStream",
  "scopedEventSource",
  "appendLiveEvents",
  "_mirrorActiveFromFsEntry",
  "invalidateFilePreviews",
  "clearBrowserFileCache",
];

const shellSource = [
  appDeclaration(/^var previewPane = [^\n]*;$/m, "preview pane"),
  appDeclaration(/^var pendingFilePreviewStageCleanup = null;$/m, "pending stage cleanup"),
  appDeclaration(/^var surfaceStore = null;$/m, "surface store"),
  appDeclaration(/^var savedGitHubDataSubscribed = false;$/m, "saved GitHub data flag"),
  appDeclaration(/^var mainTabs = null;$/m, "main tabs"),
  appDeclaration(/^var mainTabIntent = 0;$/m, "main tab intent"),
  appDeclaration(/^var pullHistoryGeneration = 0;$/m, "pull history generation"),
  appDeclaration(/^var pullPageHost = null;$/m, "pull page host"),
  appDeclaration(/^var issuePageHost = null;$/m, "issue page host"),
  appDeclaration(/^var retainedPullPageDispose = null;$/m, "retained pull page dispose"),
  appDeclaration(/^var textChunkLoadClaim = null;$/m, "chunk load"),
  appDeclaration(/^var filePreviewClaim = null;$/m, "file preview claim"),
  appDeclaration(/^var pendingFileSelection = null;$/m, "pending selection"),
  appDeclaration(/^var shellKeymap = null;$/m, "shell keymap"),
  appDeclaration(/^var treeKeyboard = null;$/m, "tree keyboard"),
  appDeclaration(/^var navScrollShadowUpdate = null;$/m, "nav scroll shadow"),
  appDeclaration(/^var loadingIndicatorTimer = null;$/m, "loading timer"),
  appDeclaration(/^var selectFileAbortController = null;$/m, "selectFile abort controller"),
  appDeclaration(/^var LOADING_INDICATOR_DELAY_MS = \d+;$/m, "loading delay"),
  ...SHELL_FUNCTIONS.map((name) =>
    appDeclaration(
      new RegExp(`^(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?^\\}`, "m"),
      `function ${name}`,
    ),
  ),
].join("\n\n");

function createShell(fetchHandler) {
  const document = new FakeDocument();
  const navBar = element(document, "div", { class: "nav-tab-bar" });
  const filesBtn = element(document, "button", {
    class: "tab-btn active",
    "data-tab": "files",
    "aria-selected": "true",
  });
  const pullsBtn = element(document, "button", {
    class: "tab-btn",
    "data-tab": "pulls",
    "aria-selected": "false",
  });
  navBar.append(filesBtn, pullsBtn);
  const treeContent = element(document, "div", { id: "tree-content" });
  treeContent.scrollTop = 0;
  treeContent.append(
    element(document, "div", { id: "tab-files", "data-tab-content": "files" }),
    element(document, "div", { id: "tab-pulls", "data-tab-content": "pulls" }),
  );
  const preview = element(document, "div", { class: "preview-pane", id: "preview-pane" });
  preview.scrollTop = 0;
  document.body.append(navBar, treeContent, preview);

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

  const listeners = new Map();
  /** @type {Array<{path: string, ifNoneMatch: string | null}>} */
  const requests = [];
  /** @type {Array<string>} */
  const lifecycleEvents = [];
  /** @type {Record<string, number>} */
  const renderCounts = {};
  const mathRefreshCalls = [];
  const folderSubCalls = [];
  const surfaceActivatedHosts = [];
  /** @type {Array<() => void>} */
  const savedGitHubDataListeners = [];
  /** @type {(() => void) | null} */
  let resolveAsyncLazyTab = null;

  const renderers = {
    markdown: {
      rendered: {
        render(container, ctx) {
          const key = `md:rendered:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.innerHTML = `<article class="kpress-doc"><span class="kpress-math-render">x</span>${ctx.path}#${renderCounts[key]}</article>`;
          const deps = new Set(ctx.raw.embedded_paths ?? []);
          return {
            dependentPaths: deps,
            preferDetached: true,
            suspend: () => {
              // D7: selectTab() must suspend outgoing panels BEFORE adding `.view-tab-panel-hidden`.
              assert.equal(
                container.classList.contains("view-tab-panel-hidden"),
                false,
                `D7: ${key} suspended before .view-tab-panel-hidden was applied`,
              );
              lifecycleEvents.push(`suspend:${key}`);
            },
            resume: () => lifecycleEvents.push(`resume:${key}`),
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
      source: {
        render(container, ctx) {
          const key = `md:source:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `src:${ctx.path}#${renderCounts[key]}`;
          return {
            suspend: () => {
              // D7: selectTab() must suspend outgoing panels BEFORE adding `.view-tab-panel-hidden`.
              assert.equal(
                container.classList.contains("view-tab-panel-hidden"),
                false,
                `D7: ${key} suspended before .view-tab-panel-hidden was applied`,
              );
              lifecycleEvents.push(`suspend:${key}`);
            },
            resume: () => lifecycleEvents.push(`resume:${key}`),
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
    },
    text: {
      source: {
        render(container, ctx) {
          const key = `text:source:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `${ctx.raw.content ?? ctx.path}#${renderCounts[key]}`;
          return {
            suspend: () => {
              // D7: selectTab() must suspend outgoing panels BEFORE adding `.view-tab-panel-hidden`.
              assert.equal(
                container.classList.contains("view-tab-panel-hidden"),
                false,
                `D7: ${key} suspended before .view-tab-panel-hidden was applied`,
              );
              lifecycleEvents.push(`suspend:${key}`);
            },
            resume: () => lifecycleEvents.push(`resume:${key}`),
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
    },
    folder: {
      overview: {
        render(container, ctx) {
          const key = `folder:overview:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `folder:${ctx.path}#${renderCounts[key]}`;
          return {
            suspend: () => {
              // D7: selectTab() must suspend outgoing panels BEFORE adding `.view-tab-panel-hidden`.
              assert.equal(
                container.classList.contains("view-tab-panel-hidden"),
                false,
                `D7: ${key} suspended before .view-tab-panel-hidden was applied`,
              );
              lifecycleEvents.push(`suspend:${key}`);
            },
            resume: () => lifecycleEvents.push(`resume:${key}`),
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
      treemap: {
        render(container, ctx) {
          const key = `folder:treemap:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `treemap:${ctx.path}#${renderCounts[key]}`;
          return {
            suspend: () => {
              // D7: selectTab() must suspend outgoing panels BEFORE adding `.view-tab-panel-hidden`.
              assert.equal(
                container.classList.contains("view-tab-panel-hidden"),
                false,
                `D7: ${key} suspended before .view-tab-panel-hidden was applied`,
              );
              lifecycleEvents.push(`suspend:${key}`);
            },
            resume: () => lifecycleEvents.push(`resume:${key}`),
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
      asyncLazy: {
        render(container, ctx) {
          const key = `folder:asyncLazy:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          return new Promise((resolve) => {
            resolveAsyncLazyTab = () => {
              container.textContent = `asyncLazy:${ctx.path}#${renderCounts[key]}`;
              resolve({
                preferDetached: true,
                dependentPaths: new Set(["docs/async-dep.png"]),
                suspend: () => lifecycleEvents.push(`suspend:${key}`),
                resume: () => lifecycleEvents.push(`resume:${key}`),
                dispose: () => lifecycleEvents.push(`dispose:${key}`),
              });
            };
          });
        },
      },
    },
    pdf: {
      preview: {
        render(container, ctx) {
          const key = `pdf:preview:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `pdf:${ctx.path}#${renderCounts[key]}`;
          return {
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
    },
    html: {
      preview: {
        render(container, ctx) {
          const key = `html:preview:${ctx.path}`;
          renderCounts[key] = (renderCounts[key] ?? 0) + 1;
          container.textContent = `html:${ctx.path}#${renderCounts[key]}`;
          return {
            dispose: () => lifecycleEvents.push(`dispose:${key}`),
          };
        },
      },
    },
  };

  let currentRouteTarget = { path: "", query: "", fragment: "" };
  const fileCache = new Map();
  const fileETags = new Map();
  const activeFiles = new Map();
  const fileStore = new Map();
  let currentPath = "";
  let hoverPrefetchPath = null;

  const sandbox = {
    AbortController,
    Array,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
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
    METABROWSER_SETTINGS: { CAPABILITIES: { active_content: false, mutations: false } },
    MetabrowserPageLabels: {
      addressChanged() {},
      surfaceActivated(host) {
        surfaceActivatedHosts.push(host?.dataset?.surfaceKey ?? "unmanaged");
      },
    },
    _perf: {
      measure: (_name, fn) => fn(),
      measureAsync: (_name, fn) => fn(),
    },
    CACHE_MAX: 30,
    ETAG_REVALIDATE_MAX: 512,
    activeFiles,
    fileCache,
    fileETags,
    fileStore,
    get currentPath() {
      return currentPath;
    },
    set currentPath(v) {
      currentPath = v;
    },
    get hoverPrefetchPath() {
      return hoverPrefetchPath;
    },
    set hoverPrefetchPath(v) {
      hoverPrefetchPath = v;
    },
    cachePut: (map, key, value) => map.set(key, value),
    evictFileCacheMetadata() {},
    currentLiveStream: null,
    textChunkNextBytes: 256,
    MetabrowserAssets: { ensureAsset: async () => {} },
    pageConnections: null,
    refreshActivityBadge() {},
    resetTextChunkGrowth() {},
    settleHoverPrefetchForSelection: async () => {},
    knownFileCatalog: null,
    responsePerfMeta: () => ({}),
    measureNextPaint: async () => {},
    scheduleHighlightCode() {},
    animatePreviewContentArrival() {},
    startFolderHeaderSubscription(p) {
      folderSubCalls.push(`start:${p}`);
    },
    stopFolderHeaderSubscription() {
      folderSubCalls.push("stop");
    },
    isGitRevisionSource: () => false,
    isPullAddress: (pathname) => pathname === "/pulls" || /^\/(pull|stack)\//.test(pathname),
    resumeRootSummaryRefresh() {},
    closeFilterMenu() {},
    resetFilesTab() {},
    revealFileRow: async () => true,
    revealAddressedItem: async () => true,
    formatSize: (n) => `${n} B`,
    viewHeaderBuilders: () => ({
      renderFolderHeader: (data) => `<div class="view-header folder-header">${data.path}</div>`,
      renderFileHeader: (data) => `<div class="view-header">${data.path}</div>`,
    }),
    metabrowser: {
      registerView() {},
      ensureKindAssets: async () => {},
      fetchPluginData: null,
      folderContext: { seed() {} },
      getRegisteredView: (kind, viewId) => renderers[kind]?.[viewId] ?? null,
      kpressInitMath(root, opts) {
        mathRefreshCalls.push({ root, force: Boolean(opts?.force) });
      },
      savedGitHubData: {
        subscribe(fn) {
          savedGitHubDataListeners.push(fn);
          return () => {};
        },
      },
    },
    navigationController: {
      current: () => currentRouteTarget,
      canonicalizePath() {},
      async restore() {
        if (location.pathname === "/pulls") {
          const claim = sandbox.claimPreview("pull-request");
          const pullNode = element(document, "section", { class: "pull-request-list-host" });
          pullNode.textContent = "Pull requests";
          sandbox.renderPreviewNode(pullNode, claim);
          return;
        }
        const parsed = sandbox.MetabrowserNavigationRoute.parse(
          location.pathname,
          location.search,
          location.hash,
        );
        currentRouteTarget = parsed ?? { path: "", query: "", fragment: "" };
        const p = (parsed?.path ?? "").replace(/\/$/, "");
        await sandbox.selectFile(p);
      },
    },
    async navigateToPath(p) {
      const href = sandbox.MetabrowserNavigationRoute.href({ path: p });
      history.pushState(null, "", href);
      currentRouteTarget = { path: p, query: "", fragment: "" };
      return sandbox.selectFile(p.replace(/\/$/, ""));
    },
    loadViewComposition: async () =>
      Object.freeze({ composition: sandbox.MetabrowserViewComposition }),
    fetch: async (url, init = {}) => {
      const parsed = new URL(String(url), "http://localhost");
      const reqPath = parsed.searchParams.get("path") ?? "";
      const ifNoneMatch = init.headers?.["if-none-match"] ?? null;
      requests.push({ path: reqPath, ifNoneMatch });
      return fetchHandler(reqPath, ifNoneMatch);
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  for (const script of [
    "navigation.js",
    "view-state.js",
    "surface-store.js",
    "view-composition.js",
    "main-tabs.js",
  ]) {
    const scriptPath = path.join(staticDir, script);
    vm.runInContext(fs.readFileSync(scriptPath, "utf8"), sandbox, { filename: scriptPath });
  }
  sandbox.fileNeedsRevalidate =
    sandbox.MetabrowserNavigationRoute.createFileRevalidationTracker(64);
  vm.runInContext(shellSource, sandbox, { filename: path.join(staticDir, "app.js") });

  // Mirror app.js's global listener for metabrowser:file-cache-cleared
  sandbox.addEventListener("metabrowser:file-cache-cleared", (event) => {
    sandbox.getSurfaceStore()?.handleCacheCleared(event.detail);
  });

  const tabs = sandbox.attachMainTabs();
  tabs.register({ id: "pulls", label: "Pulls", onFirstShow: null });

  return {
    sandbox,
    document,
    preview,
    location,
    history,
    tabs,
    requests,
    lifecycleEvents,
    renderCounts,
    mathRefreshCalls,
    folderSubCalls,
    surfaceActivatedHosts,
    fireSavedGitHubDataReset() {
      for (const fn of savedGitHubDataListeners) {
        fn();
      }
    },
    resolvePendingAsyncLazyTab() {
      const fn = resolveAsyncLazyTab;
      resolveAsyncLazyTab = null;
      assert.ok(fn, "expected a pending async lazy tab render");
      fn();
    },
    setRouteTarget(target) {
      currentRouteTarget = target;
      location.pathname = sandbox.MetabrowserNavigationRoute.href(target).split(/[?#]/)[0];
      location.hash = target.fragment ? `#${target.fragment}` : "";
    },
  };
}

function makeResponse(status, body, etag = null) {
  return {
    status,
    ok: status >= 200 && status < 300,
    headers: { get: (name) => (name.toLowerCase() === "etag" ? etag : null) },
    json: async () => body,
    text: async () => JSON.stringify(body),
  };
}

async function pendingDocumentDestinations() {
  const results = [];
  for (const [initial, latest, expected] of [
    ["L1", "install", "rendered"],
    ["install", "L1", "source"],
  ]) {
    for (const hold of ["response", "assets"]) {
      const gate = Promise.withResolvers();
      const entered = Promise.withResolvers();
      const file = "guide.md";
      const { sandbox, requests, renderCounts, location } = createShell(async () => {
        if (hold === "response") {
          entered.resolve();
          await gate.promise;
        }
        return makeResponse(200, {
          path: file,
          kind: "markdown",
          content: "# Install",
          views: [
            { id: "source", label: "Source" },
            { id: "rendered", label: "Document", default: true },
          ],
        });
      });
      if (hold === "assets") {
        sandbox.metabrowser.ensureKindAssets = () => {
          entered.resolve();
          return gate.promise;
        };
      }
      const sdkViews = path.join(staticDir, "plugin-sdk-views.js");
      vm.runInContext(fs.readFileSync(sdkViews, "utf8"), sandbox, { filename: sdkViews });
      const controller = sandbox.MetabrowserNavigationRoute.createController({
        apply: sandbox.applyNavigationTarget,
      });
      sandbox.navigationController = controller;
      const store = sandbox.getSurfaceStore();
      const deliveries = [];
      sandbox.addEventListener("metabrowser:navigation-fragment", (event) => {
        deliveries.push([event.detail.target.fragment, store.active()?.activeViewId]);
      });
      location.pathname = "/view/guide.md";
      location.hash = `#${initial}`;
      const first = controller.start();
      await entered.promise;
      const next = controller.open({ path: file, fragment: latest });
      await new Promise((resolve) => setImmediate(resolve));
      assert.deepEqual(deliveries, [], "a fragment needs a committed recipient");
      gate.resolve();
      await first;
      assert.equal((await next).status, "opened");
      assert.deepEqual(deliveries, [[latest, expected]]);
      assert.deepEqual(renderCounts, { [`md:${expected}:${file}`]: 1 });
      assert.equal(requests.length, 1);
      results.push({ hold, initial, deliveries });
      controller.dispose();
    }
  }
  return results;
}

async function addressedDocuments() {
  const path = "guide.md";
  const etag = '"guide-v1"';
  const { sandbox, preview, requests, setRouteTarget, lifecycleEvents } = createShell(
    (name, validator) =>
      validator === etag
        ? makeResponse(304, null, etag)
        : makeResponse(
            200,
            {
              path: name,
              kind: "markdown",
              content: "# Install",
              views: [
                { id: "source", label: "Source" },
                { id: "rendered", label: "Document", default: true },
              ],
            },
            etag,
          ),
  );
  const store = sandbox.getSurfaceStore();
  const visit = async (fragment) => {
    setRouteTarget({ path, fragment });
    await sandbox.selectFile(path, fragment === "L1" ? "source" : undefined);
    return store.active().activeViewId;
  };
  const cold = await visit("install");
  assert.equal(cold, "rendered");
  await sandbox.navigateToPath("notes.md");
  const source = await visit("L1");
  assert.equal(source, "source");
  preview.scrollTop = 150;
  await sandbox.navigateToPath("notes.md");
  lifecycleEvents.length = 0;
  const retained = await visit("install");
  assert.equal(retained, cold, "a heading targets Document even after a line opened Source");
  assert.ok(!lifecycleEvents.includes("resume:md:source:guide.md"));
  assert.equal(requests.length, 2, "the cached envelope suffices for a change of view");
  await sandbox.navigateToPath("notes.md");
  await visit("L1");
  await sandbox.navigateToPath("notes.md");
  sandbox.fileNeedsRevalidate.add(path);
  const validated = await visit("install");
  assert.equal(requests.at(-1).ifNoneMatch, etag);
  assert.equal(validated, cold);
  const host = store.active().host;
  await sandbox.navigateToPath("notes.md");
  sandbox.fileNeedsRevalidate.add(path);
  assert.equal(await visit("install"), cold);
  assert.equal(store.active().host, host, "an unchanged view resumes in place after a 304");
  sandbox.showPreviewTab(path, "source");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(store.active().activeViewId, "source");
  sandbox.showPreviewTab(path, null, { path, fragment: "install" });
  assert.equal(store.active().activeViewId, cold, "the same-file heading selects Document");
  return { cold, source, retained, validated };
}

async function partialDocuments() {
  const { sandbox, preview } = createShell((name) =>
    makeResponse(200, {
      path: name,
      kind: "text",
      content: "opening lines",
      content_truncated: true,
      views: [{ id: "source", default: true }],
    }),
  );
  const requests = [];
  const store = sandbox.getSurfaceStore();
  async function partial(name) {
    await sandbox.navigateToPath(name);
    const host = store.active().host;
    const warning = element(sandbox.document, "div", {
      class: "metabrowser-source-truncation-warning",
    });
    warning.textContent = "Partial";
    host.querySelector('[data-tab-content="source"]').append(warning);
    return warning;
  }
  const first = await partial("a.txt");
  const second = await partial("b.txt");
  assert.ok(preview.contains(first) && preview.contains(second));
  sandbox.fetch = () => new Promise((resolve) => requests.push(resolve));
  sandbox.console = { ...console, warn() {} };
  const failed = sandbox.loadMoreCurrentText();
  requests.shift()(makeResponse(503, {}));
  await failed;
  assert.match(second.textContent, /try again/i);
  assert.equal(first.textContent, "Partial");
  const retry = sandbox.loadMoreCurrentText();
  await sandbox.navigateToPath("a.txt");
  const next = sandbox.loadMoreCurrentText();
  assert.equal(requests.length, 2, "a previous document cannot block Load more");
  requests.shift()(makeResponse(503, {}));
  await retry;
  assert.equal(first.textContent, "Partial");
  const before = first.textContent;
  const duplicate = sandbox.loadMoreCurrentText();
  assert.equal(requests.length, 1, "late cleanup cannot unlock a newer request");
  await duplicate;
  requests.shift()(makeResponse(503, {}));
  await next;
  assert.equal(first.getAttribute("role"), "alert");
  return {
    firstDuringRetry: before,
    secondError: second.textContent,
    activeError: first.textContent,
  };
}

async function liveLog() {
  const path = "live.jsonl";
  const { sandbox, requests, preview } = createShell((name) =>
    makeResponse(200, {
      path: name,
      kind: name === path ? "agent-log" : "text",
      type: name === path ? "jsonl" : "text",
      bytes_read: 5,
      events: [],
      views: [{ id: name === path ? "log" : "source", default: true }],
    }),
  );
  const streams = [];
  sandbox.EventSource = class extends EventTarget {
    constructor(url) {
      super();
      this.url = url;
      this.closed = false;
      streams.push(this);
    }
    close() {
      this.closed = true;
    }
  };
  sandbox.metabrowser.plugins = {
    load: async () => ({ loadLogRenderers: async () => ({ renderLogEvent: (_, row) => row }) }),
  };
  const activity = (active) => sandbox._mirrorActiveFromFsEntry({ path, type: "file", active });
  activity(true);
  await sandbox.navigateToPath(path);
  const store = sandbox.getSurfaceStore();
  const host = store.active().host;
  const log = host.querySelector('[data-tab-content="log"]');
  const rows = [];
  log.insertAdjacentHTML = (_position, text) => rows.push(text);
  assert.equal(streams.length, 1);
  assert.equal(streams[0].url, "/api/stream?path=live.jsonl&cursor=5");
  const append = () =>
    streams[0].dispatchEvent(
      new MessageEvent("append", { data: JSON.stringify({ events: ["after idle"], cursor: 16 }) }),
    );
  activity(false);
  assert.ok(
    store.active()?.host === host && preview.contains(host),
    "idle removed the visible log",
  );
  assert.equal(store.active().retainable, false);
  assert.equal(streams[0].closed, false);
  append();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(rows, ["after idle"]);
  activity(true);
  assert.equal(streams.length, 1);
  assert.equal(requests.length, 1);
  // A batch already waiting for its renderer must also leave the disposed host alone.
  let release;
  const held = new Promise((resolve) => {
    release = resolve;
  });
  sandbox.metabrowser.plugins.load = () => held;
  append();
  await sandbox.navigateToPath("next.txt");
  release({ loadLogRenderers: async () => ({ renderLogEvent: (_, row) => row }) });
  assert.equal(streams[0].closed, true);
  assert.equal(preview.contains(host), false);
  append();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(rows, ["after idle"]);
  return { streams: streams.length, rows, closedOnLeave: streams[0].closed };
}

async function runAllScenarios() {
  const responses = new Map([
    [
      "",
      () =>
        makeResponse(200, {
          kind: "folder",
          path: "",
          views: [
            { id: "overview", label: "Overview", default: true },
            { id: "treemap", label: "Treemap" },
            { id: "asyncLazy", label: "Async Lazy" },
          ],
        }),
    ],
    [
      "docs/guide.md",
      (inm) =>
        inm === '"md-v1"'
          ? makeResponse(304, null, '"md-v1"')
          : makeResponse(
              200,
              {
                kind: "markdown",
                path: "docs/guide.md",
                content: "# Guide",
                embedded_paths: ["docs/diagram.png"],
                views: [
                  { id: "rendered", label: "Document", default: true },
                  { id: "source", label: "Source" },
                ],
              },
              '"md-v1"',
            ),
    ],
    [
      "src/app.py",
      (inm) =>
        inm === '"py-v1"'
          ? makeResponse(304, null, '"py-v1"')
          : makeResponse(
              200,
              {
                kind: "text",
                path: "src/app.py",
                content: "print(1)",
                views: [{ id: "source", label: "Source", default: true }],
              },
              '"py-v1"',
            ),
    ],
    [
      "spec.pdf",
      () =>
        makeResponse(
          200,
          {
            kind: "pdf",
            path: "spec.pdf",
            views: [{ id: "preview", label: "Preview", default: true }],
          },
          '"pdf-v1"',
        ),
    ],
    [
      "demo.html",
      () =>
        makeResponse(
          200,
          {
            kind: "html",
            path: "demo.html",
            views: [{ id: "preview", label: "Preview", default: true }],
          },
          '"html-v1"',
        ),
    ],
  ]);

  const shell = createShell((reqPath, inm) => {
    const handler = responses.get(reqPath);
    assert.ok(handler, `unexpected fetch for ${reqPath}`);
    return handler(inm);
  });
  const { sandbox, preview, tabs, requests, lifecycleEvents, renderCounts, mathRefreshCalls } =
    shell;
  const store = sandbox.getSurfaceStore();

  // 1. Cold open docs/guide.md and src/app.py, then clean revisit -> 0 requests, 0 rebuild!
  shell.setRouteTarget({ path: "docs/guide.md" });
  const r1 = await sandbox.selectFile("docs/guide.md");
  assert.equal(r1.status, "opened");
  const guideHost = store.active().host;
  assert.equal(renderCounts["md:rendered:docs/guide.md"], 1);
  assert.equal(requests.length, 1);
  preview.scrollTop = 340;

  // Navigate to src/app.py -> docs/guide.md suspends (preferDetached -> Tier 2 detached!)
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  const pyHost = store.active().host;
  assert.equal(renderCounts["text:source:src/app.py"], 1);
  assert.equal(requests.length, 2);
  assert.equal(store.acquire("file:fs:docs/guide.md").tier, "detached");
  assert.equal(store.acquire("file:fs:docs/guide.md").scrollTop, 340);
  assert.ok(lifecycleEvents.includes("suspend:md:rendered:docs/guide.md"));

  // Bump themeEpoch while docs/guide.md is suspended, then revisit cleanly!
  sandbox.__metabrowserThemeEpoch = 1;
  shell.setRouteTarget({ path: "docs/guide.md" });
  await sandbox.selectFile("docs/guide.md");
  assert.equal(requests.length, 2, "clean revisit makes 0 network requests");
  assert.equal(
    renderCounts["md:rendered:docs/guide.md"],
    1,
    "clean revisit performs 0 DOM rebuild",
  );
  assert.equal(store.active().host, guideHost, "same retained DOM host is re-activated");
  assert.equal(preview.scrollTop, 340, "saved scrollTop restored on clean resume");
  assert.ok(lifecycleEvents.includes("resume:md:rendered:docs/guide.md"));
  assert.equal(mathRefreshCalls.length, 1, "lazy kpressInitMath reconciled on themeEpoch change");
  assert.equal(mathRefreshCalls[0].force, true);

  // 2. Direct fs.change on src/app.py -> 304 + !rerenderRequired resumes IN PLACE (0 rebuild)!
  sandbox.invalidateFilePreviews([
    { op: "upsert", entry: { path: "src/app.py", type: "file", size: 8, mtime_ns: 2 } },
  ]);
  const pyEntry = store.acquire("file:fs:src/app.py");
  assert.equal(pyEntry.validator.revalidateFile, true);
  assert.equal(pyEntry.validator.rerenderRequired, false);
  const reqsBefore304 = requests.length;
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  assert.equal(requests.length, reqsBefore304 + 1, "304 sends 1 conditional request");
  assert.equal(requests.at(-1).ifNoneMatch, '"py-v1"');
  assert.equal(renderCounts["text:source:src/app.py"], 1, "304 + !rerenderRequired -> 0 rebuild");
  assert.equal(store.active().host, pyHost, "exact DOM host resumed in place");
  assert.equal(pyEntry.validator.revalidateFile, false, "revalidateFile cleared after 304");

  // 3. dependentPaths invalidation: editing docs/diagram.png forces re-render EVEN on /api/file 304!
  sandbox.invalidateFilePreviews([
    { op: "upsert", entry: { path: "docs/diagram.png", type: "file", size: 99, mtime_ns: 3 } },
  ]);
  const guideEntry = store.acquire("file:fs:docs/guide.md");
  assert.equal(guideEntry.validator.revalidateFile, true);
  assert.equal(guideEntry.validator.rerenderRequired, true);
  const reqsBeforeDep = requests.length;
  shell.setRouteTarget({ path: "docs/guide.md" });
  await sandbox.selectFile("docs/guide.md");
  assert.equal(requests.length, reqsBeforeDep + 1, "sends conditional /api/file request");
  assert.equal(requests.at(-1).ifNoneMatch, '"md-v1"');
  assert.equal(
    renderCounts["md:rendered:docs/guide.md"],
    2,
    "dependentPaths forces fresh render despite /api/file 304",
  );
  assert.notEqual(store.active().host, guideHost, "fresh host committed");
  assert.ok(lifecycleEvents.includes("dispose:md:rendered:docs/guide.md"), "old host disposed");
  const guideHost2 = store.active().host;
  preview.scrollTop = 512;

  // 4. Files -> Pulls -> Files via real main-tabs.js -> instant resume (0 requests, 0 rebuild)!
  tabs.remember();
  const reqsBeforeTabSwitch = requests.length;
  tabs.open("pulls");
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(tabs.active(), "pulls");
  assert.equal(preview.dataset.renderedPath, undefined, "Pulls clears renderedPath");
  assert.equal(preview.dataset.previewOwner, "pull-request");
  assert.ok(store.acquire("file:fs:docs/guide.md"), "Files surface stayed retained on tab switch");

  tabs.open("files");
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(tabs.active(), "files");
  assert.equal(requests.length, reqsBeforeTabSwitch, "Files -> Pulls -> Files made 0 requests");
  assert.equal(renderCounts["md:rendered:docs/guide.md"], 2, "0 DOM rebuild on return to Files");
  assert.equal(store.active().host, guideHost2, "exact guide host resumed");
  assert.equal(preview.dataset.renderedPath, "docs/guide.md");
  assert.equal(preview.scrollTop, 512, "scroll restored after tab round-trip");

  // 5. Non-retainable kinds (`pdf` and `html`) dispose immediately on leave!
  shell.setRouteTarget({ path: "spec.pdf" });
  await sandbox.selectFile("spec.pdf");
  assert.equal(store.active().retainable, false);
  shell.setRouteTarget({ path: "demo.html" });
  await sandbox.selectFile("demo.html");
  assert.equal(store.acquire("file:fs:spec.pdf"), null, "pdf disposed on leave");
  assert.ok(lifecycleEvents.includes("dispose:pdf:preview:spec.pdf"));
  assert.equal(store.active().retainable, false);
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  assert.equal(store.acquire("file:fs:demo.html"), null, "html disposed on leave");
  assert.ok(lifecycleEvents.includes("dispose:html:preview:demo.html"));

  // 6. goHome() clears pins and evicts root so Home renders fresh at its default view!
  shell.setRouteTarget({ path: "" });
  await sandbox.selectFile("");
  const rootHost1 = store.active().host;
  assert.equal(renderCounts["folder:overview:"], 1);
  // Switch root to Treemap before going Home
  sandbox.showPreviewTab("", "treemap");
  assert.equal(store.active().activeViewId, "treemap");
  assert.equal(store.stats().pinnedKeys.files, "file:fs:");

  await tabs.home();
  assert.equal(
    renderCounts["folder:overview:"],
    2,
    "goHome() evicts root and renders fresh default view",
  );
  assert.notEqual(store.active().host, rootHost1, "fresh root host created by goHome()");
  assert.equal(store.active().activeViewId, "overview", "goHome() resets root to default view");
  assert.ok(lifecycleEvents.includes("dispose:folder:overview:"), "old root surface disposed");

  // 7. B3: selectTab suspends outgoing visible view & resumes already-mounted incoming view;
  //        view-composition.resume(host) skips hidden (.view-tab-panel-hidden) view containers!
  lifecycleEvents.length = 0;
  sandbox.showPreviewTab("", "treemap");
  await new Promise((r) => setImmediate(r));
  assert.ok(
    lifecycleEvents.includes("suspend:folder:overview:"),
    "B3: switching to treemap suspends outgoing overview handle",
  );
  assert.ok(
    !lifecycleEvents.includes("resume:folder:treemap:"),
    "B3: first mount of lazy treemap does not double-call resume()",
  );
  lifecycleEvents.length = 0;
  sandbox.showPreviewTab("", "overview");
  assert.ok(
    lifecycleEvents.includes("suspend:folder:treemap:"),
    "B3: switching back to overview suspends outgoing treemap handle",
  );
  assert.ok(
    lifecycleEvents.includes("resume:folder:overview:"),
    "B3: switching back to already-mounted overview calls incoming resume()",
  );
  // Suspend the folder surface and resume it -> ONLY active overview resumes, NOT hidden treemap!
  lifecycleEvents.length = 0;
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  lifecycleEvents.length = 0;
  shell.setRouteTarget({ path: "" });
  await sandbox.selectFile("");
  assert.ok(
    lifecycleEvents.includes("resume:folder:overview:"),
    "B3: resuming surface resumes active overview view",
  );
  assert.ok(
    !lifecycleEvents.includes("resume:folder:treemap:"),
    "B3: resuming surface skips hidden (.view-tab-panel-hidden) treemap view",
  );

  // 8. B2: async lazy tab resolving AFTER host suspension immediately calls handle.suspend()!
  lifecycleEvents.length = 0;
  sandbox.showPreviewTab("", "asyncLazy");
  // Navigate away while asyncLazy's render() promise is still pending -> folder host suspends!
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  assert.equal(store.acquire("file:fs:").host.dataset.surfaceState, "suspended");
  // Now resolve the in-flight asyncLazy render on the suspended host!
  shell.resolvePendingAsyncLazyTab();
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.ok(
    lifecycleEvents.includes("suspend:folder:asyncLazy:"),
    "B2: async lazy view resolving after host suspension immediately suspends",
  );

  // 9. B5: stale/superseded commitFileSurface does NOT destroy an active unmanaged host
  //        or stop active folder header subscriptions or strip .preview-file-stage!
  const staleClaim = sandbox.claimPreview("file", { folder: false, path: "src/app.py" });
  const staleStage = sandbox.MetabrowserViewComposition.beginFileStage({
    preview,
    store,
    path: "src/app.py",
    kind: "text",
    claim: staleClaim,
    activeFiles: sandbox.activeFiles,
  });
  // Supersede with an unmanaged Pulls host!
  const unmanagedClaim = sandbox.claimPreview("pull-request");
  const unmanagedNode = element(shell.document, "section", { class: "pull-request-list-host" });
  unmanagedNode.textContent = "Visible Pulls";
  sandbox.renderPreviewNode(unmanagedNode, unmanagedClaim);
  const activeUnmanaged = sandbox.activePreviewRoot(preview);
  let stopFolderCalled = 0;
  const committedStale = staleStage.commit({
    store,
    data: { kind: "text", path: "src/app.py", content: "stale" },
    etag: '"py-v1"',
    isCurrent: () => sandbox.isPreviewClaimCurrent(staleClaim),
    previewPane: sandbox.previewPane,
    onStopFolderHeader: () => {
      stopFolderCalled += 1;
    },
    onStartFolderHeader: () => {},
    onAfterCommit: () => {},
  });
  assert.equal(committedStale, false, "B5: stale commit returns false");
  assert.equal(stopFolderCalled, 0, "B5: stale commit does not stop active folder header");
  assert.equal(
    sandbox.activePreviewRoot(preview),
    activeUnmanaged,
    "B5: stale commit leaves visible unmanaged host untouched",
  );
  assert.ok(
    unmanagedNode.parentElement === activeUnmanaged,
    "B5: visible unmanaged host content survives stale commit",
  );

  // 10. B1 & C3: clean resume preserves scrollTop without zeroing & invokes syncPane once!
  let syncPaneCount = 0;
  sandbox.shellKeymap = {
    syncPane() {
      syncPaneCount += 1;
    },
    commitViewTabs() {},
    committedBar() {
      return null;
    },
  };
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  preview.scrollTop = 275;
  shell.setRouteTarget({ path: "docs/guide.md" });
  await sandbox.selectFile("docs/guide.md");
  preview.scrollTop = 420;
  syncPaneCount = 0;
  shell.setRouteTarget({ path: "src/app.py" });
  await sandbox.selectFile("src/app.py");
  assert.equal(preview.scrollTop, 275, "B1: clean resume restores incoming scrollTop");
  assert.equal(
    store.acquire("file:fs:docs/guide.md").scrollTop,
    420,
    "B1: outgoing scrollTop saved before resume without startPreviewAtTop zeroing it",
  );
  // 1 call from surface-store resume onSyncPane + 1 from selectFile.finally endPreviewNavigation
  // (no extra duplicate call inside onBeforeResume's finishRetainedPullPage).
  assert.equal(syncPaneCount, 2, "C3: no duplicate syncPane call inside tryResumeRetained");

  // 11. A7: savedGitHubData reset marks active folder dirty without blanking it!
  shell.setRouteTarget({ path: "" });
  await sandbox.selectFile("");
  const activeFolderHost = store.active().host;
  assert.equal(store.active().kind, "folder");
  shell.fireSavedGitHubDataReset();
  assert.equal(
    store.active()?.host,
    activeFolderHost,
    "A7: savedGitHubData reset does not blank or dispose the active folder surface",
  );
  assert.equal(
    store.active().validator.rerenderRequired,
    true,
    "A7: active folder is marked dirty so next navigation re-renders cleanly",
  );

  // 12. B8: pre-store commit notifies MetabrowserPageLabels.surfaceActivated!
  const savedSurfaceStoreGlobal = sandbox.MetabrowserSurfaceStore;
  sandbox.MetabrowserSurfaceStore = undefined;
  try {
    const preStoreStage = sandbox.MetabrowserViewComposition.createStage(preview, {
      surfaceHost: true,
      key: "file:fs:prestore.txt",
    });
    preStoreStage.dataset.renderedPath = "prestore.txt";
    const activatedBefore = shell.surfaceActivatedHosts.length;
    const preStoreCommitted = sandbox.MetabrowserViewComposition.commitFileSurface({
      preview,
      stage: preStoreStage,
      surfaceStage: null,
      store: null,
      key: "file:fs:prestore.txt",
      kind: "text",
      path: "prestore.txt",
      claim: sandbox.claimPreview("file", { folder: false, path: "prestore.txt" }),
      data: { kind: "text", path: "prestore.txt", content: "hi" },
      etag: null,
      retainable: true,
      disposersRef: { current: [] },
      onStopFolderHeader: () => {},
      onStartFolderHeader: () => {},
      onAfterCommit: () => {},
    });
    assert.equal(preStoreCommitted, true);
    assert.equal(
      shell.surfaceActivatedHosts.length,
      activatedBefore + 1,
      "B8: pre-store commit invokes MetabrowserPageLabels.surfaceActivated",
    );
    assert.equal(shell.surfaceActivatedHosts.at(-1), "file:fs:prestore.txt");
    sandbox.MetabrowserViewComposition.disposePendingSurface();
  } finally {
    sandbox.MetabrowserSurfaceStore = savedSurfaceStoreGlobal;
  }

  return {
    ok: true,
    requests: requests.length,
    renderCounts,
    mathRefreshCalls: mathRefreshCalls.length,
    liveLog: await liveLog(),
    partialDocuments: await partialDocuments(),
    addressedDocuments: await addressedDocuments(),
    pendingDocumentDestinations: await pendingDocumentDestinations(),
  };
}

runAllScenarios()
  .then((report) => {
    process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
  })
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
