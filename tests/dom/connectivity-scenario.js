// Layer 2 browserless two-plane connectivity scenario runner (`mb-m01n`).
//
// Drives unmodified production JavaScript modules under `src/metabrowser/` against:
// - a deterministic virtual clock (`nowMs`, `setTimeout`, `setInterval`, `advance`, `settle`),
// - independent Plane A (browser <-> `metab`: "ok" | "timeout" | "refused") and
//   Plane B (`metab` <-> Git origin / GitHub API: "online" | "degraded" | "offline" |
//   "manual_offline") controls,
// - `navigator.onLine` and `document.visibilityState` toggles plus synthetic `window` and
//   `document` lifecycle event dispatchers,
// - a synthetic `EventSource` stub supporting `open`, `emit`, `emitHeartbeat`, `freeze`
//   (silent half-open TCP socket), `error`, and open/close/reconnect accounting,
// - a route-aware fetch recorder splitting every request into `planeALocal` vs
//   `planeBUpstream` with scripted per-route handlers, virtual-clock latency simulation, and
//   assertion helpers (`takeRequests`, `upstreamCount`, `localCount`, `timerDelays`).
//
// Usable both as a reusable CommonJS/ESM module (`require` or `import`) and directly via
// `node tests/dom/connectivity-scenario.js`, which runs the baseline self-test suite across
// real production modules and prints structured JSON in well under one second.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const vm = require("node:vm");

// Node 24 emits a module-type notice when dynamically importing ESM `.js` plugin files from
// a repository whose package.json omits `"type": "module"`. Suppress only that notice so
// structured JSON output and stderr stay clean.
const originalEmitWarning = process.emitWarning;
process.emitWarning = (warning, ...rest) => {
  if (String(warning).includes("is not specified and it doesn't parse as CommonJS")) {
    return;
  }
  originalEmitWarning.call(process, warning, ...rest);
};

const REPO_ROOT = path.resolve(__dirname, "../..");
const SRC_ROOT = path.join(REPO_ROOT, "src/metabrowser");
const FIXTURES_DIR = path.join(REPO_ROOT, "tests/fixtures");

/** @type {readonly ("ok" | "timeout" | "refused")[]} */
const PLANE_A_STATES = Object.freeze(["ok", "timeout", "refused"]);

/** @type {readonly ("online" | "degraded" | "offline" | "manual_offline")[]} */
const PLANE_B_STATES = Object.freeze(["online", "degraded", "offline", "manual_offline"]);

/** @type {readonly ("visible" | "hidden")[]} */
const VISIBILITY_STATES = Object.freeze(["visible", "hidden"]);

const DEFAULT_START_MS = Date.parse("2026-12-25T12:00:00Z");
const DEFAULT_MAX_TIMER_STEPS = 10_000;
const GITHUB_REFRESH_ROUTE = /^\/api\/plugin\/github\/[^/]+-refresh$/;
const UPSTREAM_POST_ROUTES = new Set([
  "/api/source/refresh",
  "/api/source/link",
  "/api/plugin/github/pull-cores-prepare",
  "/api/plugin/github/pulls-prefetch",
  "/api/plugin/github/issues-prefetch",
  "/api/plugin/github/status",
]);
const TIMELINE_POST_ROUTES = new Set([
  "/api/plugin/github/pull-timeline",
  "/api/plugin/github/issue-timeline",
]);

/**
 * @typedef {"ok" | "timeout" | "refused"} PlaneAState
 * @typedef {"online" | "degraded" | "offline" | "manual_offline"} PlaneBState
 * @typedef {"visible" | "hidden"} VisibilityState
 * @typedef {"planeALocal" | "planeBUpstream"} RequestPlane
 */

/**
 * @typedef {object} RequestRecord
 * @property {number} id
 * @property {number} at
 * @property {string} method
 * @property {string} url
 * @property {string} pathname
 * @property {string} search
 * @property {RequestPlane} plane
 * @property {PlaneAState} planeA
 * @property {PlaneBState} planeB
 * @property {Record<string, string>} headers
 * @property {string | null} etag
 * @property {unknown} body
 * @property {number | null} status
 * @property {boolean} aborted
 * @property {"pending" | "ok" | "error" | "aborted" | "plane_a_refused" | "plane_a_timeout"} outcome
 * @property {number} latencyMs
 */

/**
 * @typedef {object} RouteResponseSpec
 * @property {number} [status]
 * @property {unknown} [body]
 * @property {Record<string, string>} [headers]
 * @property {string | null} [etag]
 * @property {number} [latencyMs]
 * @property {boolean} [autoNotModified]
 * @property {boolean} [hold]
 * @property {Error} [error]
 */

/**
 * Safely parse a JSON request body when given as a string, returning the parsed value or the
 * original value unchanged when not JSON.
 *
 * @param {unknown} rawBody
 * @returns {unknown}
 */
function parseRequestBody(rawBody) {
  if (rawBody === undefined || rawBody === null) {
    return null;
  }
  if (typeof rawBody === "string") {
    const trimmed = rawBody.trim();
    if (!trimmed) {
      return null;
    }
    try {
      return JSON.parse(trimmed);
    } catch {
      return rawBody;
    }
  }
  return rawBody;
}

/**
 * Normalize Fetch headers (Headers instance, tuple array, or plain object) to lowercase keys.
 *
 * @param {HeadersInit | Record<string, string> | undefined} rawHeaders
 * @returns {Record<string, string>}
 */
function normalizeHeaders(rawHeaders) {
  /** @type {Record<string, string>} */
  const normalized = {};
  if (!rawHeaders) {
    return normalized;
  }
  if (typeof Headers !== "undefined" && rawHeaders instanceof Headers) {
    rawHeaders.forEach((value, key) => {
      normalized[key.toLowerCase()] = String(value);
    });
    return normalized;
  }
  if (Array.isArray(rawHeaders)) {
    for (const entry of rawHeaders) {
      if (Array.isArray(entry) && entry.length >= 2) {
        normalized[String(entry[0]).toLowerCase()] = String(entry[1]);
      }
    }
    return normalized;
  }
  for (const [key, value] of Object.entries(rawHeaders)) {
    if (value !== undefined) {
      normalized[key.toLowerCase()] = String(value);
    }
  }
  return normalized;
}

/**
 * Classify a browser HTTP request into Plane A local (`metab` local/cached work) vs Plane B
 * upstream (`metab` contacting Git origin or GitHub API).
 *
 * @param {string} method
 * @param {string} urlOrPath
 * @param {unknown} [body]
 * @returns {RequestPlane}
 */
function classifyRoute(method, urlOrPath, body = null) {
  const verb = String(method || "GET").toUpperCase();
  const parsedUrl = new URL(String(urlOrPath), "http://localhost");
  const pathname = parsedUrl.pathname;
  if (verb !== "POST") {
    return "planeALocal";
  }
  if (UPSTREAM_POST_ROUTES.has(pathname) || GITHUB_REFRESH_ROUTE.test(pathname)) {
    return "planeBUpstream";
  }
  if (TIMELINE_POST_ROUTES.has(pathname)) {
    const parsedBody = parseRequestBody(body);
    const cachedOnly =
      parsedBody !== null &&
      typeof parsedBody === "object" &&
      /** @type {Record<string, unknown>} */ (parsedBody).cached_only === true;
    return cachedOnly ? "planeALocal" : "planeBUpstream";
  }
  return "planeALocal";
}

/**
 * Resolve *relPath* under `src/metabrowser/` and verify containment and existence.
 *
 * @param {string} relPath
 * @returns {string}
 */
function resolveProductionPath(relPath) {
  if (typeof relPath !== "string" || !relPath) {
    throw new TypeError("relPath must be a non-empty string");
  }
  const normalized = relPath.startsWith("src/metabrowser/")
    ? relPath.slice("src/metabrowser/".length)
    : relPath;
  const absPath = path.resolve(SRC_ROOT, normalized);
  const relative = path.relative(SRC_ROOT, absPath);
  if (relative.startsWith("..") || path.isAbsolute(relative)) {
    throw new RangeError(`Production script path escapes src/metabrowser: ${relPath}`);
  }
  if (!fs.existsSync(absPath)) {
    throw new Error(`Production script not found: ${absPath}`);
  }
  return absPath;
}

/**
 * Execute an unmodified classic production script from `src/metabrowser/` inside *context*
 * using `vm.runInContext(source, ctx, { filename: absPath })` so V8 coverage tracks every
 * loaded production function directly.
 *
 * @template {Record<string, any>} T
 * @param {string} relPath Path relative to `src/metabrowser/` (e.g. `"static/refresh-plan.js"`).
 * @param {T} context Target VM context or plain global object.
 * @returns {T}
 */
function loadProductionScript(relPath, context) {
  const absPath = resolveProductionPath(relPath);
  const source = fs.readFileSync(absPath, "utf8");
  const ctx = vm.isContext(context) ? context : vm.createContext(context);
  vm.runInContext(source, ctx, { filename: absPath });
  return ctx;
}

/**
 * Dynamically import an unmodified ES module production file from `src/metabrowser/` so V8
 * coverage tracks every loaded production function directly.
 *
 * @param {string} relPath Path relative to `src/metabrowser/` (e.g. `"builtin_plugins/github/pull-page.js"`).
 * @returns {Promise<Record<string, any>>}
 */
function loadProductionModule(relPath) {
  const absPath = resolveProductionPath(relPath);
  return import(pathToFileURL(absPath).href);
}

/**
 * Build a virtual-clock-backed `Date` constructor whose `Date.now()` and zero-arg
 * `new Date()` read *getNowMs*.
 *
 * @param {() => number} getNowMs
 */
function createVirtualDate(getNowMs) {
  /** @param {...any} args */
  function VirtualDate(...args) {
    if (!new.target) {
      return new Date(getNowMs()).toString();
    }
    if (args.length === 0) {
      return new Date(getNowMs());
    }
    if (args.length === 1) {
      return new Date(args[0]);
    }
    return new Date(
      args[0],
      args[1],
      args[2] ?? 1,
      args[3] ?? 0,
      args[4] ?? 0,
      args[5] ?? 0,
      args[6] ?? 0,
    );
  }
  VirtualDate.now = () => getNowMs();
  VirtualDate.parse = Date.parse;
  VirtualDate.UTC = Date.UTC;
  VirtualDate.prototype = Date.prototype;
  return VirtualDate;
}

/**
 * Create a lightweight DOM-like event bus supporting `{ once, signal }` and listener removal.
 *
 * @param {(event: Record<string, any>) => void} [onDispatch]
 */
function createEventBus(onDispatch) {
  /** @type {Map<string, Map<Function, { once: boolean, cleanup: (() => void) | null }>>} */
  const listenersByType = new Map();

  /**
   * @param {string} type
   * @param {Function | { handleEvent?: Function } | null} listener
   * @param {boolean | { once?: boolean, signal?: AbortSignal }} [options]
   */
  function addEventListener(type, listener, options) {
    const fn =
      typeof listener === "function"
        ? listener
        : listener && typeof listener.handleEvent === "function"
          ? listener.handleEvent.bind(listener)
          : null;
    if (!fn) {
      return;
    }
    const opts = typeof options === "object" && options !== null ? options : {};
    if (opts.signal?.aborted) {
      return;
    }
    let map = listenersByType.get(type);
    if (!map) {
      map = new Map();
      listenersByType.set(type, map);
    }
    if (map.has(fn)) {
      return;
    }
    /** @type {(() => void) | null} */
    let cleanup = null;
    if (opts.signal) {
      const onAbort = () => removeEventListener(type, fn);
      opts.signal.addEventListener("abort", onAbort, { once: true });
      cleanup = () => opts.signal?.removeEventListener("abort", onAbort);
    }
    map.set(fn, { once: Boolean(opts.once), cleanup });
  }

  /**
   * @param {string} type
   * @param {Function | null} listener
   */
  function removeEventListener(type, listener) {
    if (typeof listener !== "function") {
      return;
    }
    const map = listenersByType.get(type);
    if (!map) {
      return;
    }
    const entry = map.get(listener);
    if (entry) {
      entry.cleanup?.();
      map.delete(listener);
    }
  }

  /**
   * @param {string | Record<string, any>} typeOrEvent
   * @param {Record<string, any>} [init]
   * @param {Record<string, any> | null} [target]
   */
  function dispatchEvent(typeOrEvent, init = {}, target = null) {
    const event =
      typeof typeOrEvent === "string"
        ? {
            type: typeOrEvent,
            defaultPrevented: false,
            preventDefault() {
              this.defaultPrevented = true;
            },
            target,
            currentTarget: target,
            ...init,
          }
        : typeOrEvent;
    onDispatch?.(event);
    const map = listenersByType.get(event.type);
    if (map) {
      for (const [fn, entry] of [...map.entries()]) {
        if (entry.once) {
          entry.cleanup?.();
          map.delete(fn);
        }
        fn(event);
      }
    }
    return event;
  }

  /** @param {string} [type] */
  function listenerCount(type) {
    if (type !== undefined) {
      return listenersByType.get(type)?.size ?? 0;
    }
    let total = 0;
    for (const map of listenersByType.values()) {
      total += map.size;
    }
    return total;
  }

  return { addEventListener, removeEventListener, dispatchEvent, listenerCount };
}

/**
 * Compile a route matcher string, RegExp, or predicate into a `(RequestRecord) => boolean`.
 *
 * @param {string | RegExp | ((req: RequestRecord) => boolean)} matcher
 * @returns {(req: RequestRecord) => boolean}
 */
function compileMatcher(matcher) {
  if (typeof matcher === "function") {
    return matcher;
  }
  if (matcher instanceof RegExp) {
    return (req) => matcher.test(`${req.method} ${req.url}`) || matcher.test(req.pathname);
  }
  if (typeof matcher === "string") {
    const trimmed = matcher.trim();
    const parts = trimmed.split(/\s+/);
    if (parts.length === 2) {
      const expectedMethod = parts[0].toUpperCase();
      const expectedTarget = parts[1];
      return (req) =>
        req.method === expectedMethod &&
        (expectedTarget.includes("?")
          ? `${req.pathname}${req.search}` === expectedTarget
          : req.pathname === expectedTarget);
    }
    return (req) =>
      trimmed.includes("?") ? `${req.pathname}${req.search}` === trimmed : req.pathname === trimmed;
  }
  throw new TypeError("Route matcher must be a string, RegExp, or function");
}

/**
 * Build a Fetch-compatible Response object from a RouteResponseSpec.
 *
 * @param {RouteResponseSpec} spec
 */
function buildResponse(spec) {
  const status = spec.status ?? 200;
  const headers = new Headers(spec.headers ?? {});
  if (spec.etag !== undefined && spec.etag !== null && !headers.has("etag")) {
    headers.set("etag", spec.etag);
  }
  const hasJsonBody =
    spec.body !== undefined && spec.body !== null && typeof spec.body !== "string";
  if (hasJsonBody && !headers.has("content-type")) {
    headers.set("content-type", "application/json");
  }
  const textPayload =
    spec.body === undefined || spec.body === null
      ? ""
      : typeof spec.body === "string"
        ? spec.body
        : JSON.stringify(spec.body);
  const response = {
    ok: status >= 200 && status < 300,
    status,
    statusText: status >= 200 && status < 300 ? "OK" : "Error",
    headers,
    async json() {
      if (spec.body === undefined || spec.body === null) {
        return null;
      }
      if (typeof spec.body === "string") {
        return JSON.parse(spec.body);
      }
      return spec.body;
    },
    async text() {
      return textPayload;
    },
    clone() {
      return buildResponse(spec);
    },
  };
  return response;
}

/**
 * Default Plane B upstream response when no custom per-route handler matched.
 *
 * @param {RequestRecord} req
 * @param {PlaneBState} planeB
 * @returns {RouteResponseSpec}
 */
function defaultPlaneBResponse(req, planeB) {
  if (planeB === "online") {
    return {
      status: 202,
      body: { refresh: "started", planeB: "online" },
    };
  }
  if (planeB === "degraded") {
    return {
      status: 503,
      body: {
        error: "Upstream is temporarily unavailable.",
        code: "github_unavailable",
        outcome: "github_unavailable",
      },
    };
  }
  if (planeB === "manual_offline") {
    return {
      status: 503,
      body: {
        error: "Metabrowser is in offline mode.",
        code: "manual_offline",
        outcome: "manual_offline",
      },
    };
  }
  const outcome = req.pathname === "/api/source/refresh" ? "origin_unavailable" : "network_error";
  return {
    status: 503,
    body: {
      error: "Upstream could not be reached.",
      code: outcome,
      outcome,
    },
  };
}

/**
 * Create a deterministic browserless two-plane connectivity test harness.
 *
 * @param {{
 *   nowMs?: number,
 *   planeA?: PlaneAState,
 *   planeB?: PlaneBState,
 *   onLine?: boolean,
 *   visibilityState?: VisibilityState,
 *   localLatencyMs?: number,
 *   upstreamLatencyMs?: number,
 *   planeATimeoutMs?: number | null,
 *   classifyRoute?: (method: string, url: string, body: unknown) => RequestPlane,
 *   maxTimerSteps?: number,
 * }} [options]
 */
