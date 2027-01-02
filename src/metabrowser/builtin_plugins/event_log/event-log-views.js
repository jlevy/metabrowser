// The event log's four views drawn: Timeline, Latency, By kind, and Errors.
//
// Each reads one route of the event-log plugin (event_log_views.py) for the file it shows
// and draws what the server answered; nothing here counts, sorts, or nests. What the page
// owns is which filters are chosen, which rows are open, and which pages of the timeline
// have been read (event-log-model.js), so the same module runs browserless in
// tests/dom/event-log-view-session.js against an SDK stand-in.

import {
  axisBar,
  beginPage,
  bucketLabels,
  chooseMinimum,
  classifyRowTraffic,
  compactOutcomeLabel,
  createShared,
  createTimeline,
  DEFAULT_TRAFFIC_CATEGORIES,
  emptyFilters,
  failPage,
  filterParams,
  filtersActive,
  flatten,
  formatDuration,
  formatOffset,
  holds,
  isRowRunning,
  lengthShare,
  minimumChoices,
  normalizeTrafficCategories,
  outcomeLabel,
  outcomeTone,
  pageParams,
  rowCommand,
  rowGraphqlQuery,
  rowHeadline,
  rowSubtitle,
  statusFilterLabel,
  takePage,
  toggleChoice,
  toggleRow,
  toggleTrafficCategory,
  trafficLabel,
  trafficQueryParams,
  wantsPage,
} from "./event-log-model.js";

/** @typedef {import("./event-log-model.js").EventRow} EventRow */
/** @typedef {import("./event-log-model.js").Filters} Filters */
/** @typedef {import("./event-log-model.js").TimelineState} TimelineState */
/** @typedef {import("./event-log-model.js").TimelineLine} TimelineLine */
/** @typedef {import("./event-log-model.js").Order} Order */
/** @typedef {import("./event-log-model.js").Shared} Shared */
/** @typedef {import("./event-log-model.js").TrafficCategory} TrafficCategory */
/** @typedef {import("./event-log-model.js").TrafficFilterCategory} TrafficFilterCategory */
/** @typedef {"timeline" | "latency" | "kinds" | "errors"} ViewName */
/** @typedef {"network" | "all"} LiveEventLogFilter */
/**
 * @typedef {MetabrowserPublicRenderContext & {
 *   liveEventLog?: boolean,
 *   liveFilter?: LiveEventLogFilter,
 *   liveCategories?: ReadonlyArray<TrafficFilterCategory>,
 *   liveLimit?: number,
 *   liveKey?: string,
 *   liveOrder?: Order,
 *   compact?: boolean,
 *   onOrderChange?: (order: Order) => void,
 *   onShowInTimeline?: (key: string) => void,
 *   readLiveView?: (
 *     route: string,
 *     params: Record<string, string>,
 *     signal: AbortSignal,
 *   ) => Promise<Record<string, unknown>>,
 * }} EventLogRenderContext
 */
/**
 * @typedef {{
 *   view?: ViewName | "slowest",
 *   categories?: ReadonlyArray<TrafficFilterCategory>,
 *   filter?: LiveEventLogFilter,
 *   limit?: number,
 *   compact?: boolean,
 *   showFilterToggle?: boolean,
 *   readLiveView?: (
 *     route: string,
 *     params: Record<string, string>,
 *     signal: AbortSignal,
 *   ) => Promise<Record<string, unknown>>,
 *   onViewChange?: (view: ViewName) => void,
 *   onCategoriesChange?: (categories: ReadonlyArray<TrafficFilterCategory>) => void,
 *   onFilterChange?: (filter: LiveEventLogFilter) => void,
 * }} LiveMinibrowserOptions
 */

const LIVE_TRAFFIC_KEY = "event-log-traffic";
/** @type {ReadonlyArray<{ value: TrafficFilterCategory, label: string, className: string, tip: string }>} */
const TRAFFIC_CHIP_SPECS = Object.freeze([
  {
    value: "api",
    label: "API",
    className: "event-log-traffic-chip event-log-traffic-chip-api",
    tip: "Remote forge and service API calls",
  },
  {
    value: "git_sync",
    label: "Git Sync",
    className: "event-log-traffic-chip event-log-traffic-chip-git-sync",
    tip: "Remote Git fetch, clone, ls-remote, and push",
  },
  {
    value: "local",
    label: "Local",
    className: "event-log-traffic-chip event-log-traffic-chip-local",
    tip: "Local server requests and on-machine work",
  },
]);
let liveMinibrowserSerial = 0;

/**
 * Read one view of the server's live event log via `GET /api/event-log/view/{route}`.
 *
 * @param {string} route
 * @param {Record<string, string>} params
 * @param {AbortSignal} signal
 * @returns {Promise<Record<string, unknown>>}
 */
async function fetchLiveEventLogView(route, params, signal) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      query.set(key, value);
    }
  }
  const qs = query.toString();
  const url = `/api/event-log/view/${encodeURIComponent(route)}${qs ? `?${qs}` : ""}`;
  const response = await fetch(url, {
    headers: { accept: "application/json" },
    signal,
  });
  /** @type {unknown} */
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    throw Object.assign(new Error(`live event log ${route}: ${response.status}`), {
      status: response.status,
      payload,
    });
  }
  return record(payload);
}

// The least width a span's bar is drawn, as a fraction of the log's whole time axis: a
// request of a few milliseconds in a log of minutes is a hairline, and a bar that is not
// drawn at all would say nothing happened.
const MIN_BAR = 0.003;
const FILTER_KIND = "event-log-kind";
const FILTER_OUTCOME = "event-log-outcome";
const FILTER_MINIMUM = "event-log-minimum";
const FILTER_ORDER = "event-log-order";

// Snappy, unmistakable directional insertion motion for live API call & CLI command rows
// in the Cloud Status popover / full logs: slides existing sibling rows smoothly in the
// insertion direction (FLIP) while newly arriving rows glide in from the insertion edge
// with a brief traffic-tinted arrival wash.
const ROW_INSERT_SLIDE_MS = 220;
const ROW_INSERT_SLIDE_CLEANUP_MS = ROW_INSERT_SLIDE_MS + 100;
const ROW_INSERT_EASING = "cubic-bezier(0.2, 0, 0, 1)";
const ROW_INSERT_MAX_SHIFT_PX = 160;
const ROW_INSERT_FALLBACK_OFFSET_PX = 24;
const ROW_INSERT_FLIP_LIMIT = 40;
const ROW_INSERT_ARRIVE_CLEANUP_MS = 440;

/** @returns {boolean} */
function prefersReducedMotion() {
  const win = document.defaultView ?? globalThis;
  return (
    typeof win?.matchMedia === "function" &&
    win.matchMedia("(prefers-reduced-motion: reduce)").matches === true
  );
}

/**
 * @typedef {Object} Mount One view mounted in one container.
 * @property {AbortController} abort
 * @property {number} generation Bumped by each render, so an answer to an old one is dropped.
 * @property {(options?: { animate?: boolean }) => void} [refresh] Silent in-place refresh for live event-log streaming.
 * @property {() => void} [cancelAnimations] Cancel any active row-insertion animations cleanly.
 * @property {() => void} [stop] Ends what the mount subscribed to.
 */

/** @type {WeakMap<HTMLElement, Mount>} */
const mounts = new WeakMap();

/**
 * What the views of one file share, held while any is mounted: the filters, so a choice
 * made in one view is the next view's, and the request to show a row in the Timeline.
 *
 * @type {Map<string, {shared: Shared, users: number}>}
 */
const sharing = new Map();

/** @param {string} path */
function acquireShared(path) {
  const held = sharing.get(path) ?? { shared: createShared(), users: 0 };
  held.users += 1;
  sharing.set(path, held);
  return held.shared;
}

/** @param {string} path */
function releaseShared(path) {
  const held = sharing.get(path);
  if (held === undefined) {
    return;
  }
  held.users -= 1;
  if (held.users <= 0) {
    sharing.delete(path);
  }
}

/** @param {unknown} value @returns {Record<string, unknown>} */
const record = (value) =>
  value !== null && typeof value === "object" ? /** @type {Record<string, unknown>} */ (value) : {};
/** @param {unknown} value @returns {unknown[]} */
const list = (value) => (Array.isArray(value) ? /** @type {unknown[]} */ (value) : []);
/** @param {unknown} value */
const text = (value) => (typeof value === "string" ? value : "");
/** @param {unknown} value */
const count = (value) => (typeof value === "number" && Number.isFinite(value) ? value : 0);
/** @param {unknown} value @returns {number | null} */
const figure = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);

/**
 * An element with its attributes and children, the factory every plugin builds nodes with.
 *
 * @param {string} tag
 * @param {Record<string, string>} attributes `class` sets the class name.
 * @param {Array<Node | string>} [children]
 */
function h(tag, attributes, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") {
      node.className = value;
    } else {
      node.setAttribute(name, value);
    }
  }
  node.append(...children);
  return node;
}

/**
 * @param {string} tag
 * @param {string} [className]
 * @param {Array<Node | string>} [children]
 */
function make(tag, className = "", children = []) {
  return h(tag, className ? { class: className } : {}, children);
}

/**
 * A box that says something about what the view shows (docs/design-system.md, "Notices").
 *
 * @param {string} message
 * @param {"warning" | "error" | "neutral"} [severity] Neutral is a notice with no severity.
 */
function notice(message, severity = "warning") {
  const box = make("div", "notice event-log-notice", [message]);
  if (severity !== "neutral") {
    box.setAttribute("data-severity", severity);
  }
  box.setAttribute("role", severity === "error" ? "alert" : "status");
  return box;
}

/**
 * A heading's tally, as the shell writes one (docs/design-system.md, "Heading Tallies"):
 * after the name, a dot, then the figure.
 *
 * @param {string} figureText
 */
function tally(figureText) {
  return h("span", { class: "heading-tally" }, [
    " ",
    h("span", { class: "heading-tally-dot", "aria-hidden": "true" }, ["·"]),
    " ",
    h("span", { class: "heading-tally-figure" }, [figureText]),
  ]);
}

/**
 * A section's heading: its name, and how many it holds.
 *
 * @param {string} name
 * @param {string} [figureText]
 */
function heading(name, figureText) {
  const parts = [make("span", "", [name])];
  if (figureText !== undefined) {
    parts.push(tally(figureText));
  }
  return make("h3", "section-heading", parts);
}

/**
 * The summary strip every view opens with: what the file holds.
 *
 * In compact popover mode (`compact === true`), always renders a fixed 4-column grid
 * (`Records` | `Spans` | `Unfinished` | `Covers`) with no `From` column (the start
 * timestamp lives in `data-tip-text` on `Covers`) and `Unfinished` permanently present
 * so live counter ticks and tab switches never shift widths or pop columns in and out.
 *
 * @param {Record<string, unknown>} log
 * @param {MetabrowserPublicSdk} mb
 * @param {boolean} [compact]
 */
function summaryStrip(log, mb, compact = false) {
  const strip = make(
    "div",
    compact ? "event-log-summary event-log-summary-compact" : "event-log-summary",
  );
  /**
   * @param {string} label
   * @param {string} value
   * @param {{ tip?: string, zero?: boolean }} [opts]
   */
  const stat = (label, value, opts = {}) => {
    const valEl = make("span", "event-log-stat-value", [value]);
    if (typeof opts.zero === "boolean") {
      valEl.dataset.zero = String(opts.zero);
    }
    const cell = make("div", "event-log-stat", [
      make("span", "event-log-stat-label", [label]),
      valEl,
    ]);
    if (opts.tip) {
      cell.dataset.tipText = opts.tip;
    }
    strip.append(cell);
  };
  const unfinished = count(log.unfinished);
  const started = text(log.started);
  const startedLabel = started ? `From ${started.slice(0, 19).replace("T", " ")} UTC` : "";
  stat("Records", mb.formatInteger(count(log.records)));
  stat("Spans", mb.formatInteger(count(log.spans)));
  if (compact) {
    stat(log.continues === true ? "No end here" : "Unfinished", mb.formatInteger(unfinished), {
      zero: unfinished === 0,
    });
    stat("Covers", formatDuration(figure(log.extent_ms)) || "0 ms", {
      tip: startedLabel || undefined,
    });
    return strip;
  }
  if (unfinished > 0) {
    // A span with no end here may have ended in the segment that follows (`continues`).
    stat(log.continues === true ? "No end here" : "Unfinished", mb.formatInteger(unfinished));
  }
  stat("Covers", formatDuration(figure(log.extent_ms)));
  if (started) {
    stat("From", `${started.slice(0, 19).replace("T", " ")} UTC`);
  }
  return strip;
}

/**
 * Update an already-mounted compact 4-column summary strip in place so live streaming
 * refreshes never recreate `.event-log-stat` nodes or dismiss an open `Covers` tooltip.
 *
 * @param {HTMLElement} strip
 * @param {Record<string, unknown>} log
 * @param {MetabrowserPublicSdk} mb
 * @returns {boolean} True when updated in place; false if the strip should be rebuilt.
 */
