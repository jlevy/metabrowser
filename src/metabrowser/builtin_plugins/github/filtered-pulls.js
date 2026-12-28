// The rows of the Pull requests page under a filter or an order of the reader's choice: a
// window of the saved list that the server answers, beside the list itself, which the
// Pulls tab's controller reads (pulls-panel.js).
//
// The answer speaks only for the rows saved when it was read. While the list is loading,
// is being read again, lacks a field, or cannot be reached, "none matches" says something
// of rows nobody has read. So the window keeps two things apart: when it is read again
// (`createFilteredPulls`), once for each change of the list and never because a read of its
// own ended, and what may be said of what it holds (`describeFilteredPulls`).

import { unavailableText } from "./copy.js";
import {
  describeListEmptyState,
  formatListQueryParams,
  hasActiveListFilters,
} from "./github-list-chrome.js";
import {
  catalogKey,
  describeOperationalStatus,
  isEnvelope,
  LAST_LOADED,
  pinChanged,
} from "./pulls-panel.js";

const PULLS_ROUTE = "/api/plugin/github/pulls";
/** Rows read at first, and by each Load more. */
const PAGE_ROWS = 100;
/** The most rows one read asks for, which `MAX_WINDOW` in pull_catalog.py bounds. */
export const MAX_READ_ROWS = 1000;

/**
 * What a list saved by an earlier version may lack, by the parameter that reads it, and for
 * a sort by its value (`unanswered` in catalog_query.py), in a reader's words.
 *
 * @type {Readonly<Record<string, string>>}
 */
export const UNREAD_FIELDS = Object.freeze({
  assignee: "assignees",
  milestone: "milestones",
  review: "review decisions",
  comments: "comment counts",
  reactions: "reaction counts",
});

/**
 * @typedef {import("./github-list-chrome.js").ListQueryState} ListQueryState
 * @typedef {import("./pulls-panel.js").PullsEnvelope} PullsEnvelope
 * @typedef {import("./pulls-panel.js").PullsResponse} PullsResponse
 *
 * The rows one answer began, with those of the pages after it: *answer* is the top page's
 * envelope, whose counts stand for all of them, and *next* reads on, null at the end.
 * @typedef {{
 *   answer: PullsEnvelope,
 *   rows: Record<string, any>[],
 *   next: string | null,
 * }} FilteredWindow
 *
 * What the page draws from. *answer* is null until the open query is answered, and *rows*
 * are then still those of the query before it.
 * @typedef {{
 *   query: ListQueryState,
 *   answer: PullsEnvelope | null,
 *   rows: Record<string, any>[],
 *   more: boolean,
 *   growing: boolean,
 *   reading: boolean,
 *   failure: string | null,
 * }} FilteredPulls
 *
 * How the list itself stands, as its controller says it (`listStatus` and `model`):
 * *state* is that of its last answer, or null before its first. *failing* is whether its
 * last refresh failed (`isFailing`), which *operation* need not say: over saved rows a
 * failure to reach GitHub is told in Cloud Status alone.
 * @typedef {{
 *   refreshing: boolean,
 *   failing: boolean,
 *   state: string | null,
 *   operation: MetabrowserOperationalStatus | null,
 *   empty: string | null,
 * }} ListStanding
 */

/** @param {ListQueryState} query @param {number} limit @param {string | null} after */
function windowRoute(query, limit, after) {
  return `${PULLS_ROUTE}?${formatListQueryParams("pull", query, { limit, after })}`;
}

/**
 * Whether *response* refuses a page because the list changed under its cursor.
 *
 * @param {PullsResponse} response
 */
function cursorPassed(response) {
  const body = /** @type {Record<string, unknown> | null} */ (
    response.body !== null && typeof response.body === "object" ? response.body : null
  );
  return response.status === 409 && body?.code === "catalog_stale";
}

/**
 * *held* with the rows of the page after it, or the window a top page begins. A page that
 * brings nothing new ends the rows, so reading on cannot repeat itself.
 *
 * @param {FilteredWindow | null} held
 * @param {PullsEnvelope} page
 * @returns {FilteredWindow}
 */
function joined(held, page) {
  const seen = new Set(held?.rows.map((row) => row.number));
  const fresh = page.rows.filter((row) => !seen.has(row.number));
  return {
    answer: held?.answer ?? page,
    rows: held === null ? fresh : [...held.rows, ...fresh],
    next: page.next_after === null || fresh.length === 0 ? null : String(page.next_after),
  };
}

/**
 * What a read that threw says. Nothing came back to one the browser could not send
 * (`TypeError`), or whose deadline passed. Any other had an answer, which was not the list.
 *
 * @param {unknown} error
 */
function thrownText(error) {
  const { name = "" } = /** @type {{name?: string}} */ (error ?? {});
  return ["TypeError", "TimeoutError"].includes(name)
    ? "The server did not answer."
    : unavailableText("The list");
}