function createConnectivityHarness(options = {}) {
  const startMs = options.nowMs ?? DEFAULT_START_MS;
  let wallNowMs = startMs;
  let monotonicNowMs = 0;

  /** @type {PlaneAState} */
  let planeA = "ok";
  /** @type {PlaneBState} */
  let planeB = "online";
  let onLine = options.onLine ?? true;
  /** @type {VisibilityState} */
  let visibilityState = "visible";
  let localLatencyMs = options.localLatencyMs ?? 0;
  let upstreamLatencyMs = options.upstreamLatencyMs ?? 0;
  const planeATimeoutMs = options.planeATimeoutMs ?? null;
  const routeClassifier = options.classifyRoute ?? classifyRoute;
  const maxTimerSteps = options.maxTimerSteps ?? DEFAULT_MAX_TIMER_STEPS;

  // Capture outer Node setImmediate so `settle()` stays independent of virtual timers.
  const hostSetImmediate = setImmediate;

  /**
   * @typedef {{
   *   id: number,
   *   seq: number,
   *   kind: "timeout" | "interval",
   *   at: number,
   *   delayMs: number,
   *   callback: Function,
   *   args: any[],
   *   tag: string | null,
   *   internal: boolean,
   * }} TimerEntry
   */

  /** @type {Map<number, TimerEntry>} */
  const timers = new Map();
  let nextTimerId = 1;
  let nextTimerSeq = 1;

  /**
   * @param {Function} callback
   * @param {number} delayMs
   * @param {{ kind: "timeout" | "interval", args?: any[], tag?: string | null, internal?: boolean }} meta
   */
  function addTimer(callback, delayMs, meta) {
    const rawDelay = Number(delayMs);
    const normalizedDelay = Number.isFinite(rawDelay) ? Math.max(0, rawDelay) : 0;
    const effectiveDelay =
      meta.kind === "interval" ? Math.max(1, normalizedDelay) : normalizedDelay;
    const id = nextTimerId;
    nextTimerId += 1;
    const seq = nextTimerSeq;
    nextTimerSeq += 1;
    timers.set(id, {
      id,
      seq,
      kind: meta.kind,
      at: monotonicNowMs + effectiveDelay,
      delayMs: effectiveDelay,
      callback,
      args: meta.args ?? [],
      tag: meta.tag ?? null,
      internal: meta.internal === true,
    });
    return id;
  }

  /**
   * @param {Function} callback
   * @param {number} [delayMs]
   * @param {...any} args
   */
  function virtualSetTimeout(callback, delayMs = 0, ...args) {
    return addTimer(callback, delayMs, { kind: "timeout", args });
  }

  /** @param {unknown} handle */
  function virtualClearTimeout(handle) {
    if (typeof handle === "number") {
      timers.delete(handle);
    }
  }

  /**
   * @param {Function} callback
   * @param {number} [intervalMs]
   * @param {...any} args
   */
  function virtualSetInterval(callback, intervalMs = 0, ...args) {
    return addTimer(callback, intervalMs, { kind: "interval", args });
  }

  /** @param {unknown} handle */
  function virtualClearInterval(handle) {
    if (typeof handle === "number") {
      timers.delete(handle);
    }
  }

  /**
   * Controller `deps.schedule(callback, delayMs, tag)` adapter: records *tag* without passing
   * it as a callback argument.
   *
   * @param {() => void} callback
   * @param {number} [delayMs]
   * @param {string | null} [tag]
   */
  function schedule(callback, delayMs = 0, tag = null) {
    return addTimer(callback, delayMs, { kind: "timeout", tag: tag ?? null });
  }

  /** @param {unknown} handle */
  function cancel(handle) {
    if (typeof handle === "number") {
      timers.delete(handle);
    }
  }

  /**
   * Drain microtasks and immediate turns deterministically.
   *
   * @param {number} [turns]
   */
  async function settle(turns = 16) {
    for (let turn = 0; turn < turns; turn += 1) {
      await new Promise((resolve) => hostSetImmediate(resolve));
    }
  }

  /** @param {TimerEntry} a @param {TimerEntry} b */
  function compareTimers(a, b) {
    return a.at !== b.at ? a.at - b.at : a.seq - b.seq;
  }

  /**
   * Advance the virtual clock by *ms* milliseconds, firing all due timers (both application
   * and internal deadline/latency timers) in exact `(at, seq)` timestamp order and draining
   * microtasks after each callback.
   *
   * @param {number} ms
   * @returns {Promise<{ nowMs: number, fired: number }>}
   */
  async function advance(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) {
      throw new RangeError(`advance(ms) requires a non-negative finite number, got ${ms}`);
    }
    const targetMono = monotonicNowMs + ms;
    let fired = 0;
    await settle();
    while (true) {
      /** @type {TimerEntry | null} */
      let next = null;
      for (const entry of timers.values()) {
        if (entry.at <= targetMono && (next === null || compareTimers(entry, next) < 0)) {
          next = entry;
        }
      }
      if (next === null) {
        break;
      }
      if (fired >= maxTimerSteps) {
        throw new Error(
          `Virtual clock exceeded maxTimerSteps (${maxTimerSteps}) while advancing ${ms}ms`,
        );
      }
      const stepDelta = Math.max(0, next.at - monotonicNowMs);
      monotonicNowMs += stepDelta;
      wallNowMs += stepDelta;
      if (next.kind === "interval") {
        next.at = monotonicNowMs + next.delayMs;
        next.seq = nextTimerSeq;
        nextTimerSeq += 1;
      } else {
        timers.delete(next.id);
      }
      fired += 1;
      next.callback(...next.args);
      await settle();
    }
    const remainder = Math.max(0, targetMono - monotonicNowMs);
    monotonicNowMs = targetMono;
    wallNowMs += remainder;
    await settle();
    return { nowMs: wallNowMs, fired };
  }

  /**
   * @param {{ includeInternal?: boolean }} [opts]
   */
  function pendingTimers(opts = {}) {
    const includeInternal = opts.includeInternal === true;
    return [...timers.values()]
      .filter((entry) => includeInternal || !entry.internal)
      .sort(compareTimers)
      .map((entry) => {
        const remainingMs = Math.max(0, entry.at - monotonicNowMs);
        return {
          id: entry.id,
          kind: entry.kind,
          delayMs: entry.delayMs,
          remainingMs,
          at: wallNowMs + remainingMs,
          monotonicAt: entry.at,
          tag: entry.tag,
        };
      });
  }

  /** Pending non-internal timer delays in scheduled order. */
  function timerDelays() {
    return pendingTimers().map((entry) => entry.delayMs);
  }

  // Virtual-clock AbortSignal proxy so `request-error.js`'s `AbortSignal.timeout(ms)` fires
  // deterministically during `advance(ms)` without polluting `timerDelays()`.
  const VirtualAbortSignal = new Proxy(AbortSignal, {
    get(target, prop, receiver) {
      if (prop === "timeout") {
        return (/** @type {number} */ timeoutMs) => {
          const controller = new AbortController();
          addTimer(
            () => {
              controller.abort(
                new DOMException("The operation was aborted due to timeout", "TimeoutError"),
              );
            },
            timeoutMs,
            { kind: "timeout", tag: "abort-timeout", internal: true },
          );
          return controller.signal;
        };
      }
      return Reflect.get(target, prop, receiver);
    },
  });

  const VirtualDate = createVirtualDate(() => wallNowMs);

  // ── Plane A / Plane B / Navigator / Visibility / Events ──────────────────

  /** @param {PlaneAState} state */
  function setPlaneA(state) {
    if (!PLANE_A_STATES.includes(state)) {
      throw new RangeError(`Unknown Plane A state: ${String(state)}`);
    }
    planeA = state;
  }

  /** @param {PlaneBState} state */
  function setPlaneB(state) {
    if (!PLANE_B_STATES.includes(state)) {
      throw new RangeError(`Unknown Plane B state: ${String(state)}`);
    }
    planeB = state;
  }

  /** @type {Array<{ target: "window" | "document", type: string, at: number, detail: Record<string, any> }>} */
  const eventLog = [];

  const windowBus = createEventBus((event) => {
    const { type, ...rest } = event;
    eventLog.push({ target: "window", type, at: wallNowMs, detail: rest });
  });

  const documentBus = createEventBus((event) => {
    const { type, ...rest } = event;
    eventLog.push({ target: "document", type, at: wallNowMs, detail: rest });
  });

  const navigatorObj = {
    get onLine() {
      return onLine;
    },
  };

  const documentObj = {
    get visibilityState() {
      return visibilityState;
    },
    get hidden() {
      return visibilityState === "hidden";
    },
    baseURI: "http://localhost/view/",
    cookie: "",
    body: { append() {} },
    head: { append() {} },
    documentElement: { getAttribute: () => null },
    createElement: () => ({
      addEventListener() {},
      removeEventListener() {},
      getAttribute: () => null,
      setAttribute() {},
      removeAttribute() {},
      dataset: {},
    }),
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: documentBus.addEventListener,
    removeEventListener: documentBus.removeEventListener,
    /** @param {string | Record<string, any>} event */
    dispatchEvent(event) {
      documentBus.dispatchEvent(event, {}, documentObj);
      return true;
    },
  };

  /**
   * Dispatch a synthetic event on `window` (`online`, `offline`, `focus`, `pagehide`,
   * `pageshow`, or any custom event).
   *
   * @param {string} type
   * @param {Record<string, any>} [init]
   */
  function dispatchWindowEvent(type, init = {}) {
    const payload =
      type === "pagehide" || type === "pageshow" ? { persisted: false, ...init } : { ...init };
    return windowBus.dispatchEvent(type, payload, null);
  }

  /**
   * Dispatch a synthetic event on `document` (e.g. `visibilitychange`).
   *
   * @param {string} type
   * @param {Record<string, any>} [init]
   */
  function dispatchDocumentEvent(type, init = {}) {
    return documentBus.dispatchEvent(type, { ...init }, documentObj);
  }

  /**
   * @param {boolean} value
   * @param {{ dispatch?: boolean }} [opts]
   */
  function setNavigatorOnLine(value, opts = {}) {
    onLine = Boolean(value);
    if (opts.dispatch === true) {
      dispatchWindowEvent(onLine ? "online" : "offline");
    }
  }

  /**
   * @param {VisibilityState} state
   * @param {{ dispatch?: boolean }} [opts]
   */
  function setVisibilityState(state, opts = {}) {
    if (!VISIBILITY_STATES.includes(state)) {
      throw new RangeError(`Unknown visibilityState: ${String(state)}`);
    }
    visibilityState = state;
    if (opts.dispatch === true) {
      dispatchDocumentEvent("visibilitychange");
    }
  }

  /**
   * Atomically update `navigator.onLine` and dispatch the matching `window` `"online"` or
   * `"offline"` event.
   *
   * @param {boolean} value
   */
  function transitionNavigatorOnline(value) {
    onLine = Boolean(value);
    return dispatchWindowEvent(onLine ? "online" : "offline");
  }

  /**
   * Atomically update `document.visibilityState` and dispatch `document` `"visibilitychange"`.
   *
   * @param {VisibilityState} state
   */
  function transitionVisibility(state) {
    setVisibilityState(state);
    return dispatchDocumentEvent("visibilitychange");
  }

  if (options.planeA !== undefined) {
    setPlaneA(options.planeA);
  }
  if (options.planeB !== undefined) {
    setPlaneB(options.planeB);
  }
  if (options.visibilityState !== undefined) {
    setVisibilityState(options.visibilityState);
  }

  // ── Synthetic EventSource Stub ───────────────────────────────────────────

  /** @type {SyntheticEventSource[]} */
  const eventSources = [];
  /** @type {Map<string, number>} */
  const createdPerUrl = new Map();
  const esCounts = {
    created: 0,
    open: 0,
    close: 0,
    reconnect: 0,
    error: 0,
    freeze: 0,
    heartbeat: 0,
  };

  class SyntheticEventSource {
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSED = 2;

    /**
     * @param {string | URL} url
     * @param {{ withCredentials?: boolean }} [init]
     */
    constructor(url, init = {}) {
      this.CONNECTING = 0;
      this.OPEN = 1;
      this.CLOSED = 2;
      this.url = String(url);
      this.withCredentials = Boolean(init?.withCredentials);
      this.id = eventSources.length + 1;
      /** @type {0 | 1 | 2} */
      this.readyState = 0;
      this.closed = false;
      this.frozen = false;
      /** @type {number | null} */
      this.openedAt = null;
      /** @type {number | null} */
      this.closedAt = null;
      /** @type {number | null} */
      this.lastEventAt = null;
      /** @type {((event: any) => void) | null} */
      this.onopen = null;
      /** @type {((event: any) => void) | null} */
      this.onmessage = null;
      /** @type {((event: any) => void) | null} */
      this.onerror = null;
      this._bus = createEventBus();
      this._everOpened = false;

      const priorCount = createdPerUrl.get(this.url) ?? 0;
      createdPerUrl.set(this.url, priorCount + 1);
      esCounts.created += 1;
      if (priorCount >= 1) {
        esCounts.reconnect += 1;
      }
      eventSources.push(this);
    }

    /**
     * @param {string} type
     * @param {Function} listener
     * @param {boolean | { once?: boolean, signal?: AbortSignal }} [opts]
     */
    addEventListener(type, listener, opts) {
      this._bus.addEventListener(type, listener, opts);
    }

    /**
     * @param {string} type
     * @param {Function} listener
     */
    removeEventListener(type, listener) {
      this._bus.removeEventListener(type, listener);
    }

    /** Transition stream to OPEN and notify `onopen` + `"open"` listeners. */
    open() {
      if (this.closed) {
        return false;
      }
      if (this._everOpened) {
        esCounts.reconnect += 1;
      }
      this._everOpened = true;
      this.readyState = 1;
      this.frozen = false;
      this.openedAt = wallNowMs;
      this.lastEventAt = wallNowMs;
      esCounts.open += 1;
      const event = { type: "open", target: this };
      this.onopen?.(event);
      this._bus.dispatchEvent(event);
      return true;
    }

    /**
     * Emit a named SSE event (or `"message"`). Returns `false` and drops delivery silently
     * when the stream is closed or frozen (half-open TCP socket).
     *
     * @param {string} eventName
     * @param {unknown} data
     * @param {{ lastEventId?: string, origin?: string }} [opts]
     */
    emit(eventName, data, opts = {}) {
      if (this.closed || this.frozen) {
        return false;
      }
      const serialized =
        typeof data === "string" ? data : data === undefined ? "" : JSON.stringify(data);
      this.lastEventAt = wallNowMs;
      const event = {
        type: eventName,
        data: serialized,
        lastEventId: opts.lastEventId ?? "",
        origin: opts.origin ?? "http://localhost",
        target: this,
      };
      if (eventName === "message") {
        this.onmessage?.(event);
      }
      this._bus.dispatchEvent(event);
      return true;
    }

    /**
     * Emit a named SSE `heartbeat` frame. Dropped silently if closed or frozen.
     *
     * @param {unknown} [payload]
     */
    emitHeartbeat(payload) {
      if (this.closed || this.frozen) {
        return false;
      }
      esCounts.heartbeat += 1;
      return this.emit("heartbeat", payload ?? { ts: wallNowMs });
    }

    /**
     * Simulate a silent half-open TCP socket: keeps `readyState === OPEN` without firing
     * `onerror`, while silently dropping all subsequent `emit()` and `emitHeartbeat()` frames.
     */
    freeze() {
      if (this.closed) {
        return false;
      }
      this.frozen = true;
      esCounts.freeze += 1;
      return true;
    }

    /** Resume event delivery on a frozen stream without reconnecting. */
    unfreeze() {
      if (this.closed) {
        return false;
      }
      this.frozen = false;
      return true;
    }

    /**
     * Emit an EventSource transport error (`readyState` transitions to `CONNECTING` unless
     * `permanent: true`, which transitions to `CLOSED`).
     *
     * @param {{ permanent?: boolean }} [opts]
     */
    error(opts = {}) {
      if (this.closed) {
        return false;
      }
      esCounts.error += 1;
      this.frozen = false;
      if (opts.permanent === true) {
        this.readyState = 2;
        this.closed = true;
        this.closedAt = wallNowMs;
        esCounts.close += 1;
      } else {
        this.readyState = 0;
      }
      const event = { type: "error", target: this };
      this.onerror?.(event);
      this._bus.dispatchEvent(event);
      return true;
    }

    /** Close the stream (idempotent). */
    close() {
      if (this.closed) {
        return;
      }
      this.closed = true;
      this.frozen = false;
      this.readyState = 2;
      this.closedAt = wallNowMs;
      esCounts.close += 1;
    }
  }

  function activeEventSources() {
    return eventSources.filter((stream) => !stream.closed);
  }

  /** @param {string} [urlPrefix] */
  function latestEventSource(urlPrefix) {
    for (let index = eventSources.length - 1; index >= 0; index -= 1) {
      const candidate = eventSources[index];
      if (!urlPrefix || candidate.url.startsWith(urlPrefix)) {
        return candidate;
      }
    }
    return null;
  }

  function eventSourceStats() {
    return Object.freeze({
      ...esCounts,
      active: activeEventSources().length,
    });
  }

  // ── Route-Aware Two-Plane Fetch Recorder ─────────────────────────────────

  /** @type {RequestRecord[]} */
  const allRecorded = [];
  /** @type {RequestRecord[]} */
  const untaken = [];
  let nextRequestId = 1;

  /**
   * @typedef {{
   *   match: (req: RequestRecord) => boolean,
   *   handler: (req: RequestRecord, harness: any) => RouteResponseSpec | Promise<RouteResponseSpec | undefined> | undefined,
   *   latencyMs: number | null,
   * }} RouteEntry
   */

  /** @type {RouteEntry[]} */
  const persistentHandlers = [];
  /** @type {Array<{ match: (req: RequestRecord) => boolean, specOrHandler: RouteResponseSpec | ((req: RequestRecord, harness: any) => RouteResponseSpec | Promise<RouteResponseSpec>), latencyMs: number | null }>} */
  const queuedHandlers = [];
  /** @type {Set<{ abort: (reason?: unknown) => void, release: (spec?: RouteResponseSpec) => void, record: RequestRecord }>} */
  const inFlight = new Set();

  /**
   * Register a persistent per-route handler. Latest registered match wins; returning
   * `undefined` falls through to earlier handlers or default two-plane behavior.
   *
   * @param {string | RegExp | ((req: RequestRecord) => boolean)} matcher
   * @param {(req: RequestRecord, harness: any) => RouteResponseSpec | Promise<RouteResponseSpec | undefined> | undefined} handler
   * @param {{ latencyMs?: number }} [opts]
   * @returns {() => void}
   */
  function onRoute(matcher, handler, opts = {}) {
    const entry = {
      match: compileMatcher(matcher),
      handler,
      latencyMs: opts.latencyMs ?? null,
    };
    persistentHandlers.push(entry);
    return () => {
      const idx = persistentHandlers.indexOf(entry);
      if (idx >= 0) {
        persistentHandlers.splice(idx, 1);
      }
    };
  }

  /**
   * Enqueue a one-shot FIFO answer (or Error / handler) for matching requests. Queued
   * answers take precedence over persistent `onRoute` handlers.
   *
   * @param {string | RegExp | ((req: RequestRecord) => boolean)} matcher
   * @param {RouteResponseSpec | Error | ((req: RequestRecord, harness: any) => RouteResponseSpec | Promise<RouteResponseSpec>)} answer
   * @param {{ latencyMs?: number }} [opts]
   */
  function enqueueRoute(matcher, answer, opts = {}) {
    const specOrHandler = answer instanceof Error ? { error: answer } : answer;
    queuedHandlers.push({
      match: compileMatcher(matcher),
      specOrHandler,
      latencyMs: opts.latencyMs ?? null,
    });
  }

  /**
   * Configure default simulated virtual-clock latency.
   *
   * @param {number | { localMs?: number, upstreamMs?: number }} config
   */
  function setLatency(config) {
    if (typeof config === "number") {
      localLatencyMs = Math.max(0, config);
      upstreamLatencyMs = Math.max(0, config);
      return;
    }
    if (config.localMs !== undefined) {
      localLatencyMs = Math.max(0, config.localMs);
    }
    if (config.upstreamMs !== undefined) {
      upstreamLatencyMs = Math.max(0, config.upstreamMs);
    }
  }

  /**
   * Wait *delayMs* on the virtual clock using an internal timer, rejecting immediately if
   * *signal* aborts first.
   *
   * @param {number} delayMs
   * @param {AbortSignal | undefined} signal
   */
  function waitVirtualDelay(delayMs, signal) {
    if (delayMs <= 0) {
      return Promise.resolve();
    }
    return new Promise((resolve, reject) => {
      if (signal?.aborted) {
        reject(signal.reason ?? new DOMException("The operation was aborted", "AbortError"));
        return;
      }
      const timerId = addTimer(
        () => {
          signal?.removeEventListener("abort", onAbort);
          resolve(undefined);
        },
        delayMs,
        { kind: "timeout", tag: "fetch-latency", internal: true },
      );
      function onAbort() {
        timers.delete(timerId);
        reject(signal?.reason ?? new DOMException("The operation was aborted", "AbortError"));
      }
      signal?.addEventListener("abort", onAbort, { once: true });
    });
  }

  /**
   * Match a request against queued handlers first (FIFO), then persistent handlers (LIFO).
   *
   * @param {RequestRecord} record
   * @returns {Promise<{ spec: RouteResponseSpec, latencyMs: number | null } | null>}
   */
  async function resolveRouteHandler(record) {
    for (let index = 0; index < queuedHandlers.length; index += 1) {
      const queued = queuedHandlers[index];
      if (queued.match(record)) {
        queuedHandlers.splice(index, 1);
        const spec =
          typeof queued.specOrHandler === "function"
            ? await queued.specOrHandler(record, harness)
            : queued.specOrHandler;
        return { spec, latencyMs: queued.latencyMs };
      }
    }
    for (let index = persistentHandlers.length - 1; index >= 0; index -= 1) {
      const entry = persistentHandlers[index];
      if (entry.match(record)) {
        const spec = await entry.handler(record, harness);
        if (spec !== undefined) {
          return { spec, latencyMs: entry.latencyMs };
        }
      }
    }
    return null;
  }

  /**
   * Route-aware Fetch implementation recording every request into `planeALocal` or
   * `planeBUpstream` and applying Plane A/Plane B fault rules and virtual-clock latency.
   *
   * @param {string | URL | Request} input
   * @param {RequestInit} [init]
   */
  async function virtualFetch(input, init = {}) {
    const isRequestObj = typeof Request !== "undefined" && input instanceof Request;
    const rawUrl = isRequestObj ? input.url : String(input);
    const parsedUrl = new URL(rawUrl, "http://localhost");
    const method = String(init.method ?? (isRequestObj ? input.method : "GET")).toUpperCase();
    const headers = normalizeHeaders(init.headers ?? (isRequestObj ? input.headers : undefined));
    const parsedBody = parseRequestBody(init.body);
    const signal = init.signal ?? (isRequestObj ? input.signal : undefined) ?? undefined;
    const plane = routeClassifier(method, `${parsedUrl.pathname}${parsedUrl.search}`, parsedBody);

    /** @type {RequestRecord} */
    const record = {
      id: nextRequestId,
      at: wallNowMs,
      method,
      url: `${parsedUrl.pathname}${parsedUrl.search}`,
      pathname: parsedUrl.pathname,
      search: parsedUrl.search,
      plane,
      planeA,
      planeB,
      headers,
      etag: headers["if-none-match"] ?? null,
      body: parsedBody,
      status: null,
      aborted: false,
      outcome: "pending",
      latencyMs: 0,
    };
    nextRequestId += 1;
    allRecorded.push(record);
    untaken.push(record);

    if (signal?.aborted) {
      record.aborted = true;
      record.outcome = "aborted";
      throw signal.reason ?? new DOMException("The operation was aborted", "AbortError");
    }

    const baseLatency = plane === "planeBUpstream" ? upstreamLatencyMs : localLatencyMs;

    // Plane A fault: browser cannot reach local/tunneled `metab` at all.
    if (planeA === "refused") {
      record.outcome = "plane_a_refused";
      record.latencyMs = baseLatency;
      if (baseLatency > 0) {
        try {
          await waitVirtualDelay(baseLatency, signal);
        } catch (error) {
          record.aborted = true;
          record.outcome = "aborted";
          throw error;
        }
      }
      throw new TypeError("Failed to fetch");
    }

    if (planeA === "timeout") {
      record.outcome = "plane_a_timeout";
      return new Promise((_resolve, reject) => {
        /** @type {number | null} */
        let fallbackTimer = null;
        const entry = {
          record,
          abort(/** @type {unknown} */ reason) {
            cleanup();
            record.aborted = true;
            reject(reason ?? new DOMException("The operation was aborted", "AbortError"));
          },
          release() {
            entry.abort(
              new DOMException("The operation was aborted due to timeout", "TimeoutError"),
            );
          },
        };
        function onAbort() {
          cleanup();
          record.aborted = true;
          reject(signal?.reason ?? new DOMException("The operation was aborted", "AbortError"));
        }
        function cleanup() {
          inFlight.delete(entry);
          signal?.removeEventListener("abort", onAbort);
          if (fallbackTimer !== null) {
            timers.delete(fallbackTimer);
            fallbackTimer = null;
          }
        }
        inFlight.add(entry);
        signal?.addEventListener("abort", onAbort, { once: true });
        if (planeATimeoutMs !== null && planeATimeoutMs >= 0) {
          fallbackTimer = addTimer(
            () => {
              cleanup();
              reject(new DOMException("The operation was aborted due to timeout", "TimeoutError"));
            },
            planeATimeoutMs,
            { kind: "timeout", tag: "plane-a-timeout", internal: true },
          );
        }
      });
    }

    // Plane A is "ok": resolve handler or default two-plane answer.
    const matched = await resolveRouteHandler(record);
    /** @type {RouteResponseSpec} */
    const spec =
      matched !== null
        ? matched.spec
        : plane === "planeBUpstream"
          ? defaultPlaneBResponse(record, planeB)
          : { status: 404, body: { error: `No scripted handler for ${method} ${record.url}` } };

    const effectiveLatency = spec.latencyMs ?? matched?.latencyMs ?? baseLatency;
    record.latencyMs = effectiveLatency;

    if (spec.hold === true) {
      return new Promise((resolve, reject) => {
        const entry = {
          record,
          abort(/** @type {unknown} */ reason) {
            cleanup();
            record.aborted = true;
            record.outcome = "aborted";
            reject(reason ?? new DOMException("The operation was aborted", "AbortError"));
          },
          release(/** @type {RouteResponseSpec | undefined} */ override) {
            cleanup();
            const finalSpec = override ?? { ...spec, hold: false };
            if (finalSpec.error) {
              record.outcome = "error";
              reject(finalSpec.error);
              return;
            }
            const response = finalizeSpec(record, finalSpec);
            resolve(response);
          },
        };
        function onAbort() {
          entry.abort(signal?.reason);
        }
        function cleanup() {
          inFlight.delete(entry);
          signal?.removeEventListener("abort", onAbort);
        }
        inFlight.add(entry);
        signal?.addEventListener("abort", onAbort, { once: true });
      });
    }

    if (effectiveLatency > 0) {
      try {
        await waitVirtualDelay(effectiveLatency, signal);
      } catch (error) {
        record.aborted = true;
        record.outcome = "aborted";
        throw error;
      }
    }

    if (signal?.aborted) {
      record.aborted = true;
      record.outcome = "aborted";
      throw signal.reason ?? new DOMException("The operation was aborted", "AbortError");
    }

    if (spec.error) {
      record.outcome = "error";
      throw spec.error;
    }

    return finalizeSpec(record, spec);
  }

  /**
   * @param {RequestRecord} record
   * @param {RouteResponseSpec} spec
   */
  function finalizeSpec(record, spec) {
    const isNotModified =
      spec.autoNotModified === true &&
      record.etag !== null &&
      spec.etag !== undefined &&
      spec.etag !== null &&
      record.etag === spec.etag;
    const effective = isNotModified
      ? { status: 304, etag: spec.etag, headers: spec.headers, body: null }
      : spec;
    const response = buildResponse(effective);
    record.status = response.status;
    record.outcome = "ok";
    return response;
  }

  /**
   * Adapter matching the `deps.request(method, route, options)` contract used by
   * `source-freshness.js`, `pull-page.js`, `pulls-panel.js`, and `stack-page.js`, routed
   * directly through `virtualFetch` so all Plane A/Plane B recording and faults apply.
   *
   * @param {string} method
   * @param {string} route
   * @param {{ etag?: string | null, body?: unknown, signal?: AbortSignal }} [reqOptions]
   * @returns {Promise<{ status: number, etag: string | null, body: any }>}
   */
  async function controllerRequest(method, route, reqOptions = {}) {
    /** @type {Record<string, string>} */
    const headers = { Accept: "application/json" };
    if (reqOptions.etag) {
      headers["If-None-Match"] = reqOptions.etag;
    }
    /** @type {RequestInit} */
    const init = {
      method,
      headers,
      signal: reqOptions.signal,
    };
    if (reqOptions.body !== undefined) {
      headers["content-type"] = "application/json";
      init.body = JSON.stringify(reqOptions.body);
    }
    const response = await virtualFetch(route, init);
    const body = response.status === 304 ? null : await response.json();
    return {
      status: response.status,
      etag: response.headers.get("etag"),
      body,
    };
  }

  /** Return and clear requests recorded since the previous `takeRequests()` call. */
  function takeRequests() {
    return untaken.splice(0);
  }

  /** Non-destructive snapshot of requests recorded since the previous `takeRequests()`. */
  function peekRequests() {
    return [...untaken];
  }

  /** Non-destructive snapshot of all requests recorded since harness creation / reset. */
  function allRequests() {
    return [...allRecorded];
  }

  function requestsByPlane() {
    return {
      planeALocal: allRecorded.filter((req) => req.plane === "planeALocal"),
      planeBUpstream: allRecorded.filter((req) => req.plane === "planeBUpstream"),
    };
  }

  /**
   * Count recorded Plane B upstream requests (cumulative since creation or `resetRequests()`).
   *
   * @param {(req: RequestRecord) => boolean} [predicate]
   */
  function upstreamCount(predicate) {
    let count = 0;
    for (const req of allRecorded) {
      if (req.plane === "planeBUpstream" && (!predicate || predicate(req))) {
        count += 1;
      }
    }
    return count;
  }

  /**
   * Count recorded Plane A local requests (cumulative since creation or `resetRequests()`).
   *
   * @param {(req: RequestRecord) => boolean} [predicate]
   */
  function localCount(predicate) {
    let count = 0;
    for (const req of allRecorded) {
      if (req.plane === "planeALocal" && (!predicate || predicate(req))) {
        count += 1;
      }
    }
    return count;
  }

  function resetRequests() {
    allRecorded.length = 0;
    untaken.length = 0;
  }

  /** @param {unknown} [reason] */
  function abortInFlight(reason) {
    const active = [...inFlight];
    for (const entry of active) {
      entry.abort(reason);
    }
    return active.length;
  }

  /** @param {RouteResponseSpec} [override] */
  function releaseHeld(override) {
    const active = [...inFlight];
    for (const entry of active) {
      entry.release(override);
    }
    return active.length;
  }

  // ── Production VM Context & Loader Helpers ───────────────────────────────

  class VirtualNode {}
  class VirtualElement extends VirtualNode {}
  class VirtualHTMLElement extends VirtualElement {}

  /**
   * Create a VM context pre-wired to this harness's virtual clock, fetch recorder,
   * EventSource stub, AbortSignal.timeout, Date, navigator, document, and window events.
   *
   * @param {Record<string, any>} [overrides]
   */
  function createBrowserContext(overrides = {}) {
    const ctx = {
      AbortController,
      AbortSignal: VirtualAbortSignal,
      Array,
      atob,
      btoa,
      clearInterval: virtualClearInterval,
      clearTimeout: virtualClearTimeout,
      console,
      CustomEvent: class VirtualCustomEvent {
        /** @param {string} type @param {{ detail?: unknown }} [init] */
        constructor(type, init = {}) {
          this.type = type;
          this.detail = init?.detail;
        }
      },
      Date: VirtualDate,
      DOMException,
      Element: VirtualElement,
      encodeURIComponent,
      Error,
      Event: class VirtualEvent {
        /** @param {string} type */
        constructor(type) {
          this.type = type;
        }
      },
      EventSource: SyntheticEventSource,
      EventTarget,
      fetch: virtualFetch,
      Headers,
      HTMLElement: VirtualHTMLElement,
      JSON,
      Map,
      Math,
      METABROWSER_SETTINGS: {
        STATUS_REQUEST_TIMEOUT_MS: 10_000,
        SYNTAX_HIGHLIGHT_MAX_BYTES: 512 * 1024,
        SYNTAX_LANGUAGE_BY_BASENAME: {},
        SYNTAX_LANGUAGE_BY_EXTENSION: {},
      },
      navigator: navigatorObj,
      Node: VirtualNode,
      Number,
      Object,
      performance: { now: () => monotonicNowMs },
      Promise,
      Request,
      Set,
      setInterval: virtualSetInterval,
      setTimeout: virtualSetTimeout,
      String,
      TextDecoder,
      TextEncoder,
      TypeError,
      Uint8Array,
      URL,
      URLSearchParams,
      document: documentObj,
      location: {
        origin: "http://localhost",
        pathname: "/view/",
        href: "http://localhost/view/",
        search: "",
        hash: "",
        assign() {},
        reload() {},
      },
      addEventListener: windowBus.addEventListener,
      removeEventListener: windowBus.removeEventListener,
      /** @param {string | Record<string, any>} event */
      dispatchEvent(event) {
        windowBus.dispatchEvent(event);
        return true;
      },
      ...overrides,
    };
    if (!("window" in overrides)) {
      ctx.window = ctx;
    }
    if (!("globalThis" in overrides)) {
      ctx.globalThis = ctx;
    }
    return vm.createContext(ctx);
  }

  /**
   * Load the unmodified `static/request-error.js` + `builtin_plugins/github/operational-requests.js`
   * bound to this harness's virtual-clock `AbortSignal`.
   */
  async function loadOperationalRequests() {
    const ctx = createBrowserContext();
    loadProductionScript("static/request-error.js", ctx);
    const errors = ctx.MetabrowserRequestErrors;
    const mod = await loadProductionModule("builtin_plugins/github/operational-requests.js");
    const requests = mod.createOperationalRequests(errors);
    return { errors, requests };
  }

  /** @type {Array<() => void>} */
  const disposers = [];

  /** @param {() => void} fn */
  function onDispose(fn) {
    disposers.push(fn);
  }

  /** Run any registered cleanup callbacks (such as `loadProductionSdkStack` window restoration). */
  function dispose() {
    while (disposers.length > 0) {
      const fn = disposers.pop();
      fn?.();
    }
  }

  const harness = {
    // Virtual clock
    nowMs: () => wallNowMs,
    setNowMs(/** @type {number} */ ms) {
      if (typeof ms !== "number" || !Number.isFinite(ms)) {
        throw new RangeError(`setNowMs(ms) requires a finite number, got ${ms}`);
      }
      wallNowMs = ms;
    },
    jumpWallClock(/** @type {number} */ deltaMs) {
      if (typeof deltaMs !== "number" || !Number.isFinite(deltaMs)) {
        throw new RangeError(`jumpWallClock(deltaMs) requires a finite number, got ${deltaMs}`);
      }
      wallNowMs += deltaMs;
      return wallNowMs;
    },
    performanceNow: () => monotonicNowMs,
    setTimeout: virtualSetTimeout,
    clearTimeout: virtualClearTimeout,
    setInterval: virtualSetInterval,
    clearInterval: virtualClearInterval,
    schedule,
    cancel,
    advance,
    settle,
    timerDelays,
    pendingTimers,
    AbortSignal: VirtualAbortSignal,
    Date: VirtualDate,

    // Two-plane & browser controls
    getPlaneA: () => planeA,
    setPlaneA,
    getPlaneB: () => planeB,
    setPlaneB,
    navigator: navigatorObj,
    document: documentObj,
    isOnline: () => onLine,
    setNavigatorOnLine,
    transitionNavigatorOnline,
    isVisible: () => visibilityState === "visible",
    getVisibilityState: () => visibilityState,
    setVisibilityState,
    transitionVisibility,
    dispatchWindowEvent,
    dispatchDocumentEvent,
    events: () => [...eventLog],
    connectivity: () => Object.freeze({ planeA, planeB, onLine, visibilityState }),

    // Synthetic EventSource
    EventSource: SyntheticEventSource,
    eventSources,
    activeEventSources,
    latestEventSource,
    eventSourceStats,

    // Route-aware fetch recorder & scripted handlers
    fetch: virtualFetch,
    request: controllerRequest,
    onRoute,
    enqueueRoute,
    setLatency,
    takeRequests,
    peekRequests,
    allRequests,
    requestsByPlane,
    upstreamCount,
    localCount,
    inFlightCount: () => inFlight.size,
    abortInFlight,
    releaseHeld,
    resetRequests,

    // Production script & module loaders
    createBrowserContext,
    loadProductionScript(/** @type {string} */ relPath, /** @type {Record<string, any>} */ ctx) {
      return loadProductionScript(relPath, ctx ?? createBrowserContext());
    },
    loadProductionModule,
    loadOperationalRequests,
    onDispose,
    dispose,
  };

  return harness;
}

// ── Baseline CLI Self-Test Suite ─────────────────────────────────────────────

/** Read and parse a committed JSON recording from `tests/fixtures/`. */
function loadFixture(name) {
  return JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, name), "utf8"));
}

/** Expand `same_as` references in `github-pull-page-responses.json`, matching its session. */
function loadPullPageFixture() {
  const recorded = loadFixture("github-pull-page-responses.json");
  const listedWhenObserved = (field, value) => {
    if (field !== "status" || value === null || typeof value !== "object" || !value.checks) {
      return value;
    }
    if (value.same_as !== undefined) {
      return value;
    }
    const checks = { ...value.checks };
    if (!("listed_at" in checks)) {
      checks.listed_at = value.observed_at;
    }
    if (!("moved_at" in checks)) {
      checks.moved_at = null;
    }
    return { ...value, checks };
  };
  for (const answer of Object.values(recorded)) {
    for (const envelope of [answer.body, answer.body?.pull]) {
      for (const field of ["record", "status", "readiness", "checks"]) {
        const holder = envelope?.[field]?.same_as;
        if (holder !== undefined) {
          const { same_as: _held, ...own } = envelope[field];
          const held = listedWhenObserved(field, recorded[holder].body[field]);
          const value = { ...held };
          if (held.checks?.listed_at !== undefined && held.checks.listed_at === held.observed_at) {
            value.checks = { ...held.checks, listed_at: own.observed_at ?? held.observed_at };
          }
          for (const [key, part] of Object.entries(own)) {
            const [outer, inner] = key.split(".");
            value[outer] = inner === undefined ? part : { ...value[outer], [inner]: part };
          }
          envelope[field] = value;
        } else if (envelope?.[field] !== undefined) {
          envelope[field] = listedWhenObserved(field, envelope[field]);
        }
      }
    }
  }
  return recorded;
}

/** Expand stringified rows and `same_as` references in the pulls-panel fixture files. */
function loadPullsPanelFixture() {
  const recorded = Object.assign(
    {},
    ...[
      "github-pulls-panel-responses.json",
      "github-pulls-failures-responses.json",
      "github-pulls-catalog-window-responses.json",
      "github-pulls-catalog-prefix-responses.json",
    ].map((name) => loadFixture(name)),
  );
  const heldRows = (rows) =>
    Array.isArray(rows)
      ? rows.map((row) => JSON.parse(row))
      : [rows.same_as].flat().flatMap((holder) => heldRows(recorded[holder].body.rows));
  const answers = Object.values(recorded).filter((answer) => answer.body?.rows !== undefined);
  const whole = answers.map((answer) => heldRows(answer.body.rows));
  for (const [index, answer] of answers.entries()) {
    answer.body.rows = whole[index];
    if (answer.body.facets && typeof answer.body.facets.same_as === "string") {
      answer.body.facets = recorded[answer.body.facets.same_as].body.facets;
    }
  }
  return recorded;
}

