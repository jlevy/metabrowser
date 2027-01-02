// Browserless DOM session: exercises production `static/backend-overlay.js`,
// `static/plugin-sdk.js`, and `static/view-composition.js` across reversible
// `activate(mb)` lifecycles, unchanged-URL re-enable, v1->v2 replacement,
// late import refusal, broken-requires cascade, throwing activate/render/dispose
// error boundaries, worktree-only overlay guard, SSE out-of-order reconciliation,
// and `mb.federate` partial degradation + abort.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");

function loadScript(context, filename) {
  const fullPath = path.join(staticDir, filename);
  const code = fs.readFileSync(fullPath, "utf8");
  vm.runInContext(code, context, { filename: fullPath });
}

function createMinimalDom() {
  const headChildren = [];
  function makeElement(tag) {
    const attrs = new Map();
    const classes = new Set();
    const el = {
      tagName: tag.toUpperCase(),
      dataset: {},
      innerHTML: "",
      children: [],
      parentElement: null,
      classList: {
        add(c) {
          classes.add(c);
        },
        remove(c) {
          classes.delete(c);
        },
        contains(c) {
          return classes.has(c);
        },
        toggle(c, force) {
          if (force === undefined) {
            if (classes.has(c)) {
              classes.delete(c);
            } else {
              classes.add(c);
            }
          } else if (force) {
            classes.add(c);
          } else {
            classes.delete(c);
          }
        },
      },
      setAttribute(k, v) {
        attrs.set(k, String(v));
      },
      getAttribute(k) {
        return attrs.has(k) ? attrs.get(k) : null;
      },
      addEventListener() {},
      removeEventListener() {},
      remove() {
        const idx = headChildren.indexOf(el);
        if (idx >= 0) {
          headChildren.splice(idx, 1);
        }
      },
      querySelectorAll() {
        return [];
      },
      querySelector() {
        return null;
      },
      contains() {
        return false;
      },
    };
    return el;
  }

  const head = {
    append(el) {
      headChildren.push(el);
    },
    querySelectorAll(selector) {
      const m = /\[data-metabrowser-plugin-asset\^="([^"]+)"\]/.exec(selector);
      const pm = /data-metabrowser-plugin="([^"]+)"/.exec(selector);
      return headChildren.filter((el) => {
        const a = el.getAttribute("data-metabrowser-plugin-asset") || "";
        const p = el.getAttribute("data-metabrowser-plugin") || "";
        return (m && a.startsWith(m[1])) || (pm && p === pm[1]);
      });
    },
  };

  return {
    headChildren,
    document: {
      head,
      createElement: makeElement,
      addEventListener() {},
      removeEventListener() {},
    },
  };
}

function createBrowserRealm(overrides = {}) {
  const { document, headChildren } = createMinimalDom();
  const context = {
    console: {
      log() {},
      warn() {},
      error() {},
    },
    setTimeout,
    clearTimeout,
    AbortController,
    AbortSignal,
    URL,
    CustomEvent: class CustomEvent {
      constructor(type, init = {}) {
        this.type = type;
        this.detail = init.detail;
      }
    },
    document,
    location: { origin: "http://127.0.0.1:8000", pathname: "/view/", hash: "" },
    dispatchEvent() {},
    addEventListener() {},
    removeEventListener() {},
    METABROWSER_SOURCE_KIND: "filesystem",
    METABROWSER_SOURCE_PIN: null,
    METABROWSER_TREE_SOURCE: null,
    ...overrides,
  };
  context.window = context;
  context.globalThis = context;
  vm.createContext(context);
  for (const mod of [
    "request-error.js",
    "formatters.js",
    "inventory-scope.js",
    "contribution-registry.js",
    "resource-context.js",
    "view-state.js",
    "navigation.js",
    "plugin-sdk.js",
    "backend-overlay.js",
    "view-composition.js",
  ]) {
    loadScript(context, mod);
  }
  return { context, headChildren };
}

