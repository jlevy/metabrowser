// The session list: every session of a home's folder, filtered, sorted, and paged.
//
// A folder view the plugin offers beside the agents home (manifest.toml). The data is the
// `sessions` route, one page at a time, so a list of tens of thousands of sessions costs one
// page of rows. What a person can change is the state machine in `session-list-state.js`,
// which this file only paints and feeds; a row opens the session's file through the SDK's
// navigation.

import { progressView } from "./home-model.js";
import {
  browserClock,
  createPoller,
  isRetryable,
  PROGRESS_POLL_MS,
  progressRun,
} from "./poller.js";
import {
  initialState,
  ORIGINS,
  PAGE_SIZE,
  pageOf,
  queryOf,
  STATUSES,
  toggleOrigin,
  toggleStatus,
  WINDOWS,
  withFilter,
  withPage,
  withSort,
} from "./session-list-state.js";
import { COLUMNS, sessionTableHtml } from "./session-rows.js";
import {
  AGENTS,
  agentLabel,
  createWatchLease,
  ensureViewStyles,
  folderParam,
  openSessionLink,
  refusal,
} from "./support.js";

/** @typedef {import("./session-rows.js").SessionRow} SessionRow */
/** @typedef {import("./session-list-state.js").ListState} ListState */

/**
 * @typedef {object} ListAnswer
 * @property {number} now
 * @property {number} total
 * @property {number} available
 * @property {{size_bytes: number, running: number}} totals
 * @property {{agent: Record<string, number>, origin: Record<string, number>, status: Record<string, number>, project: ReadonlyArray<[string, number]>, model: ReadonlyArray<[string, number]>}} facets
 * @property {import("./home-model.js").Progress} progress
 * @property {ReadonlyArray<SessionRow>} sessions
 */

/** The date windows' labels, in order. */
const WINDOW_LABELS = Object.freeze({
  all: "Any time",
  day: "Last day",
  week: "Last week",
  month: "Last month",
});

let nextMenuSeq = 0;

/** @param {MetabrowserPublicSdk} mb */
export function createSessionListView(mb) {
  return Object.freeze({
    /** @param {HTMLElement} container @param {{path?: string}} ctx */
    render: (container, ctx) => mountSessionList(container, ctx, mb),
  });
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string}} ctx
 * @param {MetabrowserPublicSdk} mb
 */
