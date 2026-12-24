// Browserless behavior test: hidden startup deferral of `mountPullsPanel` (mb-qdt9, Review A3).
//
// Drives the production `builtin_plugins/github/pulls-panel.js` with injected virtual timers,
// window event target, and fetch stub to verify every deferral, wake-up, explicit Refresh
// `retry: true`, and disposal cleanup path without wall-clock sleeps.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

const { FakeNode, FakeElement } = require("./pulls-test-dom.js");
const { withOperationalRequests } = require("./operational-requests-fixture.js");

const repoRoot = path.resolve(__dirname, "../..");
const panelPath = path.join(repoRoot, "src/metabrowser/builtin_plugins/github/pulls-panel.js");
const recorded = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-pulls-panel-responses.json"), "utf8"),
);
const optionalStacks = JSON.parse(
  fs.readFileSync(path.join(repoRoot, "tests/fixtures/github-stacks-responses.json"), "utf8"),
);

const freshEnvelope = recorded.open_current.body;
const freshRows = Array.isArray(freshEnvelope.rows)
  ? freshEnvelope.rows.map((row) => (typeof row === "string" ? JSON.parse(row) : row))
  : [];
const currentCatalogBody = {
  ...freshEnvelope,
  state: "current",
  refreshing: false,
  rows: freshRows,
};

async function settle() {
  for (let i = 0; i < 20; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

function createHarness({ pathname = "/view/", peekProjection = () => undefined } = {}) {
  const doc = {
    activeElement: null,
    visibilityState: "visible",
    body: new FakeElement("body"),
    addEventListener() {},
    removeEventListener() {},
    createElement: (tag) => new FakeElement(tag),
    createDocumentFragment: () => new FakeNode("#fragment"),
    importNode: (node) => new FakeElement(node.localName),
  };

  /** @type {Map<number, {fn: () => void, ms: number}>} */
  const timers = new Map();
  let nextTimerId = 1;
  /** @type {Map<string, Set<() => void>>} */
  const windowListeners = new Map();

  const win = {
    location: { pathname },
    addEventListener(type, fn, opts) {
      let set = windowListeners.get(type);
      if (!set) {
        set = new Set();
        windowListeners.set(type, set);
      }
      const wrapped = opts?.once
        ? () => {
            set.delete(wrapped);
            fn();
          }
        : fn;
      wrapped._orig = fn;
      set.add(wrapped);
    },
    removeEventListener(type, fn) {
      const set = windowListeners.get(type);
      if (!set) {
        return;
      }
      for (const entry of set) {
        if (entry === fn || entry._orig === fn) {
          set.delete(entry);
        }
      }
    },
    dispatch(type) {
      const set = windowListeners.get(type);
      if (!set) {
        return;
      }
      for (const entry of [...set]) {
        entry();
      }
    },
    listenerCount(type) {
      return windowListeners.get(type)?.size ?? 0;
    },
    setTimeout(fn, ms) {
      const id = nextTimerId;
      nextTimerId += 1;
      timers.set(id, { fn, ms });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    requestAnimationFrame: () => 0,
    cancelAnimationFrame() {},
    pendingTimers() {
      return [...timers.entries()].map(([id, entry]) => ({ id, ms: entry.ms }));
    },
    fireTimer(id) {
      const entry = timers.get(id);
      if (!entry) {
        return false;
      }
      timers.delete(id);
      entry.fn();
      return true;
    },
  };

  /** @type {Array<{method: string, route: string, body: unknown}>} */
  const requests = [];
  const fetchStub = async (route, init = {}) => {
    const method = init.method ?? "GET";
    const body = init.body ? JSON.parse(String(init.body)) : null;
    requests.push({ method, route: String(route), body });
    if (String(route).startsWith("/api/plugin/github/stacks")) {
      return {
        ok: true,
        status: optionalStacks.missing.status,
        headers: { get: () => optionalStacks.missing.etag },
        json: async () => optionalStacks.missing.body,
      };
    }
    if (String(route).startsWith("/api/plugin/github/pulls-prefetch")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({ prefetch: "not_due" }),
      };
    }
    if (String(route).startsWith("/api/plugin/github/pulls-refresh")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"pulls-refreshed"' },
        json: async () => ({
          refresh: "started",
          pulls: { ...currentCatalogBody, refreshing: false },
        }),
      };
    }
    if (String(route).startsWith("/api/plugin/github/pulls")) {
      return {
        ok: true,
        status: 200,
        headers: { get: () => '"pulls-current"' },
        json: async () => currentCatalogBody,
      };
    }
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({}),
    };
  };

  /** @type {Map<string, () => unknown>} */
  const refreshProviders = new Map();
  const refreshParts = {
    provide(id, fn) {
      refreshProviders.set(id, fn);
      return () => {
        if (refreshProviders.get(id) === fn) {
          refreshProviders.delete(id);
        }
      };
    },
    provideTooltip() {
      return () => {};
    },
  };

  const mb = {
    ...require("./sdk-ref-fixture.js").refHelpers(doc),
    perf: { measure: (_label, work) => work(), measureAsync: (_label, work) => work() },
    filterControls: {
      groupHtml: () => "<div></div>",
      bind: () => () => {},
    },
    formatTimestamp: (seconds) => new Date(seconds * 1000).toISOString(),
    objects: { peekProjection },
  };

  const saved = {};
  const globals = {
    document: doc,
    window: win,
    navigator: { onLine: true },
    getComputedStyle: () => ({ getPropertyValue: () => "24" }),
    HTMLElement: FakeElement,
    Element: FakeElement,
    MouseEvent: class {},
    DOMParser: class {
      parseFromString() {
        return { body: { firstElementChild: new FakeElement("svg") } };
      }
    },
    fetch: fetchStub,
  };
  for (const [key, value] of Object.entries(globals)) {
    saved[key] = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { value, configurable: true, writable: true });
  }

  return {
    doc,
    win,
    mb,
    requests,
    refreshParts,
    refreshProviders,
    restore() {
      for (const [key, desc] of Object.entries(saved)) {
        if (desc) {
          Object.defineProperty(globalThis, key, desc);
        } else {
          delete globalThis[key];
        }
      }
    },
  };
}