async function runSession() {
  const { context } = createBrowserRealm();
  const overlay = context.MetabrowserBackendOverlay;
  const mb = context.metabrowser;
  const host = context.MetabrowserPluginHost;

  // Built-in markdown view registered at startup (must remain non-overridable).
  const builtinSpec = { render() {} };
  mb.registerView("markdown", "document", builtinSpec);

  const clearedCaches = [];
  const overlayEvents = [];
  const ctrl = overlay.createOverlayController({
    registerView(kindId, viewId, spec, opts) {
      if (opts?.hot && kindId === "markdown" && viewId === "document") {
        return false;
      }
      mb.registerView(kindId, viewId, spec);
      return true;
    },
    unregisterView(kindId, viewId, spec) {
      return host.unregisterView(kindId, viewId, spec);
    },
    clearPluginCaches(name) {
      clearedCaches.push(name);
      host.clearPluginCaches(name);
    },
    replaceAssetTable(cfg) {
      host.configureAssets(cfg);
    },
    getBaseSdk: () => mb,
    onOverlayChanged(detail) {
      overlayEvents.push(detail);
    },
  });

  // 1. Initial base config + worktree guard check
  assert.equal(overlay.isWorktreeOverlayAllowed(context), true);
  assert.equal(
    overlay.isWorktreeOverlayAllowed({ METABROWSER_SOURCE_KIND: "git_revision" }),
    false,
  );
  assert.equal(
    overlay.isWorktreeOverlayAllowed({
      METABROWSER_SOURCE_KIND: "filesystem",
      METABROWSER_SOURCE_PIN: { pin: "abc123" },
    }),
    false,
  );
  assert.equal(
    overlay.isWorktreeOverlayAllowed({
      METABROWSER_SOURCE_KIND: "filesystem",
      METABROWSER_TREE_SOURCE: { kind: "rev" },
    }),
    false,
  );
  console.log("1. worktree-guard: worktree=allowed revision=denied pin=denied");

  const baseConfig = {
    server_instance_id: "srv-a",
    generation: 0,
    overlay_digest: "base",
    plugins: {
      markdown: {
        name: "markdown",
        module: "/plugin-static/markdown/@base/index.js",
        scripts: [],
        styles: [],
        hotLoadable: false,
      },
    },
    kinds: { markdown: ["markdown"] },
  };
  ctrl.applyAssetsConfig(baseConfig, { initial: true });

  // 2. Attach hot plugin at v1, activate, disable, then re-enable at UNCHANGED URL!
  let activateCount = 0;
  let disposeCount = 0;
  let signalAbortedCount = 0;
  const v1Url = "/plugin-static/demo/@1111111111111111/index.js";
  const demoModuleV1 = {
    activate(scopedMb) {
      activateCount += 1;
      scopedMb.signal.addEventListener("abort", () => {
        signalAbortedCount += 1;
      });
      // Attempt to override built-in markdown/document (must be refused!)
      scopedMb.registerView("markdown", "document", { render() {} });
      // Register domain view
      scopedMb.registerView("demo-note", "card", { render() {} });
      return () => {
        disposeCount += 1;
      };
    },
  };

  const gen1Config = {
    server_instance_id: "srv-a",
    generation: 1,
    overlay_digest: "dig-v1",
    plugins: {
      ...baseConfig.plugins,
      demo: {
        name: "demo",
        module: v1Url,
        scripts: [],
        styles: ["/plugin-static/demo/@1111111111111111/styles.css"],
        hotLoadable: true,
        backendId: "b1",
        requires: [],
        assetsDigest: "1111111111111111",
      },
    },
    kinds: { ...baseConfig.kinds, "demo-note": ["demo"] },
  };
  ctrl.applyAssetsConfig(gen1Config);
  const claim1 = ctrl.beginHotImport(gen1Config.plugins.demo);
  assert.ok(claim1);
  const act1 = await ctrl.completeHotActivation(gen1Config.plugins.demo, demoModuleV1, claim1);
  assert.equal(act1.activated, true);
  assert.equal(mb.getRegisteredView("markdown", "document"), builtinSpec);
  assert.ok(mb.getRegisteredView("demo-note", "card"));

  // Disable demo
  ctrl.applyAssetsConfig({ ...baseConfig, generation: 2, overlay_digest: "base" });
  assert.equal(mb.getRegisteredView("demo-note", "card"), null);
  assert.equal(disposeCount, 1);
  assert.equal(signalAbortedCount, 1);
  assert.ok(clearedCaches.includes("demo"));

  // Re-enable demo at the EXACT SAME unchanged URL
  ctrl.applyAssetsConfig({ ...gen1Config, generation: 3 });
  const claim2 = ctrl.beginHotImport(gen1Config.plugins.demo);
  assert.ok(claim2);
  const act2 = await ctrl.completeHotActivation(gen1Config.plugins.demo, demoModuleV1, claim2);
  assert.equal(act2.activated, true);
  assert.equal(activateCount, 2);
  assert.ok(mb.getRegisteredView("demo-note", "card"));
  console.log(
    `2. unchanged-url-reenable: activations=${activateCount} disposes=${disposeCount} aborts=${signalAbortedCount} builtinPreserved=true`,
  );

  // 3. Content-stamped v1 -> v2 replacement
  const v2Url = "/plugin-static/demo/@2222222222222222/index.js";
  const v2Spec = { render() {} };
  const gen4Config = {
    ...gen1Config,
    generation: 4,
    overlay_digest: "dig-v2",
    plugins: {
      ...baseConfig.plugins,
      demo: {
        ...gen1Config.plugins.demo,
        module: v2Url,
        styles: ["/plugin-static/demo/@2222222222222222/styles.css"],
        assetsDigest: "2222222222222222",
      },
    },
  };
  ctrl.applyAssetsConfig(gen4Config);
  assert.equal(disposeCount, 2);
  assert.equal(mb.getRegisteredView("demo-note", "card"), null);
  const claimV2 = ctrl.beginHotImport(gen4Config.plugins.demo);
  assert.ok(claimV2);
  await ctrl.completeHotActivation(
    gen4Config.plugins.demo,
    {
      activate(scopedMb) {
        scopedMb.registerView("demo-note", "card", v2Spec);
      },
    },
    claimV2,
  );
  assert.equal(mb.getRegisteredView("demo-note", "card"), v2Spec);
  console.log("3. content-stamped-replacement: v1Disposed=true v2Active=true");

  // 4. Late import() resolving AFTER disable is cleanly discarded
  const gen5Config = {
    ...baseConfig,
    generation: 5,
    overlay_digest: "dig-late",
    plugins: {
      ...baseConfig.plugins,
      late: {
        name: "late",
        module: "/plugin-static/late/@3333333333333333/index.js",
        scripts: [],
        styles: [],
        hotLoadable: true,
        requires: [],
        assetsDigest: "3333333333333333",
      },
    },
    kinds: { ...baseConfig.kinds, "late-kind": ["late"] },
  };
  ctrl.applyAssetsConfig(gen5Config);
  const lateClaim = ctrl.beginHotImport(gen5Config.plugins.late);
  assert.ok(lateClaim);
  // Disable before import finishes
  ctrl.applyAssetsConfig({ ...baseConfig, generation: 6, overlay_digest: "base" });
  let lateActivated = false;
  const lateRes = await ctrl.completeHotActivation(
    gen5Config.plugins.late,
    {
      activate(scopedMb) {
        lateActivated = true;
        scopedMb.registerView("late-kind", "v", { render() {} });
      },
    },
    lateClaim,
  );
  assert.equal(lateRes.activated, false);
  assert.equal(lateRes.stale, true);
  assert.equal(lateActivated, false);
  assert.equal(mb.getRegisteredView("late-kind", "v"), null);
  console.log("4. late-import-refusal: stale=true activated=false");

  // 5. Cascade revocation on broken `requires` + rollback on throwing `activate()`
  const gen7Config = {
    ...baseConfig,
    generation: 7,
    overlay_digest: "dig-deps",
    plugins: {
      ...baseConfig.plugins,
      provider: {
        name: "provider",
        module: "/plugin-static/provider/@4444444444444444/index.js",
        scripts: [],
        styles: [],
        hotLoadable: true,
        requires: [],
        assetsDigest: "4444444444444444",
      },
      consumer: {
        name: "consumer",
        module: "/plugin-static/consumer/@5555555555555555/index.js",
        scripts: [],
        styles: [],
        hotLoadable: true,
        requires: ["provider"],
        assetsDigest: "5555555555555555",
      },
    },
    kinds: { ...baseConfig.kinds, ckind: ["consumer"] },
  };
  ctrl.applyAssetsConfig(gen7Config);
  const cClaim = ctrl.beginHotImport(gen7Config.plugins.consumer);
  await ctrl.completeHotActivation(
    gen7Config.plugins.consumer,
    {
      activate(scopedMb) {
        scopedMb.registerView("ckind", "v", { render() {} });
      },
    },
    cClaim,
  );
  assert.ok(mb.getRegisteredView("ckind", "v"));
  // Now provider's activate() throws after registering a partial view!
  const pClaim = ctrl.beginHotImport(gen7Config.plugins.provider);
  const providerResult = await ctrl.completeHotActivation(
    gen7Config.plugins.provider,
    {
      activate(scopedMb) {
        scopedMb.registerView("pkind", "partial", { render() {} });
        throw new Error("boom in activate");
      },
    },
    pClaim,
  );
  assert.equal(providerResult.activated, false);
  assert.equal(mb.getRegisteredView("pkind", "partial"), null);
  assert.equal(mb.getRegisteredView("ckind", "v"), null);
  console.log("5. throwing-activate-and-cascade: partialRolledBack=true dependentRevoked=true");

  // 6. SSE reconciliation rejects out-of-order /api/plugins/assets replies
  let resolveFirstFetch;
  const firstFetch = new Promise((r) => {
    resolveFirstFetch = r;
  });
  const rec1 = ctrl.reconcileFromServer(
    { server_instance_id: "srv-a", generation: 8, overlay_digest: "dig-8" },
    () => firstFetch,
  );
  const rec2 = await ctrl.reconcileFromServer(
    { server_instance_id: "srv-a", generation: 9, overlay_digest: "dig-9" },
    async () => ({ ...baseConfig, generation: 9, overlay_digest: "dig-9" }),
  );
  assert.equal(rec2.applied, true);
  resolveFirstFetch({ ...baseConfig, generation: 8, overlay_digest: "dig-8" });
  const rec1Result = await rec1;
  assert.equal(rec1Result.applied, false);
  assert.equal(ctrl.snapshotState().generation, 9);
  console.log("6. sse-reconcile-ordering: newerWon=true staleReplyIgnored=true");

  // 7. view-composition error boundaries for throwing render() and throwing dispose()
  const vc = context.MetabrowserViewComposition;
  const errContainer = context.document.createElement("div");
  const errDisposers = [];
  const renderOutcome = await vc.mount(
    errContainer,
    {
      render() {
        throw new Error("render boom");
      },
    },
    { path: "README.md", kind: "demo-note" },
    errDisposers,
  );
  assert.equal(renderOutcome, "error");
  assert.match(errContainer.innerHTML, /Could not display this view/);

  const dispContainer = context.document.createElement("div");
  const dispDisposers = [];
  let siblingDisposed = false;
  await vc.mount(
    dispContainer,
    {
      render() {
        return {
          dispose() {
            throw new Error("handle dispose boom");
          },
        };
      },
      dispose() {
        throw new Error("renderer dispose boom");
      },
    },
    { path: "README.md", kind: "demo-note" },
    dispDisposers,
  );
  dispDisposers.push(() => {
    siblingDisposed = true;
  });
  for (const fn of dispDisposers) {
    fn();
  }
  assert.equal(siblingDisposed, true);
  console.log(
    "7. view-error-boundaries: throwingRenderContained=true throwingDisposeContained=true",
  );

  // 8. mb.federate partial degradation and cooperative abort
  const fedRes = await overlay.federate(
    [
      { key: "ok-backend", plugin: "p1", route: "stats", params: { path: "a" } },
      { key: "err-envelope", plugin: "p2", route: "stats", params: { path: "a" } },
      { key: "net-fail", plugin: "p3", route: "stats", params: { path: "a" } },
    ],
    {
      async fetchPluginData(plugin) {
        if (plugin === "p1") {
          return { count: 42 };
        }
        if (plugin === "p2") {
          return { type: "plugin_error", detail: "backend degraded" };
        }
        throw new Error("connection refused");
      },
    },
  );
  assert.equal(fedRes.degraded, true);
  assert.equal(fedRes.results[0].ok, true);
  assert.equal(fedRes.results[0].data.count, 42);
  assert.equal(fedRes.results[1].ok, false);
  assert.equal(fedRes.results[2].ok, false);

  const navAbort = new AbortController();
  navAbort.abort();
  let sawAborted = false;
  const abortedRes = await overlay.federate([{ key: "k", plugin: "p1", route: "slow" }], {
    navigationSignal: navAbort.signal,
    async fetchPluginData(_p, _r, _params, opts) {
      sawAborted = Boolean(opts?.signal?.aborted);
      throw new Error("aborted");
    },
  });
  assert.equal(sawAborted, true);
  assert.equal(abortedRes.aborted, true);
  console.log("8. federate: partialDegraded=true okCount=1 failCount=2 navAborted=true");
}

runSession().catch((err) => {
  console.error(err);
  process.exit(1);
});