/**
 * Load the full production SDK view-helper stack via `loadProductionScript` and mirror its
 * public runtimes and browser globals onto `globalThis.window` so unmodified ESM GitHub
 * plugin modules run with real production codecs, outcome policies, and harness event/DOM
 * hooks.
 *
 * Returns the VM context with an idempotent `dispose()` method (also registered on
 * `harness.dispose()`) that restores the prior `globalThis.window` property descriptor.
 * Pure ESM controllers execute in Node's main realm (where bare `Date`, `setTimeout`, and
 * `fetch` resolve on `globalThis`, not `globalThis.window`), so ESM controllers should still
 * receive virtual clock and fetch functions via `deps`.
 *
 * @param {ReturnType<typeof createConnectivityHarness>} harness
 */
function loadProductionSdkStack(harness) {
  const priorWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  const ctx = harness.createBrowserContext();
  for (const relPath of [
    "static/request-error.js",
    "static/formatters.js",
    "static/git-path.js",
    "static/inventory-scope.js",
    "static/resource-context.js",
    "static/view-state.js",
    "static/navigation.js",
    "static/plugin-sdk.js",
    "static/filter-controls.js",
    "static/menus.js",
    "static/plugin-sdk-views.js",
  ]) {
    loadProductionScript(relPath, ctx);
  }
  globalThis.window = {
    MetabrowserGitPath: ctx.MetabrowserGitPath,
    MetabrowserNavigationRoute: ctx.MetabrowserNavigationRoute,
    metabrowser: {
      ...ctx.metabrowser,
      shortCommit: ctx.MetabrowserFormatters.shortCommit,
      errors: ctx.MetabrowserRequestErrors,
    },
    navigator: ctx.navigator,
    document: ctx.document,
    addEventListener: ctx.addEventListener,
    removeEventListener: ctx.removeEventListener,
    dispatchEvent: ctx.dispatchEvent,
    setTimeout: ctx.setTimeout,
    clearTimeout: ctx.clearTimeout,
    setInterval: ctx.setInterval,
    clearInterval: ctx.clearInterval,
    Date: ctx.Date,
    fetch: ctx.fetch,
    AbortSignal: ctx.AbortSignal,
    EventSource: ctx.EventSource,
    performance: ctx.performance,
    location: ctx.location,
  };
  let disposed = false;
  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    if (priorWindow === undefined) {
      delete globalThis.window;
    } else {
      Object.defineProperty(globalThis, "window", priorWindow);
    }
  }
  ctx.dispose = dispose;
  harness.onDispose?.(dispose);
  return ctx;
}

/** Scenario 1: virtual clock, two-plane classification, latency, events, and EventSource. */
async function scenarioHarnessPrimitives() {
  const harness = createConnectivityHarness({ nowMs: DEFAULT_START_MS });

  // 1. Virtual clock ordering across setTimeout + setInterval + clearInterval + sleep/wake jump.
  /** @type {string[]} */
  const order = [];
  harness.setTimeout(() => order.push(`t250@${harness.nowMs() - DEFAULT_START_MS}`), 250);
  const cancelledId = harness.setTimeout(() => order.push("cancelled"), 150);
  harness.clearTimeout(cancelledId);
  let ticks = 0;
  const intervalId = harness.setInterval(() => {
    ticks += 1;
    order.push(`tick${ticks}@${harness.nowMs() - DEFAULT_START_MS}`);
    if (ticks === 2) {
      harness.clearInterval(intervalId);
    }
  }, 100);
  assert.deepEqual(harness.timerDelays(), [100, 250]);
  await harness.advance(300);
  assert.deepEqual(order, ["tick1@100", "tick2@200", "t250@250"]);
  assert.deepEqual(harness.timerDelays(), []);
  harness.jumpWallClock(60_000);
  assert.equal(harness.nowMs(), DEFAULT_START_MS + 60_300);
  assert.equal(harness.performanceNow(), 300);

  // Sleep/wake wall-clock jump (1 hour) must NOT rewind Date.now(), corrupt performanceNow(),
  // or storm-fire pending timeouts/intervals because browser timers follow the monotonic clock.
  const preJumpWall = harness.nowMs();
  const preJumpMono = harness.performanceNow();
  let wakeTimeoutFired = 0;
  let wakeIntervalTicks = 0;
  /** @type {number[]} */
  const callbackWalls = [];
  const wakeTimeoutId = harness.setTimeout(() => {
    wakeTimeoutFired += 1;
    callbackWalls.push(harness.nowMs());
  }, 30_000);
  const wakeIntervalId = harness.setInterval(() => {
    wakeIntervalTicks += 1;
    callbackWalls.push(harness.nowMs());
  }, 1_000);
  harness.jumpWallClock(3_600_000);
  assert.equal(harness.nowMs(), preJumpWall + 3_600_000);
  assert.equal(harness.performanceNow(), preJumpMono);
  assert.deepEqual(
    harness.pendingTimers().map((entry) => entry.remainingMs),
    [1_000, 30_000],
  );
  const wakeAdvance = await harness.advance(100);
  assert.equal(wakeAdvance.fired, 0, "100ms advance after 1h wall jump must not fire timers");
  assert.equal(wakeTimeoutFired, 0);
  assert.equal(wakeIntervalTicks, 0);
  assert.equal(harness.nowMs(), preJumpWall + 3_600_100);
  assert.equal(harness.performanceNow(), preJumpMono + 100);

  // Reaching 1,000ms monotonic fires the 1s interval once (never 3,600 times) without rewinding.
  await harness.advance(900);
  assert.equal(wakeIntervalTicks, 1);
  assert.equal(wakeTimeoutFired, 0);
  assert.deepEqual(callbackWalls, [preJumpWall + 3_601_000]);
  assert.equal(harness.nowMs(), preJumpWall + 3_601_000);
  assert.equal(harness.performanceNow(), preJumpMono + 1_000);
  harness.clearInterval(wakeIntervalId);
  harness.clearTimeout(wakeTimeoutId);
  assert.deepEqual(harness.timerDelays(), []);

  // 2. Two-plane route classification.
  const localCases = [
    ["GET", "/api/file?path=README.md", null],
    ["GET", "/api/tree?depth=2", null],
    ["GET", "/api/git/pulse?window=30d", null],
    ["GET", "/api/plugin/github/pull?number=7", null],
    ["GET", "/api/plugin/github/pulls?state=all", null],
    ["GET", "/api/plugin/github/issues-prefetch", null],
    ["GET", "/api/plugin/diff/comparison?left=a&right=b", null],
    ["GET", "/api/updates", null],
    ["GET", "/api/plugin/github/pull-timeline?number=7", null],
    ["POST", "/api/plugin/github/issue-timeline", { number: 12, cached_only: true }],
  ];
  for (const [method, url, body] of localCases) {
    assert.equal(
      classifyRoute(String(method), String(url), body),
      "planeALocal",
      `${method} ${url} should classify as planeALocal`,
    );
  }
  const upstreamCases = [
    ["POST", "/api/source/refresh", {}],
    ["POST", "/api/plugin/github/pull-refresh", { number: 7 }],
    ["POST", "/api/plugin/github/pulls-refresh", {}],
    ["POST", "/api/plugin/github/activity-refresh", {}],
    ["POST", "/api/plugin/github/pull-timeline-refresh", { number: 7 }],
    ["POST", "/api/plugin/github/issue-timeline", { number: 12 }],
    ["POST", "/api/plugin/github/issues-prefetch", { numbers: [12] }],
  ];
  for (const [method, url, body] of upstreamCases) {
    assert.equal(
      classifyRoute(String(method), String(url), body),
      "planeBUpstream",
      `${method} ${url} should classify as planeBUpstream`,
    );
  }

  // 3. Independent Plane A/Plane B controls + virtual-clock latency simulation.
  assert.throws(() => harness.setPlaneA(/** @type {any} */ ("bogus")), RangeError);
  assert.throws(() => harness.setPlaneB(/** @type {any} */ ("bogus")), RangeError);
  assert.throws(() => harness.setVisibilityState(/** @type {any} */ ("bogus")), RangeError);

  harness.setLatency({ localMs: 15, upstreamMs: 50 });
  harness.onRoute("GET /api/file", () => ({ status: 200, body: { path: "README.md" } }));

  // Plane B online default upstream response (202 started) and degraded (503 github_unavailable).
  const onlineUpstreamPromise = harness.fetch("/api/source/refresh", {
    method: "POST",
    body: JSON.stringify({}),
  });
  await harness.advance(50);
  const onlineUpstreamRes = await onlineUpstreamPromise;
  assert.equal(onlineUpstreamRes.status, 202);
  assert.equal((await onlineUpstreamRes.json()).planeB, "online");

  harness.setPlaneB("degraded");
  const degradedPromise = harness.fetch("/api/plugin/github/pull-refresh", {
    method: "POST",
    body: JSON.stringify({ number: 7 }),
  });
  await harness.advance(50);
  const degradedRes = await degradedPromise;
  assert.equal(degradedRes.status, 503);
  assert.equal((await degradedRes.json()).outcome, "github_unavailable");

  harness.setPlaneB("offline");
  const localReadPromise = harness.fetch("/api/file?path=README.md");
  const upstreamWritePromise = harness.fetch("/api/source/refresh", {
    method: "POST",
    body: JSON.stringify({}),
  });
  await harness.advance(15);
  const localRes = await localReadPromise;
  assert.equal(localRes.status, 200, "Plane A local read succeeds while Plane B is offline");
  await harness.advance(35);
  const upstreamRes = await upstreamWritePromise;
  assert.equal(upstreamRes.status, 503);
  assert.equal((await upstreamRes.json()).outcome, "origin_unavailable");

  harness.setPlaneB("manual_offline");
  const manualPromise = harness.fetch("/api/plugin/github/pulls-refresh", {
    method: "POST",
    body: "{}",
  });
  await harness.advance(50);
  const manualRes = await manualPromise;
  assert.equal(manualRes.status, 503);
  assert.equal((await manualRes.json()).code, "manual_offline");

  // Plane A refused rejects even local reads; Plane A timeout hangs until AbortSignal.timeout.
  harness.setLatency(0);
  harness.setPlaneA("refused");
  await assert.rejects(() => harness.fetch("/api/file?path=README.md"), /Failed to fetch/);

  harness.setPlaneA("timeout");
  const timedOutSignal = harness.AbortSignal.timeout(500);
  const hungPromise = harness.fetch("/api/tree?depth=1", { signal: timedOutSignal });
  // Attach rejection handler before advancing so Node never sees an unhandled rejection.
  const hungOutcome = hungPromise.then(
    () => ({ rejected: false, name: "" }),
    (error) => ({ rejected: true, name: error.name }),
  );
  assert.equal(harness.inFlightCount(), 1);
  assert.deepEqual(harness.timerDelays(), [], "internal timeout timers stay out of timerDelays");
  await harness.advance(500);
  assert.deepEqual(await hungOutcome, { rejected: true, name: "TimeoutError" });
  assert.equal(harness.inFlightCount(), 0);
  harness.setPlaneA("ok");

  // 4. Navigator/visibility toggles and synthetic window/document events.
  /** @type {string[]} */
  const seenEvents = [];
  const ctx = harness.createBrowserContext();
  for (const name of ["online", "offline", "focus", "pagehide", "pageshow"]) {
    ctx.addEventListener(name, (/** @type {any} */ ev) =>
      seenEvents.push(
        name === "pagehide" || name === "pageshow" ? `${name}:${Boolean(ev.persisted)}` : name,
      ),
    );
  }
  ctx.document.addEventListener("visibilitychange", () =>
    seenEvents.push(`vis:${ctx.document.visibilityState}`),
  );
  harness.transitionNavigatorOnline(false);
  assert.equal(harness.navigator.onLine, false);
  harness.transitionVisibility("hidden");
  assert.equal(harness.document.visibilityState, "hidden");
  harness.dispatchWindowEvent("pagehide", { persisted: true });
  harness.dispatchWindowEvent("pageshow", { persisted: true });
  harness.transitionVisibility("visible");
  harness.dispatchWindowEvent("focus");
  harness.transitionNavigatorOnline(true);
  assert.deepEqual(seenEvents, [
    "offline",
    "vis:hidden",
    "pagehide:true",
    "pageshow:true",
    "vis:visible",
    "focus",
    "online",
  ]);

  // 5. Synthetic EventSource stub: open, emit, emitHeartbeat, freeze (silent half-open), error, reconnect.
  /** @type {string[]} */
  const sseLog = [];
  const es1 = new harness.EventSource("/api/events");
  es1.onopen = () => sseLog.push("es1:open");
  es1.onerror = () => sseLog.push("es1:error");
  es1.addEventListener("fs.snapshot", (/** @type {any} */ ev) => sseLog.push(`snap:${ev.data}`));
  es1.addEventListener("heartbeat", () => sseLog.push("hb"));
  assert.equal(es1.open(), true);
  assert.equal(es1.emit("fs.snapshot", { entries: 3 }), true);
  assert.equal(es1.emitHeartbeat(), true);
  assert.equal(es1.freeze(), true);
  assert.equal(es1.readyState, 1, "frozen half-open socket stays OPEN without firing onerror");
  assert.equal(es1.emit("fs.change", { ops: [] }), false, "frozen socket drops frames silently");
  assert.equal(es1.emitHeartbeat(), false, "frozen socket drops heartbeats silently");
  es1.close();
  const es2 = new harness.EventSource("/api/events");
  es2.open();
  es2.error();
  assert.equal(es2.readyState, 0);
  es2.close();
  const stats = harness.eventSourceStats();
  assert.deepEqual(stats, {
    created: 2,
    open: 2,
    close: 2,
    reconnect: 1,
    error: 1,
    freeze: 1,
    heartbeat: 1,
    active: 0,
  });
  assert.deepEqual(sseLog, ["es1:open", 'snap:{"entries":3}', "hb"]);

  const taken = harness.takeRequests();
  assert.equal(taken.length, 7);
  assert.equal(harness.takeRequests().length, 0);
  assert.equal(harness.localCount(), 3);
  assert.equal(harness.upstreamCount(), 4);

  return {
    name: "harness_primitives_and_two_plane_routing",
    passed: true,
    modules: [],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      eventSourceStats: stats,
      eventsDispatched: seenEvents.length,
    },
  };
}

/** Scenario 2: `static/source-freshness.js` across online refresh, Plane B offline, Plane A refusal/timeout, and recovery. */
async function scenarioSourceFreshness() {
  const recorded = loadFixture("source-freshness-responses.json");
  const nowMs = Date.parse("2026-09-23T12:05:00Z");
  const harness = createConnectivityHarness({ nowMs });
  const ctx = harness.createBrowserContext();
  loadProductionScript("static/request-error.js", ctx);
  loadProductionScript("static/formatters.js", ctx);
  loadProductionScript("static/source-freshness.js", ctx);

  const freshness = ctx.MetabrowserSourceFreshness;
  const operations = ctx.MetabrowserRequestErrors;

  const baseStatus = {
    ...recorded.stale,
    probe_every_s: null,
  };
  let currentStatus = baseStatus;
  let currentTag = '"s1"';
  /** @type {any[]} */
  const paints = [];
  let reloads = 0;

  harness.onRoute("GET /api/source/status", () => ({
    status: 200,
    etag: currentTag,
    body: currentStatus,
    autoNotModified: true,
  }));
  harness.enqueueRoute("POST /api/source/refresh", {
    status: 202,
    body: {
      ...recorded.refresh_started,
      status: { ...recorded.refresh_started.status, probe_every_s: null },
    },
  });

  const controller = freshness.createController(
    {
      operations,
      timeoutMs: 10_000,
      request: harness.request,
      schedule: harness.schedule,
      cancel: harness.cancel,
      now: harness.nowMs,
      isVisible: harness.isVisible,
      render: (/** @type {any} */ model) => paints.push(model),
      reload: () => {
        reloads += 1;
      },
      navigate() {},
      address: () => "/view/",
    },
    { shown: { pin: baseStatus.pin, ref: baseStatus.ref } },
  );

  // 1. Online stale open triggers one status read + one upstream refresh, polls fast (1s).
  await controller.start();
  await harness.settle();
  assert.deepEqual(harness.timerDelays(), [freshness.FAST_POLL_MS]);
  assert.equal(harness.localCount(), 1);
  assert.equal(harness.upstreamCount(), 1);

  // 2. Refresh completes (mirror unchanged commit on same pin) -> slow poll (30s) + 304.
  currentStatus = {
    ...recorded.commit_page,
    pin: baseStatus.pin,
    latest: baseStatus.pin,
    ref: baseStatus.ref,
    probe_every_s: null,
  };
  currentTag = '"s2"';
  await harness.advance(freshness.FAST_POLL_MS);
  assert.deepEqual(harness.timerDelays(), [freshness.SLOW_POLL_MS]);
  await harness.advance(freshness.SLOW_POLL_MS);
  assert.equal(harness.allRequests().at(-1)?.status, 304);

  // 3. Plane B offline: reader triggers refresh -> fails with origin_unavailable, stays quiet on subsequent slow polls.
  harness.setPlaneB("offline");
  harness.enqueueRoute("POST /api/source/refresh", {
    status: 202,
    body: {
      ...recorded.unreachable_started,
      status: {
        ...recorded.unreachable_started.status,
        pin: baseStatus.pin,
        latest: baseStatus.pin,
        ref: baseStatus.ref,
        probe_every_s: null,
      },
    },
  });
  await controller.requestRefresh();
  await harness.settle();
  assert.deepEqual(harness.timerDelays(), [freshness.FAST_POLL_MS]);
  currentStatus = {
    ...recorded.unreachable_after,
    pin: baseStatus.pin,
    latest: baseStatus.pin,
    ref: baseStatus.ref,
    probe_every_s: null,
  };
  currentTag = '"s3"';
  await harness.advance(freshness.FAST_POLL_MS);
  // Tier 1: ambient mirror refresh failure is suppressed from the inline footer while cached
  // content stays visible, and reported through the Cloud Status health provider instead.
  assert.equal(paints.at(-1)?.visible, false);
  assert.deepEqual(
    { ...controller.health() },
    {
      id: "source-freshness",
      level: "offline",
      summary: "The origin could not be read.",
      last_ok_at: currentStatus.last_fetch_at,
      refreshing: false,
      dependsOnRemote: true,
    },
  );
  const upstreamBeforeSlowPoll = harness.upstreamCount();
  await harness.advance(freshness.SLOW_POLL_MS);
  assert.equal(
    harness.upstreamCount(),
    upstreamBeforeSlowPoll,
    "failed refresh does not re-POST on slow poll",
  );

  // 4. Plane A refused: poll backs off to SLOW_POLL_MS (never 1s error loop!).
  harness.setPlaneA("refused");
  await harness.advance(freshness.SLOW_POLL_MS);
  assert.equal(paints.at(-1)?.error, "The server did not answer.");
  assert.deepEqual(harness.timerDelays(), [freshness.SLOW_POLL_MS]);

  // 5. Plane A timeout: virtual AbortSignal.timeout fires at 10s and backs off to SLOW_POLL_MS.
  harness.setPlaneA("timeout");
  await harness.advance(freshness.SLOW_POLL_MS);
  assert.equal(harness.inFlightCount(), 1);
  await harness.advance(10_000);
  assert.equal(harness.inFlightCount(), 0);
  assert.equal(paints.at(-1)?.error, "The server did not answer.");
  assert.deepEqual(harness.timerDelays(), [freshness.SLOW_POLL_MS]);

  // 6. Hidden pauses polling; returning visible with Plane A + Plane B restored clears error.
  harness.transitionVisibility("hidden");
  controller.onVisibilityChange();
  assert.deepEqual(harness.timerDelays(), []);
  harness.setPlaneA("ok");
  harness.setPlaneB("online");
  currentStatus = {
    ...recorded.commit_page,
    pin: baseStatus.pin,
    latest: baseStatus.pin,
    ref: baseStatus.ref,
    probe_every_s: null,
  };
  currentTag = '"s4"';
  harness.transitionVisibility("visible");
  controller.onVisibilityChange();
  await harness.settle();
  assert.equal(paints.at(-1)?.error, null);
  assert.deepEqual(harness.timerDelays(), [freshness.SLOW_POLL_MS]);
  assert.equal(reloads, 0);

  controller.dispose();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "source_freshness_online_offline_reconnect",
    passed: true,
    modules: ["static/request-error.js", "static/formatters.js", "static/source-freshness.js"],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      paints: paints.length,
    },
  };
}

/** Scenario 3: `static/navigation.js` `createPageConnections` (with synthetic EventSource) + `createRootSummaryRefresh` backoff. */
async function scenarioNavigation() {
  const harness = createConnectivityHarness();
  const ctx = harness.createBrowserContext();
  loadProductionScript("static/navigation.js", ctx);
  const nav = ctx.MetabrowserNavigationRoute;

  // 1. Page connections park & resume EventSource across pagehide/pageshow, plus freeze detection.
  /** @type {InstanceType<typeof harness.EventSource> | null} */
  let activeStream = null;
  const openStream = () => {
    activeStream = new harness.EventSource("/api/events");
    activeStream.open();
  };
  openStream();
  const connections = nav.createPageConnections({
    connections: [
      () => {
        if (!activeStream || activeStream.closed) {
          return null;
        }
        activeStream.close();
        activeStream = null;
        return () => openStream();
      },
    ],
    rebuild() {},
    teardown() {
      activeStream?.close();
      activeStream = null;
    },
  });
  ctx.addEventListener("pagehide", (/** @type {any} */ ev) =>
    connections.hidden(Boolean(ev.persisted)),
  );
  ctx.addEventListener("pageshow", (/** @type {any} */ ev) =>
    connections.shown(Boolean(ev.persisted)),
  );

  harness.dispatchWindowEvent("pagehide", { persisted: true });
  assert.equal(connections.suspended(), true);
  assert.equal(connections.parked(), 1);
  assert.equal(harness.activeEventSources().length, 0);

  harness.dispatchWindowEvent("pageshow", { persisted: true });
  assert.equal(connections.suspended(), false);
  assert.equal(harness.activeEventSources().length, 1);
  assert.equal(harness.eventSourceStats().reconnect, 1);
  const resumedStream = harness.latestEventSource("/api/events");
  assert.ok(resumedStream);
  assert.equal(resumedStream.emitHeartbeat(), true);
  resumedStream.freeze();
  assert.equal(resumedStream.emitHeartbeat(), false);
  resumedStream.close();

  // 2. Root summary refresh exponential backoff under Plane A refusal, pause when hidden, and recovery.
  harness.onRoute("GET /api/tree", () => ({ status: 200, body: { summary: { files: 10 } } }));
  const summary = nav.createRootSummaryRefresh({
    fetchSummary: async () => {
      try {
        const res = await harness.fetch("/api/tree?depth=0&summary=1");
        return res.ok;
      } catch {
        return false;
      }
    },
    wanted: harness.isVisible,
    now: harness.nowMs,
    setTimer: harness.setTimeout,
    debounceMs: 50,
    minIntervalMs: 1000,
    costFactor: 2,
    maxIntervalMs: 16_000,
  });

  summary.request();
  assert.deepEqual(harness.timerDelays(), [50]);
  await harness.advance(50);
  assert.equal(summary.state().failures, 0);
  assert.equal(harness.localCount(), 1);

  // Plane A goes down: failures back off exponentially (2000ms, then 4000ms).
  harness.setPlaneA("refused");
  summary.request();
  await harness.advance(1000);
  assert.equal(summary.state().failures, 1);
  assert.deepEqual(harness.timerDelays(), [2000]);
  await harness.advance(2000);
  assert.equal(summary.state().failures, 2);
  assert.deepEqual(harness.timerDelays(), [4000]);

  // Hide page before retry fires -> stays stale without firing; recover when visible + Plane A ok.
  harness.transitionVisibility("hidden");
  await harness.advance(4000);
  assert.equal(summary.state().failures, 2);
  assert.equal(summary.state().stale, true);
  harness.setPlaneA("ok");
  harness.transitionVisibility("visible");
  summary.resume();
  await harness.advance(50);
  assert.equal(summary.state().failures, 0);
  assert.equal(summary.state().stale, false);

  return {
    name: "navigation_connections_and_root_summary_backoff",
    passed: true,
    modules: ["static/navigation.js"],
    metrics: {
      reconnects: harness.eventSourceStats().reconnect,
      localCount: harness.localCount(),
      finalFailures: summary.state().failures,
    },
  };
}

/** Scenario 4: `static/refresh-plan.js` continues local parts when upstream `source` fails offline. */
async function scenarioRefreshPlan() {
  const harness = createConnectivityHarness({ planeB: "offline" });
  const ctx = harness.createBrowserContext();
  loadProductionScript("static/refresh-plan.js", ctx);
  const refreshPlan = ctx.MetabrowserRefreshPlan;

  harness.onRoute("GET /api/tree", () => ({ status: 200, body: { tree: [] } }));
  harness.onRoute("GET /api/git/log", () => ({ status: 200, body: { commits: [] } }));

  /** @type {string[]} */
  const trace = [];
  const plan = refreshPlan.createPlan({
    shown: (/** @type {string} */ id) =>
      refreshPlan.isShown(id, { front: "pulls", owner: "pull-request" }),
    waiting: (/** @type {boolean} */ on) => trace.push(on ? "waiting:on" : "waiting:off"),
    failed: (/** @type {string} */ id, /** @type {any} */ err) =>
      trace.push(`failed:${id}:${err.message}`),
  });

  plan.provide("source", async () => {
    const res = await harness.fetch("/api/source/refresh", { method: "POST", body: "{}" });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
  });
  plan.provide("page", async () => {
    trace.push("run:page");
  });
  plan.provide("pulls", async () => {
    trace.push("run:pulls");
  });
  plan.provide("files", async () => {
    const res = await harness.fetch("/api/tree?depth=2");
    assert.equal(res.status, 200);
    trace.push("run:files");
  });
  plan.provide("git", async () => {
    const res = await harness.fetch("/api/git/log?limit=10");
    assert.equal(res.status, 200);
    trace.push("run:git");
  });

  const pressed = plan.press();
  assert.equal(plan.waiting(), true);
  assert.equal(await plan.press(), false, "concurrent press while waiting is ignored");
  assert.equal(await pressed, true);
  assert.equal(plan.waiting(), false);
  assert.deepEqual(trace, [
    "waiting:on",
    "failed:source:HTTP 503",
    "run:page",
    "run:pulls",
    "waiting:off",
    "run:files",
    "run:git",
  ]);
  assert.equal(harness.upstreamCount(), 1);
  assert.equal(harness.localCount(), 2);

  return {
    name: "refresh_plan_partial_failure_resilience",
    passed: true,
    modules: ["static/refresh-plan.js"],
    metrics: {
      upstreamCount: harness.upstreamCount(),
      localCount: harness.localCount(),
      traceSteps: trace.length,
    },
  };
}