function updateCompactSummaryStrip(strip, log, mb) {
  const cells = strip.querySelectorAll(".event-log-stat");
  if (cells.length !== 4) {
    return false;
  }
  const unfinished = count(log.unfinished);
  const started = text(log.started);
  const startedLabel = started ? `From ${started.slice(0, 19).replace("T", " ")} UTC` : "";
  /** @type {Array<[string, string, { zero?: boolean, tip?: string }]>} */
  const specs = [
    ["Records", mb.formatInteger(count(log.records)), {}],
    ["Spans", mb.formatInteger(count(log.spans)), {}],
    [
      log.continues === true ? "No end here" : "Unfinished",
      mb.formatInteger(unfinished),
      { zero: unfinished === 0 },
    ],
    ["Covers", formatDuration(figure(log.extent_ms)) || "0 ms", { tip: startedLabel || undefined }],
  ];
  for (let i = 0; i < specs.length; i += 1) {
    const cell = /** @type {HTMLElement} */ (cells[i]);
    const labelEl = cell.querySelector(".event-log-stat-label");
    const valEl = /** @type {HTMLElement | null} */ (cell.querySelector(".event-log-stat-value"));
    if (!labelEl || !valEl) {
      return false;
    }
    const [label, value, opts] = specs[i];
    if (labelEl.textContent !== label) {
      labelEl.textContent = label;
    }
    if (valEl.textContent !== value) {
      valEl.textContent = value;
    }
    if (typeof opts.zero === "boolean") {
      valEl.dataset.zero = String(opts.zero);
    }
    if (opts.tip) {
      if (cell.dataset.tipText !== opts.tip) {
        cell.dataset.tipText = opts.tip;
      }
    } else if (i === 3) {
      delete cell.dataset.tipText;
    }
  }
  return true;
}

/**
 * The line that says the file held lines it did not read.
 *
 * @param {Record<string, unknown>} log
 * @param {MetabrowserPublicSdk} mb
 */
function skippedNotice(log, mb) {
  const skipped = count(log.skipped);
  if (skipped === 0) {
    return null;
  }
  // Why each was skipped is the route's (`skipped`), for an agent.
  return notice(
    `${mb.formatInteger(skipped)} ${skipped === 1 ? "line was" : "lines were"} not read. ` +
      "Raw JSON shows every line.",
  );
}

// ── Filters ─────────────────────────────────────────────────────────────────────────

/**
 * Draw the filter bar and answer its choices. A chip is a choice among the words the
 * server names (the answer's `kinds` and `outcomes`), and the least time is one of the
 * edges of its distribution (`edges_ms`). Every group wraps: the bar is as narrow as the
 * pane, and a joined group wider than it would clip the choices past its edge.
 *
 * @param {HTMLElement} host
 * @param {MetabrowserPublicSdk} mb
 * @param {Filters} filters
 * @param {{kinds: string[], outcomes: string[], edges: number[]}} vocabulary
 * @param {Order | null} order The roots' order, for the Timeline's bar; null for the others.
 * @returns {void}
 */
function drawFilters(host, mb, filters, vocabulary, order) {
  const controls = mb.filterControls;
  if (!controls) {
    return;
  }
  const restore = controls.keepFocus(host);
  host.innerHTML =
    controls.groupHtml({
      key: FILTER_KIND,
      select: "many",
      layout: "wrap",
      label: "Kind",
      options: vocabulary.kinds.map((value) => ({ value, label: value })),
      value: filters.kind,
    }) +
    controls.groupHtml({
      key: FILTER_OUTCOME,
      select: "many",
      layout: "wrap",
      label: "Status",
      options: vocabulary.outcomes.map((value) => ({ value, label: statusFilterLabel(value) })),
      value: filters.outcome,
    }) +
    controls.groupHtml({
      key: FILTER_MINIMUM,
      select: "one",
      layout: "wrap",
      label: "At least",
      options: minimumChoices(vocabulary.edges).map((ms) => ({
        value: ms === null ? "" : String(ms),
        label: ms === null ? "Any" : formatDuration(ms),
      })),
      value: filters.minMs === null ? "" : String(filters.minMs),
    }) +
    (order === null
      ? ""
      : controls.groupHtml({
          key: FILTER_ORDER,
          select: "one",
          layout: "wrap",
          label: "Order",
          options: [
            { value: "oldest", label: "Oldest first" },
            { value: "newest", label: "Newest first" },
          ],
          value: order,
        }));
  restore();
}

/**
 * The filters a choice in the bar makes.
 *
 * @param {Filters} filters
 * @param {string} key
 * @param {string} value
 * @returns {Filters | null} Null when the key is not one of the bar's.
 */
export function chosen(filters, key, value) {
  if (key === FILTER_KIND) {
    return toggleChoice(filters, "kind", value);
  }
  if (key === FILTER_OUTCOME) {
    return toggleChoice(filters, "outcome", value);
  }
  if (key === FILTER_MINIMUM) {
    return chooseMinimum(filters, value === "" ? null : Number(value));
  }
  return null;
}

// ── Rows ────────────────────────────────────────────────────────────────────────────

/**
 * Append a label/value row to a `<dl>` facts list when *value* is non-empty.
 *
 * @param {HTMLElement} listNode
 * @param {string} label
 * @param {string} value
 * @param {{ extraClass?: string, prose?: boolean }} [options]
 */
function appendFact(listNode, label, value, options = {}) {
  if (!value) {
    return;
  }
  const base = options.prose === true ? "event-log-fact-prose" : "event-log-fact-value";
  const ddClass = options.extraClass ? `${base} ${options.extraClass}` : base;
  listNode.append(make("dt", "", [label]), make("dd", ddClass, [value]));
}

/**
 * Render structured CLI parameters (endpoint, method, headers, GraphQL variables, flags,
 * operands) without ever hiding long values behind ellipses.
 *
 * @param {import("./event-log-model.js").EventRowParams | undefined} params
 * @returns {HTMLElement | null}
 */
function buildParamsList(params) {
  if (!params || typeof params !== "object") {
    return null;
  }
  const dl = make("dl", "event-log-facts event-log-params");
  /** @type {Array<[string, unknown]>} */
  const scalarFacts = [
    ["Operation", params.operation],
    ["Endpoint", params.endpoint],
    ["Method", params.method],
    ["Hostname", params.hostname],
    ["Subcommand", params.subcommand],
    ["jq", params.jq],
    ["Template", params.template],
    ["Input", params.input],
  ];
  for (const [label, val] of scalarFacts) {
    if (typeof val === "string" && val) {
      appendFact(dl, label, val);
    }
  }
  for (const map of [params.variables, params.fields]) {
    if (map && typeof map === "object") {
      for (const [key, val] of Object.entries(map)) {
        if (typeof val === "string") {
          appendFact(dl, key, val);
        }
      }
    }
  }
  if (params.headers && typeof params.headers === "object") {
    for (const [key, val] of Object.entries(params.headers)) {
      if (typeof val === "string") {
        appendFact(dl, `Header ${key}`, val);
      }
    }
  }
  /** @type {Array<[string, unknown]>} */
  const listFacts = [
    ["Flags", params.flags],
    ["Arguments", params.operands],
    ["Arguments", params.args],
  ];
  for (const [label, items] of listFacts) {
    if (Array.isArray(items) && items.length > 0) {
      appendFact(dl, label, items.join(" "));
    }
  }
  return dl.childNodes.length > 0 ? dl : null;
}

/**
 * Append internal caller provenance (`caller.job`, `caller.request`, `caller.queued_ms`)
 * to a `<dl>` facts list at the deeper detail level.
 *
 * @param {HTMLElement} facts
 * @param {import("./event-log-model.js").EventRowCaller | undefined} caller
 */
function appendCallerFacts(facts, caller) {
  if (!caller || typeof caller !== "object") {
    return;
  }
  if (typeof caller.job === "string" && caller.job) {
    const label =
      typeof caller.job_label === "string" && caller.job_label
        ? `${caller.job_label} (${caller.job})`
        : caller.job;
    appendFact(facts, "Triggered by", label, { prose: Boolean(caller.job_label) });
  }
  if (typeof caller.request === "string" && caller.request) {
    const req =
      typeof caller.request_query === "string" && caller.request_query
        ? `${caller.request}?${caller.request_query}`
        : caller.request;
    appendFact(facts, "Request", req);
  }
  if (typeof caller.job_key === "string" && caller.job_key) {
    appendFact(facts, "Job key", caller.job_key);
  }
  if (typeof caller.queued_ms === "number" && Number.isFinite(caller.queued_ms)) {
    appendFact(facts, "Queued", formatDuration(caller.queued_ms));
  }
}

/**
 * Create a keyboard-scrollable `<pre>` region for bounded code/CLI/attribute blocks
 * (WCAG 2.1 SC 2.1.1).
 *
 * @param {string} className
 * @param {string} label
 * @param {string} textContent
 * @returns {HTMLElement}
 */
function scrollablePre(className, label, textContent) {
  const pre = make("pre", className, [textContent]);
  pre.tabIndex = 0;
  pre.setAttribute("tabindex", "0");
  pre.setAttribute("role", "region");
  pre.setAttribute("aria-label", label);
  return pre;
}

/**
 * The detail a row opens to: for CLI subprocesses, leads with the semantics, full
 * untruncated command, and parsed parameters before deeper internal caller context and
 * raw attributes; for other rows, shows semantics, structured facts, and attributes.
 *
 * @param {EventRow} row
 * @param {boolean} [compact]
 * @param {MetabrowserPublicSdk | null} [mb]
 */
function detail(row, compact = false, mb = null) {
  const attrsObj = record(row.attrs);
  const fullCommand = rowCommand(row);
  const hasCommand = fullCommand.length > 0;
  const facts = make("dl", "event-log-facts");

  if (hasCommand) {
    const httpStatus = figure(attrsObj.http_status);
    if (httpStatus !== null) {
      appendFact(facts, "HTTP status", String(httpStatus));
    }
    const cost = figure(attrsObj.cost);
    if (cost !== null) {
      appendFact(facts, "API cost", String(cost));
    }
    const exitCode = figure(attrsObj.exit);
    if (exitCode !== null) {
      appendFact(facts, "Exit", String(exitCode));
    }
    const cause = text(attrsObj.cause);
    if (cause) {
      appendFact(facts, "Cause", cause);
    }
    const errText =
      text(attrsObj.failure_message) ||
      text(attrsObj.error) ||
      text(attrsObj.stderr_tail) ||
      (text(attrsObj.stalled) ? `timed out ${text(attrsObj.stalled)}` : "");
    if (errText) {
      appendFact(facts, "Error", errText);
    }
    appendCallerFacts(facts, row.caller);
  } else {
    if (compact && row.kind === "job") {
      appendFact(facts, "Function", row.name);
    }
    appendCallerFacts(facts, row.caller);
  }

  if (compact) {
    appendFact(facts, "Category", trafficLabel(classifyRowTraffic(row)));
    appendFact(facts, "Kind", row.kind);
    if (row.provider) {
      appendFact(facts, "Provider", row.provider);
    }
  }
  appendFact(facts, row.span === null ? "Record" : "Span", row.key);
  appendFact(facts, "Client", row.client ?? "");
  appendFact(facts, "Began", formatOffset(row.start_ms));
  appendFact(facts, "Took", formatDuration(row.dur_ms), {
    extraClass: mb?.latencyClass?.(row.dur_ms) ?? "",
  });
  if (hasCommand) {
    const budget = text(attrsObj.budget);
    if (budget) {
      appendFact(facts, "Budget", budget);
    }
    const lane = text(attrsObj.lane);
    if (lane) {
      appendFact(facts, "Lane", lane);
    }
  }
  if (row.state === "unfinished") {
    appendFact(facts, "Open records", String(row.opens ?? 0));
  }
  if (row.orphan === true) {
    appendFact(facts, "Started", "before this file: the span above it is in an earlier file");
  }

  const body = make("div", "event-log-detail");
  const attrs = JSON.stringify(row.attrs, null, 2);

  if (!hasCommand) {
    if (typeof row.summary === "string" && row.summary) {
      body.append(make("p", "event-log-detail-summary", [row.summary]));
    }
    body.append(facts);
    if (attrs !== "{}") {
      body.append(scrollablePre("event-log-attrs", "Raw attributes", attrs));
    }
    return body;
  }

  if (typeof row.summary === "string" && row.summary) {
    body.append(make("p", "event-log-detail-summary", [row.summary]));
  }
  const paramsList = buildParamsList(row.params);
  const queryDoc = rowGraphqlQuery(row);
  const commandBlock = scrollablePre(
    "event-log-attrs event-log-command-block",
    "Command",
    fullCommand,
  );

  if (queryDoc) {
    // For GraphQL invocations, show key parameters up front so variables are visible
    // immediately without scrolling past a multi-line query document, then show the
    // complete query and complete command with zero ellipsis truncation.
    if (paramsList) {
      body.append(make("div", "event-log-detail-label", ["Parameters"]), paramsList);
    }
    body.append(
      make("div", "event-log-detail-label", ["GraphQL query"]),
      scrollablePre("event-log-attrs event-log-query-block", "GraphQL query", queryDoc),
      make("div", "event-log-detail-label", ["Command"]),
      commandBlock,
    );
  } else {
    body.append(make("div", "event-log-detail-label", ["Command"]), commandBlock);
    if (paramsList) {
      body.append(make("div", "event-log-detail-label", ["Parameters"]), paramsList);
    }
  }

  body.append(make("div", "event-log-detail-label", ["Details"]), facts);
  if (attrs !== "{}") {
    body.append(
      make("div", "event-log-detail-label", ["Raw attributes"]),
      scrollablePre("event-log-attrs", "Raw attributes", attrs),
    );
  }
  return body;
}

