// The event log views' state and wording, with no DOM: what a filter asks of the server,
// how a timeline's pages nest and open, and how a time reads.
//
// The server (event_log_views.py) owns every figure: which spans nest under which, how long
// each took, how they are counted. This module keeps only what the page decides: which
// filters are chosen, which rows are open, and the pages read so far, so the whole
// interaction runs in a browserless session (tests/dom/event-log-view-session.js).

/**
 * @typedef {"api" | "git_sync" | "tool" | "local" | "link"} TrafficCategory
 * @typedef {"api" | "git_sync" | "tool" | "local"} TrafficFilterCategory
 */

/**
 * @typedef {Object} EventRowCaller Nearest enclosing job/request provenance for a span.
 * @property {string} [job]
 * @property {string} [job_label]
 * @property {string} [job_key]
 * @property {string} [request]
 * @property {string} [request_query]
 * @property {number} [queued_ms]
 */

/**
 * @typedef {Object} EventRowParams Structured parameters parsed from a CLI subprocess span.
 * @property {string} [endpoint]
 * @property {string} [method]
 * @property {string} [hostname]
 * @property {Record<string, string>} [headers]
 * @property {string} [operation]
 * @property {Record<string, string>} [variables]
 * @property {Record<string, string>} [fields]
 * @property {string} [query]
 * @property {string} [jq]
 * @property {string} [template]
 * @property {string} [input]
 * @property {string} [subcommand]
 * @property {string[]} [flags]
 * @property {string[]} [operands]
 * @property {string[]} [args]
 */

/**
 * @typedef {Object} EventRow One item of the log as the server answers it.
 * @property {"span" | "mark" | "report"} type
 * @property {string} key `<pid>:<span>` for a span, else `<pid>@<record>`.
 * @property {string} kind
 * @property {TrafficCategory} [traffic] Provider-agnostic traffic category (`api`, `git_sync`, `tool`, `local`, `link`).
 * @property {string} [provider] Optional service/tool provider (`github`, `gitlab`, `git`).
 * @property {string} [tool] Optional external CLI tool identifier (`fdu`, `rg`, `gh`, `git`).
 * @property {string} name
 * @property {string} [cli] Concise single-line CLI command for subprocess rows (`gh ...`, `git ...`).
 * @property {string} [summary] Plain domain-language semantics for the row.
 * @property {string} [command] Complete shell-quoted untruncated CLI command.
 * @property {EventRowParams} [params] Structured CLI parameters, headers, variables, and query.
 * @property {EventRowCaller} [caller] Internal job/request provenance preserved across unwrapping.
 * @property {number} start_ms Milliseconds after the log's first record.
 * @property {number | null} dur_ms How long it took, once it ended.
 * @property {number | null} elapsed_ms `dur_ms`, or an unfinished span's age at the log's end.
 * @property {string | null} outcome
 * @property {string} state `ended`, `unfinished`, `report`, or `mark`.
 * @property {string | null} client
 * @property {number} pid
 * @property {number | null} span
 * @property {string | null} parent The key of the span above, when the file holds it.
 * @property {Record<string, unknown>} attrs
 * @property {number} [children] Spans directly below that the filter shows.
 * @property {number} [below] Spans below, at any depth.
 * @property {boolean} [matched] Whether the row matches the filter or is shown for what is below.
 * @property {boolean} [orphan] It names a parent the file does not hold.
 * @property {number} [opens] The open records a span wrote while it ran late.
 * @property {string} [event] A report's record: `end`, `open`, or `mark`.
 * @property {Array<{key: string, kind: string, name: string}>} [path] The spans above it.
 */

/**
 * @typedef {Object} Filters What the three analysis views ask the server to count.
 * @property {string[]} kind
 * @property {string[]} outcome
 * @property {string[]} tool
 * @property {number | null} minMs
 */

/** @typedef {"kind" | "outcome" | "tool"} ChoiceField */

/** @returns {Filters} */
export function emptyFilters() {
  return { kind: [], outcome: [], tool: [], minMs: null };
}

