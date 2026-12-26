// Browserless session: Cloud Status & Activity popover (static/health-status.js),
// Refresh offline-probe integration (static/refresh-plan.js), live event-log minibrowser
// (builtin_plugins/event_log/event-log-views.js), and SDK health/notice helpers.
//
// Runs unmodified production scripts in isolated VM realms so V8 coverage exercises
// `describeHealth`, `scaleActivityBars`, `renderHealthTooltipHtml`, `createHealthMonitor`,
// and `mountNetworkStatusControl` directly.
//
// `node tests/dom/health-status-session.js` prints the deterministic JSON transcript;
// `tests/golden/cli-ui-health-status.tryscript.md` pins it and
// `tests/test_health_status_session.py` asserts its invariants.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");

const repoRoot = path.resolve(__dirname, "../..");
const healthStatusFile = path.join(repoRoot, "src/metabrowser/static/health-status.js");
const healthStatusSource = fs.readFileSync(healthStatusFile, "utf8");
const refreshPlanFile = path.join(repoRoot, "src/metabrowser/static/refresh-plan.js");
const refreshPlanSource = fs.readFileSync(refreshPlanFile, "utf8");
const eventLogViewsFile = path.join(
  repoRoot,
  "src/metabrowser/builtin_plugins/event_log/event-log-views.js",
);

const turn = () => new Promise((resolve) => setImmediate(resolve));
async function settle(turns = 8) {
  for (let index = 0; index < turns; index += 1) {
    await turn();
  }
}

/** Minimal deterministic DOM for mounting `#nav-network-btn`, `#network-status-panel`, and modals. */
class TestText {
  constructor(data) {
    this.nodeName = "#text";
    this.nodeType = 3;
    this.data = String(data);
    this.parentNode = null;
  }
  get textContent() {
    return this.data;
  }
  set textContent(value) {
    this.data = String(value);
  }
  remove() {
    this.parentNode?.removeChild(this);
  }
}