function mountWith(panel, harness, { shown = false, refreshAhead = true } = {}) {
  const container = new FakeElement("div");
  const handle = panel.mountPullsPanel(
    container,
    {
      kind: "pull-request-list",
      pullsNav: {
        filter: "open",
        current: null,
        shown,
        refreshAhead,
        refreshParts: harness.refreshParts,
        scrollRoot: null,
        open() {},
        file: null,
        fileHref: () => null,
        pageFor: () => null,
        onPageChange: () => () => {},
        filterChanged() {},
      },
    },
    harness.mb,
  );
  return handle;
}

const hasStartedRequests = (requests) =>
  requests.some(
    (r) =>
      r.route.startsWith("/api/plugin/github/pulls") ||
      r.route.startsWith("/api/plugin/github/stacks"),
  );

async function main() {
  const panel = await import(pathToFileURL(panelPath).href).then(withOperationalRequests);

  // 1. Hidden mount on `/view/` with refreshAhead defers startup; event wakes & clears timer.
  let eventWakeResult;
  {
    const h = createHarness({ pathname: "/view/" });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      const deferredReqs = h.requests.length;
      const ceilingTimers = h.win.pendingTimers().filter((t) => t.ms === 1500);
      const listenersBefore = h.win.listenerCount("metabrowser:overview-primary-settled");
      assert.equal(deferredReqs, 0);
      assert.equal(ceilingTimers.length, 1);
      assert.equal(listenersBefore, 1);

      h.win.dispatch("metabrowser:overview-primary-settled");
      await settle();
      const ceilingTimersAfter = h.win.pendingTimers().filter((t) => t.ms === 1500);
      eventWakeResult = {
        deferredReqs,
        ceilingMs: ceilingTimers[0].ms,
        startedAfterEvent: hasStartedRequests(h.requests),
        ceilingClearedAfterEvent: ceilingTimersAfter.length === 0,
        listenersAfterEvent: h.win.listenerCount("metabrowser:overview-primary-settled"),
      };
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 2. Ceiling timer (1500 ms) wakes hidden startup and removes window listener.
  let ceilingWakeResult;
  {
    const h = createHarness({ pathname: "/view/" });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      assert.equal(h.requests.length, 0);
      const ceiling = h.win.pendingTimers().find((t) => t.ms === 1500);
      assert.ok(ceiling);
      h.win.fireTimer(ceiling.id);
      await settle();
      ceilingWakeResult = {
        startedAfterCeiling: hasStartedRequests(h.requests),
        listenersAfterCeiling: h.win.listenerCount("metabrowser:overview-primary-settled"),
      };
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 3. Pulls/pull/stack routes start immediately without deferring even when hidden.
  const immediateRoutes = {};
  for (const pathname of ["/pulls", "/pull/7", "/stack/1"]) {
    const h = createHarness({ pathname });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      immediateRoutes[pathname] = {
        startedImmediately: hasStartedRequests(h.requests),
        ceilingTimerCount: h.win.pendingTimers().filter((t) => t.ms === 1500).length,
      };
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 4. Overview already settled (`peekProjection` reports ready git-pulse + updates) starts immediately.
  let alreadySettledStarted = false;
  {
    const h = createHarness({
      pathname: "/view/",
      peekProjection: (ref) => {
        if (ref.name === "git-pulse") {
          return { is_repo: true, progress: { state: "ready" } };
        }
        if (ref.name === "updates") {
          return { rows: [] };
        }
        return undefined;
      },
    });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      alreadySettledStarted =
        hasStartedRequests(h.requests) &&
        h.win.pendingTimers().filter((t) => t.ms === 1500).length === 0;
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 5. Direct wake-ups: setShown(true), setCurrent(7), setCurrent(null, {stack:1}), pick(7), ensureStarted().
  const directWakeups = {};
  for (const [label, wake] of [
    ["setShown", (handle) => handle.setShown(true)],
    ["setCurrentPull", (handle) => handle.setCurrent(7)],
    ["setCurrentStack", (handle) => handle.setCurrent(null, null, { stack: 1 })],
    ["pick", (handle) => handle.pick(7)],
    ["ensureStarted", () => panel.getActivePullsPanel()?.ensureStarted?.()],
  ]) {
    const h = createHarness({ pathname: "/view/" });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      assert.equal(h.requests.length, 0);
      wake(handle);
      await settle();
      directWakeups[label] = {
        started: hasStartedRequests(h.requests),
        ceilingCleared: h.win.pendingTimers().filter((t) => t.ms === 1500).length === 0,
        listenerCleared: h.win.listenerCount("metabrowser:overview-primary-settled") === 0,
      };
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 6. Explicit Refresh via `refreshParts.provide("pulls")` while deferred starts AND runs `{ retry: true }`!
  let explicitRefreshResult;
  {
    const h = createHarness({ pathname: "/view/" });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      assert.equal(h.requests.length, 0);
      const pullsRefreshFn = h.refreshProviders.get("pulls");
      assert.ok(pullsRefreshFn, "expected refreshParts provider for pulls");
      await pullsRefreshFn();
      await settle();
      const refreshPost = h.requests.find(
        (r) => r.method === "POST" && r.route.startsWith("/api/plugin/github/pulls-refresh"),
      );
      explicitRefreshResult = {
        startedCatalogGet: h.requests.some(
          (r) => r.method === "GET" && r.route.startsWith("/api/plugin/github/pulls"),
        ),
        executedRetryRefresh: Boolean(refreshPost && refreshPost.body?.retry === true),
      };
      handle.dispose();
    } finally {
      h.restore();
    }
  }

  // 7. Disposing while deferred cancels ceiling timer and detaches window listener cleanly.
  let disposeCleanupResult;
  {
    const h = createHarness({ pathname: "/view/" });
    try {
      const handle = mountWith(panel, h, { shown: false, refreshAhead: true });
      await settle();
      assert.equal(h.win.pendingTimers().filter((t) => t.ms === 1500).length, 1);
      assert.equal(h.win.listenerCount("metabrowser:overview-primary-settled"), 1);
      handle.dispose();
      const timersAfterDispose = h.win.pendingTimers().filter((t) => t.ms === 1500).length;
      const listenersAfterDispose = h.win.listenerCount("metabrowser:overview-primary-settled");
      h.win.dispatch("metabrowser:overview-primary-settled");
      await settle();
      disposeCleanupResult = {
        timersAfterDispose,
        listenersAfterDispose,
        requestsAfterDispose: h.requests.length,
      };
    } finally {
      h.restore();
    }
  }

  process.stdout.write(
    `${JSON.stringify(
      {
        eventWakeResult,
        ceilingWakeResult,
        immediateRoutes,
        alreadySettledStarted,
        directWakeups,
        explicitRefreshResult,
        disposeCleanupResult,
      },
      null,
      2,
    )}\n`,
  );
}

main().catch((error) => {
  process.stderr.write(`${error.stack || error}\n`);
  process.exit(1);
});