/**
 * What a view shares with the other views of the same file, so that choosing a filter in
 * one is still chosen in the next, and so a row found in one is shown in the Timeline.
 *
 * @typedef {Object} Shared
 * @property {Filters} filters
 * @property {number} version Bumped by each choice, so a view shown again knows it is stale.
 * @property {string | null} focus The key of a row a view asked the Timeline to show.
 * @property {(() => void) | null} reveal The Timeline's way to show it, while it is mounted.
 */

/** @returns {Shared} */
export function createShared() {
  return { filters: emptyFilters(), version: 0, focus: null, reveal: null };
}

/**
 * The least-time choices, from the edges of the server's distribution of times (the log
 * summary's `edges_ms`), so "slow" is one thing in the log, in the distribution, and in
 * this bar: each edge, and Any.
 *
 * @param {ReadonlyArray<number>} edges
 * @returns {Array<number | null>}
 */
export function minimumChoices(edges) {
  return [null, ...edges];
}

/** @param {Filters} filters */
export function filtersActive(filters) {
  return (
    filters.kind.length > 0 ||
    filters.outcome.length > 0 ||
    (Array.isArray(filters.tool) && filters.tool.length > 0) ||
    filters.minMs !== null
  );
}

/**
 * *filters* with *value* chosen or unchosen in *field*, as a chip's click means.
 *
 * @param {Filters} filters
 * @param {ChoiceField} field
 * @param {string} value
 * @returns {Filters}
 */
export function toggleChoice(filters, field, value) {
  const chosen = Array.isArray(filters[field]) ? filters[field] : [];
  const next = chosen.includes(value) ? chosen.filter((v) => v !== value) : [...chosen, value];
  return { ...filters, [field]: next };
}

/**
 * @param {Filters} filters
 * @param {number | null} minMs
 * @returns {Filters}
 */
export function chooseMinimum(filters, minMs) {
  return { ...filters, minMs };
}

/**
 * The query string's parameters for *filters*: the names the routes take, and only those
 * the person chose.
 *
 * @param {Filters} filters
 * @returns {Record<string, string>}
 */
export function filterParams(filters) {
  /** @type {Record<string, string>} */
  const params = {};
  if (filters.kind.length > 0) {
    params.kind = filters.kind.join(",");
  }
  if (filters.outcome.length > 0) {
    params.outcome = filters.outcome.join(",");
  }
  if (Array.isArray(filters.tool) && filters.tool.length > 0) {
    params.tool = filters.tool.join(",");
  }
  if (filters.minMs !== null) {
    params.min_ms = String(filters.minMs);
  }
  return params;
}

/**
 * How long, in the unit a person reads: sub-millisecond to the tenth, a millisecond count
 * to the whole millisecond below a second, seconds to the hundredth below ten, to the tenth
 * below a minute, then minutes and seconds.
 *
 * @param {number | null | undefined} ms
 */
