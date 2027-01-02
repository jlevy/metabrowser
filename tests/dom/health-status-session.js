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
const { refHelpers } = require("./sdk-ref-fixture.js");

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
  cloneNode() {
    return new TestText(this.data);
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
      getPropertyValue(name) {
        return this[name] ?? "";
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
  cloneNode(deep = false) {
    const copy = new TestElement(this.localName, this.ownerDocument);
    copy.id = this.id;
    copy.type = this.type;
    copy.hidden = this.hidden;
    copy.disabled = this.disabled;
    copy.classes = new Set(this.classes);
    copy.attributes = new Map(this.attributes);
    copy.dataset = { ...this.dataset };
    copy._innerHTML = this._innerHTML;
    if (deep) {
      for (const child of this.childNodes) {
        copy.append(child.cloneNode(true));
      }
    }
    return copy;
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
    if (selector.includes(" ")) {
      const parts = selector.split(/\s*>\s*|\s+/).filter(Boolean);
      const direct = selector.includes(">");
      if (!this.matchesSelector(parts[parts.length - 1])) {
        return false;
      }
      let cursor = this.parentNode;
      for (let i = parts.length - 2; i >= 0; i -= 1) {
        if (direct) {
          if (cursor?.nodeType !== 1 || !cursor.matchesSelector(parts[i])) {
            return false;
          }
          cursor = cursor.parentNode;
        } else {
          while (cursor && (cursor.nodeType !== 1 || !cursor.matchesSelector(parts[i]))) {
            cursor = cursor.parentNode;
          }
          if (!cursor) {
            return false;
          }
          cursor = cursor.parentNode;
        }
      }
      return true;
    }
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
    [
      "folder degraded local tool (depends_on_remote: false)",
      { mode: "folder", localToolDegraded: true },
      {
        serverHealth: {
          mode: "folder",
          level: "online",
          subsystems: [
            {
              id: "tool:fdu",
              level: "degraded",
              summary: "fdu failed (2 consecutive failures).",
              detail: "exit code 1",
              consecutive_failures: 2,
              depends_on_remote: false,
            },
          ],
        },
        sseState: "ok",
        navigatorOnline: true,
      },
    ],
    [
      "checkout degraded local tool only (depends_on_remote: false)",
      { mode: "checkout", localToolDegraded: true },
      {
        serverHealth: {
          mode: "checkout",
          level: "online",
          connectivity: { state: "online" },
          subsystems: [
            {
              id: "tool:fdu",
              level: "degraded",
              summary: "fdu failed (2 consecutive failures).",
              consecutive_failures: 2,
              depends_on_remote: false,
            },
          ],
        },
        sseState: "ok",
        navigatorOnline: true,
      },
    ],
    [
      "folder degraded local tool without summary falls back to local copy",
      { mode: "folder", localToolFallback: true },
      {
        serverHealth: {
          mode: "folder",
          level: "online",
          subsystems: [{ id: "tool:rg", level: "degraded", depends_on_remote: false }],
        },
        sseState: "ok",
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
    [0, 0, 0, 0, 0, 0],
    [0, 0, 0, 3, 2048, 0],
    [0, 2, 0, 1, 16384, 512],
    [2, 1, 0, 1, 65536, 4096],
    [1, 0, 2, 0, 0, 0],
    [50, 0, 0, 0, 4_000_000, 0],
  ];
  const headerBars = api.scaleActivityBars(sample, 8);
  const wideBars = api.scaleActivityBars(sample, 24);
  assert.equal(headerBars.length, 8);
  assert.equal(wideBars.length, 24);
  assert.equal(headerBars[0].height, 0);
  assert.equal(headerBars[0].kind, "idle");
  const headerTickCfg = {
    maxDiscreteTicks: api.ACTIVITY_METER_CONFIG.headerMaxDiscreteTicks,
    trackHeightPx: api.ACTIVITY_METER_CONFIG.headerTrackHeightPx,
    brickHeightPx: api.ACTIVITY_METER_CONFIG.headerBrickHeightPx,
    gapPx: api.ACTIVITY_METER_CONFIG.headerTickGapPx,
  };
  const popoverTickCfg = {
    maxDiscreteTicks: api.ACTIVITY_METER_CONFIG.popoverMaxDiscreteTicks,
    trackHeightPx: api.ACTIVITY_METER_CONFIG.popoverTrackHeightPx,
    brickHeightPx: api.ACTIVITY_METER_CONFIG.brickHeightPx,
    gapPx: api.ACTIVITY_METER_CONFIG.tickGapPx,
  };
  const tickSamples = api.scaleActivityBars(
    [
      [0, 0, 0, 0, 0, 0],
      [1, 0, 0, 0, 512, 0],
      [2, 0, 0, 1, 4096, 512],
      [3, 0, 0, 2, 0, 0],
      [3, 0, 0, 2, 4_000_000, 0],
      [4, 3, 2, 3, 16384, 2048],
      [15, 5, 0, 5, 65536, 4096],
      [1, 1, 1, 27, 8192, 0],
      [0, 0, 0, 0, 4096, 0],
    ],
    9,
  );
  const tickLabels = [
    "idle",
    "1-req",
    "3-req-mixed",
    "5-req-low-bytes",
    "5-req-high-bytes",
    "12-req-all-cats",
    "25-req-burst",
    "30-req-skewed-all-cats",
    "bytes-only",
  ];
  const tickPlans = Object.fromEntries(
    tickLabels.map((label, idx) => [
      label,
      {
        header: api.planActivityBarTicks(tickSamples[idx], headerTickCfg),
        popover: api.planActivityBarTicks(tickSamples[idx], popoverTickCfg),
      },
    ]),
  );
  // Chronological arrival stacking in the live bar (bottom -> top) with exact count
  // preservation across arrival steps and saturation compression, plus monotonic
  // high-water-mark popover capacity stepping.
  const arrivalSeq = [];
  let liveOrder = [];
  for (const bucket of [
    [1, 0, 0, 0, 0, 0], // +1 api
    [1, 0, 0, 2, 0, 0], // +2 local on top
    [1, 1, 0, 2, 0, 0], // +1 git_sync on top
    [2, 1, 0, 2, 0, 0], // +1 api on top
    [2, 1, 1, 2, 0, 0], // +1 error on top
    [8, 4, 2, 6, 0, 0], // saturated burst -> 12 bricks preserving earliest arrivals
    [0, 0, 0, 0, 0, 0], // idle reset
  ]) {
    const bar = api.scaleActivityBars([bucket], 1)[0];
    const plan = api.planActivityBarTicks(bar, popoverTickCfg);
    liveOrder = api.reconcileLiveBrickOrder(liveOrder, plan);
    arrivalSeq.push([...liveOrder]);
  }
  const capacitySteps = [];
  let capNow = api.ACTIVITY_METER_CONFIG.popoverMaxDiscreteTicks;
  for (const peak of [4, 12, 13, 8, 17, 22, 5, 60]) {
    capNow = api.computePopoverStackCapacity(capNow, peak);
    capacitySteps.push({ peak, cap: capNow });
  }
  // C1: Filtering a pure-remote bucket carrying bytes to ["local"] must stay idle (never
  // synthesize a phantom local brick), while a genuine byte-only bucket stays local.
  const remoteOnlyWithBytes = api.scaleActivityBars([[5, 0, 0, 0, 10240, 256]], 1)[0];
  const byteOnlyLocal = api.scaleActivityBars([[0, 0, 0, 0, 4096, 0]], 1)[0];
  const filterRegression = {
    remoteFilteredToLocal: api.filterActivityBar(remoteOnlyWithBytes, ["local"]).kind,
    byteOnlyFilteredToLocal: api.filterActivityBar(byteOnlyLocal, ["local"]).kind,
    byteOnlyFilteredToRemote: api.filterActivityBar(byteOnlyLocal, ["api", "git_sync"]).kind,
  };

  // 7-tuple tool_ok scaling, bottom-to-top stacking (git_sync -> api -> tool -> error -> local),
  // tie-break priority (error -> api -> gitSync -> tool -> local), category filtering, and
  // per-tool 4m summary formatting (while 6-tuple fixtures above degrade with toolOk = 0).
  const toolOnlyBar = api.scaleActivityBars([[0, 0, 0, 0, 8192, 0, 3]], 1)[0];
  const mixedSevenBar = api.scaleActivityBars([[1, 1, 1, 1, 4096, 512, 2]], 1)[0];
  const tieBreakSevenBar = api.scaleActivityBars([[1, 1, 1, 1, 0, 0, 1]], 1)[0];
  const mixedSevenPlan = api.planActivityBarTicks(mixedSevenBar, popoverTickCfg);
  const tieBreakPlan = api.planActivityBarTicks(tieBreakSevenBar, {
    maxDiscreteTicks: 4,
    trackHeightPx: 18,
    brickHeightPx: 3,
    gapPx: 2,
  });
  const toolTelemetry = {
    legacySixTupleToolOk: headerBars.at(-3).toolOk,
    toolOnlyKind: toolOnlyBar.kind,
    toolOnlyCount: toolOnlyBar.toolOk,
    toolOnlyTip: api.formatActivityBarTooltip(toolOnlyBar, { isLive: true }),
    toolFilteredHeader: api.filterActivityBar(toolOnlyBar, ["api", "git_sync", "tool"]).kind,
    toolFilteredRemoteOnly: api.filterActivityBar(toolOnlyBar, ["api", "git_sync"]).kind,
    mixedStackOrder: api.reconcileLiveBrickOrder([], mixedSevenPlan),
    saturatedTieBreakCap4: {
      error: tieBreakPlan.error,
      api: tieBreakPlan.api,
      gitSync: tieBreakPlan.gitSync,
      tool: tieBreakPlan.tool,
      local: tieBreakPlan.local,
    },
    summaryWithBreakdown: api.formatActivitySummary([[0, 0, 0, 12, 4096, 0, 3]], {
      tools: { fdu: { ok: 3, errors: 0, bytes_in: 4096 } },
    }).text,
    summaryWithoutBreakdown: api.formatActivitySummary([[0, 0, 0, 0, 0, 0, 3]]).text,
    offlineToolSummary: api.formatActivitySummary([[0, 0, 0, 0, 4096, 0, 2]], {
      offline: true,
      categories: ["api", "git_sync", "tool"],
      tools: { fdu: { ok: 2, errors: 0, bytes_in: 4096 } },
    }).text,
  };
  return {
    step: "scaleActivityBars pads to barCount and computes stacked shares and byte breakdown",
    filterRegression,
    toolTelemetry,
    barSliceMode: api.ACTIVITY_METER_CONFIG.barSliceMode,
    resolvedSliceModes: {
      defaultMode: api.resolveActivityBarSliceMode(null),
      bytesMode: api.resolveActivityBarSliceMode({ barSliceMode: "bytes" }),
      latencyMode: api.resolveActivityBarSliceMode({ bar_slice_mode: "latency" }),
      invalidFallback: api.resolveActivityBarSliceMode({ barSliceMode: "unknown" }),
    },
    headerCount: headerBars.length,
    wideCount: wideBars.length,
    trailingSix: headerBars.slice(-6).map((bar) => ({
      kind: bar.kind,
      height: bar.height,
      bytesIn: bar.bytesIn,
      bytesOut: bar.bytesOut,
      shares: { ...bar.shares },
    })),
    tickPlans,
    liveArrivalSequence: arrivalSeq,
    popoverCapacitySteps: capacitySteps,
    onlineSummary: api.formatActivitySummary(sample, { offline: false }),
    offlineSummary: api.formatActivitySummary([[0, 0, 0, 4, 0, 12288]], { offline: true }),
    liveTip: api.formatActivityBarTooltip(headerBars.at(-3), { isLive: true }),
    historyTip: api.formatActivityBarTooltip(headerBars.at(-4), { isLive: false, ageSeconds: 6 }),
  };
}

function stepActivityConveyor(api) {
  let clockMs = 10_000;
  let reducedMotion = false;
  let hidden = false;
  const rafQueue = [];
  let nextRafId = 1;
  const frames = [];

  const conveyor = api.createActivityConveyor({
    now: () => clockMs,
    requestAnimationFrame: (cb) => {
      const id = nextRafId++;
      rafQueue.push({ id, cb, cancelled: false });
      return id;
    },
    cancelAnimationFrame: (id) => {
      const entry = rafQueue.find((item) => item.id === id);
      if (entry) {
        entry.cancelled = true;
      }
    },
    prefersReducedMotion: () => reducedMotion,
    isHidden: () => hidden,
    maxSlots: 32,
    onFrame: (frame) => {
      frames.push({ slot: frame.currentSlot, phase: Number(frame.phase.toFixed(3)) });
    },
  });

  // Ingest server clock slot=100, offset=250ms with 2 active buckets (slot 99 local, slot 100 API).
  const f0 = conveyor.ingest({
    buckets: [
      [0, 0, 0, 2, 0, 1024],
      [1, 0, 0, 1, 4096, 512],
    ],
    bucketS: 1,
    headSlot: 100,
    slotOffsetMs: 250,
    receivedAtMs: clockMs,
  });
  const win0 = f0.window(12);
  const runningAfterIngest = conveyor.isRunning();

  // Advance 500 ms -> still slot 100, phase advances smoothly 0.25 -> 0.75.
  clockMs += 500;
  const fMid = conveyor.step(clockMs);

  // Advance another 250 ms -> exact boundary into slot 101!
  // Finished live bar (slot 100, "api") moves cleanly into history[10] while phase wraps -> 0.
  clockMs += 250;
  const fWrap = conveyor.step(clockMs);
  const winWrap = fWrap.window(12);

  // Reduced motion disables horizontal glide (phase === 0) and pauses rAF.
  reducedMotion = true;
  clockMs += 400;
  const fReduced = conveyor.step(clockMs);
  const runningWhileReduced = conveyor.isRunning();

  // Restore motion, then hide document -> pauses rAF.
  reducedMotion = false;
  conveyor.setHidden(true);
  hidden = true;
  const runningWhileHidden = conveyor.isRunning();

  // Show document and advance 15 s past all active bars -> all 12 header bars idle -> rAF pauses (0% CPU).
  hidden = false;
  conveyor.setHidden(false);
  clockMs += 15_000;
  const fIdle = conveyor.step(clockMs);
  const runningWhenIdle = conveyor.isRunning();

  // Verify bounded Map<slot, ScaledActivityBar> caps at maxSlots (32).
  for (let slot = 120; slot < 170; slot += 1) {
    conveyor.ingest({
      buckets: [[0, 0, 0, 1, 0, 64]],
      bucketS: 1,
      headSlot: slot,
      slotOffsetMs: 0,
      receivedAtMs: clockMs + (slot - 120) * 1000,
    });
  }
  const boundedSlotCount = conveyor.slotCount();
  conveyor.dispose();

  return {
    step: "createActivityConveyor phase-locks to server slots, hands off live bar seamlessly, respects reduced motion, and pauses rAF when idle or hidden",
    initial: {
      slot: f0.currentSlot,
      phase: Number(f0.phase.toFixed(3)),
      liveKind: win0.live.kind,
      lastHistoryKind: win0.history.at(-1).kind,
      running: runningAfterIngest,
    },
    midBucket: {
      slot: fMid.currentSlot,
      phase: Number(fMid.phase.toFixed(3)),
    },
    afterWrap: {
      slot: fWrap.currentSlot,
      phase: Number(fWrap.phase.toFixed(3)),
      liveKind: winWrap.live.kind,
      lastHistoryKind: winWrap.history.at(-1).kind,
      secondLastHistoryKind: winWrap.history.at(-2).kind,
    },
    reducedMotion: {
      phase: Number(fReduced.phase.toFixed(3)),
      running: runningWhileReduced,
    },
    runningWhileHidden,
    afterIdle: {
      active: fIdle.active,
      phase: Number(fIdle.phase.toFixed(3)),
      running: runningWhenIdle,
    },
    boundedSlotCount,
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
  let nowClock = 5000;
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
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[0, 0, 0, 0, 0, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-1"', "x-activity-slot": "100", "x-activity-slot-offset-ms": "120" },
    ),
    makeFakeResponse(304, null, {
      etag: '"h-1"',
      "x-activity-slot": "110",
      "x-activity-slot-offset-ms": "340",
    }),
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
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[1, 0, 0, 2, 4096, 512]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-2"', "x-activity-slot": "111", "x-activity-slot-offset-ms": "50" },
    ),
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
          in_flight: { api: 1, git_sync: 0, local: 0, names: ["fetch"] },
          buckets: [[2, 0, 0, 0, 8192, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-3"', "x-activity-slot": "112", "x-activity-slot-offset-ms": "250" },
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
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[0, 0, 0, 1, 0, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-4"' },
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
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[0, 0, 0, 1, 0, 0]],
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
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 3 },
        subsystems: [],
        activity: {
          bucket_s: 1,
          window_s: 30,
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[1, 0, 0, 0, 1024, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-5"' },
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
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: [[1, 0, 0, 0, 1024, 0]],
        },
        event_log: { state: "ready", summary: "Recording activity events." },
      },
      { etag: '"h-6"' },
    ),
  ];

  const monitor = api.createHealthMonitor({
    now: () => nowClock,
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
    activitySlot: monitor.snapshot().activityClock?.headSlot ?? null,
  };

  // Release degraded pre-mount provider -> returns to online.
  providerEntry.release();
  const afterProviderRelease = monitor.snapshot().level;

  // Trigger scheduled idle poll -> sends If-None-Match and receives 304 with updated clock headers.
  nowClock += 10_000;
  const idleTimer = activeTimers().at(-1);
  idleTimer.cancelled = true;
  idleTimer.fn();
  await settle();
  const after304 = {
    level: monitor.snapshot().level,
    delayMs: activeTimers().at(-1)?.delay ?? null,
    activitySlot: monitor.snapshot().activityClock?.headSlot ?? null,
    slotOffsetMs: monitor.snapshot().activityClock?.slotOffsetMs ?? null,
  };

  // Trigger next poll with non-idle header buckets while popover is closed -> 500 ms glide cadence.
  nowClock += 1000;
  const glideTimer = activeTimers().at(-1);
  glideTimer.cancelled = true;
  glideTimer.fn();
  await settle();
  const afterGlide = {
    delayMs: activeTimers().at(-1)?.delay ?? null,
  };

  // Open popover -> polls immediately, receives API in_flight=1, schedules 250ms live tick.
  monitor.setPopoverOpen(true);
  await settle();
  const afterOpen = {
    delayMs: activeTimers().at(-1)?.delay ?? null,
    inFlightApi: monitor.snapshot().inFlight.api,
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

  // Verify local-folder in_flight.tool triggers livePollMs (250ms) and 7-tuple tool_ok
  // bucket triggers glidePollMs (500ms) while checkNow() on an online local folder polls
  // /api/health directly without posting /api/source/connectivity.
  const toolFolderTimers = [];
  let toolFolderTimerId = 1;
  const toolFolderRequests = [];
  const toolFolderResponses = [
    makeFakeResponse(200, {
      level: "online",
      mode: "folder",
      connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
      subsystems: [],
      activity: {
        bucket_s: 10,
        rate_window_s: 10,
        window_s: 240,
        in_flight: { api: 0, git_sync: 0, tool: 0, local: 0, by_tool: {}, names: [] },
        tools: {},
        buckets: [[0, 0, 0, 0, 0, 0, 0]],
      },
      event_log: { state: "ready", summary: "Recording." },
    }),
    makeFakeResponse(200, {
      level: "online",
      mode: "folder",
      connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
      subsystems: [],
      activity: {
        bucket_s: 10,
        rate_window_s: 10,
        window_s: 240,
        in_flight: { api: 0, git_sync: 0, tool: 1, local: 0, by_tool: { fdu: 1 }, names: ["fdu"] },
        tools: {},
        buckets: [[0, 0, 0, 0, 0, 0, 0]],
      },
      event_log: { state: "ready", summary: "Recording." },
    }),
    makeFakeResponse(200, {
      level: "online",
      mode: "folder",
      connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
      subsystems: [],
      activity: {
        bucket_s: 10,
        rate_window_s: 10,
        window_s: 240,
        in_flight: { api: 0, git_sync: 0, tool: 0, local: 0, by_tool: {}, names: [] },
        tools: { fdu: { ok: 1, errors: 0, bytes_in: 4096 } },
        buckets: [[0, 0, 0, 0, 4096, 0, 1]],
      },
      event_log: { state: "ready", summary: "Recording." },
    }),
  ];
  const toolFolderMonitor = api.createHealthMonitor({
    fetch: async (url, init = {}) => {
      toolFolderRequests.push({ method: init.method ?? "GET", url });
      return toolFolderResponses.shift() ?? makeFakeResponse(304, null);
    },
    setTimeout: (fn, delay) => {
      const id = toolFolderTimerId++;
      toolFolderTimers.push({ id, fn, delay, cancelled: false });
      return id;
    },
    clearTimeout: (id) => {
      const entry = toolFolderTimers.find((item) => item.id === id);
      if (entry) {
        entry.cancelled = true;
      }
    },
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: () => () => {},
  });
  const activeToolTimers = () => toolFolderTimers.filter((item) => !item.cancelled);
  toolFolderMonitor.start();
  await settle();
  const folderIdleDelayMs = activeToolTimers().at(-1)?.delay ?? null;
  await toolFolderMonitor.checkNow();
  const folderToolInFlightDelayMs = activeToolTimers().at(-1)?.delay ?? null;
  const folderToolInFlightSnap = {
    tool: toolFolderMonitor.snapshot().inFlight.tool,
    byTool: { ...toolFolderMonitor.snapshot().inFlight.byTool },
  };
  await toolFolderMonitor.pollNow();
  const folderToolGlideDelayMs = activeToolTimers().at(-1)?.delay ?? null;
  toolFolderMonitor.dispose();

  return {
    step: "createHealthMonitor polls with ETag 304, parses activity clock headers, switches 10s/500ms/250ms cadence, pauses when hidden, and tracks Plane A/B actions",
    afterInitial,
    afterProviderRelease,
    after304,
    afterGlide,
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
    toolFolderCadence: {
      folderIdleDelayMs,
      folderToolInFlightDelayMs,
      folderToolInFlightSnap,
      folderToolGlideDelayMs,
      requests: toolFolderRequests,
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
  const cloudIcon = doc.createElement("span");
  cloudIcon.className = "nav-network-icon";
  const cloudSvg = doc.createElement("svg");
  const cloudBody = doc.createElement("path");
  cloudBody.className = "nav-network-cloud-body";
  const cloudSlash = doc.createElement("path");
  cloudSlash.className = "nav-network-cloud-slash";
  cloudSvg.append(cloudBody, cloudSlash);
  cloudIcon.append(cloudSvg);
  button.append(meter, cloudIcon);
  doc.body.append(button);

  const tooltipEvents = [];
  const menuEvents = [];
  const minibrowserEvents = [];
  let pluginLoads = 0;

  const sdkHelpers = refHelpers(doc);
  const drawnFilterSpecs = new Map();
  let offlineFilterHandlers = null;
  let legendFilterHandlers = null;
  const mockWindow = {
    innerWidth: 1024,
    innerHeight: 768,
    devicePixelRatio: 2,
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
      latencyClass: sdkHelpers.latencyClass,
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
          drawnFilterSpecs.set(spec.key, spec);
          return `<button class="chip chip-toggle" data-chip-key="${spec.key}" data-pressed="${spec.pressed}">${spec.label}</button>`;
        },
        groupHtml(spec) {
          drawnFilterSpecs.set(spec.key, spec);
          return `<span class="chip-group" data-chip-group="${spec.key}">${spec.options.map((o) => o.label).join(",")}</span>`;
        },
        bind(_root, handlers) {
          if (handlers.onToggle) {
            offlineFilterHandlers = handlers;
          }
          if (handlers.onChange) {
            legendFilterHandlers = handlers;
          }
          return () => {
            if (offlineFilterHandlers === handlers) {
              offlineFilterHandlers = null;
            }
            if (legendFilterHandlers === handlers) {
              legendFilterHandlers = null;
            }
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

  let manualOfflineState = false;
  let healthTick = 0;
  let liveNowMs = 10_000;
  /** @type {Array<{ id: number, cb: () => void, ms: number }>} */
  const liveTimers = [];
  let nextLiveTimerId = 1;

  const monitor = ctx.MetabrowserHealthStatus.createHealthMonitor({
    fetch: async (_url, init = {}) => {
      if (init.method === "POST") {
        const body = init.body ? JSON.parse(init.body) : {};
        if (typeof body.manual_offline === "boolean") {
          manualOfflineState = body.manual_offline;
        }
        return makeFakeResponse(200, { ok: true });
      }
      if (manualOfflineState) {
        return makeFakeResponse(
          200,
          {
            level: "manual_offline",
            mode: "mirror",
            connectivity: { state: "offline", manual_offline: true, recovery_epoch: 2 },
            subsystems: [],
            activity: {
              bucket_s: 10,
              rate_window_s: 10,
              window_s: 240,
              in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
              buckets: [[0, 0, 0, 2 + healthTick, 0, 4096]],
            },
            event_log: {
              state: "recording",
              summary: "Recording server activity.",
              directory: "~/.local/state/metabrowser/events",
            },
          },
          { "x-activity-slot": String(201 + healthTick), "x-activity-slot-offset-ms": "100" },
        );
      }
      return makeFakeResponse(
        200,
        {
          level: "degraded",
          mode: "mirror",
          connectivity: { state: "degraded", manual_offline: false, recovery_epoch: 1 },
          subsystems: [{ id: "mirror", level: "degraded", summary: "Origin fetch timed out." }],
          activity: {
            bucket_s: 10,
            rate_window_s: 10,
            window_s: 240,
            in_flight: { api: 1, git_sync: 1, local: 2, names: ["gh api", "git fetch"] },
            buckets: [
              [0, 0, 0, 1, 512, 0],
              [1 + healthTick, 1, 2, 1, 4096, 1024],
            ],
          },
          event_log: {
            state: "recording",
            summary: "Recording server activity.",
            directory: "~/.local/state/metabrowser/events",
          },
        },
        { "x-activity-slot": String(200 + healthTick), "x-activity-slot-offset-ms": "100" },
      );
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
    now: () => liveNowMs,
    setTimeout: (cb, ms) => {
      const id = nextLiveTimerId++;
      liveTimers.push({ id, cb, ms });
      return id;
    },
    clearTimeout: (id) => {
      const idx = liveTimers.findIndex((t) => t.id === id);
      if (idx >= 0) {
        liveTimers.splice(idx, 1);
      }
    },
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
            compact: options?.compact === true,
            categories: options?.categories ? [...options.categories] : null,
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
    manualOfflineAttr: button.dataset.manualOffline,
    ariaLabel: button.getAttribute("aria-label"),
    pluginLoadsBeforeOpen: pluginLoads,
    hasStateDot: button.querySelector(".nav-network-state-dot") !== null,
    meterBeforeIcon:
      button.children.indexOf(button.querySelector(".nav-network-meter")) <
      button.children.indexOf(button.querySelector(".nav-network-icon")),
    headerHistoryCount: button.querySelectorAll(".nav-network-tape .nav-network-bar").length,
    headerLiveCount: button.querySelectorAll(".nav-network-bar-live").length,
    headerDividerCount: button.querySelectorAll(".nav-network-meter-divider").length,
    headerConveyorActiveOnLocalOnly: controller.conveyor.sample().active,
    headerConveyorPhaseOnLocalOnly: controller.conveyor.sample().phase,
    headerTrailingBarKinds: button
      .querySelectorAll(".nav-network-tape .nav-network-bar")
      .slice(-2)
      .map((b) => b.dataset.kind),
    headerTrailingBarTicks: button
      .querySelectorAll(".nav-network-tape .nav-network-bar")
      .slice(-2)
      .map((b) => ({
        mode: b.dataset.ticks,
        count: b.querySelectorAll(".nav-network-tick").length,
      })),
  };

  // Closed header conveyor MUST animate when a completed 7-tuple bucket carries `tool_ok > 0`
  // (e.g. a local `fdu` scan) without waking for local loopback requests.
  controller.conveyor.ingest({
    buckets: [
      [0, 0, 0, 0, 4096, 0, 2],
      [1, 1, 2, 1, 4096, 1024],
    ],
    bucketS: 10,
    headSlot: 200,
    slotOffsetMs: 100,
  });
  const headerClosedToolCheck = {
    conveyorActiveOnTool: controller.conveyor.sample().active,
    trailingBarKind:
      button.querySelectorAll(".nav-network-tape .nav-network-bar").at(-1)?.dataset.kind ?? null,
    trailingToolTicks:
      button
        .querySelectorAll(".nav-network-tape .nav-network-bar")
        .at(-1)
        ?.querySelectorAll(".nav-network-seg-tool .nav-network-tick").length ?? 0,
  };
  // Re-poll original fixture so subsequent popover assertions see the exact online degraded state.
  await monitor.pollNow();
  await settle();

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

  // Capture online popover header grouping + legend + wide bar tip before toggling offline.
  const statusGroup = panel.querySelector(".network-status-status-group");
  const headerEl = panel.querySelector(".network-status-header");
  const headerTopChildren = panel
    .querySelector(".network-status-header-top")
    .children.map((el) => el.className);
  const statusGroupChildren = statusGroup ? statusGroup.children.map((el) => el.className) : [];
  const meterTrafficSpecOnline = drawnFilterSpecs.get("meter-traffic");
  const errorLegendEl = panel.querySelector('[data-legend="error"]');
  const legendOnline = {
    offlineAttr: panel.querySelector(".network-status-meter-legend")?.dataset.offline,
    legendKeys: [
      ...(meterTrafficSpecOnline?.options ?? []).map((o) => o.value),
      errorLegendEl?.dataset.legend,
    ],
    legendLabels: [
      ...(meterTrafficSpecOnline?.options ?? []).map((o) => o.label),
      errorLegendEl?.textContent,
    ],
    legendTips: [
      ...(meterTrafficSpecOnline?.options ?? []).map((o) => o.tip),
      errorLegendEl?.dataset.tipText,
    ],
    legendToggleStates: (meterTrafficSpecOnline?.options ?? []).map((o) => [
      o.value,
      String((meterTrafficSpecOnline?.value ?? []).includes(o.value)),
    ]),
    legendAboveMeter:
      headerEl.children.indexOf(panel.querySelector(".network-status-meter-legend")) <
      headerEl.children.indexOf(panel.querySelector(".network-status-meter-row")),
    inflightInHeaderTop:
      panel.querySelector(".network-status-header-top .network-status-inflight") !== null,
    inflightInLegend:
      panel.querySelector(".network-status-meter-legend .network-status-inflight") !== null,
    inflightInMeterRow:
      panel.querySelector(".network-status-meter-row .network-status-inflight") !== null,
    inflightText: panel.querySelector(".network-status-inflight")?.textContent,
    inflightTip: panel.querySelector(".network-status-inflight")?.dataset.tipText,
    summary: panel.querySelector(".network-status-legend-summary")?.textContent,
    bwOrder: panel.querySelector(".network-status-bandwidth")?.children.map((el) => el.className),
    bwDown: panel.querySelector(".network-status-bw-down")?.textContent,
    bwUp: panel.querySelector(".network-status-bw-up")?.textContent,
    bwTotals: panel
      .querySelector(".network-status-bw-totals")
      ?.children.map((el) => el.textContent)
      .join(" "),
    bwTip: panel.querySelector(".network-status-bandwidth")?.dataset.tipText,
    footer: {
      writerHidden: panel.querySelector(".network-status-writer-status")?.hidden === true,
      logPath: panel.querySelector(".network-status-log-path-text")?.textContent ?? "",
      hasFailuresJsonLink: panel.querySelector('a[href="/api/event-log/failures"]') !== null,
      hasCliPill: panel.querySelector(".network-status-cmd-pill") !== null,
      hasOpenFullBtn: panel.querySelector(".network-status-full-btn") !== null,
    },
    wideDividerCount: panel.querySelectorAll(
      ".network-status-meter-wide .nav-network-meter-divider",
    ).length,
    wideLiveTip: panel.querySelector(".network-status-meter-wide .nav-network-bar-live")?.dataset
      .tipText,
    wideLiveOrderMode: panel.querySelector(".network-status-meter-wide .nav-network-bar-live")
      ?.dataset.order,
    wideLiveTickMode: panel.querySelector(".network-status-meter-wide .nav-network-bar-live")
      ?.dataset.ticks,
    wideLiveOverflow: panel.querySelector(".network-status-meter-wide .nav-network-bar-live")
      ?.dataset.overflow,
    wideBarWidthVar: panel
      .querySelector(".network-status-meter-wide")
      ?.style.getPropertyValue("--meter-bar-width"),
    wideLiveTickCounts: {
      local: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-local",
      ).length,
      gitSync: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-git-sync",
      ).length,
      api: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-api",
      ).length,
      error: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-error",
      ).length,
    },
    wideLiveOrder: panel
      .querySelectorAll(".network-status-meter-wide .nav-network-bar-live .nav-network-tick")
      .map((el) => el.dataset.cat ?? null),
    badgeHasClonedCloud:
      panel.querySelector(".network-status-badge .nav-network-icon svg") !== null,
    badgeLabel: panel.querySelector(".network-status-badge-text")?.textContent,
    badgeSizers: panel
      .querySelectorAll(".network-status-badge-slot > .file-header-badge-sizer")
      .map((el) => el.textContent),
  };

  // Enabling Local in the unified top chooser immediately reveals Local bricks on the chart
  // and updates rolling summary counts + Event Log categories together.
  legendFilterHandlers?.onChange("meter-traffic", "local");
  await settle();
  const meterTrafficSpecLocalOn = drawnFilterSpecs.get("meter-traffic");
  const legendAfterEnableLocal = {
    localPressed: String((meterTrafficSpecLocalOn?.value ?? []).includes("local")),
    summary: panel.querySelector(".network-status-legend-summary")?.textContent,
    wideLiveTickCounts: {
      local: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-local",
      ).length,
      gitSync: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-git-sync",
      ).length,
      api: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-api",
      ).length,
      error: panel.querySelectorAll(
        ".network-status-meter-wide .nav-network-bar-live .nav-network-tick-error",
      ).length,
    },
    wideLiveOrder: panel
      .querySelectorAll(".network-status-meter-wide .nav-network-bar-live .nav-network-tick")
      .map((el) => el.dataset.cat ?? null),
  };
  legendFilterHandlers?.onChange("meter-traffic", "local");
  await settle();

  // Switch to GitHub API tab and verify summary rendered with latency color classes.
  const ghTab = panel.querySelectorAll(".tab-btn").find((b) => b.dataset.healthTab === "github");
  ghTab.click();
  await settle();
  const githubSummaryText = panel.querySelector(".network-status-github").textContent;
  const githubLatencyClasses = {
    statValues: panel
      .querySelectorAll(".network-status-github .network-status-gh-value")
      .map((el) => [...el.classes].find((c) => c.startsWith("latency-")) ?? null)
      .filter(Boolean),
    laneMedians: panel
      .querySelectorAll(".network-status-github tbody tr")
      .map(
        (tr) =>
          [...(tr.children.at(-1)?.classes ?? [])].find((c) => c.startsWith("latency-")) ?? null,
      ),
  };

  // Switch to Timeline tab.
  const timelineTab = panel
    .querySelectorAll(".tab-btn")
    .find((b) => b.dataset.healthTab === "timeline");
  timelineTab.click();
  await settle();

  // Toggle Work offline via filterControls handler and inspect offline visual shift.
  liveNowMs += 2000;
  const refreshesBeforeOffline = minibrowserEvents.filter((e) => e.action === "refresh").length;
  offlineFilterHandlers.onToggle("work-offline", true);
  await settle();
  const refreshesAfterOffline = minibrowserEvents.filter((e) => e.action === "refresh").length;

  // Live streaming while scrolled down must pause, then flush when scrolled back to top.
  const bodyEl = panel.querySelector(".network-status-body");
  bodyEl.scrollTop = 120;
  liveNowMs += 2000;
  healthTick += 1;
  await monitor.pollNow();
  await settle();
  const refreshesWhileScrolled = minibrowserEvents.filter((e) => e.action === "refresh").length;
  bodyEl.scrollTop = 0;
  bodyEl.dispatchEvent({ type: "scroll" });
  await settle();
  const refreshesAfterScrollTop = minibrowserEvents.filter((e) => e.action === "refresh").length;

  // Closing and reopening on the same tab triggers a silent refresh so stale events never stick.
  controller.close();
  controller.open("timeline");
  await settle();
  const refreshesAfterReopen = minibrowserEvents.filter((e) => e.action === "refresh").length;

  const meterTrafficSpecOffline = drawnFilterSpecs.get("meter-traffic");
  const apiOptOffline = (meterTrafficSpecOffline?.options ?? []).find((o) => o.value === "api");
  const gitSyncOptOffline = (meterTrafficSpecOffline?.options ?? []).find(
    (o) => o.value === "git_sync",
  );
  const toolOptOffline = (meterTrafficSpecOffline?.options ?? []).find((o) => o.value === "tool");
  const legendOffline = {
    headerMeterOffline: button.querySelector(".nav-network-meter")?.dataset.offline,
    buttonManualOffline: button.dataset.manualOffline,
    badgeManualOffline: panel.querySelector(".network-status-badge")?.dataset.manualOffline,
    badgeLabel: panel.querySelector(".network-status-badge-text")?.textContent,
    legendOfflineAttr: panel.querySelector(".network-status-meter-legend")?.dataset.offline,
    apiPaused: String(Boolean(apiOptOffline?.tip?.includes("paused while offline"))),
    gitSyncPaused: String(Boolean(gitSyncOptOffline?.tip?.includes("paused while offline"))),
    toolPaused: String(Boolean(toolOptOffline?.tip?.includes("paused while offline"))),
    apiTip: apiOptOffline?.tip,
    gitSyncTip: gitSyncOptOffline?.tip,
    toolTip: toolOptOffline?.tip,
    summary: panel.querySelector(".network-status-legend-summary")?.textContent,
    bwDown: panel.querySelector(".network-status-bw-down")?.textContent,
    bwUp: panel.querySelector(".network-status-bw-up")?.textContent,
    bwTotals: panel
      .querySelector(".network-status-bw-totals")
      ?.children.map((el) => el.textContent)
      .join(" "),
  };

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
    headerClosedToolCheck,
    tooltipEvents,
    menuEvents,
    pluginLoadsAfterOpen: pluginLoads,
    panelClassName: panel.className,
    panelPositioned: {
      top: panel.style.top,
      left: panel.style.left,
      width: panel.style.width,
      height: panel.style.height,
      maxHeight: panel.style.maxHeight,
    },
    tabLabels,
    headerGrouping: {
      headerTopChildren,
      statusGroupChildren,
    },
    legendOnline,
    legendAfterEnableLocal,
    legendOffline,
    githubHasTotals:
      githubSummaryText.includes("Requests12") &&
      githubSummaryText.includes("REST calls8") &&
      githubSummaryText.includes("Unchanged (304)33%"),
    githubLatencyClasses,
    minibrowserEvents,
    liveStreaming: {
      refreshedOnActivityChange: refreshesAfterOffline > refreshesBeforeOffline,
      pausedWhileScrolled: refreshesWhileScrolled === refreshesAfterOffline,
      flushedOnScrollTop: refreshesAfterScrollTop > refreshesWhileScrolled,
      refreshedOnReopen: refreshesAfterReopen > refreshesAfterScrollTop,
    },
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
  //    in BOTH compact popover mode (3 color-coded category chips, no raw Kind/Status bar,
  //    semantic traffic row badges, omitted "ok", fixed 4-column summary strip updated in
  //    place) AND full engineering mode (Status labels: Succeeded/Failed/Timed out/
  //    Cancelled/Abandoned/Never completed/In progress).
  const eventDoc = createTestDocument();
  const prevDoc = globalThis.document;
  globalThis.document = eventDoc;
  const liveRequests = [];
  const liveViewChanges = [];
  const liveCategoriesChanges = [];
  const liveFilterChanges = [];
  let timelineFetchCount = 0;
  let silentRefreshCheck = null;
  let compactPopoverCheck = null;
  let fullStatusChips = null;
  try {
    const views = await import(pathToFileURL(eventLogViewsFile).href);
    const host = eventDoc.createElement("div");
    const boundHandlers = new Map();
    const drawnFilterSpecs = new Map();
    const sdk = {
      formatInteger: (n) => String(n),
      latencyClass: refHelpers(eventDoc).latencyClass,
      icons: { toggle: "<svg></svg>" },
      createLoadingProgress: (_mode, label) => {
        const el = eventDoc.createElement("div");
        el.textContent = label;
        return el;
      },
      filterControls: {
        keepFocus: () => () => {},
        groupHtml: (spec) => {
          drawnFilterSpecs.set(spec.key, spec);
          return `<group key="${spec.key}" value="${spec.value}">`;
        },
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
    const makeTimelineAnswer = () => {
      timelineFetchCount += 1;
      const rows =
        timelineFetchCount === 1
          ? [
              {
                type: "span",
                key: "1:10",
                kind: "job",
                traffic: "api",
                name: "mirror_refresh.StoreSession._refresh_job",
                summary: "Sync repository mirror",
                start_ms: 100,
                dur_ms: null,
                elapsed_ms: 200,
                outcome: null,
                state: "unfinished",
                client: null,
                pid: 1,
                span: 10,
                parent: null,
                attrs: {},
                children: 0,
                below: 0,
                matched: true,
              },
              {
                type: "span",
                key: "1:9",
                kind: "subprocess",
                traffic: "api",
                provider: "github",
                name: "gh api",
                cli: "gh api graphql -f owner=octo -f name=demo -F p0=12 -F p1=13",
                summary: "Fetch 2 pull request summaries (VisiblePullCores)",
                params: {
                  endpoint: "graphql",
                  method: "POST",
                  hostname: "github.com",
                  operation: "VisiblePullCores",
                  variables: { owner: "octo", name: "demo", p0: "12", p1: "13" },
                },
                caller: {
                  job: "pull_cores._prepare",
                  job_label: "Prepare pull request summaries",
                  job_key: "octo/demo:cores",
                  request: "POST /api/plugin/github/pull-cores-prepare",
                },
                start_ms: 10,
                dur_ms: 45,
                elapsed_ms: 45,
                outcome: "ok",
                state: "ended",
                client: null,
                pid: 1,
                span: 9,
                parent: null,
                attrs: {
                  http_status: 200,
                  cost: 1,
                  args: [
                    "api",
                    "graphql",
                    "--hostname",
                    "github.com",
                    "--method",
                    "POST",
                    "--include",
                    "-f",
                    "query=query VisiblePullCores($owner:String!,$name:String!,$p0:Int!,$p1:Int!) { rateLimit { cost } }",
                    "-f",
                    "owner=octo",
                    "-f",
                    "name=demo",
                    "-F",
                    "p0=12",
                    "-F",
                    "p1=13",
                  ],
                },
                children: 0,
                below: 0,
                matched: true,
              },
            ]
          : [
              {
                type: "span",
                key: "1:11",
                kind: "subprocess",
                traffic: "git_sync",
                provider: "git",
                name: "git fetch",
                cli: "git fetch --prune origin",
                summary: "Fetch refs from origin",
                command: "git fetch --prune origin",
                params: { subcommand: "fetch", flags: ["--prune"], operands: ["origin"] },
                caller: {
                  job: "mirror_refresh.StoreSession._refresh_job",
                  job_label: "Sync repository mirror",
                },
                start_ms: 350,
                dur_ms: 80,
                elapsed_ms: 80,
                outcome: "ok",
                state: "ended",
                client: null,
                pid: 1,
                span: 11,
                parent: null,
                attrs: {},
                children: 0,
                below: 0,
                matched: true,
              },
              {
                type: "span",
                key: "1:10",
                kind: "job",
                traffic: "api",
                name: "mirror_refresh.StoreSession._refresh_job",
                summary: "Sync repository mirror",
                start_ms: 100,
                dur_ms: 310,
                elapsed_ms: 310,
                outcome: "ok",
                state: "ended",
                client: null,
                pid: 1,
                span: 10,
                parent: null,
                attrs: {},
                children: 0,
                below: 0,
                matched: true,
              },
              {
                type: "span",
                key: "1:9",
                kind: "subprocess",
                traffic: "api",
                provider: "github",
                name: "gh api",
                cli: "gh api graphql -f owner=octo -f name=demo -F p0=12 -F p1=13",
                summary: "Fetch 2 pull request summaries (VisiblePullCores)",
                params: {
                  endpoint: "graphql",
                  method: "POST",
                  hostname: "github.com",
                  operation: "VisiblePullCores",
                  variables: { owner: "octo", name: "demo", p0: "12", p1: "13" },
                },
                caller: {
                  job: "pull_cores._prepare",
                  job_label: "Prepare pull request summaries",
                  job_key: "octo/demo:cores",
                  request: "POST /api/plugin/github/pull-cores-prepare",
                },
                start_ms: 10,
                dur_ms: 45,
                elapsed_ms: 45,
                outcome: "ok",
                state: "ended",
                client: null,
                pid: 1,
                span: 9,
                parent: null,
                attrs: {
                  http_status: 200,
                  cost: 1,
                  args: [
                    "api",
                    "graphql",
                    "--hostname",
                    "github.com",
                    "--method",
                    "POST",
                    "--include",
                    "-f",
                    "query=query VisiblePullCores($owner:String!,$name:String!,$p0:Int!,$p1:Int!) { rateLimit { cost } }",
                    "-f",
                    "owner=octo",
                    "-f",
                    "name=demo",
                    "-F",
                    "p0=12",
                    "-F",
                    "p1=13",
                  ],
                },
                children: 0,
                below: 0,
                matched: true,
              },
            ];
      return {
        log: {
          records: 3 + timelineFetchCount,
          spans: rows.length,
          unfinished: timelineFetchCount === 1 ? 1 : 0,
          started: "2026-12-25T10:00:00.000Z",
          extent_ms: 500,
          kinds: ["probe", "job", "subprocess"],
          outcomes: [
            "ok",
            "failed",
            "timeout",
            "cancelled",
            "abandoned",
            "never_completed",
            "in_progress",
          ],
          traffic: ["api", "git_sync", "local", "link"],
          edges_ms: [10, 100],
        },
        rows,
        total: rows.length,
        offset: 0,
        limit: 40,
        has_more: false,
        max_limit: 200,
      };
    };

    // (a) Compact Cloud Status popover minibrowser (`compact: true`):
    const compactHost = eventDoc.createElement("div");
    const compactRequests = [];
    const compactHandle = views.createLiveMinibrowser(
      compactHost,
      {
        view: "timeline",
        compact: true,
        limit: 40,
        readLiveView: async (route, params) => {
          compactRequests.push({ route, params });
          return makeTimelineAnswer();
        },
      },
      sdk,
    );
    await settle();
    const compactTrafficSpec = drawnFilterSpecs.get("event-log-traffic");
    const compactBar = compactHost.querySelector(".event-log-live-bar");
    const summaryStats = compactHost.querySelectorAll(".event-log-stat").map((cell) => ({
      label: cell.querySelector(".event-log-stat-label")?.textContent,
      value: cell.querySelector(".event-log-stat-value")?.textContent,
      zero: cell.querySelector(".event-log-stat-value")?.dataset.zero ?? null,
      tip: cell.dataset.tipText ?? null,
    }));
    // A10: silentRefresh updates the 4-column compact summary strip in place so Covers DOM
    // identity (and any active pointer tooltip) is never dropped during live ticks.
    const coversCellBefore = compactHost.querySelectorAll(".event-log-stat")[3] ?? null;
    const compactRowsBefore = compactHost.querySelectorAll(".event-log-row").map((row) => ({
      key: row.getAttribute("data-key"),
      headline: row.querySelector(".event-log-name")?.textContent,
      headlineProse: row.querySelector(".event-log-name")?.dataset.prose === "true",
      subtitle: row.querySelector(".event-log-semantic")?.textContent,
      badge: row.querySelector(".event-log-kind")?.textContent,
      traffic: row.querySelector(".event-log-kind")?.dataset.traffic,
      latencyClass:
        [...(row.querySelector(".event-log-dur")?.classes ?? [])].find((c) =>
          c.startsWith("latency-"),
        ) ?? null,
      outcome: row.querySelector(".event-log-outcome")?.textContent,
      runningSpinner: row.querySelector(".event-log-outcome-spinner") !== null,
    }));
    // Expand the CLI row (`1:9`) and verify full untruncated parameters, query, command, and caller.
    compactHost.querySelector('[data-key="1:9"] .event-log-row-head')?.click();
    const expandedCliDetail = compactHost.querySelector('[data-key="1:9"] .event-log-detail');
    const cliDetailCheck = {
      summary: expandedCliDetail?.querySelector(".event-log-detail-summary")?.textContent ?? null,
      params: expandedCliDetail?.querySelector(".event-log-params")?.textContent ?? null,
      query: expandedCliDetail?.querySelector(".event-log-query-block")?.textContent ?? null,
      command: expandedCliDetail?.querySelector(".event-log-command-block")?.textContent ?? null,
      scrollableRegions: (expandedCliDetail?.querySelectorAll(".event-log-attrs") ?? []).map(
        (pre) => ({
          tabIndex: pre.tabIndex,
          role: pre.getAttribute("role"),
          label: pre.getAttribute("aria-label"),
        }),
      ),
      hasCallerJob: Boolean(expandedCliDetail?.textContent?.includes("pull_cores._prepare")),
      hasEllipsisValue: Boolean(expandedCliDetail?.textContent?.includes("…")),
    };
    // Close it again before continuing the toggle checks.
    compactHost.querySelector('[data-key="1:9"] .event-log-row-head')?.click();
    compactHandle.refresh();
    await settle();
    const coversCellAfter = compactHost.querySelectorAll(".event-log-stat")[3] ?? null;
    const summaryCoversNodeReused =
      coversCellBefore !== null && coversCellBefore === coversCellAfter;
    const summaryStatsAfterInPlaceRefresh = compactHost
      .querySelectorAll(".event-log-stat")
      .map((cell) => ({
        label: cell.querySelector(".event-log-stat-label")?.textContent,
        value: cell.querySelector(".event-log-stat-value")?.textContent,
        zero: cell.querySelector(".event-log-stat-value")?.dataset.zero ?? null,
        tip: cell.dataset.tipText ?? null,
      }));
    // Toggle Tools and Git Sync off -> isolates API (`traffic=api`).
    boundHandlers.get(compactBar).onChange("event-log-traffic", "tool", "many");
    await settle();
    boundHandlers.get(compactBar).onChange("event-log-traffic", "git_sync", "many");
    await settle();
    // Clicking the sole remaining active chip (API) keeps API selected (never 0 categories).
    boundHandlers.get(compactBar).onChange("event-log-traffic", "api", "many");
    await settle();
    // Toggle Git Sync, Tools, and Local on -> all 4 active (`filter=all`).
    boundHandlers.get(compactBar).onChange("event-log-traffic", "git_sync", "many");
    await settle();
    boundHandlers.get(compactBar).onChange("event-log-traffic", "tool", "many");
    await settle();
    boundHandlers.get(compactBar).onChange("event-log-traffic", "local", "many");
    await settle();
    const summaryStatsZeroUnfinished = compactHost
      .querySelectorAll(".event-log-stat")
      .map((cell) => ({
        label: cell.querySelector(".event-log-stat-label")?.textContent,
        value: cell.querySelector(".event-log-stat-value")?.textContent,
        zero: cell.querySelector(".event-log-stat-value")?.dataset.zero ?? null,
      }));
    compactPopoverCheck = {
      hasRawFilterBar: compactHost.querySelector(".event-log-filters") !== null,
      chipValues: compactTrafficSpec?.options?.map((o) => o.value) ?? [],
      chipLabels: compactTrafficSpec?.options?.map((o) => o.label) ?? [],
      summaryIsCompactGrid: compactHost.querySelector(".event-log-summary-compact") !== null,
      summaryCoversNodeReused,
      summaryStats,
      summaryStatsAfterInPlaceRefresh,
      summaryStatsZeroUnfinished,
      compactRowsBefore,
      cliDetailCheck,
      categoriesAfterFinalToggle: compactHandle.getCategories(),
      compactRequests,
    };
    compactHandle.dispose();
    timelineFetchCount = 0;

    // (b) Full-page live minibrowser (`compact: false`):
    const handle = views.createLiveMinibrowser(
      host,
      {
        view: "errors",
        filter: "network",
        limit: 40,
        compact: false,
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
                      caller: {
                        request: "GET /api/plugin/github/pulls",
                        request_query: "state=open",
                      },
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
            return makeTimelineAnswer();
          }
          return {
            log: {
              records: 3,
              spans: 2,
              unfinished: 0,
              extent_ms: 500,
              kinds: ["probe"],
              outcomes: [
                "ok",
                "failed",
                "timeout",
                "cancelled",
                "abandoned",
                "never_completed",
                "in_progress",
              ],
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
        onCategoriesChange: (cats) => liveCategoriesChanges.push([...cats]),
        onFilterChange: (f) => liveFilterChanges.push(f),
      },
      sdk,
    );
    await settle();
    handle.setView("slowest");
    await settle();
    const statusSpec = drawnFilterSpecs.get("event-log-outcome");
    fullStatusChips = {
      label: statusSpec?.label ?? null,
      values: statusSpec?.options?.map((o) => o.value) ?? [],
      options: statusSpec?.options?.map((o) => o.label) ?? [],
    };
    // A1: clicking "In progress" queries outcome=in_progress (NOT never_completed),
    // and clicking "Never completed" queries outcome=never_completed.
    const filtersHost = host.querySelector(".event-log-filters");
    boundHandlers.get(filtersHost).onChange("event-log-outcome", "in_progress", "many");
    await settle();
    boundHandlers.get(filtersHost).onChange("event-log-outcome", "in_progress", "many");
    await settle();
    boundHandlers.get(filtersHost).onChange("event-log-outcome", "never_completed", "many");
    await settle();
    boundHandlers.get(filtersHost).onChange("event-log-outcome", "never_completed", "many");
    await settle();
    // Pick a Kind filter on Latency, enable Tools + Local chips (API + Git Sync + Tools + Local = all), and
    // switch to Timeline: shared filters must survive re-mounts (regression guard for acquireShared).
    boundHandlers.get(filtersHost).onChange("event-log-kind", "probe", "many");
    await settle();
    const fullBar = host.querySelector(".event-log-live-bar");
    boundHandlers.get(fullBar).onChange("event-log-traffic", "tool", "many");
    await settle();
    boundHandlers.get(fullBar).onChange("event-log-traffic", "local", "many");
    await settle();
    handle.setView("timeline");
    await settle();
    const stableNodeBefore = host.querySelector('[data-key="1:9"]');
    const runningNodeBefore = host.querySelector('[data-key="1:10"]');
    const runningToneBefore = runningNodeBefore?.getAttribute("data-tone");
    const runningSpinnerBefore =
      runningNodeBefore?.querySelector(".event-log-outcome-spinner") !== null;
    // In-place silent refresh must prepend the new row (1:11), update unfinished 1:10 -> ok,
    // and reuse the exact DOM node of unchanged ended row 1:9 with zero loading flash.
    handle.refresh();
    await settle();
    const stableNodeAfter = host.querySelector('[data-key="1:9"]');
    const runningNodeAfter = host.querySelector('[data-key="1:10"]');
    silentRefreshCheck = {
      rowKeysAfter: host
        .querySelectorAll(".event-log-row")
        .map((el) => el.getAttribute("data-key")),
      unchangedRowDomReused: stableNodeBefore !== null && stableNodeBefore === stableNodeAfter,
      runningToneBefore,
      runningToneAfter: runningNodeAfter?.getAttribute("data-tone"),
      runningSpinnerBefore,
      runningSpinnerAfter: runningNodeAfter?.querySelector(".event-log-outcome-spinner") !== null,
    };
    handle.dispose();
  } finally {
    globalThis.document = prevDoc;
  }

  // A3: Verify silentRefresh preserves extra root rows loaded via "Load more" (> liveLimit 40)
  //     and extra child rows under an expanded parent span.
  let paginationCheck = null;
  {
    const pageDoc = createTestDocument();
    const prevPageDoc = globalThis.document;
    globalThis.document = pageDoc;
    const pageRequests = [];
    const makeRow = (id, parent = null, children = 0) => ({
      type: "span",
      key: id,
      kind: "subprocess",
      name: `gh api ${id}`,
      start_ms: 100,
      dur_ms: 20,
      elapsed_ms: 20,
      outcome: "ok",
      state: "ended",
      client: null,
      pid: 1,
      span: Number(id.split(":")[1]),
      parent,
      attrs: {},
      children,
      below: children,
      matched: true,
    });
    const rootRows60 = Array.from({ length: 60 }, (_, idx) =>
      makeRow(`1:${idx + 1}`, null, idx === 0 ? 45 : 0),
    );
    const childRows45 = Array.from({ length: 45 }, (_, idx) => makeRow(`1:${100 + idx}`, 1, 0));
    try {
      const { createSdkSandbox } = require("./sdk-sandbox.js");
      const ioByTarget = new Map();
      class MiniIntersectionObserver {
        constructor(callback) {
          this.callback = callback;
          this.targets = new Set();
        }
        observe(target) {
          this.targets.add(target);
          ioByTarget.set(target, this);
        }
        disconnect() {
          for (const target of this.targets) {
            if (ioByTarget.get(target) === this) {
              ioByTarget.delete(target);
            }
          }
          this.targets.clear();
        }
        fire(isIntersecting) {
          this.callback([{ isIntersecting }]);
        }
      }
      const sdkSandbox = createSdkSandbox({
        document: pageDoc,
        IntersectionObserver: MiniIntersectionObserver,
      });
      pageDoc.defaultView = sdkSandbox;
      const views = await import(pathToFileURL(eventLogViewsFile).href);
      const host = pageDoc.createElement("div");
      const sdk = {
        formatInteger: (n) => String(n),
        icons: { toggle: "<svg></svg>" },
        createLoadingProgress: sdkSandbox.metabrowser.createLoadingProgress,
        mountInfiniteScrollSentinel: sdkSandbox.metabrowser.mountInfiniteScrollSentinel,
        navigation: { open: async () => {} },
      };
      const handle = views.createLiveMinibrowser(
        host,
        {
          view: "timeline",
          filter: "all",
          limit: 40,
          readLiveView: async (route, params) => {
            pageRequests.push({ route, params });
            const offset = Number(params.offset ?? 0);
            const limit = Number(params.limit ?? 40);
            const pool = params.parent ? childRows45 : rootRows60;
            const slice = pool.slice(offset, offset + limit);
            return {
              log: {
                records: pool.length,
                spans: pool.length,
                unfinished: 0,
                extent_ms: 500,
                kinds: ["subprocess"],
                outcomes: ["ok"],
                edges_ms: [10, 100],
              },
              rows: slice,
              total: pool.length,
              offset,
              limit,
              has_more: offset + slice.length < pool.length,
              max_limit: 200,
            };
          },
        },
        sdk,
      );
      await settle();
      // Load second page at root (40 + 20 = 60 held rows) via auto-scroll sentinel.
      const rootSentinel = host.querySelector(
        '[data-event-log-parent=""] .mb-infinite-scroll-sentinel',
      );
      assert.ok(rootSentinel, "root infinite-scroll sentinel present");
      ioByTarget.get(rootSentinel)?.fire(true);
      await settle();
      const rootCountBeforeRefresh = host.querySelectorAll(".event-log-row").length;

      // Expand parent 1:1 (which holds 45 children) and load its second child page via sentinel.
      const toggleBtn = host.querySelector('[data-key="1:1"] .event-log-row-head');
      assert.ok(toggleBtn, "parent toggle button present");
      toggleBtn.click();
      await settle();
      const childSentinel = host.querySelector(
        '[data-event-log-parent="1:1"] .mb-infinite-scroll-sentinel',
      );
      assert.ok(childSentinel, "child infinite-scroll sentinel present");
      ioByTarget.get(childSentinel)?.fire(true);
      await settle();

      const reqsBeforeSilent = pageRequests.length;
      handle.refresh();
      await settle();
      const silentReqs = pageRequests.slice(reqsBeforeSilent);
      paginationCheck = {
        rootCountBeforeRefresh,
        totalRowsAfterSilentRefresh: host.querySelectorAll(".event-log-row").length,
        silentRefreshLimits: silentReqs.map((r) => ({
          parent: r.params.parent ?? null,
          limit: r.params.limit ?? null,
        })),
      };
      handle.dispose();
    } finally {
      globalThis.document = prevPageDoc;
    }
  }

  return {
    step: "refresh-plan probes connectivity while offline and event-log live minibrowser queries live routes",
    refreshEvents,
    compactPopoverCheck,
    fullStatusChips,
    liveRequests,
    liveViewChanges,
    liveCategoriesChanges,
    liveFilterChanges,
    silentRefreshCheck,
    paginationCheck,
  };
}

async function stepSseHealthUpdateAndIdle304() {
  const ctx = loadHealthStatus();
  const api = ctx.MetabrowserHealthStatus;

  // 1. A9: On 304 Not Modified while already reachable and idle, avoid redundant subscriber
  //    emissions (4x/sec paint storms) while still updating snapshot().activityClock.
  let idleClockMs = 1000;
  let idleEmits = 0;
  const idleResponses = [
    makeFakeResponse(
      200,
      {
        level: "online",
        mode: "folder",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
        subsystems: [],
        activity: {
          bucket_s: 10,
          rate_window_s: 10,
          window_s: 240,
          in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
          buckets: Array.from({ length: 24 }, () => [0, 0, 0, 0, 0, 0]),
        },
        event_log: { state: "recording", summary: "Recording." },
      },
      { etag: '"idle-1"', "x-activity-slot": "200", "x-activity-slot-offset-ms": "100" },
    ),
    makeFakeResponse(304, null, {
      etag: '"idle-1"',
      "x-activity-slot": "200",
      "x-activity-slot-offset-ms": "350",
    }),
    makeFakeResponse(304, null, {
      etag: '"idle-1"',
      "x-activity-slot": "201",
      "x-activity-slot-offset-ms": "50",
    }),
  ];
  const idleMonitor = api.createHealthMonitor({
    now: () => idleClockMs,
    fetch: async () => idleResponses.shift() ?? makeFakeResponse(304, null),
    setTimeout: () => 1,
    clearTimeout() {},
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: () => () => {},
  });
  idleMonitor.start();
  await settle();
  const unsubIdle = idleMonitor.subscribe(() => {
    idleEmits += 1;
  });
  idleClockMs += 250;
  await idleMonitor.pollNow();
  const slotAfterSameSlot304 = idleMonitor.snapshot().activityClock;
  idleClockMs += 4700;
  await idleMonitor.pollNow();
  const slotAfterRolloverIdle304 = idleMonitor.snapshot().activityClock;
  unsubIdle();
  idleMonitor.dispose();

  // 2. A1: SSE HealthUpdate delta merges onto existing serverHealth without clobbering
  //    mode, subsystems, activity.buckets, or event_log.directory, and immediately triggers
  //    a fresh GET /api/health revalidation with cleared ETag.
  let sseHandlers = null;
  const sseRequests = [];
  let resolveRevalidation = null;
  let fetchCount = 0;
  const sseMonitor = api.createHealthMonitor({
    fetch: async (url, init = {}) => {
      fetchCount += 1;
      sseRequests.push({
        method: init.method ?? "GET",
        url,
        ifNoneMatch: init.headers?.["if-none-match"] ?? null,
      });
      if (fetchCount === 1) {
        return makeFakeResponse(
          200,
          {
            level: "online",
            mode: "checkout",
            connectivity: {
              state: "online",
              cause: null,
              manual_offline: false,
              constrained: false,
              recovery_epoch: 0,
              hosts: {},
            },
            subsystems: [
              { id: "watcher", level: "online", summary: "Watching folder for changes." },
            ],
            activity: {
              bucket_s: 10,
              rate_window_s: 10,
              window_s: 240,
              in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
              buckets: [[0, 0, 0, 3, 256, 1024]],
            },
            event_log: {
              state: "recording",
              summary: "Recording server activity.",
              directory: "~/.local/state/metabrowser/events",
            },
          },
          { etag: '"chk-1"', "x-activity-slot": "300", "x-activity-slot-offset-ms": "200" },
        );
      }
      return new Promise((resolve) => {
        resolveRevalidation = () =>
          resolve(
            makeFakeResponse(
              200,
              {
                level: "offline",
                mode: "checkout",
                connectivity: {
                  state: "offline",
                  cause: "connect_timeout",
                  manual_offline: false,
                  constrained: false,
                  recovery_epoch: 1,
                  hosts: {},
                },
                subsystems: [
                  { id: "watcher", level: "online", summary: "Watching folder for changes." },
                ],
                activity: {
                  bucket_s: 10,
                  rate_window_s: 10,
                  window_s: 240,
                  in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
                  buckets: [[0, 0, 1, 3, 256, 1024]],
                },
                event_log: {
                  state: "recording",
                  summary: "Recording server activity.",
                  directory: "~/.local/state/metabrowser/events",
                },
              },
              { etag: '"chk-2"', "x-activity-slot": "300", "x-activity-slot-offset-ms": "400" },
            ),
          );
      });
    },
    setTimeout: () => 1,
    clearTimeout() {},
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: (handlers) => {
      sseHandlers = handlers;
      return () => {
        sseHandlers = null;
      };
    },
  });
  sseMonitor.start();
  await settle();

  // Deliver exact HealthUpdate wire frame emitted by events_route.py.
  sseHandlers.onHealthUpdate({
    type: "health.update",
    level: "offline",
    state: "offline",
    recovery_epoch: 1,
    host: "api.github.com",
    cause: "connect_timeout",
  });
  const immediateSnap = sseMonitor.snapshot();
  const immediate = {
    mode: immediateSnap.mode,
    level: immediateSnap.level,
    cause: immediateSnap.connectivity.cause,
    recoveryEpoch: immediateSnap.connectivity.recovery_epoch,
    buckets: immediateSnap.buckets,
    eventLogDirectory: immediateSnap.eventLog.directory,
    subsystemIds: immediateSnap.subsystems.map((s) => s.id),
  };
  await settle();
  resolveRevalidation?.();
  await settle();
  sseMonitor.dispose();

  return {
    step: "SSE health.update merges delta without clobbering snapshot and idle 304 avoids redundant emissions",
    idle304: {
      emits: idleEmits,
      slotAfterSameSlot304: {
        headSlot: slotAfterSameSlot304?.headSlot ?? null,
        slotOffsetMs: slotAfterSameSlot304?.slotOffsetMs ?? null,
      },
      slotAfterRolloverIdle304: {
        headSlot: slotAfterRolloverIdle304?.headSlot ?? null,
        slotOffsetMs: slotAfterRolloverIdle304?.slotOffsetMs ?? null,
      },
    },
    sseDeltaImmediate: immediate,
    sseRequests,
  };
}

async function stepFullOverlayTabRaceAndKeys() {
  const doc = createTestDocument();
  const button = doc.createElement("button");
  button.id = "nav-network-btn";
  button.className = "icon-btn nav-network-btn";
  const meter = doc.createElement("span");
  meter.className = "nav-network-meter";
  const cloudIcon = doc.createElement("span");
  cloudIcon.className = "nav-network-icon";
  button.append(meter, cloudIcon);
  doc.body.append(button);

  const ctx = loadHealthStatus({
    document: doc,
    innerWidth: 1024,
    innerHeight: 768,
    addEventListener() {},
    removeEventListener() {},
    metabrowser: { ownDelegate() {} },
  });
  ctx.MetabrowserNetworkStatus?.dispose();

  let resolvePlugin = null;
  const fullEvents = [];
  let popoverMiniCategories = [];
  let fullMiniCallbacks = null;
  const monitor = ctx.MetabrowserHealthStatus.createHealthMonitor({
    fetch: async () =>
      makeFakeResponse(200, {
        level: "online",
        mode: "folder",
        connectivity: { state: "online", manual_offline: false, recovery_epoch: 0 },
        subsystems: [],
        activity: {
          bucket_s: 10,
          rate_window_s: 10,
          window_s: 240,
          buckets: [[0, 0, 0, 0, 0, 0]],
        },
        event_log: { state: "recording", summary: "Recording." },
      }),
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
    loadEventLogPlugin: () =>
      new Promise((resolve) => {
        resolvePlugin = () =>
          resolve({
            mountLiveMinibrowser(_container, options) {
              const isCompact = options?.compact === true;
              let view = options?.view ?? "timeline";
              let categories = [...(options?.categories ?? ["api", "git_sync"])];
              let filter = options?.filter ?? "network";
              if (isCompact) {
                popoverMiniCategories = [...categories];
              } else {
                fullEvents.push({ action: "mount", view: options?.view });
                fullMiniCallbacks = options ?? null;
              }
              return {
                refresh() {
                  if (isCompact) {
                    fullEvents.push({ action: "popoverRefresh", categories: [...categories] });
                  }
                },
                setView(nextView) {
                  view = nextView;
                  if (!isCompact) {
                    fullEvents.push({ action: "setView", view });
                  }
                },
                setCategories(nextCategories) {
                  categories = [...nextCategories];
                  if (isCompact) {
                    popoverMiniCategories = [...categories];
                    fullEvents.push({
                      action: "popoverSetCategories",
                      categories: [...categories],
                    });
                  }
                },
                getCategories: () => [...categories],
                setFilter(nextFilter) {
                  filter = nextFilter;
                },
                getView: () => view,
                getFilter: () => filter,
                dispose() {},
              };
            },
          });
      }),
  });
  await monitor.pollNow();
  await settle();

  // Open full logs overlay before plugin resolves, click "By kind" tab during load.
  controller.panel.querySelector(".network-status-full-btn").click();
  const fullModal = doc.body.querySelector(".network-status-full-modal");
  const fullBar = fullModal.querySelector('[role="tablist"]');
  const fullTabButtons = fullBar.querySelectorAll('[role="tab"]');
  const kindsBtn = fullTabButtons.find((b) => b.textContent === "By kind");
  kindsBtn.click();
  resolvePlugin?.();
  await settle();

  // Keyboard navigation on fullBar: ArrowRight -> Latency, Home -> Timeline, End -> Latency, ArrowLeft -> By kind.
  fullBar.dispatchEvent({ type: "keydown", key: "ArrowRight" });
  fullBar.dispatchEvent({ type: "keydown", key: "Home" });
  fullBar.dispatchEvent({ type: "keydown", key: "End" });
  fullBar.dispatchEvent({ type: "keydown", key: "ArrowLeft" });
  const selectedAfterKeys = fullTabButtons
    .filter((b) => b.getAttribute("aria-selected") === "true")
    .map((b) => b.textContent);

  doc.dispatchEvent({ type: "keydown", key: "Escape" });

  // A3: Mount popover minibrowser, open full logs, change categories in full logs
  // (including filter mode -> "all"), close full logs, and reopen popover: mounted
  // popover minibrowser MUST sync its categories back to ["api", "git_sync", "tool", "local"].
  controller.open("timeline");
  await settle();
  const popoverCategoriesInitial = [...popoverMiniCategories];
  controller.panel.querySelector(".network-status-full-btn").click();
  await settle();
  fullMiniCallbacks?.onCategoriesChange?.(["api", "git_sync", "tool", "local"]);
  fullMiniCallbacks?.onFilterChange?.("all");
  doc.dispatchEvent({ type: "keydown", key: "Escape" });
  controller.open("timeline");
  await settle();
  const popoverCategoriesAfterOverlaySync = [...popoverMiniCategories];

  controller.dispose();
  monitor.dispose();

  return {
    step: "openFullLogsOverlay tracks tab selection during lazy load and supports tablist keyboard navigation",
    fullEvents,
    selectedAfterKeys,
    popoverCategoriesInitial,
    popoverCategoriesAfterOverlaySync,
  };
}

async function stepDiagnosticsAndRecovery() {
  const doc = createTestDocument();
  const button = doc.createElement("button");
  button.id = "nav-network-btn";
  button.className = "icon-btn nav-network-btn";
  const meter = doc.createElement("span");
  meter.className = "nav-network-meter";
  const cloudIcon = doc.createElement("span");
  cloudIcon.className = "nav-network-icon";
  button.append(meter, cloudIcon);
  doc.body.append(button);

  const ctx = loadHealthStatus({
    document: doc,
    innerWidth: 1024,
    innerHeight: 768,
    addEventListener() {},
    removeEventListener() {},
    metabrowser: { ownDelegate() {} },
  });
  ctx.MetabrowserNetworkStatus?.dispose();
  const win = ctx;
  const api = ctx.MetabrowserHealthStatus;

  const baseNowMs = Date.parse("2026-11-19T22:10:00Z");
  let fakeNowMs = baseNowMs;
  const intervals = new Map();
  let nextIntervalId = 1;
  const fakeSetInterval = (cb, ms) => {
    const id = nextIntervalId++;
    intervals.set(id, { cb, ms });
    return id;
  };
  const fakeClearInterval = (id) => {
    intervals.delete(id);
  };

  // 1. Pure helpers + local vs remote distinction in describeHealth.
  const hostDescriptions = {
    localServerDown: api.describeHealth({
      localServerReachable: false,
      serverHealth: {
        level: "online",
        mode: "mirror",
        connectivity: { state: "online", hosts: {}, recent_transitions: [] },
      },
    }),
    githubOffline: api.describeHealth({
      serverHealth: {
        level: "offline",
        mode: "mirror",
        connectivity: {
          state: "offline",
          cause: "connect_timeout",
          hosts: {
            "api.github.com": {
              state: "offline",
              cause: "connect_timeout",
              failing_since: "2026-11-19T22:09:40Z",
              next_probe_at: "2026-11-19T22:10:08Z",
              probe: {
                target: "api.github.com:443",
                verdict: "connect_timeout",
                reachable: false,
                latency_ms: 2001.2,
                probed_at: "2026-11-19T22:09:42Z",
              },
            },
          },
          recent_transitions: [],
        },
      },
    }),
    githubSlowDegraded: api.describeHealth({
      serverHealth: {
        level: "degraded",
        mode: "mirror",
        connectivity: {
          state: "degraded",
          cause: "connect_timeout",
          hosts: {
            "api.github.com": {
              state: "degraded",
              cause: "connect_timeout",
              failing_since: "2026-11-19T22:09:50Z",
              next_probe_at: "2026-11-19T22:10:06Z",
              probe: {
                target: "api.github.com:443",
                verdict: "reachable",
                reachable: true,
                latency_ms: 18.4,
                probed_at: "2026-11-19T22:09:51Z",
              },
            },
          },
          recent_transitions: [
            {
              at: "2026-11-19T22:09:50Z",
              host: "api.github.com",
              from_state: "online",
              to_state: "degraded",
              cause: "connect_timeout",
              duration_s: null,
              probe: null,
              detail: "TLS handshake timeout",
            },
          ],
        },
      },
    }),
    nonGithubOffline: api.describeHealth({
      serverHealth: {
        level: "offline",
        mode: "checkout",
        connectivity: {
          state: "offline",
          cause: "dns_failed",
          hosts: {
            "gitlab.example.com": {
              state: "offline",
              cause: "dns_failed",
              failing_since: "2026-11-19T22:09:30Z",
              next_probe_at: "2026-11-19T22:10:10Z",
              probe: null,
            },
          },
          recent_transitions: [],
        },
      },
    }),
  };

  const helperChecks = {
    causeTls: api.formatConnectivityCause("tls_failed"),
    causeTimeout: api.formatConnectivityCause("connect_timeout"),
    probeReachable: api.formatProbeSummary({
      target: "api.github.com:443",
      verdict: "reachable",
      reachable: true,
      latency_ms: 18.2,
      probed_at: "2026-11-19T22:09:51Z",
    }),
    probeUnreachable: api.formatProbeSummary({
      target: "api.github.com:443",
      verdict: "connect_timeout",
      reachable: false,
      latency_ms: 2001.2,
      probed_at: "2026-11-19T22:09:42Z",
    }),
    countdownFuture: api.formatNextProbeCountdown("2026-11-19T22:10:08Z", baseNowMs),
    countdownDue: api.formatNextProbeCountdown("2026-11-19T22:09:59Z", baseNowMs),
    staleRecoveryIsNull:
      api.describeRecentRecovery(
        [
          {
            at: "2026-11-19T21:40:00Z",
            host: "api.github.com",
            from_state: "degraded",
            to_state: "online",
            cause: null,
            duration_s: 12,
            probe: null,
            detail: null,
          },
        ],
        baseNowMs,
      ) === null,
    manualRecoveryIsNull:
      api.describeRecentRecovery(
        [
          {
            at: "2026-11-19T22:09:00Z",
            host: null,
            from_state: "manual_offline",
            to_state: "online",
            cause: null,
            duration_s: 30,
            probe: null,
            detail: null,
          },
        ],
        baseNowMs,
      ) === null,
    userCheckRecoveryFallsBackToOutageDetail:
      api.describeRecentRecovery(
        [
          {
            at: "2026-11-19T22:08:00Z",
            host: "api.github.com",
            from_state: "online",
            to_state: "degraded",
            cause: "connect_timeout",
            duration_s: null,
            probe: null,
            detail: "TLS handshake timeout",
          },
          {
            at: "2026-11-19T22:08:20Z",
            host: "api.github.com",
            from_state: "degraded",
            to_state: "online",
            cause: null,
            duration_s: 20,
            probe: null,
            detail: "user_check",
          },
        ],
        baseNowMs,
      )?.summaryText ?? "",
    staleEpisodeDetailNotLeaked:
      api.describeHealth({
        serverHealth: {
          level: "degraded",
          mode: "mirror",
          connectivity: {
            state: "degraded",
            cause: "server_error",
            hosts: {
              "api.github.com": {
                state: "degraded",
                cause: "server_error",
              },
            },
            recent_transitions: [
              {
                at: "2026-11-19T22:01:00Z",
                host: "api.github.com",
                from_state: "online",
                to_state: "degraded",
                cause: "connect_timeout",
                duration_s: null,
                probe: null,
                detail: "TLS handshake timeout",
              },
              {
                at: "2026-11-19T22:02:00Z",
                host: "api.github.com",
                from_state: "degraded",
                to_state: "online",
                cause: null,
                duration_s: 60,
                probe: null,
                detail: null,
              },
              {
                at: "2026-11-19T22:09:00Z",
                host: "api.github.com",
                from_state: "online",
                to_state: "degraded",
                cause: "server_error",
                duration_s: null,
                probe: null,
                detail: null,
              },
            ],
          },
        },
      }).connectivity.hosts[0]?.detail ?? null,
  };

  // 2. Mounted diagnostics strip lifecycle: healthy clean -> degraded + Check now -> recovered.
  let currentPayload = {
    level: "online",
    mode: "mirror",
    connectivity: {
      state: "online",
      cause: null,
      manual_offline: false,
      constrained: false,
      recovery_epoch: 0,
      hosts: {},
      recent_transitions: [],
    },
    subsystems: [],
    activity: {
      bucket_s: 10,
      window_s: 240,
      in_flight: { api: 0, git_sync: 0, local: 0, names: [] },
      buckets: [],
    },
    event_log: { state: "recording", summary: "Recording server activity." },
  };
  const postedBodies = [];
  let resolveCheckNowPost = null;

  const monitor = api.createHealthMonitor({
    fetch: async (url, init) => {
      if (url === "/api/source/connectivity" && init?.method === "POST") {
        postedBodies.push(JSON.parse(init.body));
        await new Promise((resolve) => {
          resolveCheckNowPost = resolve;
        });
        return {
          ok: true,
          status: 200,
          headers: new Map(),
          json: async () => ({ state: "online" }),
        };
      }
      return {
        ok: true,
        status: 200,
        headers: new Map(),
        json: async () => currentPayload,
      };
    },
    setTimeout: () => 1,
    clearTimeout: () => {},
    isHidden: () => false,
    isNavigatorOnline: () => true,
    subscribeSseState: null,
    subscribeWindowEvents: null,
  });

  const controller = api.mountNetworkStatusControl({
    doc,
    win,
    button,
    monitor,
    now: () => fakeNowMs,
    setInterval: fakeSetInterval,
    clearInterval: fakeClearInterval,
    loadEventLogPlugin: async () => ({
      mountLiveMinibrowser: (container) => {
        container.textContent = "stub-errors";
        return {
          refresh() {},
          setView() {},
          setCategories() {},
          getCategories: () => ["api", "git_sync"],
          setFilter() {},
          getView: () => "errors",
          getFilter: () => "network",
          dispose() {},
        };
      },
    }),
  });
  await monitor.pollNow();
  controller.open("timeline");
  await settle();

  const diagEl = controller.panel.querySelector(".network-status-diagnostics");
  const healthyClean = {
    hidden: diagEl.hidden,
    childCount: diagEl.childNodes.length,
    hasCheckBtn: controller.panel.querySelector(".network-status-check") !== null,
    intervalCount: intervals.size,
  };

  // Transition to degraded with per-host cause/detail, probe verdict + latency, and next_probe_at.
  currentPayload = {
    ...currentPayload,
    level: "degraded",
    connectivity: {
      state: "degraded",
      cause: "connect_timeout",
      manual_offline: false,
      constrained: false,
      recovery_epoch: 0,
      hosts: {
        "api.github.com": {
          state: "degraded",
          cause: "connect_timeout",
          consecutive_failures: 1,
          failing_since: "2026-11-19T22:09:46Z",
          next_probe_at: "2026-11-19T22:10:08Z",
          probe: {
            target: "api.github.com:443",
            verdict: "reachable",
            reachable: true,
            latency_ms: 18.0,
            probed_at: "2026-11-19T22:09:47Z",
          },
        },
      },
      recent_transitions: [
        {
          at: "2026-11-19T22:09:46Z",
          host: "api.github.com",
          from_state: "online",
          to_state: "degraded",
          cause: "connect_timeout",
          duration_s: null,
          probe: null,
          detail: "TLS handshake timeout",
        },
      ],
    },
  };
  await monitor.pollNow();
  await settle();

  const degradedState = {
    hidden: diagEl.hidden,
    mode: diagEl.dataset.mode,
    badgeLabel: controller.panel.querySelector(".network-status-badge-text").textContent,
    hostLine: diagEl.querySelector(".network-status-diag-host-head")?.textContent ?? "",
    probeLine: diagEl.querySelector(".network-status-diag-probe")?.textContent ?? "",
    countdownBeforeTick: diagEl.querySelector(".network-status-diag-countdown")?.textContent ?? "",
    intervalActive: intervals.size === 1,
  };

  // Advance clock 3 seconds and fire the 1-second interval tick.
  fakeNowMs += 3000;
  for (const { cb } of [...intervals.values()]) {
    cb();
  }
  const countdownAfterTick =
    diagEl.querySelector(".network-status-diag-countdown")?.textContent ?? "";

  // Close panel -> stops countdown interval; advance 2s and reopen -> refreshes immediately.
  controller.close();
  const intervalCountWhileClosed = intervals.size;
  fakeNowMs += 2000;
  controller.open("timeline");
  await settle();
  const countdownOnReopen =
    diagEl.querySelector(".network-status-diag-countdown")?.textContent ?? "";
  const intervalCountOnReopenFuture = intervals.size;

  // Advance past next_probe_at while closed -> reopen updates immediately to "Check due now"
  // and does NOT arm setIntervalFn (zero 250ms re-arm loop on already-due targets).
  controller.close();
  fakeNowMs += 5000;
  controller.open("timeline");
  await settle();
  const countdownWhenAlreadyDue =
    diagEl.querySelector(".network-status-diag-countdown")?.textContent ?? "";
  const intervalCountWhenAlreadyDue = intervals.size;

  // Click Check now -> preserves exact button DOM node & keyboard focus, guards double-click
  // re-entrancy while POST /api/source/connectivity is in flight, then recovers!
  const checkBtn = controller.panel.querySelector(".network-status-check");
  checkBtn.focus();
  checkBtn.click();
  checkBtn.click(); // re-entrant click while busy must be ignored
  const busyBtn = controller.panel.querySelector(".network-status-check");
  const checkNowInFlight = {
    sameButtonNode: busyBtn === checkBtn,
    focusPreserved: doc.activeElement === checkBtn,
    disabled: busyBtn.disabled,
    ariaBusy: busyBtn.getAttribute("aria-busy"),
    refreshingClass: busyBtn.classList.contains("mb-refreshing"),
    text: busyBtn.textContent,
    postedCount: postedBodies.length,
    postedBody: postedBodies[0] ?? null,
  };

  // Server heals to online with recovery transition 2 minutes before fakeNowMs.
  fakeNowMs = Date.parse("2026-11-19T22:12:00Z");
  currentPayload = {
    ...currentPayload,
    level: "online",
    connectivity: {
      state: "online",
      cause: null,
      manual_offline: false,
      constrained: false,
      recovery_epoch: 1,
      hosts: {
        "api.github.com": {
          state: "online",
          cause: null,
          consecutive_failures: 0,
          last_ok_at: "2026-11-19T22:10:00Z",
          failing_since: null,
          next_probe_at: null,
          probe: {
            target: "api.github.com:443",
            verdict: "reachable",
            reachable: true,
            latency_ms: 18.0,
            probed_at: "2026-11-19T22:10:00Z",
          },
        },
      },
      recent_transitions: [
        {
          at: "2026-11-19T22:09:46Z",
          host: "api.github.com",
          from_state: "online",
          to_state: "degraded",
          cause: "connect_timeout",
          duration_s: null,
          probe: null,
          detail: "TLS handshake timeout",
        },
        {
          at: "2026-11-19T22:10:00Z",
          host: "api.github.com",
          from_state: "degraded",
          to_state: "online",
          cause: null,
          duration_s: 14.0,
          probe: {
            target: "api.github.com:443",
            verdict: "reachable",
            reachable: true,
            latency_ms: 18.0,
            probed_at: "2026-11-19T22:10:00Z",
          },
          detail: null,
        },
      ],
    },
  };
  resolveCheckNowPost?.();
  await settle();

  const recoveredState = {
    hidden: diagEl.hidden,
    mode: diagEl.dataset.mode,
    badgeLabel: controller.panel.querySelector(".network-status-badge-text").textContent,
    hasCheckBtn: controller.panel.querySelector(".network-status-check") !== null,
    summaryText: diagEl.querySelector(".network-status-recovery-summary")?.textContent ?? "",
    transitionCount: diagEl.querySelectorAll(".network-status-transition").length,
    intervalCountAfterRecovery: intervals.size,
  };

  // Disconnected ("No server") even with manual_offline=true + stale degraded host must hide
  // stale remote host rows and still offer Check now (preserving focus & catching rejection).
  currentPayload = {
    ...currentPayload,
    level: "manual_offline",
    connectivity: {
      state: "manual_offline",
      cause: "connect_timeout",
      manual_offline: true,
      constrained: false,
      recovery_epoch: 1,
      hosts: {
        "api.github.com": {
          state: "degraded",
          cause: "connect_timeout",
          next_probe_at: "2026-11-19T22:15:00Z",
          probe: null,
        },
      },
      recent_transitions: [],
    },
  };
  await monitor.pollNow();
  monitor.notifyFetchError();
  await settle();
  const disconnectedBtn = controller.panel.querySelector(".network-status-check");
  const disconnectedState = {
    badgeLabel: controller.panel.querySelector(".network-status-badge-text").textContent,
    hostRowCount: diagEl.querySelectorAll(".network-status-diag-host").length,
    hasCheckBtn: disconnectedBtn !== null,
    intervalCount: intervals.size,
  };

  controller.dispose();
  monitor.dispose();
  assert.equal(intervals.size, 0, "countdown interval cleaned up on dispose");

  // 3. Live Errors tab renders correlated connectivity transitions + reachable/failed
  // probes at the top (above Failures by cause) and formats expected_ref_check cleanly.
  const prevDocument = globalThis.document;
  globalThis.document = doc;
  let errorsTabCheck = null;
  try {
    const eventLogViewsMod = await import(pathToFileURL(eventLogViewsFile).href);
    const errorsHost = doc.createElement("div");
    doc.body.append(errorsHost);
    const errorsMini = eventLogViewsMod.createLiveMinibrowser(
      errorsHost,
      {
        view: "errors",
        compact: true,
        showFilterToggle: false,
        readLiveView: async () => ({
          view: "errors",
          log: {
            records: 12,
            spans: 8,
            unfinished: 0,
            extent_ms: 16000,
            kinds: ["subprocess", "probe", "connectivity"],
            outcomes: ["ok", "failed"],
            edges_ms: [10, 100],
          },
          failures: 1,
          causes: [],
          connectivity: [
            {
              kind: "connectivity",
              key: "1@4",
              ts: "2026-11-19T22:10:00.000Z",
              event: "recovered",
              state: "online",
              host: "api.github.com",
              cause: null,
              detail: null,
              probe_reachable: true,
              probe_verdict: "reachable",
              probe_latency_ms: 18.0,
            },
            {
              kind: "probe",
              key: "1:11",
              ts: "2026-11-19T22:09:59.900Z",
              target: "api.github.com:443",
              outcome: "ok",
              reachable: true,
              verdict: "reachable",
              latency_ms: 18.0,
              dur_ms: 21.0,
            },
            {
              kind: "connectivity",
              key: "1@2",
              ts: "2026-11-19T22:09:46.000Z",
              event: "state_changed",
              state: "offline",
              host: "api.github.com",
              cause: "connect_timeout",
              detail: "TLS handshake timeout",
              probe_reachable: false,
              probe_verdict: "connect_timeout",
              probe_latency_ms: 2001.4,
            },
            {
              kind: "probe",
              key: "1:10",
              ts: "2026-11-19T22:09:45.900Z",
              target: "api.github.com:443",
              outcome: "failed",
              reachable: false,
              verdict: "connect_timeout",
              latency_ms: 2001.4,
              dur_ms: 2012.0,
              control: { target: "captive.apple.com:80", verdict: "reachable" },
            },
          ],
          probe: null,
          page_reports: { count: 0, examples: [] },
          unfinished: { total: 0, rows: [] },
          not_failures: { expected_ref_check: 2 },
        }),
      },
      {
        formatInteger: (n) => String(n),
        latencyClass: () => "",
        createLoadingProgress: () => doc.createElement("div"),
      },
    );
    await settle();
    const headings = errorsHost.querySelectorAll(".section-heading").map((el) => el.textContent);
    const connItems = errorsHost.querySelectorAll(".event-log-connectivity-item").map((el) => ({
      kind: el.dataset.kind,
      tone: el.dataset.tone,
      text: el.querySelector(".event-log-connectivity-text")?.textContent ?? "",
    }));
    const causeLines = errorsHost
      .querySelectorAll(".event-log-cause-line")
      .map((el) => el.textContent);
    errorsTabCheck = {
      headings,
      connItems,
      notFailuresLine: causeLines.find((line) => line.startsWith("Not failures:")) ?? "",
    };
    errorsMini.dispose();
  } finally {
    globalThis.document = prevDocument;
  }

  return {
    step: "diagnostics strip distinguishes local vs remote host failures, runs Check now, and shows subtle recent recovery",
    hostDescriptions: Object.fromEntries(
      Object.entries(hostDescriptions).map(([name, d]) => [
        name,
        { level: d.level, label: d.label, summary: d.summary },
      ]),
    ),
    helperChecks,
    healthyClean,
    degradedState,
    countdownAfterTick,
    countdownReopen: {
      intervalCountWhileClosed,
      countdownOnReopen,
      intervalCountOnReopenFuture,
      countdownWhenAlreadyDue,
      intervalCountWhenAlreadyDue,
    },
    checkNowInFlight,
    recoveredState,
    disconnectedState,
    errorsTabCheck,
  };
}

async function main() {
  const section = process.argv[2] ?? "core";
  const ctx = loadHealthStatus();
  const api = ctx.MetabrowserHealthStatus;
  const runCore = section === "all" || section === "core";
  const runExtras = section === "all" || section === "extras";
  if (!runCore && !runExtras) {
    throw new Error(`Unknown section "${section}" (expected "core", "extras", or "all")`);
  }
  const steps = [];
  if (runCore) {
    steps.push(
      stepDescribeHealth(api),
      stepScaleActivityBars(api),
      stepActivityConveyor(api),
      stepTooltipHtml(api),
      await stepHealthMonitor(ctx),
      await stepMountedControl(),
    );
  }
  if (runExtras) {
    steps.push(
      await stepRefreshOfflineAndLiveMinibrowser(),
      await stepSseHealthUpdateAndIdle304(),
      await stepFullOverlayTabRaceAndKeys(),
      await stepDiagnosticsAndRecovery(),
    );
  }
  process.stdout.write(`${JSON.stringify({ steps }, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exit(1);
});