export function mountSessionList(container, ctx, mb) {
  const folder = folderParam(ctx.path);
  const clock = browserClock();
  const menuSeq = ++nextMenuSeq;
  const fc = mb.filterControls;
  /** @type {ListState} */
  let state = initialState();
  /** @type {ListAnswer | null} */
  let answer = null;
  /** @type {AbortController | null} */
  let flight = null;
  let generation = 0;
  let disposed = false;
  /** @type {string | null} */
  let openMenu = null;
  /** @type {string | null} */
  let failure = null;
  /** @type {(() => void) | null} */
  let unbindFilters = null;

  container.replaceChildren();
  const root = document.createElement("div");
  root.className = "agents-list";
  root.innerHTML =
    '<div class="agents-filters"></div>' +
    '<div class="notice" data-severity="error" role="alert" hidden></div>' +
    '<div class="agents-list-summary" role="status"></div>' +
    '<div class="agents-loading mb-delayed-loading" aria-hidden="true"></div>' +
    '<div class="agents-table-wrap" role="region" aria-label="Sessions" tabindex="0" hidden></div>' +
    '<nav class="agents-pager" aria-label="Pages" hidden></nav>';
  container.append(root);
  const filtersEl = /** @type {HTMLElement} */ (root.querySelector(".agents-filters"));
  const failureEl = /** @type {HTMLElement} */ (root.querySelector(".notice"));
  const summaryEl = /** @type {HTMLElement} */ (root.querySelector(".agents-list-summary"));
  const tableEl = /** @type {HTMLElement} */ (root.querySelector(".agents-table-wrap"));
  const pagerEl = /** @type {HTMLElement} */ (root.querySelector(".agents-pager"));
  const summaryPending = mb.createLoadingProgress("missing", "Looking for sessions");
  const summaryCount = document.createElement("span");

  /** @param {Record<string, number> | undefined} counts @param {string} value */
  const countOf = (counts, value) => counts?.[value];

  function paintFilters() {
    if (!fc) {
      return;
    }
    const facets = answer?.facets;
    const facetAgents = facets?.agent;
    const visibleAgents = facetAgents
      ? AGENTS.filter((agent) => (facetAgents[agent] ?? 0) > 0 || state.agent === agent)
      : AGENTS;
    const agentOptions = [
      { value: "all", label: "Any agent" },
      ...(visibleAgents.length > 0 ? visibleAgents : AGENTS).map((agent) => ({
        value: agent,
        label: agentLabel(agent),
        count: countOf(facetAgents, agent),
      })),
    ];
    const originOptions = ORIGINS.map((origin) => ({
      value: origin,
      label: origin,
      count: countOf(facets?.origin, origin),
    }));
    const statusOptions = STATUSES.map((status) => ({
      value: status,
      label: status,
      count: countOf(facets?.status, status),
    }));
    const windowOptions = Object.keys(WINDOWS).map((key) => ({
      value: key,
      label: /** @type {Record<string, string>} */ (WINDOW_LABELS)[key],
    }));
    const named = (/** @type {ReadonlyArray<[string, number]> | undefined} */ pairs) =>
      (pairs ?? []).map(([name, count]) => ({ value: name, label: name, count }));
    const restore = fc.keepFocus(filtersEl);
    unbindFilters?.();
    filtersEl.innerHTML =
      fc.groupHtml({
        key: "agent",
        select: "one",
        layout: "joined",
        label: "Agent",
        options: agentOptions,
        value: state.agent ?? "all",
      }) +
      fc.groupHtml({
        key: "origin",
        select: "many",
        layout: "wrap",
        label: "Origin",
        options: originOptions,
        value: [...state.origins],
      }) +
      fc.groupHtml({
        key: "status",
        select: "many",
        layout: "wrap",
        label: "Status",
        options: statusOptions,
        value: [...state.statuses],
      }) +
      fc.groupHtml({
        key: "window",
        select: "one",
        layout: "joined",
        label: "Started",
        options: windowOptions,
        value: state.window,
      }) +
      fc.menuGroupHtml({
        key: "project",
        select: "one",
        label: "Project",
        options: named(facets?.project),
        value: state.project ?? "all",
        anyLabel: "Any project",
        anyValue: "all",
        open: openMenu === "project",
        menuId: `agents-project-menu-${menuSeq}`,
      }) +
      fc.menuGroupHtml({
        key: "model",
        select: "one",
        label: "Model",
        options: named(facets?.model),
        value: state.model ?? "all",
        anyLabel: "Any model",
        anyValue: "all",
        open: openMenu === "model",
        menuId: `agents-model-menu-${menuSeq}`,
      });
    unbindFilters = fc.bind(filtersEl, {
      onChange(key, value) {
        if (key === "agent") {
          change(withFilter(state, { agent: value === "all" ? null : value }));
        } else if (key === "origin") {
          change(toggleOrigin(state, value));
        } else if (key === "status") {
          change(toggleStatus(state, value));
        } else if (key === "window") {
          change(withFilter(state, { window: /** @type {keyof typeof WINDOWS} */ (value) }));
        }
      },
      onMenuToggle(key, open) {
        openMenu = open ? key : null;
        paintFilters();
      },
      onMenuPick(key, value) {
        openMenu = null;
        const picked = value === null || value === "all" ? null : value;
        change(withFilter(state, key === "project" ? { project: picked } : { model: picked }));
      },
    });
    restore();
  }

  function paintRows() {
    if (!answer) {
      return;
    }
    const page = pageOf(state, answer);
    const progress = progressView(answer.progress, mb.formatInteger);
    if (answer.total === 0 && answer.available === 0 && !answer.progress.complete) {
      if (answer.progress.total > 0) {
        mb.renderIndexProgress(summaryCount, {
          label: progress.ariaLabel || "Indexing session details",
          count: progress.done ?? 0,
          total: answer.progress.total,
          unit: "session",
          verb: "checked",
          showUnit: true,
        });
        if (summaryCount.parentNode !== summaryEl) {
          summaryEl.replaceChildren(summaryCount);
        }
      } else {
        if (
          progress.ariaLabel &&
          summaryPending.getAttribute("aria-label") !== progress.ariaLabel
        ) {
          summaryPending.setAttribute("aria-label", progress.ariaLabel);
        }
        if (summaryPending.parentNode !== summaryEl) {
          summaryEl.replaceChildren(summaryPending);
        }
      }
    } else {
      summaryEl.textContent =
        answer.total === 0
          ? "No sessions match."
          : `${mb.formatInteger(page.first)} to ${mb.formatInteger(page.last)} of ${mb.formatInteger(page.total)} sessions` +
            (answer.totals.running > 0
              ? `, ${mb.formatInteger(answer.totals.running)} running`
              : "") +
            `, ${mb.formatSize(answer.totals.size_bytes)}` +
            (answer.progress.complete || !progress.text ? "" : `. ${progress.text}.`);
    }
    tableEl.innerHTML = sessionTableHtml(mb, answer.sessions, {
      columns: COLUMNS.map((column) => column.id),
      now: answer.now,
      sorting: { sort: state.sort, order: state.order },
      caption: "Sessions",
      empty: "No sessions match these filters.",
    });
    pagerEl.hidden = !(page.hasPrevious || page.hasNext);
    pagerEl.innerHTML =
      `<button type="button" class="btn" data-agents-page="previous"${page.hasPrevious ? "" : " disabled"}>Previous</button>` +
      `<button type="button" class="btn" data-agents-page="next"${page.hasNext ? "" : " disabled"}>Next</button>`;
    tableEl.hidden = false;
    root.querySelector(".agents-loading")?.remove();
  }

  function paintFailure() {
    failureEl.hidden = failure === null;
    failureEl.textContent = failure ?? "";
    root.querySelector(".agents-loading")?.remove();
  }

  /**
   * Load the page `state` names; a newer request replaces one still in flight, and the
   * replaced one answers `null`. A failure is shown and thrown, for the poll to back off.
   */
  async function load() {
    if (disposed) {
      return null;
    }
    flight?.abort();
    const mine = new AbortController();
    flight = mine;
    const token = ++generation;
    try {
      const fetched = await mb.fetchPluginData(
        "agents",
        "sessions",
        queryOf(state, folder, Date.now() / 1000),
        { signal: mine.signal },
      );
      if (disposed || token !== generation) {
        return null;
      }
      const loaded = /** @type {ListAnswer} */ (/** @type {unknown} */ (fetched));
      if (loaded.sessions.length === 0 && state.offset > 0) {
        if (loaded.total > 0) {
          const clampedOffset = Math.floor((loaded.total - 1) / PAGE_SIZE) * PAGE_SIZE;
          if (clampedOffset !== state.offset) {
            state = { ...state, offset: clampedOffset };
            return load();
          }
        } else {
          state = { ...state, offset: 0 };
        }
      }
      answer = loaded;
      failure = null;
      failureEl.hidden = true;
      paintFilters();
      paintRows();
      return answer;
    } catch (error) {
      if (disposed || mine.signal.aborted || token !== generation) {
        return null;
      }
      failure = refusal(error).message;
      paintFailure();
      throw error;
    }
  }

  /** @param {ListState} next */
  function change(next) {
    if (next === state) {
      return;
    }
    state = next;
    // A failed load is on screen; the poll below retries it, and a person's next change
    // asks again.
    void settle(load());
  }

  /**
   * Start the poll for what a load left unsettled: a failure, or a summary not complete.
   *
   * @param {Promise<ListAnswer | null>} loading
   */
  async function settle(loading) {
    try {
      const loaded = await loading;
      if (loaded && !loaded.progress.complete) {
        startRetry();
      }
    } catch (error) {
      if (isRetryable(error)) {
        startRetry();
      }
    }
  }

  /** Keep asking, with backing off. */
  function startRetry() {
    if (!disposed && !progressPoll.state().running) {
      progressPoll.start();
    }
  }

  const isVisible = () => clock.isVisible() && mb.viewState.isActive(container);
  /** @param {() => void} listener */
  function subscribeVisibility(listener) {
    const stopPage = clock.subscribeVisibility(listener);
    const stopView = mb.viewState.subscribeActive(container, listener);
    return () => {
      stopPage();
      stopView();
    };
  }

  const progressPoll = createPoller({
    ...clock,
    isVisible,
    subscribeVisibility,
    intervalMs: PROGRESS_POLL_MS,
    run: progressRun(() => load()),
  });

  const watchLease = createWatchLease(
    { scope: "home", folder },
    { isVisible, subscribeVisibility },
  );
  const unsubEvents = mb.subscribePluginEvents?.("agents", "update", (payload) => {
    if (disposed || !isVisible()) {
      return;
    }
    const detail =
      /** @type {{folder?: unknown, catalog_changed?: unknown, live_changed?: unknown}} */ (
        payload ?? {}
      );
    if (typeof detail.folder === "string" && detail.folder !== folder) {
      return;
    }
    if (detail.catalog_changed === true || detail.live_changed === true) {
      progressPoll.nudge();
    }
  });

  /** @param {MouseEvent} event */
  function onClick(event) {
    if (openSessionLink(mb, event, container)) {
      return;
    }
    const target = /** @type {Element | null} */ (event.target);
    const sort = target?.closest?.("[data-agents-sort]")?.getAttribute("data-agents-sort");
    if (sort) {
      change(withSort(state, sort));
      return;
    }
    const direction = target?.closest?.("[data-agents-page]")?.getAttribute("data-agents-page");
    if (direction === "previous" || direction === "next") {
      change(withPage(state, direction, answer ?? undefined));
      root.scrollIntoView?.({ block: "start" });
    }
  }
  container.addEventListener("click", onClick);

  const ready = (async () => {
    await ensureViewStyles();
    if (disposed) {
      return;
    }
    paintFilters();
    // A first load that fails has its error on screen and is asked again by the poll.
    await settle(load());
  })();

  return Object.freeze({
    ready,
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      watchLease.dispose();
      unsubEvents?.();
      flight?.abort();
      progressPoll.dispose();
      unbindFilters?.();
      container.removeEventListener("click", onClick);
      container.replaceChildren();
    },
  });
}