/**
 * The window of the open query, and when it is read.
 *
 * A read begins only for a reader, who opened a query, wants more rows, or pressed Retry,
 * or for the list, whose `catalogKey` is no longer the one these rows were read under
 * (`follow`). One runs at a time, and what changed during one that is answered is read once
 * it ends. One that fails is followed by none: it waits for the reader, for the list to
 * move from where it is by then, or for a list that had stopped answering to answer again.
 *
 * @param {{
 *   read(route: string, signal: AbortSignal): Promise<PullsResponse>,
 *   changed(): void,
 * }} deps *changed* follows every change of `snapshot`.
 */
export function createFilteredPulls({ read, changed }) {
  /** @type {ListQueryState | null} */
  let query = null;
  /** @type {FilteredWindow | null} */
  let held = null;
  /** The rows on screen: the window's, or those of the query before it until it answers. */
  /** @type {Record<string, any>[]} */
  let rows = [];
  /** How many rows the reader has asked to see. */
  let wanted = 0;
  /** The list as its controller last told it (`follow`). */
  /** @type {string | null | undefined} */
  let listed;
  /** The list that the last read stands for: as it was when that began, or failed. */
  /** @type {string | null | undefined} */
  let asked;
  /** @type {string | null} */
  let failure = null;
  /** @type {AbortController | null} */
  let reading = null;

  /**
   * Read *goal* matching rows, on from *from* or from the top.
   *
   * @param {ListQueryState} open
   * @param {number} goal
   * @param {FilteredWindow | null} from
   * @param {AbortSignal} signal
   * @returns {Promise<{window: FilteredWindow} | {failure: string | null}>}
   */
  async function collect(open, goal, from, signal) {
    let window = from;
    for (;;) {
      const limit = Math.min(goal - (window?.rows.length ?? 0), MAX_READ_ROWS);
      const response = await read(windowRoute(open, limit, window?.next ?? null), signal);
      if (window !== null && cursorPassed(response)) {
        if (window !== from) {
          // Read just now, one under the other: they stand without the page refused.
          return { window };
        }
        window = null;
        continue;
      }
      if (response.status !== 200 || !isEnvelope(response.body)) {
        return { failure: pinChanged(response) ? null : unavailableText("The list") };
      }
      window = joined(window, response.body);
      if (window.next === null || window.rows.length >= goal) {
        return { window };
      }
    }
  }

  /** @param {FilteredWindow | null} from The window to read on from, or null for the top. */
  async function run(from) {
    if (query === null) {
      return;
    }
    reading?.abort();
    const controller = new AbortController();
    const goal = wanted;
    reading = controller;
    asked = listed;
    changed();
    /** @type {{window: FilteredWindow} | {failure: string | null}} */
    let ended;
    try {
      ended = await collect(query, goal, from, controller.signal);
    } catch (error) {
      ended = { failure: thrownText(error) };
    }
    if (reading !== controller) {
      // Another query took its place, or the page went.
      return;
    }
    reading = null;
    if ("failure" in ended) {
      failure = ended.failure;
      asked = listed;
      if (held === null) {
        // The rows still shown answer another query, which this one no longer waits for.
        rows = [];
      }
      changed();
      return;
    }
    held = ended.window;
    rows = held.rows;
    failure = null;
    changed();
    if (!catchUp() && wanted > goal && held.next !== null) {
      // Load more was pressed while this ran.
      void run(held);
    }
  }

  /**
   * Read again if the list is no longer the one last asked about, unless these rows are
   * already its own. Whether it does. Rows whose last read failed are not all that was asked
   * for, so they are read again even from the list they came from.
   */
  function catchUp() {
    if (query === null || reading !== null || !listed || listed === asked) {
      return false;
    }
    const own =
      held !== null &&
      failure === null &&
      listed === catalogKey(held.answer, held.answer.facets ?? null);
    if (own) {
      return false;
    }
    void run(null);
    return true;
  }

  return Object.freeze({
    /**
     * Read what matches *next*. The rows shown stay until it answers, and an open query
     * named again reads nothing.
     *
     * @param {ListQueryState} next
     */
    open(next) {
      const same = query !== null && windowRoute(query, 0, null) === windowRoute(next, 0, null);
      query = next;
      if (same) {
        return;
      }
      held = null;
      failure = null;
      wanted = PAGE_ROWS;
      void run(null);
    },
    /**
     * The list is now *key*, its controller's `catalog`: null while the server does not
     * give it, and undefined before its first answer, which says nothing.
     *
     * @param {string | null | undefined} key
     */
    follow(key) {
      if (key === undefined) {
        return;
      }
      if (failure !== null && (key === null || listed === undefined)) {
        // A read that failed is tried again once a list that stopped answering is back. One
        // that failed before the list was heard of failed for the list first heard of.
        asked = key;
      }
      listed = key;
      catchUp();
    },
    /**
     * Load more: the rows after those held, or all of them from the top where the last read
     * failed, which may have been one for rows that have changed.
     */
    more() {
      if (held === null || held.next === null) {
        return;
      }
      wanted = Math.max(wanted, held.rows.length + PAGE_ROWS);
      if (reading === null) {
        void run(failure === null ? held : null);
      }
    },
    /** A press of Retry reads all the rows wanted again. */
    retry() {
      if (reading === null) {
        void run(null);
      }
    },
    /** No filter is open any more: nothing is held, and an answer on its way is dropped. */
    close() {
      reading?.abort();
      reading = null;
      query = null;
      held = null;
      rows = [];
      failure = null;
    },
    /** @returns {FilteredPulls | null} Null while no filter is open. */
    snapshot() {
      if (query === null) {
        return null;
      }
      const more = held !== null && held.next !== null;
      return {
        query,
        answer: held?.answer ?? null,
        rows,
        more,
        growing: more && reading !== null && wanted > rows.length,
        reading: reading !== null,
        failure,
      };
    },
  });
}

