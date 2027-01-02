// Behavioral shim for plugin-sdk.js — tests contracts that
// kpress-asset-loading.js (the happy-path shim) cannot:
//
//   1. _loadStylesheet awaits the actual onload event (not just appendChild)
//   2. fetchKpressRender deduplicates concurrent requests for the same key
//      via AbortController — the first call's signal becomes aborted
//   3. Non-ok fetch responses propagate as rejections (with .status / .payload)
//   4. Failed stylesheet, script, and TOC module loads can be retried
//   5. A cached stylesheet settles even when the browser omits load events
//   6. A failed auxiliary asset does not discard rendered HTML
//   7. Manifest-owned plugin assets load in order and deduplicate by plugin
//   8. Same-kind plugin modules evaluate in manifest order
//   9. A cached manifest-owned stylesheet settles without a load event
//  10. plugins.load answers a provider's exports from one shared load, and rejects an
//      unknown name or a failed module
//
// Usage:
//   node kpress-plugin-sdk-behavior.js <repo_root>
//
// Output: one JSON line summarizing each contract check.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function fail(msg) {
  process.stderr.write(`${msg}\n`);
  process.exit(1);
}

function _assert(condition, msg) {
  if (!condition) {
    fail(msg);
  }
}

const args = process.argv.slice(2);
if (args.length !== 1) {
  fail("usage: kpress-plugin-sdk-behavior.js <repo_root>");
}

const repoRoot = path.resolve(args[0]);

function assetManifest(assets = [], importMap = {}) {
  return {
    schema_version: "kpress-asset-manifest-v2",
    assets,
    import_map: importMap,
  };
}

// ── Sandbox setup ─────────────────────────────────────────────────────────

const appended = [];
// Track elements appended so we can fire onload later (async).
const pendingOnload = [];
let cacheNextStylesheet = false;

function makeElement(tagName) {
  const attrs = {};
  return {
    tagName: tagName.toUpperCase(),
    attrs,
    rel: "",
    href: "",
    src: "",
    type: "",
    async: true,
    onload: null,
    onerror: null,
    addEventListener(name, listener) {
      if (name === "load") {
        this.onload = listener;
      } else if (name === "error") {
        this.onerror = listener;
      }
    },
    setAttribute(name, value) {
      attrs[name] = String(value);
    },
    getAttribute(name) {
      return Object.hasOwn(attrs, name) ? attrs[name] : null;
    },
  };
}

const fakeParent = {
  appendChild(element) {
    appended.push(element);
    if (cacheNextStylesheet && element.tagName === "LINK") {
      cacheNextStylesheet = false;
      element.sheet = {};
    } else {
      pendingOnload.push(element);
    }
    return element;
  },
  append(element) {
    return this.appendChild(element);
  },
};

// First fetch: blocks until released. Second: returns immediately.
let firstFetchSignal = null;
let _firstFetchReleased = false;
const firstFetchReady = { release: null };
function makeReleaseable() {
  return new Promise((resolve) => {
    firstFetchReady.release = resolve;
  });
}
const firstFetchGate = makeReleaseable();

let tocImportAttempts = 0;
const cachedStylesheetSettleDeadlineMs = 100;
const orderedPluginModules = new Map([
  ["/plugin-static/order-first/index.js", { delayMs: 30, owner: "first" }],
  ["/plugin-static/order-second/index.js", { delayMs: 0, owner: "second" }],
]);
// A provider plugin with no kind of its own, which `metabrowser.plugins.load` reaches by
// name, and one whose module fails.
let providerImports = 0;
// A provider that also serves a kind, and one with a stylesheet and a classic script that
// must run before its exports are answered.
let servedImports = 0;
let assetsFirstImportedAt = -1;
const structuredNodeTableMounts = [];
globalThis.__recordStructuredNodeTableMount = (host, readPage, options) => {
  structuredNodeTableMounts.push({ host, readPage, options });
  return { ready: Promise.resolve(), dispose() {} };
};
async function importKpressModule(specifier) {
  if (specifier === "./structured-node-table.js") {
    return import(
      "data:text/javascript,export function mountNodeTable(host, readPage, options) { return globalThis.__recordStructuredNodeTableMount(host, readPage, options); }"
    );
  }
  if (specifier === "./structured-expansion.js") {
    return import(
      "data:text/javascript,export function createTreeRenderer(renderInlineTree) { return renderInlineTree; }"
    );
  }
  if (specifier === "/plugin-static/provider/index.js") {
    providerImports += 1;
    await new Promise((resolve) => setTimeout(resolve, 10));
    return import("data:text/javascript,export const answer = 42;");
  }
  if (specifier === "/plugin-static/broken/index.js") {
    throw new Error("simulated provider module failure");
  }
  if (specifier === "/plugin-static/served/index.js") {
    servedImports += 1;
    await new Promise((resolve) => setTimeout(resolve, 10));
    return import("data:text/javascript,export const served = true;");
  }
  if (specifier === "/plugin-static/assets-first/index.js") {
    assetsFirstImportedAt = appended.length;
    return import("data:text/javascript,export const ready = true;");
  }
  const orderedPlugin = orderedPluginModules.get(specifier);
  if (orderedPlugin) {
    await new Promise((resolve) => setTimeout(resolve, orderedPlugin.delayMs));
    sandbox.metabrowser.registerView("ordered-kind", "main", {
      owner: orderedPlugin.owner,
      render() {},
    });
    return import(`data:text/javascript,export default ${JSON.stringify(orderedPlugin.owner)}`);
  }
  tocImportAttempts += 1;
  if (tocImportAttempts === 1) {
    throw new Error("simulated TOC module failure");
  }
  return import(
    "data:text/javascript,export function initKpressToc() { return function dispose() {}; }"
  );
}