export function formatDuration(ms) {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) {
    return "";
  }
  if (ms < 1) {
    return `${(Math.round(ms * 10) / 10).toFixed(1)} ms`;
  }
  if (ms < 10) {
    return `${ms.toFixed(1)} ms`;
  }
  if (ms < 1000) {
    return `${Math.round(ms)} ms`;
  }
  if (ms < 10_000) {
    return `${(ms / 1000).toFixed(2)} s`;
  }
  if (ms < 60_000) {
    return `${(ms / 1000).toFixed(1)} s`;
  }
  const seconds = Math.round(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes} min ${seconds % 60} s`;
  }
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

/**
 * Where a row began, as an offset from the log's start.
 *
 * @param {number} ms
 */
export function formatOffset(ms) {
  return `+${formatDuration(Math.max(0, ms))}`;
}

/**
 * The labels of the distribution's buckets, from the edges the server cut it at.
 *
 * @param {ReadonlyArray<number>} edges
 */
export function bucketLabels(edges) {
  const labels = edges.map((edge, index) =>
    index === 0
      ? `< ${formatDuration(edge)}`
      : `${formatDuration(edges[index - 1])} – ${formatDuration(edge)}`,
  );
  const last = edges.at(-1);
  return [...labels, last === undefined ? "all" : `≥ ${formatDuration(last)}`];
}

/**
 * Where a row's bar sits on the log's time axis: its start and its length as fractions of
 * the log's extent, the length never under *floor* so that a quick span is still drawn.
 *
 * @param {{start_ms: number, elapsed_ms: number | null}} row
 * @param {number} extentMs
 * @param {number} floor
 */
export function axisBar(row, extentMs, floor) {
  const extent = extentMs > 0 ? extentMs : 1;
  // Four decimals of a fraction are a hundredth of a percent, finer than a pixel of any pane.
  const fine = (/** @type {number} */ fraction) => Math.round(fraction * 10_000) / 10_000;
  const left = Math.min(1, Math.max(0, row.start_ms / extent));
  const width = Math.min(1 - left, Math.max(floor, (row.elapsed_ms ?? 0) / extent));
  return { left: fine(left), width: fine(width) };
}

/**
 * A row's bar as a fraction of the longest in view.
 *
 * @param {number | null} elapsedMs
 * @param {number} longestMs
 */
export function lengthShare(elapsedMs, longestMs) {
  return longestMs > 0 && elapsedMs !== null ? Math.min(1, Math.max(0, elapsedMs / longestMs)) : 0;
}

// ── The timeline's pages ────────────────────────────────────────────────────────────

/**
 * @typedef {Object} Level The children of one span, or the roots, as read so far.
 * @property {EventRow[]} rows
 * @property {number} total How many the server holds at this level, under the filter.
 * @property {number | null} limit The page size the server answered with, which later pages keep.
 * @property {boolean} hasMore
 * @property {boolean} loading
 * @property {string | null} error
 */

/** @typedef {"oldest" | "newest"} Order Which end of the log the roots are listed from. */

/**
 * @typedef {Object} TimelineState
 * @property {Map<string, Level>} levels Keyed by the span above, `""` for the roots.
 * @property {Set<string>} open The keys of the rows that are open.
 * @property {Order} order The roots' order; what a span started stays in time order.
 */

/**
 * @param {Order} [order]
 * @returns {TimelineState}
 */
export function createTimeline(order = "oldest") {
  return { levels: new Map(), open: new Set(), order };
}

/** @param {string | null} parent */
export const levelKey = (parent) => parent ?? "";

/**
 * The parameters of the request that reads the next page of a level: the rows already
 * held are the offset, so a page read twice is not read twice.
 *
 * *through* is the place of a row that has to be held when the page arrives: the page is
 * as long as that takes, to the server's `maxLimit`, and no shorter than the usual page.
 *
 * @param {TimelineState} state
 * @param {string | null} parent
 * @param {Filters} filters
 * @param {{through?: number, maxLimit?: number}} [reach]
 * @returns {Record<string, string>}
 */
export function pageParams(state, parent, filters, reach = {}) {
  const level = state.levels.get(levelKey(parent));
  const held = level?.rows.length ?? 0;
  const usual = held > 0 && level?.limit != null ? level.limit : null;
  const wanted =
    reach.through === undefined ? null : Math.max(usual ?? 0, reach.through + 1 - held);
  // Never past what the server takes: a longer reach is made in more than one page.
  const limit = wanted === null ? usual : Math.min(wanted, reach.maxLimit ?? wanted);
  return {
    ...filterParams(filters),
    ...(parent === null ? {} : { parent }),
    ...(parent === null && state.order === "newest" ? { order: "newest" } : {}),
    ...(held > 0 ? { offset: String(held) } : {}),
    // A later page is as long as the first the server sent, so the pages tile.
    ...(held > 0 && limit !== null ? { limit: String(limit) } : {}),
  };
}

/**
 * Whether the level holds the row at *index*.
 *
 * @param {TimelineState} state
 * @param {string | null} parent
 * @param {number} index
 */
export function holds(state, parent, index) {
  return (state.levels.get(levelKey(parent))?.rows.length ?? 0) > index;
}

/**
 * Whether the level still has pages to read and is not reading one.
 *
 * @param {TimelineState} state
 * @param {string | null} parent
 */
export function wantsPage(state, parent) {
  const level = state.levels.get(levelKey(parent));
  return level === undefined || (level.hasMore && !level.loading && level.error === null);
}

/**
 * @param {TimelineState} state
 * @param {string | null} parent
 */
export function beginPage(state, parent) {
  const key = levelKey(parent);
  const level = state.levels.get(key) ?? {
    rows: [],
    total: 0,
    limit: null,
    hasMore: false,
    loading: false,
    error: null,
  };
  level.loading = true;
  level.error = null;
  state.levels.set(key, level);
}

/**
 * Take a page the server answered: its rows follow those held.
 *
 * @param {TimelineState} state
 * @param {string | null} parent
 * @param {{rows: EventRow[], total: number, offset: number, limit: number, has_more: boolean}} answer
 */
export function takePage(state, parent, answer) {
  const key = levelKey(parent);
  const level = state.levels.get(key);
  if (level === undefined) {
    return;
  }
  // The server's offset is what this page follows; rows already held past it are the
  // answer to an earlier read of the same page.
  level.rows = [...level.rows.slice(0, answer.offset), ...answer.rows];
  level.total = answer.total;
  level.limit = level.limit ?? answer.limit;
  level.hasMore = answer.has_more;
  level.loading = false;
}

/**
 * @param {TimelineState} state
 * @param {string | null} parent
 * @param {string} message
 */
export function failPage(state, parent, message) {
  const level = state.levels.get(levelKey(parent));
  if (level !== undefined) {
    level.loading = false;
    level.error = message;
  }
}

/**
 * Open a row if it is closed, close it if open.
 *
 * @param {TimelineState} state
 * @param {string} key
 * @returns {boolean} Whether the row is now open.
 */
export function toggleRow(state, key) {
  if (state.open.delete(key)) {
    return false;
  }
  state.open.add(key);
  return true;
}

/**
 * @typedef {{kind: "row", depth: number, row: EventRow, open: boolean} | {kind: "more", depth: number, parent: string | null, remaining: number, loading: boolean} | {kind: "error", depth: number, parent: string | null, message: string}} TimelineLine
 */

/** The deepest nesting drawn: a file that nests spans deeper is cut here. */
export const MAX_DEPTH = 32;

/**
 * What the timeline shows now, top to bottom: the roots, and under each open row the
 * children read so far, each level ending in the offer of its next page.
 *
 * @param {TimelineState} state
 * @returns {TimelineLine[]}
 */
export function flatten(state) {
  /** @type {TimelineLine[]} */
  const lines = [];
  /**
   * @param {string | null} parent
   * @param {number} depth
   */
  const walk = (parent, depth) => {
    const level = state.levels.get(levelKey(parent));
    if (level === undefined || depth > MAX_DEPTH) {
      return;
    }
    for (const row of level.rows) {
      const open = state.open.has(row.key);
      lines.push({ kind: "row", depth, row, open });
      if (open) {
        walk(row.key, depth + 1);
      }
    }
    if (level.error !== null) {
      lines.push({ kind: "error", depth, parent, message: level.error });
    } else if (level.hasMore || level.loading) {
      lines.push({
        kind: "more",
        depth,
        parent,
        remaining: Math.max(0, level.total - level.rows.length),
        loading: level.loading,
      });
    }
  };
  walk(null, 0);
  return lines;
}

/**
 * Whether *row* is still actively running: an unfinished span or an open browser report.
 *
 * @param {EventRow} row
 * @returns {boolean}
 */
export function isRowRunning(row) {
  return row.state === "unfinished" || (row.type === "report" && row.event === "open");
}

/**
 * The paint of an outcome: the word a row's mark is named by.
 *
 * @param {EventRow} row
 * @returns {"ok" | "failed" | "quiet" | "unfinished" | "none"}
 */
export function outcomeTone(row) {
  if (isRowRunning(row)) {
    return "unfinished";
  }
  switch (row.outcome) {
    case "ok":
      return "ok";
    case "failed":
    case "timeout":
    case "never_completed":
      return "failed";
    case "cancelled":
    case "abandoned":
      return "quiet";
    default:
      return "none";
  }
}

/**
 * The words that say how a row ended, in a row's own terms.
 *
 * @param {EventRow} row
 */
export function outcomeLabel(row) {
  if (row.state === "unfinished") {
    return "unfinished";
  }
  if (row.type === "report" && row.event === "open") {
    return "still waiting";
  }
  return row.outcome === null ? "" : row.outcome.replace(/_/g, " ");
}

/** @type {ReadonlyArray<TrafficFilterCategory>} */
export const TRAFFIC_FILTER_CATEGORIES = Object.freeze(["api", "git_sync", "tool", "local"]);

/** @type {ReadonlyArray<TrafficFilterCategory>} */
export const DEFAULT_TRAFFIC_CATEGORIES = Object.freeze(["api", "git_sync", "tool"]);

/**
 * Normalize a list of traffic filter categories into canonical order, never empty.
 *
 * @param {ReadonlyArray<string> | null | undefined} categories
 * @param {ReadonlyArray<TrafficFilterCategory>} [fallback]
 * @returns {TrafficFilterCategory[]}
 */
export function normalizeTrafficCategories(categories, fallback = DEFAULT_TRAFFIC_CATEGORIES) {
  if (!Array.isArray(categories)) {
    return [...fallback];
  }
  const set = new Set(categories);
  const ordered = TRAFFIC_FILTER_CATEGORIES.filter((cat) => set.has(cat));
  return ordered.length > 0 ? ordered : [...fallback];
}

/**
 * Toggle one category chip in the compact multi-select bar. Never allows 0 active
 * categories: clicking the sole remaining active chip keeps it selected.
 *
 * @param {ReadonlyArray<TrafficFilterCategory>} current
 * @param {TrafficFilterCategory} category
 * @returns {TrafficFilterCategory[]}
 */
export function toggleTrafficCategory(current, category) {
  const normalized = normalizeTrafficCategories(current);
  if (normalized.includes(category)) {
    if (normalized.length <= 1) {
      return normalized;
    }
    return normalized.filter((item) => item !== category);
  }
  return normalizeTrafficCategories([...normalized, category]);
}

/**
 * Map active traffic category chips to `/api/event-log/view/*` query parameters:
 * - `["api", "git_sync"]` -> `{ filter: "network" }` (remote API + Git Sync + Link + failures/unfinished)
 * - `["api", "git_sync", "tool", "local"]` -> `{ filter: "all" }`
 * - any other subset (including the default `["api", "git_sync", "tool"]` or `["tool"]`) -> `{ traffic: "<csv>" }`
 *
 * @param {ReadonlyArray<TrafficFilterCategory>} categories
 * @returns {Record<string, string>}
 */