/** Scenario 5: `builtin_plugins/github/pull-page.js` online, Plane B offline cached read, and Plane A recovery. */
async function scenarioGithubPullPage() {
  const recorded = loadPullPageFixture();
  const harness = createConnectivityHarness({ nowMs: Date.parse("2026-09-17T12:00:30Z") });
  const sdk = loadProductionSdkStack(harness);
  const { errors } = await harness.loadOperationalRequests();
  const pullPage = await loadProductionModule("builtin_plugins/github/pull-page.js");

  let pullAnswer = recorded.current;
  /** @type {any[]} */
  const paints = [];
  /** @type {string[]} */
  const markdownParts = [];

  harness.onRoute("GET /api/plugin/github/pull", () => ({
    status: pullAnswer.status,
    etag: pullAnswer.etag,
    body: pullAnswer.body,
    autoNotModified: true,
  }));
  harness.onRoute("GET /api/plugin/github/pull-markdown", () => ({
    status: recorded["markdown body"].status,
    etag: recorded["markdown body"].etag,
    body: recorded["markdown body"].body,
  }));

  const controller = pullPage.createPullController(
    {
      errors,
      request: harness.request,
      schedule: harness.schedule,
      cancel: harness.cancel,
      now: harness.nowMs,
      isVisible: harness.isVisible,
      formatHold: (/** @type {number} */ liftMs, /** @type {number} */ nowMs) =>
        pullPage.holdLiftText(liftMs, nowMs, "en-US", "UTC"),
      render: (/** @type {any} */ model) => paints.push(model),
      renderMarkdown: (/** @type {string} */ part) => markdownParts.push(part),
      navigate() {},
      switchPin: async () => ({ ok: true }),
    },
    { number: 7, tab: "" },
  );

  // 1. Online load serves pull request 7 + Markdown over Plane A local; schedules initial ask (500ms) + slow poll (30s).
  await controller.start();
  await harness.settle();
  assert.equal(paints.at(-1)?.status, "current");
  assert.deepEqual(harness.timerDelays(), [pullPage.REFRESH_ASK_MS, pullPage.SLOW_POLL_MS]);
  controller.requestMarkdown("body");
  await harness.settle();
  assert.deepEqual(markdownParts, ["body"]);
  assert.equal(harness.upstreamCount(), 0);

  // 2. Plane B goes offline while PR is stale: refresh ask fires after 500ms, cached PR stays visible with failure notice.
  harness.setPlaneB("offline");
  pullAnswer = recorded.stale;
  harness.enqueueRoute("POST /api/plugin/github/pull-refresh", {
    status: recorded.refresh_again.status,
    body: recorded.refresh_again.body,
  });
  await harness.advance(pullPage.REFRESH_ASK_MS);
  assert.equal(harness.upstreamCount(), 1);
  pullAnswer = {
    status: 200,
    etag: '"failed-7"',
    body: {
      ...recorded.stale.body,
      refreshing: false,
      last_refresh: recorded.failed.body.last_refresh,
    },
  };
  await harness.advance(pullPage.FAST_POLL_MS);
  assert.equal(paints.at(-1)?.status, "stale");
  assert.ok(paints.at(-1)?.pull !== null, "cached PR stays rendered while Plane B is offline");
  assert.equal(paints.at(-1)?.failure, "Could not reach GitHub.");

  // 3. Plane A goes down then recovers on visibility restore.
  harness.setPlaneA("refused");
  await harness.advance(pullPage.SLOW_POLL_MS);
  harness.setPlaneA("ok");
  harness.setPlaneB("online");
  pullAnswer = recorded.refreshed;
  harness.transitionVisibility("hidden");
  controller.onVisibilityChange();
  assert.deepEqual(harness.timerDelays(), []);
  harness.transitionVisibility("visible");
  controller.onVisibilityChange();
  await harness.settle();
  assert.equal(paints.at(-1)?.status, "current");
  assert.equal(paints.at(-1)?.failure, null);

  controller.dispose();
  sdk.dispose();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "github_pull_page_two_plane_lifecycle",
    passed: true,
    modules: ["builtin_plugins/github/pull-page.js"],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      markdownPartsRendered: markdownParts.length,
    },
  };
}

/** Scenario 6: `builtin_plugins/github/pulls-panel.js` browses cached catalog offline and recovers on reconnect. */
async function scenarioGithubPullsPanel() {
  const recorded = loadPullsPanelFixture();
  const harness = createConnectivityHarness({ nowMs: Date.parse("2026-09-17T12:00:30Z") });
  const sdk = loadProductionSdkStack(harness);
  const { requests } = await harness.loadOperationalRequests();
  const panel = await loadProductionModule("builtin_plugins/github/pulls-panel.js");

  /** @type {any} */
  let lastModel = null;
  let paints = 0;

  harness.onRoute("POST /api/plugin/github/pulls-prefetch", () => ({
    status: 200,
    body: { prefetch: "not_due" },
  }));
  harness.onRoute("GET /api/plugin/github/pulls", (req) => {
    const params = new URL(req.url, "http://localhost").searchParams;
    if (params.get("after")) {
      return {
        status: recorded.more_window.status,
        etag: recorded.more_window.etag,
        body: recorded.more_window.body,
      };
    }
    if (params.get("state") === "open") {
      return {
        status: recorded.open_current.status,
        etag: recorded.open_current.etag,
        body: recorded.open_current.body,
      };
    }
    const source =
      harness.getPlaneB() === "offline" ? recorded["failed network_error"] : recorded.current;
    return {
      status: source.status,
      etag: source.etag,
      body: source.body,
      autoNotModified: true,
    };
  });

  const controller = panel.createPullsController(
    {
      requests,
      request: harness.request,
      schedule: harness.schedule,
      cancel: harness.cancel,
      now: harness.nowMs,
      isVisible: harness.isVisible,
      formatTime: (/** @type {string} */ iso) => new Date(iso).toISOString(),
      formatCount: (/** @type {number} */ n) => n.toLocaleString("en-US"),
      render: (/** @type {any} */ model) => {
        lastModel = model;
        paints += 1;
      },
      markCurrent() {},
      markAnchor() {},
      reveal() {},
      open() {},
      filterChanged() {},
    },
    { filter: "all", current: null },
  );

  // 1. Online cached load renders all 102 cached rows strictly over Plane A local.
  await controller.start({ shown: true });
  await harness.settle();
  assert.equal(controller.snapshot().rows, 102);
  assert.equal(lastModel?.connection?.state, "connected");

  // 2. Plane B goes offline: returning to the tab polls GET pulls and routes network_error
  // to the Cloud Status health provider (suppressing the inline banner over cached rows)
  // while cached rows remain filterable locally.
  harness.setPlaneB("offline");
  controller.onVisibilityChange();
  await harness.settle();
  assert.equal(lastModel?.connection?.state, "paused");
  assert.equal(lastModel?.operation, null);
  assert.deepEqual(controller.health(), {
    id: "github-pulls",
    level: "offline",
    summary: "Could not reach GitHub.",
    last_ok_at: recorded["failed network_error"].body.fetched_at,
    refreshing: false,
    reset_at: null,
    dependsOnRemote: true,
  });
  const upstreamBeforeFilter = harness.upstreamCount();
  controller.setFilter("open");
  await harness.settle();
  assert.ok(controller.snapshot().rows > 0, "cached Open filter still loads locally offline");
  assert.equal(
    harness.upstreamCount(),
    upstreamBeforeFilter,
    "filtering cached list offline sends zero upstream POSTs",
  );

  // 3. Reconnect: Plane B online + explicit refresh posts to pulls-refresh and recovers.
  harness.setPlaneB("online");
  harness.enqueueRoute("POST /api/plugin/github/pulls-refresh", {
    status: recorded.refresh_started.status,
    body: recorded.refresh_started.body,
  });
  controller.setFilter("all");
  await harness.settle();
  await controller.refresh();
  await harness.settle();
  assert.ok(
    harness.upstreamCount((req) => req.pathname === "/api/plugin/github/pulls-refresh") >= 1,
    "explicit refresh triggers Plane B pulls-refresh",
  );

  controller.dispose();
  sdk.dispose();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "github_pulls_panel_cached_offline_and_recovery",
    passed: true,
    modules: ["builtin_plugins/github/pulls-panel.js"],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      paints,
    },
  };
}

/** Scenario 7: `builtin_plugins/github/stack-page.js` pending -> current -> Plane A outage -> 304 recovery. */
async function scenarioGithubStackPage() {
  const recorded = loadFixture("github-stack-responses.json");
  const harness = createConnectivityHarness({ nowMs: Date.parse("2026-09-17T12:00:00Z") });
  const sdk = loadProductionSdkStack(harness);
  const { requests } = await harness.loadOperationalRequests();
  const stackPage = await loadProductionModule("builtin_plugins/github/stack-page.js");

  let body = stackPage.NO_BODY;
  /** @type {Array<{ state: string | null, error: string | null, action: string }>} */
  const rendered = [];

  harness.enqueueRoute("GET /api/plugin/github/stack", {
    status: 200,
    etag: '"stack-pending"',
    body: recorded.pending,
  });
  harness.onRoute("GET /api/plugin/github/stack", () => ({
    status: 200,
    etag: '"stack-current"',
    body: recorded.current,
    autoNotModified: true,
  }));
  harness.onRoute("POST /api/plugin/github/pull-refresh", () => ({
    status: 202,
    body: { refresh: "started" },
  }));

  const controller = stackPage.createStackController(
    {
      requests,
      request: harness.request,
      schedule: harness.schedule,
      cancel: harness.cancel,
      now: harness.nowMs,
      isVisible: harness.isVisible,
      since: () => body.drawn?.key ?? null,
      render(/** @type {any} */ model) {
        const action = stackPage.answerAction(body, model.envelope, model.failed);
        body = stackPage.bodyAnswered(body, model.envelope, model.failed);
        rendered.push({
          state: model.envelope?.state ?? null,
          error: model.error,
          action,
        });
      },
    },
    { number: 70 },
  );

  // 1. Pending stack asks for missing members over Plane B upstream, then becomes current.
  await controller.start();
  await harness.settle();
  assert.equal(rendered.at(-1)?.state, "pending");
  assert.ok(harness.upstreamCount() >= 1, "pending stack members requested via pull-refresh");
  await harness.advance(1000);
  assert.equal(rendered.at(-1)?.state, "current");
  assert.equal(body.drawn?.key, recorded.current.comparison.key);

  // 2. Plane A goes down: drawn comparison stays intact while error notice is recorded.
  harness.setPlaneA("refused");
  const nextDelay = harness.timerDelays()[0];
  assert.ok(nextDelay !== undefined);
  await harness.advance(nextDelay);
  assert.equal(body.drawn?.key, recorded.current.comparison.key);
  assert.ok(rendered.at(-1)?.error !== null);

  // 3. Plane A returns: 304 clears the transient error without losing drawn state.
  harness.setPlaneA("ok");
  const recoverDelay = harness.timerDelays()[0];
  assert.ok(recoverDelay !== undefined);
  await harness.advance(recoverDelay);
  assert.equal(rendered.at(-1)?.error, null);
  assert.equal(body.drawn?.key, recorded.current.comparison.key);

  controller.dispose();
  sdk.dispose();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "github_stack_page_pending_and_plane_a_recovery",
    passed: true,
    modules: ["builtin_plugins/github/stack-page.js"],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      renders: rendered.length,
    },
  };
}

/** Scenario 8: `static/plugin-sdk-views.js` object store projections & refresh outcome policies across Plane B offline -> online. */
async function scenarioSdkViewsProjections() {
  const harness = createConnectivityHarness({ planeB: "offline" });
  const ctx = loadProductionSdkStack(harness);
  const mb = ctx.metabrowser;
  const { createObjectStore, registerPulseProjections } = ctx.MetabrowserObjectStore;

  // Verify shared refresh-outcome policy classifications.
  assert.equal(mb.refreshOutcomePolicy("network_error")?.text, "Could not reach GitHub.");
  assert.equal(mb.shouldPauseRefreshWatch("network_error"), false);
  assert.equal(mb.shouldPauseRefreshWatch("github_unavailable"), false);
  assert.equal(mb.shouldPauseRefreshWatch("gh_missing"), true);

  let metadataState = {
    state: "stale",
    reason: null,
    freshness: "stale",
    source: "https://github.com/octo/demo",
    revision: "meta-rev-1",
    refreshing: false,
    last_refresh: { outcome: "network_error", at: "2026-12-25T11:55:00Z" },
    repository: {
      type: "repository",
      id: "root",
      href: "/view/",
      title: "octo/demo",
      url: "https://github.com/octo/demo",
      standing: {
        stars: 1200,
        forks: 80,
        watchers: 40,
        visibility: "public",
        releases_total: 2,
      },
    },
    releases: [],
  };

  harness.onRoute("GET /api/git/pulse", () => ({
    status: 200,
    body: {
      is_repo: true,
      generation: "pulse-gen-1",
      scope: "default",
      window: "30d",
      default_branch: "main",
      served_ref: "main",
      shallow: false,
      progress: { state: "ready", commits_scanned: 42, truncated: false },
      totals: { commits_default: 42, commits_all: 48, commits_window: 14 },
      cadence: { unit: "day", buckets: [] },
      by_weekday: [0, 0, 0, 0, 0, 0, 0],
      active_branches: [],
      top_contributors: [],
    },
  }));
  harness.onRoute("GET /api/plugin/github/repo-metadata", () => ({
    status: 200,
    body: metadataState,
  }));
  harness.onRoute("POST /api/plugin/github/repo-metadata-refresh", () => {
    if (harness.getPlaneB() !== "online") {
      return {
        status: 503,
        body: { error: "Could not reach GitHub.", code: "network_error" },
      };
    }
    metadataState = { ...metadataState, refreshing: true };
    return {
      status: 202,
      body: { refresh: "started", repo_metadata: metadataState },
    };
  });

  const store = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
  });
  registerPulseProjections(store, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
  });

  // 1. While Plane B is offline, local `git-pulse` succeeds at full speed and cached standing renders.
  const pulse = store.projection({
    name: "git-pulse",
    params: { scope: "default", window: "30d" },
  });
  const meta = store.projection({ name: "repo-metadata" });
  await harness.settle();
  assert.equal(pulse.freshness(), "current");
  assert.equal(pulse.get()?.totals?.commits_default, 42);
  assert.equal(meta.get()?.repository?.standing?.stars, 1200);

  // 2. Plane B returns online: explicit retry triggers POST repo-metadata-refresh and polls to settled.
  harness.setPlaneB("online");
  const refreshPromise = meta.refresh({ retry: true });
  await harness.settle();
  assert.ok(
    harness.upstreamCount((req) => req.pathname === "/api/plugin/github/repo-metadata-refresh") >=
      1,
  );
  metadataState = {
    ...metadataState,
    state: "current",
    freshness: "current",
    refreshing: false,
    revision: "meta-rev-2",
    last_refresh: { outcome: "succeeded", at: "2026-12-25T12:00:05Z" },
    repository: {
      ...metadataState.repository,
      standing: { ...metadataState.repository.standing, stars: 1205 },
    },
  };
  await harness.advance(250);
  await refreshPromise;
  assert.equal(meta.freshness(), "current");
  assert.equal(meta.get()?.repository?.standing?.stars, 1205);

  pulse.release();
  meta.release();
  ctx.dispose();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "sdk_views_object_store_and_outcome_policies",
    passed: true,
    modules: ["static/plugin-sdk-views.js"],
    metrics: {
      localCount: harness.localCount(),
      upstreamCount: harness.upstreamCount(),
      starsAfterReconnect: meta.get()?.repository?.standing?.stars,
    },
  };
}

