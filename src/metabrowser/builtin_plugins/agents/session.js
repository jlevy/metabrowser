// The Session view opens a recognized transcript as a Conversation, with an Events view.
//
// A view of an `agent-log` file (Claude Code, Codex, or Antigravity JSONL transcript,
// plain or compressed) and of an `agent-thread` file (a Gemini CLI single-document JSON chat).
// The data comes from the `session`, `conversation`, and `records` routes by the file's own
// path, so a command line reaches the same answers with `metab --api`.
//
// A file that is in no agent home (an exported transcript, or one from a Git revision) has
// no session in the catalog. The page then falls back to the plain Log view when available.
// While a home's first pass has not listed its sessions, `session` answers `catalog_incomplete`,
// and the page shows a shape-only progress placeholder until the answer arrives.

import { durationText, progressView } from "./home-model.js";
import {
  browserClock,
  createCoalescedRefresh,
  createPoller,
  PROGRESS_POLL_MS,
  retrying,
} from "./poller.js";
import { statusBadge } from "./session-rows.js";
import {
  agentLabel,
  createWatchLease,
  ensureConversationStyles,
  ensureViewStyles,
  fetchSessionConditional,
  joinGroups,
  openSessionLink,
  readConversation,
  refusal,
  sessionFile,
  sessionLinkHtml,
  titleOf,
} from "./support.js";

/** The event kinds, as kinds.py names them, for the filter and the badges. */
export const KINDS = Object.freeze([
  "prompt",
  "text",
  "thinking",
  "tool-call",
  "tool-result",
  "metering",
  "control",
  "context",
  "error",
  "unknown",
]);

/**
 * The events one request asks for. The route's own bounds are `RECORDS_DEFAULT` and
 * `RECORDS_MAX`; a page that adds rows on request needs no more than the default.
 */
export const EVENTS_PAGE = 200;

/** The route's refusal that means the catalog has not listed its sessions yet: ask again. */
export const CATALOG_INCOMPLETE = "catalog_incomplete";

/** Minimum interval between push-driven `/api/plugin/agents/session` header revalidations
 * while a transcript is actively streaming (measured on a 200-child Antigravity session
 * whose header payload is ~110 KB; coalesces 1 Hz `file_changed` bursts into at most one
 * conditional `If-None-Match` refresh every 3 s plus one trailing refresh once writes pause). */
export const HEADER_REFRESH_COOLDOWN_MS = 3_000;

/**
 * Measured catalog progress text while waiting for the catalog's first pass, or `""` when
 * no factual count exists yet (the view renders a shape placeholder instead of status prose).
 *
 * @param {import("./home-model.js").Progress | null} progress
 * @param {(value: number) => string} formatInteger
 * @returns {string}
 */
export function waitingText(progress, formatInteger) {
  return progress ? progressView(progress, formatInteger).text : "";
}

/**
 * What the page says about the events it showed, which is a sentence only when there is
 * something to say: that none match (said only when the scan reached the session's end),
 * that none matched yet, or that the scan's bound stopped it. An empty string says
 * nothing.
 *
 * @param {{shown: number, nextCursor: number | null, truncated: boolean}} page
 * @returns {{notice: string, note: string}} `notice` stands for an empty list; `note`
 *   follows a list that has rows.
 */
export function eventsSaid(page) {
  if (page.shown === 0) {
    if (page.truncated) {
      return {
        notice: "No events matched in the part of the session that could be searched.",
        note: "",
      };
    }
    return {
      notice: page.nextCursor === null ? "No events match." : "No events matched yet.",
      note: "",
    };
  }
  return {
    notice: "",
    note: page.truncated
      ? "Showing the first events the scan reached; the rest of this session is not searched."
      : "",
  };
}

/** The route's refusals that mean the file is simply not a catalogued session. */
const NOT_A_SESSION = Object.freeze([
  "no_agent_homes",
  "session_not_found",
  "unsupported_source",
  "not_found",
]);

let nextMenuId = 0;
let sessionModeNumber = 0;