export function trafficQueryParams(categories) {
  const normalized = normalizeTrafficCategories(categories);
  if (normalized.length === TRAFFIC_FILTER_CATEGORIES.length) {
    return { filter: "all" };
  }
  if (normalized.length === 2 && normalized[0] === "api" && normalized[1] === "git_sync") {
    return { filter: "network" };
  }
  return { traffic: normalized.join(",") };
}

/**
 * The external CLI tool identifier tagged on *row* (e.g. `"fdu"`, `"rg"`, `"gh"`, `"git"`),
 * or `""` when the row is not tagged with a tool.
 *
 * @param {EventRow} row
 * @returns {string}
 */
export function rowTool(row) {
  if (typeof row.tool === "string" && row.tool.trim()) {
    return row.tool.trim();
  }
  const attrs = row.attrs && typeof row.attrs === "object" ? row.attrs : null;
  if (attrs && typeof attrs.tool === "string" && attrs.tool.trim()) {
    return attrs.tool.trim();
  }
  return "";
}

/**
 * Derive a row's provider-agnostic traffic category from its server-emitted `traffic` field,
 * with a lightweight fallback for synthetic test rows that omit `traffic`.
 *
 * @param {EventRow} row
 * @returns {TrafficCategory}
 */
export function classifyRowTraffic(row) {
  if (
    row.traffic === "api" ||
    row.traffic === "git_sync" ||
    row.traffic === "tool" ||
    row.traffic === "local" ||
    row.traffic === "link"
  ) {
    return row.traffic;
  }
  if (row.kind === "probe" || row.kind === "connectivity") {
    return "link";
  }
  const attrs = row.attrs && typeof row.attrs === "object" ? row.attrs : {};
  const explicit = attrs.traffic;
  if (
    explicit === "api" ||
    explicit === "git_sync" ||
    explicit === "tool" ||
    explicit === "local" ||
    explicit === "link"
  ) {
    return explicit;
  }
  if (typeof attrs.service === "string" && attrs.service) {
    return "api";
  }
  const taggedTool = rowTool(row);
  if (row.kind === "subprocess") {
    if (
      row.name === "git fetch" ||
      row.name === "git ls-remote" ||
      row.name === "git clone" ||
      row.name === "git pull" ||
      row.name === "git push"
    ) {
      return "git_sync";
    }
    if (
      row.name === "gh" ||
      row.name.startsWith("gh ") ||
      row.name === "glab" ||
      row.name.startsWith("glab ")
    ) {
      return "api";
    }
    if (taggedTool) {
      return "tool";
    }
  }
  if (row.kind === "job") {
    if (
      row.name === "git.fetch_into_store" ||
      row.name.endsWith("._refresh_job") ||
      row.name.endsWith("._acquire_job") ||
      row.name.endsWith("._follow") ||
      (row.name.startsWith("git.") && Object.hasOwn(attrs, "network"))
    ) {
      return "git_sync";
    }
    if (
      attrs.network === true ||
      (Object.hasOwn(attrs, "network") && !row.name.endsWith(".observe")) ||
      (typeof attrs.host === "string" && attrs.host)
    ) {
      return "api";
    }
  }
  if (taggedTool) {
    return "tool";
  }
  return "local";
}