/** Scenario 9: Browser shell offline resilience invariants (`R1`, `R16`, `R17`, `R19`, `R20`, `R33`). */
async function scenarioShellOfflineResilienceInvariants() {
  const appSource = fs.readFileSync(resolveProductionPath("static/app.js"), "utf8");
  const liftAppFn = (/** @type {string} */ name) => {
    const match = appSource.match(
      new RegExp(`^(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?^\\}`, "m"),
    );
    assert.ok(match, `expected to extract ${name} from app.js`);
    return match[0];
  };

  // ── R1: failTree targets #tab-files (never #tree-content) and preserves mounted rows on refresh ──
  {
    const harness = createConnectivityHarness({ planeA: "refused" });
    const tabFiles = {
      id: "tab-files",
      innerHTML: "",
      hasRows: false,
      querySelector(/** @type {string} */ sel) {
        return sel === ".tree-item" && this.hasRows ? { className: "tree-item" } : null;
      },
    };
    const tabPulls = { id: "tab-pulls", innerHTML: '<div class="pulls-row">#7</div>' };
    const tabGit = { id: "tab-git", innerHTML: '<div class="git-row">abc1234</div>' };
    const treeContent = {
      id: "tree-content",
      get innerHTML() {
        return `${tabFiles.innerHTML}${tabPulls.innerHTML}${tabGit.innerHTML}`;
      },
      set innerHTML(_value) {
        throw new Error("R1 violation: failTree must never overwrite #tree-content");
      },
    };
    const nodes = new Map([
      ["tree-content", treeContent],
      ["tab-files", tabFiles],
      ["tab-pulls", tabPulls],
      ["tab-git", tabGit],
    ]);
    const ctx = vm.createContext({
      console: { warn() {}, error() {}, log() {} },
      document: { getElementById: (/** @type {string} */ id) => nodes.get(id) ?? null },
      fetch: harness.fetch,
      _perf: { measureAsync: (_name, fn) => fn() },
      _rootTreeRequestsInFlight: 0,
      filesPanelUsesGroupedSource: () => false,
      renderInitialTreeRows() {},
      treeUrl: () => "/api/tree",
    });
    vm.runInContext(liftAppFn("loadTree"), ctx, { filename: "app.js:loadTree" });

    // Cold load failure: writes exact error into #tab-files only; sibling tabs survive.
    await ctx.loadTree();
    assert.ok(
      tabFiles.innerHTML.includes("Could not load files. Reload the page to try again."),
      "R1: cold load failure renders exact copy in #tab-files",
    );
    assert.equal(tabPulls.innerHTML, '<div class="pulls-row">#7</div>', "R1: #tab-pulls intact");
    assert.equal(tabGit.innerHTML, '<div class="git-row">abc1234</div>', "R1: #tab-git intact");

    // Mounted refresh failure (`reconcileMountedRoot: true`) with rendered rows preserves DOM.
    tabFiles.innerHTML = '<div class="tree-item" data-path="README.md">README.md</div>';
    tabFiles.hasRows = true;
    await ctx.loadTree({ reconcileMountedRoot: true });
    assert.equal(
      tabFiles.innerHTML,
      '<div class="tree-item" data-path="README.md">README.md</div>',
      "R1: mounted refresh failure preserves rendered rows",
    );
  }

  // ── R16: rereadFiles marks fileNeedsRevalidate (skips git_revision) & unreachable keeps cached ──
  {
    const harness = createConnectivityHarness();
    const ctx = harness.createBrowserContext();
    loadProductionScript("static/navigation.js", ctx);
    const nav = ctx.MetabrowserNavigationRoute;

    // 1. Working-tree rereadFiles preserves fileCache and marks keys in fileNeedsRevalidate.
    const fileCache = new Map([["README.md", { kind: "markdown", path: "README.md" }]]);
    const reval = nav.createFileRevalidationTracker(32);
    const rereadCtx = vm.createContext({
      window: { METABROWSER_SOURCE_KIND: "filesystem" },
      document: { getElementById: () => ({ dataset: { activeView: "source" } }) },
      subtreeCache: { clear() {} },
      fileCache,
      fileNeedsRevalidate: reval,
      loadTree: () => Promise.resolve(),
      filesPanelUsesRecentSource: () => false,
      loadRecent() {},
      currentRecentFilterCursor: () => ({}),
      previewPane: { snapshot: () => ({ owner: "file", path: "README.md" }) },
      selectFile: () => Promise.resolve(),
    });
    vm.runInContext(`${liftAppFn("isGitRevisionSource")}\n${liftAppFn("rereadFiles")}`, rereadCtx, {
      filename: "app.js:rereadFiles",
    });
    await rereadCtx.rereadFiles();
    assert.equal(fileCache.has("README.md"), true, "R16: fileCache kept intact across rereadFiles");
    assert.equal(reval.has("README.md"), true, "R16: working-tree file marked for revalidation");

    // 2. Pinned git_revision skips file revalidation on unchanged commit.
    const gitReval = nav.createFileRevalidationTracker(32);
    rereadCtx.window.METABROWSER_SOURCE_KIND = "git_revision";
    rereadCtx.fileNeedsRevalidate = gitReval;
    await rereadCtx.rereadFiles();
    assert.equal(fileCache.has("README.md"), true, "R16: git_revision keeps fileCache");
    assert.equal(
      gitReval.has("README.md"),
      false,
      "R16: git_revision skips revalidating immutable cached file",
    );

    // 3. settleFileSelectionFailure keeps cached preview when unreachable instead of wiping with error.
    const pane = nav.createPreviewPaneLifecycle();
    const claim = pane.claim("file", { folder: false, path: "README.md" });
    let kept = 0;
    let showedError = 0;
    let markedReval = 0;
    const outcome = nav.settleFileSelectionFailure({
      cached: true,
      claim,
      error: nav.requestFailure(new TypeError("Failed to fetch")),
      isCurrent: () => true,
      markForRevalidation: () => {
        markedReval += 1;
      },
      pane,
      path: "README.md",
      keepCached: () => {
        kept += 1;
      },
      showError: () => {
        showedError += 1;
      },
    });
    assert.equal(outcome.status, "unreachable");
    assert.equal(kept, 1, "R16: unreachable cached file invokes keepCached");
    assert.equal(showedError, 0, "R16: unreachable cached file never wipes pane with showError");
    assert.equal(markedReval, 1, "R16: cached file marked for revalidation on reconnect");
    assert.equal(pane.reconnected()?.path, "README.md", "R16: reconnect retries revalidation");

    // 4. app.js claimPreview clears preview.dataset.stale, and selectFile keepCached awaits
    //    renderFile before endPreviewNavigation and honors preferredViewId view-tab switches.
    const previewEl = {
      dataset: /** @type {Record<string, string>} */ ({
        stale: "true",
        renderedPath: "README.md",
        activeView: "rendered",
      }),
      innerHTML: "",
      classList: { remove() {} },
      hasAttribute: () => false,
      removeAttribute() {},
    };
    /** @type {string[]} */
    const lifecycleOrder = [];
    /** @type {Array<{ path: string, viewId: string | undefined }>} */
    const renderCalls = [];
    /** @type {((painted: boolean) => void) | null} */
    let resolveRender = null;
    const appFileCache = new Map([
      ["README.md", { kind: "markdown", path: "README.md" }],
      ["other.md", { kind: "markdown", path: "other.md" }],
    ]);
    const appReval = nav.createFileRevalidationTracker(32);
    appReval.add("README.md");
    appReval.add("other.md");
    const appCtx = vm.createContext({
      window: {
        MetabrowserNavigationRoute: nav,
        MetabrowserGitPanel: null,
        METABROWSER_REPOSITORY_CONTEXT: null,
      },
      document: {
        getElementById: (/** @type {string} */ id) => (id === "preview-pane" ? previewEl : null),
      },
      location: { pathname: "/view/README.md" },
      AbortController,
      setTimeout: harness.setTimeout,
      clearTimeout: harness.clearTimeout,
      _perf: { measureAsync: (_name, fn) => fn() },
      previewPane: nav.createPreviewPaneLifecycle(),
      navigationController: {
        current: () => ({ path: "README.md" }),
        canonicalizePath() {},
      },
      pullPageHost: null,
      issuePageHost: null,
      retainedPullPageDispose: null,
      filePreviewClaim: 0,
      currentPath: "README.md",
      loadingIndicatorTimer: null,
      LOADING_INDICATOR_DELAY_MS: 120,
      selectFileAbortController: null,
      pendingFileSelection: null,
      fileCache: appFileCache,
      fileETags: new Map(),
      fileNeedsRevalidate: appReval,
      activeFiles: new Set(),
      ETAG_REVALIDATE_MAX: 32,
      cancelPendingFilePreviewStage() {},
      closeLiveStream() {},
      resetTextChunkGrowth() {},
      beginPreviewNavigation: () => true,
      endPreviewNavigation: () => {
        lifecycleOrder.push("endPreviewNavigation");
      },
      settleHoverPrefetchForSelection: async () => {},
      beginViewCompositionLoad: () => Promise.resolve({ status: "ready", value: {} }),
      disposeActivePluginViews() {},
      getSurfaceStore: () => null,
      activePreviewRoot: (/** @type {any} */ p) => p,
      mountUnmanagedPreviewHost: (/** @type {any} */ p, /** @type {any} */ html) => {
        p.innerHTML = html;
        return p;
      },
      stopFolderHeaderSubscription() {},
      previewErrorHtml: (/** @type {string} */ s) => `<div class="err">${s}</div>`,
      finishRetainedPullPage() {},
      boundMapSize() {},
      fetch: async () => {
        throw new TypeError("Failed to fetch");
      },
      renderFile: (/** @type {any} */ data, /** @type {string | undefined} */ viewId) => {
        renderCalls.push({ path: data.path, viewId });
        return new Promise((resolve) => {
          resolveRender = (painted) => {
            if (painted) {
              previewEl.dataset.renderedPath = data.path;
              if (viewId) {
                previewEl.dataset.activeView = viewId;
              }
            }
            lifecycleOrder.push(`renderFile:${painted}`);
            resolve(painted);
          };
        });
      },
    });
    vm.runInContext(
      [
        liftAppFn("clearPreviewNavigationState"),
        liftAppFn("claimPreview"),
        liftAppFn("isPreviewClaimCurrent"),
        liftAppFn("fileSelectionFailureOutcome"),
        liftAppFn("selectFile"),
      ].join("\n"),
      appCtx,
      { filename: "app.js:claimPreview+selectFile" },
    );

    // Navigating to a non-file owner clears preview.dataset.stale immediately.
    appCtx.claimPreview("pull-request");
    assert.equal(
      "stale" in previewEl.dataset,
      false,
      "A5: claimPreview clears preview.dataset.stale when switching to non-file owner",
    );

    // Switching to another cached file needing revalidation while unreachable awaits renderFile
    // before endPreviewNavigation and sets data-stale only after painted === true.
    previewEl.dataset.renderedPath = "README.md";
    previewEl.dataset.activeView = "rendered";
    const selectOtherPromise = appCtx.selectFile("other.md", "source");
    await harness.settle();
    assert.deepEqual(renderCalls, [{ path: "other.md", viewId: "source" }]);
    assert.equal(
      "stale" in previewEl.dataset,
      false,
      "A5: data-stale is not set before renderFile confirms painted",
    );
    assert.deepEqual(
      lifecycleOrder,
      [],
      "A5: endPreviewNavigation waits for keepCached renderFile to settle",
    );
    resolveRender?.(true);
    await selectOtherPromise;
    assert.equal(previewEl.dataset.stale, "true", "A5: data-stale set once keepCached paints");
    assert.deepEqual(lifecycleOrder, ["renderFile:true", "endPreviewNavigation"]);

    // Same path with a DIFFERENT preferredViewId ("rendered" -> "source") invokes renderFile
    // instead of returning early.
    renderCalls.length = 0;
    lifecycleOrder.length = 0;
    previewEl.dataset.renderedPath = "README.md";
    previewEl.dataset.activeView = "rendered";
    const switchViewPromise = appCtx.selectFile("README.md", "source");
    await harness.settle();
    assert.deepEqual(
      renderCalls,
      [{ path: "README.md", viewId: "source" }],
      "A5: keepCached honors preferredViewId switch even when renderedPath matches",
    );
    resolveRender?.(true);
    await switchViewPromise;
    assert.equal(previewEl.dataset.stale, "true");
    assert.equal(previewEl.dataset.activeView, "source");

    // Same path AND matching preferredViewId skips renderFile and keeps DOM marked stale.
    renderCalls.length = 0;
    await appCtx.selectFile("README.md", "source");
    assert.deepEqual(renderCalls, [], "A5: matching path + activeView keeps existing DOM");
    assert.equal(previewEl.dataset.stale, "true");
  }

  // ── R17: plugin-sdk rejects & removes failed elements, evicts caches, retries cleanly ──
  {
    const harness = createConnectivityHarness();
    const ctx = harness.createBrowserContext();
    /** @type {any[]} */
    const headChildren = [];
    const createdElements = [];
    ctx.document.head = {
      append(/** @type {any} */ el) {
        el.connected = true;
        headChildren.push(el);
      },
    };
    ctx.document.createElement = (/** @type {string} */ tagName) => {
      /** @type {Map<string, Function[]>} */
      const listeners = new Map();
      /** @type {Map<string, string>} */
      const attrs = new Map();
      const el = {
        tagName: tagName.toUpperCase(),
        connected: false,
        setAttribute(/** @type {string} */ k, /** @type {string} */ v) {
          attrs.set(k, v);
        },
        getAttribute(/** @type {string} */ k) {
          return attrs.get(k) ?? null;
        },
        addEventListener(/** @type {string} */ type, /** @type {Function} */ fn) {
          const list = listeners.get(type) ?? [];
          list.push(fn);
          listeners.set(type, list);
        },
        emit(/** @type {string} */ type) {
          for (const fn of listeners.get(type) ?? []) {
            fn({ type, target: el });
          }
        },
        remove() {
          el.connected = false;
          const idx = headChildren.indexOf(el);
          if (idx >= 0) {
            headChildren.splice(idx, 1);
          }
        },
      };
      createdElements.push(el);
      return el;
    };
    ctx.console = { ...console, error() {}, warn() {} };
    for (const dep of [
      "static/request-error.js",
      "static/formatters.js",
      "static/inventory-scope.js",
      "static/resource-context.js",
      "static/view-state.js",
      "static/navigation.js",
      "static/plugin-sdk.js",
    ]) {
      loadProductionScript(dep, ctx);
    }
    ctx.metabrowser.renderSourceView = () => {};
    ctx.MetabrowserAssets = { ensureAsset: () => Promise.resolve() };
    const host = ctx.MetabrowserPluginHost;
    host.configureAssets({
      plugins: {
        demo: {
          name: "demo",
          styles: ["/plugin-static/demo/styles.css"],
          scripts: ["/plugin-static/demo/helper.js"],
          module: "data:text/javascript,export const ok = true;",
        },
      },
      kinds: { demo: ["demo"] },
    });

    let unhandled = 0;
    const onUnhandled = () => {
      unhandled += 1;
    };
    process.on("unhandledRejection", onUnhandled);
    try {
      // First load fails on stylesheet error event: both stylesheet and preload removed, caches evicted.
      const firstLoad = host.loadPluginsForKind("demo");
      await harness.settle();
      const firstStyle = createdElements.find(
        (el) => el.tagName === "LINK" && el.getAttribute("rel") === "stylesheet",
      );
      assert.ok(firstStyle, "R17: first stylesheet link appended");
      firstStyle.emit("error");
      await firstLoad;
      await harness.settle();
      assert.equal(
        unhandled,
        0,
        "R17: floating style prefetch failure never causes unhandledRejection",
      );
      assert.equal(
        headChildren.length,
        0,
        "R17: failed stylesheet and modulepreload removed from head",
      );

      // Second load retries stylesheet cleanly (proving _pluginStyleLoads & _pluginLoads evicted).
      const beforeRetry = createdElements.length;
      const secondLoad = host.loadPluginsForKind("demo");
      await harness.settle();
      const retryStyle = createdElements
        .slice(beforeRetry)
        .find((el) => el.tagName === "LINK" && el.getAttribute("rel") === "stylesheet");
      assert.ok(retryStyle, "R17: retry appends a fresh stylesheet link");
      retryStyle.emit("load");
      await harness.settle();
      const scriptEl = createdElements.slice(beforeRetry).find((el) => el.tagName === "SCRIPT");
      assert.ok(scriptEl, "R17: after stylesheet succeeds, script element is appended");
      // Script times out after 10_000ms -> removed & evicted for a subsequent retry.
      await harness.advance(10_000);
      await secondLoad;
      assert.equal(scriptEl.connected, false, "R17: timed-out script element removed from head");

      // A4: partial failure on multi-style and multi-script plugin never duplicates already-loaded
      // stylesheets or re-executes already-loaded scripts on retry.
      let script0Executions = 0;
      let script1Executions = 0;
      const origCreateElement = ctx.document.createElement;
      ctx.document.createElement = (/** @type {string} */ tagName) => {
        const el = origCreateElement(tagName);
        const origEmit = el.emit;
        el.emit = (/** @type {string} */ type) => {
          if (type === "load" && el.tagName === "SCRIPT") {
            const asset = el.getAttribute("data-metabrowser-plugin-asset");
            if (asset === "multi:script:0") {
              script0Executions += 1;
            } else if (asset === "multi:script:1") {
              script1Executions += 1;
            }
          }
          origEmit(type);
        };
        return el;
      };
      host.configureAssets({
        plugins: {
          multi: {
            name: "multi",
            styles: ["/plugin-static/multi/s0.css", "/plugin-static/multi/s1.css"],
            scripts: ["/plugin-static/multi/a.js", "/plugin-static/multi/b.js"],
            module: "data:text/javascript,export const multi = true;",
          },
        },
        kinds: { multi: ["multi"] },
      });

      const multiAttempt1 = host.loadPluginsForKind("multi");
      await harness.settle();
      const s0First = createdElements.find(
        (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:style:0",
      );
      const s1First = createdElements.find(
        (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:style:1",
      );
      assert.ok(s0First && s1First, "A4: both multi stylesheets appended");
      s0First.emit("load");
      s1First.emit("error");
      await multiAttempt1;
      await harness.settle();

      const beforeMultiRetry = createdElements.length;
      const multiAttempt2 = host.loadPluginsForKind("multi");
      await harness.settle();
      const retryCreated = createdElements.slice(beforeMultiRetry);
      assert.equal(
        retryCreated.filter(
          (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:style:0",
        ).length,
        0,
        "A4: already-loaded style:0 is NOT appended again on retry",
      );
      const s1Retry = retryCreated.find(
        (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:style:1",
      );
      assert.ok(s1Retry, "A4: failed style:1 is retried");
      s1Retry.emit("load");
      await harness.settle();

      const aFirst = createdElements
        .slice(beforeMultiRetry)
        .find((el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:script:0");
      assert.ok(aFirst, "A4: script:0 appended after styles succeed");
      aFirst.emit("load");
      await harness.settle();
      const bFirst = createdElements
        .slice(beforeMultiRetry)
        .find((el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:script:1");
      assert.ok(bFirst, "A4: script:1 appended after script:0 loads");
      bFirst.emit("error");
      await multiAttempt2;
      await harness.settle();
      assert.equal(script0Executions, 1, "A4: script:0 executed once");

      const beforeScriptRetry = createdElements.length;
      const multiAttempt3 = host.loadPluginsForKind("multi");
      await harness.settle();
      const scriptRetryCreated = createdElements.slice(beforeScriptRetry);
      assert.equal(
        scriptRetryCreated.filter(
          (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:script:0",
        ).length,
        0,
        "A4: already-loaded script:0 is NOT re-appended or re-executed on retry",
      );
      const bRetry = scriptRetryCreated.find(
        (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:script:1",
      );
      assert.ok(bRetry, "A4: failed script:1 is retried");
      bRetry.emit("load");
      await multiAttempt3;
      assert.equal(script0Executions, 1, "A4: script:0 execution count stays 1");
      assert.equal(script1Executions, 1, "A4: script:1 executed once on retry");
      assert.equal(
        headChildren.filter(
          (el) => el.getAttribute("data-metabrowser-plugin-asset") === "multi:style:0",
        ).length,
        1,
        "A4: exactly one style:0 link remains in head",
      );
    } finally {
      process.off("unhandledRejection", onUnhandled);
    }
  }

  // ── R19: source-freshness early refreshNow() polls first & checkout acceptOffer() acts ──
  {
    const recordedFolder = loadFixture("source-ref-selector-origin-responses.json");
    const nowMs = Date.parse("2026-09-23T12:05:00Z");
    const harness = createConnectivityHarness({ nowMs });
    const ctx = harness.createBrowserContext();
    loadProductionScript("static/request-error.js", ctx);
    loadProductionScript("static/formatters.js", ctx);
    loadProductionScript("static/source-freshness.js", ctx);
    const freshness = ctx.MetabrowserSourceFreshness;
    const operations = ctx.MetabrowserRequestErrors;

    // 1. Early refreshNow() before start() triggers GET status then POST refresh and settles.
    let statusBody = recordedFolder.status_refreshed;
    let statusTag = '"f1"';
    harness.onRoute("GET /api/source/status", () => ({
      status: 200,
      etag: statusTag,
      body: statusBody,
      autoNotModified: true,
    }));
    harness.enqueueRoute("POST /api/source/refresh", {
      status: recordedFolder.refresh_started.status,
      body: recordedFolder.refresh_started.body,
    });
    const earlyCtrl = freshness.createController(
      {
        operations,
        timeoutMs: 10_000,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        render() {},
        reload() {},
        navigate() {},
        address: () => "/view/",
      },
      { checkout: true },
    );
    let settled = false;
    const earlyPromise = earlyCtrl.refreshNow().then(() => {
      settled = true;
    });
    await harness.settle();
    assert.equal(harness.localCount(), 1, "R19: early refreshNow() polled status first");
    assert.equal(harness.upstreamCount(), 1, "R19: early refreshNow() posted refresh");
    assert.equal(settled, false, "R19: refreshNow() waits until refreshing completes");
    statusBody = recordedFolder.status_refreshed;
    statusTag = '"f2"';
    await harness.advance(freshness.FAST_POLL_MS);
    await earlyPromise;
    assert.equal(settled, true, "R19: refreshNow() settled after refresh completed");
    earlyCtrl.dispose();

    // 2. Checkout folder acceptOffer() passes checkout + error to describe() and posts /api/source/pin.
    const movedCheckoutStatus = {
      ...recordedFolder.status_refreshed,
      subject: "filesystem",
      follows: false,
      ref: "refs/heads/main",
      ref_name: "main",
      pin: "a".repeat(40),
      latest: "b".repeat(40),
      probe_every_s: null,
    };
    const harness2 = createConnectivityHarness({ nowMs });
    let lastPaint = null;
    let reloaded = 0;
    harness2.onRoute("GET /api/source/status", () => ({
      status: 200,
      etag: '"c1"',
      body: movedCheckoutStatus,
    }));
    harness2.enqueueRoute("POST /api/source/pin", {
      status: 200,
      body: { view_href: "/view/" },
    });
    const offerCtrl = freshness.createController(
      {
        operations,
        timeoutMs: 10_000,
        request: harness2.request,
        schedule: harness2.schedule,
        cancel: harness2.cancel,
        now: harness2.nowMs,
        isVisible: harness2.isVisible,
        render: (/** @type {any} */ m) => {
          lastPaint = m;
        },
        reload: () => {
          reloaded += 1;
        },
        navigate() {},
        address: () => "/view/",
      },
      { checkout: true, shown: { pin: "a".repeat(40), ref: "refs/heads/main" } },
    );
    await offerCtrl.start();
    await harness2.settle();
    assert.equal(lastPaint?.offer?.kind, "switch", "R19: checkout switch offer rendered");
    await offerCtrl.acceptOffer();
    const pinPosts = harness2.allRequests().filter((r) => r.pathname === "/api/source/pin");
    assert.equal(pinPosts.length, 1, "R19: checkout acceptOffer() sent POST /api/source/pin");
    assert.equal(reloaded, 1, "R19: checkout acceptOffer() applied the switch");
    offerCtrl.dispose();
  }

  // ── R20 client: refreshIndexProgress tracks ETag, sends If-None-Match, skips JSON on 304 ──
  {
    const harness = createConnectivityHarness();
    const ctx = harness.createBrowserContext();
    loadProductionScript("static/request-error.js", ctx);
    let jsonCalls = 0;
    /** @type {Array<{ cache: string | undefined, ifNoneMatch: string | null }>} */
    const seen = [];
    let call = 0;
    const progressCtx = vm.createContext({
      window: ctx,
      DOMException,
      console: { warn() {} },
      _METABROWSER_SETTINGS: { STATUS_REQUEST_TIMEOUT_MS: 5000 },
      indexProgressInFlight: false,
      indexScanActive: false,
      indexProgressEtag: null,
      indexProgressIsActive: () => true,
      shouldRenderIndexProgress: () => true,
      renderIndexProgress() {},
      stopIndexProgressPolling() {},
      refreshTreeIfPendingTallies() {},
      announceScanCompletion() {},
      ensureTreeTruncationNote() {},
      quickFileCatalogFeed: null,
      fetch: async (_url, opts = {}) => {
        call += 1;
        const headers = normalizeHeaders(opts.headers);
        seen.push({ cache: opts.cache, ifNoneMatch: headers["if-none-match"] ?? null });
        if (call === 1) {
          return {
            ok: true,
            status: 200,
            headers: new Headers({ etag: '"idx-1"' }),
            async json() {
              jsonCalls += 1;
              return { status: "scanning", complete: false };
            },
          };
        }
        return {
          ok: false,
          status: 304,
          headers: new Headers({ etag: '"idx-1"' }),
          async json() {
            jsonCalls += 1;
            throw new Error("304 must never parse JSON");
          },
        };
      },
    });
    vm.runInContext(liftAppFn("refreshIndexProgress"), progressCtx, {
      filename: "app.js:refreshIndexProgress",
    });
    await progressCtx.refreshIndexProgress(true);
    await progressCtx.refreshIndexProgress(false);
    assert.deepEqual(seen, [
      { cache: "no-cache", ifNoneMatch: null },
      { cache: "no-cache", ifNoneMatch: '"idx-1"' },
    ]);
    assert.equal(jsonCalls, 1, "R20: 304 response skips JSON parsing");
  }

  // ── R33 pre-mount queue: objects.registerRefreshPart + registerRefreshTooltip drained on mount ──
  {
    const harness = createConnectivityHarness();
    const ctx = loadProductionSdkStack(harness);
    const { createObjectStore } = ctx.MetabrowserObjectStore;
    const store = createObjectStore({
      getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    });
    let pageRefreshes = 0;
    let cancelledRefreshes = 0;
    let tooltipCalls = 0;
    let cancelledTooltipCalls = 0;
    const releasePage = store.registerRefreshPart("page", () => {
      pageRefreshes += 1;
    });
    const releaseCancelled = store.registerRefreshPart("pulls", () => {
      cancelledRefreshes += 1;
    });
    const releaseTooltip = store.registerRefreshTooltip("page", () => {
      tooltipCalls += 1;
      return "Updated 1m ago";
    });
    const releaseCancelledTooltip = store.registerRefreshTooltip("pulls", () => {
      cancelledTooltipCalls += 1;
      return "Should not run";
    });
    // Cancel before mount -> must not be registered when refresh-plan mounts.
    releaseCancelled();
    releaseCancelledTooltip();

    // Now mount refresh-plan.js with a real-shaped HTMLElement button.
    class FakeHtmlElement {
      constructor() {
        this.dataset = {};
        this.attrs = new Map();
        this.listeners = new Map();
      }
      setAttribute(k, v) {
        this.attrs.set(k, v);
      }
      getAttribute(k) {
        return this.attrs.get(k) ?? null;
      }
      removeAttribute(k) {
        this.attrs.delete(k);
      }
      addEventListener(type, fn) {
        this.listeners.set(type, fn);
      }
    }
    const navBtn = new FakeHtmlElement();
    const previewPane = new FakeHtmlElement();
    previewPane.dataset.previewOwner = "pull-request";
    ctx.HTMLElement = FakeHtmlElement;
    ctx.document.getElementById = (/** @type {string} */ id) =>
      id === "nav-refresh" ? navBtn : id === "preview-pane" ? previewPane : null;
    ctx.document.querySelector = () => null;
    loadProductionScript("static/refresh-plan.js", ctx);
    const mountedPlan = ctx.MetabrowserRefreshPlan.plan();
    assert.ok(mountedPlan, "R33: refresh plan mounted");
    assert.ok(mountedPlan.parts().includes("page"), "R33: pre-mount page part drained on mount");
    assert.equal(
      mountedPlan.parts().includes("pulls"),
      false,
      "R33: cancelled pre-mount part is not registered on mount",
    );
    assert.ok(tooltipCalls >= 1, "A6: pre-mount tooltip provider drained on mount");
    assert.equal(
      cancelledTooltipCalls,
      0,
      "A6: cancelled pre-mount tooltip provider never invoked",
    );
    await mountedPlan.press();
    assert.equal(pageRefreshes, 1, "R33: pressing Refresh invokes drained page part");
    assert.equal(cancelledRefreshes, 0);
    releasePage();
    releaseTooltip();
    assert.equal(
      mountedPlan.parts().includes("page"),
      false,
      "R33: release removes drained part cleanly",
    );
  }

  return {
    name: "shell_offline_resilience_invariants",
    passed: true,
    modules: [
      "static/app.js",
      "static/navigation.js",
      "static/plugin-sdk.js",
      "static/source-freshness.js",
      "static/plugin-sdk-views.js",
      "static/refresh-plan.js",
    ],
    metrics: {
      invariantsVerified: 6,
    },
  };
}

/** Scenario 10: GitHub plugin offline resilience invariants (`R2`, `R13`, `R14`, `R15`, `R33`). */
async function scenarioGithubOfflineResilienceInvariants() {
  const stackFixture = loadFixture("github-stack-responses.json");
  const pullFixture = loadPullPageFixture();
  const pullsFixture = loadPullsPanelFixture();
  const filesFixture = loadFixture("github-pull-files-responses.json");
  const stacksCatalogFixture = loadFixture("github-stacks-responses.json");

  // ── R2: stack-page offline ask gate, askAnswered retry cap, pollDelay backoff, offline bodyPlan ──
  {
    const harness = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: false,
    });
    loadProductionSdkStack(harness);
    const { requests } = await harness.loadOperationalRequests();
    const stackPage = await loadProductionModule("builtin_plugins/github/stack-page.js");

    // 1. Offline bodyPlan emits explicit offline notice (never blank pane); offline_current stays calm.
    const offlinePendingPlan = stackPage.bodyPlan(
      stackPage.NO_BODY,
      stackFixture.pending,
      "changes",
      [],
      false,
    );
    assert.equal(offlinePendingPlan.action.do, "notice");
    assert.equal(offlinePendingPlan.action.pending, false);
    assert.deepEqual(offlinePendingPlan.action.notices, [
      {
        kind: "offline",
        text: "Offline. Stack changes cannot be fetched until you reconnect.",
        severity: "warning",
        action: null,
      },
    ]);
    const offlineHeader = stackPage.stackHeader(
      stackFixture.current,
      null,
      () => null,
      [],
      true,
      harness.nowMs(),
      true,
    );
    assert.equal(offlineHeader.note, null, "R2: offline_current header stays calm");

    // 2. askAnswered caps waiting retries at ASK_BACKOFF_MS.length and transitions to phase: "failed".
    let ask = {
      number: 8,
      retry: true,
      phase: "asking",
      tries: 0,
      due: 0,
      after: 0,
      checked: false,
    };
    for (let attempt = 0; attempt < stackPage.ASK_BACKOFF_MS.length; attempt += 1) {
      ask = stackPage.askAnswered(ask, 503, harness.nowMs(), attempt + 1);
      assert.equal(ask.phase, "waiting", `R2: attempt ${attempt + 1} waits`);
    }
    ask = stackPage.askAnswered(ask, 503, harness.nowMs(), 99);
    assert.equal(ask.phase, "failed", "R2: persistent failure caps retries to phase: failed");

    // 3. pollDelay backs off exponentially on consecutive read errors, capped at SLOW_POLL_MS.
    assert.equal(stackPage.pollDelay(null, true, false, 1), 2000);
    assert.equal(stackPage.pollDelay(null, true, false, 2), 4000);
    assert.equal(stackPage.pollDelay(null, true, false, 3), 8000);
    assert.equal(stackPage.pollDelay(null, true, false, 4), 16_000);
    assert.equal(stackPage.pollDelay(null, true, false, 5), 30_000);
    assert.equal(stackPage.pollDelay(null, true, false, 8), 30_000);

    // 4. Offline controller reads local GET stack, sends 0 upstream POSTs, resumes on onConnectivityChange().
    harness.onRoute("GET /api/plugin/github/stack", () => ({
      status: 200,
      etag: '"p"',
      body: stackFixture.pending,
    }));
    harness.onRoute("POST /api/plugin/github/pull-refresh", () => ({
      status: 202,
      body: { refresh: "started" },
    }));
    const ctrl = stackPage.createStackController(
      {
        requests,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        isOnline: () => harness.navigator.onLine,
        since: () => null,
        render() {},
      },
      { number: 70 },
    );
    await ctrl.start();
    await harness.settle();
    assert.equal(harness.localCount(), 1, "R2: local GET stack runs offline");
    assert.equal(harness.upstreamCount(), 0, "R2: offline askWhatIsDue sends zero upstream POSTs");
    harness.transitionNavigatorOnline(true);
    await ctrl.onConnectivityChange();
    await harness.settle();
    assert.ok(harness.upstreamCount() >= 1, "R2: reconnecting sends due member asks");
    ctrl.dispose();
    assert.deepEqual(harness.timerDelays(), []);
  }

  // ── R13: pulls-panel keeps local warming offline + settles listedFiles; row-lines expires awaiting ──
  {
    const harness = createConnectivityHarness({ nowMs: Date.parse("2026-09-17T12:00:30Z") });
    loadProductionSdkStack(harness);
    const { requests } = await harness.loadOperationalRequests();
    const panel = await loadProductionModule("builtin_plugins/github/pulls-panel.js");
    const rowLinesMod = await loadProductionModule("builtin_plugins/github/row-lines.js");

    /** @type {number[][]} */
    const warmAsks = [];
    /** @type {Array<{ numbers: number[], idle: boolean }>} */
    const listedEvents = [];
    harness.onRoute("GET /api/plugin/github/pulls", () => ({
      status: pullsFixture.current.status,
      etag: pullsFixture.current.etag,
      body: pullsFixture.current.body,
      autoNotModified: true,
    }));
    harness.onRoute("POST /api/plugin/github/pulls-prefetch", () => ({
      status: 202,
      body: { prefetch: "started" },
    }));
    harness.onRoute("GET /api/plugin/github/pulls-prefetch", () => ({
      status: 503,
      body: null,
    }));
    const ctrl = panel.createPullsController(
      {
        requests,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        isOnline: () => harness.navigator.onLine,
        formatTime: (/** @type {string} */ iso) => iso,
        formatCount: (/** @type {number} */ n) => String(n),
        render() {},
        markCurrent() {},
        markAnchor() {},
        reveal() {},
        open() {},
        filterChanged() {},
        warmComparisons: (/** @type {number[]} */ nums) => warmAsks.push(nums),
        listedFiles: (/** @type {number[]} */ nums, /** @type {boolean} */ idle) =>
          listedEvents.push({ numbers: nums, idle }),
      },
      { filter: "all", current: null },
    );
    await ctrl.start({ shown: true });
    await harness.settle();
    const top = ctrl.topPull();
    assert.ok(typeof top === "number");
    ctrl.activate(top);
    await harness.advance(panel.OPEN_WAIT_MS);
    const warmsBeforeOffline = warmAsks.length;
    const listedBeforeOffline = listedEvents.length;
    harness.transitionNavigatorOnline(false);
    ctrl.onOffline();
    await harness.settle();
    assert.deepEqual(
      warmAsks.slice(warmsBeforeOffline),
      [],
      "R13: onOffline() preserves local comparison warming (does not send empty [])",
    );
    assert.ok(
      listedEvents
        .slice(listedBeforeOffline)
        .some((ev) => ev.numbers.length === 0 && ev.idle === true),
      "R13: stopPrefetchWatch() clears awaiting rows via listedFiles([], true)",
    );
    ctrl.dispose();
    assert.deepEqual(harness.timerDelays(), []);

    // row-lines bounded expiry timer at ROW_LINE_RETRY_MS + listed([], { idle: true }) + dispose cleanup.
    const rowHarness = createConnectivityHarness({ nowMs: 1_000_000 });
    /** @type {Array<number[] | null>} */
    const changed = [];
    const index = rowLinesMod.createRowLineIndex();
    const lane = rowLinesMod.createRowLines({
      index,
      read: async () => ({ status: 200, body: { source: "demo", rows: [] } }),
      schedule: () => 1,
      cancel() {},
      scheduleDelay: rowHarness.schedule,
      cancelDelay: rowHarness.cancel,
      settle() {},
      isVisible: () => true,
      now: rowHarness.nowMs,
      changed: (/** @type {number[] | null} */ nums) => changed.push(nums),
    });
    const row104 = { number: 104, head: "a".repeat(40) };
    index.set(rowLinesMod.rowLineKey("demo", 104), {
      head: row104.head,
      generation: null,
      summary: null,
      due: false,
      listing: false,
      failedAt: null,
      at: rowHarness.nowMs(),
    });
    lane.want([row104], "demo");
    lane.listing([104]);
    assert.equal(lane.line(row104).phase, "waiting", "R13: awaiting row shows waiting placeholder");
    assert.deepEqual(rowHarness.timerDelays(), [rowLinesMod.ROW_LINE_RETRY_MS]);
    changed.length = 0;
    await rowHarness.advance(rowLinesMod.ROW_LINE_RETRY_MS);
    assert.deepEqual(changed, [[104]], "R13: awaiting expiry timer fires changed([104]) at 60s");
    assert.deepEqual(lane.snapshot().awaiting, []);

    lane.listing([104]);
    assert.deepEqual(rowHarness.timerDelays(), [rowLinesMod.ROW_LINE_RETRY_MS]);
    lane.listed([], { idle: true });
    assert.deepEqual(lane.snapshot().awaiting, [], "R13: listed([], idle) clears awaiting");
    assert.deepEqual(rowHarness.timerDelays(), [], "R13: clearing awaiting cancels expiry timer");

    lane.listing([104]);
    lane.dispose();
    assert.deepEqual(rowHarness.timerDelays(), [], "R13: dispose cancels expiry timer");
  }

  // ── R14: pull-page offline gating, describePull buttons, read-error backoff, 8-latch online reset ──
  {
    const harness = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: false,
    });
    loadProductionSdkStack(harness);
    const { errors } = await harness.loadOperationalRequests();
    const pullPage = await loadProductionModule("builtin_plugins/github/pull-page.js");

    // 1. describePull gates canRetryComparison / canFetchComparison offline while keeping calm current header.
    const noStoreRecord = {
      ...pullFixture.current.body,
      record: {
        ...pullFixture.current.body.record,
        unavailable: { comparison: "no_store" },
      },
    };
    const offlineChangesModel = pullPage.describePull(noStoreRecord, {
      number: 7,
      tab: "files",
      nowMs: harness.nowMs(),
      online: false,
      ownsChanges: true,
      comparisonAttempted: true,
    });
    assert.equal(
      offlineChangesModel.canRetryComparison,
      false,
      "R14: Retry Comparison gated offline",
    );
    assert.equal(
      offlineChangesModel.canFetchComparison,
      false,
      "R14: Fetch Comparison gated offline",
    );
    assert.equal(
      offlineChangesModel.freshness,
      null,
      "R14: current PR keeps calm header copy offline",
    );

    // 2. Cold read failures back off exponentially (2s -> 4s -> 8s -> 16s -> 30s) and gate failedRead canRefresh offline.
    harness.setPlaneA("refused");
    /** @type {any[]} */
    const backoffPaints = [];
    const backoffCtrl = pullPage.createPullController(
      {
        errors,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        isOnline: () => harness.navigator.onLine,
        render: (/** @type {any} */ m) => backoffPaints.push(m),
        renderMarkdown() {},
        navigate() {},
        switchPin: async () => ({ kind: "abandoned" }),
      },
      { number: 7, tab: "" },
    );
    await backoffCtrl.start();
    await harness.settle();
    assert.equal(
      backoffPaints.at(-1)?.canRefresh,
      false,
      "R14: failedRead canRefresh gated offline",
    );
    const expectedBackoff = [2000, 4000, 8000, 16_000, 30_000];
    for (const expectedDelay of expectedBackoff) {
      assert.deepEqual(harness.timerDelays(), [expectedDelay]);
      await harness.advance(expectedDelay);
    }
    backoffCtrl.dispose();
    assert.deepEqual(harness.timerDelays(), []);

    // 3. Offline cold absent PR sends 0 upstream POSTs; onConnectivityChange() online resets latches and fetches.
    const harness2 = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: false,
    });
    harness2.onRoute("GET /api/plugin/github/pull", () => ({
      status: 200,
      etag: '"absent-7"',
      body: {
        ...pullFixture.absent.body,
        state: "absent",
        reason: "not_cached",
        refreshing: false,
        last_refresh: null,
        record: null,
        core_preview: null,
      },
    }));
    harness2.onRoute("POST /api/plugin/github/pull-refresh", () => ({
      status: 202,
      body: { refresh: "started", pull: pullFixture.refresh_again.body.pull },
    }));
    const coldCtrl = pullPage.createPullController(
      {
        errors,
        request: harness2.request,
        schedule: harness2.schedule,
        cancel: harness2.cancel,
        now: harness2.nowMs,
        isVisible: harness2.isVisible,
        isOnline: () => harness2.navigator.onLine,
        render() {},
        renderMarkdown() {},
        navigate() {},
        switchPin: async () => ({ kind: "abandoned" }),
      },
      { number: 7, tab: "", reader: { fetchAfterMs: 0, initial: null } },
    );
    await coldCtrl.start();
    await harness2.settle();
    assert.equal(coldCtrl.timelineAllowed(), false, "R14: timelineAllowed false while offline");
    assert.equal(harness2.upstreamCount(), 0, "R14: offline cold PR sends zero upstream POSTs");
    harness2.transitionNavigatorOnline(true);
    coldCtrl.onConnectivityChange();
    await harness2.advance(0);
    assert.ok(
      harness2.upstreamCount((r) => r.pathname === "/api/plugin/github/pull-refresh") >= 1,
      "R14: online connectivity change resets latches and triggers reader fetch",
    );
    coldCtrl.dispose();
    assert.deepEqual(harness2.timerDelays(), []);

    // 4. A7: online during an in-flight poll schedules an immediate follow-up read via pollNow()
    //    and clears catalogAskedAt / comparisonRefusal latches.
    const harness3 = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: true,
    });
    let pullGets = 0;
    let firstPollHold = /** @type {(() => void) | null} */ (null);
    /** @type {any[]} */
    const a7Paints = [];
    harness3.onRoute("GET /api/plugin/github/pull", async () => {
      pullGets += 1;
      if (pullGets === 2) {
        await new Promise((resolve) => {
          firstPollHold = () => resolve(undefined);
        });
      }
      return {
        status: 200,
        etag: `"a7-${pullGets}"`,
        body: {
          ...pullFixture.current.body,
          record: {
            ...pullFixture.current.body.record,
            unavailable: { comparison: "no_store" },
          },
        },
      };
    });
    harness3.enqueueRoute("POST /api/plugin/github/pull-refresh", {
      status: 429,
      body: { code: "too_many" },
    });
    harness3.enqueueRoute("POST /api/plugin/github/pull-refresh", {
      status: 202,
      body: { refresh: "started", pull: pullFixture.current.body },
    });
    const a7Ctrl = pullPage.createPullController(
      {
        errors,
        request: harness3.request,
        schedule: harness3.schedule,
        cancel: harness3.cancel,
        now: harness3.nowMs,
        isVisible: harness3.isVisible,
        isOnline: () => harness3.navigator.onLine,
        render: (/** @type {any} */ m) => a7Paints.push(m),
        renderMarkdown() {},
        navigate() {},
        switchPin: async () => ({ kind: "abandoned" }),
      },
      { number: 7, tab: "files" },
    );
    await a7Ctrl.start();
    await harness3.settle();
    // Automatic comparison ask on Files tab consumed the 429 refusal and recorded comparisonRefusal.
    const refusedUnavailable = String(a7Paints.at(-1)?.filesUnavailable ?? "");
    assert.ok(
      refusedUnavailable.includes("while other pull requests are being fetched"),
      `A7: comparisonRefusal appended on 429 too_many refusal (got: ${refusedUnavailable})`,
    );
    // Switch to Discussion tab so comparison ask doesn't hold refreshPending during the in-flight poll test.
    a7Ctrl.setTab("");
    // Start a second poll that hangs in flight, go offline, then come back online mid-poll.
    harness3.transitionNavigatorOnline(false);
    a7Ctrl.onConnectivityChange();
    const inFlightPoll = a7Ctrl.onVisibilityChange();
    await harness3.settle();
    assert.equal(pullGets, 2, "A7: second poll is now in flight");
    harness3.transitionNavigatorOnline(true);
    a7Ctrl.onConnectivityChange();
    firstPollHold?.();
    await inFlightPoll;
    await harness3.advance(0);
    assert.equal(
      pullGets,
      3,
      "A7: online during in-flight poll triggers follow-up read via pollNow()",
    );
    a7Ctrl.setTab("files");
    await harness3.settle();
    assert.equal(
      String(a7Paints.at(-1)?.filesUnavailable ?? "").includes(
        "while other pull requests are being fetched",
      ),
      false,
      "A7: comparisonRefusal cleared on online reconnect",
    );
    a7Ctrl.dispose();
    assert.deepEqual(harness3.timerDelays(), []);
  }

  // ── R15: pull-files-tree + pull-stacks offline POST gate, backoff, and onConnectivityChange() ──
  {
    const harness = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: false,
    });
    loadProductionSdkStack(harness);
    const { requests } = await harness.loadOperationalRequests();
    const filesTree = await loadProductionModule("builtin_plugins/github/pull-files-tree.js");
    const pullStacks = await loadProductionModule("builtin_plugins/github/pull-stacks.js");

    // 1. pull-files-tree: offline reads cache, sends 0 POSTs; online reconnect triggers refresh; Plane A refusal backs off.
    harness.onRoute("GET /api/plugin/github/pull-files", () => ({
      status: 200,
      body: filesFixture.absent,
    }));
    harness.onRoute("POST /api/plugin/github/pull-files-refresh", () => ({
      status: 202,
      body: { files: filesFixture.pending },
    }));
    const treeCtrl = filesTree.createFileTreeController(
      {
        requests,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        isOnline: () => harness.navigator.onLine,
        formatTime: (/** @type {string} */ iso) => iso,
        formatCount: (/** @type {number} */ n) => String(n),
        render() {},
        markAnchor() {},
        markCurrent() {},
        markMuted() {},
        page: () => null,
        open() {},
        leave() {},
        tree: {
          buildFileTree: () => ({}),
          visibleRows: () => [],
          toggleFolder: (exp) => exp,
          revealPath: (exp) => exp,
          parentIndex: () => null,
        },
      },
      { number: 106, autoExpandFiles: 20 },
    );
    treeCtrl.expand();
    await harness.settle();
    assert.equal(harness.localCount(), 1, "R15: tree reads cached files offline");
    assert.equal(harness.upstreamCount(), 0, "R15: tree sends zero POSTs offline");
    harness.transitionNavigatorOnline(true);
    treeCtrl.onConnectivityChange();
    await harness.settle();
    assert.equal(
      harness.upstreamCount((r) => r.pathname === "/api/plugin/github/pull-files-refresh"),
      1,
      "R15: tree reconnect sends pull-files-refresh",
    );
    // Plane A refusal backs off exponentially up to 30s.
    harness.setPlaneA("refused");
    await harness.advance(1000); // 1st error -> 1000ms
    assert.deepEqual(harness.timerDelays(), [1000]);
    await harness.advance(1000); // 2nd error -> 2000ms
    assert.deepEqual(harness.timerDelays(), [2000]);
    await harness.advance(2000); // 3rd error -> 4000ms
    assert.deepEqual(harness.timerDelays(), [4000]);
    treeCtrl.dispose();
    assert.deepEqual(harness.timerDelays(), []);

    // 2. pull-stacks: offline reads cache, sends 0 POSTs; online reconnect triggers stacks-refresh; errors back off.
    const stackHarness = createConnectivityHarness({
      nowMs: Date.parse("2026-09-17T12:00:30Z"),
      onLine: false,
    });
    const staleStacks = {
      ...stacksCatalogFixture.current.body,
      state: "stale",
      fresh_for_s: 0,
      refreshing: false,
    };
    stackHarness.onRoute("GET /api/plugin/github/stacks", () => ({
      status: 200,
      etag: '"st1"',
      body: staleStacks,
    }));
    stackHarness.onRoute("POST /api/plugin/github/stacks-refresh", () => ({
      status: 202,
      body: { stacks: { ...staleStacks, refreshing: true } },
    }));
    const stacksCtrl = pullStacks.createStackController({
      requests,
      request: stackHarness.request,
      schedule: stackHarness.schedule,
      cancel: stackHarness.cancel,
      now: stackHarness.nowMs,
      isVisible: stackHarness.isVisible,
      isOnline: () => stackHarness.navigator.onLine,
    });
    const watchHandle = stacksCtrl.watch(() => {}, true);
    await stackHarness.settle();
    assert.equal(stackHarness.localCount(), 1, "R15: pull-stacks reads local cache offline");
    assert.equal(stackHarness.upstreamCount(), 0, "R15: pull-stacks sends zero POSTs offline");
    stackHarness.transitionNavigatorOnline(true);
    stacksCtrl.onConnectivityChange();
    await stackHarness.settle();
    assert.equal(
      stackHarness.upstreamCount((r) => r.pathname === "/api/plugin/github/stacks-refresh"),
      1,
      "R15: pull-stacks reconnect sends stacks-refresh",
    );
    // While refreshing === true, consecutive Plane A read errors back off exponentially (2s -> 4s).
    stackHarness.setPlaneA("refused");
    await stackHarness.advance(pullStacks.STACKS_REFRESHING_POLL_MS);
    assert.deepEqual(stackHarness.timerDelays(), [2000]);
    await stackHarness.advance(2000);
    assert.deepEqual(stackHarness.timerDelays(), [4000]);
    watchHandle.dispose();
    assert.deepEqual(stackHarness.timerDelays(), []);
  }

  // ── R33 standalone /pulls session: listeners wired on signal, registers "page" + tooltip ──
  {
    const harness = createConnectivityHarness({ nowMs: Date.parse("2026-09-17T12:00:30Z") });
    const ctx = loadProductionSdkStack(harness);
    const pullsPage = await loadProductionModule("builtin_plugins/github/pulls-page.js");

    /** @type {string[]} */
    const registeredParts = [];
    /** @type {string[]} */
    const registeredTooltips = [];
    const windowListeners = new Map();
    const docListeners = new Map();
    const trackListener = (
      /** @type {Map<string, Set<Function>>} */ targetMap,
      /** @type {string} */ type,
      /** @type {Function} */ fn,
      /** @type {{ signal?: AbortSignal } | undefined} */ opts,
    ) => {
      if (opts?.signal?.aborted) {
        return;
      }
      let set = targetMap.get(type);
      if (!set) {
        set = new Set();
        targetMap.set(type, set);
      }
      set.add(fn);
      opts?.signal?.addEventListener("abort", () => set.delete(fn), { once: true });
    };
    const { createObjectStore } = ctx.MetabrowserObjectStore;
    const prevDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
    const prevFetch = Object.getOwnPropertyDescriptor(globalThis, "fetch");
    const prevDomParser = Object.getOwnPropertyDescriptor(globalThis, "DOMParser");
    const prevWindow = globalThis.window;
    const fakeDoc = {
      visibilityState: "visible",
      addEventListener(
        /** @type {string} */ type,
        /** @type {Function} */ fn,
        /** @type {any} */ opts,
      ) {
        trackListener(docListeners, type, fn, opts);
        ctx.document.addEventListener(type, fn, opts);
      },
      removeEventListener(/** @type {string} */ type, /** @type {Function} */ fn) {
        docListeners.get(type)?.delete(fn);
        ctx.document.removeEventListener(type, fn);
      },
      importNode: (/** @type {any} */ node) => node,
      createElement(/** @type {string} */ tag) {
        return {
          tagName: tag.toUpperCase(),
          className: "",
          tabIndex: 0,
          hidden: false,
          disabled: false,
          textContent: "",
          outerHTML: `<${tag}></${tag}>`,
          childNodes: [],
          dataset: {},
          ownerDocument: fakeDoc,
          setAttribute() {},
          removeAttribute() {},
          addEventListener() {},
          append(...nodes) {
            this.childNodes.push(...nodes);
          },
          replaceChildren(...nodes) {
            this.childNodes = [...nodes];
          },
          remove() {},
          closest: () => null,
        };
      },
    };
    const store = createObjectStore({
      getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
      provideRefreshPart: (/** @type {string} */ id) => {
        registeredParts.push(id);
        return () => {};
      },
      provideRefreshTooltip: (/** @type {string} */ tab) => {
        registeredTooltips.push(tab);
        return () => {};
      },
      loadListModule: async () => ({
        mountList: () => ({
          element: fakeDoc.createElement("div"),
          sync() {},
          dispose() {},
        }),
      }),
    });
    globalThis.DOMParser = /** @type {any} */ (
      class {
        parseFromString() {
          return {
            body: { firstElementChild: fakeDoc.createElement("svg") },
            documentElement: fakeDoc.createElement("svg"),
          };
        }
      }
    );
    globalThis.document = /** @type {any} */ (fakeDoc);
    globalThis.fetch = /** @type {any} */ (harness.fetch);
    globalThis.window = /** @type {any} */ ({
      ...prevWindow,
      location: { pathname: "/pulls", search: "" },
      navigator: harness.navigator,
      setTimeout: harness.setTimeout,
      clearTimeout: harness.clearTimeout,
      setInterval: harness.setInterval,
      clearInterval: harness.clearInterval,
      addEventListener(
        /** @type {string} */ type,
        /** @type {Function} */ fn,
        /** @type {any} */ opts,
      ) {
        trackListener(windowListeners, type, fn, opts);
        ctx.addEventListener(type, fn, opts);
      },
      removeEventListener(/** @type {string} */ type, /** @type {Function} */ fn) {
        windowListeners.get(type)?.delete(fn);
        ctx.removeEventListener(type, fn);
      },
    });
    harness.onRoute("GET /api/plugin/github/pulls", () => ({
      status: pullsFixture.open_current.status,
      etag: pullsFixture.open_current.etag,
      body: pullsFixture.open_current.body,
    }));
    const container = /** @type {any} */ (fakeDoc.createElement("div"));
    const mb = {
      objects: store,
      perf: { measure: (_n, fn) => fn(), measureAsync: (_n, fn) => fn() },
      escapeHtml: (/** @type {string} */ s) => s,
      formatTimestamp: (/** @type {number} */ t) => String(t),
      formatInteger: (/** @type {number} */ n) => String(n),
      mountInfiniteScrollSentinel: (/** @type {any} */ host) => {
        const element = fakeDoc.createElement("div");
        host?.append?.(element);
        return { element, sync() {}, check() {}, dispose() {} };
      },
    };
    try {
      const handle = pullsPage.mountPullsPage(container, {}, /** @type {any} */ (mb));
      await harness.settle();
      assert.deepEqual(registeredParts, ["page"], 'R33: standalone /pulls registers "page" part');
      assert.deepEqual(
        registeredTooltips,
        ["page"],
        'R33: standalone /pulls registers "page" tooltip',
      );
      for (const name of ["online", "offline", "focus", "pagehide", "pageshow"]) {
        assert.ok(
          (windowListeners.get(name)?.size ?? 0) >= 1,
          `R33: standalone /pulls attached window ${name} listener`,
        );
      }
      assert.ok(
        (docListeners.get("visibilitychange")?.size ?? 0) >= 1,
        "R33: standalone /pulls attached document visibilitychange listener",
      );
      handle.dispose();
      for (const name of ["online", "offline", "focus", "pagehide", "pageshow"]) {
        assert.equal(
          windowListeners.get(name)?.size ?? 0,
          0,
          `R33: dispose removed window ${name} listener`,
        );
      }
      assert.equal(
        docListeners.get("visibilitychange")?.size ?? 0,
        0,
        "R33: dispose removed document visibilitychange listener",
      );
      assert.deepEqual(harness.timerDelays(), []);
    } finally {
      globalThis.window = prevWindow;
      if (prevDocument === undefined) {
        delete globalThis.document;
      } else {
        Object.defineProperty(globalThis, "document", prevDocument);
      }
      if (prevFetch === undefined) {
        delete globalThis.fetch;
      } else {
        Object.defineProperty(globalThis, "fetch", prevFetch);
      }
      if (prevDomParser === undefined) {
        delete globalThis.DOMParser;
      } else {
        Object.defineProperty(globalThis, "DOMParser", prevDomParser);
      }
    }
  }

  return {
    name: "github_offline_resilience_invariants",
    passed: true,
    modules: [
      "builtin_plugins/github/stack-page.js",
      "builtin_plugins/github/pulls-panel.js",
      "builtin_plugins/github/row-lines.js",
      "builtin_plugins/github/pull-page.js",
      "builtin_plugins/github/pull-files-tree.js",
      "builtin_plugins/github/pull-stacks.js",
      "builtin_plugins/github/pulls-page.js",
    ],
    metrics: {
      invariantsVerified: 5,
    },
  };
}

