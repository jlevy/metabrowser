// Browserless session: what a page's connections do across the back/forward cache.
//
// A browser keeps a page it may show again on Back, with its heap and its open
// requests. Each kept page's event stream then holds one of the six connections the
// browser opens to a host, and the sixth page loaded in one tab waits for one
// (explorations/page-connections/README.md). So a `pagehide` that says the page is
// kept parks the page's connections, and the `pageshow` that brings it back reopens
// them. The decision is createPageConnections in navigation.js, loaded here whole.
//
// What it decides about is app.js: the inventory event stream with its reconnect and
// stable-connection timers, the live tail of a log, and the `pagehide` and `pageshow`
// listeners themselves. Those declarations are extracted from app.js verbatim and run
// against the real navigation module, as preview-pane-state-session.js does, so the
// wiring cannot regress behind a source-string assertion. The catalog feed the stream
// starts when it opens is the production catalog-feed.js, so "reconciles once" is a
// count of the `/api/catalog` requests it really makes.
//
// Only the browser is a double: EventSource, the timers, `fetch`, and the shell
// services a stream event is handed to. Each records what it was asked. A step's
// `did` is that record, in order, and `after` is what the page then holds: its open
// streams, its pending timers, and how many connections are parked.

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const staticDir = path.join(repoRoot, "src/metabrowser/static");
const appSource = fs.readFileSync(path.join(staticDir, "app.js"), "utf8");

/** One app.js declaration, bounded by its closing line at column zero. */
function appDeclaration(pattern, label) {
  const match = appSource.match(pattern);
  if (!match) {
    throw new Error(`app.js ${label} is not extractable`);
  }
  return match[0];
}

const SHELL_VARIABLES = [
  "_esConsecutiveErrors",
  "_esBackoffMs",
  "_esReconnectTimer",
  "_esStableResetTimer",
  "_esSilenceTimer",
  "_esLastActivityAt",
  "_esLifecycleBound",
  "_ES_MAX_CONSECUTIVE_ERRORS",
  "_ES_BACKOFF_CAP_MS",
  "_ES_STABLE_CONNECTION_MS",
  "_ES_SLEEP_JUMP_MS",
  "_sseStateListeners",
  "inventoryEventSource",
  "lastInventorySnapshot",
  "catalogFeedCanStart",
  "containerHtml",
];

const SHELL_FUNCTIONS = [
  "isGitRevisionSource",
  "closeLiveStream",
  "parkLiveStream",
  "maybeOpenLiveStream",
  "openLiveStream",
  "appendLiveEvents",
  "notifySseState",
  "_esSilenceTimeoutMs",
  "_cancelEsSilenceWatchdog",
  "_resetEsCircuitBreaker",
  "_cancelEsStableReset",
  "_scheduleEsStableReset",
  "_reconnectInventoryNow",
  "_noteEsActivity",
  "_wakeInventoryEventStream",
  "_bindEsLifecycleListeners",
  "_scheduleInventoryReconnect",
  "parkInventoryEventStream",
  "scopedEventSource",
  "_createInventoryEventSource",
  "startInventoryEventStream",
  "announceUnchangedSnapshot",
  "watchContainer",
  "loadContainerChildren",
];