/**
 * @typedef {import("./session-rows.js").SessionRow & {
 *   git_branch: string | null, parent_id: string | null, replayed_records: number,
 *   records: number | null, child_ids: ReadonlyArray<string>, summarized: boolean,
 *   ended_at: number | null
 * }} SessionDetail
 */

/**
 * @typedef {object} EventRow
 * @property {string} locator
 * @property {number | null} timestamp
 * @property {string} kind
 * @property {string | null} tool_name
 * @property {string | null} tool_family
 * @property {string} summary
 * @property {boolean} replay
 */

/**
 * @param {MetabrowserPublicSdk} mb
 * @param {{withHeader: boolean}} options `false` for a Log view that shows the events alone.
 */
export function createSessionView(mb, options) {
  return Object.freeze({
    /** @param {HTMLElement} container @param {{path?: string, raw?: unknown, kind?: string}} ctx */
    render: (container, ctx) => mountSession(container, ctx, mb, options.withHeader),
  });
}

/**
 * One event: its kind's badge, the tool when it has one, and its summary.
 *
 * @param {MetabrowserPublicSdk} mb
 * @param {EventRow} event
 * @returns {string}
 */
export function eventHtml(mb, event) {
  const esc = (/** @type {string} */ value) => mb.escapeHtml(value);
  const kind = KINDS.includes(event.kind) ? event.kind : "unknown";
  const tool = event.tool_name
    ? `<span class="file-header-badge tool-${esc(event.tool_family ?? "other")}">${esc(event.tool_name)}</span>`
    : "";
  const when = event.timestamp === null ? "" : esc(mb.formatTimestamp(event.timestamp));
  return (
    `<li class="agents-event${event.replay ? " agents-event-replay" : ""}" data-kind="${esc(kind)}" data-locator="${esc(event.locator)}">` +
    `<span class="file-header-badge log-event-kind kind-${kind}">${esc(kind.replace("-", " "))}</span>` +
    tool +
    `<span class="agents-event-summary">${esc(event.summary)}</span>` +
    (event.replay ? '<span class="agents-muted">replayed</span>' : "") +
    `<span class="agents-event-time">${when}</span></li>`
  );
}

/**
 * @param {MetabrowserPublicSdk} mb
 * @param {SessionDetail} session
 * @param {{parent: SessionDetail | null, children: ReadonlyArray<SessionDetail>, children_total: number, now: number}} family
 */
function headerHtml(mb, session, family) {
  const esc = (/** @type {string} */ value) => mb.escapeHtml(value);
  const factHtml = (/** @type {string} */ label, /** @type {string} */ html) =>
    `<div class="agents-stat"><span class="agents-stat-label">${esc(label)}</span><span class="agents-stat-value">${html}</span></div>`;
  const fact = (/** @type {string} */ label, /** @type {string} */ value) =>
    factHtml(label, esc(value));
  const link = (/** @type {SessionDetail} */ other) =>
    `<li>${sessionLinkHtml(mb, titleOf(other), sessionFile(other))} <span class="agents-muted">${esc(other.status)}, ${esc(durationText(other.duration_seconds))}, ${esc(mb.formatSize(other.size_bytes))}</span></li>`;
  const relatives =
    (family.parent
      ? `<p class="agents-relatives"><span class="agents-stat-label">Parent</span> ${sessionLinkHtml(mb, titleOf(family.parent), sessionFile(family.parent))}</p>`
      : "") +
    (family.children.length > 0
      ? '<details class="agents-relatives agents-children-disclosure">' +
        '<summary class="section-disclosure-trigger disclosure-toggle agents-children-summary">' +
        '<span class="agents-stat-label">Children</span>' +
        `<span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">${esc(mb.formatInteger(family.children_total))}</span></span>` +
        "</summary>" +
        `<ul class="agents-children">${family.children.map(link).join("")}</ul>` +
        (family.children_total > family.children.length
          ? `<p class="agents-muted">and ${esc(mb.formatInteger(family.children_total - family.children.length))} more</p>`
          : "") +
        "</details>"
      : "");
  return (
    '<header class="agents-session-head page-header">' +
    `<h2 class="agents-title page-heading">${esc(titleOf(session))}</h2>` +
    `<p class="agents-session-line page-header-line"><span class="agents-agent">${esc(agentLabel(session.agent))}</span> ` +
    `<span class="file-header-badge ${statusBadge(session.status)}">${esc(session.status)}</span> ` +
    `<span class="agents-muted">${joinGroups(mb, [
      esc(session.origin),
      session.project ? esc(session.project) : "",
      session.git_branch ? esc(session.git_branch) : "",
    ])}</span></p>` +
    '<div class="agents-stats">' +
    fact("Models", session.models.join(", ") || "-") +
    fact("Started", session.started_at === null ? "-" : mb.formatTimestamp(session.started_at)) +
    factHtml(
      "Active",
      mb.ageLabelHtml(session.last_activity, { style: "relative", now: family.now }) || "-",
    ) +
    fact("Duration", durationText(session.duration_seconds)) +
    fact("Turns", session.turns == null ? "-" : mb.formatInteger(session.turns)) +
    fact(
      "Records",
      session.records == null
        ? "-"
        : mb.formatInteger(session.records) +
            (session.replayed_records > 0
              ? ` (${mb.formatInteger(session.replayed_records)} replayed)`
              : ""),
    ) +
    fact("Size", mb.formatSize(session.size_bytes)) +
    "</div>" +
    relatives +
    "</header>"
  );
}