/** Scenario 11: SSE named heartbeat + silence watchdog + wake recovery + R30 stream/index-progress (`R24`, `R30`). */
async function scenarioSseWatchdogWakeAndStreamRecovery() {
  const appSource = fs.readFileSync(resolveProductionPath("static/app.js"), "utf8");
  const liftDecl = (/** @type {RegExp} */ pattern, /** @type {string} */ label) => {
    const match = appSource.match(pattern);
    assert.ok(match, `expected to extract ${label} from app.js`);
    return match[0];
  };
  const liftFn = (/** @type {string} */ name) =>
    liftDecl(
      new RegExp(`^(?:async )?function ${name}\\([^)]*\\) \\{[\\s\\S]*?^\\}`, "m"),
      `function ${name}`,
    );

  const harness = createConnectivityHarness({ nowMs: Date.parse("2026-12-25T12:00:00Z") });
  const reqErrCtx = vm.createContext({
    AbortSignal: harness.AbortSignal,
    DOMException,
    window: {},
  });
  reqErrCtx.window = reqErrCtx;
  loadProductionScript("static/request-error.js", reqErrCtx);

  /** @type {string[]} */
  const sseStates = [];
  let catalogStarts = 0;
  let indexProgressFetches = 0;
  let liveBadge = { className: "file-header-badge badge-live", textContent: "Live" };
  const ctx = harness.createBrowserContext({
    console: { warn() {}, error() {}, log() {} },
    DOMException,
    CustomEvent: class {
      /** @param {string} type @param {{detail?: unknown}} [init] */
      constructor(type, init) {
        this.type = type;
        this.detail = init?.detail;
      }
    },
    Map,
    Math,
    Number,
    Object,
    Promise,
    Set,
    String,
    JSON,
    encodeURIComponent,
    document: {
      get visibilityState() {
        return harness.document.visibilityState;
      },
      addEventListener: harness.document.addEventListener,
      removeEventListener: harness.document.removeEventListener,
      querySelector: (/** @type {string} */ sel) =>
        sel === ".file-header-badge.badge-live" && liveBadge.className.includes("badge-live")
          ? liveBadge
          : null,
      getElementById: () => null,
    },
    METABROWSER_SOURCE_KIND: "filesystem",
    METABROWSER_SETTINGS: {
      SSE_HEARTBEAT_INTERVAL_MS: 15_000,
      STATUS_REQUEST_TIMEOUT_MS: 10_000,
      INDEX_PROGRESS_POLL_MS: 1_000,
    },
    _METABROWSER_SETTINGS: {
      STATUS_REQUEST_TIMEOUT_MS: 10_000,
      INDEX_PROGRESS_POLL_MS: 1_000,
    },
    MetabrowserRequestErrors: reqErrCtx.MetabrowserRequestErrors,
    INDEX_PROGRESS_POLL_MS: 1_000,
    pageConnections: { suspended: () => false, defer() {} },
    quickFileCatalogFeed: {
      start() {
        catalogStarts += 1;
      },
      onSentinelSnapshot() {},
      onCatalogChange() {},
      onIndexComplete() {},
      onResync() {},
    },
    quickFilePalette: { reconnected() {} },
    knownFileCatalog: { clear() {} },
    filterState: null,
    inventoryChangeHighlightingActive: false,
    recentEverLoaded: false,
    recentContinuity: { dirtyActiveRequest() {} },
    fileNeedsRevalidate: new Set(),
    recentFilterRefetch: { pending: () => false },
    recentRecompute: { cancel() {} },
    treeFilterModel: { observeRecentSentinel() {} },
    filesPanelUsesRecentSource: () => false,
    recentViewOwnsCurrentCursor: () => false,
    recentRepairDescriptor: () => null,
    _scheduleRecentRecompute() {},
    scheduleRecentAuthoritativeRefetch() {},
    notifyFileStoreSubscribers() {},
    retryUnreachablePreview() {},
    retryFailedExpandedSubtrees() {},
    announceUnchangedSnapshot() {},
    fileStoreApplySnapshot() {},
    fileStoreApplyChange() {},
    appendLiveEvents() {},
    renderIndexProgress() {},
    shouldRenderIndexProgress: () => false,
    indexProgressIsActive: (/** @type {any} */ meta) => Boolean(meta && meta.status === "scanning"),
    ensureTreeTruncationNote() {},
    announceScanCompletion() {},
    refreshTreeIfPendingTallies: () => Promise.resolve(),
  });

  const extracted = [
    liftDecl(/^let currentPath = null;$/m, "currentPath"),
    liftDecl(/^let currentLiveStream = null;$/m, "currentLiveStream"),
    liftDecl(/^const activeFiles = new Map\(\);[^\n]*$/m, "activeFiles"),
    liftDecl(/^const fileCache = new Map\(\);$/m, "fileCache"),
    ...[
      "indexProgressTimer",
      "indexProgressInFlight",
      "indexScanActive",
      "indexProgressLastRendered",
      "indexProgressCompletionRefreshInFlight",
      "indexProgressEtag",
      "indexProgressErrored",
      "inventoryEventSource",
      "lastInventorySnapshot",
      "catalogFeedCanStart",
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
    ].map((name) => liftDecl(new RegExp(`^var ${name} = [^\\n]*;$`, "m"), `var ${name}`)),
    liftDecl(
      /^if \(typeof window !== "undefined"\) \{\n\s*window\.__mbSubscribeSseState =[\s\S]*?^\}/m,
      "__mbSubscribeSseState",
    ),
    ...[
      "isGitRevisionSource",
      "stopIndexProgressPolling",
      "refreshIndexProgress",
      "startIndexProgressPolling",
      "closeLiveStream",
      "scopedEventSource",
      "openLiveStream",
      "flagRunEndedBadge",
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
      "_createInventoryEventSource",
      "startInventoryEventStream",
    ].map(liftFn),
  ].join("\n\n");
  vm.runInContext(extracted, ctx, { filename: "app.js:sse-watchdog" });

  const unsubState = ctx.__mbSubscribeSseState((/** @type {string} */ s) => sseStates.push(s));

  // A5: _esSilenceTimeoutMs() reads METABROWSER_SETTINGS.SSE_HEARTBEAT_INTERVAL_MS (not lowercase).
  assert.equal(ctx._esSilenceTimeoutMs(), 35_000);
  ctx.METABROWSER_SETTINGS.SSE_HEARTBEAT_INTERVAL_MS = 5_000;
  assert.equal(
    ctx._esSilenceTimeoutMs(),
    15_000,
    "A5: non-default SSE_HEARTBEAT_INTERVAL_MS honored",
  );
  ctx.METABROWSER_SETTINGS.SSE_HEARTBEAT_INTERVAL_MS = 15_000;

  harness.onRoute("GET /api/index/progress", () => {
    indexProgressFetches += 1;
    return {
      status: 200,
      etag: '"idx-done"',
      body: { status: "done", complete: true, truncated: false, indexed_files: 5 },
    };
  });

  // 1. Heartbeats keep silence watchdog alive past 35s threshold, and SSE `health.update`
  //    frames dispatch `metabrowser:health-update` on window while resetting silence activity.
  const healthUpdates = [];
  ctx.addEventListener("metabrowser:health-update", (/** @type {any} */ event) => {
    healthUpdates.push(event.detail);
  });
  ctx.startInventoryEventStream();
  const es1 = harness.latestEventSource("/api/events");
  assert.ok(es1);
  es1.open();
  assert.equal(ctx.__mbSseState, "ok");
  assert.equal(catalogStarts, 1);
  const wireHealthUpdate = {
    type: "health.update",
    level: "offline",
    state: "offline",
    recovery_epoch: 1,
    host: "api.github.com",
    cause: "connect_timeout",
  };
  es1.emit("health.update", wireHealthUpdate);
  assert.deepEqual(
    healthUpdates,
    [wireHealthUpdate],
    "A1: app.js SSE health.update dispatches metabrowser:health-update with parsed payload",
  );
  await harness.advance(15_000);
  assert.equal(es1.emitHeartbeat(), true);
  await harness.advance(15_000);
  assert.equal(es1.emitHeartbeat(), true);
  await harness.advance(15_000);
  assert.equal(es1.closed, false, "R24: named heartbeats keep EventSource alive across 45s");
  assert.equal(harness.eventSourceStats().created, 1);

  // 2. Half-open frozen socket triggers silence watchdog at 2*15s+5s = 35s -> closes & reconnects immediately.
  es1.freeze();
  await harness.advance(35_000);
  assert.equal(es1.closed, true, "R24: silence watchdog closes frozen half-open EventSource");
  assert.equal(ctx.__mbSseState, "reconnecting");
  const es2 = harness.latestEventSource("/api/events");
  assert.ok(es2 && es2 !== es1, "R24: silence watchdog immediately opens replacement EventSource");

  // 3. Pending reconnect backoff is cancelled immediately on window "online" and document "visibilitychange".
  es2.open();
  for (let i = 0; i < 5; i += 1) {
    es2.error();
  }
  assert.equal(ctx.__mbSseState, "unreachable");
  assert.equal(es2.closed, true);
  assert.deepEqual(harness.timerDelays(), [2000], "backoff timer armed after 5 consecutive errors");
  harness.transitionNavigatorOnline(true);
  const es3 = harness.latestEventSource("/api/events");
  assert.ok(es3 && es3 !== es2, "R24: online event cancels backoff and reconnects immediately");

  es3.open();
  for (let i = 0; i < 5; i += 1) {
    es3.error();
  }
  assert.equal(es3.closed, true);
  assert.deepEqual(harness.timerDelays(), [2000]);
  harness.transitionVisibility("hidden");
  harness.transitionVisibility("visible");
  const es4 = harness.latestEventSource("/api/events");
  assert.ok(es4 && es4 !== es3, "R24: visibilitychange visible cancels backoff immediately");

  // 4. Wall-clock sleep/wake jump > 30s triggers immediate reconnect on wake.
  es4.open();
  harness.jumpWallClock(31_000);
  harness.transitionVisibility("hidden");
  harness.transitionVisibility("visible");
  const es5 = harness.latestEventSource("/api/events");
  assert.ok(es5 && es5 !== es4, "R24: >30s wall-clock sleep jump triggers immediate reconnect");

  // 5. R30(a): failed refreshIndexProgress restarts automatically on SSE onopen.
  harness.setPlaneA("refused");
  ctx.startIndexProgressPolling();
  await harness.settle();
  assert.equal(ctx.indexProgressErrored, true);
  assert.equal(ctx.indexProgressTimer, null, "non-timeout error stops progress interval");
  harness.setPlaneA("ok");
  const fetchesBeforeOpen = indexProgressFetches;
  es5.open();
  await harness.settle();
  assert.equal(
    indexProgressFetches,
    fetchesBeforeOpen + 1,
    "R30: SSE onopen restarts errored index-progress polling",
  );
  assert.equal(ctx.indexProgressErrored, false);

  // 6. R30(b): /api/stream permanent onerror marks Failed (not Run ended); clean closed marks Run ended.
  vm.runInContext('currentPath = "run.jsonl";', ctx);
  liveBadge = { className: "file-header-badge badge-live", textContent: "Live" };
  ctx.openLiveStream("run.jsonl", 0);
  const liveEs1 = harness.latestEventSource("/api/stream");
  assert.ok(liveEs1);
  liveEs1.error({ permanent: true });
  assert.equal(liveBadge.textContent, "Failed", "R30: /api/stream onerror does not say Run ended");
  assert.ok(liveBadge.className.includes("badge-failed"));

  liveBadge = { className: "file-header-badge badge-live", textContent: "Live" };
  ctx.openLiveStream("run.jsonl", 0);
  const liveEs2 = harness.latestEventSource("/api/stream");
  assert.ok(liveEs2);
  liveEs2.emit("closed", {});
  assert.equal(liveBadge.textContent, "Run ended", "R30: clean closed event says Run ended");
  assert.ok(liveBadge.className.includes("badge-completed"));

  unsubState();
  ctx.parkInventoryEventStream();
  ctx.stopIndexProgressPolling();
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "sse_watchdog_wake_and_stream_recovery",
    passed: true,
    modules: ["static/app.js"],
    metrics: {
      reconnects: harness.eventSourceStats().reconnect,
      sseStatesObserved: sseStates.length,
      indexProgressRecovered: indexProgressFetches >= 1,
    },
  };
}

/** Helper: load only `static/request-error.js` on *harness* (avoids parsing 10k-line `plugin-sdk-views.js`). */
function loadRequestErrors(harness) {
  const ctx = harness.createBrowserContext();
  loadProductionScript("static/request-error.js", ctx);
  return ctx;
}