class TestElement {
  constructor(tag, ownerDocument) {
    this.nodeName = tag.toUpperCase();
    this.localName = tag.toLowerCase();
    this.tagName = this.nodeName;
    this.nodeType = 1;
    this.ownerDocument = ownerDocument;
    this.parentNode = null;
    this.childNodes = [];
    this.attributes = new Map();
    this.dataset = {};
    this.classes = new Set();
    this.hidden = false;
    this.disabled = false;
    this.inert = false;
    this.id = "";
    this.type = "";
    this._innerHTML = "";
    this.listeners = new Map();
    this.style = {
      setProperty(name, value) {
        this[name] = value;
      },
      removeProperty(name) {
        delete this[name];
      },
    };
  }
  get children() {
    return this.childNodes.filter((child) => child.nodeType === 1);
  }
  get firstElementChild() {
    return this.children[0] ?? null;
  }
  get lastChild() {
    return this.childNodes.at(-1) ?? null;
  }
  get isConnected() {
    let at = this;
    while (at.parentNode) {
      at = at.parentNode;
    }
    return at === this.ownerDocument.body || at === this.ownerDocument.root;
  }
  get className() {
    return [...this.classes].join(" ");
  }
  set className(value) {
    this.classes = new Set(String(value).split(/\s+/).filter(Boolean));
  }
  get classList() {
    const classes = this.classes;
    return {
      add(...names) {
        for (const name of names) {
          classes.add(name);
        }
      },
      remove(...names) {
        for (const name of names) {
          classes.delete(name);
        }
      },
      contains: (name) => classes.has(name),
      toggle(name, on) {
        const next = on ?? !classes.has(name);
        if (next) {
          classes.add(name);
        } else {
          classes.delete(name);
        }
        return next;
      },
    };
  }
  get innerHTML() {
    return this._innerHTML;
  }
  set innerHTML(value) {
    this._innerHTML = String(value);
    this.childNodes = [];
  }
  get textContent() {
    if (this.childNodes.length === 0 && this._innerHTML) {
      return this._innerHTML.replace(/<[^>]+>/g, "");
    }
    return this.childNodes.map((child) => child.textContent).join("");
  }
  set textContent(value) {
    this._innerHTML = "";
    this.replaceChildren(new TestText(value));
  }
  append(...nodes) {
    for (const node of nodes) {
      const child = typeof node === "string" ? new TestText(node) : node;
      child.parentNode?.removeChild(child);
      child.parentNode = this;
      this.childNodes.push(child);
    }
  }
  insertBefore(node, before) {
    node.parentNode?.removeChild(node);
    node.parentNode = this;
    const index = before === null ? this.childNodes.length : this.childNodes.indexOf(before);
    this.childNodes.splice(index < 0 ? this.childNodes.length : index, 0, node);
    return node;
  }
  removeChild(child) {
    const index = this.childNodes.indexOf(child);
    if (index >= 0) {
      this.childNodes.splice(index, 1);
      child.parentNode = null;
    }
  }
  remove() {
    this.parentNode?.removeChild(this);
  }
  replaceChildren(...nodes) {
    for (const child of [...this.childNodes]) {
      this.removeChild(child);
    }
    this._innerHTML = "";
    this.append(...nodes);
  }
  contains(node) {
    for (let at = node; at; at = at.parentNode) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  setAttribute(name, value) {
    const text = String(value);
    if (name === "id") {
      this.id = text;
    } else if (name === "class") {
      this.className = text;
    } else if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[key] = text;
    } else {
      this.attributes.set(name, text);
    }
  }
  getAttribute(name) {
    if (name === "id") {
      return this.id || null;
    }
    if (name === "class") {
      return this.className;
    }
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      return Object.hasOwn(this.dataset, key) ? this.dataset[key] : null;
    }
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }
  hasAttribute(name) {
    return this.getAttribute(name) !== null;
  }
  removeAttribute(name) {
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      delete this.dataset[key];
    } else {
      this.attributes.delete(name);
    }
  }
  addEventListener(type, listener) {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }
  removeEventListener(type, listener) {
    const list = this.listeners.get(type);
    if (!list) {
      return;
    }
    const index = list.indexOf(listener);
    if (index >= 0) {
      list.splice(index, 1);
    }
  }
  dispatchEvent(event) {
    const payload = { target: this, preventDefault() {}, ...event };
    for (const listener of [...(this.listeners.get(payload.type) ?? [])]) {
      listener(payload);
    }
  }
  click() {
    this.dispatchEvent({ type: "click" });
  }
  focus() {
    this.ownerDocument.activeElement = this;
  }
  getBoundingClientRect() {
    return { top: 4, bottom: 28, left: 220, right: 290, width: 70, height: 24 };
  }
  matchesSelector(selector) {
    if (selector.startsWith("#")) {
      return this.id === selector.slice(1);
    }
    if (selector.startsWith(".")) {
      return this.classes.has(selector.slice(1));
    }
    const attrMatch = /^\[([^=\]]+)(?:="([^"]*)")?\]$/.exec(selector);
    if (attrMatch) {
      const value = this.getAttribute(attrMatch[1]);
      return attrMatch[2] === undefined ? value !== null : value === attrMatch[2];
    }
    return this.localName === selector.toLowerCase();
  }
  querySelectorAll(selector) {
    const found = [];
    const visit = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType !== 1) {
          continue;
        }
        if (child.matchesSelector(selector)) {
          found.push(child);
        }
        visit(child);
      }
    };
    visit(this);
    return found;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] ?? null;
  }
}

function createTestDocument() {
  const doc = {
    hidden: false,
    activeElement: null,
    listeners: new Map(),
    createElement(tag) {
      return new TestElement(tag, doc);
    },
    createTextNode(data) {
      return new TestText(data);
    },
    addEventListener(type, listener) {
      const list = doc.listeners.get(type) ?? [];
      list.push(listener);
      doc.listeners.set(type, list);
    },
    removeEventListener(type, listener) {
      const list = doc.listeners.get(type);
      if (!list) {
        return;
      }
      const index = list.indexOf(listener);
      if (index >= 0) {
        list.splice(index, 1);
      }
    },
    dispatchEvent(event) {
      for (const listener of [...(doc.listeners.get(event.type) ?? [])]) {
        listener({ preventDefault() {}, ...event });
      }
    },
    getElementById(id) {
      return doc.root.querySelector(`#${id}`);
    },
    querySelector(selector) {
      return doc.root.querySelector(selector);
    },
    querySelectorAll(selector) {
      return doc.root.querySelectorAll(selector);
    },
  };
  doc.root = new TestElement("html", doc);
  doc.body = new TestElement("body", doc);
  doc.root.append(doc.body);
  return doc;
}