/**
 * Semantic category badge text for compact popover rows (never raw `subprocess`).
 *
 * @param {TrafficCategory} traffic
 * @returns {string}
 */
export function trafficLabel(traffic) {
  switch (traffic) {
    case "api":
      return "api";
    case "git_sync":
      return "git sync";
    case "tool":
      return "tool";
    case "link":
      return "link";
    default:
      return "local";
  }
}

/**
 * Human-readable Status filter chip labels for the full-page Event Log filter bar.
 *
 * @param {string} outcome
 * @returns {string}
 */
export function statusFilterLabel(outcome) {
  switch (outcome) {
    case "ok":
      return "Succeeded";
    case "failed":
      return "Failed";
    case "timeout":
      return "Timed out";
    case "cancelled":
      return "Cancelled";
    case "abandoned":
      return "Abandoned";
    case "never_completed":
      return "Never completed";
    case "in_progress":
      return "In progress";
    default:
      return outcome.replace(/_/g, " ");
  }
}

/**
 * Compact popover outcome label: omits noisy `"ok"` on healthy rows and surfaces only
 * actionable non-ok states (`failed`, `timeout`, `cancelled`, `abandoned`, `running`).
 *
 * @param {EventRow} row
 * @returns {string}
 */
export function compactOutcomeLabel(row) {
  if (isRowRunning(row)) {
    return "running";
  }
  if (row.outcome === null || row.outcome === "ok") {
    return "";
  }
  return row.outcome.replace(/_/g, " ");
}