/** @type {WeakMap<HTMLElement, Animation>} */
const departingDetails = new WeakMap();

/**
 * Keep the row and button mounted while its detail travels. A closed detail
 * is immediately inert, and is removed when its own CSS transition settles.
 * @param {HTMLElement} shown
 * @param {EventRow} row
 * @param {boolean} open
 * @param {boolean} [animate]
 * @param {boolean} [compact]
 * @param {MetabrowserPublicSdk | null} [mb]
 */
function setRowDetail(shown, row, open, animate = false, compact = false, mb = null) {
  const head = shown.firstElementChild;
  head?.setAttribute("aria-expanded", String(open));
  const last = /** @type {HTMLElement | null} */ (shown.lastChild);
  const body = last?.classList?.contains("event-log-detail-disclosure") ? last : null;
  if (open) {
    if (body) {
      departingDetails.delete(body);
      body.inert = false;
    } else {
      const arriving = make(
        "div",
        `event-log-detail-disclosure disclosure-slide${animate ? " disclosure-slide-enter" : ""}`,
        [make("div", "disclosure-slide-content", [detail(row, compact, mb)])],
      );
      shown.append(arriving);
      if (animate) {
        arriving.getAnimations?.();
        arriving.classList.remove("disclosure-slide-enter");
      }
    }
  } else if (body) {
    body.inert = true;
    const flight = animate
      ? body
          .getAnimations?.()
          .find(
            (item) =>
              "transitionProperty" in item && item.transitionProperty === "grid-template-rows",
          )
      : undefined;
    if (!flight) {
      departingDetails.delete(body);
      body.remove();
      return;
    }
    departingDetails.set(body, flight);
    const finish = () => {
      if (departingDetails.get(body) === flight) {
        departingDetails.delete(body);
        body.remove();
      }
    };
    void flight.finished.then(finish, finish);
  }
}

/**
 * The button that takes a row seen out of its place to its place in the Timeline.
 *
 * @param {string} key The row's key, which the Timeline finds it by.
 * @param {(key: string) => void} onShow
 */
function showButton(key, onShow) {
  const button = make("button", "btn event-log-show", ["Show in timeline"]);
  button.setAttribute("type", "button");
  button.addEventListener("click", () => onShow(key));
  return button;
}

/**
 * The line under a row seen out of its place: the spans above it, outermost first, and the
 * way to its place in the Timeline.
 *
 * @param {EventRow} row
 * @param {((key: string) => void) | undefined} onShow
 */
function contextLine(row, onShow) {
  const above = row.path ?? [];
  if (above.length === 0 && onShow === undefined) {
    return null;
  }
  return make("div", "event-log-path", [
    ...(above.length > 0 ? [`in ${above.map((span) => span.name).join(" > ")}`] : []),
    ...(onShow === undefined ? [] : [showButton(row.key, onShow)]),
  ]);
}

/**
 * Focus a row's head, which a repaint made a new node: the key that was on it is the
 * identity that was kept, so a person who opened a row by keyboard is still on it.
 *
 * @param {HTMLElement | undefined} node A row's node, as `rowElement` builds it.
 */
function focusHead(node) {
  /** @type {HTMLElement | undefined} */ (node?.childNodes[0])?.focus();
}

/**
 * Whether a row's head, or the node, has the keyboard.
 *
 * @param {Node | undefined} node
 */
function hasFocus(node) {
  return node !== undefined && globalThis.document?.activeElement === node;
}

/**
 * @typedef {{
 *   depth: number,
 *   open: boolean,
 *   bar: {left: number, width: number},
 *   showPath: boolean,
 *   compact?: boolean,
 *   onToggle: (row: EventRow) => void,
 *   onShow?: (key: string) => void,
 * }} RowElementOptions
 * @typedef {{
 *   head: HTMLElement,
 *   kind: HTMLElement,
 *   name: HTMLElement,
 *   fill: HTMLElement,
 *   when: HTMLElement,
 *   elapsed: HTMLElement,
 *   outcome: HTMLElement,
 *   semantic: HTMLElement,
 *   row: EventRow,
 *   onToggle: (row: EventRow) => void,
 * }} RowRefs
 */

/** @type {WeakMap<HTMLElement, RowRefs>} */
const rowRefs = new WeakMap();

/**
 * Paint or patch a row's attributes, header columns, optional context path, and open
 * detail body in place so existing DOM nodes (focus, running spinners, FLIP targets)
 * survive live updates without flickering or re-entering.
 *
 * @param {HTMLElement} shown
 * @param {RowRefs} refs
 * @param {MetabrowserPublicSdk} mb
 * @param {EventRow} row
 * @param {RowElementOptions} options
 * @param {boolean} isInitial
 */
function patchRowElement(shown, refs, mb, row, options, isInitial) {
  const compact = options.compact === true;
  const tone = outcomeTone(row);
  const traffic = classifyRowTraffic(row);
  const badgeText = compact ? trafficLabel(traffic) : row.kind;
  const outcomeText = compact ? compactOutcomeLabel(row) : outcomeLabel(row);
  const headline = rowHeadline(row, compact);
  const subtitle = rowSubtitle(row, compact);

  refs.row = row;
  refs.onToggle = options.onToggle;

  refs.head.setAttribute("aria-expanded", options.open ? "true" : "false");
  if (refs.kind.textContent !== badgeText) {
    refs.kind.textContent = badgeText;
  }
  if (compact) {
    if (refs.kind.dataset.traffic !== traffic) {
      refs.kind.dataset.traffic = traffic;
    }
  } else if (refs.kind.dataset.traffic !== undefined) {
    delete refs.kind.dataset.traffic;
  }

  if (refs.name.textContent !== headline.text) {
    refs.name.textContent = headline.text;
  }
  if (headline.prose) {
    refs.name.dataset.prose = "true";
  } else {
    delete refs.name.dataset.prose;
  }
  if (headline.text) {
    refs.name.dataset.tipText = headline.text;
  } else {
    delete refs.name.dataset.tipText;
  }

  refs.fill.style.setProperty("--event-log-bar-left", `${(options.bar.left * 100).toFixed(2)}%`);
  refs.fill.style.setProperty("--event-log-bar-width", `${(options.bar.width * 100).toFixed(2)}%`);

  const offsetText = formatOffset(row.start_ms);
  if (refs.when.textContent !== offsetText) {
    refs.when.textContent = offsetText;
  }
  const durClass = mb.latencyClass?.(row.elapsed_ms) ?? "";
  const elapsedClass = durClass ? `event-log-dur ${durClass}` : "event-log-dur";
  if (refs.elapsed.className !== elapsedClass) {
    refs.elapsed.className = elapsedClass;
  }
  const durText = formatDuration(row.elapsed_ms);
  if (refs.elapsed.textContent !== durText) {
    refs.elapsed.textContent = durText;
  }

  if (!outcomeText) {
    if (refs.outcome.childNodes.length > 0) {
      refs.outcome.replaceChildren();
    }
  } else if (isRowRunning(row)) {
    const firstEl = refs.outcome.firstElementChild;
    const existingSpinner = firstEl?.classList?.contains("event-log-outcome-spinner")
      ? firstEl
      : null;
    if (existingSpinner) {
      const textNode = refs.outcome.childNodes[1];
      if (refs.outcome.childNodes.length === 2 && textNode && textNode.nodeName === "#text") {
        if (textNode.textContent !== outcomeText) {
          textNode.textContent = outcomeText;
        }
      } else {
        refs.outcome.replaceChildren(existingSpinner, outcomeText);
      }
    } else {
      const spinner = make("span", "spinner spinner-sm event-log-outcome-spinner");
      spinner.setAttribute("aria-hidden", "true");
      refs.outcome.replaceChildren(spinner, outcomeText);
    }
  } else if (refs.outcome.textContent !== outcomeText || refs.outcome.firstElementChild !== null) {
    refs.outcome.replaceChildren(outcomeText);
  }

  if (refs.semantic.textContent !== subtitle) {
    refs.semantic.textContent = subtitle;
  }
  if (subtitle) {
    refs.semantic.dataset.tipText = subtitle;
  } else {
    delete refs.semantic.dataset.tipText;
  }

  // The parts are columns, which a screen reader reads as one run of words: say which is which.
  refs.head.setAttribute(
    "aria-label",
    [
      `${badgeText} ${headline.text}`,
      subtitle,
      `began ${offsetText}`,
      row.elapsed_ms === null ? "" : `took ${durText}`,
      outcomeText,
    ]
      .filter(Boolean)
      .join(", "),
  );

  shown.setAttribute("data-tone", tone);
  shown.setAttribute("data-type", row.type);
  shown.setAttribute("data-key", row.key);
  shown.setAttribute("data-traffic", traffic);
  shown.style.setProperty("--event-log-depth", String(options.depth));
  if (row.matched === false) {
    shown.setAttribute("data-context", "");
  } else if (shown.dataset.context !== undefined) {
    delete shown.dataset.context;
    shown.removeAttribute("data-context");
  }

  if (options.showPath) {
    const existingPath = /** @type {HTMLElement | null} */ (
      shown.childNodes[1] &&
      "classList" in shown.childNodes[1] &&
      /** @type {HTMLElement} */ (shown.childNodes[1]).classList?.contains("event-log-path")
        ? shown.childNodes[1]
        : null
    );
    existingPath?.remove();
    const above = contextLine(row, options.onShow);
    if (above) {
      shown.insertBefore(above, shown.childNodes[1] ?? null);
    }
  }

  if (isInitial) {
    if (options.open) {
      setRowDetail(shown, row, true, false, compact, mb);
    }
  } else if (options.open) {
    const last = /** @type {HTMLElement | null} */ (shown.lastChild);
    const disclosure = last?.classList?.contains("event-log-detail-disclosure") ? last : null;
    if (disclosure) {
      departingDetails.delete(disclosure);
      disclosure.inert = false;
      const content = /** @type {HTMLElement | null} */ (disclosure.firstElementChild);
      content?.replaceChildren(detail(row, compact, mb));
    } else {
      setRowDetail(shown, row, true, false, compact, mb);
    }
  }
}

/**
 * One row: a button that opens its detail, with the span's badge, name, bar, and ending.
 *
 * In compact popover mode (`options.compact === true`), shows the semantic traffic badge
 * (`api`, `git sync`, `link`, `local`) instead of raw `subprocess`/`job` and omits noisy
 * `"ok"` labels on healthy rows.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {EventRow} row
 * @param {RowElementOptions} options
 */
function rowElement(mb, row, options) {
  const head = make("button", "disclosure-toggle event-log-row-head");
  head.setAttribute("type", "button");
  const chevron = make("span", "event-log-chevron");
  chevron.innerHTML = mb.icons.toggle;
  chevron.setAttribute("aria-hidden", "true");
  const kind = make("span", "file-header-badge event-log-kind");
  const name = make("span", "event-log-name");
  const track = make("span", "event-log-bar");
  const fill = make("span", "event-log-bar-fill");
  track.append(fill);
  const when = make("span", "event-log-when");
  const elapsed = make("span", "event-log-dur");
  const outcome = make("span", "event-log-outcome");
  const semantic = make("span", "event-log-semantic");
  head.append(chevron, kind, name, track, when, elapsed, outcome, semantic);
  const shown = make("div", "event-log-row");
  shown.append(head);
  /** @type {RowRefs} */
  const refs = {
    head,
    kind,
    name,
    fill,
    when,
    elapsed,
    outcome,
    semantic,
    row,
    onToggle: options.onToggle,
  };
  rowRefs.set(shown, refs);
  head.addEventListener("click", () => refs.onToggle(refs.row));
  patchRowElement(shown, refs, mb, row, options, true);
  return shown;
}

/**
 * Reconcile *containerEl*'s children to match *desiredNodes* in O(N) time without
 * detaching surviving in-order nodes. Calls *onRemove* on each departed element before
 * removing it so any active animations or timers on evicted rows release immediately.
 *
 * @param {HTMLElement} containerEl
 * @param {ReadonlyArray<Node>} desiredNodes
 * @param {(node: HTMLElement) => void} [onRemove]
 */