// errorFetch returns 502, used for the third contract.
let useErrorFetch = false;

/** @type {Record<string, Array<(event: unknown) => void>>} */
const documentListeners = {};
const sandbox = {
  console: {
    log: (...a) => process.stderr.write(`[sdk:log] ${a.join(" ")}\n`),
    warn: (...a) => process.stderr.write(`[sdk:warn] ${a.join(" ")}\n`),
    error: (...a) => process.stderr.write(`[sdk:error] ${a.join(" ")}\n`),
  },
  setTimeout,
  clearTimeout,
  Promise,
  Set,
  Map,
  URL,
  AbortController,
  location: { origin: "http://localhost" },
  document: {
    head: fakeParent,
    body: fakeParent,
    createElement: makeElement,
    // The SDK's delegated click listeners (copy, Load more) are kept for the contract
    // that clicks them.
    addEventListener(type, listener) {
      documentListeners[type] = [...(documentListeners[type] || []), listener];
    },
    documentElement: {
      getAttribute(name) {
        if (name === "data-theme-mode") {
          return "system";
        }
        if (name === "data-theme") {
          return "light";
        }
        return null;
      },
    },
  },
  fetch: async (_url, options) => {
    const signal = options?.signal;
    if (useErrorFetch) {
      return {
        ok: false,
        status: 502,
        json: async () => ({ error: "upstream failed", type: "kpress_render_error" }),
      };
    }
    // First (slow) call records its signal and waits to be released.
    if (firstFetchSignal === null) {
      firstFetchSignal = signal || null;
      await firstFetchGate;
      // If aborted during the wait, surface that as the second-call dedup
      // contract would in the real browser.
      if (signal?.aborted) {
        const err = new Error("AbortError");
        err.name = "AbortError";
        throw err;
      }
    }
    _firstFetchReleased = true;
    return {
      ok: true,
      status: 200,
      json: async () => ({
        type: "kpress-rendered-document",
        html: '<article class="kpress-doc">Doc</article>',
        profile: "document",
        printable: true,
        diagnostics: [],
        assets: assetManifest(),
      }),
    };
  },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

vm.createContext(sandbox);

for (const filename of [
  "request-error.js",
  "formatters.js",
  "inventory-scope.js",
  "resource-context.js",
  "view-state.js",
  "navigation.js",
]) {
  const dependencyPath = path.join(repoRoot, "src", "metabrowser", "static", filename);
  vm.runInContext(fs.readFileSync(dependencyPath, "utf-8"), sandbox, { filename });
}
const sdkPath = path.join(repoRoot, "src", "metabrowser", "static", "plugin-sdk.js");
vm.runInContext(fs.readFileSync(sdkPath, "utf-8"), sandbox, {
  filename: "plugin-sdk.js",
  importModuleDynamically: importKpressModule,
});
// The helpers a view's renderer calls, which the shell loads with the compositor.
vm.runInContext(
  fs.readFileSync(path.join(path.dirname(sdkPath), "plugin-sdk-views.js"), "utf-8"),
  sandbox,
  {
    filename: "plugin-sdk-views.js",
    importModuleDynamically: importKpressModule,
  },
);

// This session starts with the view prerequisites already loaded. The cold,
// shared-loader and failure paths run in plugin-view-helpers-session.js.
vm.runInContext(
  fs.readFileSync(path.join(path.dirname(sdkPath), "vendor/mustache.min.js"), "utf-8"),
  sandbox,
  { filename: "vendor/mustache.min.js" },
);
sandbox.MetabrowserAssets = {
  ensureAsset(name) {
    if (name === "structured-tree") {
      sandbox.__structuredPreview = { preview: true };
      sandbox.__structuredTree = {
        renderInlineTree() {
          return { dispose() {} };
        },
      };
      return Promise.resolve();
    }
    _assert(
      name === "mustache" && typeof sandbox.Mustache.render === "function",
      "unexpected asset",
    );
    return Promise.resolve();
  },
};

if (!sandbox.metabrowser || typeof sandbox.metabrowser.fetchKpressRender !== "function") {
  fail("plugin-sdk.js did not expose metabrowser.fetchKpressRender");
}
const { fetchCompleteText, fetchKpressRender, fetchText, loadKpressAssets } = sandbox.metabrowser;

// ── Contract: Load more runs only a registered action, from the notice's button ──

function check_load_more_runs_only_registered_actions() {
  const clicks = documentListeners.click || [];
  if (clicks.length === 0) {
    return { ok: false, reason: "the SDK installed no delegated click listener" };
  }
  const calls = [];
  // A page global a hostile element might name, and the shell's registered loader.
  sandbox.open = () => calls.push("open");
  sandbox.MetabrowserPluginHost.registerLoadMoreAction("loadMoreCurrentText", () =>
    calls.push("shell"),
  );
  const notice = sandbox.metabrowser.partialNoticeHtml({ loaded: "1 KB", total: "2 KB" }, "top");
  const ownNotice = sandbox.metabrowser.partialNoticeHtml({ loaded: "1", total: "2" }, "top", {
    action: null,
  });
  // The owner mark the notice's button carries, drawn when the SDK loaded.
  const owner = /data-mb-owner="([0-9a-f]{32})"/.exec(notice)?.[1] ?? null;
  /**
   * A click target: a button with the notice's class and `data-mb-load-more`, or any
   * other element carrying the name. `mark` is its `data-mb-owner`: the notice's own
   * button has the SDK's, and a copy a trusted folder's Markdown writes has none or a
   * guess.
   */
  const target = (name, isNoticeButton, mark) => ({
    closest(selector) {
      return selector === "button.metabrowser-load-more[data-mb-load-more]" && isNoticeButton
        ? this
        : null;
    },
    getAttribute: (attribute) =>
      attribute === "data-mb-load-more" ? name : attribute === "data-mb-owner" ? mark : null,
  });
  const click = (element) => {
    for (const listener of clicks) {
      listener({ target: element });
    }
  };
  click(target("loadMoreCurrentText()", true, owner));
  click(target("open()", true, owner)); // a real button naming an unregistered global
  click(target("loadMoreCurrentText()", false, owner)); // an injected element, not a button
  click(target("open()", false, null)); // an injected element naming a native
  click(target("alert(document.cookie)", true, owner)); // not a bare name
  // A document's copy of the notice's button: same class and name, no owner or a guess.
  click(target("loadMoreCurrentText()", true, null));
  click(target("loadMoreCurrentText()", true, "0".repeat(32)));
  const ok =
    owner !== null &&
    calls.join(",") === "shell" &&
    notice.includes('class="btn metabrowser-load-more"') &&
    notice.includes('data-mb-load-more="loadMoreCurrentText()"') &&
    !notice.includes("onclick") &&
    !ownNotice.includes("data-mb-load-more");
  return { ok, calls };
}

// ── Contract 1: _loadStylesheet waits for onload ──────────────────────────

async function check_loadStylesheet_waits_for_onload() {
  let resolved = false;
  appended.length = 0;
  pendingOnload.length = 0;
  const p = loadKpressAssets(
    assetManifest([
      {
        id: "css/late.css",
        path: "css/late.css",
        public_url: "/css/late.css",
        entry_point: true,
        loading: "stylesheet",
      },
    ]),
  ).then(() => {
    resolved = true;
  });

  // Yield twice; the css load promise must not be resolved yet because
  // the fakeParent did NOT fire onload synchronously this time.
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  if (resolved) {
    return { ok: false, detail: "loadKpressAssets resolved before stylesheet onload fired" };
  }

  // Fire onload now — the promise should resolve on the next tick.
  for (const el of pendingOnload) {
    if (typeof el.onload === "function") {
      el.onload();
    }
  }
  await p;
  if (!resolved) {
    return { ok: false, detail: "loadKpressAssets never resolved after onload" };
  }
  return { ok: true };
}

// ── Contract 2: AbortController dedup ─────────────────────────────────────

async function check_fetchKpressRender_aborts_previous() {
  firstFetchSignal = null;
  _firstFetchReleased = false;
  // Replace the gate with a fresh one.
  const newGate = new Promise((resolve) => {
    firstFetchReady.release = resolve;
  });
  // Re-assign the variable the sandbox sees — but actually we use the closure
  // captured firstFetchGate above; the sandbox's fetch references it. Reset
  // by stubbing fetch to use the new gate.
  sandbox.fetch = async (_url, options) => {
    const signal = options?.signal;
    if (firstFetchSignal === null) {
      firstFetchSignal = signal || null;
      await newGate;
      if (signal?.aborted) {
        const err = new Error("AbortError");
        err.name = "AbortError";
        throw err;
      }
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        type: "kpress-rendered-document",
        html: '<article class="kpress-doc">Doc</article>',
        profile: "document",
        printable: true,
        diagnostics: [],
        assets: assetManifest(),
      }),
    };
  };

  // Fire two concurrent fetches for the same path.
  const firstPromise = fetchKpressRender({ path: "shared.md" }, "rendered", {}).catch((err) => ({
    error: err.name,
  }));
  // Yield so the first fetch is in flight and recorded its signal.
  await new Promise((r) => setTimeout(r, 0));
  const secondPromise = fetchKpressRender({ path: "shared.md" }, "rendered", {});

  // The second call should have aborted the first via the dedup key.
  // Release the (now-aborted) first fetch so its promise resolves to an
  // AbortError.
  firstFetchReady.release();

  const [firstResult, secondResult] = await Promise.all([firstPromise, secondPromise]);

  if (firstFetchSignal?.aborted !== true) {
    return {
      ok: false,
      detail: "first fetch's AbortSignal.aborted was not true after the second call",
    };
  }
  if (firstResult?.error !== "AbortError") {
    return {
      ok: false,
      detail: `first fetch did not reject with AbortError, got ${JSON.stringify(firstResult)}`,
    };
  }
  if (!secondResult?.html) {
    return { ok: false, detail: "second fetch did not return a payload" };
  }
  return { ok: true };
}

