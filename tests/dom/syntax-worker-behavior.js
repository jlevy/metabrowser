// Browserless behavioral contracts for the shared classic Highlight.js syntax worker
// (static/syntax-worker.js), its client (MetabrowserSyntaxWorker in static/plugin-sdk-views.js),
// and off-main-thread routing + stale-DOM guards in static/view-composition.js.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const staticRoot = path.join(repoRoot, "src/metabrowser/static");

const WORKER_URL = "/static/syntax-worker.js?v=test";
const SCRIPT_URLS = [
  "/static/vendor/highlight.min.js?v=test",
  "/static/vendor/highlight-toml.min.js?v=test",
  "/static/syntax/lean.js?v=test",
];

function resolveStaticFile(url) {
  const parsed = new URL(url, "http://localhost/");
  assert.ok(parsed.pathname.startsWith("/static/"), `unexpected static path: ${url}`);
  return path.join(staticRoot, parsed.pathname.slice("/static/".length));
}

/**
 * Create a simulated classic Web Worker class that loads real `syntax-worker.js`
 * and real `importScripts(...)` assets inside an isolated `vm` context.
 */
function createSimulatedWorkerClass(hooks = {}) {
  const instances = [];

  class SimulatedClassicWorker {
    constructor(url) {
      if (hooks.throwOnConstruct) {
        throw new Error("simulated worker construction blocked");
      }
      this.url = url;
      this.terminated = false;
      this.postedMessages = [];
      this.importedScripts = [];
      this.onmessage = null;
      this.onerror = null;
      this.onmessageerror = null;
      instances.push(this);

      const workerInstance = this;
      const workerScope = {
        URL,
        console,
        location: { origin: "http://localhost", href: `http://localhost${WORKER_URL}` },
        onmessage: null,
        importScripts(...urls) {
          for (const entry of urls) {
            workerInstance.importedScripts.push(entry);
            const filePath = resolveStaticFile(entry);
            vm.runInContext(fs.readFileSync(filePath, "utf-8"), workerScope, {
              filename: path.basename(filePath),
            });
          }
        },
        postMessage(data) {
          if (workerInstance.terminated) {
            return;
          }
          const deliver = () => {
            if (workerInstance.terminated) {
              return;
            }
            workerInstance.onmessage?.({ data: structuredClone(data) });
          };
          if (hooks.deferReplies) {
            hooks.deferReplies.push(deliver);
          } else {
            setTimeout(deliver, 0);
          }
        },
      };
      workerScope.self = workerScope;
      workerScope.globalThis = workerScope;
      vm.createContext(workerScope);
      const workerSource = fs.readFileSync(resolveStaticFile(url), "utf-8");
      vm.runInContext(workerSource, workerScope, { filename: "syntax-worker.js" });
      this._scope = workerScope;
    }

    postMessage(data) {
      if (this.terminated) {
        return;
      }
      this.postedMessages.push(structuredClone(data));
      if (hooks.onPostMessage) {
        const handled = hooks.onPostMessage(this, data);
        if (handled === true) {
          return;
        }
      }
      const dispatch = () => {
        if (this.terminated) {
          return;
        }
        this._scope.onmessage?.({ data: structuredClone(data) });
      };
      if (data.op === "init") {
        dispatch();
        return;
      }
      if (hooks.deferRequests) {
        hooks.deferRequests.push({ worker: this, data, dispatch });
      } else {
        setTimeout(dispatch, 0);
      }
    }

    terminate() {
      this.terminated = true;
    }
  }

  return { WorkerClass: SimulatedClassicWorker, instances };
}

