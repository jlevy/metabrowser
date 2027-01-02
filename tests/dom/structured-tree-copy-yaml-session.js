// Browserless session for on-demand Copy-as-YAML in Tree view (`structured/index.js` + `copy-button.js`).
// Runs real production `structured/index.js`, `copy-button.js`, and SDK `showCopyResult`/`ownDelegate`.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { FakeElement } = require("./pulls-test-dom.js");
const { createSdkSandbox } = require("./sdk-sandbox.js");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const repoRoot = path.resolve(__dirname, "../..");
const structuredUrl = pathToFileURL(
  path.join(repoRoot, "src/metabrowser/builtin_plugins/structured/index.js"),
).href;
const copyButtonUrl = pathToFileURL(
  path.join(repoRoot, "src/metabrowser/static/copy-button.js"),
).href;

class SessionElement extends FakeElement {
  appendChild(node) {
    this.append(node);
    return node;
  }
  find(predicate) {
    if (predicate(this)) {
      return this;
    }
    for (const child of this.childNodes) {
      if (child instanceof SessionElement) {
        const hit = child.find(predicate);
        if (hit) {
          return hit;
        }
      }
    }
    return null;
  }
}

const turn = () => new Promise(setImmediate);

async function main() {
  const { createCopyButton } = await import(copyButtonUrl);
  const feedbackTimers = [];
  const winListeners = new Map();
  const sandbox = createSdkSandbox({
    setTimeout: (callback) => {
      feedbackTimers.push(callback);
      return feedbackTimers.length;
    },
  });

  const body = new SessionElement("body");
  const doc = {
    body,
    defaultView: null,
    createElement: (tag) => new SessionElement(tag),
  };

  const writes = [];
  let clipboardWriteCalls = 0;
  let clipboardMode = "write";

  const view = {
    document: doc,
    ClipboardItem: class {
      constructor(parts) {
        this.parts = parts;
      }
    },
    navigator: {
      clipboard: {
        write([item]) {
          clipboardWriteCalls += 1;
          return Promise.resolve(item.parts["text/plain"])
            .then((blob) => blob.text())
            .then((text) => {
              writes.push(text);
            });
        },
        writeText(value) {
          writes.push(value);
          return Promise.resolve();
        },
      },
    },
    addEventListener(type, fn) {
      const list = winListeners.get(type) ?? [];
      list.push(fn);
      winListeners.set(type, list);
    },
    removeEventListener(type, fn) {
      const list = winListeners.get(type) ?? [];
      const idx = list.indexOf(fn);
      if (idx !== -1) {
        list.splice(idx, 1);
      }
      winListeners.set(type, list);
    },
    dispatchEvent(evt) {
      for (const fn of [...(winListeners.get(evt.type) ?? [])]) {
        fn(evt);
      }
    },
    metabrowser: null,
  };
  doc.defaultView = view;
  globalThis.document = doc;
  globalThis.window = view;

  const views = new Map();
  const requests = [];
  let fetchHandler;
  let createCopyButtonImpl = (targetDoc, label, readText, signal) =>
    createCopyButton(targetDoc, label, readText, signal);
  let inlineDisposes = 0;
  let sourceFallbacks = 0;
  const mountedByContainer = new WeakMap();

  const mb = {
    perf: { measure: (_name, fn) => fn() },
    icons: { copy: "<svg></svg>" },
    ownDelegate: sandbox.metabrowser.ownDelegate,
    showCopyResult: sandbox.metabrowser.showCopyResult,
    navigation: { open: () => Promise.resolve() },
    renderSourceView(container, _raw) {
      sourceFallbacks += 1;
      container.innerHTML = "<pre>source</pre>";
    },
    createCopyButton: async (targetDoc, label, readText, signal) =>
      createCopyButtonImpl(targetDoc, label, readText, signal),
    loadStructuredTree: async () => ({
      expansion: {},
      materializeRows: () => [],
      renderRowHtml: () => "",
      formatValue: () => "",
      generateStructuredPreview: () => "",
      calculateOptimalExpansion: () => new Set(),
      renderInlineTree(mount, parsed) {
        mountedByContainer.set(mount.parentNode?.parentNode ?? mount, parsed);
        return {
          dispose() {
            inlineDisposes += 1;
          },
        };
      },
    }),
    registerView(kind, viewId, spec) {
      views.set(`${kind}:${viewId}`, spec);
    },
    fetchPluginData(plugin, route, params, opts) {
      requests.push({ plugin, route, params: { ...params }, hasSignal: Boolean(opts?.signal) });
      return fetchHandler(plugin, route, params, opts);
    },
  };
  view.metabrowser = mb;
  sandbox.metabrowser.icons = mb.icons;

  await import(structuredUrl);
  const treeView = views.get("structured:tree");
  assert.ok(treeView, "structured:tree must register");

  // 1. Standard JSON file: mount does NOT fetch projection=yaml and has no hidden <code>.
  //    First click fetches once via ClipboardItem promise (WebKit-safe), second click uses cache.
  fetchHandler = async (_plugin, _route, params) => {
    if (params.projection === "yaml") {
      return {
        type: "structured_yaml",
        path: params.path,
        ext: ".json",
        mtime_hash: "rev-1",
        size: 22,
        pretty_yaml: "a: 1\nb:\n  - 2\n  - 3\n",
        node_count: 5,
        max_depth: 2,
        comments_supported: false,
        parse_error: null,
        truncated: false,
        yaml_truncated: false,
      };
    }
    return {
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: "rev-1",
      size: 22,
      parsed: { a: 1, b: [2, 3] },
      node_count: 5,
      max_depth: 2,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    };
  };

  const host1 = doc.createElement("div");
  body.append(host1);
  const handle1 = await treeView.render(host1, { path: "data.json", raw: { mtime_hash: "rev-1" } });
  const hiddenCode = host1.find((el) => el.localName === "code");
  assert.equal(hiddenCode, null, "Tree mount must not create a hidden <code> YAML buffer");
  const btn1 = host1.find((el) => el.localName === "button");
  assert.ok(btn1, "Copy as YAML button must render when yaml_available is true");
  assert.equal(btn1.getAttribute("aria-label"), "Copy as YAML");
  assert.equal(btn1.dataset.mbCopyLabel, "Copy as YAML");
  assert.equal(btn1.dataset.mbCopy, undefined, "async copy button must not set data-mb-copy");
  assert.equal(
    requests.filter((r) => r.params.projection === "yaml").length,
    0,
    "initial Tree render must issue zero ?projection=yaml fetches",
  );

  // First click: Clipboard.write starts synchronously during click handler.
  const writeCallsBefore = clipboardWriteCalls;
  btn1.listeners.get("click")();
  assert.equal(
    clipboardWriteCalls,
    writeCallsBefore + 1,
    "Clipboard.write must start synchronously on click for WebKit gesture safety",
  );
  await turn();
  await turn();
  assert.equal(writes.at(-1), "a: 1\nb:\n  - 2\n  - 3\n");
  assert.equal(btn1.dataset.tipText, "Copied");
  assert.equal(btn1.classList.contains("copied"), true);
  feedbackTimers.pop()();
  assert.equal(btn1.dataset.tipText, "Copy as YAML");
  assert.equal(btn1.classList.contains("copied"), false);
  const yamlFetchesAfterFirstClick = requests.filter((r) => r.params.projection === "yaml").length;
  assert.equal(yamlFetchesAfterFirstClick, 1);
  assert.equal(requests.at(-1).params.mtime_hash, "rev-1");

  // Second click: reuses cached YAML with zero additional fetches.
  btn1.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(
    requests.filter((r) => r.params.projection === "yaml").length,
    1,
    "repeat Copy as YAML clicks must reuse cached YAML without refetching",
  );
  assert.equal(writes.length, 2);
  feedbackTimers.pop()();

  // 2. Over-budget file (`yaml_available: false`): Copy as YAML button is omitted.
  fetchHandler = async (_plugin, _route, params) => ({
    type: "structured",
    path: params.path,
    ext: ".json",
    mtime_hash: "rev-big",
    size: 900_000,
    parsed: { many: true },
    node_count: 20_000,
    max_depth: 2,
    comments_supported: false,
    parse_error: null,
    truncated: false,
    yaml_available: false,
  });
  const hostBig = doc.createElement("div");
  body.append(hostBig);
  const handleBig = await treeView.render(hostBig, {
    path: "big.json",
    raw: { mtime_hash: "rev-big" },
  });
  assert.equal(
    hostBig.find((el) => el.localName === "button"),
    null,
    "over-budget Tree view must omit Copy as YAML button",
  );

  // 3. Disposing container A must NOT dispose or abort retained container B.
  const disposesBeforeBig = inlineDisposes;
  handleBig.dispose();
  assert.equal(inlineDisposes, disposesBeforeBig + 1);
  // host1's cached copy still works because disposing hostBig did not abort host1!
  const writesBeforeRetainedClick = writes.length;
  btn1.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.length, writesBeforeRetainedClick + 1);
  feedbackTimers.pop()();
  treeView.dispose(host1);
  assert.equal(inlineDisposes, disposesBeforeBig + 2);
  // Double-dispose is idempotent.
  handle1.dispose();
  assert.equal(inlineDisposes, disposesBeforeBig + 2);

  // 4. Failure handling (`yaml_truncated: true` or 409 changed): writes nothing, shows "Copy failed", does not cache failure.
  let yamlAttempt = 0;
  fetchHandler = async (_plugin, _route, params) => {
    if (params.projection === "yaml") {
      yamlAttempt += 1;
      if (yamlAttempt === 1) {
        return {
          type: "structured_yaml",
          path: params.path,
          ext: ".json",
          mtime_hash: "rev-retry",
          size: 50,
          pretty_yaml: "",
          node_count: 20_000,
          max_depth: 2,
          comments_supported: false,
          parse_error: null,
          truncated: false,
          yaml_truncated: true,
        };
      }
      return {
        type: "structured_yaml",
        path: params.path,
        ext: ".json",
        mtime_hash: "rev-retry",
        size: 50,
        pretty_yaml: "recovered: true\n",
        node_count: 2,
        max_depth: 1,
        comments_supported: false,
        parse_error: null,
        truncated: false,
        yaml_truncated: false,
      };
    }
    return {
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: "rev-retry",
      size: 50,
      parsed: { recovered: true },
      node_count: 2,
      max_depth: 1,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    };
  };
  const hostRetry = doc.createElement("div");
  body.append(hostRetry);
  const handleRetry = await treeView.render(hostRetry, {
    path: "retry.json",
    raw: { mtime_hash: "rev-retry" },
  });
  const btnRetry = hostRetry.find((el) => el.localName === "button");
  const writesBeforeFail = writes.length;
  btnRetry.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.length, writesBeforeFail, "yaml_truncated must write nothing to clipboard");
  assert.equal(btnRetry.dataset.tipText, "Copy failed");
  feedbackTimers.pop()();
  // Retry succeeds because the failed attempt was not cached.
  btnRetry.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.at(-1), "recovered: true\n");
  assert.equal(btnRetry.dataset.tipText, "Copied");
  feedbackTimers.pop()();
  handleRetry.dispose();

  // 5. Abort / dispose safety while `?projection=yaml` is in flight (using writeText fallback too).
  clipboardMode = "writeText";
  view.ClipboardItem = undefined;
  view.navigator.clipboard.write = undefined;
  let resolveSlowYaml;
  let sawAbort = false;
  fetchHandler = (_plugin, _route, params, opts) => {
    if (params.projection === "yaml") {
      return new Promise((resolve) => {
        opts?.signal?.addEventListener("abort", () => {
          sawAbort = true;
        });
        resolveSlowYaml = () =>
          resolve({
            type: "structured_yaml",
            path: params.path,
            ext: ".json",
            mtime_hash: "rev-abort",
            size: 10,
            pretty_yaml: "late: true\n",
            node_count: 2,
            max_depth: 1,
            comments_supported: false,
            parse_error: null,
            truncated: false,
            yaml_truncated: false,
          });
      });
    }
    return Promise.resolve({
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: "rev-abort",
      size: 10,
      parsed: { late: true },
      node_count: 2,
      max_depth: 1,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    });
  };
  const hostAbort = doc.createElement("div");
  body.append(hostAbort);
  const handleAbort = await treeView.render(hostAbort, {
    path: "abort.json",
    raw: { mtime_hash: "rev-abort" },
  });
  const btnAbort = hostAbort.find((el) => el.localName === "button");
  const writesBeforeAbort = writes.length;
  btnAbort.listeners.get("click")();
  handleAbort.dispose();
  assert.equal(sawAbort, true, "dispose() must abort in-flight ?projection=yaml fetch");
  resolveSlowYaml();
  await turn();
  await turn();
  assert.equal(writes.length, writesBeforeAbort, "disposed fetch must not write to clipboard");
  assert.equal(btnAbort.dataset.tipText, "Copy failed");
  feedbackTimers.pop()();

  // 6. Pinned Git revision wire identity + blob OID mtime_hash (writeText path).
  const pinWire = "g1-YQ/g1-cGF5bG9hZC5qc29u";
  const pinOid = "e7aca33e6d951936387247320c40b0ee8321df7a";
  fetchHandler = async (_plugin, _route, params) => {
    if (params.projection === "yaml") {
      return {
        type: "structured_yaml",
        path: params.path,
        ext: ".json",
        mtime_hash: pinOid,
        size: 25,
        pretty_yaml: "k: 1\n",
        node_count: 2,
        max_depth: 1,
        comments_supported: false,
        parse_error: null,
        truncated: false,
        yaml_truncated: false,
      };
    }
    return {
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: pinOid,
      size: 25,
      parsed: { k: 1 },
      node_count: 2,
      max_depth: 1,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    };
  };
  const hostPin = doc.createElement("div");
  body.append(hostPin);
  const handlePin = await treeView.render(hostPin, { path: pinWire, raw: { oid: pinOid } });
  const btnPin = hostPin.find((el) => el.localName === "button");
  btnPin.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.at(-1), "k: 1\n");
  assert.deepEqual(requests.at(-1).params, {
    path: pinWire,
    projection: "yaml",
    mtime_hash: pinOid,
  });
  feedbackTimers.pop()();
  handlePin.dispose();

  // 7. A1 regression: view-composition.js tears down a retained pane by calling BOTH
  //    handle.dispose() and renderer.dispose(container). That must NEVER fall through
  //    to dispose a different live active Tree view, nor may disposing a parse_error /
  //    unregistered container affect the active Tree view.
  fetchHandler = async (_plugin, _route, params) => {
    if (params.projection === "yaml") {
      return {
        type: "structured_yaml",
        path: params.path,
        ext: ".json",
        mtime_hash: `rev-${params.path}`,
        size: 16,
        pretty_yaml: `file: ${params.path}\n`,
        node_count: 2,
        max_depth: 1,
        comments_supported: false,
        parse_error: null,
        truncated: false,
        yaml_truncated: false,
      };
    }
    if (params.path === "broken.json") {
      return {
        type: "structured",
        path: params.path,
        ext: ".json",
        mtime_hash: "rev-broken",
        size: 8,
        parsed: null,
        node_count: 0,
        max_depth: 0,
        comments_supported: false,
        parse_error: "JSONDecodeError: bad",
        truncated: false,
        yaml_available: false,
      };
    }
    return {
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: `rev-${params.path}`,
      size: 16,
      parsed: { file: params.path },
      node_count: 2,
      max_depth: 1,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    };
  };
  const hostRetainedA = doc.createElement("div");
  const hostActiveB = doc.createElement("div");
  const hostBroken = doc.createElement("div");
  const hostUnregistered = doc.createElement("div");
  body.append(hostRetainedA, hostActiveB, hostBroken, hostUnregistered);

  const handleRetainedA = await treeView.render(hostRetainedA, {
    path: "retained-a.json",
    raw: { mtime_hash: "rev-retained-a.json" },
  });
  const handleActiveB = await treeView.render(hostActiveB, {
    path: "active-b.json",
    raw: { mtime_hash: "rev-active-b.json" },
  });
  const btnActiveB = hostActiveB.find((el) => el.localName === "button");
  assert.ok(btnActiveB, "active hostB must mount a Copy as YAML button");

  const disposesBeforeEvictA = inlineDisposes;
  // Exact view-composition.js teardown sequence on retained pane A while B is active:
  handleRetainedA.dispose();
  treeView.dispose(hostRetainedA);
  assert.equal(
    inlineDisposes,
    disposesBeforeEvictA + 1,
    "evicting retained hostA must dispose ONLY hostA and never active hostB",
  );

  // Disposing a parse_error fallback container and an unregistered container while B is active:
  await treeView.render(hostBroken, {
    path: "broken.json",
    raw: { mtime_hash: "rev-broken" },
  });
  assert.ok(sourceFallbacks >= 1, "parse_error must take source fallback");
  treeView.dispose(hostBroken);
  treeView.dispose(hostUnregistered);
  assert.equal(
    inlineDisposes,
    disposesBeforeEvictA + 1,
    "disposing fallback/unregistered containers must never dispose active hostB",
  );

  // Active hostB's Copy-as-YAML button must still be live and un-aborted.
  const writesBeforeActiveB = writes.length;
  btnActiveB.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.length, writesBeforeActiveB + 1);
  assert.equal(writes.at(-1), "file: active-b.json\n");
  feedbackTimers.pop()();
  handleActiveB.dispose();
  treeView.dispose(hostActiveB);
  assert.equal(inlineDisposes, disposesBeforeEvictA + 2);

  // 8. A5 regression: overlapping slow-then-fast renderTree on the same connected container
  //    must keep the newer mount intact across both `await` points (fetch + createCopyButton),
  //    and disposeTree(container) while in-flight must prevent late paint.
  let resolveSlowParsed;
  fetchHandler = (_plugin, _route, params) => {
    if (params.projection === "yaml") {
      return Promise.resolve({
        type: "structured_yaml",
        path: params.path,
        ext: ".json",
        mtime_hash: `rev-${params.path}`,
        size: 16,
        pretty_yaml: `winner: ${params.path}\n`,
        node_count: 2,
        max_depth: 1,
        comments_supported: false,
        parse_error: null,
        truncated: false,
        yaml_truncated: false,
      });
    }
    if (params.path === "slow-fetch.json") {
      return new Promise((resolve) => {
        resolveSlowParsed = () =>
          resolve({
            type: "structured",
            path: params.path,
            ext: ".json",
            mtime_hash: "rev-slow-fetch.json",
            size: 16,
            parsed: { winner: "stale-slow" },
            node_count: 2,
            max_depth: 1,
            comments_supported: false,
            parse_error: null,
            truncated: false,
            yaml_available: true,
          });
      });
    }
    return Promise.resolve({
      type: "structured",
      path: params.path,
      ext: ".json",
      mtime_hash: `rev-${params.path}`,
      size: 16,
      parsed: { winner: "fresh-fast" },
      node_count: 2,
      max_depth: 1,
      comments_supported: false,
      parse_error: null,
      truncated: false,
      yaml_available: true,
    });
  };
  const hostRaceFetch = doc.createElement("div");
  body.append(hostRaceFetch);
  const slowFetchRender = treeView.render(hostRaceFetch, {
    path: "slow-fetch.json",
    raw: { mtime_hash: "rev-slow-fetch.json" },
  });
  const fastFetchHandle = await treeView.render(hostRaceFetch, {
    path: "fast-fetch.json",
    raw: { mtime_hash: "rev-fast-fetch.json" },
  });
  const disposesBeforeSlowSettle = inlineDisposes;
  resolveSlowParsed();
  const slowFetchResult = await slowFetchRender;
  assert.equal(slowFetchResult, undefined, "superseded slow renderTree must bail out");
  assert.equal(
    inlineDisposes,
    disposesBeforeSlowSettle,
    "superseded slow renderTree must not dispose newer fast mount",
  );
  assert.deepEqual(
    mountedByContainer.get(hostRaceFetch),
    { winner: "fresh-fast" },
    "hostRaceFetch must keep the newer fast mount's parsed tree",
  );
  const btnRaceFetch = hostRaceFetch.find((el) => el.localName === "button");
  btnRaceFetch.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.at(-1), "winner: fast-fetch.json\n");
  feedbackTimers.pop()();
  fastFetchHandle.dispose();
  treeView.dispose(hostRaceFetch);

  // 8b. Overlap across the second await (`mb.createCopyButton`).
  let resolveSlowCopyBtn;
  let slowCopyBtnSignal;
  let copyBtnAttempt = 0;
  createCopyButtonImpl = (targetDoc, label, readText, signal) => {
    copyBtnAttempt += 1;
    if (copyBtnAttempt === 1) {
      slowCopyBtnSignal = signal;
      return new Promise((resolve) => {
        resolveSlowCopyBtn = () => resolve(createCopyButton(targetDoc, label, readText, signal));
      });
    }
    return createCopyButton(targetDoc, label, readText, signal);
  };
  const hostRaceBtn = doc.createElement("div");
  body.append(hostRaceBtn);
  const slowBtnRender = treeView.render(hostRaceBtn, {
    path: "slow-btn.json",
    raw: { mtime_hash: "rev-slow-btn.json" },
  });
  await turn();
  const fastBtnHandle = await treeView.render(hostRaceBtn, {
    path: "fast-btn.json",
    raw: { mtime_hash: "rev-fast-btn.json" },
  });
  const disposesBeforeSlowBtnSettle = inlineDisposes;
  resolveSlowCopyBtn();
  const slowBtnResult = await slowBtnRender;
  assert.equal(slowBtnResult, undefined, "superseded renderTree after createCopyButton must bail");
  assert.equal(slowCopyBtnSignal?.aborted, true, "superseded copyController must be aborted");
  assert.equal(
    inlineDisposes,
    disposesBeforeSlowBtnSettle,
    "superseded renderTree after createCopyButton must not dispose newer mount",
  );
  const btnRaceBtn = hostRaceBtn.find((el) => el.localName === "button");
  btnRaceBtn.listeners.get("click")();
  await turn();
  await turn();
  assert.equal(writes.at(-1), "winner: fast-btn.json\n");
  feedbackTimers.pop()();
  fastBtnHandle.dispose();
  treeView.dispose(hostRaceBtn);
  createCopyButtonImpl = (targetDoc, label, readText, signal) =>
    createCopyButton(targetDoc, label, readText, signal);

  // 8c. disposeTree(container) while renderTree is in-flight cancels mount on same connected container.
  let resolveCancelledParsed;
  fetchHandler = () =>
    new Promise((resolve) => {
      resolveCancelledParsed = () =>
        resolve({
          type: "structured",
          path: "cancelled.json",
          ext: ".json",
          mtime_hash: "rev-cancelled",
          size: 10,
          parsed: { cancelled: true },
          node_count: 2,
          max_depth: 1,
          comments_supported: false,
          parse_error: null,
          truncated: false,
          yaml_available: true,
        });
    });
  const hostCancelled = doc.createElement("div");
  body.append(hostCancelled);
  const cancelledRender = treeView.render(hostCancelled, {
    path: "cancelled.json",
    raw: { mtime_hash: "rev-cancelled" },
  });
  treeView.dispose(hostCancelled);
  resolveCancelledParsed();
  const cancelledResult = await cancelledRender;
  assert.equal(cancelledResult, undefined);
  assert.equal(
    hostCancelled.find((el) => el.localName === "button"),
    null,
  );

  console.log(
    JSON.stringify(
      {
        clipboardModes: ["write", clipboardMode],
        initialYamlFetches: 0,
        cachedRepeatYamlFetches: yamlFetchesAfterFirstClick,
        overBudgetButtonOmitted: true,
        failedAttemptRetried: true,
        abortedOnDispose: sawAbort,
        retainedPaneIsolated: true,
        concurrentMountPreservedNewest: true,
        pinnedRevisionForwarded: {
          path: pinWire,
          projection: "yaml",
          mtime_hash: pinOid,
        },
        copiedPayloads: writes,
      },
      null,
      2,
    ),
  );
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
