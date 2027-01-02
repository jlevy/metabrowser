// The Issues sidebar tab panel (`mountIssuesPanel`) and shared Issues list controller
// (`createIssuesController`).
//
// Reads strictly offline from `GET /api/plugin/github/issues` and requests updates through
// `POST /api/plugin/github/issues-refresh`. Publishes canonical `issue` object summaries into
// `mb.objects`, shares live state with `/issues` (`issues-page.js`), defers hidden startup
// refresh until `metabrowser:overview-primary-settled`, and calls `issuesNav.onIssuesDisabled()`
// immediately if GitHub reports `has_issues_enabled === false`.

import { nextAskAt } from "./automatic-asks.js";
import {
  refreshRefusedText,
  savedDataCopy,
  shouldPauseRefreshWatch,
  unavailableText,
} from "./copy.js";
import { normalizeCommentCount, renderCommentTally } from "./entity-presentation.js";
import {
  defaultListQuery,
  describeListEmptyState,
  formatListQueryParams,
  hasActiveListFilters,
  mountListNavStateChooser,
  renderListNavTotalLine,
} from "./github-list-chrome.js";
import { issueKeep, prefetchIssueBundle } from "./issue-page.js";
import {
  displayIssueState,
  issueStateIcon,
  listedIssueAnywhere,
  noteListedIssues,
} from "./issue-state.js";
import { browserRequests, nextReadMs } from "./operational-requests.js";
import { avatarUrl, isPlainClick } from "./pull-page.js";
import {
  describeOperationalStatus,
  OPTIONAL_GH_SETUP_OUTCOMES,
  pullsRequest,
  refreshFailure,
  repositoryName,
} from "./pulls-panel.js";

export const ISSUES_API_ROUTE = "/api/plugin/github/issues";
export const ISSUES_REFRESH_ROUTE = "/api/plugin/github/issues-refresh";
const CACHE_CLEAR_ROUTE = "/api/plugin/github/cache-clear";
export const ISSUES_PREFETCH_ROUTE = "/api/plugin/github/issues-prefetch";
export const ISSUE_PREFETCH_TOP_ROWS = 5;
export const MAX_ISSUE_PREFETCH_NUMBERS = 16;
const WINDOW_ROWS = 100;
const MAX_POLL_WINDOW_ROWS = 1000;
const POLL_INTERVAL_MS = 1_500;
// The longest delay a browser's timer takes. One past it fires at once.
const MAX_TIMER_DELAY_MS = 2 ** 31 - 1;
const PREFETCH_DEBOUNCE_MS = 150;
const ISSUE_HOVER_PREFETCH_MS = 60;
const HIDDEN_START_FALLBACK_MS = 800;
const AGE_RETELL_MS = 60_000;

/**
 * @param {unknown} sdk
 * @returns {{
 *   registerWarmup?: (
 *     tier: "T1" | "T2" | "T3",
 *     id: string,
 *     fn: (ctx: {signal: AbortSignal, generation: number}) => void | Promise<unknown>,
 *     options?: {priority?: number, scope?: string, signal?: AbortSignal, timeoutMs?: number},
 *   ) => () => void,
 *   pauseForNavigation?: (reason?: string) => number,
 *   resumeWhenIdle?: () => void,
 *   generation?: () => number,
 *   cancelScope?: (scope: string) => void,
 *   isPaused?: () => boolean,
 * } | null}
 */
function warmupOf(sdk) {
  const api = /** @type {any} */ (sdk)?.warmup;
  return api && typeof api === "object" ? api : null;
}

/**
 * @param {ReturnType<typeof warmupOf>} warmup
 * @param {number | undefined} pauseGen
 */
function resumeWarmupIfCurrent(warmup, pauseGen) {
  if (
    typeof warmup?.resumeWhenIdle === "function" &&
    (pauseGen === undefined ||
      typeof warmup?.generation !== "function" ||
      warmup.generation() === pauseGen)
  ) {
    warmup.resumeWhenIdle();
  }
}

/**
 * Whether Overview's primary projections (`git-pulse` + `updates`) have already settled so
 * hidden Issues startup need not wait for `metabrowser:overview-primary-settled`.
 *
 * @param {MetabrowserObjectsApi | null | undefined} store
 */
export function isOverviewPrimarySettled(store) {
  if (!store || typeof store.peekProjection !== "function") {
    return false;
  }
  const pulseSnap = store.peekProjection({
    name: "git-pulse",
    params: { window: "all", scope: "default", include_churn: "0", sync: "0" },
  });
  if (!pulseSnap || typeof pulseSnap !== "object") {
    return false;
  }
  const pulseRec = /** @type {Record<string, unknown>} */ (pulseSnap);
  if (pulseRec.is_repo === false) {
    return true;
  }
  const progress =
    pulseRec.progress && typeof pulseRec.progress === "object"
      ? /** @type {Record<string, unknown>} */ (pulseRec.progress)
      : null;
  if (progress?.state !== "ready") {
    return false;
  }
  const updatesSnap = store.peekProjection({
    name: "updates",
    params: { window: "30d", scope: "default" },
  });
  return Boolean(updatesSnap && typeof updatesSnap === "object");
}

/**
 * Only defer hidden Issues startup on the Overview route (`/view/` or `/view`) when Overview's
 * primary projections have not yet settled; non-Overview routes start immediately under T1.
 *
 * @param {string} pathname
 * @param {boolean} panelShown
 * @param {number | null} currentIssueNumber
 * @param {MetabrowserObjectsApi | null | undefined} store
 */
export function shouldDeferHiddenIssuesStart(pathname, panelShown, currentIssueNumber, store) {
  if (panelShown || currentIssueNumber !== null) {
    return false;
  }
  const isOverviewRoute = pathname === "/view/" || pathname === "/view";
  return isOverviewRoute && !isOverviewPrimarySettled(store);
}
const ISSUE_FILTER_GROUP = "issues-filter";
/** @type {readonly Record<string, any>[]} */
const NO_ROWS = Object.freeze([]);

/**
 * @typedef {{
 *   controller: ReturnType<typeof createIssuesController>,
 *   ensureStarted: () => void,
 * }} ActiveIssuesSession
 */

/** @type {ActiveIssuesSession | null} */
let activeIssuesPanel = null;
/** @type {Set<(session: ActiveIssuesSession | null) => void>} */
const panelSubscribers = new Set();

export function getActiveIssuesPanel() {
  return activeIssuesPanel;
}

/** @param {(session: ActiveIssuesSession | null) => void} listener */
export function subscribeActiveIssuesPanel(listener) {
  panelSubscribers.add(listener);
  return () => {
    panelSubscribers.delete(listener);
  };
}

/** @param {ActiveIssuesSession | null} next */
function setActiveIssuesPanel(next) {
  activeIssuesPanel = next;
  for (const listener of [...panelSubscribers]) {
    try {
      listener(next);
    } catch (error) {
      console.error("issues panel subscriber error", error);
    }
  }
}

/**
 * How an Issues view sends its controller's requests: each under the plugin's metadata
 * allowance, whose deadline ends the request itself, so one the server never answers gives
 * its connection back. *owner* is the view's signal, for a request that brings none.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {AbortSignal} owner
 * @returns {Parameters<typeof createIssuesController>[0]["request"]}
 */
export function issuesRequest(mb, owner) {
  return (method, route, options) =>
    browserRequests.readMetadata(
      (signal) => pullsRequest(mb.perf, method, route, { ...options, signal }),
      options?.signal ?? owner,
    );
}

/**
 * Project an Issues list model into a Cloud Status subsystem snapshot for
 * `mb.objects.registerHealthProvider("github-issues", ...)`. Pure.
 *
 * @param {ReturnType<ReturnType<typeof createIssuesController>["model"]> | null} model
 * @param {{ checkout?: boolean }} [options]
 */
export function describeIssuesHealth(model, options = {}) {
  if (model === null) {
    return Object.freeze({
      id: "github-issues",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: null,
      refreshing: false,
      reset_at: null,
      dependsOnRemote: true,
    });
  }
  if (model.reason === "not_github" || !model.hasIssuesEnabled) {
    return Object.freeze({
      id: "github-issues",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: null,
      refreshing: false,
      reset_at: null,
      dependsOnRemote: false,
    });
  }
  const conn = model.connection;
  const lastOkAt = model.refreshTiming?.finished_at ?? null;
  const refreshing = model.refreshing || conn?.refreshing === true || conn?.retrying === true;
  if (conn === null) {
    return Object.freeze({
      id: "github-issues",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: lastOkAt,
      refreshing,
      reset_at: null,
      dependsOnRemote: true,
    });
  }
  const checkout = options.checkout ?? model.checkout === true;
  const outcome = conn.outcome ?? null;
  if (checkout && outcome !== null && OPTIONAL_GH_SETUP_OUTCOMES.has(outcome)) {
    return Object.freeze({
      id: "github-issues",
      level: /** @type {"online" | "degraded" | "offline"} */ ("online"),
      summary: "",
      last_ok_at: lastOkAt,
      refreshing,
      reset_at: null,
      dependsOnRemote: false,
    });
  }
  const level =
    outcome === "offline" || outcome === "network_error" || outcome === "timeout"
      ? "offline"
      : "degraded";
  return Object.freeze({
    id: "github-issues",
    level: /** @type {"online" | "degraded" | "offline"} */ (level),
    summary: conn.summary ?? conn.text,
    last_ok_at: lastOkAt,
    refreshing,
    reset_at: null,
    dependsOnRemote: true,
  });
}