// ── Contract 3: error response propagates ─────────────────────────────────

async function check_fetchKpressRender_throws_on_error() {
  // Replace the dedup stub from contract 2 with an error-returning fetch.
  sandbox.fetch = async () => ({
    ok: false,
    status: 502,
    json: async () => ({ error: "upstream failed", type: "kpress_render_error" }),
  });
  try {
    await fetchKpressRender({ path: "broken.md" }, "rendered", { dedupKey: "broken-key" });
    return { ok: false, detail: "expected rejection on 502 response" };
  } catch (err) {
    if (err && err.status === 502 && err.payload && err.payload.type === "kpress_render_error") {
      return { ok: true };
    }
    return {
      ok: false,
      detail:
        "expected err.status===502 and err.payload.type === 'kpress_render_error', got " +
        JSON.stringify({
          status: err?.status,
          payload: err?.payload,
          message: err?.message,
        }),
    };
  } finally {
    useErrorFetch = false;
  }
}

// ── Contract 4: failed asset loads can retry ─────────────────────────────

async function check_failed_kpress_assets_retry() {
  const retryableAssets = [
    {
      id: "css/retry.css",
      path: "css/retry.css",
      public_url: "/css/retry.css",
      entry_point: true,
      loading: "stylesheet",
    },
    {
      id: "js/retry.js",
      path: "js/retry.js",
      public_url: "/js/retry.js",
      entry_point: true,
      loading: "module",
    },
  ];

  for (const asset of retryableAssets) {
    const firstAppend = appended.length;
    const firstLoad = loadKpressAssets(assetManifest([asset])).then(
      () => ({ rejected: false }),
      () => ({ rejected: true }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
    const firstElement = appended.at(-1);
    if (appended.length !== firstAppend + 1 || typeof firstElement?.onerror !== "function") {
      return { ok: false, detail: `${asset.id} did not append a loadable element` };
    }
    firstElement.onerror();
    if (!(await firstLoad).rejected) {
      return { ok: false, detail: `${asset.id} failure did not reject` };
    }

    const secondAppend = appended.length;
    const secondLoad = loadKpressAssets(assetManifest([asset]));
    await new Promise((resolve) => setTimeout(resolve, 0));
    const secondElement = appended.at(-1);
    if (appended.length !== secondAppend + 1 || typeof secondElement?.onload !== "function") {
      return { ok: false, detail: `${asset.id} was not appended again for retry` };
    }
    secondElement.onload();
    await secondLoad;
  }

  tocImportAttempts = 0;
  const tocManifest = assetManifest([
    {
      id: "js/toc.js",
      path: "js/toc.js",
      public_url: "/js/toc.js",
      entry_point: true,
      loading: "module",
    },
  ]);
  await loadKpressAssets(tocManifest);
  await loadKpressAssets(tocManifest);
  if (tocImportAttempts !== 2) {
    return {
      ok: false,
      detail: `TOC module was imported ${tocImportAttempts} time(s), expected a retry`,
    };
  }
  return { ok: true };
}

// ── Contract 5: cached stylesheets settle without load events ────────────

async function check_cached_stylesheet_settles() {
  cacheNextStylesheet = true;
  const settled = await Promise.race([
    loadKpressAssets(
      assetManifest([
        {
          id: "css/cached.css",
          path: "css/cached.css",
          public_url: "/css/cached.css",
          entry_point: true,
          loading: "stylesheet",
        },
      ]),
    ).then(() => true),
    new Promise((resolve) => setTimeout(() => resolve(false), cachedStylesheetSettleDeadlineMs)),
  ]);
  if (!settled) {
    return { ok: false, detail: "cached stylesheet did not settle without load events" };
  }
  return { ok: true };
}

// ── Contract 6: rendered HTML survives auxiliary asset failure ──────────

async function check_render_survives_asset_failure() {
  sandbox.fetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      type: "kpress-rendered-document",
      html: '<article class="kpress-doc">Still visible</article>',
      assets: assetManifest([
        {
          id: "css/optional.css",
          path: "css/optional.css",
          public_url: "/css/optional.css",
          entry_point: true,
          loading: "stylesheet",
        },
      ]),
    }),
  });
  const pending = fetchKpressRender({ path: "asset-failure.md" }, "rendered", {
    dedupKey: "asset-failure",
  }).then(
    (payload) => ({ payload }),
    (error) => ({ error }),
  );
  await new Promise((resolve) => setTimeout(resolve, 0));
  const element = appended.at(-1);
  if (typeof element?.onerror !== "function") {
    return { ok: false, detail: "auxiliary stylesheet was not requested" };
  }
  element.onerror();
  const result = await pending;
  if (result.error || !result.payload?.html.includes("Still visible")) {
    return { ok: false, detail: "asset failure discarded the rendered document" };
  }
  return { ok: true };
}