function createSandbox({ WorkerClass, loadMainHljs = true } = {}) {
  const listeners = new Map();
  const sandbox = {
    AbortController,
    DOMException,
    HTMLElement: class FakeHTMLElement {},
    Map,
    Promise,
    Set,
    TextEncoder,
    URL,
    WeakMap,
    WeakSet,
    clearInterval,
    clearTimeout,
    console,
    fetch: () => Promise.reject(new Error("fetch unavailable in syntax worker test")),
    location: { origin: "http://localhost", href: "http://localhost/view/" },
    METABROWSER_ASSET_BUNDLES: {
      "syntax-worker": [{ src: WORKER_URL }],
    },
    METABROWSER_SYNTAX_SCRIPT_ASSETS: SCRIPT_URLS,
    METABROWSER_OPTIONAL_SCRIPT_ASSETS: [
      ...SCRIPT_URLS.map((src, index) => (index === 0 ? { src } : { src, requires: "hljs" })),
      { src: "/static/vendor/dom-only-future-optional.js?v=test" },
    ],
    METABROWSER_OPTIONAL_ASSETS_SETTLED: true,
    METABROWSER_SETTINGS: {
      SYNTAX_HIGHLIGHT_MAX_BYTES: 512 * 1024,
      SYNTAX_LANGUAGE_BY_BASENAME: {},
      SYNTAX_LANGUAGE_BY_EXTENSION: {},
    },
    Worker: WorkerClass,
    setInterval,
    setTimeout,
    addEventListener(type, listener) {
      const entries = listeners.get(type) ?? [];
      entries.push(listener);
      listeners.set(type, entries);
    },
    removeEventListener(type, listener) {
      listeners.set(
        type,
        (listeners.get(type) ?? []).filter((entry) => entry !== listener),
      );
    },
    dispatchEvent(event) {
      for (const listener of listeners.get(event.type) ?? []) {
        listener(event);
      }
      return true;
    },
    document: {
      cookie: "",
      head: { append() {} },
      body: { append() {} },
      documentElement: { getAttribute: () => null },
      addEventListener() {},
      querySelectorAll: () => [],
      createElement(tag) {
        return {
          tagName: String(tag).toUpperCase(),
          addEventListener() {},
          append() {},
          getAttribute: () => null,
          setAttribute() {},
        };
      },
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);

  if (loadMainHljs) {
    for (const url of SCRIPT_URLS) {
      const filePath = resolveStaticFile(url);
      vm.runInContext(fs.readFileSync(filePath, "utf-8"), sandbox, {
        filename: path.basename(filePath),
      });
    }
  }
  for (const filename of [
    "request-error.js",
    "formatters.js",
    "inventory-scope.js",
    "resource-context.js",
    "view-state.js",
    "navigation.js",
    "plugin-sdk.js",
    "plugin-sdk-views.js",
    "view-composition.js",
  ]) {
    const filePath = path.join(staticRoot, filename);
    vm.runInContext(fs.readFileSync(filePath, "utf-8"), sandbox, { filename });
  }
  return sandbox;
}

function makeFakeCodeElement({ className, text, connected = true, surfaceHost = null }) {
  const classes = new Set(className.split(/\s+/).filter(Boolean));
  const el = {
    tagName: "CODE",
    className,
    textContent: text,
    innerHTML: "",
    dataset: {},
    isConnected: connected,
    parentElement: { className: "code-block" },
    classList: {
      contains(name) {
        return classes.has(name);
      },
      add(...names) {
        for (const name of names) {
          classes.add(name);
        }
        el.className = [...classes].join(" ");
      },
    },
    closest(selector) {
      if (selector === ".preview-surface-host") {
        return surfaceHost;
      }
      return null;
    },
  };
  return el;
}

const wait = (ms = 20) => new Promise((resolve) => setTimeout(resolve, ms));

async function main() {
  // 1. Lazy worker construction + routing threshold + parity with main-thread hljs
  {
    const { WorkerClass, instances } = createSimulatedWorkerClass();
    const sb = createSandbox({ WorkerClass, loadMainHljs: true });
    const mainOnly = createSandbox({ WorkerClass: undefined, loadMainHljs: true });

    assert.equal(sb.MetabrowserSyntaxWorker.isAvailable(), true);
    assert.equal(instances.length, 0, "worker must stay lazy until a large block is requested");

    // Small block (< 4 KiB) stays synchronous on main thread and does not spawn a worker.
    const smallLines = await sb.metabrowser.highlightSyntax("const x = 1;\n", "javascript");
    assert.equal(instances.length, 0, "small blocks below threshold must not spawn a worker");
    assert.equal(
      smallLines?.[0]?.some((r) => r.classes.includes("hljs-keyword")),
      true,
    );

    // Large block (>= 4 KiB) spawns ONE shared classic worker and matches main-thread output 100%.
    const yamlSeed = `$schema: "$value"
café: "café"
"@context": true
config: {"$schema":true,"space key":4,inner:[foo:true,"quoted: scalar"]}
commented: { # comment before first key
  &anchor !!str second: false
}
`;
    const largeYaml = yamlSeed.repeat(30);
    assert.ok(Buffer.byteLength(largeYaml) >= sb.MetabrowserSyntaxWorker.MIN_BYTES);

    const workerYaml = await sb.metabrowser.highlightSyntax(largeYaml, "yaml");
    const mainYaml = await mainOnly.metabrowser.highlightSyntax(largeYaml, "yaml");
    assert.equal(instances.length, 1, "large block must lazily spawn one shared worker");
    assert.deepEqual(
      instances[0].importedScripts,
      SCRIPT_URLS.map((u) => `http://localhost${u}`),
      "worker must importScripts the exact stamped syntax assets in order",
    );
    assert.deepEqual(
      structuredClone(workerYaml),
      structuredClone(mainYaml),
      "worker YAML key tokens must match main thread 100%",
    );

    // Second large request (TOML + Lean 4) reuses the SAME shared worker instance!
    const largeToml = '[package]\nname = "metabrowser"\nversion = "1.0.0"\n'.repeat(120);
    const workerToml = await sb.metabrowser.highlightSyntax(largeToml, "toml");
    const mainToml = await mainOnly.metabrowser.highlightSyntax(largeToml, "toml");
    assert.equal(instances.length, 1, "subsequent requests must reuse the shared worker");
    assert.deepEqual(
      structuredClone(workerToml),
      structuredClone(mainToml),
      "worker TOML tokens must match main thread 100%",
    );

    const largeLean = "theorem demo : True := by\n  sorry\n".repeat(160);
    const workerLean = await sb.metabrowser.highlightSyntax(largeLean, "lean");
    const mainLean = await mainOnly.metabrowser.highlightSyntax(largeLean, "lean");
    assert.equal(instances.length, 1, "Lean 4 request must reuse the shared worker");
    assert.deepEqual(
      structuredClone(workerLean),
      structuredClone(mainLean),
      "worker Lean 4 tokens must match main thread 100%",
    );
  }

  // 2. Same-origin / /static/ URL validation in syntax-worker.js
  {
    const { WorkerClass, instances } = createSimulatedWorkerClass();
    const received = [];
    const worker = new WorkerClass(WORKER_URL);
    worker.onmessage = (event) => received.push(event.data);
    worker.postMessage({
      id: 0,
      op: "init",
      payload: { scripts: ["https://evil.example/static/vendor/highlight.min.js"] },
    });
    await wait();
    assert.deepEqual(received, [{ id: 0, fatal: true }]);
    assert.equal(instances[0].importedScripts.length, 0, "cross-origin URL must never be imported");

    const receivedRaw = [];
    const workerRaw = new WorkerClass(WORKER_URL);
    workerRaw.onmessage = (event) => receivedRaw.push(event.data);
    workerRaw.postMessage({
      id: 0,
      op: "init",
      payload: { scripts: ["/raw/untrusted.js"] },
    });
    await wait();
    assert.deepEqual(receivedRaw, [{ id: 0, fatal: true }]);
    assert.equal(workerRaw.importedScripts.length, 0, "non-/static/ URL must never be imported");
  }

  // 3. Cancellation (queued abort preserves worker; active abort terminates & respawns for next)
  {
    const deferRequests = [];
    const { WorkerClass, instances } = createSimulatedWorkerClass({ deferRequests });
    const sb = createSandbox({ WorkerClass, loadMainHljs: false });
    const client = sb.MetabrowserSyntaxWorker.createClient();

    const activeController = new AbortController();
    const queuedController = new AbortController();

    const req1 = client.highlightTokens("const a = 1;\n", "javascript", {
      signal: activeController.signal,
    });
    const req2 = client.highlightTokens("const b = 2;\n", "javascript", {
      signal: queuedController.signal,
    });
    const req3 = client.highlightTokens("const c = 3;\n", "javascript");

    // Abort the queued request (req2) first: worker #1 must NOT be terminated.
    queuedController.abort();
    await assert.rejects(req2, { name: "AbortError" });
    assert.equal(instances.length, 1);
    assert.equal(instances[0].terminated, false, "aborting a queued request keeps worker alive");

    // Abort the active request (req1): worker #1 MUST terminate and req3 runs on worker #2!
    activeController.abort();
    await assert.rejects(req1, { name: "AbortError" });
    assert.equal(instances[0].terminated, true, "aborting an active request terminates worker");
    assert.equal(instances.length, 2, "next queued request spawns a fresh worker");

    // Flush the deferred req3 dispatch on worker #2.
    while (deferRequests.length > 0) {
      deferRequests.shift().dispatch();
    }
    const res3 = await req3;
    assert.equal(res3.ok, true);
    assert.equal(res3.lines[0].map((r) => r.text).join(""), "const c = 3;");
    client.dispose();
  }

  // 4. Timeout terminates hung worker and highlightSyntax falls back cleanly to main thread
  {
    const { WorkerClass, instances } = createSimulatedWorkerClass({
      onPostMessage(_worker, data) {
        if (data.op !== "init") {
          return true; // Drop request to simulate a stalled worker.
        }
        return false;
      },
    });
    const sb = createSandbox({ WorkerClass, loadMainHljs: true });
    const client = sb.MetabrowserSyntaxWorker.createClient({ timeoutMs: 25 });
    await assert.rejects(client.highlightTokens("const hung = 1;\n", "javascript"), /timed out/);
    assert.equal(instances[0].terminated, true, "timed-out worker must be terminated");
    client.dispose();
  }

  // 5. Graceful main-thread fallback on worker construction error or fatal worker crash
  {
    const { WorkerClass } = createSimulatedWorkerClass({ throwOnConstruct: true });
    const sb = createSandbox({ WorkerClass, loadMainHljs: true });
    const largeJs = "const fallback = 42;\n".repeat(300);
    const lines = await sb.metabrowser.highlightSyntax(largeJs, "javascript");
    assert.ok(Array.isArray(lines), "construction failure must fall back to main-thread hljs");
    assert.equal(lines.map((runs) => runs.map((r) => r.text).join("")).join("\n"), largeJs);
    assert.equal(sb.MetabrowserSyntaxWorker.isAvailable(), false, "fatal failure latches client");
  }

  // 6. view-composition.js highlightCode: worker routing, surface store meta, stale DOM & Load more guards, disposal abort
  {
    const deferRequests = [];
    const { WorkerClass, instances } = createSimulatedWorkerClass({ deferRequests });
    const sb = createSandbox({ WorkerClass, loadMainHljs: true });
    const metaUpdates = [];
    sb.MetabrowserSurfaceStore = {
      shell: () => ({
        updateEntryMeta(host) {
          metaUpdates.push(host);
        },
      }),
    };
    const syncHighlighted = [];
    const origHighlightElement = sb.hljs.highlightElement;
    sb.hljs.highlightElement = (el) => {
      syncHighlighted.push(el);
      el.classList.add("hljs");
    };

    const largeSource = "export function demo(x) { return x + 1; }\n".repeat(160);
    const smallSource = "const tiny = 1;\n";
    const surfaceHost = new sb.HTMLElement();

    const largeEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });
    const smallEl = makeFakeCodeElement({
      className: "language-javascript",
      text: smallSource,
      connected: true,
      surfaceHost,
    });
    const disconnectedEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });
    const mutatedEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });

    const root = {
      isConnected: true,
      querySelectorAll: () => [smallEl, largeEl, disconnectedEl, mutatedEl],
    };

    sb.MetabrowserViewComposition.highlightCode(root);
    // Small block ran synchronously on main thread; large blocks went to the worker.
    assert.deepEqual(syncHighlighted, [smallEl], "only small block should run synchronously");
    assert.equal(instances.length, 1, "large blocks should route to the shared worker");
    assert.equal(deferRequests.length, 1, "single-in-flight queue dispatches one block at a time");

    // Calling highlightCode again while largeEl is still in-flight must NOT enqueue a duplicate.
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [largeEl],
    });

    // Simulate navigation away detaching disconnectedEl and Load more appending to mutatedEl
    // BEFORE the worker finishes.
    disconnectedEl.isConnected = false;
    mutatedEl.textContent = `${largeSource}// appended by Load more\n`;

    // Pump all queued worker requests to completion.
    for (let guard = 0; guard < 10; guard += 1) {
      while (deferRequests.length > 0) {
        deferRequests.shift().dispatch();
      }
      await wait(10);
    }

    assert.equal(largeEl.classList.contains("hljs"), true, "large connected block highlighted");
    assert.equal(largeEl.dataset.highlighted, "yes");
    assert.ok(largeEl.innerHTML.includes('<span class="hljs-keyword">export</span>'));
    assert.equal(
      disconnectedEl.classList.contains("hljs"),
      false,
      "disconnected element must ignore stale worker HTML",
    );
    assert.equal(disconnectedEl.innerHTML, "");
    assert.equal(
      mutatedEl.classList.contains("hljs"),
      true,
      "element mutated by Load more must re-highlight updated text instead of staying permanently plain",
    );
    assert.ok(
      mutatedEl.innerHTML.includes("appended by Load more"),
      "re-highlighted Load more HTML must include the appended text rather than stale pre-append HTML",
    );
    assert.ok(
      metaUpdates.includes(surfaceHost),
      "surface store meta notified after worker highlight",
    );

    // Review A1: HTML/XML blocks containing <script>/<style> sub-language wrappers
    // (<span class="language-javascript"> / <span class="language-css">) pass validation
    // in syntax-worker.js without falling back to main-thread Highlight.js.
    const htmlSubLangSource =
      "<!doctype html>\n<html><head><style>\nbody { color: red; }\n</style></head><body>\n" +
      "<script>\nconst answer = 42;\nfunction greet(name) { return 'hi ' + name; }\n</script>\n" +
      `<p>${"hello ".repeat(800)}</p>\n</body></html>\n`;
    const htmlEl = makeFakeCodeElement({
      className: "language-xml",
      text: htmlSubLangSource,
      connected: true,
      surfaceHost,
    });
    let mainThreadFallbackCalls = 0;
    sb.hljs.highlightElement = () => {
      mainThreadFallbackCalls += 1;
    };
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [htmlEl],
    });
    for (let guard = 0; guard < 5; guard += 1) {
      while (deferRequests.length > 0) {
        deferRequests.shift().dispatch();
      }
      await wait(10);
    }
    assert.equal(
      htmlEl.classList.contains("hljs"),
      true,
      "HTML with <script>/<style> sub-language wrappers must highlight in worker",
    );
    assert.ok(
      htmlEl.innerHTML.includes('class="language-javascript"'),
      "worker HTML preserves Highlight.js 11 sub-language wrapper spans",
    );
    assert.equal(mainThreadFallbackCalls, 0, "sub-language HTML must not fall back to main thread");

    // Review B2: .source-excerpt elements are owned by highlightSourceExcerpt and skipped by highlightCode.
    const excerptEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });
    const origClosest = excerptEl.closest;
    excerptEl.closest = (sel) => (sel === ".source-excerpt" ? {} : origClosest(sel));
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [excerptEl],
    });
    assert.equal(deferRequests.length, 0, "highlightCode must skip .source-excerpt blocks");
    assert.equal(excerptEl.classList.contains("hljs"), false);

    // Review C3: small (< 4 KiB) HTML with <script>/<style> sub-languages matches worker parity on main thread.
    const smallHtml =
      "<html><head><style>body{color:red}</style><script>const n = 1;</script></head></html>";
    const smallHtmlTokens = await sb.metabrowser.highlightSyntax(smallHtml, "xml");
    assert.ok(
      Array.isArray(smallHtmlTokens) && smallHtmlTokens.length > 0,
      "small HTML with sub-languages must not fail scanHighlightMarkup",
    );

    // Review C2: multi-byte UTF-8 input (UTF-16 length <= MAX_BYTES, UTF-8 bytes > MAX_BYTES)
    // must be skipped as over-limit instead of falling through to main-thread hljs.highlightElement.
    sb.METABROWSER_SETTINGS.SYNTAX_HIGHLIGHT_MAX_BYTES = 12 * 1024;
    const multibyteOverLimit = "漢".repeat(5000); // 5,000 UTF-16 code units, 15,000 UTF-8 bytes > 12 KiB
    assert.equal(sb.MetabrowserSyntaxWorker.isOverLimit(multibyteOverLimit), true);
    assert.equal(sb.MetabrowserSyntaxWorker.shouldUseWorker(multibyteOverLimit), false);
    const multibyteEl = makeFakeCodeElement({
      className: "language-javascript",
      text: multibyteOverLimit,
      connected: true,
      surfaceHost,
    });
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [multibyteEl],
    });
    assert.equal(
      mainThreadFallbackCalls,
      0,
      "multi-byte UTF-8 over-limit block must not fall through to synchronous main-thread hljs",
    );
    assert.equal(multibyteEl.classList.contains("hljs"), false);
    sb.METABROWSER_SETTINGS.SYNTAX_HIGHLIGHT_MAX_BYTES = 512 * 1024;

    // Review A2 / B1 / C4: TimeoutError from syntax worker must NOT fall back synchronously to
    // main-thread hljs, AND subsequent highlightCode() passes must skip the timed-out element.
    const timeoutEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });
    const origHighlightHtml = sb.MetabrowserSyntaxWorker.highlightHtml;
    let timeoutCalls = 0;
    const timeoutErr = new Error("Syntax worker timed out");
    timeoutErr.name = "TimeoutError";
    sb.MetabrowserSyntaxWorker = Object.freeze({
      ...sb.MetabrowserSyntaxWorker,
      highlightHtml: () => {
        timeoutCalls += 1;
        return Promise.reject(timeoutErr);
      },
    });
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [timeoutEl],
    });
    await wait(20);
    assert.equal(
      mainThreadFallbackCalls,
      0,
      "worker TimeoutError must never re-run the hanging grammar synchronously on main thread",
    );
    assert.equal(timeoutEl.classList.contains("hljs"), false);
    sb.MetabrowserViewComposition.highlightCode({
      isConnected: true,
      querySelectorAll: () => [timeoutEl],
    });
    await wait(20);
    assert.equal(
      timeoutCalls,
      1,
      "timed-out element must be memoized so resume()/optional-asset-loaded never re-submits it",
    );
    sb.MetabrowserSyntaxWorker = Object.freeze({
      ...sb.MetabrowserSyntaxWorker,
      highlightHtml: origHighlightHtml,
    });

    // Review A3: strict /static/*.js URL validation rejects opaque origin, traversal, and non-.js URLs.
    const opaqueClient = sb.MetabrowserSyntaxWorker.createClient({
      workerUrl: "//evil.example/static/syntax-worker.js",
      scriptUrls: ["/static/vendor/highlight.min.js"],
    });
    assert.equal(opaqueClient.isAvailable(), false, "protocol-relative worker URL rejected");
    const traversalClient = sb.MetabrowserSyntaxWorker.createClient({
      workerUrl: "/static/%2e%2e/api/tree.js",
      scriptUrls: ["/static/vendor/highlight.min.js"],
    });
    assert.equal(traversalClient.isAvailable(), false, "encoded traversal worker URL rejected");
    const nonJsClient = sb.MetabrowserSyntaxWorker.createClient({
      workerUrl: "/static/styles.css",
      scriptUrls: ["/static/vendor/highlight.min.js"],
    });
    assert.equal(nonJsClient.isAvailable(), false, "non-.js worker URL rejected");

    // Test container disposal via view-composition.js mount() aborts in-flight worker highlight.
    const disposableEl = makeFakeCodeElement({
      className: "language-javascript",
      text: largeSource,
      connected: true,
      surfaceHost,
    });
    const mountContainer = {
      isConnected: true,
      parentElement: null,
      contains: (node) => node === disposableEl,
      querySelectorAll: () => [disposableEl],
    };
    const disposers = [];
    await sb.MetabrowserViewComposition.mount(
      mountContainer,
      { render: () => null },
      {},
      disposers,
    );
    sb.MetabrowserViewComposition.highlightCode(mountContainer);
    const activeWorkerBeforeDispose = instances.at(-1);
    assert.equal(activeWorkerBeforeDispose.terminated, false);
    for (const dispose of disposers) {
      dispose();
    }
    assert.equal(
      activeWorkerBeforeDispose.terminated,
      true,
      "disposing a mounted container must abort its active worker highlight immediately",
    );
    sb.hljs.highlightElement = origHighlightElement;
  }

  console.log("syntax worker behavior OK");
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