/** Scenario 12: Tiered `withRequestDeadline` across all 7 R18 sites + `file-watches` retry + `catalog-feed` visibility pause (`R18`). */
async function scenarioClientDeadlinesAndWatchCatalogRecovery() {
  const pullFixture = loadPullPageFixture();

  // 1. pull-page.js pump() (`pull-markdown`) + warmGuide() deadlines free MARKDOWN_CONCURRENCY=2 slots.
  let markdownRendered = 0;
  {
    const harness = createConnectivityHarness({ nowMs: Date.parse("2026-12-25T12:00:00Z") });
    const ctx = loadRequestErrors(harness);
    const { errors } = await harness.loadOperationalRequests();
    const pullPage = await loadProductionModule("builtin_plugins/github/pull-page.js");

    const recordWith3Parts = {
      ...pullFixture.current.body,
      record: {
        ...pullFixture.current.body.record,
        pull: { ...pullFixture.current.body.record.pull, body: "Description text" },
        issue_comments: [
          {
            id: "c1",
            body: "Comment one",
            author: { login: "alice" },
            created_at: "2026-09-17T11:00:00Z",
          },
          {
            id: "c2",
            body: "Comment two",
            author: { login: "bob" },
            created_at: "2026-09-17T11:05:00Z",
          },
        ],
      },
    };
    harness.onRoute("GET /api/plugin/github/pull", () => ({
      status: 200,
      etag: '"p7-md"',
      body: recordWith3Parts,
    }));
    let mdCalls = 0;
    harness.onRoute("GET /api/plugin/github/pull-markdown", (req) => {
      mdCalls += 1;
      // Hold the first two concurrent requests forever to saturate MARKDOWN_CONCURRENCY = 2.
      if (mdCalls <= 2) {
        return { hold: true };
      }
      return {
        status: 200,
        body: {
          html: `<p>rendered ${req.search}</p>`,
          record_revision: recordWith3Parts.record_revision,
        },
      };
    });
    const unavailableParts = [];
    const ctrl = pullPage.createPullController(
      {
        errors,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        isOnline: () => harness.navigator.onLine,
        render() {},
        renderMarkdown() {
          markdownRendered += 1;
        },
        textUnavailable: (/** @type {string} */ part) => unavailableParts.push(part),
        navigate() {},
        switchPin: async () => ({ kind: "abandoned" }),
      },
      { number: 7, tab: "" },
    );
    await ctrl.start();
    await harness.settle();
    ctrl.requestMarkdown("body");
    ctrl.requestMarkdown("issue_comment/c1");
    ctrl.requestMarkdown("issue_comment/c2");
    await harness.settle();
    assert.equal(mdCalls, 2, "R18: first 2 hung pull-markdown calls saturate MARKDOWN_CONCURRENCY");
    await harness.advance(pullPage.MARKDOWN_REQUEST_TIMEOUT_MS);
    assert.equal(
      mdCalls,
      3,
      "R18: deadline aborts hung pull-markdown calls and pumps queued 3rd part",
    );
    assert.equal(unavailableParts.length, 2, "R18: timed-out parts report textUnavailable");
    assert.equal(markdownRendered, 1, "R18: 3rd part renders after slots freed");
    ctrl.dispose();

    // warmGuide deadline cleans up warmingDescriptions when hung.
    const prevWin = globalThis.window;
    const prevFetch = globalThis.fetch;
    const prevAbortSignal = globalThis.AbortSignal;
    let warmCalls = 0;
    try {
      globalThis.AbortSignal = /** @type {any} */ (harness.AbortSignal);
      globalThis.window = /** @type {any} */ ({
        MetabrowserRequestErrors: ctx.MetabrowserRequestErrors,
      });
      globalThis.fetch = /** @type {any} */ (
        (url, init) => {
          if (String(url).includes("pull-markdown")) {
            warmCalls += 1;
            if (warmCalls === 1) {
              return new Promise((_res, rej) => {
                init?.signal?.addEventListener("abort", () => rej(init.signal.reason), {
                  once: true,
                });
              });
            }
            return Promise.resolve({
              ok: true,
              json: async () => ({ html: "<p>warmed</p>", record_revision: "w".repeat(64) }),
            });
          }
          return Promise.resolve({
            ok: true,
            text: async () =>
              JSON.stringify({ step: 1, record_revision: "w".repeat(64), references: [] }),
          });
        }
      );
      const env = {
        number: 77,
        source: "warm-src",
        record_revision: "w".repeat(64),
        head_moved: false,
        record: { pull: { body: "Guide\n\n```guided-review\nsteps: []\n```\n" } },
      };
      pullPage.warmGuide(/** @type {any} */ (env));
      await harness.advance(pullPage.MARKDOWN_REQUEST_TIMEOUT_MS);
      // Slot freed on timeout: second warmGuide starts a fresh fetch and succeeds!
      pullPage.warmGuide(/** @type {any} */ (env));
      await harness.settle();
      assert.equal(warmCalls, 2, "R18: warmGuide timeout releases warmingDescriptions lock");
    } finally {
      globalThis.window = prevWin;
      globalThis.fetch = prevFetch;
      globalThis.AbortSignal = prevAbortSignal;
    }
  }

  // 2. guide-reads.js deadline aborts hung guided-review and clears `flights` map so retry succeeds.
  let guideRetriesSucceeded = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    const { createGuideReads, GUIDE_READ_TIMEOUT_MS } = await loadProductionModule(
      "builtin_plugins/github/guide-reads.js",
    );
    const prevAbortSignal = globalThis.AbortSignal;
    try {
      globalThis.AbortSignal = /** @type {any} */ (harness.AbortSignal);
      let calls = 0;
      const reads = createGuideReads({
        errors: ctx.MetabrowserRequestErrors,
        fetch: (_url, signal) => {
          calls += 1;
          if (calls === 1) {
            return new Promise((_res, rej) => {
              signal.addEventListener("abort", () => rej(signal.reason), { once: true });
            });
          }
          return Promise.resolve({
            ok: true,
            text: async () => JSON.stringify({ step: 1, record_revision: "rev-1", references: [] }),
          });
        },
      });
      let firstError = null;
      const p1 = reads.read("number=7", 1, "rev-1", false).catch((err) => {
        firstError = err;
      });
      await harness.advance(GUIDE_READ_TIMEOUT_MS);
      await p1;
      assert.ok(firstError !== null, "R18: hung guide read rejects on deadline");
      const second = await reads.read("number=7", 1, "rev-1", false);
      assert.equal(calls, 2, "R18: flights map cleaned up on timeout so retry starts fresh fetch");
      assert.equal(/** @type {any} */ (second).step, 1);
      guideRetriesSucceeded = true;
    } finally {
      globalThis.AbortSignal = prevAbortSignal;
    }
  }

  // 3. diff/index.js markdownLayer.load propagates deadline AbortSignal into fetchPluginData.
  let diffSignalPropagated = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    const prevWin = globalThis.window;
    const prevAbortSignal = globalThis.AbortSignal;
    /** @type {Array<{plugin: string, hook: string, signal?: AbortSignal}>} */
    const diffFetches = [];
    /** @type {any} */
    let registeredDiff = null;
    try {
      globalThis.AbortSignal = /** @type {any} */ (harness.AbortSignal);
      globalThis.window = /** @type {any} */ ({
        METABROWSER_SETTINGS: { BUILD_TAG: "b", STORE_TAG: "s" },
        MetabrowserRequestErrors: ctx.MetabrowserRequestErrors,
        metabrowser: {
          errors: ctx.MetabrowserRequestErrors,
          plugins: { load: () => Promise.resolve() },
          registerView(_k, _v, spec) {
            registeredDiff = spec;
          },
          fetchPluginData(plugin, hook, _params, opts) {
            diffFetches.push({ plugin, hook, signal: opts?.signal });
            if (diffFetches.length === 1) {
              return new Promise((_res, rej) => {
                opts?.signal?.addEventListener("abort", () => rej(opts.signal.reason), {
                  once: true,
                });
              });
            }
            return Promise.resolve({ status: "ready", view: "concise", blocks: [] });
          },
        },
      });
      await loadProductionModule("builtin_plugins/diff/index.js");
      assert.ok(registeredDiff?.prefetchMarkdown);
      const comparison = {
        left: "a",
        right: "b",
        base_policy: "merge_base",
        rendered_route: "/api/plugin/github/pull-rendered-diff?number=7",
      };
      const payload = {
        manifest: {
          files: [
            {
              id: "f1",
              availability: "ready",
              old: { entry_type: "file", path: "README.md" },
              new: { entry_type: "file", path: "README.md" },
              status: "modified",
            },
          ],
        },
      };
      const firstRun = registeredDiff.prefetchMarkdown(
        comparison,
        payload,
        new AbortController().signal,
      );
      await harness.advance(15_000);
      await firstRun;
      assert.equal(diffFetches.length, 1);
      assert.ok(
        diffFetches[0].signal instanceof AbortSignal,
        "R18: diff load passes deadline signal to fetchPluginData",
      );
      assert.equal(diffFetches[0].signal.aborted, true, "R18: hung rendered-diff aborts at 15s");
      await registeredDiff.prefetchMarkdown(comparison, payload, new AbortController().signal);
      assert.equal(diffFetches.length, 2, "R18: pending slot freed so subsequent diff load runs");
      diffSignalPropagated = true;
    } finally {
      globalThis.window = prevWin;
      globalThis.AbortSignal = prevAbortSignal;
    }
  }

  // 4. source-freshness.js goWith() POST /api/source/pin deadline + qualified status follow-up signal.
  let freshnessPinRecovered = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    loadProductionScript("static/formatters.js", ctx);
    loadProductionScript("static/source-freshness.js", ctx);
    let pinCalls = 0;
    const freshnessRecorded = loadFixture("source-freshness-responses.json");
    const movedStatus = {
      ...freshnessRecorded.stale,
      refreshable: true,
      refreshing: false,
      stale: false,
      follows: true,
      pin: "b".repeat(40),
      ref: "refs/remotes/origin/topic",
      ref_name: "topic",
      latest: "b".repeat(40),
      last_error: null,
    };
    harness.onRoute("GET /api/source/status", () => ({
      status: 200,
      etag: '"st-1"',
      body: movedStatus,
    }));
    harness.onRoute("POST /api/source/refresh", () => ({
      status: 200,
      body: { refresh: "fresh", status: movedStatus },
    }));
    harness.onRoute("POST /api/source/pin", () => {
      pinCalls += 1;
      if (pinCalls === 1) {
        return { hold: true };
      }
      return { status: 200, body: { view_href: "/view/" } };
    });
    let reloaded = 0;
    const ctrl = ctx.MetabrowserSourceFreshness.createController(
      {
        operations: ctx.MetabrowserRequestErrors,
        timeoutMs: 10_000,
        request: harness.request,
        schedule: harness.schedule,
        cancel: harness.cancel,
        now: harness.nowMs,
        isVisible: harness.isVisible,
        address: () => "/view/",
        navigate() {},
        reload() {
          reloaded += 1;
        },
        render() {},
      },
      { shown: { pin: "a".repeat(40), ref: "refs/remotes/origin/topic" } },
    );
    await ctrl.start();
    await harness.settle();
    assert.equal(pinCalls, 1, "follow started POST /api/source/pin");
    await harness.advance(10_000);
    // Timeout released the hung follow; pressing Refresh resets following and retries cleanly!
    await ctrl.requestRefresh();
    await harness.settle();
    assert.equal(pinCalls, 2, "R18: timed-out source-freshness pin recovers cleanly on retry");
    assert.equal(reloaded, 1);
    ctrl.dispose();
    freshnessPinRecovered = true;

    // Verify source-freshness.js qualified status follow-up forwards `options.signal`.
    const freshnessSrc = fs.readFileSync(
      resolveProductionPath("static/source-freshness.js"),
      "utf8",
    );
    assert.ok(
      /fetch\(STATUS_ROUTE,\s*\{\s*cache:\s*"no-store",\s*signal:\s*options\.signal/m.test(
        freshnessSrc,
      ),
      "R18: source-freshness qualified follow-up forwards options.signal",
    );
  }

  // 5. source-ref-selector.js + plugin-sdk-views.js inline ref menu POST /api/source/pin deadlines.
  let refPinDeadlinesVerified = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    loadProductionScript("static/source-ref-selector.js", ctx);
    // Verify source-ref-selector mount wraps PIN_ROUTE in withRequestDeadline.
    const refSelSrc = fs.readFileSync(
      resolveProductionPath("static/source-ref-selector.js"),
      "utf8",
    );
    assert.ok(
      refSelSrc.includes("route === REFRESH_ROUTE || route === PIN_ROUTE"),
      "R18: source-ref-selector wraps PIN_ROUTE in withRequestDeadline",
    );

    // Verify plugin-sdk-views.js visitRef POST /api/source/pin times out and unlocks pin guard.
    let pinAttempts = 0;
    let holdReleases = 0;
    ctx.METABROWSER_SETTINGS = { STATUS_REQUEST_TIMEOUT_MS: 10_000 };
    ctx.location = { assign() {} };
    ctx.MetabrowserSourcePinGuard = {
      hold(/** @type {Promise<boolean>} */ p) {
        p.then(() => {
          holdReleases += 1;
        });
        return true;
      },
    };
    ctx.fetch = (/** @type {string} */ _url, /** @type {any} */ init) => {
      pinAttempts += 1;
      if (pinAttempts === 1) {
        return new Promise((_res, rej) => {
          init?.signal?.addEventListener("abort", () => rej(init.signal.reason), { once: true });
        });
      }
      return Promise.resolve({ status: 200 });
    };
    // Trigger inline ref menu via metabrowser.refChip click path or inspect menu click.
    const sdkSrc = fs.readFileSync(resolveProductionPath("static/plugin-sdk-views.js"), "utf8");
    const visitMatch = sdkSrc.match(
      /^ {2}async function visitRef\(data, status\) \{[\s\S]*?^ {2}\}/m,
    );
    assert.ok(visitMatch);
    const visitCtx = vm.createContext({
      global: ctx,
      AbortSignal: harness.AbortSignal,
      Number,
      Boolean,
      Promise,
      JSON,
      refMenuIsSwitching: false,
      createLoadingProgress: (kind, label) => ({ kind, label }),
    });
    vm.runInContext(visitMatch[0], visitCtx, { filename: "plugin-sdk-views.js:visitRef" });
    const statusEl = {
      textContent: "",
      ownerDocument: {},
      replaceChildren() {},
    };
    const firstVisit = visitCtx.visitRef({ ref: "refs/heads/main" }, statusEl);
    await harness.advance(10_000);
    await firstVisit;
    assert.equal(
      visitCtx.refMenuIsSwitching,
      false,
      "R18: visitRef timeout unlocks refMenuIsSwitching",
    );
    assert.equal(holdReleases, 1, "R18: visitRef timeout releases MetabrowserSourcePinGuard");
    await visitCtx.visitRef({ ref: "refs/heads/main" }, statusEl);
    assert.equal(pinAttempts, 2, "R18: second visitRef succeeds after first timed out");
    refPinDeadlinesVerified = true;
  }

  // 6. file-watches.js: deadline + bounded exponential retry + hidden cancel + online immediate retry.
  let fileWatchRecovered = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    ctx.METABROWSER_SETTINGS = { STATUS_REQUEST_TIMEOUT_MS: 10_000 };
    ctx.metabrowserEventConnection = "c1";
    loadProductionScript("static/file-watches.js", ctx);

    let postCalls = 0;
    const watches = ctx.MetabrowserFileWatches.createFileWatches({
      connection: "c1",
      hidden: false,
      setTimeout: harness.setTimeout,
      clearTimeout: harness.clearTimeout,
      post: async () => {
        postCalls += 1;
        if (postCalls <= 3) {
          throw new Error("unreachable");
        }
        return { status: 200, body: { generation: "g2" } };
      },
    });
    /** @type {Array<{state: string, reason: string | null}>} */
    const states = [];
    const dispose = watches.watch("data.csv", {
      onChange() {},
      onState(state, reason) {
        states.push({ state, reason });
      },
    });
    await harness.settle();
    assert.equal(postCalls, 1);
    assert.deepEqual(states.at(-1), { state: "waiting", reason: "unreachable" });
    assert.deepEqual(harness.timerDelays(), [1000], "R18: 1st watch retry at 1s");

    await harness.advance(1000);
    assert.equal(postCalls, 2);
    assert.deepEqual(harness.timerDelays(), [2000], "R18: 2nd watch retry backs off to 2s");

    await harness.advance(2000);
    assert.equal(postCalls, 3);
    assert.deepEqual(harness.timerDelays(), [4000], "R18: 3rd watch retry backs off to 4s");

    // Hiding cancels pending retry timer cleanly.
    watches.hidden(true);
    assert.deepEqual(harness.timerDelays(), [], "R18: hidden cancels watch retry timer");
    watches.hidden(false);
    await harness.settle();
    assert.equal(postCalls, 4, "R18: showing tab retries watch immediately");
    assert.equal(states.at(-1)?.state, "live");
    // Also verify shared post() wraps POST /api/events/watch in withRequestDeadline + online() resumes immediately.
    watches.online();
    let deadlineWatchCalls = 0;
    const prevGlobalFetch = globalThis.fetch;
    ctx.fetch = (/** @type {string} */ _url, /** @type {any} */ init) => {
      deadlineWatchCalls += 1;
      if (deadlineWatchCalls === 1) {
        return new Promise((_res, rej) => {
          init?.signal?.addEventListener("abort", () => rej(init.signal.reason), { once: true });
        });
      }
      return Promise.resolve({
        status: 200,
        json: async () => ({ generation: "g-live" }),
      });
    };
    const sharedWatches = ctx.MetabrowserFileWatches.shared();
    const sharedStates = [];
    const disposeShared = sharedWatches.watch("live.csv", {
      onChange() {},
      onState(state, reason) {
        sharedStates.push({ state, reason });
      },
    });
    await harness.advance(10_000);
    assert.equal(deadlineWatchCalls, 1, "R18: hung POST /api/events/watch started");
    assert.deepEqual(
      sharedStates.at(-1),
      { state: "waiting", reason: "unreachable" },
      "R18: hung POST /api/events/watch aborts at 10s deadline",
    );
    harness.transitionNavigatorOnline(true);
    await harness.settle();
    assert.equal(
      deadlineWatchCalls,
      2,
      "R18: online event retries unreachable file watch immediately",
    );
    assert.equal(sharedStates.at(-1)?.state, "live");
    disposeShared();
    globalThis.fetch = prevGlobalFetch;

    dispose();
    assert.deepEqual(harness.timerDelays(), []);
    fileWatchRecovered = true;
  }

  // 7. catalog-feed.js: pauses retry when hidden, resumes immediately on visible / online.
  let catalogFeedPausedHidden = false;
  {
    const harness = createConnectivityHarness();
    const ctx = loadRequestErrors(harness);
    loadProductionScript("static/catalog-feed.js", ctx);

    let catalogCalls = 0;
    const feed = ctx.MetabrowserCatalogFeed.create({
      catalog: {
        beginBulkSnapshot: () => ({
          cancel() {},
          enqueueCatalogChange() {},
          enqueueEventChange() {},
          step: () => ({ candidateVisits: 0, cancelled: false, done: true, workItems: 1 }),
        }),
        beginCatalogChange: () => null,
        beginEventChange: () => null,
        applyCatalogChange: () => ({ candidateVisits: 0, changed: true, workItems: 1 }),
        applyEventChange: () => ({ candidateVisits: 0, changed: true, workItems: 1 }),
        markComplete() {},
        markIncomplete() {},
        markTruncated() {},
      },
      fetchImpl: async () => {
        catalogCalls += 1;
        if (catalogCalls === 1) {
          throw new Error("offline");
        }
        return /** @type {any} */ ({
          ok: true,
          status: 200,
          headers: new Headers({ etag: '"cat-2"' }),
          text: async () => JSON.stringify({ complete: true, truncated: false, files: [] }),
        });
      },
      scheduleRetry: harness.setTimeout,
      cancelRetry: harness.clearTimeout,
      yieldControl: () => Promise.resolve(),
    });
    feed.start();
    await harness.settle();
    assert.equal(catalogCalls, 1);
    assert.deepEqual(harness.timerDelays(), [2000], "R18: visible failure schedules 2s retry");

    // Hide tab -> cancels pending retry timer; advancing 60s sends 0 fetches!
    harness.transitionVisibility("hidden");
    assert.deepEqual(harness.timerDelays(), [], "R18: hiding tab pauses catalog-feed retry");
    await harness.advance(60_000);
    assert.equal(catalogCalls, 1, "R18: zero catalog retries while hidden");

    // Show tab -> resumes immediately and completes!
    harness.transitionVisibility("visible");
    await harness.settle();
    assert.equal(catalogCalls, 2, "R18: returning visible resumes paused catalog-feed immediately");
    assert.deepEqual(harness.timerDelays(), []);
    feed.dispose();
    catalogFeedPausedHidden = true;
  }

  return {
    name: "client_request_deadlines_and_watch_catalog_recovery",
    passed: true,
    modules: [
      "builtin_plugins/github/pull-page.js",
      "builtin_plugins/github/guide-reads.js",
      "builtin_plugins/diff/index.js",
      "static/source-freshness.js",
      "static/source-ref-selector.js",
      "static/plugin-sdk-views.js",
      "static/file-watches.js",
      "static/catalog-feed.js",
    ],
    metrics: {
      markdownRendered,
      guideRetriesSucceeded,
      diffSignalPropagated,
      freshnessPinRecovered,
      refPinDeadlinesVerified,
      fileWatchRecovered,
      catalogFeedPausedHidden,
    },
  };
}

/** Scenario 13: Centralized projection store connectivity, visibility, deadlines, backoff, and reconnect recovery (`R32`). */
async function scenarioProjectionStoreConnectivityAndVisibility() {
  const harness = createConnectivityHarness({
    nowMs: Date.parse("2026-12-25T12:00:00Z"),
    onLine: false,
    planeB: "offline",
  });
  const ctx = loadProductionSdkStack(harness);
  const { createObjectStore, registerPulseProjections } = ctx.MetabrowserObjectStore;

  let gitPulseCalls = 0;
  let gitPulseIndexing = true;
  let metaRefreshing = false;
  let metaPostFailuresRemaining = 0;
  let metaPollFailuresRemaining = 0;

  harness.onRoute("GET /api/git/pulse", () => {
    gitPulseCalls += 1;
    return {
      status: 200,
      body: {
        is_repo: true,
        generation: "gp-1",
        progress: { state: gitPulseIndexing ? "indexing" : "ready", commits_scanned: 10 },
        totals: { commits_default: 10, commits_all: 10 },
        top_contributors: [],
      },
    };
  });
  harness.onRoute("GET /api/git/pulse/commits", () => ({
    status: 200,
    body: {
      is_repo: true,
      generation: "gpc-1",
      progress: { state: "ready", commits_scanned: 10 },
      available: true,
      commits: [],
    },
  }));
  harness.onRoute("GET /api/git/contributors", () => ({
    status: 200,
    body: {
      is_repo: true,
      generation: "gc-1",
      progress: { state: "ready", commits_scanned: 10 },
      rows: [],
      next_after: null,
    },
  }));
  harness.onRoute("GET /api/git/contributor", () => ({
    status: 200,
    body: {
      is_repo: true,
      generation: "gct-1",
      progress: { state: "ready", commits_scanned: 10 },
      contributor: null,
      recent_commits: [],
    },
  }));
  harness.onRoute("GET /api/updates", () => ({
    status: 200,
    body: { is_repo: true, generation: "u-1", rows: [], sources: [] },
  }));

  harness.onRoute("GET /api/plugin/github/repo-metadata", () => {
    if (metaPollFailuresRemaining > 0) {
      metaPollFailuresRemaining -= 1;
      return { status: 503, body: { error: "temporary", code: "network_error" } };
    }
    return {
      status: 200,
      body: {
        state: metaRefreshing ? "stale" : "absent",
        reason: "not_cached",
        refreshing: metaRefreshing,
        revision: metaRefreshing ? null : "m-1",
        repository: null,
        releases: [],
      },
    };
  });
  harness.onRoute("POST /api/plugin/github/repo-metadata-refresh", () => {
    if (metaPostFailuresRemaining > 0) {
      metaPostFailuresRemaining -= 1;
      return { status: 503, body: { error: "offline", code: "network_error" } };
    }
    metaRefreshing = false;
    return {
      status: 202,
      body: {
        refresh: "started",
        repo_metadata: {
          state: "current",
          refreshing: false,
          revision: "m-2",
          repository: { standing: { stars: 42 } },
          releases: [],
        },
      },
    };
  });

  harness.onRoute("GET /api/plugin/github/contributors", () => ({
    status: 200,
    body: { state: "absent", refreshing: false, profiles: {}, last_refresh: null },
  }));
  harness.onRoute("POST /api/plugin/github/contributors-refresh", () => ({
    status: 202,
    body: {
      refresh: "started",
      contributors: {
        state: "current",
        refreshing: false,
        profiles: { octocat: { login: "octocat" } },
      },
    },
  }));

  harness.onRoute("GET /api/plugin/github/activity", () => ({
    status: 200,
    body: { state: "absent", refreshing: false, last_refresh: null, releases: [] },
  }));
  harness.onRoute("POST /api/plugin/github/activity-refresh", () => ({
    status: 202,
    body: {
      refresh: "started",
      activity: { state: "current", refreshing: false, revision: "a-2", releases: [] },
    },
  }));

  harness.onRoute("GET /api/plugin/github/releases", () => ({
    status: 200,
    body: { state: "absent", backing: "releases", refreshing: false, rows: [], complete: false },
  }));
  harness.onRoute("POST /api/plugin/github/releases-refresh", () => ({
    status: 202,
    body: {
      refresh: "started",
      releases: {
        state: "current",
        backing: "releases",
        refreshing: false,
        revision: "r-2",
        rows: [],
        complete: true,
      },
    },
  }));

  const store = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    isOnline: () => harness.navigator.onLine,
    isVisible: harness.isVisible,
  });
  registerPulseProjections(store, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    maxPolls: 3,
  });

  // 1. Offline: all 5 local Git/updates projections run at full speed; all 4 GitHub projections send 0 POSTs!
  const pGitPulse = store.projection({ name: "git-pulse" });
  const pGitCommits = store.projection({ name: "git-pulse-commits" });
  const pGitContribs = store.projection({ name: "git-contributors" });
  const pGitContrib = store.projection({ name: "git-contributor", params: { id: "git:alice" } });
  const pUpdates = store.projection({ name: "updates" });

  const pMeta = store.projection({ name: "repo-metadata" });
  const pGhContribs = store.projection({
    name: "github-contributors",
    params: { login: "octocat" },
  });
  const pGhActivity = store.projection({ name: "github-activity" });
  const pGhReleases = store.projection({ name: "github-releases" });

  await harness.settle();
  assert.equal(pGitCommits.freshness(), "current", "R32: git-pulse-commits works offline");
  assert.equal(pGitContribs.freshness(), "current", "R32: git-contributors works offline");
  assert.equal(pGitContrib.freshness(), "current", "R32: git-contributor works offline");
  assert.equal(pUpdates.freshness(), "current", "R32: updates works offline");
  assert.equal(
    harness.upstreamCount(),
    0,
    "R32: all 4 GitHub projections send zero automatic POSTs while offline",
  );

  // 2. Visibility pause: git-pulse is polling at 200ms with maxPolls=3. Hide for 30s -> 0 polls & maxPolls preserved!
  const gitCallsBeforeHide = gitPulseCalls;
  harness.setVisibilityState("hidden");
  store.notifyVisibility(false);
  await harness.advance(30_000);
  assert.equal(gitPulseCalls, gitCallsBeforeHide, "R32: zero 200ms polls while hidden");

  // Show tab -> polling resumes without having burned maxPolls and settles to ready!
  gitPulseIndexing = false;
  harness.setVisibilityState("visible");
  store.notifyVisibility(true);
  await harness.advance(200);
  assert.equal(gitPulseCalls, gitCallsBeforeHide + 1, "R32: visibility return resumes polling");
  assert.equal(pGitPulse.freshness(), "current");

  // 3. Reconnect online: all 4 GitHub projections automatically trigger POST refresh (none latched offline)!
  metaPostFailuresRemaining = 1; // Force first POST on repo-metadata to fail 503 to verify non-latching!
  harness.setPlaneB("online");
  harness.setNavigatorOnLine(true);
  store.notifyConnectivity(true);
  await harness.settle();

  const upstreamAfterFirstOnline = new Set(
    harness
      .takeRequests()
      .filter((r) => r.plane === "planeBUpstream")
      .map((r) => r.pathname),
  );
  for (const route of [
    "/api/plugin/github/repo-metadata-refresh",
    "/api/plugin/github/contributors-refresh",
    "/api/plugin/github/activity-refresh",
    "/api/plugin/github/releases-refresh",
  ]) {
    assert.ok(
      upstreamAfterFirstOnline.has(route),
      `R32: online reconnect automatically resumed ${route}`,
    );
  }

  // Because repo-metadata's POST failed with 503 (transport error), its latch reset; next connectivity notify retries and succeeds!
  store.notifyConnectivity(true);
  await harness.settle();
  assert.equal(pMeta.get()?.repository?.standing?.stars, 42, "R32: transport error never latches");

  // 4. Poll read failure backoff: exponential backoff (1s -> 2s) on poll errors instead of 250ms hammering, then recovers!
  pMeta.release();
  pGitPulse.release();
  pGitCommits.release();
  pGitContribs.release();
  pGitContrib.release();
  pUpdates.release();
  pGhContribs.release();
  pGhActivity.release();
  pGhReleases.release();

  const backoffStore = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    isOnline: () => true,
    isVisible: () => true,
  });
  registerPulseProjections(backoffStore, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    maxPolls: 10,
  });
  metaRefreshing = true;
  const pBackoff = backoffStore.projection({ name: "repo-metadata" });
  await harness.settle();
  assert.deepEqual(harness.timerDelays(), [250]);
  metaPollFailuresRemaining = 2;
  await harness.advance(250);
  assert.deepEqual(harness.timerDelays(), [1000], "R32: 1st poll read failure backs off to 1s");
  await harness.advance(1000);
  assert.deepEqual(harness.timerDelays(), [2000], "R32: 2nd poll read failure backs off to 2s");
  metaRefreshing = false;
  await harness.advance(2000);
  assert.equal(pBackoff.freshness(), "current", "R32: poll recovers automatically after backoff");
  pBackoff.release();

  // 5. fetchWithDeadline bounds hung projection requests at requestTimeoutMs.
  harness.onRoute("GET /api/git/pulse", () => ({ hold: true }));
  const hungStore = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: null }),
  });
  registerPulseProjections(hungStore, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    requestTimeoutMs: 5_000,
  });
  const pHung = hungStore.projection({ name: "git-pulse" });
  await harness.advance(5_000);
  assert.equal(pHung.freshness(), "error", "R32: hung projection GET times out at deadline");
  pHung.release();

  // 6. A2: Stale network_error backoff holds clear immediately on notifyConnectivity(true)
  // across all 4 GitHub projections, while rate_limit holds remain respected, and failed
  // initial GETs (lastSnapshot === null) recover on reconnect.
  const backoffRetryAt = new Date(harness.nowMs() + 300_000).toISOString();
  const networkErrAt = new Date(harness.nowMs() - 5_000).toISOString();
  const backoffEnvelope = {
    last_refresh: { outcome: "network_error", at: networkErrAt, message: "offline" },
    hold: { reason: "backoff", retry_at: backoffRetryAt },
  };
  let failInitialMetaGet = false;
  let rateLimitMeta = false;
  harness.onRoute("GET /api/plugin/github/repo-metadata", () => {
    if (failInitialMetaGet) {
      return { status: 503, body: { error: "offline", code: "network_error" } };
    }
    if (rateLimitMeta) {
      return {
        status: 200,
        body: {
          state: "absent",
          refreshing: false,
          last_refresh: { outcome: "rate_limited", at: networkErrAt, reset_at: backoffRetryAt },
          hold: { reason: "rate_limit", retry_at: backoffRetryAt },
          repository: null,
          releases: [],
        },
      };
    }
    return {
      status: 200,
      body: {
        state: "absent",
        refreshing: false,
        ...backoffEnvelope,
        repository: null,
        releases: [],
      },
    };
  });
  harness.onRoute("GET /api/plugin/github/contributors", () => ({
    status: 200,
    body: { state: "absent", refreshing: false, profiles: {}, ...backoffEnvelope },
  }));
  harness.onRoute("GET /api/plugin/github/activity", () => ({
    status: 200,
    body: { state: "absent", refreshing: false, releases: [], ...backoffEnvelope },
  }));
  harness.onRoute("GET /api/plugin/github/releases", () => ({
    status: 200,
    body: {
      state: "absent",
      backing: "releases",
      refreshing: false,
      rows: [],
      complete: false,
      ...backoffEnvelope,
    },
  }));

  harness.setPlaneB("offline");
  harness.setNavigatorOnLine(false);
  const recoveryStore = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    isOnline: () => harness.navigator.onLine,
    isVisible: () => true,
  });
  registerPulseProjections(recoveryStore, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    maxPolls: 3,
  });
  const rMeta = recoveryStore.projection({ name: "repo-metadata" });
  const rContribs = recoveryStore.projection({
    name: "github-contributors",
    params: { login: "octocat" },
  });
  const rActivity = recoveryStore.projection({ name: "github-activity" });
  const rReleases = recoveryStore.projection({ name: "github-releases" });
  await harness.settle();
  harness.takeRequests();

  // Reconnect online: all 4 GitHub projections clear the stale network_error backoff hold immediately!
  harness.setPlaneB("online");
  harness.setNavigatorOnLine(true);
  recoveryStore.notifyConnectivity(true);
  await harness.settle();
  const recoveredPosts = new Set(
    harness
      .takeRequests()
      .filter((r) => r.plane === "planeBUpstream")
      .map((r) => r.pathname),
  );
  for (const route of [
    "/api/plugin/github/repo-metadata-refresh",
    "/api/plugin/github/contributors-refresh",
    "/api/plugin/github/activity-refresh",
    "/api/plugin/github/releases-refresh",
  ]) {
    assert.ok(
      recoveredPosts.has(route),
      `A2: reconnect cleared stale network_error backoff hold for ${route}`,
    );
  }
  rMeta.release();
  rContribs.release();
  rActivity.release();
  rReleases.release();

  // Rate-limit holds are NOT cleared by reconnect.
  rateLimitMeta = true;
  harness.setPlaneB("offline");
  harness.setNavigatorOnLine(false);
  const rlStore = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    isOnline: () => harness.navigator.onLine,
    isVisible: () => true,
  });
  registerPulseProjections(rlStore, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    maxPolls: 3,
  });
  const pRateLimited = rlStore.projection({ name: "repo-metadata" });
  await harness.settle();
  harness.takeRequests();
  harness.setPlaneB("online");
  harness.setNavigatorOnLine(true);
  rlStore.notifyConnectivity(true);
  await harness.settle();
  assert.equal(
    harness.takeRequests().filter((r) => r.plane === "planeBUpstream").length,
    0,
    "A2: reconnect must preserve rate_limit holds",
  );
  pRateLimited.release();
  rateLimitMeta = false;

  // Failed initial GET (lastSnapshot === null) recovers via fresh GET + POST on reconnect!
  failInitialMetaGet = true;
  harness.setPlaneB("offline");
  harness.setNavigatorOnLine(false);
  const nullSnapStore = createObjectStore({
    getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
    isOnline: () => harness.navigator.onLine,
    isVisible: () => true,
  });
  registerPulseProjections(nullSnapStore, {
    fetch: harness.fetch,
    setTimeout: harness.setTimeout,
    clearTimeout: harness.clearTimeout,
    maxPolls: 3,
  });
  const pNullSnap = nullSnapStore.projection({ name: "repo-metadata" });
  await harness.settle();
  assert.equal(pNullSnap.freshness(), "error");
  harness.takeRequests();
  failInitialMetaGet = false;
  harness.setPlaneB("online");
  harness.setNavigatorOnLine(true);
  nullSnapStore.notifyConnectivity(true);
  await harness.settle();
  assert.equal(
    pNullSnap.get()?.state,
    "absent",
    "A2: reconnect re-reads when initial GET failed (lastSnapshot === null)",
  );
  pNullSnap.release();

  // Clear any revalidation timers left by held projections before final assertion.
  recoveryStore.invalidateScope("repository");
  rlStore.invalidateScope("repository");
  nullSnapStore.invalidateScope("repository");
  assert.deepEqual(harness.timerDelays(), []);

  return {
    name: "projection_store_connectivity_visibility_and_deadlines",
    passed: true,
    modules: ["static/plugin-sdk-views.js"],
    metrics: {
      githubProjectionsRecovered: upstreamAfterFirstOnline.size,
      localProjectionsWorkedOffline: 5,
      pollBackoffVerified: true,
      deadlineVerified: true,
    },
  };
}