// ── Contract 7: transformed source uses bounded POST transport ──────────

async function check_transformed_source_uses_post() {
  let request = null;
  sandbox.fetch = async (url, options) => {
    request = { options, url };
    return {
      ok: true,
      status: 200,
      json: async () => ({
        type: "kpress-rendered-document",
        html: '<article class="kpress-doc">Wiki</article>',
        assets: assetManifest(),
      }),
    };
  };
  await fetchKpressRender({ path: "wiki.md" }, "rendered", {
    dedupKey: "wiki-source",
    profile: "document",
    sourceText: '<span data-mb-wiki-target="Note">Note</span>',
  });
  const body = JSON.parse(request?.options?.body || "null");
  if (
    request?.options?.method !== "POST" ||
    request?.options?.headers?.["content-type"] !== "application/json" ||
    body?.path !== "wiki.md" ||
    body?.source_text !== '<span data-mb-wiki-target="Note">Note</span>'
  ) {
    return {
      ok: false,
      detail: `unexpected transformed-source request ${JSON.stringify(request)}`,
    };
  }
  return { ok: true };
}

// ── Contract 8: plugins get a read-only host inventory facade ────────────

function check_file_catalog_bridge() {
  const facade = sandbox.metabrowser.fileCatalog;
  if (facade?.snapshot().complete !== false) {
    return { ok: false, detail: "missing empty file-catalog facade" };
  }
  let listener = null;
  const snapshot = Object.freeze({
    complete: true,
    files: Object.freeze([{ basename: "Note.md", path: "Note.md" }]),
    observedCount: 1,
    revision: 7,
    sourceSummary: Object.freeze({ feed: 1 }),
  });
  const detach = sandbox.MetabrowserPluginHost.attachFileCatalog({
    snapshot: () => snapshot,
    subscribe: (nextListener) => {
      listener = nextListener;
      return () => {
        listener = null;
      };
    },
  });
  let invalidations = 0;
  const unsubscribe = facade.subscribe(() => {
    invalidations += 1;
  });
  listener?.();
  const attached = facade.snapshot();
  unsubscribe();
  detach();
  if (
    attached !== snapshot ||
    invalidations !== 1 ||
    listener !== null ||
    facade.snapshot().complete !== false
  ) {
    return { ok: false, detail: "file-catalog bridge did not attach or dispose cleanly" };
  }
  return { ok: true };
}