function reconcileChildren(containerEl, desiredNodes, onRemove) {
  const desiredSet = new Set(desiredNodes);
  for (const child of [...containerEl.childNodes]) {
    if (!desiredSet.has(child)) {
      if (onRemove && child.nodeType === 1) {
        onRemove(/** @type {HTMLElement} */ (child));
      }
      /** @type {ChildNode} */ (child).remove();
    }
  }
  const hasPrevSibling = Reflect.has(containerEl, "previousSibling");
  /** @type {ChildNode | null} */
  let nextAnchor = null;
  let fallbackCursor = containerEl.childNodes.length - 1;
  for (let i = desiredNodes.length - 1; i >= 0; i -= 1) {
    const node = /** @type {ChildNode} */ (desiredNodes[i]);
    if (hasPrevSibling) {
      /** @type {ChildNode | null} */
      const expectedPrev = nextAnchor !== null ? nextAnchor.previousSibling : containerEl.lastChild;
      if (expectedPrev !== node) {
        containerEl.insertBefore(node, nextAnchor);
      }
    } else if (containerEl.childNodes[fallbackCursor] === node) {
      fallbackCursor -= 1;
    } else {
      containerEl.insertBefore(node, nextAnchor);
      fallbackCursor = Array.prototype.indexOf.call(containerEl.childNodes, node) - 1;
    }
    nextAnchor = node;
  }
}

/**
 * Compact signature for one rendered `EventRow`, shared across Timeline, Latency, and
 * Errors so unchanged rows skip DOM writes on live refreshes.
 *
 * @param {EventRow} row
 * @param {number} depth
 * @param {string} [extra]
 * @returns {string}
 */
function rowRenderSignature(row, depth, extra = "") {
  const liveElapsed = row.state === "unfinished" ? Math.round(row.elapsed_ms ?? 0) : "";
  const httpStatus = record(row.attrs).http_status ?? "";
  return `${depth}|${row.matched}|${row.children}|${row.below}|${row.traffic ?? ""}|${row.state ?? ""}|${row.outcome ?? ""}|${row.dur_ms ?? ""}|${row.opens ?? 0}|${liveElapsed}|${row.cli ?? row.name}|${row.summary ?? ""}|${httpStatus}|${extra}`;
}

/**
 * Update an already-mounted `.event-log-row` in place.
 *
 * @param {HTMLElement} shown
 * @param {MetabrowserPublicSdk} mb
 * @param {EventRow} row
 * @param {RowElementOptions} options
 * @returns {boolean} True when patched in place; false if the caller should rebuild it.
 */
function updateRowElement(shown, mb, row, options) {
  const refs = rowRefs.get(shown);
  if (!refs) {
    return false;
  }
  patchRowElement(shown, refs, mb, row, options, false);
  return true;
}

// ── The mount each view shares ─────────────────────────────────────────────────────

/**
 * @typedef {Object} Frame The parts of a view, which each fills.
 * @property {HTMLElement} summary
 * @property {HTMLElement} filters
 * @property {HTMLElement} body
 */

/**
 * @param {HTMLElement} container
 * @param {boolean} filterable
 * @returns {Frame}
 */
function frame(container, filterable) {
  const summary = make("div", "event-log-head");
  const filters = make("div", "event-log-filters");
  const body = make("div", "event-log-body");
  container.replaceChildren(summary, ...(filterable ? [filters] : []), body);
  return { summary, filters, body };
}

/**
 * @param {Frame} parts
 * @param {unknown} error
 */
function showFailure(parts, error) {
  // The route's `error` is its reader sentence; its `detail`, and an exception's own text,
  // are the console's (docs/design-system-messages.md, "Where the Detail Goes").
  const answer = /** @type {{payload?: {error?: unknown}}} */ (error)?.payload;
  const said =
    typeof answer?.error === "string" && answer.error
      ? answer.error
      : "Could not read the event log.";
  console.error("metabrowser event log: the view could not be read", error);
  parts.summary.replaceChildren();
  parts.body.replaceChildren(notice(said, "error"));
}

/**
 * Mount a view: the frame at once, then the answer to the route it reads.
 *
 * @param {HTMLElement} container
 * @param {EventLogRenderContext} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {ViewName} view
 */