/**
 * Stateful, DOM-free Issues list controller shared by `issues-panel.js` and `issues-page.js`.
 *
 * @param {{
 *   objects?: MetabrowserObjectsApi | null,
 *   savedData?: Pick<MetabrowserSavedGitHubData, "reset" | "subscribe"> | null,
 *   request: (method: "GET" | "POST", route: string, options?: {etag?: string | null, body?: unknown, signal?: AbortSignal}) => Promise<{status: number, etag: string | null, body: any}>,
 *   schedule: (fn: () => void, delayMs: number) => unknown,
 *   cancel: (handle: unknown) => void,
 *   now: () => number,
 *   isVisible: () => boolean,
 *   isOnline?: () => boolean,
 *   formatInteger?: (value: number) => string,
 *   onFilterChanged?: (state: import("./github-list-chrome.js").ListStateFilter) => void,
 *   onFilterSelected?: (state: import("./github-list-chrome.js").ListStateFilter) => void,
 *   onIssuesDisabled?: () => void,
 * }} deps
 * @param {{query?: Partial<import("./github-list-chrome.js").ListQueryState>, checkout?: boolean}} [initial]
 */
export function createIssuesController(deps, initial = {}) {
  const checkout = initial.checkout === true;
  const baseQuery = defaultListQuery("issue");
  /** @type {import("./github-list-chrome.js").ListQueryState} */
  let query = {
    ...baseQuery,
    ...(initial.query ?? {}),
    labels: [...(initial.query?.labels ?? [])],
  };

  /** @type {Record<string, any>[]} */
  let rows = [];
  /** @type {readonly Record<string, any>[]} */
  let rowsSnapshot = Object.freeze([]);
  /** @type {Map<number, Record<string, any>>} */
  const objectsByNumber = new Map();
  /** @type {import("./github-list-chrome.js").ListFacets} */
  let facets = {};
  /** @type {Record<string, number> | null} */
  let filterTotals = null;
  /** @type {string | null} */
  let source = null;
  /** @type {string | null} */
  let etag = null;
  /** @type {string | null} */
  let nextAfter = null;
  // What the last answer said of the list; `pending` before any.
  /** @type {"absent" | "pending" | "current" | "stale"} */
  let listState = "pending";
  /** @type {string | null} */
  let reason = null;
  let hasIssuesEnabled = true;
  let refreshing = false;
  let backfillCapped = false;
  let complete = false;
  // How many issues the query matches in a saved list. Null until the server has a list:
  // its `matched` beside no list is a zero nobody counted.
  /** @type {number | null} */
  let matched = null;
  let catalogFetched = 0;
  // How many issues of the list's state are saved, of the `total` GitHub counts.
  let fetched = 0;
  /** @type {number | null} */
  let total = null;
  /** @type {number | null} */
  let repositoryTotal = null;
  /** @type {Record<string, any> | null} */
  let lastRefresh = null;
  /** @type {string | null} */
  let resetError = null;
  // The list's last request to the server, when it brought no answer to use: an ask that
  // could not start, or a read that was refused, answered with an error, or never answered
  // (`read`). The words are the Pulls tab's for the same failures. The next request
  // answered clears it.
  /** @type {{text: string, read: boolean} | null} */
  let error = null;
  // The last read that brought no answer, by the query it was for as the server is sent it,
  // until a read is answered or the saved data is cleared. `more` tells a read of the window
  // after the rows held from one of the list as it stands. It is kept apart from `error`,
  // which an ask's answer clears, so that nothing else answered meanwhile brings the rows
  // of another query back under one whose read failed (`holdsAnother`).
  /** @type {{query: string, more: boolean} | null} */
  let unread = null;
  // The query the answer held was read for, as the server was sent it; null before any.
  /** @type {string | null} */
  let heldQuery = null;
  // Whether the list is owed a refresh, which it asks for by itself: from its opening, and
  // from an ask of its reader's, until an answer calls it current and names no failure. A
  // list that goes stale after that is the reader's to refresh.
  let refreshOwed = false;
  // When this list last asked, for itself or its reader, by `deps.now()`.
  /** @type {number | null} */
  let askedAt = null;
  // Set when connectivity recovers after a `network_error`, so the next automatic ask wakes
  // the server immediately via `reconnect: true` instead of waiting out the freshness window.
  let reconnectOnWake = false;
  // The server's window (`fresh_for_s`): no automatic ask starts another attempt within one
  // of an attempt that failed. Until an answer has named it, none is made again.
  let freshForS = Number.POSITIVE_INFINITY;
  // Requests of the list's own that its views say are on their way: each ask, and the read
  // a reader's Retry sent.
  let asking = 0;
  /** @type {MetabrowserRefreshTooltipTiming | null} */
  let refreshTiming = null;
  /** @type {string | null} */
  let generation = null;
  let started = false;
  let shown = false;
  let disposed = false;
  let surfaces = 0;
  // The read of the list on its way, or null: of the window from the top, or of the one
  // after the rows held (`more`). There is one at a time, each in place of the one before,
  // so an answer is never put over a later one's.
  /** @type {{abort: AbortController, more: boolean, answeredAsks: number} | null} */
  let activeRead = null;
  // Reads in a row that brought no answer, which is how far the next is put off.
  let unansweredReads = 0;
  let askGeneration = 0;
  // The asks answered so far. A read sent before one of them, and answered after, knows
  // nothing of what it started or found.
  let answeredAsks = 0;
  /** @type {unknown} */
  let pollTimer = null;
  /** @type {unknown} */
  let prefetchTimer = null;
  /** @type {string | null} */
  let lastPrefetchKey = null;
  /** @type {string | null} */
  let prefetchedGeneration = null;
  /** @type {Set<() => void>} */
  const listeners = new Set();

  const isOnline = () => (deps.isOnline ? deps.isOnline() : true);

  function clearPrefetch() {
    if (prefetchTimer !== null) {
      deps.cancel(prefetchTimer);
      prefetchTimer = null;
    }
  }

  /**
   * Queue visible-first speculative prefetch (`POST /api/plugin/github/issues-prefetch`)
   * bounded to `MAX_ISSUE_PREFETCH_NUMBERS` distinct issue numbers and deduplicated per scan.
   *
   * @param {ReadonlyArray<number>} numbers
   * @param {{changed?: boolean, immediate?: boolean}} [opts]
   */
  function prefetchVisible(numbers, opts = {}) {
    if (
      disposed ||
      !hasIssuesEnabled ||
      reason === "not_github" ||
      !isOnline() ||
      (!shown && surfaces === 0)
    ) {
      return;
    }
    /** @type {number[]} */
    const records = [];
    /** @type {Set<number>} */
    const seen = new Set();
    for (const num of numbers) {
      if (
        typeof num === "number" &&
        Number.isSafeInteger(num) &&
        num >= 1 &&
        !seen.has(num) &&
        records.length < MAX_ISSUE_PREFETCH_NUMBERS
      ) {
        seen.add(num);
        records.push(num);
      }
    }
    const generationChanged = generation !== null && generation !== prefetchedGeneration;
    const changed = opts.changed === true || generationChanged;
    if (records.length === 0 && !changed) {
      return;
    }
    const key = JSON.stringify([source, generation, records]);
    if (key === lastPrefetchKey && !changed) {
      return;
    }
    const dispatch = () => {
      prefetchTimer = null;
      if (
        disposed ||
        !hasIssuesEnabled ||
        reason === "not_github" ||
        !isOnline() ||
        (!shown && surfaces === 0)
      ) {
        return;
      }
      if (key === lastPrefetchKey && !changed) {
        return;
      }
      lastPrefetchKey = key;
      if (generation !== null) {
        prefetchedGeneration = generation;
      }
      void deps
        .request("POST", ISSUES_PREFETCH_ROUTE, {
          body: { records, changed },
        })
        .catch(() => {
          // Speculative prefetch failures never disrupt visible list UX.
        });
    };
    clearPrefetch();
    if (opts.immediate) {
      dispatch();
    } else {
      prefetchTimer = deps.schedule(dispatch, PREFETCH_DEBOUNCE_MS);
    }
  }

  function notify() {
    for (const listener of [...listeners]) {
      try {
        listener();
      } catch (error) {
        console.error("issues controller subscriber error", error);
      }
    }
  }

  function clearPoll() {
    if (pollTimer !== null) {
      deps.cancel(pollTimer);
      pollTimer = null;
    }
  }

  /** Whether the list has something to read again for: a job's end, or an answer at all. */
  function awaitsRead() {
    return hasIssuesEnabled && (refreshing || unansweredReads > 0);
  }

  /**
   * When the list asks by itself for the refresh it is owed, in ms: at once for a list it
   * has never asked for that is not current, and otherwise a window after the last ask or
   * failure (`nextAskAt`). Infinity while it is owed none or a job runs, and once it has
   * asked about a failure that asking again does not mend.
   */
  function nextAsk() {
    if (
      !refreshOwed ||
      refreshing ||
      !hasIssuesEnabled ||
      reason === "not_github" ||
      !isOnline() ||
      (askedAt !== null && shouldPauseRefreshWatch(lastRefresh?.outcome ?? ""))
    ) {
      return Number.POSITIVE_INFINITY;
    }
    return nextAskAt(
      { fresh_for_s: freshForS, last_refresh: /** @type {any} */ (lastRefresh) },
      askedAt ?? (!reconnectOnWake && listState === "current" ? Number.NEGATIVE_INFINITY : null),
    );
  }

  /**
   * Arm the list's next read by itself, if it waits for one or has an ask to come, and
   * somebody looks at it. Every read ends here, however it ended, so one failed poll does
   * not end the polling. An ask is decided by the read made when it is due, once that is
   * answered, so a server that cannot answer is asked nothing.
   */
  function scheduleRead() {
    clearPoll();
    const waitMs = awaitsRead()
      ? nextReadMs(POLL_INTERVAL_MS, unansweredReads)
      : Math.max(POLL_INTERVAL_MS, nextAsk() - deps.now());
    if (
      disposed ||
      activeRead !== null ||
      waitMs === Number.POSITIVE_INFINITY ||
      !deps.isVisible() ||
      (surfaces === 0 && !shown)
    ) {
      return;
    }
    pollTimer = deps.schedule(
      () => {
        pollTimer = null;
        void readAgain();
      },
      Math.min(MAX_TIMER_DELAY_MS, waitMs),
    );
  }

  /**
   * Read what the list waits for: the window the reader asked for, when that is what
   * brought no answer, and otherwise the list as it stands, which is the rows loaded so far
   * and only if they have changed.
   */
  function readAgain() {
    return unread?.more ? readMore() : readWindow({ keepEtag: true, fromPoll: true });
  }

  /** Somebody looks at the list again: what came due meanwhile is read now. */
  function resume() {
    if (!started || disposed || activeRead !== null) {
      return;
    }
    if (awaitsRead() || nextAsk() <= deps.now()) {
      void readAgain();
    } else {
      scheduleRead();
    }
  }

  /** Begin a read, in place of the one on its way and of the next the list would send. */
  function beginRead(/** @type {boolean} */ more) {
    endRead();
    activeRead = { abort: new AbortController(), more, answeredAsks };
    return activeRead;
  }

  /** Let the read on its way go, if there is one: nothing it brings is used. */
  function endRead() {
    clearPoll();
    activeRead?.abort.abort();
    activeRead = null;
  }

  /** The query as the server is sent it, without the window's size: what an answer is for. */
  function serverQuery() {
    return formatListQueryParams("issue", query).toString();
  }

  /**
   * @param {Record<string, any>} body
   * @param {NonNullable<typeof activeRead>} [read] The read that brought it, if one did.
   */
  function applyEnvelope(body, read) {
    resetError = null;
    error = null;
    unread = null;
    unansweredReads = 0;
    heldQuery = serverQuery();
    if (typeof body.source === "string") {
      source = body.source;
    }
    if (body.has_issues_enabled === false) {
      hasIssuesEnabled = false;
      listState = "absent";
      reason = typeof body.reason === "string" ? body.reason : "issues_disabled";
      rows = [];
      rowsSnapshot = Object.freeze([]);
      objectsByNumber.clear();
      nextAfter = null;
      refreshing = false;
      notify();
      deps.onIssuesDisabled?.();
      return;
    }
    hasIssuesEnabled = body.has_issues_enabled !== false;
    if (
      body.state === "absent" ||
      body.state === "pending" ||
      body.state === "current" ||
      body.state === "stale"
    ) {
      listState = body.state;
    }
    reason = typeof body.reason === "string" ? body.reason : null;
    refreshing =
      body.refreshing === true || (read !== undefined && read.answeredAsks !== answeredAsks);
    backfillCapped = body.backfill_capped === true;
    complete = body.complete === true;
    matched =
      (listState === "current" || listState === "stale") && typeof body.matched === "number"
        ? body.matched
        : null;
    catalogFetched = typeof body.catalog_fetched === "number" ? body.catalog_fetched : 0;
    fetched = typeof body.fetched === "number" ? body.fetched : 0;
    total = typeof body.total === "number" ? body.total : null;
    repositoryTotal = typeof body.repository_total === "number" ? body.repository_total : null;
    if (body.filter_totals && typeof body.filter_totals === "object") {
      filterTotals = body.filter_totals;
    }
    if (body.facets && typeof body.facets === "object") {
      facets = body.facets;
    }
    if (typeof body.generation === "string") {
      generation = body.generation;
    }
    lastRefresh =
      body.last_refresh && typeof body.last_refresh === "object" ? body.last_refresh : null;
    if (typeof body.fresh_for_s === "number") {
      freshForS = body.fresh_for_s;
    }
    const failed = lastRefresh !== null && lastRefresh.outcome !== "succeeded";
    if (listState === "current" && !refreshing && !failed) {
      refreshOwed = false;
    }
    if (lastRefresh?.outcome !== "network_error") {
      reconnectOnWake = false;
    }
    refreshTiming =
      body.refresh_timing &&
      typeof body.refresh_timing === "object" &&
      typeof body.refresh_timing.finished_at === "string"
        ? /** @type {MetabrowserRefreshTooltipTiming} */ (body.refresh_timing)
        : null;
    nextAfter = typeof body.next_after === "string" ? body.next_after : null;

    const incoming = Array.isArray(body.rows) ? body.rows : [];
    const append = read?.more === true;
    if (append) {
      for (const row of incoming) {
        if (typeof row?.number === "number" && !objectsByNumber.has(row.number)) {
          rows.push(row);
          objectsByNumber.set(row.number, row);
        }
      }
    } else {
      rows = [...incoming];
      objectsByNumber.clear();
      for (const row of incoming) {
        if (typeof row?.number === "number") {
          objectsByNumber.set(row.number, row);
        }
      }
    }
    rowsSnapshot = Object.freeze([...rows]);
    if (source !== null && incoming.length > 0) {
      noteListedIssues(
        source,
        query.state,
        incoming.map((row) => ({
          number: row.number,
          state: displayIssueState(row),
          updatedAt: typeof row.updated_at === "string" ? row.updated_at : null,
          title: typeof row.title === "string" ? row.title : undefined,
        })),
        { append: append || hasActiveListFilters("issue", query) },
      );
    }
    if (deps.objects && incoming.length > 0) {
      const feedName = `issues:${query.state}`;
      for (const raw of incoming) {
        if (raw && typeof raw === "object" && raw.type === "issue" && typeof raw.id === "string") {
          try {
            deps.objects.put(/** @type {MetabrowserObjectRecord} */ (raw), {
              feed: feedName,
              ...(generation !== null ? { generation } : {}),
            });
          } catch {
            // Skip malformed rows without disrupting the list.
          }
        }
      }
    }
    notify();
  }

  /** @param {string} text @param {boolean} [more] */
  function readUnanswered(text, more = false) {
    unansweredReads += 1;
    error = { text, read: true };
    unread = { query: serverQuery(), more };
    notify();
  }

  /** @param {{keepEtag?: boolean, fromPoll?: boolean}} [opts] */
  async function readWindow(opts = {}) {
    if (disposed) {
      return;
    }
    const mine = beginRead(false);
    const limit = opts.fromPoll
      ? Math.min(MAX_POLL_WINDOW_ROWS, Math.max(WINDOW_ROWS, rows.length))
      : WINDOW_ROWS;
    const params = formatListQueryParams("issue", query, { limit });
    const route = `${ISSUES_API_ROUTE}?${params.toString()}`;
    let answered = false;
    try {
      const res = await deps.request("GET", route, {
        etag: opts.keepEtag ? etag : null,
        signal: mine.abort.signal,
      });
      if (activeRead !== mine) {
        return;
      }
      if (res.status === 304) {
        answered = true;
        unansweredReads = 0;
        if (error !== null || unread !== null) {
          error = null;
          unread = null;
          notify();
        }
      } else if (res.status === 200 && res.body && typeof res.body === "object") {
        answered = true;
        etag = res.etag;
        applyEnvelope(res.body, mine);
      } else {
        readUnanswered(unavailableText("The list"));
      }
    } catch {
      if (activeRead === mine) {
        readUnanswered("The server did not answer.");
      }
    } finally {
      if (activeRead === mine) {
        activeRead = null;
        if (answered && nextAsk() <= deps.now()) {
          const reconnect = reconnectOnWake && lastRefresh?.outcome === "network_error";
          reconnectOnWake = false;
          void requestRefresh({ background: !shown, reconnect });
        }
        scheduleRead();
      }
    }
  }

  /** @param {{retry?: boolean, background?: boolean, reconnect?: boolean}} [opts] */
  async function requestRefresh(opts = {}) {
    if (disposed || !hasIssuesEnabled || reason === "not_github" || !isOnline()) {
      return;
    }
    refreshOwed = true;
    askedAt = deps.now();
    reconnectOnWake = false;
    const reconnect = opts.reconnect === true && opts.retry !== true;
    const mine = ++askGeneration;
    resetError = null;
    asking += 1;
    notify();
    try {
      const res = await deps.request("POST", ISSUES_REFRESH_ROUTE, {
        body: {
          state: query.state,
          retry: opts.retry === true,
          background: opts.background === true,
          ...(reconnect ? { reconnect: true } : {}),
          lane: opts.background === true ? "attended" : "visible",
        },
      });
      if (disposed || mine !== askGeneration) {
        return;
      }
      if ((res.status === 202 || res.status === 200) && res.body?.issues) {
        error = null;
        unansweredReads = 0;
        refreshing = res.body.issues.refreshing === true || res.body.refresh === "started";
        if (res.body.issues.has_issues_enabled === false) {
          applyEnvelope(res.body.issues);
          return;
        }
        answeredAsks += 1;
        notify();
        if (!refreshing && activeRead === null) {
          void readAgain();
        }
      } else {
        const code = typeof res.body?.code === "string" ? res.body.code : null;
        error = { text: refreshRefusedText("The refresh", code), read: false };
      }
    } catch {
      if (!disposed && mine === askGeneration) {
        error = { text: "The refresh request failed.", read: false };
      }
    } finally {
      asking -= 1;
      if (!disposed) {
        notify();
        scheduleRead();
      }
    }
  }

  /**
   * The notice's own button. A read that failed is read again, and asks GitHub only as the
   * first read would have; anything else is the reader's ask, as the navigation's Refresh.
   */
  async function retry() {
    if (model().connection?.action === "reset_data") {
      return resetSavedData();
    }
    if (error === null || !error.read) {
      return requestRefresh({ retry: true, background: false });
    }
    asking += 1;
    notify();
    await readAgain();
    asking -= 1;
    notify();
  }

  function savedDataCleared() {
    if (disposed) {
      return;
    }
    // A read or an ask on its way is of the data now cleared: its end says nothing of the
    // list.
    endRead();
    askGeneration += 1;
    unansweredReads = 0;
    etag = null;
    heldQuery = null;
    nextAfter = null;
    rows = [];
    rowsSnapshot = Object.freeze([]);
    objectsByNumber.clear();
    facets = {};
    filterTotals = null;
    lastRefresh = null;
    resetError = null;
    reason = null;
    error = null;
    unread = null;
    matched = null;
    fetched = 0;
    total = null;
    repositoryTotal = null;
    listState = "pending";
    refreshing = false;
    refreshOwed = true;
    askedAt = null;
    reconnectOnWake = false;
    if (shown || surfaces > 0) {
      if (isOnline()) {
        void requestRefresh({ retry: true, background: false });
      } else {
        void readWindow({ keepEtag: false });
      }
    } else {
      // Nobody is looking, so nothing is asked now: the list starts again, with its first
      // read, when it is next shown.
      started = false;
      notify();
    }
  }

  const unsubscribeSavedData = deps.savedData?.subscribe(savedDataCleared) ?? (() => {});

  async function resetSavedData() {
    if (disposed || reason === "not_github") {
      return;
    }
    resetError = null;
    if (deps.savedData) {
      let cleared = false;
      try {
        cleared = await deps.savedData.reset();
      } catch {
        cleared = false;
      }
      if (!disposed && !cleared) {
        resetError = savedDataCopy().failed;
        notify();
      }
      return;
    }
    let cleared = false;
    try {
      const res = await deps.request("POST", CACHE_CLEAR_ROUTE, { body: {} });
      cleared = res.status >= 200 && res.status < 300;
    } catch {
      cleared = false;
    }
    if (!disposed) {
      if (!cleared) {
        resetError = savedDataCopy().failed;
        notify();
        return;
      }
      savedDataCleared();
    }
  }

  /**
   * Read the window that follows the rows held. One that brings no answer leaves the rows
   * and the cursor as they are, so the same window is what is read again.
   */
  async function readMore() {
    if (disposed || nextAfter === null) {
      return;
    }
    const mine = beginRead(true);
    notify();
    const params = formatListQueryParams("issue", query, {
      limit: WINDOW_ROWS,
      after: nextAfter,
    });
    const route = `${ISSUES_API_ROUTE}?${params.toString()}`;
    let moved = false;
    try {
      const res = await deps.request("GET", route, { signal: mine.abort.signal });
      if (activeRead !== mine) {
        return;
      }
      if (res.status === 409 && res.body?.code === "catalog_stale") {
        nextAfter = null;
        etag = null;
        moved = true;
      } else if (res.status === 200 && res.body && typeof res.body === "object") {
        applyEnvelope(res.body, mine);
      } else {
        readUnanswered(unavailableText("The list"), true);
      }
    } catch {
      if (activeRead === mine) {
        readUnanswered("The server did not answer.", true);
      }
    } finally {
      if (activeRead === mine) {
        activeRead = null;
        notify();
        if (moved) {
          void readWindow({ keepEtag: false });
        } else {
          scheduleRead();
        }
      }
    }
  }

  /** The reader wants the rows after the last one, which one read on its way brings. */
  async function reachedEnd() {
    if (activeRead?.more !== true) {
      await readMore();
    }
  }

  /** @param {Partial<import("./github-list-chrome.js").ListQueryState>} patch @param {{fromAddress?: boolean}} [opts] */
  function setQuery(patch, opts = {}) {
    const prevQuery = query;
    const prevState = query.state;
    const next = {
      ...query,
      ...patch,
      labels: patch.labels !== undefined ? [...patch.labels] : [...query.labels],
    };
    // Clear substate when switching out of the state tab that owns it.
    if (next.state !== prevState && patch.substate === undefined) {
      next.substate = null;
    }
    if (JSON.stringify(next) === JSON.stringify(query)) {
      return;
    }
    const serverQueryChanged =
      formatListQueryParams("issue", prevQuery, { limit: WINDOW_ROWS }).toString() !==
      formatListQueryParams("issue", next, { limit: WINDOW_ROWS }).toString();
    query = next;
    if (!serverQueryChanged) {
      notify();
      return;
    }
    etag = null;
    nextAfter = null;
    if (next.state !== prevState) {
      deps.onFilterSelected?.(next.state);
    }
    if (!opts.fromAddress && next.state !== prevState) {
      deps.onFilterChanged?.(next.state);
    }
    void readWindow({ keepEtag: false });
  }

  /** @param {import("./github-list-chrome.js").ListStateFilter} state @param {{fromAddress?: boolean}} [opts] */
  function setFilter(state, opts = {}) {
    setQuery({ state }, opts);
  }

  function start(opts = { shown: false }) {
    shown = opts.shown === true;
    if (started || disposed) {
      return;
    }
    started = true;
    refreshOwed = true;
    askedAt = null;
    void readWindow({ keepEtag: false });
  }

  /** @param {boolean} nextShown */
  function setShown(nextShown) {
    const before = shown;
    shown = nextShown === true;
    if (shown && !started) {
      start({ shown: true });
    } else if (shown && !before) {
      resume();
    } else if (!shown && surfaces === 0) {
      clearPoll();
    }
  }

  /** The page was hidden, which nothing is read for, or is shown again. */
  function onVisibility() {
    if (!deps.isVisible()) {
      clearPoll();
    } else if (shown || surfaces > 0) {
      resume();
    }
  }

  /** The browser's network or Work offline changed: online wakes owed asks; offline stops them. */
  function onConnectivityChange() {
    if (disposed) {
      return;
    }
    if (isOnline()) {
      if (!shouldPauseRefreshWatch(lastRefresh?.outcome ?? "")) {
        askedAt = null;
        reconnectOnWake = lastRefresh?.outcome === "network_error";
      }
      if (deps.isVisible() && (shown || surfaces > 0)) {
        resume();
      }
      return;
    }
    reconnectOnWake = false;
    clearPrefetch();
    scheduleRead();
    notify();
  }

  /**
   * Whether the last whole-query read failed while the answer held is another query's. Rows
   * read for one filter stay on the page until the next filter's read ends, so choosing
   * one blanks nothing; once a read has failed they stay off the page under any other
   * filter until a read answers or the reader returns to the held query.
   */
  function holdsAnother() {
    return unread !== null && !unread.more && heldQuery !== serverQuery();
  }

  function shownRows() {
    return holdsAnother() ? NO_ROWS : rowsSnapshot;
  }

  function model() {
    const hasFilters = hasActiveListFilters("issue", query);
    const another = holdsAnother();
    // A list waits only for a request on its way: one that failed ended the wait, and
    // `connection` says what failed.
    const state = another || (listState === "pending" && error !== null) ? "absent" : listState;
    const held = shownRows();
    // A job the last answer named is known to run only while the list can be read, or once
    // an ask answered after the read that failed.
    const working = asking > 0 || (refreshing && (unread === null || error === null));
    // What matches among the saved issues is all that matches only once they are every issue
    // of the state GitHub counts, the rule of the Pulls page's filtered rows
    // (`describeFilteredPulls`): until then a count of matches is a lower bound, and none
    // of them is not counted.
    const whole = complete || (total !== null && fetched >= total);
    // Switching from an empty saved filter to another filter whose read is still in flight
    // must not claim the target filter is empty before its answer arrives.
    const switchingEmpty =
      !another &&
      held.length === 0 &&
      heldQuery !== null &&
      heldQuery !== serverQuery() &&
      activeRead !== null &&
      !activeRead.more;
    // "No open issues." is a count of a saved list. Without one, only the server's own
    // reason for having none is said (not GitHub, issues disabled, nothing saved yet), and
    // a saved list that holds none of the issues GitHub counts has yet to fetch them.
    const known = state === "current" || state === "stale";
    const unsaved =
      known && held.length === 0 && total !== 0 && (!hasFilters || (!whole && fetched === 0));
    const empty =
      !switchingEmpty && (known || (!another && reason !== null) || !hasIssuesEnabled)
        ? describeListEmptyState("issue", {
            state: query.state,
            hasIssuesEnabled,
            hasFilters,
            whole,
            reason: unsaved ? "not_cached" : reason,
          })
        : { text: "", canClearFilters: false };
    const formattedCount =
      typeof deps.formatInteger === "function"
        ? deps.formatInteger(catalogFetched)
        : String(catalogFetched);
    const advisory =
      backfillCapped && query.state !== "open"
        ? `Showing the most recent ${formattedCount} issues. Older closed issues open directly by #number.`
        : null;
    const failed = lastRefresh
      ? refreshFailure(
          /** @type {any} */ ({
            last_refresh: lastRefresh,
            refreshing: working,
          }),
          { includeWhileRefreshing: true },
        )
      : null;
    const connection = error
      ? {
          state: /** @type {"paused" | "unavailable"} */ ("unavailable"),
          text: error.text + (held.length > 0 ? " Showing the issues last loaded." : ""),
          summary: error.text,
          outcome: /** @type {string | null} */ (null),
          help: /** @type {"install" | "update" | null} */ (null),
          action: /** @type {RefreshOutcomePolicy["action"]} */ ("retry"),
          canRefresh: !working && (error.read || isOnline()),
          ...(working
            ? { refreshing: /** @type {const} */ (true), retrying: /** @type {const} */ (true) }
            : {}),
          failureAt: /** @type {string | null} */ (null),
        }
      : failed
        ? {
            state: /** @type {"paused" | "unavailable"} */ (
              failed.outcome === "rate_limited" ? "paused" : "unavailable"
            ),
            text: resetError ?? failed.text,
            summary: resetError ?? failed.text,
            outcome: failed.outcome,
            help: failed.help,
            action: failed.action,
            canRefresh:
              !working &&
              (failed.action === "reset_data" ||
                ((failed.action === "retry" || OPTIONAL_GH_SETUP_OUTCOMES.has(failed.outcome)) &&
                  isOnline())),
            ...(working
              ? { refreshing: /** @type {const} */ (true), retrying: /** @type {const} */ (true) }
              : {}),
            failureAt: failed.at,
          }
        : null;
    const operation = describeOperationalStatus(connection, held.length > 0);
    return {
      query: { ...query, labels: [...query.labels] },
      checkout,
      state,
      reason,
      source,
      hasIssuesEnabled,
      querySettled: heldQuery === serverQuery(),
      refreshing: working,
      switching: switchingEmpty,
      loadingMore: activeRead?.more === true,
      canLoadMore: nextAfter !== null && activeRead?.more !== true,
      readError: error ? error.text : null,
      backfillCapped,
      complete,
      whole,
      matched: another ? null : matched,
      total: another ? null : total,
      repositoryTotal,
      catalogFetched,
      filterTotals,
      facets,
      rows: held,
      empty,
      advisory,
      connection,
      operation,
      refreshTiming,
    };
  }

  return Object.freeze({
    start,
    setShown,
    onVisibility,
    onConnectivityChange,
    setQuery,
    setFilter,
    refresh: () => requestRefresh({ retry: true, background: false }),
    retry,
    resetSavedData,
    prefetchVisible,
    reachedEnd,
    model,
    /** Cloud Status subsystem snapshot for `registerHealthProvider("github-issues", ...)`. */
    health: () => describeIssuesHealth(disposed ? null : model(), { checkout }),
    rows: shownRows,
    object: (/** @type {number} */ number) => objectsByNumber.get(number) ?? null,
    source: () => source,
    query: () => ({ ...query, labels: [...query.labels] }),
    subscribe(/** @type {() => void} */ listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    attachSurface() {
      surfaces += 1;
      if (!started) {
        start({ shown: true });
      } else {
        resume();
      }
      return () => {
        surfaces = Math.max(0, surfaces - 1);
        if (surfaces === 0 && !shown) {
          clearPoll();
        }
      };
    },
    dispose() {
      disposed = true;
      unsubscribeSavedData();
      endRead();
      clearPrefetch();
      listeners.clear();
    },
  });
}

/**
 * Mount the Issues sidebar tab panel (`issuesNav` host supplied by `static/issues-nav.js`).
 *
 * @param {HTMLElement} container
 * @param {{issuesNav: NonNullable<MetabrowserPublicRenderContext["issuesNav"]>}} ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountIssuesPanel(container, ctx, mb) {
  const host = ctx.issuesNav;
  const doc = container.ownerDocument;
  const listening = new AbortController();
  const { signal } = listening;
  let disposed = false;
  let panelShown = host.shown === true;
  /** @type {number | null} */
  let currentIssueNumber = host.current ?? null;
  let focusedIndex = 0;
  /** @type {{number: number, switchedFilter: boolean} | null} */
  let pendingReveal =
    currentIssueNumber !== null ? { number: currentIssueNumber, switchedFilter: false } : null;
  let scrollPendingOnShow = false;
  /** @type {AbortController | null} */
  let soughtAbort = null;

  function cancelPendingReveal() {
    pendingReveal = null;
    soughtAbort?.abort();
    soughtAbort = null;
  }

  const listEl = doc.createElement("ul");
  listEl.className = "github-issues-list";
  listEl.setAttribute("role", "listbox");
  listEl.setAttribute("aria-label", "Issues");
  const emptyEl = doc.createElement("p");
  emptyEl.className = "github-pulls-empty";
  emptyEl.hidden = true;
  const missingEl =
    typeof mb.createLoadingProgress === "function"
      ? mb.createLoadingProgress("missing", "Fetching issues", doc)
      : (() => {
          const fallback = doc.createElement("div");
          fallback.className = "mb-delayed-loading";
          fallback.setAttribute("role", "status");
          fallback.setAttribute("aria-label", "Fetching issues");
          return fallback;
        })();
  missingEl.hidden = true;
  const footEl = doc.createElement("div");
  footEl.className = "github-pulls-panel-foot";
  footEl.hidden = true;
  container.classList.add("github-issues");
  container.replaceChildren(listEl, emptyEl, missingEl, footEl);

  /** @type {Array<{chip: HTMLButtonElement, value: "open" | "closed" | "all", tally: HTMLElement}>} */
  let filterTallies = [];

  /** @param {import("./github-list-chrome.js").ListStateFilter} activeState */
  function syncFilterChips(activeState) {
    for (const { chip, value } of filterTallies) {
      const active = activeState === value;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-checked", String(active));
      chip.tabIndex = active ? 0 : -1;
    }
  }

  const controller = createIssuesController(
    {
      objects: mb.objects ?? null,
      savedData: mb.savedGitHubData ?? null,
      request: issuesRequest(mb, signal),
      schedule: (fn, delayMs) => window.setTimeout(fn, delayMs),
      cancel: (handle) => window.clearTimeout(/** @type {number} */ (handle)),
      now: () => Date.now(),
      isVisible: () => document.visibilityState === "visible",
      isOnline: () =>
        window.navigator?.onLine !== false &&
        /** @type {{ __mbManualOffline?: boolean }} */ (window).__mbManualOffline !== true,
      formatInteger: (value) =>
        typeof mb.formatInteger === "function" ? mb.formatInteger(value) : String(value),
      onFilterChanged: (state) => host.filterChanged(state),
      onFilterSelected: (state) => syncFilterChips(state),
      onIssuesDisabled: () => host.onIssuesDisabled(),
    },
    {
      query: {
        state: host.filter === "closed" || host.filter === "all" ? host.filter : "open",
      },
      checkout: host.checkout === true,
    },
  );

  document.addEventListener("visibilitychange", () => controller.onVisibility(), { signal });
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    const onConnectivity = () => controller.onConnectivityChange();
    window.addEventListener("online", onConnectivity, { signal });
    window.addEventListener("offline", onConnectivity, { signal });
    window.addEventListener("metabrowser:connectivity", onConnectivity, { signal });
  }

  const scrollSentinel = mb.mountInfiniteScrollSentinel(footEl, {
    ...(host.scrollRoot ? { scroller: host.scrollRoot } : {}),
    label: "Loading more issues",
    canLoadMore: () => controller.model().canLoadMore,
    isLoading: () => controller.model().loadingMore,
    hasError: () => {
      const m = controller.model();
      return m.canLoadMore && m.readError !== null;
    },
    errorMessage: () => controller.model().readError ?? "Could not read the next page.",
    onLoadMore: () => controller.reachedEnd(),
    onRetry: () => controller.reachedEnd(),
    signal,
    doc,
  });

  // Toolbar filter chip group (`Show [Open] [Closed] [All]`), shared with `pulls-panel.js`.
  const controls = mb.filterControls;
  /** @type {HTMLElement | null} */
  let filtersEl = null;
  /** @type {(() => void) | null} */
  let unbindFilters = null;
  if (
    host.toolbar &&
    controls &&
    typeof controls.groupHtml === "function" &&
    typeof controls.bind === "function"
  ) {
    const chooser = mountListNavStateChooser(doc, controls, {
      key: ISSUE_FILTER_GROUP,
      value: controller.query().state,
      toolbar: host.toolbar,
      onSelect(value) {
        cancelPendingReveal();
        controller.setFilter(value);
      },
    });
    filtersEl = chooser.element;
    filterTallies = chooser.tallies;
    unbindFilters = chooser.unbind;
    // Attach situational 1-9 numbers to the sidebar state chips, matching `pulls-panel.js`.
    if (typeof mb.shortcuts?.attach === "function") {
      for (const { chip, value } of filterTallies) {
        mb.shortcuts.attach(chip, {
          activate() {
            cancelPendingReveal();
            controller.setFilter(value);
            chip.focus();
          },
          id: `github.issues.filter.${value}`,
          numbered: true,
          signal,
        });
      }
    }
  }

  // Metadata band: mount `.nav-metadata` line inside `#nav-metadata-issues` (matching
  // `pulls-panel.js`'s `.github-pulls-status.nav-metadata`), never raw text on the band.
  const statusEl = doc.createElement("p");
  statusEl.className = "github-issues-status nav-metadata";
  if (host.metadata) {
    host.metadata.replaceChildren(statusEl);
  } else {
    container.prepend(statusEl);
  }

  const operationalStatus =
    host.operationalStatus && typeof mb.mountOperationalStatus === "function"
      ? mb.mountOperationalStatus(host.operationalStatus, {
          scope: "github.issues",
          activate: () => void controller.retry(),
          restoreFocus() {
            listEl.focus?.({ preventScroll: true });
          },
        })
      : null;

  const releaseRefresh = host.refreshParts?.provide("issues", () => controller.refresh()) ?? null;
  const releaseTip =
    host.refreshParts?.provideTooltip?.("issues", () => controller.model().refreshTiming) ?? null;
  const releaseHealth =
    mb.objects?.registerHealthProvider?.("github-issues", () => controller.health()) ?? null;

  /**
   * @typedef {{
   *   item: HTMLElement,
   *   link: HTMLAnchorElement,
   *   top: HTMLElement,
   *   copy: HTMLElement,
   *   iconNode: HTMLElement | null,
   *   titleSpan: HTMLElement,
   *   meta: HTMLElement,
   *   numEl: HTMLElement,
   *   authorEl: HTMLElement | null,
   *   commentsEl: HTMLElement,
   *   ageEl: HTMLElement | null,
   *   ageEpoch: number | null,
   *   sig: string,
   *   state: import("./issue-state.js").IssueDisplayState | null,
   *   titleText: string | null,
   *   authorKey: string | null,
   *   commentsCount: number | null,
   *   stamp: string | null,
   * }} PaintedIssueRow
   */
  /** @type {Map<number, PaintedIssueRow>} */
  const painted = new Map();
  /** @type {number[]} */
  let paintedOrder = [];

  /** @param {number} number */
  function openIssueRow(number) {
    warmupOf(mb)?.pauseForNavigation?.("issue-row-open");
    const hasIssueView =
      typeof mb.getRegisteredView === "function"
        ? mb.getRegisteredView("issue", "issue") !== null
        : true;
    if (!hasIssueView) {
      const repo = repositoryName(controller.source());
      if (repo !== null && typeof window !== "undefined" && typeof window.open === "function") {
        window.open(`https://github.com/${repo}/issues/${number}`, "_blank", "noopener,noreferrer");
        return;
      }
    }
    host.open({ number });
  }

  /** @param {Record<string, any>} row */
  function rowSignature(row) {
    return JSON.stringify([
      row.number,
      row.title ?? "",
      displayIssueState(row),
      row.actor?.name || row.actor?.login || "ghost",
      row.actor?.avatar_url ?? "",
      row.comments_count ?? 0,
      row.state === "closed" && row.closed_at ? row.closed_at : (row.created_at ?? ""),
    ]);
  }

  /** @param {Record<string, any>} row */
  function buildPaintedRow(row) {
    const item = doc.createElement("li");
    item.className = "github-issues-entry";
    item.setAttribute("role", "none");

    const link = doc.createElement("a");
    link.className = "github-issues-row";
    link.href = `/issue/${row.number}`;
    link.setAttribute("role", "option");
    link.dataset.issueNumber = String(row.number);
    link.tabIndex = -1;
    link.addEventListener("click", (event) => {
      if (!isPlainClick(event)) {
        return;
      }
      event.preventDefault();
      const idx = paintedOrder.indexOf(row.number);
      if (idx >= 0) {
        focusedIndex = idx;
      }
      openIssueRow(row.number);
    });

    const top = doc.createElement("div");
    top.className = "github-issues-row-top";
    const copy = doc.createElement("span");
    copy.className = "github-issues-row-copy";
    const titleSpan = doc.createElement("span");
    titleSpan.className = "github-issues-row-title";
    const numEl = doc.createElement("span");
    numEl.className = "github-issue-row-number";
    numEl.textContent = `#${row.number}`;
    copy.append(numEl, " ", titleSpan);
    top.append(copy);

    const meta = doc.createElement("div");
    meta.className = "github-issues-row-meta";

    const commentsEl = doc.createElement("span");
    commentsEl.className = "github-comment-count";
    commentsEl.hidden = true;

    link.replaceChildren(top, meta);
    item.append(link);
    /** @type {PaintedIssueRow} */
    const rec = {
      item,
      link,
      top,
      copy,
      iconNode: null,
      titleSpan,
      meta,
      numEl,
      authorEl: null,
      commentsEl,
      ageEl: null,
      ageEpoch: null,
      sig: "",
      state: null,
      titleText: null,
      authorKey: null,
      commentsCount: null,
      stamp: null,
    };
    paintRowContents(rec, row);
    return rec;
  }

  /** @param {string} name @param {string | null} avatar */
  function buildNavAuthorAvatar(name, avatar) {
    if (typeof mb.actorIdentity === "function") {
      const node = mb.actorIdentity(name, {
        avatar,
        iconOnly: true,
        loading: "eager",
        className: "github-issues-row-author",
      });
      node.setAttribute("data-tip-text", name);
      return node;
    }
    const wrap = doc.createElement("span");
    wrap.className = "actor-identity actor-identity-icon-only github-issues-row-author";
    wrap.setAttribute("role", "img");
    wrap.setAttribute("aria-label", name);
    wrap.setAttribute("data-tip-text", name);
    const box = doc.createElement("span");
    box.className = "actor-avatar";
    box.setAttribute("aria-hidden", "true");
    wrap.append(box);
    return wrap;
  }

  /** @param {PaintedIssueRow} rec @param {Record<string, any>} row */
  function paintRowContents(rec, row) {
    const sig = rowSignature(row);
    if (rec.sig === sig) {
      return;
    }
    rec.sig = sig;

    const state = displayIssueState(row);
    if (state !== rec.state) {
      const nextIcon = issueStateIcon(state, { named: true });
      if (rec.iconNode !== null) {
        rec.top.insertBefore(nextIcon, rec.iconNode);
        rec.iconNode.remove();
      } else {
        rec.top.insertBefore(nextIcon, rec.copy);
      }
      rec.iconNode = nextIcon;
      rec.state = state;
    }

    const title = typeof row.title === "string" ? row.title : "";
    if (title !== rec.titleText) {
      if (typeof mb.titleNodes === "function") {
        rec.titleSpan.replaceChildren(...mb.titleNodes(title));
      } else {
        rec.titleSpan.textContent = title;
      }
      rec.titleText = title;
    }

    const authorName = row.actor?.name || row.actor?.login || "ghost";
    const avatar = avatarUrl(row.actor?.avatar_url);
    const authorKey = `${authorName}\0${avatar ?? ""}`;
    if (authorKey !== rec.authorKey) {
      const nextAuthor = buildNavAuthorAvatar(authorName, avatar);
      if (rec.authorEl !== null) {
        rec.meta.insertBefore(nextAuthor, rec.authorEl);
        rec.authorEl.remove();
      } else {
        rec.meta.insertBefore(nextAuthor, rec.meta.firstChild);
      }
      rec.authorEl = nextAuthor;
      rec.authorKey = authorKey;
    }

    const stamp = row.state === "closed" && row.closed_at ? row.closed_at : (row.created_at ?? "");
    if (stamp !== rec.stamp) {
      if (rec.ageEl !== null) {
        rec.ageEl.remove();
        rec.ageEl = null;
        rec.ageEpoch = null;
      }
      const epoch = stamp ? Date.parse(stamp) / 1000 : Number.NaN;
      if (Number.isFinite(epoch) && typeof mb.ageLabel === "function") {
        const age = mb.ageLabel(epoch);
        age.className = `${age.className} github-issues-row-age`.trim();
        if (rec.commentsEl.parentNode === rec.meta) {
          rec.meta.insertBefore(age, rec.commentsEl);
        } else {
          rec.meta.append(age);
        }
        rec.ageEl = age;
        rec.ageEpoch = epoch;
      }
      rec.stamp = stamp;
    }

    const commentsCount = normalizeCommentCount(row.comments_count);
    if (commentsCount !== rec.commentsCount) {
      const shown = renderCommentTally(rec.commentsEl, commentsCount, {
        doc,
        mb,
        density: "nav",
      });
      if (shown) {
        if (rec.commentsEl.parentNode !== rec.meta) {
          rec.meta.append(rec.commentsEl);
        }
      } else if (rec.commentsEl.parentNode !== null) {
        rec.commentsEl.remove();
      }
      rec.commentsCount = commentsCount;
    }
  }

  function syncSelectionMarks() {
    for (let i = 0; i < paintedOrder.length; i += 1) {
      const num = paintedOrder[i];
      const rec = painted.get(num);
      if (!rec) {
        continue;
      }
      const isCurrent = currentIssueNumber === num;
      rec.link.classList.toggle("selected", isCurrent);
      rec.link.setAttribute("aria-selected", isCurrent ? "true" : "false");
      if (isCurrent) {
        rec.link.setAttribute("aria-current", "page");
      } else {
        rec.link.removeAttribute("aria-current");
      }
      rec.link.tabIndex = i === focusedIndex ? 0 : -1;
    }
  }

  /** @param {HTMLElement | undefined} link */
  function scrollRowIntoView(link) {
    if (link && typeof link.scrollIntoView === "function") {
      link.scrollIntoView({ block: "nearest" });
    }
  }

  /** @param {{scroll: boolean}} opts */
  function revealCurrentIfPresent({ scroll }) {
    if (currentIssueNumber === null) {
      syncSelectionMarks();
      return false;
    }
    if (!controller.model().querySettled) {
      syncSelectionMarks();
      return false;
    }
    const idx = paintedOrder.indexOf(currentIssueNumber);
    if (idx < 0) {
      syncSelectionMarks();
      return false;
    }
    focusedIndex = idx;
    syncSelectionMarks();
    if (scroll) {
      if (panelShown) {
        scrollPendingOnShow = false;
        scrollRowIntoView(painted.get(currentIssueNumber)?.link);
      } else {
        scrollPendingOnShow = true;
      }
    }
    cancelPendingReveal();
    return true;
  }

  /**
   * Look up an opened issue missing from the active sidebar filter (in-memory state first,
   * then strictly offline `GET /api/plugin/github/issue?number=<n>`) and switch filter when
   * its state sits outside the current list. Unlike Pulls (`?at=<n>` position probe), the
   * Issues list API does not expose an `all`-list offset, so missing issues switch directly
   * to their canonical `"open"` / `"closed"` bucket (narrowing away from `"all"` as well
   * when an issue sits past page 1 of `"all"`).
   *
   * @param {number} number
   */
  async function lookupOutOfFilterIssue(number) {
    if (disposed || pendingReveal?.number !== number || currentIssueNumber !== number) {
      return;
    }
    const activeFilter = controller.query().state;
    const listed = listedIssueAnywhere(number);
    /** @type {"open" | "closed" | null} */
    let knownState = listed !== null ? (listed.state === "open" ? "open" : "closed") : null;
    if (knownState === null) {
      const stored = mb.objects?.get?.({ type: "issue", id: String(number) });
      if (stored && typeof stored.state === "string") {
        const lower = stored.state.toLowerCase();
        if (lower === "open" || lower === "closed") {
          knownState = lower;
        }
      }
    }
    if (knownState !== null) {
      if (knownState !== activeFilter) {
        pendingReveal.switchedFilter = true;
        controller.setFilter(knownState);
      } else {
        cancelPendingReveal();
      }
      return;
    }
    const lookup = new AbortController();
    soughtAbort = lookup;
    try {
      const read = issuesRequest(mb, lookup.signal);
      const res = await read("GET", `/api/plugin/github/issue?number=${number}`, {
        signal: lookup.signal,
      });
      if (
        disposed ||
        lookup.signal.aborted ||
        pendingReveal?.number !== number ||
        currentIssueNumber !== number
      ) {
        return;
      }
      const rawState = res.body?.record?.issue?.state;
      const lower = typeof rawState === "string" ? rawState.toLowerCase() : "";
      const target = lower === "open" || lower === "closed" ? lower : null;
      if (target !== null && target !== controller.query().state) {
        pendingReveal.switchedFilter = true;
        controller.setFilter(target);
      } else {
        cancelPendingReveal();
      }
    } catch {
      if (soughtAbort === lookup) {
        cancelPendingReveal();
      }
    } finally {
      if (soughtAbort === lookup) {
        soughtAbort = null;
      }
    }
  }

  /** @param {ReturnType<ReturnType<typeof createIssuesController>["model"]>} model */
  function continuePendingReveal(model) {
    if (pendingReveal === null || pendingReveal.number !== currentIssueNumber) {
      return;
    }
    if (!model.querySettled) {
      return;
    }
    if (revealCurrentIfPresent({ scroll: true })) {
      return;
    }
    if (pendingReveal.switchedFilter || soughtAbort !== null) {
      return;
    }
    if (model.state === "current" || model.state === "stale") {
      void lookupOutOfFilterIssue(pendingReveal.number);
    }
  }

  function retellVisibleAges() {
    if (disposed || !panelShown || typeof mb.retellAge !== "function") {
      return;
    }
    for (const rec of painted.values()) {
      if (rec.ageEl !== null && rec.ageEpoch !== null) {
        mb.retellAge(rec.ageEl, rec.ageEpoch);
      }
    }
  }

  /** @param {ReturnType<ReturnType<typeof createIssuesController>["model"]>} model */
  function renderStatusLine(model) {
    const totalCount = model.total ?? model.matched;
    const fmt = (/** @type {number} */ value) =>
      typeof mb.formatInteger === "function" ? mb.formatInteger(value) : String(value);

    if (model.reason === "not_github") {
      statusEl.replaceChildren();
      statusEl.hidden = true;
      return;
    }
    statusEl.hidden = false;
    const repoTotal =
      model.filterTotals?.all ??
      model.repositoryTotal ??
      (model.state === "pending" && model.rows.length === 0 ? null : totalCount);
    if (repoTotal === null) {
      // Keep the count's one-line height while loading; operational status never enters this band.
      statusEl.replaceChildren("\u00a0");
      return;
    }
    const subset = model.query.state === "closed" ? "closed" : "open";
    const subsetTotal =
      model.filterTotals?.[subset] ?? (model.query.state === subset ? totalCount : null);
    /** @type {MetabrowserCountParts} */
    const total = [{ number: fmt(repoTotal) }, repoTotal === 1 ? " issue" : " issues"];
    /** @type {MetabrowserCountParts | null} */
    const scope =
      subsetTotal === null
        ? null
        : [{ separator: " · ", spoken: "," }, { number: fmt(subsetTotal) }, ` ${subset}`];
    renderListNavTotalLine(statusEl, { total, scope }, mb, doc);
  }

  function renderPanel() {
    if (disposed) {
      return;
    }
    const model = controller.model();
    const fmt = (/** @type {number} */ value) =>
      typeof mb.formatInteger === "function" ? mb.formatInteger(value) : String(value);

    for (const { chip, value, tally } of filterTallies) {
      const active = model.query.state === value;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-checked", String(active));
      chip.tabIndex = active ? 0 : -1;
      const count = model.filterTotals?.[value];
      if (typeof count === "number") {
        tally.textContent = ` ${fmt(count)}`;
        tally.classList.remove("tally-pending");
      } else if (model.refreshing || model.state === "pending") {
        tally.textContent = "";
        tally.classList.add("tally-pending");
      } else {
        tally.textContent = "";
        tally.classList.remove("tally-pending");
      }
    }

    operationalStatus?.update(panelShown ? model.operation : null);
    renderStatusLine(model);

    if (model.rows.length === 0) {
      painted.clear();
      paintedOrder = [];
      listEl.replaceChildren();
      listEl.hidden = true;
      if ((model.operation !== null && !model.empty.canClearFilters) || model.switching) {
        emptyEl.hidden = true;
        emptyEl.textContent = "";
        missingEl.hidden = true;
      } else if (model.state === "pending" || model.refreshing) {
        emptyEl.hidden = true;
        emptyEl.textContent = "";
        missingEl.hidden = false;
      } else {
        missingEl.hidden = true;
        emptyEl.hidden = false;
        emptyEl.textContent = model.empty.text;
      }
      footEl.hidden = true;
      scrollSentinel.sync();
      continuePendingReveal(model);
      return;
    }

    listEl.hidden = false;
    emptyEl.hidden = true;
    missingEl.hidden = true;

    if (focusedIndex >= model.rows.length) {
      focusedIndex = Math.max(0, model.rows.length - 1);
    }

    const nextNumbers = new Set();
    /** @type {number[]} */
    const nextOrder = [];
    for (const row of model.rows) {
      if (typeof row.number !== "number" || nextNumbers.has(row.number)) {
        continue;
      }
      nextNumbers.add(row.number);
      nextOrder.push(row.number);
      const existing = painted.get(row.number);
      if (existing) {
        paintRowContents(existing, row);
      } else {
        painted.set(row.number, buildPaintedRow(row));
      }
    }
    for (const num of [...painted.keys()]) {
      if (!nextNumbers.has(num)) {
        painted.get(num)?.item.remove();
        painted.delete(num);
      }
    }
    const orderChanged =
      nextOrder.length !== paintedOrder.length ||
      nextOrder.some((num, idx) => paintedOrder[idx] !== num);
    if (orderChanged) {
      paintedOrder = nextOrder;
      for (let i = 0; i < paintedOrder.length; i += 1) {
        const rec = painted.get(paintedOrder[i]);
        if (!rec) {
          continue;
        }
        const currentAt = listEl.childNodes[i];
        if (currentAt !== rec.item) {
          if (currentAt) {
            listEl.insertBefore(rec.item, currentAt);
          } else {
            listEl.appendChild(rec.item);
          }
        }
      }
    }
    syncSelectionMarks();
    continuePendingReveal(model);
    footEl.hidden = !(
      model.canLoadMore ||
      model.loadingMore ||
      (model.canLoadMore && model.readError !== null)
    );
    scrollSentinel.sync();
    if (panelShown && model.rows.length > 0) {
      queuePanelPrefetch(model.rows);
    }
    if (model.rows.length > 0 && model.reason !== "not_github") {
      scheduleTopIssuesWarmup(model.rows);
    }
  }

  /** @type {string} */
  let topWarmKey = "";
  /** @type {(() => void) | null} */
  let cancelTopWarmup = null;
  const unsubSavedWarm = mb.savedGitHubData?.subscribe(() => {
    issueKeep.clear();
    topWarmKey = "";
    cancelTopWarmup?.();
    cancelTopWarmup = null;
  });

  /**
   * Warm the top `ISSUE_PREFETCH_TOP_ROWS` issues into the browser-side `issueKeep` cache
   * under T2 priority even while `!panelShown`, so clicking top rows paints frame 0 with 0
   * post-click fetches.
   *
   * @param {ReadonlyArray<Record<string, any>>} rows
   */
  function scheduleTopIssuesWarmup(rows) {
    if (disposed) {
      return;
    }
    /** @type {number[]} */
    const topNums = [];
    for (const row of rows) {
      const num = row?.number;
      if (
        typeof num === "number" &&
        Number.isSafeInteger(num) &&
        num >= 1 &&
        num !== currentIssueNumber &&
        !topNums.includes(num)
      ) {
        topNums.push(num);
        if (topNums.length >= ISSUE_PREFETCH_TOP_ROWS) {
          break;
        }
      }
    }
    if (topNums.length === 0) {
      return;
    }
    const key = topNums.join(",");
    if (key === topWarmKey) {
      return;
    }
    topWarmKey = key;
    cancelTopWarmup?.();
    cancelTopWarmup = null;

    const run = async (/** @type {AbortSignal | undefined} */ warmSignal) => {
      if (disposed || warmSignal?.aborted) {
        return;
      }
      if (!panelShown) {
        controller.prefetchVisible(topNums);
      }
      for (const num of topNums) {
        if (disposed || signal.aborted || warmSignal?.aborted) {
          return;
        }
        await prefetchIssueBundle(num, mb, warmSignal ?? signal);
      }
    };

    const warmup = warmupOf(mb);
    if (typeof warmup?.registerWarmup === "function") {
      cancelTopWarmup = warmup.registerWarmup("T2", "issues:top-rows", ({ signal: s }) => run(s), {
        scope: "panel:issues",
      });
    } else if (typeof mb.whenIdle === "function") {
      const ac = new AbortController();
      const cancelIdle = mb.whenIdle(
        () => {
          void run(ac.signal);
        },
        { timeout: 2000 },
      );
      cancelTopWarmup = () => {
        ac.abort();
        cancelIdle();
      };
    }
  }

  /** @param {EventTarget | null} target */
  function issueNumberFromRowTarget(target) {
    if (!target || typeof (/** @type {any} */ (target).closest) !== "function") {
      return null;
    }
    const row = /** @type {HTMLElement | null} */ (
      /** @type {Element} */ (target).closest("a.github-issues-row")
    );
    if (!row) {
      return null;
    }
    const num = Number(row.dataset?.issueNumber ?? row.getAttribute?.("data-issue-number"));
    return Number.isSafeInteger(num) && num >= 1 ? num : null;
  }

  /** @type {ReturnType<typeof setTimeout> | null} */
  let hoverPrefetchTimer = null;
  listEl.addEventListener(
    "pointerdown",
    (event) => {
      const num = issueNumberFromRowTarget(event.target);
      if (num === null) {
        return;
      }
      if (hoverPrefetchTimer !== null) {
        clearTimeout(hoverPrefetchTimer);
        hoverPrefetchTimer = null;
      }
      void prefetchIssueBundle(num, mb, signal);
      warmupOf(mb)?.pauseForNavigation?.("issue-row-intent");
    },
    { passive: true, signal },
  );
  listEl.addEventListener(
    "pointerover",
    (event) => {
      const num = issueNumberFromRowTarget(event.target);
      if (num === null) {
        return;
      }
      if (hoverPrefetchTimer !== null) {
        clearTimeout(hoverPrefetchTimer);
      }
      hoverPrefetchTimer = setTimeout(() => {
        hoverPrefetchTimer = null;
        if (!disposed) {
          void prefetchIssueBundle(num, mb, signal);
        }
      }, ISSUE_HOVER_PREFETCH_MS);
    },
    { passive: true, signal },
  );
  listEl.addEventListener(
    "pointerout",
    () => {
      if (hoverPrefetchTimer !== null) {
        clearTimeout(hoverPrefetchTimer);
        hoverPrefetchTimer = null;
      }
    },
    { passive: true, signal },
  );

  /**
   * Pick visible/nearby issue numbers first (current neighbors + top open rows) and hand
   * them to the debounced `issues-prefetch` lane.
   *
   * @param {ReadonlyArray<Record<string, any>>} rows
   */
  function queuePanelPrefetch(rows) {
    /** @type {number[]} */
    const ordered = [];
    if (currentIssueNumber !== null) {
      const idx = rows.findIndex((r) => r.number === currentIssueNumber);
      if (idx >= 0) {
        if (idx + 1 < rows.length && typeof rows[idx + 1]?.number === "number") {
          ordered.push(rows[idx + 1].number);
        }
        if (idx - 1 >= 0 && typeof rows[idx - 1]?.number === "number") {
          ordered.push(rows[idx - 1].number);
        }
      }
    }
    const visibleEls = listEl.querySelectorAll(".github-issues-row");
    const rootRect =
      typeof host.scrollRoot?.getBoundingClientRect === "function"
        ? host.scrollRoot.getBoundingClientRect()
        : null;
    if (rootRect && rootRect.height > 0) {
      for (const node of visibleEls) {
        if (typeof node.getBoundingClientRect !== "function") {
          continue;
        }
        const rect = node.getBoundingClientRect();
        if (rect.bottom >= rootRect.top && rect.top <= rootRect.bottom) {
          const num = Number(node.getAttribute("data-issue-number"));
          if (Number.isSafeInteger(num) && num >= 1) {
            ordered.push(num);
          }
        }
      }
    }
    for (const row of rows.slice(0, ISSUE_PREFETCH_TOP_ROWS)) {
      if (typeof row?.number === "number") {
        ordered.push(row.number);
      }
    }
    controller.prefetchVisible(ordered);
  }

  if (host.scrollRoot && typeof host.scrollRoot.addEventListener === "function") {
    host.scrollRoot.addEventListener(
      "scroll",
      () => {
        if (panelShown && !disposed) {
          const rows = controller.rows();
          if (rows.length > 0) {
            queuePanelPrefetch(rows);
          }
        }
      },
      { passive: true, signal },
    );
  }

  const unsub = controller.subscribe(renderPanel);

  /** Defer hidden startup until Overview's primary fetch settles (bounded fallback). */
  let startScheduled = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let deferredStartTimer = null;
  /** @type {Promise<void> | null} */
  let initialStartPromise = null;

  function ensureStarted() {
    if (startScheduled || disposed) {
      return initialStartPromise ?? Promise.resolve();
    }
    startScheduled = true;
    if (deferredStartTimer !== null) {
      clearTimeout(deferredStartTimer);
      deferredStartTimer = null;
    }
    const warmup = warmupOf(mb);
    const startGen = panelShown ? warmup?.generation?.() : undefined;
    initialStartPromise = Promise.resolve(controller.start({ shown: panelShown }))
      .then(() => undefined)
      .finally(() => {
        if (panelShown && !disposed) {
          resumeWarmupIfCurrent(warmup, startGen);
        }
      });
    return initialStartPromise;
  }

  const pathname = typeof window !== "undefined" ? (window.location?.pathname ?? "") : "";
  if (!shouldDeferHiddenIssuesStart(pathname, panelShown, currentIssueNumber, mb.objects ?? null)) {
    ensureStarted();
  } else {
    window.addEventListener("metabrowser:overview-primary-settled", ensureStarted, {
      once: true,
      signal,
    });
    deferredStartTimer = setTimeout(ensureStarted, HIDDEN_START_FALLBACK_MS);
  }

  const session = { controller, ensureStarted };
  setActiveIssuesPanel(session);
  renderPanel();

  const ageTimer = window.setInterval(retellVisibleAges, AGE_RETELL_MS);

  /** @param {number} nextIdx */
  function focusIndex(nextIdx) {
    if (paintedOrder.length === 0) {
      return false;
    }
    const clamped = Math.max(0, Math.min(paintedOrder.length - 1, nextIdx));
    focusedIndex = clamped;
    syncSelectionMarks();
    const target = painted.get(paintedOrder[clamped])?.link;
    if (target) {
      target.focus();
      return true;
    }
    return false;
  }

  return Object.freeze({
    currentFilter: () => controller.query().state,
    whenReady: () => initialStartPromise ?? Promise.resolve(),
    /** @param {boolean} shown */
    setShown(shown) {
      const warmup = warmupOf(mb);
      const showGen = shown === true ? warmup?.generation?.() : undefined;
      const wasShown = panelShown;
      panelShown = shown === true;
      /** @type {Promise<void> | undefined} */
      let readyPromise;
      if (panelShown) {
        readyPromise = ensureStarted();
        retellVisibleAges();
      }
      controller.setShown(panelShown);
      operationalStatus?.update(panelShown ? controller.model().operation : null);
      if (panelShown) {
        if (!wasShown) {
          scrollSentinel.sync();
        }
        if (scrollPendingOnShow && currentIssueNumber !== null) {
          const rec = painted.get(currentIssueNumber);
          if (rec) {
            scrollPendingOnShow = false;
            scrollRowIntoView(rec.link);
          }
        }
        const rows = controller.rows();
        if (rows.length > 0) {
          queuePanelPrefetch(rows);
        }
        void Promise.resolve(readyPromise).finally(() => {
          if (panelShown && !disposed) {
            resumeWarmupIfCurrent(warmup, showGen);
          }
        });
      }
      return readyPromise;
    },
    /** @param {number | null} number @param {{preserveScroll?: boolean, again?: boolean}} [options] */
    setCurrent(number, options = {}) {
      if (number === null) {
        cancelPendingReveal();
        scrollPendingOnShow = false;
        if (currentIssueNumber === null) {
          return;
        }
        currentIssueNumber = null;
        syncSelectionMarks();
        return;
      }
      const again = options.again === true;
      const preserveScroll = options.preserveScroll === true;
      if (currentIssueNumber === number && !again) {
        if (preserveScroll) {
          scrollPendingOnShow = false;
          if (pendingReveal?.number === number) {
            cancelPendingReveal();
            revealCurrentIfPresent({ scroll: false });
          }
        } else if (pendingReveal !== null) {
          ensureStarted();
          continuePendingReveal(controller.model());
        }
        return;
      }
      currentIssueNumber = number;
      ensureStarted();
      cancelPendingReveal();
      scrollPendingOnShow = false;
      if (preserveScroll) {
        revealCurrentIfPresent({ scroll: false });
        return;
      }
      pendingReveal = { number, switchedFilter: false };
      if (revealCurrentIfPresent({ scroll: true })) {
        return;
      }
      continuePendingReveal(controller.model());
    },
    /** @param {string} state */
    setFilter(state) {
      if (state === "open" || state === "closed" || state === "all") {
        cancelPendingReveal();
        scrollPendingOnShow = false;
        controller.setFilter(state, { fromAddress: true });
      }
    },
    home() {
      cancelPendingReveal();
      scrollPendingOnShow = false;
      currentIssueNumber = null;
      focusedIndex = 0;
      if (controller.query().state !== "open") {
        controller.setFilter("open", { fromAddress: true });
      } else {
        syncSelectionMarks();
      }
    },
    /** @param {-1 | 1} delta */
    move(delta) {
      return focusIndex(focusedIndex + delta);
    },
    /** @param {"first" | "last"} end */
    edge(end) {
      return focusIndex(end === "first" ? 0 : paintedOrder.length - 1);
    },
    activateRow() {
      const chosenNum = paintedOrder[focusedIndex];
      if (typeof chosenNum === "number") {
        openIssueRow(chosenNum);
        return true;
      }
      return false;
    },
    released() {},
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      cancelPendingReveal();
      listening.abort();
      window.clearInterval(ageTimer);
      if (deferredStartTimer !== null) {
        clearTimeout(deferredStartTimer);
        deferredStartTimer = null;
      }
      if (hoverPrefetchTimer !== null) {
        clearTimeout(hoverPrefetchTimer);
        hoverPrefetchTimer = null;
      }
      cancelTopWarmup?.();
      cancelTopWarmup = null;
      unsubSavedWarm?.();
      warmupOf(mb)?.cancelScope?.("panel:issues");
      unbindFilters?.();
      unbindFilters = null;
      filtersEl?.remove?.();
      filtersEl = null;
      unsub();
      releaseRefresh?.();
      releaseTip?.();
      releaseHealth?.();
      operationalStatus?.dispose();
      painted.clear();
      paintedOrder = [];
      if (activeIssuesPanel === session) {
        setActiveIssuesPanel(null);
      }
      controller.dispose();
    },
  });
}