/**
 * Primary row headline: real CLI command (`gh ...` / `git ...`) for subprocess rows,
 * plain domain semantics for unwrapped jobs in compact mode, else the raw span name.
 *
 * @param {EventRow} row
 * @param {boolean} [compact]
 * @returns {{ text: string, prose: boolean }}
 */
export function rowHeadline(row, compact = false) {
  if (typeof row.cli === "string" && row.cli) {
    return { text: row.cli, prose: false };
  }
  if (compact && row.kind === "job" && typeof row.summary === "string" && row.summary) {
    return { text: row.summary, prose: true };
  }
  return { text: row.name, prose: false };
}

/**
 * Secondary human-readable semantic line shown beside the badge in compact/narrow rows.
 *
 * @param {EventRow} row
 * @param {boolean} [compact]
 * @returns {string}
 */
export function rowSubtitle(row, compact = false) {
  if (compact && row.kind === "job" && typeof row.summary === "string" && row.summary) {
    return "";
  }
  const base = typeof row.summary === "string" ? row.summary : "";
  const status = row.attrs && typeof row.attrs === "object" ? row.attrs.http_status : null;
  if (typeof status === "number" && Number.isFinite(status)) {
    const cue = status === 304 ? "304 unchanged" : status >= 400 ? `status ${status}` : "";
    if (cue) {
      return base ? `${base} · ${cue}` : cue;
    }
  }
  return base;
}