// ── Contract 9: truncated text can be completed within the server cap ────

async function check_complete_text_fetch() {
  let request = null;
  sandbox.fetch = async (url, options) => {
    request = { options, url };
    return {
      ok: true,
      status: 200,
      json: async () => ({ type: "text", content: "complete source", content_truncated: false }),
    };
  };
  const controller = new AbortController();
  const content = await fetchCompleteText(
    {
      path: "large.md",
      raw: { content: "partial", content_max_preview_limit: 4096, content_truncated: true },
    },
    { signal: controller.signal },
  );
  const url = new URL(request?.url || "http://invalid");
  if (
    content !== "complete source" ||
    url.pathname !== "/api/file" ||
    url.searchParams.get("path") !== "large.md" ||
    url.searchParams.get("limit") !== "4096" ||
    request?.options?.signal !== controller.signal
  ) {
    return { ok: false, detail: `unexpected complete-text request ${JSON.stringify(request)}` };
  }
  return { ok: true };
}

async function check_path_text_fetch() {
  const requests = [];
  sandbox.fetch = async (url, options) => {
    requests.push({ options, url });
    return {
      ok: true,
      status: 200,
      json: async () =>
        requests.length === 1
          ? {
              type: "text",
              content: "partial",
              content_max_preview_limit: 4096,
              content_truncated: true,
            }
          : { type: "text", content: "complete source", content_truncated: false },
    };
  };
  const controller = new AbortController();
  const content = await fetchText({ path: "graph.md" }, { signal: controller.signal });
  const initial = new URL(requests[0]?.url || "http://invalid");
  const completed = new URL(requests[1]?.url || "http://invalid");
  if (
    content !== "complete source" ||
    requests.length !== 2 ||
    initial.pathname !== "/api/file" ||
    initial.searchParams.get("path") !== "graph.md" ||
    initial.searchParams.has("limit") ||
    completed.searchParams.get("limit") !== "4096" ||
    requests.some((request) => request.options?.signal !== controller.signal)
  ) {
    return { ok: false, detail: `unexpected path-text requests ${JSON.stringify(requests)}` };
  }
  return { ok: true };
}

