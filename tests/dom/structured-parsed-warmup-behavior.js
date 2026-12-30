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
      pretty_yaml: `path: ${params.path}\n`,
      parse_error: null,
      truncated: false,
    };
  };
  const warmupQueue = [];
  const renderedTrees = [];
  let tableDisposed = 0;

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
    mountStructuredNodeTable: async () =>
      Object.freeze({
        dispose() {
          tableDisposed += 1;
        },
      }),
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
          pretty_yaml: "",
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

  // 4. T4-aborted T2 prefetch falls back seamlessly to a fresh fetch in Tree view.
  let attempt = 0;
  fetchImpl = (plugin, route, params, opts) => {
    fetchCalls.push({ plugin, route, params });
    attempt += 1;
    if (attempt === 1) {
      return new Promise((_resolve, reject) => {
        opts?.signal?.addEventListener("abort", () => {
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    }
    return Promise.resolve({
      parsed: { path: params.path, recovered: true },
      pretty_yaml: "",
      parse_error: null,
      truncated: false,
    });
  };
  const host4 = doc.createElement("div");
  const handle4 = await tableView.render(host4, {
    path: "abortable.json",
    raw: { mtime_hash: "rev-4" },
  });
  const abortCtrl = new AbortController();
  const abortedT2 = warmupQueue.shift().run(abortCtrl.signal);
  const treeRecovery = treeView.render(doc.createElement("div"), {
    path: "abortable.json",
    raw: { mtime_hash: "rev-4" },
  });
  abortCtrl.abort();
  await Promise.all([abortedT2, treeRecovery]);
  assert.deepEqual(renderedTrees.at(-1), { path: "abortable.json", recovered: true });
  handle4.dispose();

  // 5. Invalidation on metabrowser:file-cache-cleared (path, paths, wildcard) and pin-changed.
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

  globalThis.window.dispatchEvent({ type: "metabrowser:pin-changed" });
  assert.equal(mod.peekParsedTreeCache("abortable.json", "rev-4"), undefined);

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