/**
 * Focused regression invariants for GitHub projection reconnect races, offline POST aborts,
 * contributor targetLogin polling across leave/return, standingAsk first-lookup/backoff
 * state, and tracked retry freshness promotion across all four GitHub projections.
 */
async function scenarioGitHubRefreshReconnectAndStandingAskInvariants() {
  const harness = createConnectivityHarness({
    nowMs: Date.parse("2026-12-25T12:00:00Z"),
    planeA: "ok",
    planeB: "online",
  });
  const sdk = loadProductionSdkStack(harness);
  const { createObjectStore, registerPulseProjections } = sdk.MetabrowserObjectStore;
  const mb = sdk.metabrowser;

  const specs = [
    {
      name: "repo-metadata",
      ref: { name: "repo-metadata" },
      getRoute: "GET /api/plugin/github/repo-metadata",
      postRoute: "POST /api/plugin/github/repo-metadata-refresh",
      postPath: "/api/plugin/github/repo-metadata-refresh",
      getPath: "/api/plugin/github/repo-metadata",
      key: "repo_metadata",
      envelope: (opts = {}) => ({
        state: opts.fresh ? "current" : (opts.state ?? "stale"),
        refreshing: opts.refreshing === true,
        hold: opts.refreshing ? null : (opts.hold ?? null),
        revision: opts.fresh ? "rev-fresh" : "rev-stale",
        repository: opts.uncached ? null : { standing: { stars: opts.fresh ? 99 : 42 } },
        releases: [],
        last_refresh: opts.last_refresh ?? null,
      }),
    },
    {
      name: "github-contributors",
      ref: { name: "github-contributors" },
      getRoute: "GET /api/plugin/github/contributors",
      postRoute: "POST /api/plugin/github/contributors-refresh",
      postPath: "/api/plugin/github/contributors-refresh",
      getPath: "/api/plugin/github/contributors",
      key: "contributors",
      envelope: (opts = {}) => ({
        state: opts.fresh ? "current" : (opts.state ?? "stale"),
        refreshing: opts.refreshing === true,
        hold: opts.refreshing ? null : (opts.hold ?? null),
        revision: opts.fresh ? "rev-fresh" : "rev-stale",
        profiles: { octocat: { login: "octocat", stale: !opts.fresh } },
        attributions_by_oid: {},
        last_refresh: opts.last_refresh ?? null,
      }),
    },
    {
      name: "github-contributors:octocat",
      ref: { name: "github-contributors", params: { login: "octocat" } },
      getRoute: "GET /api/plugin/github/contributors",
      postRoute: "POST /api/plugin/github/contributors-refresh",
      postPath: "/api/plugin/github/contributors-refresh",
      getPath: "/api/plugin/github/contributors",
      key: "contributors",
      envelope: (opts = {}) => ({
        state: opts.fresh ? "current" : (opts.state ?? "stale"),
        refreshing: opts.refreshing === true,
        hold: opts.refreshing ? null : (opts.hold ?? null),
        revision: opts.fresh ? "rev-fresh" : "rev-stale",
        profiles: { octocat: { login: "octocat", stale: !opts.fresh } },
        attributions_by_oid: {},
        last_refresh: opts.last_refresh ?? null,
      }),
    },
    {
      name: "github-activity",
      ref: { name: "github-activity" },
      getRoute: "GET /api/plugin/github/activity",
      postRoute: "POST /api/plugin/github/activity-refresh",
      postPath: "/api/plugin/github/activity-refresh",
      getPath: "/api/plugin/github/activity",
      key: "activity",
      envelope: (opts = {}) => ({
        state: opts.fresh ? "current" : (opts.state ?? "stale"),
        refreshing: opts.refreshing === true,
        hold: opts.refreshing ? null : (opts.hold ?? null),
        revision: opts.fresh ? "rev-fresh" : "rev-stale",
        activity_items: [],
        event_items: [],
        releases: [],
        last_refresh: opts.last_refresh ?? null,
      }),
    },
    {
      name: "github-releases",
      ref: { name: "github-releases" },
      getRoute: "GET /api/plugin/github/releases",
      postRoute: "POST /api/plugin/github/releases-refresh",
      postPath: "/api/plugin/github/releases-refresh",
      getPath: "/api/plugin/github/releases",
      key: "releases",
      envelope: (opts = {}) => ({
        state: opts.fresh ? "current" : (opts.state ?? "stale"),
        backing: "releases",
        generation: "g-1",
        refreshing: opts.refreshing === true,
        hold: opts.refreshing ? null : (opts.hold ?? null),
        revision: opts.fresh ? "rev-fresh" : "rev-stale",
        rows: [],
        complete: opts.fresh === true,
        last_refresh: opts.last_refresh ?? null,
      }),
    },
  ];

  const makeStore = (nowFn = () => harness.nowMs()) => {
    const store = createObjectStore({
      getScope: () => ({ revision: "working-tree", repository: "github.com/octo/demo" }),
      now: nowFn,
      setTimeout: harness.setTimeout,
      clearTimeout: harness.clearTimeout,
      isOnline: () => harness.navigator.onLine,
      isVisible: () => true,
    });
    registerPulseProjections(store, {
      fetch: harness.fetch,
      now: nowFn,
      setTimeout: harness.setTimeout,
      clearTimeout: harness.clearTimeout,
      maxPolls: 5,
    });
    return store;
  };

  // 1. Reconnect during an in-flight poll onStep GET across all 5 projections.
  for (const spec of specs) {
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const pastBackoff = {
      reason: "backoff",
      retry_at: new Date(harness.nowMs() - 60_000).toISOString(),
    };
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope() });
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", [spec.key]: spec.envelope({ refreshing: true }) },
    });
    harness.enqueueRoute(spec.getRoute, { hold: true });

    const handle = store.projection(spec.ref);
    await harness.settle();
    assert.deepEqual(harness.timerDelays(), [250], `${spec.name}: poll timer armed`);
    await harness.advance(250);
    assert.equal(harness.inFlightCount(), 1, `${spec.name}: poll onStep GET in flight`);
    assert.deepEqual(harness.timerDelays(), [], `${spec.name}: no extra timer during step`);

    // Reconnect while poll GET is on the wire: must NOT arm a duplicate poll or send a second POST.
    store.notifyConnectivity(true);
    await harness.settle();
    assert.deepEqual(
      harness.timerDelays(),
      [],
      `${spec.name}: reconnect during onStep arms no duplicate poll`,
    );
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      `${spec.name}: reconnect during onStep sends no duplicate POST`,
    );

    // Resolve the poll GET with refreshing:false and a clock-ahead backoff hold; remount must not double-POST.
    harness.releaseHeld({ status: 200, body: spec.envelope({ hold: pastBackoff }) });
    await harness.settle();
    handle.release();
    harness.enqueueRoute(spec.getRoute, {
      status: 200,
      body: spec.envelope({ hold: pastBackoff }),
    });
    const returned = store.projection(spec.ref);
    await harness.settle();
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      `${spec.name}: backoff hold recorded by poll onStep survives reconnect`,
    );
    returned.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 2. Reconnect during explicit refresh() waitStep sleep and poll GET across all 5 projections.
  for (const spec of specs) {
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ fresh: true }) });
    const handle = store.projection(spec.ref);
    await harness.settle();

    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", [spec.key]: spec.envelope({ refreshing: true }) },
    });
    harness.enqueueRoute(spec.getRoute, { hold: true });

    const refreshPromise = handle.refresh();
    await harness.settle();
    assert.deepEqual(harness.timerDelays(), [250], `${spec.name}: waitStep timer armed`);

    // Reconnect during waitStep sleep must not arm a second poller or send a duplicate POST.
    store.notifyConnectivity(true);
    await harness.settle();
    assert.deepEqual(
      harness.timerDelays(),
      [250],
      `${spec.name}: reconnect during waitStep adds no parallel poller`,
    );
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      `${spec.name}: reconnect during waitStep sends no duplicate POST`,
    );

    // Advance into explicit refresh()'s poll GET and reconnect while that GET is in flight.
    await harness.advance(250);
    assert.equal(harness.inFlightCount(), 1, `${spec.name}: refresh poll GET in flight`);
    store.notifyConnectivity(true);
    await harness.settle();
    assert.deepEqual(
      harness.timerDelays(),
      [],
      `${spec.name}: reconnect during refresh poll GET adds no parallel poller`,
    );
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      `${spec.name}: reconnect during refresh poll GET sends no duplicate POST`,
    );

    harness.releaseHeld({ status: 200, body: spec.envelope({ fresh: true }) });
    await refreshPromise;
    handle.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 3. Reconnect during slow revalidation GET across all 4 base sources (no concurrent POST, no leaked AbortController).
  for (const spec of specs.filter((s) => s.name !== "github-contributors:octocat")) {
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    const liftIn = 5_000;
    const hold = { reason: "backoff", retry_at: new Date(harness.nowMs() + liftIn).toISOString() };
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ hold }) });
    const handle = store.projection(spec.ref);
    await harness.settle();

    harness.enqueueRoute(spec.getRoute, { hold: true });
    await harness.advance(liftIn);
    assert.equal(harness.inFlightCount(), 1, `${spec.name}: revalidation GET held`);

    store.notifyConnectivity(true);
    await harness.settle();
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      0,
      `${spec.name}: reconnect during revalidation GET must not start concurrent POST`,
    );

    // Releasing must abort the in-flight GET (proving its AbortController was never overwritten/leaked).
    handle.release();
    await harness.settle();
    assert.equal(
      harness.inFlightCount(),
      0,
      `${spec.name}: release aborts slow revalidation GET cleanly`,
    );
    const getReqs = harness.peekRequests().filter((r) => r.method === "GET");
    assert.equal(getReqs[getReqs.length - 1]?.aborted, true, `${spec.name}: GET aborted`);
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);

    // Second pass: resolving the slow GET runs exactly one POST afterward.
    harness.resetRequests();
    const store2 = makeStore();
    const hold2 = { reason: "backoff", retry_at: new Date(harness.nowMs() + liftIn).toISOString() };
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ hold: hold2 }) });
    const handle2 = store2.projection(spec.ref);
    await harness.settle();
    harness.enqueueRoute(spec.getRoute, { hold: true });
    await harness.advance(liftIn);
    store2.notifyConnectivity(true);
    await harness.settle();
    assert.equal(harness.peekRequests().filter((r) => r.method === "POST").length, 0);
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", [spec.key]: spec.envelope({ fresh: true }) },
    });
    harness.releaseHeld({ status: 200, body: spec.envelope({ hold: null }) });
    await harness.settle();
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      `${spec.name}: slow GET resolution triggers one POST`,
    );
    handle2.release();
    store2.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 4. github-releases initial GET failed + explicit Retry POST in flight + reconnect must not abort Retry.
  {
    const spec = specs.find((s) => s.name === "github-releases");
    assert.ok(spec);
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 503, body: { error: "unavailable" } });
    const handle = store.projection(spec.ref);
    await harness.settle();
    assert.equal(handle.freshness(), "error", "github-releases: initial GET failed");

    harness.enqueueRoute(spec.postRoute, { hold: true });
    const runPromise = handle.refreshRun();
    await harness.settle();
    assert.equal(harness.inFlightCount(), 1, "github-releases: explicit Retry POST in flight");

    const getsBefore = harness.peekRequests().filter((r) => r.method === "GET").length;
    store.notifyConnectivity(true);
    await harness.settle();
    assert.equal(
      harness.inFlightCount(),
      1,
      "github-releases: reconnect does not abort Retry POST",
    );
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "GET").length,
      getsBefore,
      "github-releases: reconnect does not call recoverInitialRead while Retry POST is in flight",
    );

    harness.releaseHeld({
      status: 202,
      body: { refresh: "started", releases: spec.envelope({ fresh: true }) },
    });
    const run = await runPromise;
    assert.equal(run.ended, "applied", "github-releases: explicit Retry completes as applied");
    handle.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 5. Offline abort of automatic POST never poisons work to failed across all 5 projections.
  for (const spec of specs) {
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, {
      status: 200,
      body: spec.envelope({ state: "absent", uncached: true }),
    });
    harness.enqueueRoute(spec.postRoute, { hold: true });
    const handle = store.projection(spec.ref);
    await harness.settle();
    assert.equal(harness.inFlightCount(), 1, `${spec.name}: auto POST in flight`);

    harness.setNavigatorOnLine(false);
    harness.setPlaneB("offline");
    store.notifyConnectivity(false);
    await harness.settle();
    const postReq = harness.peekRequests().find((r) => r.method === "POST");
    assert.equal(postReq?.aborted, true, `${spec.name}: auto POST aborted offline`);
    assert.equal(handle.error(), null, `${spec.name}: no AbortError on projection`);
    assert.notEqual(handle.freshness(), "error", `${spec.name}: freshness not error`);
    assert.notEqual(
      mb.refreshWork(handle).state,
      "failed",
      `${spec.name}: refreshWork not failed while offline`,
    );
    handle.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 6. github-contributors targetLogin marks refreshing:true on job start (auto & explicit refresh) and resumes polling on leave/return.
  {
    const spec = specs.find((s) => s.name === "github-contributors:octocat");
    assert.ok(spec);
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope() });
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", contributors: spec.envelope({ refreshing: true }) },
    });
    const h1 = store.projection(spec.ref);
    await harness.settle();
    assert.equal(h1.get()?.refreshing, true, "targetLogin: auto POST marks refreshing:true");
    assert.equal(h1.freshness(), "refreshing", "targetLogin: freshness is refreshing");
    assert.equal(mb.refreshWork(h1).state, "in_flight", "targetLogin: refreshWork is in_flight");

    // Leave before poll 1 lands and return -> must resume polling cleanly to completion without double-POSTing.
    h1.release();
    assert.deepEqual(harness.timerDelays(), [], "targetLogin: release cancels poller");
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ fresh: true }) });
    const h2 = store.projection(spec.ref);
    await harness.settle();
    assert.deepEqual(harness.timerDelays(), [250], "targetLogin: return resumes poller");
    await harness.advance(250);
    assert.equal(mb.refreshWork(h2).state, "idle", "targetLogin: resumed poll completes to idle");
    assert.equal(h2.get()?.profiles?.octocat?.stale, false, "targetLogin: profile refreshed");
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      1,
      "targetLogin: no duplicate POST on return",
    );

    // Explicit refresh() pollUntilSettled also marks targetLogin refreshing:true immediately.
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", contributors: spec.envelope({ refreshing: true }) },
    });
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ fresh: true }) });
    const pExplicit = h2.refresh();
    await harness.settle();
    assert.equal(h2.get()?.refreshing, true, "targetLogin: explicit refresh marks refreshing:true");
    assert.equal(
      mb.refreshWork(h2).state,
      "in_flight",
      "targetLogin: explicit refresh reports in_flight",
    );
    await harness.advance(250);
    await pExplicit;
    h2.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 7. standingAsk.asked() keeps lost first lookup retryable under budget_floor and keeps aborted/503 Retry held under backoff.
  {
    const spec = specs.find((s) => s.name === "github-contributors:octocat");
    assert.ok(spec);
    const budgetHold = {
      reason: "budget_floor",
      retry_at: new Date(harness.nowMs() + 2 * 3_600_000).toISOString(),
    };
    const backoffHold = {
      reason: "backoff",
      retry_at: new Date(harness.nowMs() + 180_000).toISOString(),
    };

    // First lookup gets 503 under budget_floor -> reconnect retries selected:true.
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const s1 = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope({ hold: budgetHold }) });
    harness.enqueueRoute(spec.postRoute, { status: 503, body: { error: "unavailable" } });
    const h1 = s1.projection(spec.ref);
    await harness.settle();
    assert.equal(harness.peekRequests().filter((r) => r.method === "POST").length, 1);
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", contributors: spec.envelope({ fresh: true, hold: budgetHold }) },
    });
    harness.enqueueRoute(spec.getRoute, {
      status: 200,
      body: spec.envelope({ fresh: true, hold: budgetHold }),
    });
    s1.notifyConnectivity(false);
    s1.notifyConnectivity(true);
    await harness.settle();
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      2,
      "standingAsk: reconnect retries unanswered first lookup through budget_floor hold",
    );
    h1.release();
    s1.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);

    // Aborted manual Retry under standing backoff does not reset asked() on reconnect.
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const s2 = makeStore();
    harness.enqueueRoute(spec.getRoute, { status: 200, body: spec.envelope() });
    harness.enqueueRoute(spec.postRoute, {
      status: 202,
      body: { refresh: "started", contributors: spec.envelope({ refreshing: true }) },
    });
    harness.enqueueRoute(spec.getRoute, {
      status: 200,
      body: spec.envelope({ hold: backoffHold }),
    });
    const h2 = s2.projection(spec.ref);
    await harness.settle();
    await harness.advance(250);
    assert.equal(mb.refreshWork(h2).state, "held", "standingAsk: standing backoff active");

    harness.enqueueRoute(spec.postRoute, { hold: true });
    const retryRun = h2.refreshRun();
    await harness.settle();
    harness.setNavigatorOnLine(false);
    s2.notifyConnectivity(false);
    const outcome = await retryRun;
    assert.equal(outcome.ended, "aborted", "standingAsk: manual Retry aborted by offline");

    harness.setNavigatorOnLine(true);
    s2.notifyConnectivity(true);
    await harness.settle();
    assert.equal(
      harness.peekRequests().filter((r) => r.method === "POST").length,
      2,
      "standingAsk: reconnect after aborted Retry does not punch through standing backoff",
    );
    h2.release();
    s2.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  // 8. reportedFreshness promotes refreshWork out of failed while retry POST is in flight and 409 clears stale error.
  for (const spec of specs.filter((s) => s.name !== "github-contributors:octocat")) {
    harness.setNavigatorOnLine(true);
    harness.setPlaneB("online");
    harness.resetRequests();
    const store = makeStore();
    harness.enqueueRoute(spec.getRoute, {
      status: 200,
      body: spec.envelope({ state: "absent", uncached: true }),
    });
    harness.enqueueRoute(spec.postRoute, { status: 500, body: { error: "boom" } });
    const handle = store.projection(spec.ref);
    await harness.settle();
    assert.equal(handle.freshness(), "error", `${spec.name}: initial POST 500 sets error`);
    assert.equal(mb.refreshWork(handle).state, "failed", `${spec.name}: refreshWork failed`);

    harness.enqueueRoute(spec.postRoute, { hold: true });
    store.notifyConnectivity(false);
    store.notifyConnectivity(true);
    await harness.settle();
    assert.equal(
      handle.freshness(),
      "refreshing",
      `${spec.name}: in-flight reconnect retry promotes freshness to refreshing`,
    );
    assert.equal(
      mb.refreshWork(handle).state,
      "in_flight",
      `${spec.name}: in-flight reconnect retry promotes refreshWork to in_flight`,
    );
    assert.equal(handle.error(), null, `${spec.name}: tracked retry clears stale error`);

    // 409 with no envelope must leave handle idle with no stale 500 error stuck on it.
    harness.releaseHeld({ status: 409, body: { error: "conflict" } });
    await harness.settle();
    assert.equal(handle.error(), null, `${spec.name}: 409 leaves no stale 500 error`);
    assert.equal(mb.refreshWork(handle).state, "idle", `${spec.name}: 409 leaves refreshWork idle`);
    handle.release();
    store.invalidateScope("repository");
    assert.deepEqual(harness.timerDelays(), []);
  }

  return {
    name: "github_refresh_reconnect_and_standing_ask_invariants",
    passed: true,
    modules: ["static/plugin-sdk-views.js"],
    metrics: {
      inFlightPollReconnectChecked: specs.length,
      waitStepReconnectChecked: specs.length,
      revalidationGetReconnectChecked: 4,
      releasesRetryReconnectChecked: true,
      offlineAbortChecked: specs.length,
      contributorLeaveReturnChecked: true,
      standingAskHoldInvariantsChecked: true,
      trackedRetryFreshnessChecked: 4,
    },
  };
}

/** Run every baseline self-test scenario and return a structured report. */
async function runBaselineScenarios() {
  const started = performance.now();
  const priorWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  try {
    const scenarios = [
      await scenarioHarnessPrimitives(),
      await scenarioSourceFreshness(),
      await scenarioNavigation(),
      await scenarioRefreshPlan(),
      await scenarioGithubPullPage(),
      await scenarioGithubPullsPanel(),
      await scenarioGithubStackPage(),
      await scenarioSdkViewsProjections(),
      await scenarioShellOfflineResilienceInvariants(),
      await scenarioGithubOfflineResilienceInvariants(),
      await scenarioSseWatchdogWakeAndStreamRecovery(),
      await scenarioClientDeadlinesAndWatchCatalogRecovery(),
      await scenarioProjectionStoreConnectivityAndVisibility(),
      await scenarioGitHubRefreshReconnectAndStandingAskInvariants(),
    ];
    const durationMs = Math.round((performance.now() - started) * 100) / 100;
    return {
      ok: scenarios.every((scenario) => scenario.passed),
      durationMs,
      scenarios,
    };
  } finally {
    if (priorWindow === undefined) {
      delete globalThis.window;
    } else {
      Object.defineProperty(globalThis, "window", priorWindow);
    }
  }
}

module.exports = {
  PLANE_A_STATES,
  PLANE_B_STATES,
  VISIBILITY_STATES,
  REPO_ROOT,
  SRC_ROOT,
  classifyRoute,
  resolveProductionPath,
  loadProductionScript,
  loadProductionModule,
  loadProductionSdkStack,
  createConnectivityHarness,
  runBaselineScenarios,
};

if (require.main === module) {
  runBaselineScenarios()
    .then((report) => {
      process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
    })
    .catch((error) => {
      console.error(error);
      process.exitCode = 1;
    });
}