// ── Contract 11: selected-kind plugin assets are ordered and deduplicated ─

async function check_selected_kind_plugin_assets() {
  const firstAppend = appended.length;
  sandbox.MetabrowserPluginHost.configureAssets({
    plugins: {
      fixture: {
        name: "fixture",
        module: "/plugin-static/fixture/index.js",
        scripts: ["/plugin-static/fixture/setup.js"],
        styles: ["/plugin-static/fixture/styles.css"],
      },
    },
    kinds: { "fixture-kind": ["fixture"] },
  });
  if (typeof sandbox.metabrowser.ensureKindAssets !== "function") {
    return { ok: false, detail: "metabrowser.ensureKindAssets is not public" };
  }
  const first = sandbox.metabrowser.ensureKindAssets("fixture-kind");
  const concurrent = sandbox.metabrowser.ensureKindAssets("fixture-kind");
  await new Promise((resolve) => setTimeout(resolve, 0));
  // The stylesheet and the module's preload go out together: neither is code that
  // runs, so neither waits for the other. tests/dom/plugin-view-helpers-session.js
  // holds what the plugin's code does wait for.
  const [stylesheet, preload] = appended.slice(firstAppend);
  if (
    appended.length !== firstAppend + 2 ||
    stylesheet?.getAttribute("rel") !== "stylesheet" ||
    preload?.getAttribute("rel") !== "modulepreload" ||
    preload.getAttribute("href") !== "/plugin-static/fixture/index.js"
  ) {
    return { ok: false, detail: "selected-kind stylesheet and module preload were not first" };
  }
  stylesheet.onload();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const script = appended.at(-1);
  if (script?.tagName !== "SCRIPT" || appended.length !== firstAppend + 3) {
    return { ok: false, detail: "selected-kind classic script was not loaded after styles" };
  }
  script.onload();
  await Promise.all([first, concurrent]);
  await sandbox.metabrowser.ensureKindAssets("fixture-kind");
  if (appended.length !== firstAppend + 3) {
    return { ok: false, detail: "selected-kind assets were loaded more than once" };
  }
  return { ok: true };
}

async function check_cached_plugin_stylesheet_settles_without_onload() {
  const firstAppend = appended.length;
  sandbox.MetabrowserPluginHost.configureAssets({
    plugins: {
      "cached-plugin": {
        name: "cached-plugin",
        module: "/plugin-static/cached-plugin/index.js",
        scripts: [],
        styles: ["/plugin-static/cached-plugin/styles.css"],
      },
    },
    kinds: { "cached-plugin-kind": ["cached-plugin"] },
  });
  cacheNextStylesheet = true;
  const outcome = await Promise.race([
    sandbox.metabrowser.ensureKindAssets("cached-plugin-kind").then(() => "settled"),
    new Promise((resolve) => setTimeout(() => resolve("timed-out"), 250)),
  ]);
  const stylesheet = appended[firstAppend];
  if (outcome !== "settled") {
    return { ok: false, detail: "cached plugin stylesheet did not settle" };
  }
  if (stylesheet?.tagName !== "LINK" || !stylesheet.sheet) {
    return { ok: false, detail: "cached plugin stylesheet was not the tested asset" };
  }
  return { ok: true };
}

async function check_same_kind_plugins_follow_manifest_order() {
  sandbox.MetabrowserPluginHost.configureAssets({
    plugins: {
      "order-first": {
        name: "order-first",
        module: "/plugin-static/order-first/index.js",
        scripts: [],
        styles: [],
      },
      "order-second": {
        name: "order-second",
        module: "/plugin-static/order-second/index.js",
        scripts: [],
        styles: [],
      },
    },
    kinds: { "ordered-kind": ["order-first", "order-second"] },
  });
  await sandbox.metabrowser.ensureKindAssets("ordered-kind");
  const registered = sandbox.metabrowser.getRegisteredView("ordered-kind", "main");
  if (registered?.owner !== "second") {
    return {
      ok: false,
      detail: `same-kind winner followed module timing: ${registered?.owner || "none"}`,
    };
  }
  return { ok: true };
}

// ── Contract: a declared provider's exports, by name ─────────────────────