export function mountEventLogView(container, ctx, mb, view) {
  disposeEventLogView(container);
  /** @type {Mount} */
  const mount = { abort: new AbortController(), generation: 0 };
  mounts.set(container, mount);
  const path = ctx.path ?? "";
  const live = ctx.liveEventLog === true || typeof ctx.readLiveView === "function";
  const compact = ctx.compact === true;
  const sharedKey = live ? (ctx.liveKey ?? "__live_event_log__") : path;
  const shared = acquireShared(sharedKey);
  const filterable = !compact && view !== "errors";
  const parts = frame(container, filterable);
  // The views of one file choose their filters together: this object is theirs, and
  // `applied` is the choice this view last drew, so a view shown again after another
  // changed it knows it is stale.
  const filters = shared.filters;
  let applied = shared.version;
  /** @type {{kinds: string[], outcomes: string[], edges: number[]}} */
  let vocabulary = { kinds: [], outcomes: [], edges: [] };
  /** @type {Order} */
  let order = ctx.liveOrder ?? (live ? "newest" : "oldest");
  /** @type {TimelineState} */
  let timeline = createTimeline(order);
  /** @type {Record<string, unknown>} */
  let head = {};
  /** The most rows the server answers with, which a longer reach is made in pages of. */
  let maxLimit = 1000;
  /** @type {Set<string>} */
  const opened = new Set();
  /**
   * The rows the Latency and Errors views drew, by key: a repaint makes each a new node,
   * and a person on one by keyboard is put back on the new node of the same row.
   *
  /**
   * The rows the Latency and Errors views drew, by key, with their render signatures so
   * live refreshes update only changed rows and keep surviving DOM nodes attached.
   *
   * @type {Map<string, {signature: string, node: HTMLElement}>}
   */
  let rowNodes = new Map();
  /** @type {HTMLElement | null} */
  let listedRowContainer = null;
  /** @type {Promise<void>} */
  let firstPage = Promise.resolve();
  /** @type {HTMLElement | null} */
  let revealNote = null;
  let hasInitialPaint = false;
  let silentInFlight = false;
  let silentInFlightAnimate = false;
  /** @type {"none" | "animate" | "settled"} */
  let silentQueuedMode = "none";

  /** @type {Set<() => void>} */
  const activeRowCleanups = new Set();
  /** @type {Map<HTMLElement, () => void>} */
  const activeSlideCleanups = new Map();
  /** @type {Map<HTMLElement, () => void>} */
  const activeEnterCleanups = new Map();
  /** @type {Map<HTMLElement, number>} */
  const activeClipCounts = new Map();

  /** @param {HTMLElement} clipHost */
  const acquireHostClip = (clipHost) => {
    const next = (activeClipCounts.get(clipHost) ?? 0) + 1;
    activeClipCounts.set(clipHost, next);
    clipHost.dataset.animatingInsert = "true";
  };

  /** @param {HTMLElement} clipHost */
  const releaseHostClip = (clipHost) => {
    const prev = activeClipCounts.get(clipHost) ?? 0;
    if (prev <= 1) {
      activeClipCounts.delete(clipHost);
      delete clipHost.dataset.animatingInsert;
    } else {
      activeClipCounts.set(clipHost, prev - 1);
    }
  };

  /** @param {HTMLElement} node */
  const cleanupNodeAnimations = (node) => {
    activeSlideCleanups.get(node)?.();
    activeEnterCleanups.get(node)?.();
  };

  const cancelRowAnimations = () => {
    // Explicit cancellation/non-animated sync always wins over any in-flight or queued
    // animated refresh so stale ticks can never fire animations after close or reopen.
    silentInFlightAnimate = false;
    if (silentQueuedMode === "animate") {
      silentQueuedMode = "settled";
    }
    for (const cleanup of [...activeRowCleanups]) {
      cleanup();
    }
    activeRowCleanups.clear();
    activeSlideCleanups.clear();
    activeEnterCleanups.clear();
    for (const host of activeClipCounts.keys()) {
      delete host.dataset.animatingInsert;
    }
    activeClipCounts.clear();
    delete parts.body.dataset.animatingInsert;
    if (listedRowContainer) {
      delete listedRowContainer.dataset.animatingInsert;
    }
  };

  /**
   * Capture current visual top coordinates of up to `ROW_INSERT_FLIP_LIMIT` existing rows
   * before DOM reconciliation so FLIP can glide them smoothly in the insertion direction.
   *
   * @param {Iterable<HTMLElement>} nodes
   * @returns {Map<HTMLElement, number>}
   */
  const measureRowTops = (nodes) => {
    /** @type {Map<HTMLElement, number>} */
    const tops = new Map();
    let countMeasured = 0;
    for (const node of nodes) {
      if (countMeasured >= ROW_INSERT_FLIP_LIMIT) {
        break;
      }
      if (typeof node.getBoundingClientRect !== "function") {
        continue;
      }
      const rect = node.getBoundingClientRect();
      if (rect.height > 0) {
        tops.set(node, rect.top);
        countMeasured += 1;
      }
    }
    return tops;
  };

  /**
   * Play a rapid, unmistakable directional insertion animation for newly arrived rows and
   * FLIP-glide existing sibling rows smoothly in lockstep so the insertion direction is
   * immediately clear.
   *
   * @param {HTMLElement} clipHost Row-list container whose vertical edge clips entering rows.
   * @param {Map<HTMLElement, number>} beforeTops
   * @param {ReadonlyArray<HTMLElement>} insertedNodes
   * @param {ReadonlyArray<HTMLElement>} existingNodes
   * @param {"down" | "up"} direction
   */
  const animateRowInsertions = (clipHost, beforeTops, insertedNodes, existingNodes, direction) => {
    if (insertedNodes.length === 0 || prefersReducedMotion()) {
      return;
    }
    if (typeof clipHost.getBoundingClientRect === "function") {
      if (clipHost.getBoundingClientRect().height <= 0) {
        return;
      }
    }

    // Cancel any prior slide animations on existing rows AFTER measuring `beforeTops`
    // (which included their mid-flight visual transform) so measuring `afterTop` yields
    // the true settled layout position for seamless burst retargeting.
    for (const node of existingNodes) {
      activeSlideCleanups.get(node)?.();
    }

    let maxDownShift = 0;
    let maxUpShift = 0;
    /** @type {Array<{ node: HTMLElement, deltaY: number }>} */
    const shifts = [];
    for (const node of existingNodes) {
      const beforeTop = beforeTops.get(node);
      if (beforeTop === undefined || typeof node.getBoundingClientRect !== "function") {
        continue;
      }
      const afterRect = node.getBoundingClientRect();
      if (afterRect.height <= 0) {
        continue;
      }
      const deltaY = beforeTop - afterRect.top;
      if (Math.abs(deltaY) < 0.5) {
        continue;
      }
      if (deltaY < 0) {
        maxDownShift = Math.max(maxDownShift, -deltaY);
      } else {
        maxUpShift = Math.max(maxUpShift, deltaY);
      }
      shifts.push({ node, deltaY });
    }

    let insertedBlockHeight = 0;
    for (const node of insertedNodes) {
      if (typeof node.getBoundingClientRect === "function") {
        const rect = node.getBoundingClientRect();
        if (rect.height > 0) {
          insertedBlockHeight += rect.height;
        }
      }
    }

    let enterOffsetPx;
    if (direction === "down") {
      const mag =
        maxDownShift > 0
          ? maxDownShift
          : insertedBlockHeight > 0
            ? insertedBlockHeight
            : ROW_INSERT_FALLBACK_OFFSET_PX;
      enterOffsetPx = -Math.min(
        ROW_INSERT_MAX_SHIFT_PX,
        Math.max(ROW_INSERT_FALLBACK_OFFSET_PX, mag),
      );
    } else {
      const mag =
        maxUpShift > 0
          ? maxUpShift
          : insertedBlockHeight > 0
            ? insertedBlockHeight
            : ROW_INSERT_FALLBACK_OFFSET_PX;
      enterOffsetPx = Math.min(
        ROW_INSERT_MAX_SHIFT_PX,
        Math.max(ROW_INSERT_FALLBACK_OFFSET_PX, mag),
      );
    }

    /**
     * @param {HTMLElement} node
     * @param {Keyframe[]} keyframes
     * @returns {boolean} True when a WAAPI animation started cleanly.
     */
    const startSlide = (node, keyframes) => {
      if (typeof node.animate !== "function") {
        return false;
      }
      activeSlideCleanups.get(node)?.();
      /** @type {Animation | null} */
      let anim = null;
      try {
        anim = node.animate(keyframes, {
          duration: ROW_INSERT_SLIDE_MS,
          easing: ROW_INSERT_EASING,
        });
      } catch {
        return false;
      }
      if (!anim) {
        return false;
      }
      acquireHostClip(clipHost);
      let done = false;
      /** @type {ReturnType<typeof setTimeout> | null} */
      let slideTimer = null;
      const finish = () => {
        if (done) {
          return;
        }
        done = true;
        if (slideTimer !== null) {
          clearTimeout(slideTimer);
          slideTimer = null;
        }
        activeRowCleanups.delete(cancel);
        if (activeSlideCleanups.get(node) === cancel) {
          activeSlideCleanups.delete(node);
        }
        releaseHostClip(clipHost);
      };
      const cancel = () => {
        if (done) {
          return;
        }
        finish();
        try {
          anim.cancel();
        } catch {
          // Ignore already-finished animation cancellation errors.
        }
      };
      activeSlideCleanups.set(node, cancel);
      activeRowCleanups.add(cancel);
      anim.onfinish = finish;
      anim.oncancel = finish;
      slideTimer = setTimeout(finish, ROW_INSERT_SLIDE_CLEANUP_MS);
      return true;
    };

    for (const { node, deltaY } of shifts) {
      const clamped = Math.max(-ROW_INSERT_MAX_SHIFT_PX, Math.min(ROW_INSERT_MAX_SHIFT_PX, deltaY));
      startSlide(node, [
        { transform: `translate3d(0, ${clamped.toFixed(1)}px, 0)` },
        { transform: "translate3d(0, 0, 0)" },
      ]);
    }

    for (const node of insertedNodes) {
      activeEnterCleanups.get(node)?.();
      const slideStarted = startSlide(node, [
        { transform: `translate3d(0, ${enterOffsetPx.toFixed(1)}px, 0)`, opacity: 0 },
        { transform: "translate3d(0, 0, 0)", opacity: 1 },
      ]);
      if (!slideStarted) {
        continue;
      }
      node.classList.add("event-log-row-entering");
      node.dataset.entering = direction;

      let cleaned = false;
      /** @type {ReturnType<typeof setTimeout> | null} */
      let fallbackTimer = null;
      /** @param {Event} event */
      const onAnimDone = (event) => {
        const animEvent = /** @type {AnimationEvent} */ (event);
        if (animEvent.target !== node) {
          return;
        }
        if (animEvent.animationName && animEvent.animationName !== "event-log-row-arrive") {
          return;
        }
        cleanupEnter();
      };
      const cleanupEnter = () => {
        if (cleaned) {
          return;
        }
        cleaned = true;
        if (fallbackTimer !== null) {
          clearTimeout(fallbackTimer);
          fallbackTimer = null;
        }
        node.removeEventListener?.("animationend", onAnimDone);
        node.removeEventListener?.("animationcancel", onAnimDone);
        node.classList.remove("event-log-row-entering");
        delete node.dataset.entering;
        if (activeEnterCleanups.get(node) === cleanupEnter) {
          activeEnterCleanups.delete(node);
        }
        activeRowCleanups.delete(cleanupEnter);
      };
      activeEnterCleanups.set(node, cleanupEnter);
      activeRowCleanups.add(cleanupEnter);
      node.addEventListener("animationend", onAnimDone);
      node.addEventListener("animationcancel", onAnimDone);
      fallbackTimer = setTimeout(cleanupEnter, ROW_INSERT_ARRIVE_CLEANUP_MS);
    }
  };

  /**
   * Take a row seen here to its place in the Timeline: the view opens, the log is asked
   * where the row is, and the Timeline opens each span above it, reads the pages that
   * hold them, and focuses it.
   *
   * @param {string} key
   */
  const showInTimeline = async (key) => {
    shared.focus = key;
    if (live && typeof ctx.onShowInTimeline === "function") {
      ctx.onShowInTimeline(key);
      shared.reveal?.();
      return;
    }
    try {
      await mb.navigation.open({ path }, { viewId: "timeline" });
    } catch {
      // The shell says why a view could not open; the request is dropped with it.
      shared.focus = null;
      return;
    }
    shared.reveal?.();
  };

  /** @param {string} route @param {Record<string, string>} extra */
  const read = (route, extra) => {
    if (!live) {
      return mb.fetchPluginData(
        "event-log",
        route,
        { path, ...extra },
        { signal: mount.abort.signal },
      );
    }
    /** @type {Record<string, string>} */
    const liveParams = { ...extra };
    if (
      Array.isArray(ctx.liveCategories) &&
      !Object.hasOwn(liveParams, "filter") &&
      !Object.hasOwn(liveParams, "traffic")
    ) {
      Object.assign(liveParams, trafficQueryParams(ctx.liveCategories));
    } else if (ctx.liveFilter && !Object.hasOwn(liveParams, "filter")) {
      liveParams.filter = ctx.liveFilter;
    }
    if (
      typeof ctx.liveLimit === "number" &&
      Number.isFinite(ctx.liveLimit) &&
      ctx.liveLimit > 0 &&
      !Object.hasOwn(liveParams, "limit")
    ) {
      liveParams.limit = String(Math.floor(ctx.liveLimit));
    }
    if (typeof ctx.readLiveView === "function") {
      return ctx.readLiveView(route, liveParams, mount.abort.signal);
    }
    return fetchLiveEventLogView(route, liveParams, mount.abort.signal);
  };

  const current = () => mounts.get(container) === mount;

  /** Draw the filter bar from what the last answer said the words are. */
  const paintFilters = () => {
    if (filterable && vocabulary.kinds.length > 0) {
      drawFilters(parts.filters, mb, filters, vocabulary, view === "timeline" ? order : null);
    }
  };

  /**
   * @param {Record<string, unknown>} log
   */
  const takeHead = (log) => {
    head = log;
    vocabulary = {
      kinds: list(log.kinds).map(text),
      outcomes: list(log.outcomes).map(text),
      edges: list(log.edges_ms).map(count),
    };
    const existingStrip = /** @type {HTMLElement | null} */ (parts.summary.firstElementChild);
    const updatedInPlace =
      compact &&
      Boolean(existingStrip?.classList.contains("event-log-summary-compact")) &&
      updateCompactSummaryStrip(/** @type {HTMLElement} */ (existingStrip), log, mb);
    const skipped = skippedNotice(log, mb);
    if (updatedInPlace) {
      const existingNotice = parts.summary.querySelector(".event-log-notice");
      if (skipped === null) {
        existingNotice?.remove();
      } else if (existingNotice) {
        existingNotice.textContent = skipped.textContent;
      } else {
        parts.summary.append(skipped);
      }
      return;
    }
    parts.summary.replaceChildren(summaryStrip(log, mb, compact));
    if (skipped) {
      parts.summary.append(skipped);
    }
  };

  const settled = () => {
    parts.body.className = "event-log-body";
    parts.body.replaceChildren();
  };

  const pendingLog = mb.createLoadingProgress("missing", "Reading the event log");
  const loading = () => {
    if (pendingLog.parentNode !== parts.body) {
      parts.body.replaceChildren(pendingLog);
    }
  };

  // ── Timeline ──────────────────────────────────────────────────────────────────

  /**
   * What each line drawn is, by the line's identity, so that a row already drawn as it
   * would be drawn again is kept, and only the nodes that changed are touched. Measured in
   * headless Chrome on 2026-11-19 on a 2 MiB segment (about 6,000 roots) at a load average
   * near 20: reading the next page of 200 rows took 53 to 83 ms from the click to the next
   * frame at every size up to 5,000 rows held, where drawing every row again each time
   * took 82 ms at 400 rows, 181 at 1,000, 364 at 2,000, and 793 at 5,000, a cost in the
   * rows held and not in the rows added. A page of 200 rows is 2,771 nodes.
   *
   * @type {Map<string, {signature: string, node: HTMLElement, open: boolean}>}
   */
  let drawn = new Map();

  /**
   * Persistent scroll-pagination sentinels per timeline level (`""` for root, or parent span
   * key for nested child continuations), so repaints keep each sentinel's observer and
   * `--loading-state-delay` timer intact.
   *
   * @type {Map<string, {host: HTMLElement, handle: ReturnType<MetabrowserPublicSdk["mountInfiniteScrollSentinel"]>}>}
   */
  const sentinels = new Map();

  const disposeSentinels = () => {
    for (const entry of sentinels.values()) {
      entry.handle.dispose();
      entry.host.remove();
    }
    sentinels.clear();
  };

  /**
   * @param {string | null} parent
   * @param {number} depth
   * @returns {HTMLElement}
   */
  const ensureTailSentinel = (parent, depth) => {
    const key = parent ?? "";
    const existing = sentinels.get(key);
    if (existing !== undefined) {
      existing.host.style.setProperty("--event-log-depth", String(depth));
      return existing.host;
    }
    const host = make("div", "event-log-more-sentinel");
    host.style.setProperty("--event-log-depth", String(depth));
    host.setAttribute("data-event-log-parent", key);
    const scroller =
      /** @type {HTMLElement | null} */ (
        container.closest?.(".network-status-body") ??
          container.closest?.("#preview-pane") ??
          container.closest?.(".preview-pane")
      ) ?? undefined;
    const handle = mb.mountInfiniteScrollSentinel(host, {
      ...(scroller !== undefined ? { scroller } : {}),
      label: parent === null ? "Reading more log entries" : "Reading more nested log entries",
      canLoadMore: () => {
        const level = timeline.levels.get(key);
        return Boolean(level?.hasMore);
      },
      isLoading: () => {
        const level = timeline.levels.get(key);
        return Boolean(level?.loading);
      },
      hasError: () => {
        const level = timeline.levels.get(key);
        return Boolean(level && level.error !== null);
      },
      errorMessage: () => timeline.levels.get(key)?.error ?? "The page could not be read.",
      onLoadMore: () => loadLevel(parent),
      onRetry: () => {
        const level = timeline.levels.get(key);
        if (level) {
          if (level.rows.length === 0 && !level.hasMore) {
            timeline.levels.delete(key);
          } else {
            level.error = null;
          }
        }
        return loadLevel(parent);
      },
      ...(compact ? { rootMargin: "0px 0px 160px 0px" } : {}),
      signal: mount.abort.signal,
    });
    sentinels.set(key, { host, handle });
    return host;
  };

  /**
   * @param {TimelineLine} line
   * @returns {[string, string]} The line's identity and what it looks like.
   */
  const lineIdentity = (line) => {
    if (line.kind === "row") {
      return [`row:${line.row.key}`, rowRenderSignature(line.row, line.depth)];
    }
    return [`tail:${line.parent ?? ""}`, `tail:${line.depth}`];
  };

  /**
   * @param {TimelineLine} line
   * @param {number} extent
   */
  const buildLine = (line, extent) => {
    if (line.kind === "row") {
      return rowElement(mb, line.row, {
        depth: line.depth,
        open: line.open,
        bar: axisBar(line.row, extent, MIN_BAR),
        showPath: false,
        compact,
        onToggle: toggleTimelineRow,
      });
    }
    return ensureTailSentinel(line.parent, line.depth);
  };

  /**
   * @param {{ toggledKey?: string, animateInsertions?: boolean }} [options]
   */
  const paintTimeline = (options = {}) => {
    const toggledKey = options.toggledKey;
    const shouldAnimate = options.animateInsertions === true && hasInitialPaint;
    const extent = figure(head.extent_ms) ?? 0;
    const lines = flatten(timeline);
    if (lines.length === 0 && wantsPage(timeline, null) === false) {
      cancelRowAnimations();
      disposeSentinels();
      drawn = new Map();
      parts.body.replaceChildren(
        notice(
          filtersActive(filters)
            ? "Nothing in this log matches these filters."
            : "This log holds no records.",
        ),
      );
      hasInitialPaint = true;
      return;
    }

    const beforeTops =
      shouldAnimate && !prefersReducedMotion()
        ? measureRowTops(
            [...drawn.entries()]
              .filter(([identity]) => identity.startsWith("row:"))
              .map(([, entry]) => entry.node),
          )
        : new Map();

    /** @type {typeof drawn} */
    const now = new Map();
    /** @type {Set<string>} */
    const activeTailKeys = new Set();
    /** @type {HTMLElement[]} */
    const insertedRows = [];
    /** @type {HTMLElement[]} */
    const existingRows = [];
    for (const line of lines) {
      if (line.kind !== "row") {
        activeTailKeys.add(line.parent ?? "");
      }
      const [identity, signature] = lineIdentity(line);
      const held = drawn.get(identity);
      let node;
      if (held !== undefined) {
        if (held.signature === signature) {
          node = held.node;
          if (line.kind === "row" && line.open !== held.open) {
            setRowDetail(node, line.row, line.open, line.row.key === toggledKey, compact, mb);
          }
        } else if (
          line.kind === "row" &&
          updateRowElement(held.node, mb, line.row, {
            depth: line.depth,
            open: held.open,
            bar: axisBar(line.row, extent, MIN_BAR),
            showPath: false,
            compact,
            onToggle: toggleTimelineRow,
          })
        ) {
          node = held.node;
          if (line.open !== held.open) {
            setRowDetail(node, line.row, line.open, line.row.key === toggledKey, compact, mb);
          }
        } else {
          node = buildLine(line, extent);
        }
        if (line.kind === "row") {
          existingRows.push(node);
        }
      } else {
        node = buildLine(line, extent);
        if (line.kind === "row") {
          insertedRows.push(node);
        }
      }
      now.set(identity, { signature, node, open: line.kind === "row" && line.open });
    }
    // Reconcile DOM children cleanly in O(N): remove only departed nodes (releasing any
    // active animations immediately) and move/insert only newly arrived or reordered nodes.
    const after = [...now.values()].map((entry) => entry.node);
    reconcileChildren(parts.body, after, cleanupNodeAnimations);
    drawn = now;
    hasInitialPaint = true;
    for (const [key, entry] of [...sentinels.entries()]) {
      if (!activeTailKeys.has(key)) {
        entry.handle.dispose();
        entry.host.remove();
        sentinels.delete(key);
      } else {
        entry.handle.sync();
      }
    }
    if (shouldAnimate && insertedRows.length > 0) {
      animateRowInsertions(
        parts.body,
        beforeTops,
        insertedRows,
        existingRows,
        order === "oldest" ? "up" : "down",
      );
    }
  };

  /**
   * Read the next page of a level, and draw it.
   *
   * @param {string | null} parent
   * @param {{through?: number}} [reach] `through`: the place of a row the level has to
   *   hold, so the page is as long as that takes, to the server's most.
   */
  const loadLevel = async (parent, reach = {}) => {
    if (!wantsPage(timeline, parent)) {
      return;
    }
    const generation = mount.generation;
    const state = timeline;
    const params = pageParams(state, parent, filters, { through: reach.through, maxLimit });
    beginPage(state, parent);
    if (head.records !== undefined) {
      paintTimeline();
    }
    try {
      const answer = await read("timeline", params);
      if (!current() || generation !== mount.generation) {
        return;
      }
      if (head.records === undefined) {
        settled();
        takeHead(record(answer.log));
        paintFilters();
      }
      maxLimit = count(answer.max_limit) || maxLimit;
      takePage(state, parent, {
        rows: /** @type {EventRow[]} */ (list(answer.rows)),
        total: count(answer.total),
        offset: count(answer.offset),
        limit: count(answer.limit),
        has_more: answer.has_more === true,
      });
    } catch (error) {
      if (!current() || generation !== mount.generation || mount.abort.signal.aborted) {
        return;
      }
      if (head.records === undefined) {
        showFailure(parts, error);
        return;
      }
      failPage(
        state,
        parent,
        text(record(record(error).payload).error) || "The page could not be read.",
      );
    }
    paintTimeline();
  };

  /** @param {EventRow} row */
  const toggleTimelineRow = (row) => {
    const kept = hasFocus(drawn.get(`row:${row.key}`)?.node.childNodes[0]);
    const open = toggleRow(timeline, row.key);
    paintTimeline({ toggledKey: row.key });
    if (open && (row.children ?? 0) > 0 && wantsPage(timeline, row.key)) {
      void loadLevel(row.key);
    }
    if (kept) {
      focusHead(drawn.get(`row:${row.key}`)?.node);
    }
  };

  /**
   * Read pages of a level until it holds the row at *index*.
   *
   * @param {string | null} parent
   * @param {number} index
   * @param {number} generation The reading this is for; a newer one ends it.
   */
  const holdThrough = async (parent, index, generation) => {
    while (!holds(timeline, parent, index)) {
      const before = timeline.levels.get(parent ?? "")?.rows.length ?? 0;
      if (!wantsPage(timeline, parent)) {
        return false;
      }
      await loadLevel(parent, { through: index });
      const after = timeline.levels.get(parent ?? "")?.rows.length ?? 0;
      if (!current() || generation !== mount.generation || after <= before) {
        return holds(timeline, parent, index);
      }
    }
    return true;
  };

  /** Wait until this view is the one shown: a hidden one has nothing to scroll or focus. */
  const whenShown = () =>
    new Promise((resolve) => {
      if (!mb.viewState || mb.viewState.isActive(container)) {
        resolve(undefined);
        return;
      }
      const done = () => {
        off();
        resolve(undefined);
      };
      const off = mb.viewState.subscribeActive(container, (active) => active && done());
      mount.abort.signal.addEventListener("abort", done, { once: true });
    });

  /** @param {string} message */
  const sayWhyNotShown = (message) => {
    revealNote ??= make("div", "event-log-reveal-note");
    revealNote.replaceChildren(notice(message));
    parts.summary.append(revealNote);
  };

  /**
   * Show the row *key* in the timeline: asked where it is under no filter, each span above
   * it opened with the page that holds the next, and the row itself scrolled to and focused.
   *
   * @param {string} key
   */
  const reveal = async (key) => {
    await firstPage;
    await whenShown();
    if (!current() || head.records === undefined) {
      return;
    }
    revealNote?.remove();
    if (filtersActive(filters)) {
      // The row may be one the filter hides, and a row asked for is shown, so the log is
      // shown whole; the bar says what is chosen.
      Object.assign(filters, emptyFilters());
      shared.version += 1;
      applied = shared.version;
      paintFilters();
      await startTimeline();
      if (!current()) {
        return;
      }
    }
    const generation = mount.generation;
    /** @type {Record<string, unknown>} */
    let answer;
    try {
      answer = await read("timeline", {
        ...filterParams(filters),
        ...(order === "newest" ? { order } : {}),
        focus: key,
        limit: "1",
      });
    } catch {
      sayWhyNotShown("The log could not be asked where that row is.");
      return;
    }
    if (!current() || generation !== mount.generation) {
      return;
    }
    const where = record(answer.focus);
    if (where.found !== true) {
      sayWhyNotShown("That row is not in this log’s timeline.");
      return;
    }
    const steps = list(where.steps).map(record);
    for (const [place, step] of steps.entries()) {
      const above = typeof step.parent === "string" ? step.parent : null;
      if (!(await holdThrough(above, count(step.index), generation))) {
        sayWhyNotShown("The rows above that one could not all be read.");
        return;
      }
      if (place < steps.length - 1) {
        timeline.open.add(text(step.key));
      }
    }
    paintTimeline();
    for (const line of drawn.values()) {
      line.node.removeAttribute("data-revealed");
    }
    const node = drawn.get(`row:${key}`)?.node;
    if (node !== undefined) {
      node.setAttribute("data-revealed", "");
      node.scrollIntoView?.({ block: "center" });
      focusHead(node);
    }
  };

  /** Show the row another view asked for, once, when this is the Timeline. */
  const showAsked = () => {
    const key = shared.focus;
    if (key !== null) {
      shared.focus = null;
      void reveal(key);
    }
  };

  /** @returns {Promise<void>} */
  const startTimeline = () => {
    mount.generation += 1;
    cancelRowAnimations();
    disposeSentinels();
    drawn = new Map();
    hasInitialPaint = false;
    loading();
    timeline = createTimeline(order);
    head = {};
    firstPage = loadLevel(null);
    return firstPage;
  };

  // ── Latency ───────────────────────────────────────────────────────────────────

  /** @param {Record<string, unknown>} answer @param {string[]} labels */
  const histogramElement = (answer, labels) => {
    const counts = list(answer.histogram).map(count);
    const tallest = Math.max(1, ...counts);
    const bars = make("ol", "event-log-histogram");
    counts.forEach((n, index) => {
      const column = make("li", "event-log-hist-column");
      column.setAttribute("data-empty", n === 0 ? "true" : "false");
      const mark = make("span", "event-log-hist-bar");
      mark.style.setProperty("--event-log-hist-share", `${((n / tallest) * 100).toFixed(1)}%`);
      column.append(
        make("span", "event-log-hist-count", [mb.formatInteger(n)]),
        mark,
        make("span", "event-log-hist-label", [labels[index] ?? ""]),
      );
      bars.append(column);
    });
    return bars;
  };

  /** @param {EventRow} picked */
  const toggleListed = (picked) => {
    const open = !opened.delete(picked.key);
    if (open) {
      opened.add(picked.key);
    }
    const entry = rowNodes.get(picked.key);
    if (entry) {
      setRowDetail(entry.node, picked, open, true, compact, mb);
    }
  };

  /**
   * Reconcile a non-Timeline row list (`Latency` or `Errors`) in place inside a dedicated
   * `.event-log-row-list` wrapper so surviving rows keep DOM identity, focus, spinners,
   * and expanded details, and entering rows clip cleanly beneath their section heading.
   *
   * @param {ReadonlyArray<EventRow>} rows
   * @param {(row: EventRow) => number} barWidthOf
   * @param {boolean} shouldAnimate
   * @returns {{
   *   rowList: HTMLElement,
   *   beforeTops: Map<HTMLElement, number>,
   *   insertedRows: HTMLElement[],
   *   existingRows: HTMLElement[],
   * }}
   */
  const reconcileListedRows = (rows, barWidthOf, shouldAnimate) => {
    const prevNodes = rowNodes;
    const beforeTops =
      shouldAnimate && !prefersReducedMotion()
        ? measureRowTops([...prevNodes.values()].map((entry) => entry.node))
        : new Map();
    const rowList =
      listedRowContainer && listedRowContainer.parentNode === parts.body
        ? listedRowContainer
        : make("div", "event-log-row-list");
    listedRowContainer = rowList;
    /** @type {typeof rowNodes} */
    const nextNodes = new Map();
    /** @type {HTMLElement[]} */
    const orderedNodes = [];
    /** @type {HTMLElement[]} */
    const insertedRows = [];
    /** @type {HTMLElement[]} */
    const existingRows = [];
    for (const row of rows) {
      const width = barWidthOf(row);
      const pathSig = (row.path ?? []).map((p) => `${p.key}:${p.name}`).join(",");
      const signature = rowRenderSignature(row, 0, `${width.toFixed(4)}|${pathSig}`);
      const rowOpts = {
        depth: 0,
        open: opened.has(row.key),
        bar: { left: 0, width },
        showPath: true,
        compact,
        onToggle: toggleListed,
        onShow: showInTimeline,
      };
      const held = prevNodes.get(row.key);
      if (held) {
        prevNodes.delete(row.key);
      }
      let node;
      if (held) {
        if (held.signature === signature) {
          node = held.node;
        } else if (updateRowElement(held.node, mb, row, rowOpts)) {
          node = held.node;
        } else {
          node = rowElement(mb, row, rowOpts);
        }
        existingRows.push(node);
      } else {
        node = rowElement(mb, row, rowOpts);
        insertedRows.push(node);
      }
      if (!nextNodes.has(row.key)) {
        nextNodes.set(row.key, { signature, node });
      }
      orderedNodes.push(node);
    }
    reconcileChildren(rowList, orderedNodes, cleanupNodeAnimations);
    rowNodes = nextNodes;
    return { rowList, beforeTops, insertedRows, existingRows };
  };

  /**
   * @param {Record<string, unknown>} answer
   * @param {{ animateInsertions?: boolean }} [options]
   */
  const paintLatency = (answer, options = {}) => {
    const shouldAnimate = options.animateInsertions === true && hasInitialPaint;
    const items = /** @type {EventRow[]} */ (list(answer.items));
    const labels = bucketLabels(list(answer.edges_ms).map(count));
    const longest = Math.max(0, ...items.map((row) => row.elapsed_ms ?? 0));
    /** @type {Node[]} */
    const bodyChildren = [
      heading("Distribution of times"),
      histogramElement(answer, labels),
      heading(
        "Slowest",
        `${mb.formatInteger(items.length)} of ${mb.formatInteger(count(answer.timed))}`,
      ),
    ];
    if (items.length === 0) {
      cancelRowAnimations();
      rowNodes = new Map();
      listedRowContainer = null;
      bodyChildren.push(
        notice(
          filtersActive(filters)
            ? "Nothing in this log matches these filters."
            : "Nothing in this log took time.",
        ),
      );
      reconcileChildren(parts.body, bodyChildren);
      hasInitialPaint = true;
      return;
    }
    const { rowList, beforeTops, insertedRows, existingRows } = reconcileListedRows(
      items,
      (row) => Math.max(MIN_BAR, lengthShare(row.elapsed_ms, longest)),
      shouldAnimate,
    );
    bodyChildren.push(rowList);
    if (items.length < count(answer.timed)) {
      bodyChildren.push(
        notice(
          `${mb.formatInteger(count(answer.timed) - items.length)} quicker are not listed. The filters above narrow the list.`,
          "neutral",
        ),
      );
    }
    reconcileChildren(parts.body, bodyChildren);
    hasInitialPaint = true;
    if (shouldAnimate && insertedRows.length > 0) {
      animateRowInsertions(rowList, beforeTops, insertedRows, existingRows, "down");
    }
  };

  // ── By kind ───────────────────────────────────────────────────────────────────

  /**
   * @param {Array<[string, string]>} columns
   * @param {Array<Array<string | {text: string, className?: string}>>} rows
   */
  const table = (columns, rows) => {
    const headRow = make(
      "tr",
      "",
      columns.map(([label, align]) => {
        const cell = make("th", `event-log-cell event-log-cell-${align}`, [label]);
        cell.setAttribute("scope", "col");
        return cell;
      }),
    );
    const body = rows.map((cells) =>
      make(
        "tr",
        "",
        cells.map((cell, index) => {
          const cellText = typeof cell === "string" ? cell : cell.text;
          const extraClass = typeof cell === "string" ? "" : (cell.className ?? "");
          const baseClass = `event-log-cell event-log-cell-${columns[index]?.[1] ?? "start"}`;
          const td = make("td", extraClass ? `${baseClass} ${extraClass}` : baseClass, [cellText]);
          if (index === 0 && cellText) {
            td.dataset.tipText = cellText;
          }
          return td;
        }),
      ),
    );
    return make("table", "event-log-table", [
      make("thead", "", [headRow]),
      make("tbody", "", body),
    ]);
  };

  /**
   * Render one duration value with its design-system latency tier class when present.
   *
   * @param {number | null} ms
   * @returns {Node | string}
   */
  const latencySpan = (ms) => {
    const formatted = formatDuration(ms);
    const cls = mb.latencyClass?.(ms) ?? "";
    return formatted && cls ? make("span", cls, [formatted]) : formatted;
  };

  /** @param {Record<string, unknown>} answer */
  const paintKinds = (answer) => {
    const labels = bucketLabels(list(answer.edges_ms).map(count));
    parts.body.replaceChildren(heading("Distribution of times"), histogramElement(answer, labels));
    const kinds = list(answer.kinds).map(record);
    if (kinds.length === 0) {
      parts.body.append(
        notice(
          filtersActive(filters)
            ? "Nothing in this log matches these filters."
            : "This log holds no records.",
        ),
      );
      return;
    }
    for (const group of kinds) {
      const outcomes = Object.entries(record(group.outcomes))
        .map(([word, n]) => `${word.replace(/_/g, " ")} ${mb.formatInteger(count(n))}`)
        .join(" · ");
      const names = list(group.names).map(record);
      /** @type {Array<Node | string>} */
      const lineParts = [outcomes];
      if (group.p50_ms !== null) {
        lineParts.push(
          " — median ",
          latencySpan(figure(group.p50_ms)),
          ", 95th ",
          latencySpan(figure(group.p95_ms)),
          ", longest ",
          latencySpan(figure(group.max_ms)),
        );
      }
      const section = make("section", "event-log-kind-section", [
        heading(text(group.kind), mb.formatInteger(count(group.count))),
        make("p", "event-log-kind-line", lineParts),
        table(
          [
            ["Name", "start"],
            ["Count", "end"],
            ["Failed", "end"],
            ["Median", "end"],
            ["95th", "end"],
            ["Longest", "end"],
            ["Total", "end"],
          ],
          names.map((row) => {
            const p50 = figure(row.p50_ms);
            const p95 = figure(row.p95_ms);
            const max = figure(row.max_ms);
            return [
              text(row.name),
              mb.formatInteger(count(row.count)),
              mb.formatInteger(count(row.failed)),
              { text: formatDuration(p50), className: mb.latencyClass?.(p50) ?? "" },
              { text: formatDuration(p95), className: mb.latencyClass?.(p95) ?? "" },
              { text: formatDuration(max), className: mb.latencyClass?.(max) ?? "" },
              formatDuration(figure(row.total_ms)),
            ];
          }),
        ),
      ]);
      const more = count(group.names_more);
      if (more > 0) {
        section.append(make("p", "event-log-more-names", [`${mb.formatInteger(more)} more names`]));
      }
      parts.body.append(section);
    }
  };

  // ── Errors ────────────────────────────────────────────────────────────────────

  /**
   * One example of a failure, as a line: what it was and how it ended, where it ran, and
   * the way to its place in the Timeline.
   *
   * @param {Record<string, unknown>} example
   * @param {string} summary
   */
  const exampleLine = (example, summary) => {
    const key = text(example.key);
    return make("li", "", [summary, ...(key ? [" ", showButton(key, showInTimeline)] : [])]);
  };

  /**
   * Format one correlated connectivity transition or reachability probe entry for the
   * Errors view so users opening Errors after a red/yellow flash see the exact transition,
   * probe verdict, and latency immediately.
   *
   * @param {Record<string, unknown>} entry
   * @returns {HTMLElement}
   */
  const connectivityEntryElement = (entry) => {
    const kind = text(entry.kind);
    const key = text(entry.key);
    const tsRaw = text(entry.ts);
    const clock = tsRaw.length >= 23 ? `${tsRaw.slice(11, 23)} UTC` : tsRaw;
    /** @type {"ok" | "degraded" | "failed" | "quiet"} */
    let tone = "quiet";
    /** @type {string[]} */
    const partsList = [];
    if (clock) {
      partsList.push(clock);
    }

    if (kind === "connectivity") {
      const state = text(entry.state) || "unknown";
      const evKind = text(entry.event);
      const host = text(entry.host);
      const cause = text(entry.cause).replace(/_/g, " ");
      const detailText = text(entry.detail);
      if (state === "online") {
        tone = "ok";
      } else if (state === "degraded") {
        tone = "degraded";
      } else if (state === "offline") {
        tone = "failed";
      }
      const stateLabel =
        evKind === "recovered" && state === "online"
          ? "online (recovered)"
          : state.replace(/_/g, " ");
      partsList.push(host ? `${host} -> ${stateLabel}` : stateLabel);
      if (detailText) {
        partsList.push(detailText);
      } else if (cause) {
        partsList.push(cause);
      }
      const probeVerdict = text(entry.probe_verdict);
      const probeLat = figure(entry.probe_latency_ms);
      if (entry.probe_reachable === true) {
        partsList.push(
          probeLat !== null ? `probe reachable in ${formatDuration(probeLat)}` : "probe reachable",
        );
      } else if (entry.probe_reachable === false) {
        const verdictNote = probeVerdict ? ` (${probeVerdict.replace(/_/g, " ")})` : "";
        const latNote = probeLat !== null ? ` in ${formatDuration(probeLat)}` : "";
        partsList.push(`probe unreachable${verdictNote}${latNote}`);
      }
    } else {
      const target = text(entry.target) || "remote";
      const reachable = entry.reachable === true;
      const verdict = text(entry.verdict).replace(/_/g, " ");
      const lat = figure(entry.latency_ms) ?? figure(entry.dur_ms);
      tone = reachable ? "ok" : "failed";
      partsList.push(`Probe ${target}`);
      if (reachable) {
        partsList.push(lat !== null ? `reachable in ${formatDuration(lat)}` : "reachable");
      } else {
        const verdictNote = verdict && verdict !== "failed" ? ` (${verdict})` : "";
        const latNote = lat !== null ? ` after ${formatDuration(lat)}` : "";
        partsList.push(`unreachable${verdictNote}${latNote}`);
      }
      const control = record(entry.control);
      if (text(control.verdict) === "reachable") {
        partsList.push("other sites reachable");
      }
    }

    const li = make("li", "event-log-connectivity-item", [
      make("span", "event-log-connectivity-text", [partsList.join(" · ")]),
      ...(key ? [" ", showButton(key, showInTimeline)] : []),
    ]);
    li.dataset.kind = kind || "probe";
    li.dataset.tone = tone;
    return li;
  };

  /**
   * Format a `not_failures` counter label for human prose.
   *
   * @param {string} word
   * @param {number} n
   */
  const formatNotFailureLabel = (word, n) => {
    if (word === "expected_ref_check") {
      return n === 1 ? "expected ref check" : "expected ref checks";
    }
    return word.replace(/_/g, " ");
  };

  /**
   * @param {Record<string, unknown>} answer
   * @param {{ animateInsertions?: boolean }} [options]
   */
  const paintErrors = (answer, options = {}) => {
    const shouldAnimate = options.animateInsertions === true && hasInitialPaint;
    const continues = record(answer.log).continues === true;
    const causes = list(answer.causes).map(record);
    const connectivity = list(answer.connectivity).map(record);
    const unfinished = record(answer.unfinished);
    const reports = record(answer.page_reports);
    const quiet = Object.entries(record(answer.not_failures));
    /** @type {Node[]} */
    const bodyChildren = [];
    if (connectivity.length > 0) {
      bodyChildren.push(
        heading("Connectivity and probes", mb.formatInteger(connectivity.length)),
        make("section", "event-log-connectivity", [
          make("ul", "event-log-connectivity-list", connectivity.map(connectivityEntryElement)),
        ]),
      );
    }
    bodyChildren.push(heading("Failures by cause", mb.formatInteger(count(answer.failures))));
    if (causes.length === 0) {
      bodyChildren.push(notice("No failures in this log.", "neutral"));
    }
    for (const group of causes) {
      const box = make("section", "event-log-cause");
      const addresses = list(group.addresses).map(text);
      box.append(
        make("h4", "event-log-cause-name", [
          text(group.cause).replace(/_/g, " "),
          tally(mb.formatInteger(count(group.count))),
        ]),
      );
      const message = text(group.message);
      if (message) {
        box.append(make("p", "event-log-cause-message", [message]));
      }
      if (addresses.length > 0) {
        box.append(
          make("p", "event-log-cause-line", [`Addresses that failed: ${addresses.join(", ")}`]),
        );
      }
      box.append(
        make("p", "event-log-cause-line", [
          `${Object.entries(record(group.names))
            .map(([name, n]) => `${name} ${mb.formatInteger(count(n))}`)
            .join(" · ")}`,
        ]),
        make("p", "event-log-cause-line", [
          `First ${text(group.first).slice(11, 23)} · last ${text(group.last).slice(11, 23)} UTC`,
        ]),
      );
      const examples = list(group.examples).map(record);
      if (examples.length > 0) {
        const items = make("ul", "event-log-examples");
        for (const example of examples) {
          const above = list(example.path).map((span) => text(record(span).name));
          const caller = record(example.caller);
          const callerJob = text(caller.job);
          const callerLabel = text(caller.job_label);
          const callerRequest = text(caller.request);
          const callerQuery = text(caller.request_query);
          const requestLine = callerRequest
            ? callerQuery
              ? `${callerRequest}?${callerQuery}`
              : callerRequest
            : "";
          const context =
            above.length > 0
              ? above
              : callerJob
                ? [callerLabel ? `${callerLabel} (${callerJob})` : callerJob]
                : requestLine
                  ? [requestLine]
                  : [];
          const cli = text(example.cli);
          // A probe's name already begins with its kind; saying both is "probe probe ...".
          const kind = text(example.kind);
          const name = text(example.name);
          const called = cli || (name.startsWith(`${kind} `) ? name : `${kind} ${name}`);
          items.append(
            exampleLine(
              example,
              `${called} — ${text(example.outcome)} after ${formatDuration(figure(example.dur_ms))}` +
                (context.length > 0 ? ` (in ${context.join(" > ")})` : ""),
            ),
          );
        }
        box.append(items);
      }
      bodyChildren.push(box);
    }
    const probe = record(answer.probe);
    if (Object.keys(probe).length > 0) {
      const addressLines = list(probe.addresses).map(record);
      bodyChildren.push(
        heading("Last failed connectivity probe"),
        make("p", "event-log-cause-message", [text(probe.message)]),
        make(
          "ul",
          "event-log-examples",
          addressLines.map((line) =>
            make("li", "", [
              `${text(line.address)}: ${text(line.result)} after ${formatDuration(figure(line.ms))}`,
            ]),
          ),
        ),
      );
    }
    const stuck = /** @type {EventRow[]} */ (list(unfinished.rows));
    // A later segment of the same process may hold the end of what this one did not: the
    // work is not known to be stuck, and the heading does not say it was.
    bodyChildren.push(
      heading(
        continues ? "Not ended in this file" : "Still running when the log ended",
        mb.formatInteger(count(unfinished.total)),
      ),
    );
    /** @type {{ rowList: HTMLElement, beforeTops: Map<HTMLElement, number>, insertedRows: HTMLElement[], existingRows: HTMLElement[] } | null} */
    let stuckReconcile = null;
    if (stuck.length === 0) {
      cancelRowAnimations();
      rowNodes = new Map();
      listedRowContainer = null;
      bodyChildren.push(notice("Everything that started had ended.", "neutral"));
    } else {
      if (continues) {
        bodyChildren.push(
          notice(
            "The log continues in a later file, which may hold the end of this work.",
            "neutral",
          ),
        );
      }
      stuckReconcile = reconcileListedRows(stuck, () => 1, shouldAnimate);
      bodyChildren.push(stuckReconcile.rowList);
    }
    bodyChildren.push(heading("What the pages reported", mb.formatInteger(count(reports.count))));
    const reported = list(reports.examples).map(record);
    if (reported.length === 0) {
      bodyChildren.push(
        make("p", "event-log-cause-line", ["No page reported a request or wait failing."]),
      );
    } else {
      bodyChildren.push(
        make("p", "event-log-cause-line", [
          "What a page saw, not why: the causes above are the server's.",
        ]),
        make(
          "ul",
          "event-log-examples",
          reported.map((example) =>
            exampleLine(
              example,
              `${text(example.name)} — ${text(example.outcome).replace(/_/g, " ")} after ${formatDuration(figure(example.dur_ms))}` +
                (text(example.path) ? ` on ${text(example.path)}` : "") +
                // When it was reported and by which page, as the timeline's detail says.
                ` · ${text(example.ts).slice(11, 23)} UTC` +
                (text(example.client) ? ` · page ${text(example.client)}` : ""),
            ),
          ),
        ),
      );
    }
    if (quiet.length > 0) {
      bodyChildren.push(
        make("p", "event-log-cause-line", [
          `Not failures: ${quiet.map(([word, n]) => `${mb.formatInteger(count(n))} ${formatNotFailureLabel(word, count(n))}`).join(" · ")}.`,
        ]),
      );
    }
    reconcileChildren(parts.body, bodyChildren);
    hasInitialPaint = true;
    if (shouldAnimate && stuckReconcile && stuckReconcile.insertedRows.length > 0) {
      animateRowInsertions(
        stuckReconcile.rowList,
        stuckReconcile.beforeTops,
        stuckReconcile.insertedRows,
        stuckReconcile.existingRows,
        "down",
      );
    }
  };

  // ── Reading ───────────────────────────────────────────────────────────────────

  const startReading = async () => {
    if (view === "timeline") {
      await startTimeline();
      return;
    }
    mount.generation += 1;
    cancelRowAnimations();
    rowNodes = new Map();
    listedRowContainer = null;
    hasInitialPaint = false;
    loading();
    const generation = mount.generation;
    const extra = view === "errors" ? {} : filterParams(filters);
    try {
      const answer = await read(view === "latency" ? "slowest" : view, extra);
      if (!current() || generation !== mount.generation) {
        return;
      }
      settled();
      takeHead(record(answer.log));
      paintFilters();
      if (view === "latency") {
        paintLatency(answer);
      } else if (view === "kinds") {
        paintKinds(answer);
        hasInitialPaint = true;
      } else {
        paintErrors(answer);
      }
    } catch (error) {
      if (current() && generation === mount.generation && !mount.abort.signal.aborted) {
        showFailure(parts, error);
      }
    }
  };

  /**
   * Silently refresh the mounted live view in place without flashing a loading spinner,
   * wiping unchanged DOM nodes, collapsing expanded rows, or replacing already-rendered
   * content on a transient fetch failure.
   *
   * @param {{ animate?: boolean }} [refreshOptions]
   */
  const silentRefresh = async (refreshOptions = {}) => {
    const animate = refreshOptions.animate !== false;
    if (!current() || mount.abort.signal.aborted) {
      return;
    }
    if (!animate) {
      cancelRowAnimations();
    }
    if (head.records === undefined) {
      await startReading();
      return;
    }
    if (silentInFlight) {
      if (!animate) {
        silentInFlightAnimate = false;
        silentQueuedMode = "settled";
      } else if (silentQueuedMode === "none") {
        silentQueuedMode = "animate";
      }
      return;
    }
    silentInFlight = true;
    silentInFlightAnimate = animate;
    const generation = mount.generation;
    try {
      if (view === "timeline") {
        const defaultLimit =
          typeof ctx.liveLimit === "number" && Number.isFinite(ctx.liveLimit) && ctx.liveLimit > 0
            ? Math.floor(ctx.liveLimit)
            : 40;
        const heldRoot = timeline.levels.get("")?.rows.length ?? 0;
        const rootLimit = Math.max(1, Math.min(maxLimit, Math.max(defaultLimit, heldRoot)));
        const rootParams = {
          ...pageParams(createTimeline(order), null, filters),
          limit: String(rootLimit),
        };
        const openParents = [...timeline.open].filter((key) => {
          const level = timeline.levels.get(key);
          return level !== undefined && level.rows.length > 0;
        });
        const refreshedParents = openParents.slice(0, 6);
        const rootPromise = read("timeline", rootParams);
        const childPromises = refreshedParents.map((parentKey) => {
          const heldChild = timeline.levels.get(parentKey)?.rows.length ?? 0;
          const childLimit = Math.max(1, Math.min(maxLimit, Math.max(defaultLimit, heldChild)));
          return read("timeline", {
            ...pageParams(createTimeline(order), parentKey, filters),
            limit: String(childLimit),
          });
        });
        const [rootAnswer, childResults] = await Promise.all([
          rootPromise,
          Promise.allSettled(childPromises),
        ]);
        if (!current() || generation !== mount.generation || mount.abort.signal.aborted) {
          return;
        }
        takeHead(record(rootAnswer.log));
        maxLimit = count(rootAnswer.max_limit) || maxLimit;
        const nextTimeline = createTimeline(order);
        for (const key of timeline.open) {
          nextTimeline.open.add(key);
        }
        for (const [key, level] of timeline.levels.entries()) {
          if (key !== "") {
            nextTimeline.levels.set(key, level);
          }
        }
        beginPage(nextTimeline, null);
        takePage(nextTimeline, null, {
          rows: /** @type {EventRow[]} */ (list(rootAnswer.rows)),
          total: count(rootAnswer.total),
          offset: count(rootAnswer.offset),
          limit: count(rootAnswer.limit),
          has_more: rootAnswer.has_more === true,
        });
        refreshedParents.forEach((parentKey, index) => {
          const settledChild = childResults[index];
          if (settledChild && settledChild.status === "fulfilled") {
            const childAnswer = settledChild.value;
            nextTimeline.levels.delete(parentKey);
            beginPage(nextTimeline, parentKey);
            takePage(nextTimeline, parentKey, {
              rows: /** @type {EventRow[]} */ (list(childAnswer.rows)),
              total: count(childAnswer.total),
              offset: count(childAnswer.offset),
              limit: count(childAnswer.limit),
              has_more: childAnswer.has_more === true,
            });
          }
        });
        timeline = nextTimeline;
        paintTimeline({ animateInsertions: silentInFlightAnimate });
      } else {
        const extra = view === "errors" ? {} : filterParams(filters);
        const answer = await read(view === "latency" ? "slowest" : view, extra);
        if (!current() || generation !== mount.generation || mount.abort.signal.aborted) {
          return;
        }
        takeHead(record(answer.log));
        if (view === "latency") {
          paintLatency(answer, { animateInsertions: silentInFlightAnimate });
        } else if (view === "kinds") {
          paintKinds(answer);
        } else {
          paintErrors(answer, { animateInsertions: silentInFlightAnimate });
        }
      }
    } catch {
      // Preserve last good rows during transient offline/fetch errors on live polls.
    } finally {
      silentInFlight = false;
      silentInFlightAnimate = false;
      const queuedMode = silentQueuedMode;
      silentQueuedMode = "none";
      if (queuedMode !== "none" && current() && !mount.abort.signal.aborted) {
        void silentRefresh({ animate: queuedMode === "animate" });
      }
    }
  };

  mount.refresh = (refreshOptions) => {
    void silentRefresh(refreshOptions);
  };
  mount.cancelAnimations = cancelRowAnimations;

  const filtersChanged = () => {
    paintFilters();
    void startReading();
  };

  if (filterable && mb.filterControls) {
    mb.filterControls.bind(parts.filters, {
      onChange(key, value) {
        if (key === FILTER_ORDER && view === "timeline") {
          order = value === "newest" ? "newest" : "oldest";
          ctx.onOrderChange?.(order);
          filtersChanged();
          return;
        }
        const next = chosen(filters, key, value);
        if (next === null) {
          return;
        }
        Object.assign(filters, next);
        shared.version += 1;
        applied = shared.version;
        filtersChanged();
      },
    });
  }
  // A view that was not shown while another chose a filter reads again when it is.
  const stopWatching = filterable
    ? mb.viewState?.subscribeActive(container, (active) => {
        if (active && applied !== shared.version) {
          applied = shared.version;
          filtersChanged();
        }
      })
    : undefined;
  if (view === "timeline") {
    shared.reveal = showAsked;
  }
  mount.stop = () => {
    cancelRowAnimations();
    disposeSentinels();
    stopWatching?.();
    if (shared.reveal === showAsked) {
      shared.reveal = null;
    }
    releaseShared(sharedKey);
  };
  void startReading();
  showAsked();
}