/**
 * @param {HTMLElement} container
 * @param {{path?: string, raw?: unknown, kind?: string}} ctx
 * @param {MetabrowserPublicSdk} mb
 * @param {boolean} withHeader
 */
export function mountSession(container, ctx, mb, withHeader) {
  const path = ctx.path ?? "";
  const modeId = `agents-mode-${++sessionModeNumber}`;
  const controller = new AbortController();
  const openingController = new AbortController();
  const clock = browserClock();
  const menuId = `agents-kind-menu-${++nextMenuId}`;
  const fc = mb.filterControls;
  let disposed = false;
  let suspended = false;
  let fallbackActive = false;
  /** @type {(() => void) | null} */
  let fallbackDispose = null;
  /** @type {string | null} */
  let kind = null;
  let menuOpen = false;
  let cursor = 0;
  let generation = 0;
  /** @type {string | null} */
  let headerEtag = null;
  /** @type {AbortController | null} */
  let eventsFlight = null;
  /** @type {(() => void) | null} */
  let unbindFilter = null;
  /** @type {Awaited<ReturnType<typeof import("./conversation.js").mountConversation>> | null} */
  let conversation = null;
  let showConversation = false;
  let automaticConversation = false;
  let userSelectedMode = false;
  let conversationLoading = false;
  /** @type {Set<() => void>} */
  const visibilityListeners = new Set();

  // Session already has the file address. Fetch its first bounded conversation page in parallel
  // with the header and presentation assets so Conversation paints immediately when selected.
  // Retain the promise separately so `begin()` can inspect whether direct reading succeeded
  // during `CATALOG_INCOMPLETE` without re-passing it to `mountConversation`.
  const openingPagePromise =
    withHeader && path
      ? readConversation(mb, { path }, openingController.signal).catch(() => null)
      : undefined;
  let openingPage = openingPagePromise;
  if (withHeader && path) {
    void ensureConversationStyles(container.ownerDocument);
    void import("./conversation.js").catch(() => {});
  }

  container.replaceChildren();
  const root = document.createElement("div");
  root.className = "agents-session";
  root.innerHTML =
    '<div class="agents-session-header"></div>' +
    (withHeader
      ? '<div class="tab-bar agents-session-mode" role="tablist" aria-label="Session presentation" hidden>' +
        `<button id="${modeId}-conversation-tab" aria-controls="${modeId}-conversation" class="tab-btn" type="button" role="tab" aria-selected="false" tabindex="-1" data-agents-mode="conversation">Conversation</button>` +
        `<button id="${modeId}-events-tab" aria-controls="${modeId}-events" class="tab-btn active" type="button" role="tab" aria-selected="true" data-agents-mode="events">Events</button>` +
        "</div>"
      : "") +
    `<div class="agents-session-conversation page-reading-region" id="${modeId}-conversation" role="tabpanel" aria-labelledby="${modeId}-conversation-tab" hidden></div>` +
    `<div class="agents-session-events"${withHeader ? ` id="${modeId}-events" role="tabpanel" aria-labelledby="${modeId}-events-tab"` : ""}>` +
    '<div class="agents-event-filter"></div>' +
    '<div class="agents-loading mb-delayed-loading" aria-hidden="true"></div>' +
    '<p class="agents-empty" role="status" hidden></p>' +
    '<ol class="agents-events"></ol>' +
    '<p class="agents-muted agents-events-note" role="status" hidden></p>' +
    '<div class="agents-more" hidden></div></div>';
  container.append(root);
  const headerEl = /** @type {HTMLElement} */ (root.querySelector(".agents-session-header"));
  const filterEl = /** @type {HTMLElement} */ (root.querySelector(".agents-event-filter"));
  const notice = /** @type {HTMLElement} */ (root.querySelector(".agents-empty"));
  const list = /** @type {HTMLElement} */ (root.querySelector(".agents-events"));
  const more = /** @type {HTMLElement} */ (root.querySelector(".agents-more"));
  const modes = /** @type {HTMLElement | null} */ (root.querySelector(".agents-session-mode"));
  const conversationHost = /** @type {HTMLElement} */ (
    root.querySelector(".agents-session-conversation")
  );
  const eventsHost = /** @type {HTMLElement} */ (root.querySelector(".agents-session-events"));

  const noteEl = /** @type {HTMLElement} */ (root.querySelector(".agents-events-note"));
  const catalogPending = mb.createLoadingProgress("missing", "Reading the session catalog");
  const catalogCount = document.createElement("span");

  let hasMoreEvents = false;
  let loadingEvents = false;
  /** @type {string | null} */
  let loadMoreError = null;
  const moreSentinel = mb.mountInfiniteScrollSentinel(more, {
    label: "Loading more events",
    canLoadMore: () => hasMoreEvents && !showConversation,
    isLoading: () => loadingEvents,
    hasError: () => loadMoreError !== null,
    errorMessage: () => loadMoreError ?? "Could not read the next page.",
    onLoadMore: () => {
      if (!loadingEvents && hasMoreEvents) {
        return loadEvents();
      }
      return undefined;
    },
    onRetry: () => loadEvents(),
    signal: controller.signal,
  });

  /** A failed read, as the shell shows one: a notice with a severity, announced. @param {string} message */
  function showFailure(message) {
    root.querySelector(".agents-loading")?.remove();
    notice.hidden = false;
    notice.className = "notice";
    notice.setAttribute("data-severity", "error");
    notice.setAttribute("role", "alert");
    notice.textContent = message;
  }

  /**
   * A plain sentence in the same element a failure uses, which it must leave as it
   * found it: no severity and no alert role, or "No events match." would be announced as
   * an error.
   *
   * @param {string} message
   */
  function showMessage(message) {
    root.querySelector(".agents-loading")?.remove();
    notice.hidden = message === "";
    notice.className = "agents-empty";
    notice.removeAttribute("data-severity");
    notice.setAttribute("role", "status");
    notice.textContent = message;
  }

  /**
   * Show Case 2 breathing placeholder or measured count while waiting for the catalog's
   * first pass, keeping the progress node mounted across polls.
   *
   * @param {import("./home-model.js").Progress | null} progress
   */
  function showWaiting(progress) {
    root.querySelector(".agents-loading")?.remove();
    notice.hidden = false;
    notice.className = "agents-empty";
    notice.removeAttribute("data-severity");
    notice.setAttribute("role", "status");
    if (progress && progress.total > 0) {
      const view = progressView(progress, mb.formatInteger);
      mb.renderIndexProgress(catalogCount, {
        label: view.ariaLabel || "Reading the session catalog",
        count: view.done ?? 0,
        total: progress.total,
        unit: "session",
        verb: "checked",
        showUnit: true,
      });
      if (catalogCount.parentNode !== notice) {
        notice.replaceChildren(catalogCount);
      }
      return;
    }
    if (catalogPending.parentNode !== notice) {
      notice.replaceChildren(catalogPending);
    }
  }

  function paintFilter() {
    if (!fc) {
      return;
    }
    const restore = fc.keepFocus(filterEl);
    unbindFilter?.();
    filterEl.innerHTML = fc.menuGroupHtml({
      key: "kind",
      select: "one",
      label: "Event kind",
      options: KINDS.map((value) => ({ value, label: value.replace("-", " ") })),
      value: kind ?? "all",
      anyLabel: "Any kind",
      anyValue: "all",
      open: menuOpen,
      menuId,
    });
    unbindFilter = fc.bind(filterEl, {
      onMenuToggle(_key, open) {
        menuOpen = open;
        paintFilter();
      },
      onMenuPick(_key, value) {
        menuOpen = false;
        kind = value === null || value === "all" ? null : value;
        catalogWait.stop();
        cursor = 0;
        hasMoreEvents = false;
        loadMoreError = null;
        more.hidden = true;
        moreSentinel.sync();
        showMessage("");
        noteEl.hidden = true;
        noteEl.textContent = "";
        list.replaceChildren();
        void loadEvents().then((incomplete) => {
          if (incomplete && !disposed) {
            catalogWait.start();
          }
        });
        paintFilter();
      },
    });
    restore();
  }

  /**
   * Load the events from `cursor` on, adding them to the list.
   *
   * @returns {Promise<boolean>} True when the catalog has not listed the session yet, so
   *   the caller asks again.
   */
  async function loadEvents() {
    if (disposed || controller.signal.aborted) {
      return false;
    }
    eventsFlight?.abort();
    const flight = new AbortController();
    eventsFlight = flight;
    const token = ++generation;
    const mine = flight.signal;
    const isMorePage = cursor > 0;
    loadingEvents = true;
    loadMoreError = null;
    if (isMorePage) {
      more.hidden = false;
    }
    moreSentinel.sync();
    try {
      const answer =
        /** @type {{events: ReadonlyArray<EventRow>, next_cursor: number | null, truncated: boolean}} */ (
          /** @type {unknown} */ (
            await mb.fetchPluginData(
              "agents",
              "records",
              { path, limit: EVENTS_PAGE, cursor, ...(kind ? { kind } : {}) },
              { signal: mine },
            )
          )
        );
      if (disposed || token !== generation) {
        return false;
      }
      loadingEvents = false;
      root.querySelector(".agents-loading")?.remove();
      list.insertAdjacentHTML("beforeend", answer.events.map((e) => eventHtml(mb, e)).join(""));
      cursor = answer.next_cursor ?? cursor;
      hasMoreEvents = answer.next_cursor !== null;
      more.hidden = !hasMoreEvents;
      moreSentinel.sync();
      const said = eventsSaid({
        shown: list.childElementCount,
        nextCursor: answer.next_cursor,
        truncated: answer.truncated === true,
      });
      showMessage(said.notice);
      noteEl.hidden = said.note === "";
      noteEl.textContent = said.note;
      return false;
    } catch (error) {
      if (disposed || mine.aborted || controller.signal.aborted || token !== generation) {
        return false;
      }
      loadingEvents = false;
      const failed = refusal(error);
      if (failed.code === CATALOG_INCOMPLETE) {
        if (isMorePage) {
          loadMoreError = failed.message || "The session catalog is still updating.";
          more.hidden = false;
        }
        moreSentinel.sync();
        showWaiting(failed.progress);
        return true;
      }
      root.querySelector(".agents-loading")?.remove();
      if (isMorePage) {
        loadMoreError = failed.message;
        more.hidden = false;
        moreSentinel.sync();
      } else {
        hasMoreEvents = false;
        more.hidden = true;
        moreSentinel.sync();
        showFailure(failed.message);
      }
      return false;
    }
  }

  function hideConversationForStatus() {
    conversation?.dispose();
    conversation = null;
    showConversation = false;
    root.classList?.remove("agents-session-reading-conversation");
    conversationHost.hidden = true;
    eventsHost.hidden = false;
    modes?.setAttribute("hidden", "");
  }

  /**
   * The file is no session of a catalog: show the plain Log an agent-log file has, or say so.
   *
   * @param {string} message
   */
  async function fallback(message) {
    fallbackActive = true;
    openingController.abort();
    watchLease?.dispose();
    headerRefresh.dispose();
    hideConversationForStatus();
    const raw = ctx.raw;
    if (
      raw &&
      typeof raw === "object" &&
      "projection_limited" in raw &&
      raw.projection_limited === true
    ) {
      const hasTail =
        "views" in raw &&
        Array.isArray(raw.views) &&
        raw.views.some((view) => view && typeof view === "object" && view.id === "tail");
      showMessage(
        hasTail
          ? "This file is not in a supported agent home. Open Tail to read recent lines."
          : message,
      );
      return;
    }
    const view = ctx.kind === "agent-log" ? mb.getRegisteredView("agent-log", "log") : null;
    if (view) {
      container.replaceChildren();
      fallbackDispose = () => view.dispose?.(container);
      await view.render(container, ctx);
      return;
    }
    showMessage(message);
  }

  /**
   * Paint the session header while preserving an expanded children `<details>` disclosure.
   *
   * @param {{session: SessionDetail, parent: SessionDetail | null, children: ReadonlyArray<SessionDetail>, children_total: number, now: number}} answer
   */
  function paintHeader(answer) {
    const childrenWasOpen = Boolean(
      headerEl.querySelector("details.agents-children-disclosure[open]"),
    );
    headerEl.innerHTML = headerHtml(mb, answer.session, answer);
    if (childrenWasOpen) {
      headerEl.querySelector("details.agents-children-disclosure")?.setAttribute("open", "");
    }
  }

  let headerShown = false;
  let filterPainted = false;

  function beginEvents() {
    if (!filterPainted) {
      filterPainted = true;
      paintFilter();
    }
    return loadEvents();
  }

  /** @param {boolean} show @param {boolean} [automatic] */
  async function selectMode(show, automatic = false) {
    if (disposed || fallbackActive) {
      return;
    }
    showConversation = show;
    automaticConversation = automatic;
    root.classList?.toggle("agents-session-reading-conversation", show);
    conversationHost.hidden = !show;
    eventsHost.hidden = show;
    for (const btn of modes?.querySelectorAll?.("button") ?? []) {
      const selected = (btn.dataset.agentsMode === "conversation") === show;
      btn.classList?.toggle("active", selected);
      btn.setAttribute("aria-selected", String(selected));
      btn.tabIndex = selected ? 0 : -1;
    }
    conversation?.setShown(show);
    moreSentinel.sync();
    if (!show) {
      if (!filterPainted && (await beginEvents())) {
        catalogWait.start();
      }
      return;
    }
    if (conversation || conversationLoading) {
      return;
    }
    conversationLoading = true;
    conversationHost.replaceChildren(mb.createLoadingProgress("missing", "Opening conversation"));
    try {
      const { mountConversation } = await import("./conversation.js");
      if (disposed || fallbackActive) {
        return;
      }
      conversationHost.replaceChildren();
      const firstPage = openingPage;
      openingPage = undefined;
      const mounted = await mountConversation(
        conversationHost,
        container,
        mb,
        path,
        () => {
          if (
            !disposed &&
            !fallbackActive &&
            automaticConversation &&
            showConversation &&
            !userSelectedMode
          ) {
            void selectMode(false, true);
          }
        },
        firstPage,
      );
      if (disposed || fallbackActive) {
        mounted.dispose();
        return;
      }
      conversation = mounted;
      if (suspended) {
        conversation.suspend();
      }
      conversation.setShown(showConversation);
    } catch {
      if (!disposed && !fallbackActive) {
        if (automaticConversation && !userSelectedMode) {
          await selectMode(false, true);
        } else {
          conversationHost.textContent =
            "The Conversation view could not be loaded. Select Conversation to retry.";
        }
      }
    } finally {
      conversationLoading = false;
    }
  }

  /**
   * One attempt to show the session: its header, then Conversation (default) or Events.
   *
   * @param {AbortSignal} [pollSignal]
   * @returns {Promise<boolean>} True while the catalog has not listed the file's session,
   *   so the poll below asks again.
   */
  async function begin(pollSignal) {
    if (disposed || fallbackActive || controller.signal.aborted || pollSignal?.aborted) {
      return false;
    }
    const signal = pollSignal
      ? AbortSignal.any([controller.signal, pollSignal])
      : controller.signal;
    if (withHeader && !headerShown) {
      try {
        const res = await fetchSessionConditional(mb, path, { etag: headerEtag, signal });
        if (disposed || fallbackActive) {
          return false;
        }
        headerEtag = res.etag;
        if (!res.modified || !res.data) {
          return false;
        }
        const answer =
          /** @type {{session: SessionDetail, parent: SessionDetail | null, children: ReadonlyArray<SessionDetail>, children_total: number, now: number}} */ (
            res.data
          );
        paintHeader(answer);
        headerShown = true;
        headerRefresh.markFresh();
        modes?.removeAttribute("hidden");
        if (sessionFile(answer.session)) {
          if (!userSelectedMode && !showConversation) {
            await selectMode(true, true);
          }
          return false;
        }
        if (automaticConversation && showConversation && !userSelectedMode) {
          await selectMode(false, true);
          return false;
        }
      } catch (error) {
        if (disposed || fallbackActive || controller.signal.aborted || pollSignal?.aborted) {
          return false;
        }
        const failed = refusal(error);
        if (failed.code === CATALOG_INCOMPLETE) {
          const preview = openingPagePromise ? await openingPagePromise : null;
          if (disposed || fallbackActive || controller.signal.aborted || pollSignal?.aborted) {
            return false;
          }
          if (preview && preview.source.kind !== "unavailable") {
            modes?.removeAttribute("hidden");
            if (!userSelectedMode && !showConversation) {
              openingPage = Promise.resolve(preview);
              await selectMode(true, true);
            }
            return true;
          }
          // Direct conversation reading was not available (for example a compressed `.zst`
          // rollout waiting on the catalog's first pass): show the catalog progress row in
          // the visible host rather than a hidden slot or premature Retry screen.
          if (!userSelectedMode) {
            hideConversationForStatus();
          }
          if (!showConversation) {
            showWaiting(failed.progress);
          }
          return true;
        }
        if (failed.code && NOT_A_SESSION.includes(failed.code)) {
          await fallback("This file is not in an agent home, so there is no session to show.");
        } else {
          if (!headerShown) {
            hideConversationForStatus();
          }
          showFailure(failed.message);
        }
        return false;
      }
    }
    if (showConversation || filterPainted) {
      return false;
    }
    return beginEvents();
  }

  const isVisible = () => !suspended && clock.isVisible() && mb.viewState.isActive(container);
  /** @param {() => void} listener */
  function subscribeVisibility(listener) {
    const stopPage = clock.subscribeVisibility(listener);
    const stopView = mb.viewState.subscribeActive(container, listener);
    visibilityListeners.add(listener);
    return () => {
      stopPage();
      stopView();
      visibilityListeners.delete(listener);
    };
  }
  function notifyVisibility() {
    for (const listener of visibilityListeners) {
      listener();
    }
  }

  const catalogWait = createPoller({
    ...clock,
    isVisible,
    subscribeVisibility,
    intervalMs: PROGRESS_POLL_MS,
    run: retrying(begin),
  });

  const headerRefresh = createCoalescedRefresh({
    ...clock,
    cooldownMs: HEADER_REFRESH_COOLDOWN_MS,
    isVisible: () => !disposed && !fallbackActive && withHeader && headerShown && isVisible(),
    subscribeVisibility,
    run: async (signal) => {
      const res = await fetchSessionConditional(mb, path, { etag: headerEtag, signal });
      if (disposed || fallbackActive || signal.aborted) {
        return;
      }
      headerEtag = res.etag;
      if (res.modified && res.data) {
        const typed =
          /** @type {{session: SessionDetail, parent: SessionDetail | null, children: ReadonlyArray<SessionDetail>, children_total: number, now: number}} */ (
            res.data
          );
        paintHeader(typed);
      }
    },
  });

  const watchLease = path
    ? createWatchLease({ scope: "session", path }, { isVisible, subscribeVisibility })
    : null;
  const unsubEvents = mb.subscribePluginEvents?.("agents", "update", (payload) => {
    if (disposed || fallbackActive) {
      return;
    }
    const detail =
      /** @type {{path?: unknown, folder?: unknown, scope?: unknown, file_changed?: unknown, catalog_changed?: unknown, live_changed?: unknown}} */ (
        payload ?? {}
      );
    const scopeMatches =
      detail.scope === "session"
        ? detail.path === path
        : typeof detail.folder === "string" &&
          (detail.folder === "" || path === detail.folder || path.startsWith(`${detail.folder}/`));
    if (!scopeMatches) {
      return;
    }
    const relevant =
      detail.file_changed === true ||
      detail.catalog_changed === true ||
      detail.live_changed === true;
    if (!relevant) {
      return;
    }
    if (catalogWait.state().running) {
      if (isVisible()) {
        catalogWait.nudge();
      }
    } else if (withHeader && headerShown) {
      // Trigger even when temporarily hidden so `createCoalescedRefresh` records `pending`
      // and flushes once the tab becomes visible again without polling while hidden.
      headerRefresh.trigger();
    }
  });

  modes?.addEventListener("keydown", (event) => {
    if (fallbackActive) {
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
      return;
    }
    const key = event.key;
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(key)) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    userSelectedMode = true;
    void selectMode(key === "Home" || (key !== "End" && !showConversation));
    const selected = modes.querySelector("button.active");
    if (selected instanceof HTMLButtonElement) {
      selected.focus();
    }
  });

  const ready = (async () => {
    await ensureViewStyles();
    if (disposed) {
      return;
    }
    // Mount Conversation in parallel with `GET /api/plugin/agents/session` so first paint
    // never waits serially on the session header lookup. Non-session files cancel cleanly
    // in `fallback()`.
    const [incomplete] = await Promise.all([
      begin(),
      withHeader && path ? selectMode(true, true) : Promise.resolve(),
    ]);
    if (incomplete && !disposed && !fallbackActive) {
      catalogWait.start();
    }
  })();

  /** @param {MouseEvent} event */
  function onClick(event) {
    if (openSessionLink(mb, event, container)) {
      return;
    }
    if (fallbackActive) {
      return;
    }
    const target = /** @type {Element | null} */ (event.target);
    const mode = target?.closest?.("[data-agents-mode]");
    if (mode) {
      userSelectedMode = true;
      void selectMode(mode.getAttribute("data-agents-mode") === "conversation");
    }
  }
  container.addEventListener("click", onClick);

  return Object.freeze({
    ready,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      conversation?.suspend();
      notifyVisibility();
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      conversation?.resume();
      notifyVisibility();
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      openingController.abort();
      watchLease?.dispose();
      unsubEvents?.();
      headerRefresh.dispose();
      eventsFlight?.abort();
      controller.abort();
      catalogWait.dispose();
      unbindFilter?.();
      conversation?.dispose();
      fallbackDispose?.();
      container.removeEventListener("click", onClick);
      container.replaceChildren();
    },
  });
}