async function check_plugins_load_returns_exports() {
  const plugins = sandbox.metabrowser.plugins;
  if (typeof plugins?.load !== "function" || !Object.isFrozen(plugins)) {
    return { ok: false, detail: "metabrowser.plugins.load is not public and fixed" };
  }
  if ("builtins" in sandbox.metabrowser) {
    return { ok: false, detail: "the retired builtins namespace is still public" };
  }
  sandbox.MetabrowserPluginHost.configureAssets({
    plugins: {
      provider: {
        name: "provider",
        module: "/plugin-static/provider/index.js",
        scripts: [],
        styles: [],
      },
      broken: { name: "broken", module: "/plugin-static/broken/index.js", scripts: [], styles: [] },
    },
    kinds: {},
  });
  const [first, second] = await Promise.all([plugins.load("provider"), plugins.load("provider")]);
  if (first.answer !== 42 || first !== second || providerImports !== 1) {
    return { ok: false, detail: "callers did not share one load of the provider's exports" };
  }
  if ((await plugins.load("provider")) !== first || providerImports !== 1) {
    return { ok: false, detail: "a settled provider was loaded again" };
  }
  const refusal = await plugins.load("absent").then(
    () => "resolved",
    (error) => String(error?.message),
  );
  if (!refusal.includes("no plugin absent")) {
    return { ok: false, detail: `an unknown plugin did not reject: ${refusal}` };
  }
  const failures = await Promise.all(
    [1, 2].map(() =>
      plugins.load("broken").then(
        () => "resolved",
        (error) => String(error?.message),
      ),
    ),
  );
  if (!failures.every((failure) => failure.includes("simulated provider module failure"))) {
    return { ok: false, detail: `a failed provider module did not reject: ${failures}` };
  }

  // A kind's table names only plugins the table holds.
  const badTable = (() => {
    try {
      sandbox.MetabrowserPluginHost.configureAssets({ plugins: {}, kinds: { k: ["ghost"] } });
      return "accepted";
    } catch (error) {
      return String(error?.message);
    }
  })();
  if (!badTable.includes("k names no plugin ghost")) {
    return { ok: false, detail: `a kind naming no plugin was accepted: ${badTable}` };
  }

  sandbox.MetabrowserPluginHost.configureAssets({
    plugins: {
      served: { name: "served", module: "/plugin-static/served/index.js", scripts: [], styles: [] },
      provider: {
        name: "provider",
        module: "/plugin-static/provider/index.js",
        scripts: [],
        styles: [],
      },
      broken: { name: "broken", module: "/plugin-static/broken/index.js", scripts: [], styles: [] },
      "assets-first": {
        name: "assets-first",
        module: "/plugin-static/assets-first/index.js",
        scripts: ["/plugin-static/assets-first/setup.js"],
        styles: ["/plugin-static/assets-first/styles.css"],
      },
    },
    kinds: { "served-kind": ["served"], "mixed-kind": ["broken", "provider"] },
  });

  // Loading a provider by name while its kind is selected is one import, and both settle.
  const [byName] = await Promise.all([
    plugins.load("served"),
    sandbox.metabrowser.ensureKindAssets("served-kind"),
  ]);
  if (byName?.served !== true || servedImports !== 1) {
    return { ok: false, detail: `a kind and a name did not share one load (${servedImports})` };
  }

  // A kind whose plugins include one that failed still resolves: its other plugins render.
  const mixed = await Promise.race([
    sandbox.metabrowser.ensureKindAssets("mixed-kind").then(
      () => "resolved",
      () => "rejected",
    ),
    new Promise((resolve) => setTimeout(() => resolve("timed-out"), 250)),
  ]);
  if (mixed !== "resolved") {
    return { ok: false, detail: `a kind with a failed plugin module ${mixed}` };
  }

  // A provider's stylesheet and script run before its exports are answered.
  const firstAppend = appended.length;
  let answered = false;
  const loading = plugins.load("assets-first").then((exports) => {
    answered = true;
    return exports;
  });
  await new Promise((resolve) => setTimeout(resolve, 0));
  const stylesheet = appended[firstAppend];
  if (stylesheet?.getAttribute("rel") !== "stylesheet" || answered) {
    return { ok: false, detail: "a provider was answered before its stylesheet loaded" };
  }
  stylesheet.onload();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const script = appended.at(-1);
  if (script?.tagName !== "SCRIPT" || answered || assetsFirstImportedAt !== -1) {
    return { ok: false, detail: "a provider's module ran before its script loaded" };
  }
  script.onload();
  const exports = await loading;
  if (exports?.ready !== true || assetsFirstImportedAt !== appended.length) {
    return { ok: false, detail: "a provider's exports did not follow its assets" };
  }
  return { ok: true };
}

// ── Contract: mountStructuredNodeTable loads /static/structured-tree.css on demand ──