const SHELL_SAFE_TOKEN = /^[A-Za-z0-9_@%+=:,./-]+$/;

/**
 * POSIX shell-quote *token* identically to Python's `shlex.quote`.
 *
 * @param {string} token
 * @returns {string}
 */
function shellQuote(token) {
  if (!token) {
    return "''";
  }
  if (SHELL_SAFE_TOKEN.test(token)) {
    return token;
  }
  return `'${token.replace(/'/g, "'\"'\"'")}'`;
}

/**
 * Reconstruct the complete, shell-quoted, untruncated CLI invocation for a subprocess
 * row from its single-source `attrs.args` (falling back to `row.command` if present).
 *
 * @param {EventRow} row
 * @returns {string}
 */
export function rowCommand(row) {
  if (typeof row.command === "string" && row.command) {
    return row.command;
  }
  if (row.kind !== "subprocess") {
    return "";
  }
  const rawArgs = row.attrs && typeof row.attrs === "object" ? row.attrs.args : null;
  if (!Array.isArray(rawArgs) || rawArgs.length === 0) {
    return "";
  }
  const args = rawArgs.filter((item) => typeof item === "string" && item !== "…");
  if (args.length === 0) {
    return "";
  }
  const program = typeof row.name === "string" ? row.name.split(" ")[0] || "" : "";
  if (!program) {
    return "";
  }
  const normalized = args[0] === program ? args.slice(1) : args;
  return [program, ...normalized].map(shellQuote).join(" ");
}

const FIELD_FLAGS = new Set(["-f", "-F", "--field", "--raw-field"]);
const GH_API_NON_FIELD_VALUED_FLAGS = new Set([
  "-H",
  "--header",
  "--hostname",
  "-X",
  "--method",
  "-q",
  "--jq",
  "-t",
  "--template",
  "--input",
  "--cache",
  "-p",
  "--preview",
]);

/**
 * Extract the complete, untruncated GraphQL `query=` document from a `gh api graphql`
 * row's single-source `attrs.args` (falling back to `row.params.query` if present).
 *
 * @param {EventRow} row
 * @returns {string}
 */
export function rowGraphqlQuery(row) {
  if (typeof row.params?.query === "string" && row.params.query) {
    return row.params.query;
  }
  if (row.kind !== "subprocess") {
    return "";
  }
  const program = typeof row.name === "string" ? row.name.split(" ")[0] || "" : "";
  if (program !== "gh") {
    return "";
  }
  const rawArgs = row.attrs && typeof row.attrs === "object" ? row.attrs.args : null;
  if (!Array.isArray(rawArgs) || rawArgs.length === 0) {
    return "";
  }
  const args = rawArgs[0] === "gh" ? rawArgs.slice(1) : rawArgs;
  if (args[0] !== "api") {
    return "";
  }
  let endpoint = typeof row.params?.endpoint === "string" ? row.params.endpoint : "";
  let queryDoc = "";
  for (let i = 1; i < args.length; i += 1) {
    const arg = args[i];
    if (typeof arg !== "string" || arg === "…") {
      continue;
    }
    if (GH_API_NON_FIELD_VALUED_FLAGS.has(arg)) {
      i += 1;
      continue;
    }
    let fieldVal = null;
    if (FIELD_FLAGS.has(arg)) {
      const next = args[i + 1];
      if (typeof next === "string") {
        fieldVal = next;
        i += 1;
      }
    } else if (arg.startsWith("--field=")) {
      fieldVal = arg.slice(8);
    } else if (arg.startsWith("--raw-field=")) {
      fieldVal = arg.slice(12);
    } else if (arg.startsWith("-f=") || arg.startsWith("-F=")) {
      fieldVal = arg.slice(3);
    } else if (
      (arg.startsWith("-f") || arg.startsWith("-F")) &&
      arg.length > 2 &&
      arg.slice(2).includes("=")
    ) {
      fieldVal = arg.slice(2);
    } else if (!arg.startsWith("-") && !endpoint) {
      endpoint = arg;
    }
    if (fieldVal?.startsWith("query=")) {
      const doc = fieldVal.slice(6);
      if (doc && doc !== "…") {
        queryDoc = doc;
      }
    }
  }
  return endpoint === "graphql" ? queryDoc : "";
}
