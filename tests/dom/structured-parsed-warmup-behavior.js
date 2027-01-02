// Browserless invariant checks for `structured/index.js` T2 `/parsed` LRU prefetch,
// single-flight coalescing, T4 abort recovery, dispose cancellation, and cache invalidation.

const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const emitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  emitWarning.call(process, warning, ...rest);
};

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const structuredUrl = pathToFileURL(
  path.join(repoRoot, "src/metabrowser/builtin_plugins/structured/index.js"),
).href;

function createEl(tag) {
  const attrs = new Map();
  return {
    tagName: String(tag).toUpperCase(),
    className: "",
    dataset: {},
    style: {},
    isConnected: true,
    children: [],
    ownerDocument: null,
    innerHTML: "",
    textContent: "",
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.get(k) ?? null;
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    appendChild(n) {
      this.children.push(n);
      return n;
    },
    replaceChildren(...nodes) {
      this.children = [...nodes];
    },
    addEventListener() {},
  };
}

async function main() {
  const winListeners = new Map();
  const doc = {
    createElement(tag) {
      const el = createEl(tag);
      el.ownerDocument = doc;
      return el;
    },
  };
  globalThis.document = doc;
  globalThis.window = {
    document: doc,
    addEventListener(type, fn) {
      const list = winListeners.get(type) ?? [];
      list.push(fn);
      winListeners.set(type, list);
    },
    dispatchEvent(evt) {
      for (const fn of [...(winListeners.get(evt.type) ?? [])]) {
        fn(evt);
      }
    },
  };

  const views = new Map();
  const fetchCalls = [];
  let fetchImpl = async (plugin, route, params) => {
    fetchCalls.push({ plugin, route, params });
    return {
      parsed: { path: params.path, ok: true },
      yaml_available: true,
      parse_error: null,
      truncated: false,
    };
  };
  const warmupQueue = [];
  const renderedTrees = [];
  const inventoryListeners = new Set();
  let tableDisposed = 0;
  let tableSuspended = 0;
  let tableResumed = 0;
  let mountTableImpl = async () =>
    Object.freeze({
      ready: Promise.resolve(),
      suspend() {
        tableSuspended += 1;
      },
      resume() {
        tableResumed += 1;
      },
      dispose() {
        tableDisposed += 1;
      },
    });

  globalThis.window.metabrowser = {
    perf: { measure: (_name, fn) => fn() },
    icons: { copy: "Copy" },
    ownDelegate() {},
    navigation: { open: () => Promise.resolve() },
    loadStructuredTree: async () => ({
      expansion: {},
      materializeRows: () => [],
      renderRowHtml: () => "",
      formatValue: () => "",
      generateStructuredPreview: () => "",
      calculateOptimalExpansion: () => new Set(),
      renderInlineTree(_mount, parsed) {
        renderedTrees.push(parsed);
        return { dispose() {} };
      },
    }),
    registerView(kind, viewId, spec) {
      views.set(`${kind}:${viewId}`, spec);
    },
    fetchPluginData(plugin, route, params, opts) {
      return fetchImpl(plugin, route, params, opts);
    },
    createStructuredPageReader: () => ({
      table: async () => ({}),
      copyRow: async () => "",
      loadMore: async () => ({}),
    }),
    mountStructuredNodeTable: (...args) => mountTableImpl(...args),
    onInventoryChange(fn) {
      inventoryListeners.add(fn);
      return () => inventoryListeners.delete(fn);
    },
    warmup: {
      registerWarmup(tier, id, fn, opts) {
        let cancelled = false;
        const entry = {
          tier,
          id,
          opts,
          get cancelled() {
            return cancelled;
          },
          run(signal) {
            if (cancelled) {
              return undefined;
            }
            return fn({ signal: signal ?? new AbortController().signal, generation: 1 });
          },
        };
        warmupQueue.push(entry);
        return () => {
          cancelled = true;
        };
      },
    },
  };

  const mod = await import(structuredUrl);
  const tableView = views.get("structured:table");
  const treeView = views.get("structured:tree");
  assert.ok(tableView && treeView, "structured table and tree views must register");

  // 1. Table mount schedules T2 `/parsed` warmup -> Tree click renders with 0 fetches.
  const host1 = doc.createElement("div");
  const handle1 = await tableView.render(host1, {
    path: "config.json",
    raw: { mtime_hash: "rev-1" },
  });
  assert.equal(warmupQueue.length, 1);
  assert.equal(warmupQueue[0].tier, "T2");
  assert.equal(warmupQueue[0].id, "structured:parsed:config.json");
  assert.equal(warmupQueue[0].opts.scope, "file:config.json");
  await warmupQueue.shift().run();
  assert.equal(fetchCalls.length, 1, "T2 warmup must prefetch /parsed once");

  const treeHost1 = doc.createElement("div");
  await treeView.render(treeHost1, { path: "config.json", raw: { mtime_hash: "rev-1" } });
  assert.equal(fetchCalls.length, 1, "Tree mount must consume cached /parsed with 0 fetches");
  assert.deepEqual(renderedTrees.at(-1), { path: "config.json", ok: true });
  handle1.dispose();
  assert.equal(tableDisposed, 1, "wrapped dispose must delegate to underlying table handle");

  // 2. Disposing table before T2 executes cancels the warmup cleanly (0 fetches).
  const host2 = doc.createElement("div");
  const handle2 = await tableView.render(host2, {
    path: "cancelled.yaml",
    raw: { mtime_hash: "rev-2" },
  });
  assert.equal(warmupQueue.length, 1);
  handle2.dispose();
  assert.equal(warmupQueue[0].cancelled, true, "dispose must cancel pending T2 warmup");
  await warmupQueue.shift().run();
  assert.equal(fetchCalls.length, 1, "cancelled warmup must issue 0 fetches");

  // 3. Single-flight coalescing while T2 prefetch is in flight.
  let resolveSlow;
  const origFetch = fetchImpl;
  fetchImpl = (plugin, route, params) => {
    fetchCalls.push({ plugin, route, params });
    return new Promise((resolve) => {
      resolveSlow = () =>
        resolve({
          parsed: { path: params.path, singleFlight: true },
          yaml_available: true,
          parse_error: null,
          truncated: false,
        });
    });
  };
  const host3 = doc.createElement("div");
  const handle3 = await tableView.render(host3, {
    path: "slow.json",
    raw: { mtime_hash: "rev-3" },
  });
  const t2Inflight = warmupQueue.shift().run();
  const treeInflight = treeView.render(doc.createElement("div"), {
    path: "slow.json",
    raw: { mtime_hash: "rev-3" },
  });
  assert.equal(fetchCalls.length, 2, "concurrent Tree mount must join in-flight T2 prefetch");
  resolveSlow();
  await Promise.all([t2Inflight, treeInflight]);
  assert.deepEqual(renderedTrees.at(-1), { path: "slow.json", singleFlight: true });
  handle3.dispose();

  // 4a. T4 Tree click joining an in-flight T2 prefetch SURVIVES T2 abort with 0 duplicate fetches!
  let resolveJoined;
  let joinedUnderlyingAborted = false;
  const fetchesBefore4a = fetchCalls.length;
  fetchImpl = (plugin, route, params, opts) => {
    fetchCalls.push({ plugin, route, params });
    return new Promise((resolve, reject) => {
      opts?.signal?.addEventListener("abort", () => {
        joinedUnderlyingAborted = true;
        const err = new Error("aborted");
        err.name = "AbortError";
        reject(err);
      });
      resolveJoined = () =>
        resolve({
          parsed: { path: params.path, survivedT2Abort: true },
          yaml_available: true,
          parse_error: null,
          truncated: false,
        });
    });
  };
  const host4 = doc.createElement("div");
  const handle4 = await tableView.render(host4, {
    path: "abortable.json",
    raw: { mtime_hash: "rev-4" },
  });
  const abortCtrl = new AbortController();
  const abortedT2 = warmupQueue.shift().run(abortCtrl.signal);
  const treeJoined = treeView.render(doc.createElement("div"), {
    path: "abortable.json",
    raw: { mtime_hash: "rev-4" },
  });
  // Abort T2 while Tree is attached — shared underlying fetch must NOT be aborted.
  abortCtrl.abort();
  await abortedT2;
  assert.equal(
    joinedUnderlyingAborted,
    false,
    "aborting T2 signal must not abort shared /parsed fetch while Tree consumer is attached",
  );
  assert.equal(
    fetchCalls.length,
    fetchesBefore4a + 1,
    "joined Tree mount must not issue a duplicate /parsed fetch when T2 aborts",
  );
  resolveJoined();
  await treeJoined;
  assert.deepEqual(renderedTrees.at(-1), { path: "abortable.json", survivedT2Abort: true });
  handle4.dispose();

  // 4b. Sole-consumer T2 abort DOES abort the underlying fetch, and subsequent Tree mount recovers.
  let soleAborted = false;
  let soleAttempt = 0;
  fetchImpl = (plugin, route, params, opts) => {
    fetchCalls.push({ plugin, route, params });
    soleAttempt += 1;
    if (soleAttempt === 1) {
      return new Promise((_resolve, reject) => {
        opts?.signal?.addEventListener("abort", () => {
          soleAborted = true;
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    }
    return Promise.resolve({
      parsed: { path: params.path, recovered: true },
      yaml_available: true,
      parse_error: null,
      truncated: false,
    });
  };
  const host4b = doc.createElement("div");
  const handle4b = await tableView.render(host4b, {
    path: "sole-abort.json",
    raw: { mtime_hash: "rev-4b" },
  });
  const soleCtrl = new AbortController();
  const soleT2 = warmupQueue.shift().run(soleCtrl.signal);
  soleCtrl.abort();
  await soleT2;
  assert.equal(soleAborted, true, "aborting sole T2 consumer must abort underlying /parsed fetch");
  await treeView.render(doc.createElement("div"), {
    path: "sole-abort.json",
    raw: { mtime_hash: "rev-4b" },
  });
  assert.deepEqual(renderedTrees.at(-1), { path: "sole-abort.json", recovered: true });
  handle4b.dispose();

  // 5. Invalidation on metabrowser:file-cache-cleared (path, paths, wildcard),
  //    pin-changed, and mb.onInventoryChange (even when revision === "").
  fetchImpl = origFetch;
  assert.ok(mod.peekParsedTreeCache("config.json", "rev-1") !== undefined);
  globalThis.window.dispatchEvent({
    type: "metabrowser:file-cache-cleared",
    detail: { path: "config.json" },
  });
  assert.equal(mod.peekParsedTreeCache("config.json", "rev-1"), undefined);
  assert.ok(mod.peekParsedTreeCache("slow.json", "rev-3") !== undefined);

  globalThis.window.dispatchEvent({
    type: "metabrowser:file-cache-cleared",
    detail: { paths: ["slow.json"] },
  });
  assert.equal(mod.peekParsedTreeCache("slow.json", "rev-3"), undefined);
  assert.ok(mod.peekParsedTreeCache("abortable.json", "rev-4") !== undefined);

  // SSE fs.change via mb.onInventoryChange invalidates even when revision === "".
  await mod.prefetchParsedTree("unversioned.json", "");
  assert.ok(mod.peekParsedTreeCache("unversioned.json", "") !== undefined);
  for (const fn of [...inventoryListeners]) {
    fn(["unversioned.json"]);
  }
  assert.equal(
    mod.peekParsedTreeCache("unversioned.json", ""),
    undefined,
    "onInventoryChange must invalidate parsedTreeCache even when revision === ''",
  );
  assert.ok(
    mod.peekParsedTreeCache("abortable.json", "rev-4") !== undefined,
    "path-scoped onInventoryChange must preserve unrelated cached paths",
  );

  // Path-scoped invalidation must not drop an unrelated in-flight warmup.
  let resolveKeep;
  fetchImpl = (plugin, route, params) => {
    fetchCalls.push({ plugin, route, params });
    return new Promise((resolve) => {
      resolveKeep = () =>
        resolve({
          parsed: { path: params.path, kept: true },
          yaml_available: true,
          parse_error: null,
          truncated: false,
        });
    });
  };
  const keepPromise = mod.prefetchParsedTree("keep.json", "rev-keep");
  for (const fn of [...inventoryListeners]) {
    fn(["other.json"]);
  }
  resolveKeep();
  await keepPromise;
  assert.ok(
    mod.peekParsedTreeCache("keep.json", "rev-keep") !== undefined,
    "unrelated path-scoped invalidation must not drop in-flight warmup",
  );
  fetchImpl = origFetch;

  globalThis.window.dispatchEvent({ type: "metabrowser:pin-changed" });
  assert.equal(mod.peekParsedTreeCache("abortable.json", "rev-4"), undefined);
  assert.equal(mod.peekParsedTreeCache("keep.json", "rev-keep"), undefined);

  // 5b. Clean table handle lifecycle: suspend() cancels warmup, resume() re-schedules,
  //     and dispose() cancels warmup even if underlying tableHandle lacks dispose().
  const hostSuspend = doc.createElement("div");
  const handleSuspend = await tableView.render(hostSuspend, {
    path: "suspendable.json",
    raw: { mtime_hash: "rev-sus" },
  });
  assert.equal(warmupQueue.length, 1);
  handleSuspend.suspend();
  assert.equal(tableSuspended, 1, "suspend must delegate to underlying table handle");
  assert.equal(warmupQueue[0].cancelled, true, "suspend must cancel pending T2 warmup");
  warmupQueue.shift();
  handleSuspend.resume();
  assert.equal(tableResumed, 1, "resume must delegate to underlying table handle");
  assert.equal(warmupQueue.length, 1, "resume must re-schedule T2 warmup if still unwarmed");
  handleSuspend.dispose();
  assert.equal(warmupQueue[0].cancelled, true, "dispose must cancel re-scheduled T2 warmup");
  warmupQueue.shift();

  const savedMountTable = mountTableImpl;
  mountTableImpl = async () => ({});
  const hostNoDispose = doc.createElement("div");
  const handleNoDispose = await tableView.render(hostNoDispose, {
    path: "no-dispose.json",
    raw: { mtime_hash: "rev-nd" },
  });
  assert.equal(warmupQueue.length, 1);
  handleNoDispose.dispose();
  assert.equal(
    warmupQueue[0].cancelled,
    true,
    "dispose must cancel warmup even when tableHandle lacks dispose()",
  );
  warmupQueue.shift();
  mountTableImpl = savedMountTable;

  // 6. Bounded LRU eviction (max 8 entries).
  for (let i = 0; i < 10; i += 1) {
    await mod.prefetchParsedTree(`file-${i}.json`, "v1");
  }
  assert.equal(mod.peekParsedTreeCache("file-0.json", "v1"), undefined, "oldest must be evicted");
  assert.equal(mod.peekParsedTreeCache("file-1.json", "v1"), undefined, "second oldest evicted");
  assert.ok(mod.peekParsedTreeCache("file-9.json", "v1") !== undefined, "newest must remain");

  // 7. Graceful fallback to `mb.whenIdle` when `mb.warmup` is absent.
  const idleCbs = [];
  globalThis.window.metabrowser.warmup = undefined;
  globalThis.window.metabrowser.whenIdle = (fn) => {
    idleCbs.push(fn);
    return () => {};
  };
  const beforeFallback = fetchCalls.length;
  const host5 = doc.createElement("div");
  const handle5 = await tableView.render(host5, {
    path: "fallback.json",
    raw: { mtime_hash: "rev-5" },
  });
  assert.equal(idleCbs.length, 1, "must fall back to mb.whenIdle when mb.warmup is absent");
  idleCbs.shift()();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(fetchCalls.length, beforeFallback + 1);
  assert.ok(mod.peekParsedTreeCache("fallback.json", "rev-5") !== undefined);
  handle5.dispose();

  console.log("structured parsed warmup OK");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