async function check_mountStructuredNodeTable_loads_structured_tree_css() {
  structuredNodeTableMounts.length = 0;
  const fakeHost = { tag: "host" };
  const fakeReadPage = async () => ({ status: "ready" });
  const fakeOpenRecordTable = () => {};

  const cssLinks = () =>
    appended.filter(
      (el) =>
        el.tagName === "LINK" &&
        (el.rel || el.getAttribute("rel")) === "stylesheet" &&
        (el.href || el.getAttribute("href")) === "/static/structured-tree.css",
    );

  if (cssLinks().length !== 0) {
    return { ok: false, detail: "structured-tree.css was already loaded before mount" };
  }

  // 1. Cold mount requests /static/structured-tree.css; stylesheet error must not block mount.
  let firstResolved = false;
  const firstMount = sandbox.metabrowser
    .mountStructuredNodeTable(fakeHost, fakeReadPage, { openRecordTable: fakeOpenRecordTable })
    .then((handle) => {
      firstResolved = true;
      return handle;
    });
  await new Promise((resolve) => setTimeout(resolve, 0));
  const afterFirstRequest = cssLinks();
  if (afterFirstRequest.length !== 1 || firstResolved) {
    return {
      ok: false,
      detail: `expected 1 pending structured-tree.css link before settle, got ${afterFirstRequest.length} (resolved=${firstResolved})`,
    };
  }
  afterFirstRequest[0].onerror();
  await firstMount;
  if (
    structuredNodeTableMounts.length !== 1 ||
    structuredNodeTableMounts[0].host !== fakeHost ||
    structuredNodeTableMounts[0].readPage !== fakeReadPage ||
    typeof structuredNodeTableMounts[0].options?.partialNotice !== "function" ||
    structuredNodeTableMounts[0].options?.openRecordTable !== fakeOpenRecordTable
  ) {
    return {
      ok: false,
      detail: "mountStructuredNodeTable did not complete mount after stylesheet load failure",
    };
  }

  // 2. Next mount retries /static/structured-tree.css and caches the successful load.
  const secondMount = sandbox.metabrowser.mountStructuredNodeTable(fakeHost, fakeReadPage);
  await new Promise((resolve) => setTimeout(resolve, 0));
  const afterRetryRequest = cssLinks();
  if (afterRetryRequest.length !== 2) {
    return {
      ok: false,
      detail: `expected retry to append structured-tree.css again, got ${afterRetryRequest.length}`,
    };
  }
  afterRetryRequest[1].onload();
  await secondMount;

  // 3. Subsequent mountStructuredNodeTable and loadStructuredTree share the single loaded sheet.
  await sandbox.metabrowser.mountStructuredNodeTable(fakeHost, fakeReadPage);
  const treeApi = await sandbox.metabrowser.loadStructuredTree();
  if (cssLinks().length !== 2 || !treeApi?.preview) {
    return {
      ok: false,
      detail: `expected deduplicated structured-tree.css across Values and Tree, got ${cssLinks().length} links`,
    };
  }
  return { ok: true };
}

// ── Driver ────────────────────────────────────────────────────────────────

(async () => {
  const stylesheet = await check_loadStylesheet_waits_for_onload();
  const dedup = await check_fetchKpressRender_aborts_previous();
  const errorProp = await check_fetchKpressRender_throws_on_error();
  const assetRetry = await check_failed_kpress_assets_retry();
  const cachedStylesheet = await check_cached_stylesheet_settles();
  const assetFailureFallback = await check_render_survives_asset_failure();
  const transformedSource = await check_transformed_source_uses_post();
  const fileCatalog = check_file_catalog_bridge();
  const completeText = await check_complete_text_fetch();
  const pathText = await check_path_text_fetch();
  const selectedKindAssets = await check_selected_kind_plugin_assets();
  const cachedPluginStylesheet = await check_cached_plugin_stylesheet_settles_without_onload();
  const sameKindOrder = await check_same_kind_plugins_follow_manifest_order();
  const pluginsLoad = await check_plugins_load_returns_exports();
  const loadMore = check_load_more_runs_only_registered_actions();
  const structuredNodeTableCss = await check_mountStructuredNodeTable_loads_structured_tree_css();

  process.stdout.write(
    `${JSON.stringify({ stylesheet, dedup, errorProp, assetRetry, cachedStylesheet, assetFailureFallback, transformedSource, fileCatalog, completeText, pathText, selectedKindAssets, cachedPluginStylesheet, sameKindOrder, pluginsLoad, loadMore, structuredNodeTableCss })}\n`,
  );

  if (
    !stylesheet.ok ||
    !dedup.ok ||
    !errorProp.ok ||
    !assetRetry.ok ||
    !cachedStylesheet.ok ||
    !assetFailureFallback.ok ||
    !transformedSource.ok ||
    !fileCatalog.ok ||
    !completeText.ok ||
    !pathText.ok ||
    !selectedKindAssets.ok ||
    !cachedPluginStylesheet.ok ||
    !sameKindOrder.ok ||
    !pluginsLoad.ok ||
    !loadMore.ok ||
    !structuredNodeTableCss.ok
  ) {
    process.exit(1);
  }
})().catch((err) => fail(err?.stack ? err.stack : String(err)));