/** @typedef {ReturnType<typeof createFilteredPulls>} FilteredPullsWindow */

/**
 * The sentence for a window with no row, once nothing is on its way that could bring one.
 * *clear* is whether it offers Clear filters.
 *
 * @param {FilteredPulls} shown
 * @param {ListStanding} list
 * @param {boolean} whole
 * @returns {{text: string, clear: boolean}}
 */
function emptySentence({ query, answer, failure }, list, whole) {
  if (answer === null && failure !== null) {
    // The filtered read itself failed with no answer; operational status explains it.
    return { text: "", clear: false };
  }
  if (answer === null || answer.source === null || answer.generation === null) {
    // Nothing is saved to filter, which the list says for itself or under its own failure.
    return { text: list.empty ?? "", clear: false };
  }
  const filters = hasActiveListFilters("pull", query);
  if (answer.unknown !== undefined && answer.unknown.length > 0) {
    const fields = answer.unknown.map(
      (name) => UNREAD_FIELDS[name === "sort" ? query.sort : name] ?? name,
    );
    const said = new Intl.ListFormat("en").format(fields);
    return {
      text: `${said.charAt(0).toUpperCase()}${said.slice(1)} have not been fetched for every pull request.`,
      clear: filters,
    };
  }
  if (!whole) {
    return {
      text: filters ? "No pull requests fetched so far match the current filters." : "",
      clear: filters,
    };
  }
  const { text, canClearFilters } = describeListEmptyState("pull", {
    state: query.state,
    hasFilters: filters,
    reason: null,
  });
  return { text, clear: canClearFilters };
}

/**
 * What the page says of a filtered window beside the list it was read from. Pure.
 *
 * A count is what matched of the pull requests saved so far, so while some are still to
 * come it is a lower bound, "24+", and none of them is no count. "None" is said only of a
 * whole list, and of a stale one only once nothing is refreshing it. A list whose
 * controller has not had an answer yet is as stale as the filter's own answer says. While
 * none cannot be said and a read or the list's own job runs, the rows are pending; once
 * nothing runs, a sentence says what is missing. Under a failure, the list's or the last
 * read's, what was last loaded is all there is, so it stands and nothing is pending. A
 * failure of the last read is what the status says, whatever the list says of itself, since
 * only its Retry reads the window again, and it says that the rows last loaded are shown
 * only where some are, or none is known to match.
 *
 * @param {FilteredPulls} shown
 * @param {ListStanding} list
 * @param {(count: number) => string} formatCount
 */
export function describeFilteredPulls(shown, list, formatCount) {
  const { answer, rows, reading, failure } = shown;
  const matched = answer?.matched ?? null;
  const whole =
    answer !== null &&
    (answer.complete || (answer.total !== null && answer.fetched >= answer.total));
  const moving = list.refreshing && !list.failing && failure === null;
  const stale = (list.state ?? answer?.state) === "stale";
  const none = matched === 0 && whole && !(stale && moving);
  const counted = matched !== null && (matched > 0 || none);
  const pending =
    rows.length === 0 &&
    (answer === null ? reading : !none && failure === null && (reading || moving));
  const holding = rows.length > 0 || none;
  return {
    /** @type {MetabrowserCountParts | null} */
    count: counted
      ? [
          { number: `${formatCount(matched)}${whole ? "" : "+"}` },
          matched === 1 && whole ? " matching pull request" : " matching pull requests",
        ]
      : null,
    /** Whether the rows on screen wait to be replaced by those of a query just chosen. */
    replacing: answer === null && reading && rows.length > 0,
    /** @type {"pending" | "current"} */
    freshness: pending ? "pending" : "current",
    empty: rows.length > 0 || pending ? null : emptySentence(shown, list, whole),
    operation:
      failure === null
        ? list.operation
        : describeOperationalStatus(
            {
              state: "unavailable",
              text: `${failure}${holding ? LAST_LOADED : ""}`,
              canRefresh: !reading,
              help: null,
              failureAt: null,
              ...(reading ? { retrying: true } : {}),
            },
            holding,
          ),
    canLoadMore: shown.more && !shown.growing,
    loadingMore: shown.growing,
  };
}