const shellSource = [
  appDeclaration(/^let currentPath = null;$/m, "current path"),
  appDeclaration(/^let currentLiveStream = null;$/m, "live stream"),
  appDeclaration(/^const activeFiles = new Map\(\);[^\n]*$/m, "active files"),
  appDeclaration(/^const fileCache = new Map\(\);$/m, "file cache"),
  ...SHELL_VARIABLES.map((name) =>
    appDeclaration(new RegExp(`^var ${name} = [^\\n]*;$`, "m"), `variable ${name}`),
  ),
  ...SHELL_FUNCTIONS.map((name) =>
    appDeclaration(
      new RegExp(`^(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?^\\}`, "m"),
      `function ${name}`,
    ),
  ),
  appDeclaration(/^var pageConnections = [\s\S]*?^\}\);$/m, "page connections"),
  appDeclaration(
    /^window\.addEventListener\("pagehide", \(event\) => pageConnections[^\n]*;$/m,
    "pagehide listener",
  ),
  appDeclaration(
    /^window\.addEventListener\("pageshow", \(event\) => pageConnections[^\n]*;$/m,
    "pageshow listener",
  ),
].join("\n\n");

// The shell services a stream event is handed to, and the page's teardown and rebuild.
// None of them decides anything about a connection; each records that it was called.
const COLLABORATORS = `
var _perf = { measure: (_label, fn) => fn(), measureAsync: (_label, fn) => fn() };
var quickFileCatalogFeed = null;
var quickFilePalette = { reconnected() {} };
var knownFileCatalog = null;
var filterState = null;
var inventoryChangeHighlightingActive = false;
var recentEverLoaded = false;
var recentContinuity = { dirtyActiveRequest() {} };
var fileNeedsRevalidate = new Set();
var recentFilterRefetch = { pending: () => false };
var recentRecompute = { cancel() {} };
var treeFilterModel = { observeRecentSentinel() {} };
function queryHtml() {
  return null;
}
function recentRepairDescriptor() {
  return null;
}
function filesPanelUsesRecentSource() {
  return false;
}
function recentViewOwnsCurrentCursor() {
  return false;
}
function _scheduleRecentRecompute() {}
function scheduleRecentAuthoritativeRefetch() {}
function notifyFileStoreSubscribers() {}
function startIndexProgressPolling() {}
function retryUnreachablePreview() {}
// These stream-only pages have no failed mounted folder. The folder loader's
// recovery boundary runs against production code in page-reconnect-behavior.js.
function retryFailedExpandedSubtrees() {}
// A container's children as the tree draws them: their names.
function renderContainerChildren(rows) {
  return rows.map((row) => row.name).join(" | ");
}
function applyTreeFilters() {
  __did("tree: filters applied");
}
function synchronizeTreeNow() {
  __did("tree: keyboard synchronized");
}
function flagRunEndedBadge() {
  __did("live log: marked ended");
}
function fileStoreApplySnapshot(_scope, entries) {
  __did("tree: snapshot of " + entries.length + " entries applied");
}
function fileStoreApplyChange(ops) {
  __did("tree: " + ops.length + " change applied");
}
function initKeyboardInfrastructure() {
  __did("page: keyboard rebuilt if torn down");
}
function initQuickFileFinder() {
  __did("page: Quick File rebuilt if torn down");
}
function disposeKeyboardInfrastructure() {
  __did("page: keyboard and Quick File torn down");
}
`;

/** A catalog target that accepts whatever the feed delivers. */
function catalogTarget() {
  return {
    applyCatalogChange: () => ({ candidateVisits: 0, changed: true, workItems: 1 }),
    applyEventChange: (ops) => ({ candidateVisits: 0, changed: true, workItems: ops.length }),
    beginBulkSnapshot: (files) => ({
      cancel() {},
      enqueueCatalogChange() {},
      enqueueEventChange() {},
      step: () => ({ candidateVisits: 0, cancelled: false, done: true, workItems: files.length }),
    }),
    beginCatalogChange: () => null,
    beginEventChange: () => null,
    markComplete() {},
    markIncomplete() {},
    markTruncated() {},
  };
}

/** Let every promise chain that needs no further input run. */
async function turns() {
  for (let round = 0; round < 10; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

/** One page: the production code in a fresh global, with a recording browser. */
function createPage(sourceKind) {
  /** @type {string[]} */
  let did = [];
  const streams = [];
  const timers = new Map();
  const listeners = new Map();
  let nextTimer = 0;
  let catalogRequests = 0;
  let catalogCleared = false;
  // The server's side of file watches: the connections it holds, the paths each watches
  // up to its bound, and each file's generation now. A restart forgets the connections.
  // While `holding`, a watch request waits for `answerHeld`, as a slow server's does.
  const server = {
    connections: new Set(),
    generations: new Map(),
    watched: new Map(),
    maxPaths: 32,
    holding: false,
    held: [],
    // A container's children: the names its file holds now, and a read held until
    // `answerChildren` while `holdingChildren`.
    children: new Map(),
    holdingChildren: false,
    heldChildren: [],
  };
  /** What the server's watches for *connection* are now, as a line of the page's record. */
  const watchedLine = (connection) =>
    `server: ${connection} watches [${[...(server.watched.get(connection) ?? [])].join(", ")}]`;

  class RecordingEventSource {
    constructor(url) {
      this.url = String(url);
      this.id = streams.length + 1;
      this.readyState = 0;
      this.closed = false;
      this.handlers = new Map();
      streams.push(this);
      did.push(`stream ${this.id}: opened ${this.url}`);
    }
    addEventListener(type, handler) {
      this.handlers.set(type, [...(this.handlers.get(type) ?? []), handler]);
    }
    close() {
      if (!this.closed) {
        this.closed = true;
        this.readyState = 2;
        did.push(`stream ${this.id}: closed`);
      }
    }
  }

  const sandbox = {
    __did: (line) => did.push(line),
    Array,
    Date,
    EventSource: RecordingEventSource,
    JSON,
    Map,
    Math,
    Number,
    Object,
    Promise,
    Set,
    String,
    METABROWSER_SOURCE_KIND: sourceKind,
    addEventListener: (type, listener) =>
      listeners.set(type, [...(listeners.get(type) ?? []), listener]),
    CustomEvent: class RecordingCustomEvent {
      constructor(type, init) {
        this.type = type;
        this.detail = init?.detail;
      }
    },
    // What the shell tells SDK consumers; a reconnect with an unchanged snapshot still
    // tells them anything may have changed.
    dispatchEvent(event) {
      did.push(
        `event: ${event.type} ${event.detail?.kind} ${
          event.detail?.paths === null ? "anything may have changed" : "paths"
        }`,
      );
      return true;
    },
    clearTimeout(handle) {
      if (timers.delete(handle)) {
        did.push(`timer ${handle}: cancelled`);
      }
    },
    console,
    encodeURIComponent,
    // Only file-watches.js fetches through the global: POST /api/events/watch.
    async fetch(url, init) {
      did.push(`request: POST ${url} ${init.body}`);
      if (server.holding) {
        await new Promise((resolve) => server.held.push(resolve));
      }
      const body = JSON.parse(init.body);
      const answer = (status, payload) => ({ status, json: async () => payload });
      if (!server.connections.has(body.connection)) {
        return answer(409, { type: "watch_error", code: "unknown_connection" });
      }
      const watched = server.watched.get(body.connection) ?? new Set();
      server.watched.set(body.connection, watched);
      if (body.watch === false) {
        watched.delete(body.path);
        did.push(watchedLine(body.connection));
        return answer(200, { type: "file_watch", watching: false });
      }
      if (!watched.has(body.path) && watched.size >= server.maxPaths) {
        return answer(409, { type: "watch_error", code: "too_many_watches" });
      }
      watched.add(body.path);
      did.push(watchedLine(body.connection));
      const generation = server.generations.get(body.path) ?? null;
      return answer(200, {
        type: "file_watch",
        watching: true,
        generation,
        changed: "generation" in body ? generation !== body.generation : null,
      });
    },
    // The asset loader, which watchContainer asks for file-watches.js.
    MetabrowserAssets: {
      ensureAsset(name) {
        did.push(`asset: ${name}`);
        page.loadFileWatches();
        return Promise.resolve();
      },
    },
    // The SDK's data hook, which loadContainerChildren reads a container's children with.
    metabrowser: {
      async fetchPluginData(plugin, hook, params) {
        did.push(`request: GET /api/plugin/${plugin}/${hook}?path=${params.path}`);
        if (server.holdingChildren) {
          await new Promise((resolve) => server.heldChildren.push(resolve));
        }
        return { children: (server.children.get(params.path) ?? []).map((name) => ({ name })) };
      },
    },
    setTimeout(callback, delayMs) {
      nextTimer += 1;
      timers.set(nextTimer, { callback, delayMs });
      did.push(`timer ${nextTimer}: set for ${delayMs} ms`);
      return nextTimer;
    },
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  for (const name of ["navigation.js", "catalog-feed.js"]) {
    const absolute = path.join(staticDir, name);
    vm.runInContext(fs.readFileSync(absolute, "utf8"), sandbox, { filename: absolute });
  }
  vm.runInContext(COLLABORATORS, sandbox, { filename: "page-connections-collaborators.js" });
  vm.runInContext(shellSource, sandbox, { filename: "app-page-connections.js" });
  // The production feed, as initQuickFileFinder composes it. Its first answer is the
  // catalog and every later reconnect revalidates with If-None-Match (304), unless a
  // resync cleared knownFileCatalog first (which must drop If-None-Match for a 200 body).
  sandbox.knownFileCatalog = {
    clear() {
      catalogCleared = true;
    },
  };
  sandbox.quickFileCatalogFeed = sandbox.MetabrowserCatalogFeed.create({
    catalog: catalogTarget(),
    fetchImpl: async (endpoint, init) => {
      if (init?.cache !== "no-store") {
        throw new Error("catalog fetch must bypass browser HTTP cache");
      }
      const etag = init?.headers?.["If-None-Match"];
      if (catalogCleared) {
        if (etag !== undefined) {
          throw new Error("resync after clearing catalog must not send stale If-None-Match");
        }
        catalogCleared = false;
      } else if (catalogRequests > 0 && etag !== '"catalog-1"') {
        throw new Error("reconnect must explicitly revalidate the applied catalog");
      }
      catalogRequests += 1;
      did.push(`request: GET ${endpoint}`);
      return etag === '"catalog-1"'
        ? { headers: { get: () => '"catalog-1"' }, ok: false, status: 304 }
        : {
            headers: { get: () => '"catalog-1"' },
            ok: true,
            status: 200,
            text: async () => JSON.stringify({ complete: true, files: [], truncated: false }),
          };
    },
    yieldControl: () => Promise.resolve(),
  });

  const run = (code) => vm.runInContext(code, sandbox);
  /** An open stream; a browser delivers nothing to one that is closed or was never opened. */
  const stream = (id) => {
    const found = streams[id - 1];
    if (found && !found.closed) {
      return found;
    }
    did.push(`stream ${id}: not open, so nothing reaches it`);
    return null;
  };
  /** @type {Array<{step: string, did: string[], after: object}>} */
  const steps = [];
  const page = {
    steps,
    /** Run one step and record what the page did and what it then holds. */
    async step(name, action) {
      did = [];
      action();
      await turns();
      steps.push({
        step: name,
        did,
        after: {
          streams: streams.filter((item) => !item.closed).map((item) => item.url),
          timers: [...timers.values()].map((timer) => `${timer.delayMs} ms`),
          parked: run("pageConnections.parked()"),
          // Once a view has asked for file watches: each as the page holds it.
          ...(sandbox.MetabrowserFileWatches
            ? { watches: sandbox.MetabrowserFileWatches.shared().describe() }
            : {}),
        },
      });
    },
    run,
    server,
    sandbox,
    note: (line) => did.push(line),
    /** Answer every watch request the server held. */
    answerHeld() {
      server.holding = false;
      for (const resolve of server.held.splice(0)) {
        resolve();
      }
    },
    /** Answer every children read the server held. */
    answerChildren() {
      server.holdingChildren = false;
      for (const resolve of server.heldChildren.splice(0)) {
        resolve();
      }
    },
    start: () => run("startInventoryEventStream()"),
    /** Load file-watches.js, as metabrowser.watchFile does on its first call. */
    loadFileWatches() {
      const absolute = path.join(staticDir, "file-watches.js");
      vm.runInContext(fs.readFileSync(absolute, "utf8"), sandbox, { filename: absolute });
      return sandbox.MetabrowserFileWatches.shared();
    },
    /** A view's listener on a watch: what it is told, recorded as the page's. */
    listener(name) {
      return {
        onChange: (change) => did.push(`${name}: ${change.path} is now ${change.generation}`),
        onState: (state, reason) =>
          did.push(`${name}: watch ${state}${reason ? ` (${reason})` : ""}`),
      };
    },
    /** Let the pending timer of *delayMs* fire. */
    elapse(delayMs) {
      for (const [handle, timer] of timers) {
        if (timer.delayMs === delayMs) {
          timers.delete(handle);
          did.push(`timer ${handle}: fired`);
          timer.callback();
          return;
        }
      }
      throw new Error(`no timer of ${delayMs} ms is pending`);
    },
    opens(id) {
      const target = stream(id);
      if (target) {
        target.readyState = 1;
        target.onopen?.();
      }
    },
    fails(id, permanently = false) {
      const target = stream(id);
      if (target && permanently) {
        target.readyState = 2;
      }
      target?.onerror?.();
    },
    delivers(id, type, data) {
      for (const handler of stream(id)?.handlers.get(type) ?? []) {
        handler({ data: JSON.stringify(data) });
      }
    },
    /** A page lifecycle event, to every listener the shell registered for it. */
    dispatch(type, persisted) {
      for (const listener of listeners.get(type) ?? []) {
        listener({ type, persisted });
      }
    },
  };
  return page;
}

const SNAPSHOT = {
  scope: "root-depth-2",
  complete: true,
  entries: [{ path: "a.md", type: "file" }],
};

async function folderRestored() {
  const page = createPage("filesystem");
  await page.step("the page starts", () => page.start());
  await page.step("stream 1 opens and sends its snapshot", () => {
    page.opens(1);
    page.delivers(1, "fs.snapshot", snapshotOf(page, "c1"));
  });
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("a duplicate pagehide preserves the parked connections", () =>
    page.dispatch("pagehide", true),
  );
  await page.step("a late task cannot open an event stream while parked", () => page.start());
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  await page.step("stream 2 opens and sends its snapshot", () => {
    page.opens(2);
    page.delivers(2, "fs.snapshot", snapshotOf(page, "c2"));
  });
  await page.step("a file changes", () => {
    page.delivers(2, "fs.change", { ops: [{ op: "upsert", entry: { path: "b.md" } }] });
  });
  await page.step("pageshow, restored, with no pagehide before it", () =>
    page.dispatch("pageshow", true),
  );
  await page.step("pagehide, kept for Back again", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored again", () => page.dispatch("pageshow", true));
  await page.step("stream 3 sends the original snapshot after a change was undone", () => {
    page.opens(3);
    page.delivers(3, "fs.snapshot", snapshotOf(page, "c3"));
  });
  return { scenario: "a folder's page is kept for Back and restored", steps: page.steps };
}

async function keptWhileReconnecting() {
  const page = createPage("filesystem");
  await page.step("the page starts and stream 1 opens", () => {
    page.start();
    page.opens(1);
  });
  await page.step("stream 1 fails five times", () => {
    for (let failure = 0; failure < 5; failure += 1) {
      page.fails(1);
    }
  });
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  return {
    scenario: "a page is kept for Back while its stream waits to reconnect",
    steps: page.steps,
  };
}

async function liveLogRestored() {
  const page = createPage("filesystem");
  await page.step("the page starts and stream 1 opens", () => {
    page.start();
    page.opens(1);
  });
  await page.step("a live log is opened, read to byte 120", () => {
    page.run(`
      currentPath = "run.jsonl";
      activeFiles.set("run.jsonl", { pid_alive: true });
      fileCache.set("run.jsonl", { type: "jsonl", bytes_read: 120, events: [] });
      maybeOpenLiveStream("run.jsonl", fileCache.get("run.jsonl"));
    `);
  });
  await page.step("the log grows to byte 300", () => {
    page.delivers(2, "append", { events: [{ n: 1 }], cursor: 300 });
  });
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  await page.step("the restored log no longer exists", () => page.fails(4, true));
  return { scenario: "a page tailing a live log is kept for Back and restored", steps: page.steps };
}

async function pinRestored() {
  const page = createPage("git_revision");
  await page.step("the page starts", () => page.start());
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  return { scenario: "a pin's page is kept for Back and restored", steps: page.steps };
}

async function unloaded() {
  const page = createPage("filesystem");
  await page.step("pageshow, the first load", () => page.dispatch("pageshow", false));
  await page.step("the page starts and stream 1 opens", () => {
    page.start();
    page.opens(1);
  });
  await page.step("pagehide, not kept", () => page.dispatch("pagehide", false));
  await page.step("pageshow, restored all the same", () => page.dispatch("pageshow", true));
  return { scenario: "a page is unloaded", steps: page.steps };
}

async function connectingRestored() {
  const page = createPage("filesystem");
  await page.step("the page starts but the socket has not opened", () => page.start());
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  await page.step("the fresh stream survives four errors", () => {
    for (let i = 0; i < 4; i += 1) {
      page.fails(2);
    }
  });
  return { scenario: "a connecting stream is parked and restored", steps: page.steps };
}

async function delayedInitialStreams() {
  const page = createPage("filesystem");
  await page.step("pagehide before startup completes", () => page.dispatch("pagehide", true));
  await page.step("initial streams requested while parked", () => {
    page.start();
    page.start();
    page.run(`
      currentPath = "run.jsonl";
      activeFiles.set("run.jsonl", { pid_alive: true });
      fileCache.set("run.jsonl", { type: "jsonl", bytes_read: 120, events: [] });
      maybeOpenLiveStream("run.jsonl", fileCache.get("run.jsonl"));
    `);
  });
  await page.step("pageshow, restored", () => page.dispatch("pageshow", true));
  return { scenario: "initial streams become ready while the page is parked", steps: page.steps };
}

/** The snapshot of the connection *id*: the server opens it as it sends it. */
function snapshotOf(page, id) {
  page.server.connections.add(id);
  return { connection: id, ...SNAPSHOT };
}

async function fileWatches() {
  const page = createPage("filesystem");
  page.server.generations.set("people.csv", "g1");
  page.server.generations.set("deep/notes.txt", "n1");
  await page.step("the page starts, and stream 1 sends the snapshot of connection c1", () => {
    page.start();
    page.opens(1);
    page.delivers(1, "fs.snapshot", snapshotOf(page, "c1"));
  });
  let disposeTable = null;
  await page.step("a table read at g1 watches its file: registered on c1", () => {
    const watches = page.loadFileWatches();
    disposeTable = watches.watch("people.csv", page.listener("table"), "g1");
  });
  await page.step("the file changes: file.changed on stream 1 tells the table once", () => {
    page.server.generations.set("people.csv", "g2");
    page.delivers(1, "file.changed", { path: "people.csv", generation: "g2" });
    page.delivers(1, "file.changed", { path: "people.csv", generation: "g2" });
  });
  await page.step("a resync: stream 1 ends and the page waits to reconnect", () => {
    page.delivers(1, "fs.resync_required", { reason: "connection_queue_overflow" });
  });
  await page.step("the file changes while no stream is open", () => {
    page.server.generations.set("people.csv", "g3");
  });
  await page.step(
    "stream 2 sends the same tree for c2: the watch registers again with g2, and hears g3",
    () => {
      page.elapse(2000);
      page.opens(2);
      page.delivers(2, "fs.snapshot", snapshotOf(page, "c2"));
    },
  );
  await page.step("the server restarts: it holds no connection", () => {
    page.server.connections.clear();
    page.fails(2, true);
  });
  await page.step("a tree's container watches a deep file: c2 is refused, so it waits", () => {
    page.run(`MetabrowserFileWatches.shared().watch("deep/notes.txt", {
      onChange: (change) => __did("tree: " + change.path + " is now " + change.generation),
      onState: (state, reason) => __did("tree: watch " + state + (reason ? " (" + reason + ")" : "")),
    }, "n1")`);
  });
  await page.step("the reconnected stream 3 sends c3: both watches register on it", () => {
    for (let failure = 0; failure < 4; failure += 1) {
      page.fails(2);
    }
    page.elapse(4000);
    page.opens(3);
    page.delivers(3, "fs.snapshot", snapshotOf(page, "c3"));
  });
  await page.step("pagehide, kept for Back", () => page.dispatch("pagehide", true));
  await page.step("pageshow, restored: stream 4 sends c4, and the watches move to it", () => {
    page.dispatch("pageshow", true);
    page.opens(4);
    page.delivers(4, "fs.snapshot", snapshotOf(page, "c4"));
  });
  await page.step("the table is disposed: its file is unregistered", () => disposeTable());
  return {
    scenario: "a page's file watches follow its event stream's connection",
    steps: page.steps,
  };
}

async function main() {
  const transcript = [
    await folderRestored(),
    await keptWhileReconnecting(),
    await liveLogRestored(),
    await pinRestored(),
    await unloaded(),
    await connectingRestored(),
    await delayedInitialStreams(),
    await fileWatches(),
  ];
  console.log(JSON.stringify(transcript, null, 2));
}

// file-watches-session.js runs its scenarios on this page.
module.exports = { createPage, snapshotOf };

if (require.main === module) {
  main().catch((error) => {
    console.error(error);
    process.exit(1);
  });
}