function loadHealthStatus(globals = {}) {
  const context = vm.createContext({
    console,
    Promise,
    Set,
    Map,
    Symbol,
    AbortController,
    URLSearchParams,
    setTimeout,
    clearTimeout,
    ...globals,
  });
  context.window = context;
  vm.runInContext(healthStatusSource, context, { filename: healthStatusFile });
  return context;
}

function makeFakeResponse(status, body, headers = {}) {
  const lower = Object.fromEntries(
    Object.entries(headers).map(([key, value]) => [key.toLowerCase(), value]),
  );
  return {
    status,
    ok: status >= 200 && status < 300,
    headers: { get: (name) => lower[String(name).toLowerCase()] ?? null },
    async json() {
      return body;
    },
  };
}

function stepDescribeHealth(api) {
  const cases = [
    [
      "plain folder online",
      { mode: "folder", sseState: "ok", navigatorOnline: true },
      { serverHealth: { mode: "folder", level: "online" }, sseState: "ok", navigatorOnline: true },
    ],
    [
      "plain local folder invariant (navigator offline stays online)",
      { mode: "folder", sseState: "ok", navigatorOnline: false },
      {
        serverHealth: { mode: "folder", level: "online", connectivity: { state: "online" } },
        sseState: "ok",
        navigatorOnline: false,
      },
    ],
    [
      "folder with remote provider offline",
      { mode: "folder", remoteProvider: "offline" },
      {
        serverHealth: { mode: "folder", level: "online" },
        sseState: "ok",
        navigatorOnline: true,
        providers: [
          { id: "github", level: "offline", summary: "GitHub is offline.", dependsOnRemote: true },
        ],
      },
    ],
    [
      "mirror online",
      { mode: "mirror", level: "online" },
      {
        serverHealth: { mode: "mirror", level: "online", connectivity: { state: "online" } },
        sseState: "ok",
        navigatorOnline: true,
      },
    ],
    [
      "mirror offline via navigator",
      { mode: "mirror", navigatorOnline: false },
      {
        serverHealth: { mode: "mirror", level: "online", connectivity: { state: "online" } },
        sseState: "ok",
        navigatorOnline: false,
      },
    ],
    [
      "mirror working offline manually",
      { mode: "mirror", manual_offline: true },
      {
        serverHealth: {
          mode: "mirror",
          level: "manual_offline",
          connectivity: { state: "offline", manual_offline: true },
        },
        sseState: "ok",
        navigatorOnline: true,
      },
    ],
    [
      "mirror degraded subsystem",
      { mode: "mirror", subsystem: "degraded" },
      {
        serverHealth: {
          mode: "mirror",
          level: "online",
          connectivity: { state: "online" },
          subsystems: [{ id: "mirror", level: "degraded", summary: "Mirror updates are slow." }],
        },
        sseState: "ok",
        navigatorOnline: true,
      },
    ],
    [
      "SSE reconnecting degrades plane A",
      { mode: "folder", sseState: "reconnecting" },
      {
        serverHealth: { mode: "folder", level: "online" },
        sseState: "reconnecting",
        navigatorOnline: true,
      },
    ],
    [
      "Plane A unreachable overrides online and manual offline",
      { mode: "mirror", sseState: "unreachable", manual_offline: true },
      {
        serverHealth: {
          mode: "mirror",
          level: "manual_offline",
          connectivity: { state: "offline", manual_offline: true },
        },
        sseState: "unreachable",
        navigatorOnline: true,
      },
    ],
  ];
  return {
    step: "describeHealth aggregates Plane A and Plane B with plain-folder invariant",
    cases: cases.map(([name, _meta, input]) => {
      const out = api.describeHealth(input);
      return {
        name,
        level: out.level,
        label: out.label,
        defaultTab: out.defaultTab,
        manualOffline: out.manualOffline,
        summary: out.summary,
        detailLines: [...out.detailLines],
      };
    }),
  };
}

function stepScaleActivityBars(api) {
  const sample = [
    [0, 0, 0, 0, 0],
    [0, 0, 3, 2048, 0],
    [2, 0, 1, 65536, 4096],
    [1, 2, 0, 0, 0],
    [50, 0, 0, 4_000_000, 0],
  ];
  const headerBars = api.scaleActivityBars(sample, 12);
  const wideBars = api.scaleActivityBars(sample, 24);
  assert.equal(headerBars.length, 12);
  assert.equal(wideBars.length, 24);
  assert.equal(headerBars[0].height, 0);
  assert.equal(headerBars[0].kind, "idle");
  return {
    step: "scaleActivityBars pads to barCount and scales idle, local, upstream, and error buckets",
    headerCount: headerBars.length,
    wideCount: wideBars.length,
    trailingFive: headerBars.slice(-5).map((bar) => ({
      kind: bar.kind,
      height: bar.height,
    })),
  };
}