/** @param {HTMLElement} container */
export function disposeEventLogView(container) {
  const mount = mounts.get(container);
  if (mount === undefined) {
    return;
  }
  mount.abort.abort();
  mount.stop?.();
  mounts.delete(container);
}

/**
 * Normalize a requested view name for the live minibrowser.
 *
 * @param {string | undefined} value
 * @returns {ViewName}
 */
function normalizeLiveView(value) {
  if (value === "slowest" || value === "latency") {
    return "latency";
  }
  if (value === "timeline" || value === "kinds" || value === "errors") {
    return value;
  }
  return "errors";
}

/**
 * Mount a live event-log minibrowser inside *container* (for the Cloud Status popover
 * or full-viewport log overlay), switching between `errors`, `timeline`, `latency`
 * (`slowest`), and `kinds` and filtering across provider-agnostic traffic categories
 * (`API`, `Git Sync`, `Local`).
 *
 * @param {HTMLElement} container
 * @param {LiveMinibrowserOptions | undefined} options
 * @param {MetabrowserPublicSdk} mb
 */
export function createLiveMinibrowser(container, options, mb) {
  const opts = options ?? {};
  const liveKey = `__live_event_log__:${++liveMinibrowserSerial}`;
  const compact = opts.compact === true;
  const limit =
    typeof opts.limit === "number" && Number.isFinite(opts.limit) && opts.limit > 0
      ? Math.floor(opts.limit)
      : 40;
  /** @type {ViewName} */
  let currentView = normalizeLiveView(opts.view);
  /** @type {TrafficFilterCategory[]} */
  let currentCategories = opts.categories
    ? normalizeTrafficCategories(opts.categories)
    : opts.filter === "all"
      ? ["api", "git_sync", "local"]
      : [...DEFAULT_TRAFFIC_CATEGORIES];
  /** @type {Order} */
  let currentOrder = "newest";
  let disposed = false;
  // Hold one reference to the shared state for the minibrowser's whole lifetime so
  // switching tabs, toggling category chips, refreshing, or clicking "Show in timeline"
  // never drops active filters or focus.
  acquireShared(liveKey);

  /** @returns {LiveEventLogFilter} */
  const currentFilterMode = () =>
    currentCategories.includes("local") &&
    currentCategories.includes("api") &&
    currentCategories.includes("git_sync")
      ? "all"
      : "network";

  const showFilterToggle = opts.showFilterToggle !== false;
  const bar = showFilterToggle ? make("div", "event-log-live-bar") : null;
  const host = make("div", "event-log-live-host");
  container.replaceChildren(...(bar ? [bar] : []), host);

  const syncCategoryButtons = () => {
    const controls = mb.filterControls;
    if (!bar || !controls) {
      return;
    }
    const restore = controls.keepFocus(bar);
    bar.innerHTML = controls.groupHtml({
      key: LIVE_TRAFFIC_KEY,
      select: "many",
      layout: "wrap",
      label: "Traffic categories",
      className: "event-log-traffic-chips",
      showCheck: false,
      options: TRAFFIC_CHIP_SPECS.map((spec) => ({
        value: spec.value,
        label: spec.label,
        className: spec.className,
        tip: spec.tip,
      })),
      value: currentCategories,
    });
    restore();
  };

  let unbindBar = () => {};
  if (bar && mb.filterControls) {
    unbindBar = mb.filterControls.bind(bar, {
      onChange(key, value) {
        if (key !== LIVE_TRAFFIC_KEY) {
          return;
        }
        if (value === "api" || value === "git_sync" || value === "local") {
          setCategories(toggleTrafficCategory(currentCategories, value));
        }
      },
    });
  }

  const renderCurrent = () => {
    if (disposed) {
      return;
    }
    /** @type {EventLogRenderContext} */
    const liveCtx = {
      liveEventLog: true,
      liveCategories: [...currentCategories],
      liveFilter: currentFilterMode(),
      liveLimit: limit,
      liveKey,
      liveOrder: currentOrder,
      compact,
      onOrderChange: (nextOrder) => {
        currentOrder = nextOrder;
      },
      readLiveView: opts.readLiveView,
      onShowInTimeline: () => {
        if (currentView !== "timeline") {
          currentView = "timeline";
          opts.onViewChange?.("timeline");
          renderCurrent();
        }
      },
    };
    mountEventLogView(host, liveCtx, mb, currentView);
  };

  /** @param {ReadonlyArray<TrafficFilterCategory>} nextCategories */
  const setCategories = (nextCategories) => {
    if (disposed) {
      return;
    }
    const normalized = normalizeTrafficCategories(nextCategories, currentCategories);
    if (
      normalized.length === currentCategories.length &&
      normalized.every((value, idx) => value === currentCategories[idx])
    ) {
      return;
    }
    const prevMode = currentFilterMode();
    currentCategories = normalized;
    syncCategoryButtons();
    opts.onCategoriesChange?.([...currentCategories]);
    const nextMode = currentFilterMode();
    if (nextMode !== prevMode) {
      opts.onFilterChange?.(nextMode);
    }
    renderCurrent();
  };

  /** @param {LiveEventLogFilter} nextFilter */
  const setFilter = (nextFilter) => {
    setCategories(
      nextFilter === "all" ? ["api", "git_sync", "local"] : [...DEFAULT_TRAFFIC_CATEGORIES],
    );
  };

  /** @param {ViewName | "slowest"} nextView */
  const setView = (nextView) => {
    if (disposed) {
      return;
    }
    const normalized = normalizeLiveView(nextView);
    if (normalized === currentView) {
      return;
    }
    currentView = normalized;
    opts.onViewChange?.(currentView);
    renderCurrent();
  };

  syncCategoryButtons();
  renderCurrent();

  return Object.freeze({
    /** @param {{ animate?: boolean }} [refreshOptions] */
    refresh(refreshOptions) {
      if (disposed) {
        return;
      }
      const mounted = mounts.get(host);
      if (mounted?.refresh) {
        mounted.refresh(refreshOptions);
        return;
      }
      renderCurrent();
    },
    cancelAnimations() {
      if (disposed) {
        return;
      }
      mounts.get(host)?.cancelAnimations?.();
    },
    setView,
    setCategories,
    getCategories() {
      return [...currentCategories];
    },
    setFilter,
    getView() {
      return currentView;
    },
    getFilter() {
      return currentFilterMode();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      unbindBar();
      disposeEventLogView(host);
      releaseShared(liveKey);
      container.replaceChildren();
    },
  });
}