function stepTooltipHtml(api) {
  const models = [
    api.describeHealth({ serverHealth: { mode: "mirror", level: "online" }, sseState: "ok" }),
    api.describeHealth({
      serverHealth: {
        mode: "mirror",
        level: "manual_offline",
        connectivity: { state: "offline", manual_offline: true },
      },
      sseState: "ok",
    }),
    api.describeHealth({
      serverHealth: {
        mode: "mirror",
        level: "degraded",
        subsystems: [{ id: "pulls", level: "degraded", summary: "Pull requests <paused> & slow." }],
      },
      sseState: "ok",
    }),
    api.describeHealth({
      serverHealth: { mode: "folder", level: "online" },
      sseState: "unreachable",
    }),
  ];
  return {
    step: "renderHealthTooltipHtml emits escaped .tip-name and .tip-detail copy",
    tooltips: models.map((model) => ({
      level: model.level,
      html: api.renderHealthTooltipHtml(model),
    })),
  };
}

async function stepHealthMonitor(ctx) {
  const api = ctx.MetabrowserHealthStatus;
  // Plant a pre-mount health provider before starting the monitor to prove queue draining.
  const queueKey = Symbol.for("metabrowser.pendingHealthProviders");
  const pending = new Set();
  const providerEntry = {
    partId: "pulls",
    fn: () => ({
      id: "pulls",
      level: "degraded",
      summary: "Pull requests are waiting to sync.",
      dependsOnRemote: true,
    }),
    release: null,
    cancelled: false,
  };
  pending.add(providerEntry);
  ctx[queueKey] = pending;

  let hidden = false;
  const navigatorOnline = true;
  let sseCallback = null;
  let windowHandlers = null;
  const requests = [];
  const timers = [];
  let nextTimerId = 1;
  const healthResponses = [
    makeFakeResponse(
      200,
      {
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 1 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 0, local: 0, names: [] },
          buckets: [[1, 0, 2, 4096, 512]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-1"' },
    ),
    makeFakeResponse(304, null, { etag: '"h-1"' }),
    makeFakeResponse(
      200,
      {
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 1 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 1, local: 0, names: ["fetch"] },
          buckets: [[2, 0, 0, 8192, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-2"' },
    ),
    makeFakeResponse(
      200,
      {
        level: "manual_offline",
        mode: "mirror",
        connectivity: { state: "offline", manual_offline: true, recovery_epoch: 2 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 0, local: 0, names: [] },
          buckets: [[0, 0, 1, 0, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-3"' },
    ),
    makeFakeResponse(
      200,
      {
        level: "manual_offline",
        mode: "mirror",
        connectivity: { state: "offline", manual_offline: true, recovery_epoch: 2 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 0, local: 0, names: [] },
          buckets: [[0, 0, 1, 0, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-3"' },
    ),
    makeFakeResponse(
      200,
      {
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 3 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 0, local: 0, names: [] },
          buckets: [[1, 0, 0, 1024, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-4"' },
    ),
    makeFakeResponse(
      200,
      {
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 4 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 0, local: 0, names: [] },
          buckets: [[1, 0, 0, 1024, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-5"' },
    ),
  ];

  const monitor = api.createHealthMonitor({
    fetch: async (url, init = {}) => {
      const method = init.method ?? "GET";
      requests.push({
        method,
        url,
        ifNoneMatch: init.headers?.["if-none-match"] ?? null,
        body: init.body ? JSON.parse(init.body) : null,
      });
      if (method === "POST") {
        return makeFakeResponse(200, { ok: true });
      }
      return healthResponses.shift() ?? makeFakeResponse(304, null);
    },
    setTimeout: (fn, delay) => {
      const id = nextTimerId++;
      timers.push({ id, fn, delay, cancelled: false });
      return id;
    },
    clearTimeout: (id) => {
      const entry = timers.find((item) => item.id === id);
      if (entry) {
        entry.cancelled = true;
      }
    },
    isHidden: () => hidden,
    isNavigatorOnline: () => navigatorOnline,
    subscribeSseState: (cb) => {
      sseCallback = cb;
      return () => {
        sseCallback = null;
      };
    },
    subscribeWindowEvents: (handlers) => {
      windowHandlers = handlers;
      return () => {
        windowHandlers = null;
      };
    },
  });

  const activeTimers = () => timers.filter((item) => !item.cancelled);

  monitor.start();
  await settle();
  const afterInitial = {
    level: monitor.snapshot().level,
    drainedProviders: pending.size === 0 && typeof providerEntry.release === "function",
    idleDelayMs: activeTimers().at(-1)?.delay ?? null,
  };

  // Release degraded pre-mount provider -> returns to online.
  providerEntry.release();
  const afterProviderRelease = monitor.snapshot().level;

  // Trigger scheduled idle poll -> sends If-None-Match and receives 304.
  const idleTimer = activeTimers().at(-1);
  idleTimer.cancelled = true;
  idleTimer.fn();
  await settle();
  const after304 = {
    level: monitor.snapshot().level,
    delayMs: activeTimers().at(-1)?.delay ?? null,
  };

  // Open popover -> polls immediately, receives upstream in_flight=1, schedules 1000ms live tick.
  monitor.setPopoverOpen(true);
  await settle();
  const afterOpen = {
    delayMs: activeTimers().at(-1)?.delay ?? null,
    inFlightUpstream: monitor.snapshot().inFlight.upstream,
  };

  // Hide document -> pauses polling (0 active timers).
  hidden = true;
  windowHandlers.onVisibilityChange();
  const timersWhileHidden = activeTimers().length;

  // Become visible again -> polls immediately.
  hidden = false;
  monitor.setPopoverOpen(false);
  windowHandlers.onVisibilityChange();
  await settle();

  // Manual offline toggle + checkNow while manual offline (does not override manual offline).
  await monitor.setManualOffline(true);
  const afterManualOffline = {
    level: monitor.snapshot().level,
    manualOffline: monitor.snapshot().manualOffline,
  };
  await monitor.checkNow();

  // Turn manual offline off, then checkNow sends hint="online".
  await monitor.setManualOffline(false);
  await monitor.checkNow();

  // Plane A fetch drop and SSE state drop.
  monitor.notifyFetchError();
  const afterFetchError = monitor.snapshot().level;
  monitor.notifyFetchOk();
  const afterFetchOk = monitor.snapshot().level;
  sseCallback("reconnecting");
  const afterSseReconnecting = monitor.snapshot().level;
  sseCallback("unreachable");
  const afterSseUnreachable = monitor.snapshot().level;
  sseCallback("ok");
  await settle();
  const afterSseOk = monitor.snapshot().level;

  monitor.dispose();
  return {
    step: "createHealthMonitor polls with ETag 304, switches 10s/1s cadence, pauses when hidden, and tracks Plane A/B actions",
    afterInitial,
    afterProviderRelease,
    after304,
    afterOpen,
    timersWhileHidden,
    afterManualOffline,
    planeA: {
      afterFetchError,
      afterFetchOk,
      afterSseReconnecting,
      afterSseUnreachable,
      afterSseOk,
    },
    requests,
  };
}

async function stepMountedControl() {
  const doc = createTestDocument();
  const button = doc.createElement("button");
  button.id = "nav-network-btn";
  button.className = "icon-btn nav-network-btn";
  button.setAttribute("data-tip-text", "Network and logs");
  button.setAttribute("data-health", "online");
  button.setAttribute("aria-expanded", "false");
  const meter = doc.createElement("span");
  meter.className = "nav-network-meter";
  for (let index = 0; index < 12; index += 1) {
    const bar = doc.createElement("span");
    bar.className = "nav-network-bar";
    meter.append(bar);
  }
  button.append(meter);
  doc.body.append(button);

  const tooltipEvents = [];
  const menuEvents = [];
  const minibrowserEvents = [];
  let pluginLoads = 0;
  let boundFilterHandlers = null;

  const mockWindow = {
    innerWidth: 1024,
    innerHeight: 768,
    addEventListener() {},
    removeEventListener() {},
    METABROWSER_REPOSITORY_CONTEXT: {
      owner: "octo",
      name: "demo",
      host: "github.com",
      revision: "abc",
      branch: "main",
      served_prefix: "",
    },
    MetabrowserIcons: { copy: "<svg></svg>" },
    MetabrowserTooltip: {
      show(html, anchor) {
        tooltipEvents.push({
          type: "show",
          anchorId: anchor?.id ?? null,
          hasTipName: html.includes("tip-name"),
        });
      },
      hide(anchor) {
        tooltipEvents.push({ type: "hide", anchorId: anchor?.id ?? null });
      },
    },
    metabrowser: {
      ownDelegate(el) {
        el.dataset.mbOwner = "";
      },
      createLoadingProgress(_mode, label) {
        const el = doc.createElement("div");
        el.textContent = label;
        return el;
      },
      menus: {
        dismissible(spec) {
          menuEvents.push({ type: "register", name: spec.name });
          return {
            opened() {
              menuEvents.push({ type: "opened", name: spec.name });
            },
            closed() {
              menuEvents.push({ type: "closed", name: spec.name });
            },
            dispose() {
              menuEvents.push({ type: "dispose", name: spec.name });
            },
          };
        },
      },
      filterControls: {
        keepFocus: () => () => {},
        toggleHtml(spec) {
          return `<button class="chip chip-toggle" data-chip-key="${spec.key}" data-pressed="${spec.pressed}">${spec.label}</button>`;
        },
        bind(_root, handlers) {
          boundFilterHandlers = handlers;
          return () => {
            boundFilterHandlers = null;
          };
        },
      },
    },
  };

  const ctx = loadHealthStatus({
    document: doc,
    ...mockWindow,
  });
  // `mountNetworkStatusControl` ran once automatically on script load; dispose and remount with
  // controlled dependencies for deterministic trace capture.
  ctx.MetabrowserNetworkStatus?.dispose();
  tooltipEvents.length = 0;
  menuEvents.length = 0;

  // Re-add data-tip-text to verify mount strips it.
  button.setAttribute("data-tip-text", "Network and logs");

  const monitor = ctx.MetabrowserHealthStatus.createHealthMonitor({
    fetch: async (_url, init = {}) => {
      if (init.method === "POST") {
        return makeFakeResponse(200, { ok: true });
      }
      return makeFakeResponse(200, {
        level: "degraded",
        mode: "mirror",
        connectivity: { state: "degraded", manual_offline: false, recovery_epoch: 1 },
        subsystems: [{ id: "mirror", level: "degraded", summary: "Origin fetch timed out." }],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { upstream: 1, local: 2, names: ["fetch"] },
          buckets: [
            [0, 0, 1, 512, 0],
            [0, 2, 0, 0, 0],
          ],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      });
    },
    setTimeout: () => 1,
    clearTimeout() {},
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: () => () => {},
  });

  const controller = ctx.MetabrowserHealthStatus.mountNetworkStatusControl({
    doc,
    win: ctx,
    monitor,
    githubEnabled: true,
    fetch: async (url) => {
      if (url === "/api/plugin/github/gh-requests") {
        return makeFakeResponse(200, {
          requests: {
            requests: 12,
            core: 8,
            graphql_points: 14,
            share_304: 0.333,
            peak_in_flight: 2,
            latency: { p50_ms: 140, p95_ms: 620 },
          },
          lanes: {
            visible: { requests: 7, core: 5, share_304: 0.4, latency: { p50_ms: 110 } },
            background: { requests: 5, core: 3, share_304: 0.2, latency: { p50_ms: 210 } },
          },
        });
      }
      return makeFakeResponse(404, {});
    },
    loadEventLogPlugin: async () => {
      pluginLoads += 1;
      return {
        mountLiveMinibrowser(container, options) {
          minibrowserEvents.push({
            action: "mount",
            view: options?.view,
            filter: options?.filter,
            limit: options?.limit,
          });
          let view = options?.view ?? "errors";
          let filter = options?.filter ?? "network";
          container.textContent = `live:${view}:${filter}`;
          return {
            refresh() {
              minibrowserEvents.push({ action: "refresh", view, filter });
            },
            setView(nextView) {
              view = nextView;
              minibrowserEvents.push({ action: "setView", view });
              container.textContent = `live:${view}:${filter}`;
            },
            setFilter(nextFilter) {
              filter = nextFilter;
              minibrowserEvents.push({ action: "setFilter", filter });
            },
            getView: () => view,
            getFilter: () => filter,
            dispose() {
              minibrowserEvents.push({ action: "dispose" });
            },
          };
        },
      };
    },
  });

  await monitor.pollNow();
  await settle();

  const beforeOpen = {
    dataTipRemoved: !button.hasAttribute("data-tip-text"),
    healthAttr: button.dataset.health,
    ariaLabel: button.getAttribute("aria-label"),
    pluginLoadsBeforeOpen: pluginLoads,
    trailingBarKinds: button
      .querySelectorAll(".nav-network-bar")
      .slice(-2)
      .map((b) => b.dataset.kind),
  };

  // Pointer-only tooltip: mouseenter shows, update does NOT re-show, focus does NOT show, mouseleave hides.
  button.dispatchEvent({ type: "mouseenter" });
  monitor.notifyRefresh(true);
  button.dispatchEvent({ type: "focus" });
  button.dispatchEvent({ type: "mouseleave" });
  monitor.notifyRefresh(false);

  // Click button -> opens popover on defaultTab ("errors" because degraded) and lazily loads event-log.
  button.click();
  await settle();
  const panel = controller.panel;
  const tabLabels = panel.querySelectorAll(".tab-btn").map((b) => ({
    id: b.dataset.healthTab,
    label: b.textContent,
    selected: b.getAttribute("aria-selected"),
  }));

  // Switch to GitHub API tab and verify summary rendered.
  const ghTab = panel.querySelectorAll(".tab-btn").find((b) => b.dataset.healthTab === "github");
  ghTab.click();
  await settle();
  const githubSummaryText = panel.querySelector(".network-status-github").textContent;

  // Switch to Timeline tab.
  const timelineTab = panel
    .querySelectorAll(".tab-btn")
    .find((b) => b.dataset.healthTab === "timeline");
  timelineTab.click();
  await settle();

  // Toggle Work offline via filterControls handler.
  boundFilterHandlers.onToggle("work-offline", true);
  await settle();

  // Open full logs overlay, verify modal appended to body, then close via Escape.
  const fullBtn = panel.querySelector(".network-status-full-btn");
  fullBtn.click();
  await settle();
  const fullModalPresent = doc.body.querySelector(".network-status-full-modal") !== null;
  doc.dispatchEvent({ type: "keydown", key: "Escape" });
  const fullModalAfterEscape = doc.body.querySelector(".network-status-full-modal") !== null;

  controller.dispose();
  monitor.dispose();

  return {
    step: "mountNetworkStatusControl wires button, pointer-only tooltip, dismissible popover, lazy event-log minibrowser, GitHub API tab, and full-logs overlay",
    beforeOpen,
    tooltipEvents,
    menuEvents,
    pluginLoadsAfterOpen: pluginLoads,
    panelClassName: panel.className,
    panelPositioned: {
      top: panel.style.top,
      left: panel.style.left,
      width: panel.style.width,
      maxHeight: panel.style.maxHeight,
    },
    tabLabels,
    githubHasTotals:
      githubSummaryText.includes("Requests12") &&
      githubSummaryText.includes("REST calls8") &&
      githubSummaryText.includes("Unchanged (304)33%"),
    minibrowserEvents,
    fullOverlay: {
      opened: fullModalPresent,
      closedOnEscape: !fullModalAfterEscape,
    },
  };
}

async function stepRefreshOfflineAndLiveMinibrowser() {
  // 1. Verify refresh-plan.js calls MetabrowserNetworkStatus.checkNow() when offline
  //    and notifies notifyRefresh(true/false).
  const refreshEvents = [];
  const doc = createTestDocument();
  const refreshBtn = doc.createElement("button");
  refreshBtn.id = "nav-refresh";
  const preview = doc.createElement("div");
  preview.id = "preview-pane";
  preview.dataset.previewOwner = "file";
  const tab = doc.createElement("button");
  tab.setAttribute("data-tab", "files");
  const refreshDoc = {
    getElementById: (id) =>
      id === "nav-refresh" ? refreshBtn : id === "preview-pane" ? preview : null,
    querySelector: () => tab,
  };
  const refreshCtx = vm.createContext({
    console,
    Promise,
    HTMLElement: TestElement,
    document: refreshDoc,
    performance: { now: () => 100 },
    setTimeout,
    clearTimeout,
    MetabrowserShell: {
      rereadFiles: async () => {
        refreshEvents.push("rereadFiles");
      },
      sourceFreshness: async () => null,
    },
    MetabrowserNetworkStatus: {
      checkNow: async () => {
        refreshEvents.push("network.checkNow");
      },
      monitor: {
        snapshot: () => ({
          level: "offline",
          manualOffline: false,
          connectivity: { state: "offline" },
        }),
        notifyRefresh: (active) => {
          refreshEvents.push(`notifyRefresh:${active}`);
        },
      },
    },
  });
  refreshCtx.window = refreshCtx;
  vm.runInContext(refreshPlanSource, refreshCtx, { filename: refreshPlanFile });
  refreshBtn.click();
  await settle();

  // 2. Verify live event-log minibrowser (builtin_plugins/event_log/event-log-views.js)
  //    fetches live routes with filter/limit and switches views & filters cleanly.
  const eventDoc = createTestDocument();
  const prevDoc = globalThis.document;
  globalThis.document = eventDoc;
  const liveRequests = [];
  const liveViewChanges = [];
  const liveFilterChanges = [];
  try {
    const views = await import(pathToFileURL(eventLogViewsFile).href);
    const host = eventDoc.createElement("div");
    const boundHandlers = new Map();
    const sdk = {
      formatInteger: (n) => String(n),
      icons: { toggle: "<svg></svg>" },
      createLoadingProgress: (_mode, label) => {
        const el = eventDoc.createElement("div");
        el.textContent = label;
        return el;
      },
      filterControls: {
        keepFocus: () => () => {},
        groupHtml: (spec) => `<group key="${spec.key}" value="${spec.value}">`,
        bind: (root, handlers) => {
          boundHandlers.set(root, handlers);
          return () => {
            boundHandlers.delete(root);
          };
        },
      },
      navigation: {
        open: async () => {},
      },
    };
    const handle = views.createLiveMinibrowser(
      host,
      {
        view: "errors",
        filter: "network",
        limit: 40,
        readLiveView: async (route, params) => {
          liveRequests.push({ route, params });
          if (route === "errors") {
            return {
              log: {
                records: 3,
                spans: 2,
                unfinished: 0,
                extent_ms: 500,
                kinds: ["probe"],
                outcomes: ["failed"],
                edges_ms: [10, 100],
              },
              failures: 1,
              causes: [
                {
                  cause: "dns_failed",
                  count: 1,
                  message: "Host lookup failed.",
                  addresses: ["api.github.com"],
                  names: { "probe api.github.com": 1 },
                  first: "2026-12-25T10:00:00Z",
                  last: "2026-12-25T10:00:01Z",
                  examples: [
                    {
                      key: "1:2",
                      kind: "probe",
                      name: "probe api.github.com",
                      outcome: "failed",
                      dur_ms: 12,
                    },
                  ],
                },
              ],
              unfinished: { total: 0, rows: [] },
              page_reports: { count: 0, examples: [] },
              not_failures: {},
            };
          }
          if (route === "timeline") {
            return {
              log: {
                records: 3,
                spans: 2,
                unfinished: 0,
                extent_ms: 500,
                kinds: ["probe"],
                outcomes: ["failed"],
                edges_ms: [10, 100],
              },
              rows: [],
              total: 0,
              offset: 0,
              limit: 40,
              has_more: false,
              max_limit: 200,
            };
          }
          return {
            log: {
              records: 3,
              spans: 2,
              unfinished: 0,
              extent_ms: 500,
              kinds: ["probe"],
              outcomes: ["failed"],
              edges_ms: [10, 100],
            },
            items: [],
            timed: 0,
            histogram: [0, 0],
            edges_ms: [10, 100],
            kinds: [],
          };
        },
        onViewChange: (v) => liveViewChanges.push(v),
        onFilterChange: (f) => liveFilterChanges.push(f),
      },
      sdk,
    );
    await settle();
    handle.setView("slowest");
    await settle();
    const liveBar = host.querySelector(".event-log-live-bar");
    boundHandlers.get(liveBar).onChange("event-log-live-filter", "all", "one");
    await settle();
    handle.setView("timeline");
    await settle();
    handle.dispose();
  } finally {
    globalThis.document = prevDoc;
  }

  return {
    step: "refresh-plan probes connectivity while offline and event-log live minibrowser queries live routes",
    refreshEvents,
    liveRequests,
    liveViewChanges,
    liveFilterChanges,
  };
}

async function main() {
  const ctx = loadHealthStatus();
  const api = ctx.MetabrowserHealthStatus;
  const steps = [
    stepDescribeHealth(api),
    stepScaleActivityBars(api),
    stepTooltipHtml(api),
    await stepHealthMonitor(ctx),
    await stepMountedControl(),
    await stepRefreshOfflineAndLiveMinibrowser(),
  ];
  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exit(1);
});
