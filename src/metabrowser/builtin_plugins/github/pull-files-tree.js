// A pull request's changed files as a tree, the way a folder expands in the Files tab.
//
// Every decision lives here without a DOM, and the tree is built from the list of files the
// `pull-files` route answers, never from hydrated diff documents. `holdFileList` keeps the rows
// of one list as its pages arrive and says which window to ask for next; the tree itself is
// the shell's changed-files tree (static/changed-files-tree.js), which a diff's Diff summary
// draws too: it makes folders of the paths, rolls their line counts up, and flattens the
// folders a reader has open into rows, with which folders are open decided by
// `initialExpansion` and a reader's toggles; `describeFileList` says what the list is and how
// much of it has arrived.
//
// `createFileTreeController` is one pull request's tree in its row: reading and asking for the
// list, the folders a reader opens, the row that takes Tab, the keys, and the jump of the diff
// to a file; `createRowExpansion` says which rows are open and why. Where the list is read
// and asked for is the tree's `FileListSource`: a pull request's own (`pullFileList`), these
// routes, or a native stack's combined files under its Stack Overview row (stack-files.js),
// which answers in the same envelope, so one controller and one paint draw both. pull-files-view.js is the
// paint, and tests/dom/github-pull-files-tree-session.js runs the rest from the command line
// on what the server answered.
//
// A path is text whoever opened the pull request wrote. It is a row's identity, and the path
// the diff view's jump is given, a rename's new path; what is painted is the row's `display`,
// the server's display rule (control and invisible characters shown as U+FFFD), and a name
// never reaches markup or a filesystem call.
//
// The whole tree is built again as each page arrives: what that costs is measured beside the
// shared model. Which folders start expanded is a file count the panel measures in a real
// browser and passes in.

import {
  rateLimitText,
  refreshFailureText,
  refreshRefusedText,
  setupHelp,
  unavailableText,
} from "./copy.js";
import { browserRequests } from "./operational-requests.js";

/**
 * One row of the route's answer, as the shared tree takes it.
 *
 * @typedef {MetabrowserChangedFileRow} FileRow
 */

/**
 * The route's envelope, as far as the tree reads it.
 *
 * @typedef {{
 *   state: "absent" | "pending" | "current" | "stale",
 *   reason: string | null,
 *   number: number,
 *   source: string | null,
 *   generation: string | null,
 *   listed_from: "github" | "comparison" | null,
 *   fetched_at: string | null,
 *   reader: string | null,
 *   head: string | null,
 *   base: string | null,
 *   fresh_for_s: number,
 *   refreshing: boolean,
 *   last_refresh: {outcome: string, message: string | null, reset_at: string | null, at: string} | null,
 *   fetched: number,
 *   pages: number,
 *   last_page: number | null,
 *   complete: boolean,
 *   capped: boolean,
 *   truncated: boolean,
 *   offset: number,
 *   limit: number,
 *   rows: FileRow[],
 * }} FilesEnvelope
 */

/**
 * Which folders are open: `all` says whether a folder no reader has touched is, and `toggled`
 * holds the ones a reader opened or closed, by id, so a folder a later page brings follows the
 * same rule as those before it.
 *
 * @typedef {MetabrowserChangedFilesExpansion} Expansion
 * @typedef {MetabrowserChangedFilesRow} TreeRow
 * @typedef {MetabrowserChangedFilesTreeModel} FileTree
 */

/** The page size of GitHub's list, which its `Link` header counts in. */
const PAGE_FILES = 100;

/**
 * How folders start: all open when the list will hold at most *autoExpandFiles* files, and
 * otherwise all closed, so only the top level shows. A list still filling is judged by the
 * pages GitHub's `Link` header counted, so its folders do not start open on the first page
 * and closed after the last.
 *
 * @param {FilesEnvelope} envelope
 * @param {number} autoExpandFiles
 * @returns {Expansion}
 */
export function initialExpansion(envelope, autoExpandFiles) {
  const expected =
    !envelope.complete && envelope.last_page !== null
      ? Math.max(envelope.fetched, envelope.last_page * PAGE_FILES)
      : envelope.fetched;
  return { all: expected <= autoExpandFiles, toggled: new Map() };
}

/**
 * Which list an envelope's rows belong to. A list filling page by page keeps one identity,
 * since each page carries the refresh's persisted generation; timestamps are not identity.
 *
 * @param {FilesEnvelope} envelope
 */
function listIdentity(envelope) {
  return [
    envelope.generation,
    envelope.source,
    envelope.listed_from,
    envelope.reader,
    envelope.base,
    envelope.head,
  ].join("|");
}

/**
 * Whether *envelope* is a whole list of no files: listed, complete, and empty, so that any
 * window of it, from any offset and with any limit, holds all of it.
 *
 * @param {FilesEnvelope} envelope
 */
function listsNoFiles(envelope) {
  return envelope.listed_from !== null && envelope.complete && envelope.fetched === 0;
}

/**
 * *envelope* as the rows held take it: a list of no files from its start, whatever window
 * was asked for, since the server keeps the offset asked for (`pull_files_route.py`) and
 * a list of no files has no rows past any offset. Anything else as it came.
 *
 * @param {FilesEnvelope} envelope
 * @returns {FilesEnvelope}
 */
function whole(envelope) {
  return listsNoFiles(envelope) ? { ...envelope, offset: 0, rows: [] } : envelope;
}

/**
 * The rows of one pull request's list, held as its pages arrive.
 *
 * `query()` is the window to ask for next: from the first row held, or past what is held
 * while the same list fills, so a poll carries only the new rows. `accept` takes an answer
 * and says whether the rows changed; an answer for another list, or one that does not start
 * where the rows held end, is not joined to them, and the next query starts again at 0.
 *
 * @param {number} number
 */
export function holdFileList(number) {
  /** @type {FileRow[]} */
  let rows = [];
  /** @type {string | null} */
  let identity = null;
  let restart = true;
  return {
    query() {
      const offset = restart ? 0 : rows.length;
      return `number=${number}&offset=${offset}`;
    },
    /** @param {FilesEnvelope} envelope */
    accept(envelope) {
      const same = identity !== null && listIdentity(envelope) === identity;
      if (envelope.listed_from === null) {
        const had = rows.length > 0;
        rows = [];
        identity = null;
        restart = true;
        return had;
      }
      if (envelope.offset === 0) {
        rows = envelope.rows.slice();
        identity = listIdentity(envelope);
        restart = false;
        return true;
      }
      if (!same || envelope.offset !== rows.length) {
        restart = true;
        return false;
      }
      if (envelope.rows.length === 0) {
        return false;
      }
      rows = rows.concat(envelope.rows);
      return true;
    },
    rows() {
      return rows;
    },
    /** Whether the rows held are a list's: false once an answer said there is none. */
    listed() {
      return identity !== null;
    },
  };
}

/**
 * @param {number} count
 * @param {string} one
 * @param {(count: number) => string} formatCount
 */
function plural(count, one, formatCount) {
  return `${formatCount(count)} ${one}${count === 1 ? "" : "s"}`;
}

/**
 * What a list is, and how much of it has arrived. Pure.
 *
 * `status` is `absent`, `pending` (asked for, nothing yet), `filling` (pages still arriving),
 * `stopped` (a read ended part-way), `stale`, or `current`. `count` is honest: the files the
 * server holds, and while GitHub's list fills, how many of the pages its `Link` header counted
 * have been read, since that counts pages and not files. `failure` is the last refresh when it
 * did not succeed, for the panel to word as it words a list's.
 *
 * @param {FilesEnvelope} envelope
 * @param {(count: number) => string} formatCount
 */
export function describeFileList(envelope, formatCount) {
  const failed =
    envelope.last_refresh !== null &&
    envelope.last_refresh.outcome !== "succeeded" &&
    !envelope.refreshing
      ? envelope.last_refresh
      : null;
  if (envelope.listed_from === null) {
    return {
      status: envelope.state === "pending" ? "pending" : "absent",
      reason: envelope.reason,
      count: null,
      capped: false,
      truncated: false,
      failure: failed,
    };
  }
  const files = plural(envelope.fetched, "file", formatCount);
  const pagesRead =
    envelope.last_page !== null ? `, ${envelope.pages} of ${envelope.last_page} pages` : "";
  /** @type {string} */
  let status = envelope.state;
  let count = files;
  if (!envelope.complete) {
    status = envelope.refreshing ? "filling" : "stopped";
    count = `${files} so far${pagesRead}`;
  } else if (envelope.capped) {
    count = `${files}, the most GitHub lists`;
  }
  return {
    status,
    reason: null,
    count,
    capped: envelope.capped,
    truncated: envelope.truncated,
    failure: failed,
  };
}

// ── The tree in a pull request's row ────────────────────────────

const FILES_ROUTE = "/api/plugin/github/pull-files";
const FILES_REFRESH_ROUTE = "/api/plugin/github/pull-files-refresh";

// How often a list that is filling is asked again: a page of GitHub's list took 1.2 to 1.6 s
// on the 1,183-file pull request, so a second shows each page about as it lands. Settled
// lists are read again once a freshness window, and a stale cached list asks for refresh
// only while its tree and panel are shown. An absent list needs a reader's own expansion.
export const FILES_POLL_MS = 1000;
// How long a walk of the files waits for a next key before the address names the file it
// rests on, once a key is repeating; a key's release names it at once. The diff jumps on every
// key, with no wait; only the history entry waits, so a held key does not replace it thirty
// times a second, past Safari's limit on `replaceState`. The same wait as a walk of the pull
// requests (WALK_SETTLE_MS in pulls-panel.js), past macOS's default key repeat of 90 ms.
export const FILE_WALK_SETTLE_MS = 120;
// How long a tree that opens with no rows waits for the cached list it reads at once before
// it opens on its loading line, so a list the cache holds opens in one step at its height.
// Measured 2026-11-12 in headless Chrome 152 against a local server on this repository,
// from the `githubPulls:openingHold` span: the cached read answered 4 to 94 ms after the
// click (median 23, p90 42, n 17), none at this bound. OPEN_WAIT_MS's 100 would have been
// within 6 ms of that maximum on a machine at load average 5.
export const FILES_OPEN_HOLD_MS = 150;
// A change to rows already drawn that arrives this long after the reader's last press or key,
// or after the tree opened, is offered rather than drawn, so a drawn list a GitHub job extends
// or replaces never moves under the reader without input. A tree with no rows drawn has
// nothing to move: it draws its first rows whenever they come, and its loading line stands
// until then. The bound separates two measured cases by more than five times each way: a
// cached list answered within 94 ms of the click (FILES_OPEN_HOLD_MS's runs), and a list GitHub
// fills took 2 to 5 s (the 2026-11-11 research). It is also the window in which Chrome's
// layout-shift entry counts a shift as the input's; WebKit has no such entry, and growth
// inside it still moves the rows below, as the reader's own click.
export const LATE_ROWS_MS = 500;

/**
 * What a failed listing says to a reader where the tree words it itself, beside copy.js's
 * shared words, and for any other outcome: one sentence each, beside the notice's Retry.
 * @type {Readonly<Record<string, string>>}
 */
const FILE_FAILURES = Object.freeze({
  not_found_or_private:
    "The pull request was not found, or the signed-in account cannot read its files.",
  // A native stack's list, under its Stack Overview row (stack-files.js).
  stack_not_one_comparison: "This stack cannot be shown as one comparison.",
});
const LISTING_FAILED = "Could not list the changed files.";

export const LISTING_FILES = "Listing changed files…";

/**
 * What a list's last refresh says to a reader, or null when it says nothing: one that
 * succeeded, or one still running. A rate limit holds a reader's Retry too, since each
 * request GitHub refuses moves its time on. Pure.
 *
 * @param {FilesEnvelope} envelope
 * @param {(iso: string) => string} formatTime
 * @param {(count: number) => string} formatCount
 * @returns {{text: string, retry: boolean, help?: "install" | "update"} | null}
 */
export function fileListFailure(envelope, formatTime, formatCount) {
  const last = describeFileList(envelope, formatCount).failure;
  if (last === null) {
    return null;
  }
  if (last.outcome === "rate_limited") {
    return {
      text: rateLimitText(last.reset_at === null ? null : formatTime(last.reset_at)),
      retry: false,
    };
  }
  // The job's own message stays in the envelope's `last_refresh` for agents; the tree says
  // the outcome's fixed sentence.
  const help = setupHelp(last.outcome);
  return {
    text: refreshFailureText(last.outcome, FILE_FAILURES, LISTING_FAILED),
    retry: true,
    ...(help === undefined ? {} : { help }),
  };
}

/**
 * What a pull request's row shows of its changed files.
 *
 * `line` is the honest count where it says more than the rows do: while the list fills, for
 * a list that stopped part-way, or at GitHub's cap; `label` names the group for a screen
 * reader, with the count. `notice` is a failure, a list that is not there, or one cut short,
 * with Retry when another attempt is possible.
 *
 * Rows already listed are never covered by progress. `loading` is the spinner for a list with
 * no rows yet; `refreshing` is a refresh, asked for or running, of a list whose rows are shown,
 * which the paint breathes on the rows' names (`.mb-refreshing-group`) and marks busy. A
 * stale list says nothing of being stale: it is being refreshed, or its notice says why not.
 *
 * `opening` is an expanded tree still waiting, briefly, for its first read, which the paint
 * keeps closed; `offer` stands in for a change to rows already drawn that came with no recent
 * input (`LATE_ROWS_MS`), a list's further pages or a refresh that replaces it, which the tree
 * offers instead of drawing. It is on the line when the line is already shown, and
 * `offerFloats` over the tree's top when it is not, so offering moves nothing either. A tree
 * with no rows drawn never has an offer: it shows its loading line, or a notice, until its
 * first rows come, and draws them however late.
 *
 * @typedef {{
 *   number: number,
 *   expanded: boolean,
 *   rows: TreeRow[],
 *   rowsVersion: number,
 *   label: string,
 *   line: string | null,
 *   notice: {severity: "warning" | "error" | null, text: string, action: "retry" | null, help?: "install" | "update"} | null,
 *   loading: boolean,
 *   refreshing: boolean,
 *   live: string,
 *   opening: boolean,
 *   offer: string | null,
 *   offerFloats: boolean,
 * }} FileTreeModel
 */

/**
 * `withheld` is how many files the rows held and not drawn list, and `drawn` how many the
 * drawn tree lists. An offer stands in only for a change to drawn rows, so it needs `drawn`:
 * the controller never holds rows from a tree with none drawn. `withheld` is 0, not absent,
 * when what is held is a list of no files, or no list at all, which are offered too;
 * `listed` is false for no list at all. The offer says what is held, not what the latest
 * answer says: a refresh's answer carries no rows, so the offer stands until rows are read.
 *
 * @param {FilesEnvelope | null} envelope
 * @param {{
 *   number: number,
 *   label?: string,
 *   expanded: boolean,
 *   rows: TreeRow[],
 *   rowsVersion: number,
 *   asking: boolean,
 *   recentMissing?: boolean,
 *   error: string | null,
 *   formatTime: (iso: string) => string,
 *   formatCount: (count: number) => string,
 *   opening?: boolean,
 *   withheld?: number,
 *   listed?: boolean,
 *   drawn?: number,
 *   floats?: boolean,
 * }} held
 * @returns {FileTreeModel}
 */
export function describeFileTree(envelope, held) {
  const model = describeDrawnTree(envelope, held);
  const withheld = held.withheld ?? 0;
  const drawn = held.drawn ?? 0;
  // With no rows held, what is held is either a list of no files or no list at all, as an
  // answer said; either replaces every drawn row as well.
  const none = held.withheld === 0 && drawn > 0 && envelope !== null;
  if (none && held.listed === false) {
    // The rows drawn stay as the files last listed, while the list is listed again or its
    // notice says why not; they breathe rather than sit under the loading line, as rows
    // drawn always do, and the offer tells the reader they are no longer the list.
    if (model.loading) {
      model.loading = false;
      model.refreshing = true;
    }
    model.offer = "Show the updated list (not listed)";
    model.offerFloats = held.floats === true;
  } else if (none) {
    // The rows drawn stay until the reader asks for the empty list, so the line does not say
    // there are none while they show; it says so once they are gone.
    if (listsNoFiles(envelope)) {
      model.line = null;
    }
    model.offer = "Show the updated list (no files)";
    model.offerFloats = held.floats === true;
    model.live = model.notice?.text ?? "No files listed";
  } else if (withheld > 0 && drawn > 0) {
    // What is drawn keeps its line and notices; the offer only joins them.
    const more = withheld - drawn;
    model.offer =
      more > 0
        ? `Show ${plural(more, "more file", held.formatCount)}`
        : `Show the updated list of ${plural(withheld, "file", held.formatCount)}`;
    model.offerFloats = held.floats === true;
    model.live = model.notice?.text ?? `${plural(withheld, "file", held.formatCount)} listed`;
  }
  return model;
}

/**
 * The tree's model for what it draws, without an offer.
 *
 * @param {FilesEnvelope | null} envelope
 * @param {Parameters<typeof describeFileTree>[1]} held
 * @returns {FileTreeModel}
 */
function describeDrawnTree(envelope, held) {
  /** @type {FileTreeModel} */
  const model = {
    number: held.number,
    expanded: held.expanded,
    rows: held.rows,
    rowsVersion: held.rowsVersion,
    label: held.label ?? pullFilesLabel(held.number),
    line: null,
    notice: null,
    loading: false,
    refreshing: false,
    live: "",
    opening: held.opening === true,
    offer: null,
    offerFloats: false,
  };
  if (envelope === null) {
    model.loading = held.error === null;
    if (held.error !== null) {
      model.notice = { severity: "error", text: held.error, action: "retry" };
    }
    model.live = model.notice?.text ?? LISTING_FILES;
    return model;
  }
  const said = describeFileList(envelope, held.formatCount);
  const failure = fileListFailure(envelope, held.formatTime, held.formatCount);
  if (said.count !== null) {
    model.label = `${model.label}: ${said.count}`;
  }
  if (said.status === "absent" || said.status === "pending") {
    if (failure !== null) {
      model.notice = {
        severity: "warning",
        text: failure.text,
        action: failure.retry ? "retry" : null,
        ...(failure.help === undefined ? {} : { help: failure.help }),
      };
    } else if (said.reason === "not_github") {
      model.notice = {
        severity: null,
        text: "This server serves no GitHub repository.",
        action: null,
      };
    } else if (
      held.asking ||
      envelope.refreshing ||
      said.status === "pending" ||
      held.recentMissing === true
    ) {
      model.loading = true;
    } else {
      model.notice = {
        severity: "warning",
        text: "The list of changed files is unavailable.",
        action: "retry",
      };
    }
    model.live = model.notice?.text ?? LISTING_FILES;
  } else {
    if (said.status === "filling") {
      model.line = said.count;
    } else if (said.status === "stopped") {
      model.line = said.count;
      model.notice ??= {
        severity: "warning",
        text: "The list stopped part-way.",
        action: "retry",
      };
    } else if (envelope.fetched === 0) {
      model.line = "No changed files.";
    } else if (said.capped) {
      model.line = said.count;
    }
    if (held.rows.length === 0 && envelope.fetched > 0) {
      // The list holds files the tree has not drawn yet: a refresh's answer carries no rows,
      // so the tree reads them, and it shows that it is reading rather than nothing at all.
      model.loading = true;
    }
    if (failure !== null) {
      model.notice = {
        severity: "warning",
        text: failure.text,
        action: failure.retry ? "retry" : null,
        ...(failure.help === undefined ? {} : { help: failure.help }),
      };
    } else if (said.truncated && model.notice === null) {
      model.notice = {
        severity: "warning",
        text: "Some files could not be read and are left out.",
        action: null,
      };
    }
    // The count, whether or not anything changed: a refresh that changes nothing says nothing.
    model.live = model.notice?.text ?? model.label;
  }
  if (held.error !== null) {
    model.loading = false;
    model.notice = { severity: "error", text: held.error, action: "retry" };
    model.live = held.error;
  } else if (held.asking || envelope.refreshing) {
    if (held.rows.length > 0) {
      model.loading = false;
      model.refreshing = true;
    } else {
      model.loading = true;
    }
  }
  return model;
}

/** What a pull request's tree is called, before its count. @param {number} number */
function pullFilesLabel(number) {
  return `Changed files of #${number}`;
}

/**
 * Where a tree's list is read and asked for, in the routes' own answers, so the controller
 * takes a pull request's list and a stack's alike. `label` is what the tree is called,
 * before its count; `read` answers a window of the list, *query* the one `holdFileList`
 * asks for, with a `FilesEnvelope` as its body on a 200; `refresh` asks for the list to be
 * listed again, a reader's Retry when *retry*, and answers `{files: FilesEnvelope}` with no
 * rows on a 200 or a 202, and `{code}` when it was refused. Its signal belongs to the
 * open tree and stops refresh requests that have not yet been sent. A source can supply
 * `refreshDue` when its own admission rule replaces the list freshness window.
 *
 * @typedef {{
 *   label: string,
 *   read(query: string, signal: AbortSignal): Promise<{status: number, body: unknown}>,
 *   refresh(retry: boolean, signal: AbortSignal): Promise<{status: number, body: unknown}>,
 *   refreshDue?(): boolean,
 * }} FileListSource
 */

/**
 * A pull request's own list: the `pull-files` route's windows, and `pull-files-refresh`.
 *
 * @param {FileTreeDependencies["request"]} request
 * @param {number} number
 * @param {import("./operational-requests.js").OperationalRequests} [requests]
 * @returns {FileListSource}
 */
export function pullFileList(request, number, requests = browserRequests) {
  return {
    label: pullFilesLabel(number),
    read: (query, owner) =>
      requests.readMetadata(
        (signal) => request("GET", `${FILES_ROUTE}?${query}`, { signal }),
        owner,
      ),
    refresh(retry, owner) {
      owner.throwIfAborted();
      return requests.acknowledge((signal) =>
        request("POST", FILES_REFRESH_ROUTE, { body: { number, retry }, signal }),
      );
    },
  };
}

/**
 * @param {unknown} value
 * @returns {value is FilesEnvelope}
 */
export function isFilesEnvelope(value) {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const envelope = /** @type {Record<string, unknown>} */ (value);
  return (
    typeof envelope.state === "string" &&
    typeof envelope.refreshing === "boolean" &&
    typeof envelope.offset === "number" &&
    Array.isArray(envelope.rows)
  );
}

/**
 * The page a file row jumps in, when it is this pull request's and holds the pane: the
 * pull-request page's handle, typed as far as the tree reads it.
 *
 * @typedef {{
 *   fileForPath(path: string): {kind: string},
 *   showFile(path: string, how?: {settling?: boolean}): {kind: string},
 *   walkCancelled?(): void,
 * }} FilePage
 */

/**
 * @typedef {{
 *   requests?: import("./operational-requests.js").OperationalRequests,
 *   request(
 *     method: "GET" | "POST",
 *     route: string,
 *     options: {body?: unknown, signal?: AbortSignal},
 *   ): Promise<{status: number, etag: string | null, body: unknown}>,
 *   schedule(callback: () => void, delayMs: number): unknown,
 *   cancel(handle: unknown): void,
 *   now(): number,
 *   isVisible(): boolean,
 *   formatTime(iso: string): string,
 *   formatCount(count: number): string,
 *   render(model: FileTreeModel): void,
 *   markAnchor(previous: string | null, next: string | null, focus: boolean): void,
 *   markCurrent(previous: string | null, next: string | null): void,
 *   markMuted(id: string): void,
 *   page(): FilePage | null,
 *   open(route: {file: string, replace: boolean, jumped: boolean}): void,
 *   routable?(path: string): boolean,
 *   leave(): void,
 *   lastInput?(): number | null,
 *   held?(hold: "opening" | "lateRows", heldMs: number, outcome: "met" | "failed" | "bound" | "reader" | "closed" | "withdrawn"): void,
 *   tree: MetabrowserChangedFilesTree | (() => PromiseLike<MetabrowserChangedFilesTree>),
 * }} FileTreeDependencies
 */

/**
 * One pull request's changed files in its row: the list as it arrives, which folders are
 * open, which row takes Tab and which file the page shows, the keys, and the jump.
 *
 * The tree is the shell's changed-files tree, `deps.tree`: the model itself, or a function
 * that loads it, as the panel's asks the SDK for it. A read waits for it before its rows are
 * taken, so a tree opened before it arrives draws its first rows when both are in hand, and a
 * load that failed is asked for again by the next read, which Retry starts.
 *
 * Expansion reads the local cache before asking for a missing, partial, or stale list.
 * The server and the controller hold automatic provider requests to one per window.
 * Retry can ask again. While a recent request may still be filling a missing list,
 * FILES_POLL_MS keeps local cache reads active in the expanded, visible tree.
 *
 * A walk with the keys moves the anchor and the current file at once. When the page holds
 * this pull request, every key jumps the diff to the file (`showFile`, after `fileForPath`
 * says the comparison has it), with no wait of its own, and the address names the file only
 * once the walk stops (FILE_WALK_SETTLE_MS), so a skim replaces one history entry. When it
 * does not, the page is opened at the file, at once for a single press and when the walk
 * stops for a held key. A click or Enter opens the file's address and pushes it. A folder
 * row opens nothing.
 *
 * *options.number* is the tree's key among its panel's trees and the pull request whose list
 * it reads; *options.list* reads another list in its place, a stack's (stack-files.js).
 *
 * @param {FileTreeDependencies} deps
 * @param {{number: number, autoExpandFiles: number, current?: string | null, shown?: boolean, list?: FileListSource}} options
 */
export function createFileTreeController(deps, options) {
  const number = options.number;
  const source = options.list ?? pullFileList(deps.request, number, deps.requests);
  const holder = holdFileList(number);
  /** The shared tree, once `deps.tree` has given it. @type {MetabrowserChangedFilesTree | null} */
  let shared = null;
  /** @type {FilesEnvelope | null} */
  let envelope = null;
  /** @type {Expansion | null} */
  let expansion = null;
  /** @type {FileTree | null} */
  let tree = null;
  /** @type {TreeRow[]} */
  let rows = [];
  /** @type {Map<string, number>} */
  let index = new Map();
  let version = 0;
  let expanded = false;
  let shown = options.shown !== false;
  let disposed = false;
  /** The row that takes Tab. @type {string | null} */
  let anchor = null;
  /** The file the page shows, or a walk rests on. @type {string | null} */
  let current = options.current ?? null;
  /** @type {unknown} */
  let timer = null;
  /** @type {AbortController | null} */
  let inflight = null;
  /** @type {AbortController | null} */
  let refreshRequest = null;
  let polling = false;
  /** When this asked for a refresh of its own, a reader's or one a window. */
  /** @type {number | null} */
  let askedAt = null;
  // An owned POST that started nothing ends the recent-attempt grace period.
  let missingSettled = false;
  /** Retry repeats the operation that failed, not a refresh in place of a failed read.
   * @type {{operation: "read" | "refresh", message: string} | null}
   */
  let error = null;
  /** @type {string | null} */
  let painted = null;
  /** @type {unknown} */
  let walkTimer = null;
  /** The file a walk rests on, whose address waits for the walk to stop. @type {string | null} */
  let walkPath = null;
  let walkJumped = false;
  /** Rows the comparison does not hold, which the page cannot jump to. @type {Set<string>} */
  const muted = new Set();
  /** Opened, and waiting for the first read before it paints open. */
  let opening = false;
  /** @type {unknown} */
  let openTimer = null;
  /** Rows held and offered, not drawn: a change to rows drawn that came with no recent input. */
  let withheld = false;
  /** The held rows' offer floats over a drawn tree whose line was not shown. */
  let offerFloats = false;
  /** Whether the last paint showed the tree's line. */
  let lineShown = false;
  /** When the tree last opened, by `now()`: lateness counts from it before any input. */
  /** @type {number | null} */
  let openedAt = null;
  /** When the held rows were first held, for the hold's span. @type {number | null} */
  let heldSince = null;

  function live() {
    return expanded && shown && !disposed && deps.isVisible();
  }

  function model() {
    return describeFileTree(envelope, {
      number,
      label: source.label,
      expanded,
      rows,
      rowsVersion: version,
      asking: refreshRequest !== null,
      recentMissing: recentMissing(),
      error: error?.message ?? null,
      formatTime: deps.formatTime,
      formatCount: deps.formatCount,
      opening,
      ...(withheld
        ? {
            withheld: holder.rows().length,
            listed: holder.listed(),
            drawn: tree?.files ?? 0,
            floats: offerFloats,
          }
        : {}),
    });
  }

  /**
   * End the opening's wait, saying how long it held and why it ended.
   *
   * @param {"met" | "failed" | "bound" | "closed"} outcome
   */
  function stopOpening(outcome) {
    if (opening) {
      deps.held?.("opening", openedAt === null ? 0 : deps.now() - openedAt, outcome);
    }
    opening = false;
    if (openTimer !== null) {
      deps.cancel(openTimer);
      openTimer = null;
    }
  }

  /**
   * Whether rows arriving now came without a recent press or key. The tree's own opening is a
   * reference too, so on a landing, where the address opened it with no input yet, a change to
   * drawn rows that takes longer than `LATE_ROWS_MS` is offered as well. A host that reports
   * no input at all (`lastInput` absent) draws every row as it comes.
   */
  function late() {
    if (deps.lastInput === undefined) {
      return false;
    }
    const last = deps.lastInput();
    const reference =
      last === null ? openedAt : openedAt === null ? last : Math.max(last, openedAt);
    return reference !== null && deps.now() - reference > LATE_ROWS_MS;
  }

  /**
   * End an offer's wait once, saying how long the rows were offered and why that ended: the
   * reader asked for them, the tree closed with them still offered, or a later answer brought
   * back the rows drawn.
   *
   * @param {"reader" | "closed" | "withdrawn"} why
   */
  function endOffer(why) {
    if (withheld && heldSince !== null) {
      deps.held?.("lateRows", deps.now() - heldSince, why);
    }
    heldSince = null;
  }

  /** Draw the rows the tree offered: the reader asked for them. */
  function reveal() {
    if (withheld) {
      endOffer("reader");
      withheld = false;
      offerFloats = false;
      rebuild();
      render();
    }
  }

  // Compared without its rows, which their version stands for.
  function render() {
    if (disposed) {
      return;
    }
    const next = model();
    lineShown = next.line !== null || next.loading || (next.offer !== null && !next.offerFloats);
    const key = JSON.stringify({ ...next, rows: null });
    if (key !== painted) {
      painted = key;
      deps.render(next);
    }
  }

  /**
   * The nearest row a reader can see that holds *id*: itself, or the folder it is in.
   *
   * @param {string} id
   */
  function nearestShown(id) {
    if (index.has(id)) {
      return id;
    }
    const segments = id.replace(/\/$/, "").split("/");
    for (let end = segments.length - 1; end > 0; end -= 1) {
      const folder = `${segments.slice(0, end).join("/")}/`;
      if (index.has(folder)) {
        return folder;
      }
    }
    return null;
  }

  /** The anchor stays on its row, or the folder that now holds it, or the current file. */
  function settleAnchor() {
    const next =
      (anchor === null ? null : nearestShown(anchor)) ??
      (current !== null && index.has(current) ? current : null) ??
      rows[0]?.id ??
      null;
    if (next !== anchor) {
      const previous = anchor;
      anchor = next;
      deps.markAnchor(previous, next, false);
    }
  }

  /** The rows a reader sees, from the tree and the folders open. */
  function restate() {
    rows =
      tree === null || expansion === null || shared === null
        ? []
        : shared.visibleRows(tree, expansion);
    index = new Map(rows.map((row, at) => [row.id, at]));
    version += 1;
    settleAnchor();
  }

  /**
   * Whether the rows held would draw the rows drawn now, the same rows in the same order, as a
   * refresh that changes nothing does: drawing such a change moves nothing.
   */
  function drawsSameRows() {
    const held = holder.rows();
    if (rows.length === 0 || held.length === 0 || expansion === null || shared === null) {
      return false;
    }
    const next = shared.visibleRows(shared.buildFileTree(held), expansion);
    return next.length === rows.length && next.every((row, at) => row.id === rows[at]?.id);
  }

  /** The tree again, from the rows held: the first rows decide which folders start open. */
  function rebuild() {
    const held = shared === null ? [] : holder.rows();
    if (shared !== null && expansion === null && held.length > 0 && envelope !== null) {
      expansion = initialExpansion(envelope, options.autoExpandFiles);
      if (current !== null) {
        expansion = shared.revealPath(expansion, current);
      }
    }
    tree = shared !== null && held.length > 0 ? shared.buildFileTree(held) : null;
    restate();
  }

  function clearTimer() {
    if (timer !== null) {
      deps.cancel(timer);
      timer = null;
    }
  }

  // Replies belong to one visible visit. Cancellation releases the GET immediately even
  // when its transport takes time to abort; an old finally cannot release a newer read.
  function cancelRequests() {
    inflight?.abort();
    inflight = null;
    refreshRequest?.abort();
    refreshRequest = null;
    polling = false;
  }

  // A previous visible visit may still be awaiting its POST response. Its reply
  // loses ownership on close, while local reads can observe the job it started.
  function recentMissing() {
    return (
      envelope !== null &&
      envelope.listed_from === null &&
      !missingSettled &&
      askedAt !== null &&
      deps.now() - askedAt < envelope.fresh_for_s * 1000 &&
      error === null &&
      describeFileList(envelope, deps.formatCount).failure === null
    );
  }

  /**
   * Whether the list holds files the tree has none of yet, as a refresh's answer says when
   * another request already listed them: that answer carries no rows, so a read must follow.
   * Not once a read has failed: its error and Retry stand, and the next read waits for the
   * list's freshness window rather than asking again every second (review B1).
   */
  function rowsDue() {
    return (
      error === null &&
      envelope !== null &&
      envelope.listed_from !== null &&
      envelope.fetched > 0 &&
      holder.rows().length === 0
    );
  }

  /** @param {boolean} [now] */
  function scheduleNext(now = false) {
    clearTimer();
    if (!live()) {
      return;
    }
    if (envelope === null) {
      timer = deps.schedule(() => {
        timer = null;
        void poll();
      }, FILES_POLL_MS);
      return;
    }
    timer = deps.schedule(
      () => {
        timer = null;
        void poll();
      },
      now
        ? 0
        : envelope.refreshing || envelope.state === "pending" || recentMissing() || rowsDue()
          ? FILES_POLL_MS
          : Math.max(FILES_POLL_MS, envelope.fresh_for_s * 1000),
    );
  }

  /**
   * A change to the rows held, drawn or held for the reader. A late change to rows already
   * drawn waits for the reader: a list's further pages and a refresh that replaces it. A tree
   * with no rows drawn has nothing to move, so its first rows are drawn whenever they come, as
   * the reader who expanded it expects.
   *
   * @param {boolean} changed
   * @returns {boolean} *changed*
   */
  function take(changed) {
    if (changed && withheld && drawsSameRows()) {
      // A later answer brought back the rows drawn: the offer has nothing to show.
      endOffer("withdrawn");
      withheld = false;
      offerFloats = false;
      rebuild();
    } else if (changed && rows.length > 0 && (withheld || (late() && !drawsSameRows()))) {
      if (!withheld) {
        offerFloats = !lineShown;
        heldSince = deps.now();
      }
      withheld = true;
    } else if (changed) {
      rebuild();
    }
    return changed;
  }

  /** Read the rows past those held. */
  async function poll() {
    if (!live() || polling) {
      return;
    }
    polling = true;
    const controller = new AbortController();
    inflight = controller;
    let again = false;
    try {
      // The shared tree arrives as the panel mounts, long before a reader opens a row; a read
      // that comes first waits for it, so its rows are never taken with nothing to draw them.
      // One in hand is taken at once, so the read is asked for in the same task as ever.
      if (shared === null) {
        const given = deps.tree;
        shared = typeof given === "function" ? await given() : given;
        if (inflight !== controller || controller.signal.aborted || !live()) {
          return;
        }
      }
      const response = await source.read(holder.query(), controller.signal);
      if (inflight !== controller || controller.signal.aborted || !live()) {
        return;
      }
      if (response.status === 200 && isFilesEnvelope(response.body)) {
        envelope = response.body;
        error = null;
        const changed = take(holder.accept(whole(envelope)));
        if (!changed && envelope.offset !== 0 && holder.query().endsWith("offset=0")) {
          // The rows did not follow those held: another list, read again from its start.
          again = true;
        }
      } else {
        error = { operation: "read", message: unavailableText("The list of files") };
      }
    } catch {
      if (inflight !== controller || controller.signal.aborted || !live()) {
        return;
      }
      error = {
        operation: "read",
        message:
          shared === null ? "The changed files could not be drawn." : "The server did not answer.",
      };
    } finally {
      if (inflight === controller) {
        inflight = null;
        polling = false;
      }
    }
    // The first read answered: the tree paints open now, with its rows if the cache had them.
    stopOpening(error === null ? "met" : "failed");
    render();
    if (!again) {
      askIfDue();
    }
    scheduleNext(again);
  }

  /**
   * Ask for the list's refresh: a reader's action, or a cached list that is stale or partial.
   *
   * @param {boolean} retry A press of Retry, which the server's window does not hold.
   */
  async function ask(retry) {
    if (!live() || refreshRequest !== null) {
      return;
    }
    const controller = new AbortController();
    refreshRequest = controller;
    missingSettled = false;
    askedAt = deps.now();
    render();
    try {
      const response = await source.refresh(retry, controller.signal);
      if (controller.signal.aborted || !live()) {
        return;
      }
      const answer = /** @type {{files?: unknown, code?: unknown} | null} */ (response.body);
      if (
        (response.status === 202 || response.status === 200) &&
        answer !== null &&
        isFilesEnvelope(answer.files)
      ) {
        // Its envelope has no rows: it says how the list stands, and the rows held stay,
        // unless it says there is no list, as an absent read does, or lists no files at all,
        // which no read could add a row to. Either is taken as a read's answer would be.
        envelope = { ...answer.files, rows: [] };
        if (envelope.listed_from === null || listsNoFiles(envelope)) {
          take(holder.accept(whole(envelope)));
        }
        missingSettled =
          envelope.listed_from === null && !envelope.refreshing && envelope.state !== "pending";
        // An acknowledgement carries no rows and cannot resolve a comparison read that
        // failed while this request was in flight. Its Retry still belongs to that read.
        if (error?.operation !== "read") {
          error = null;
        }
      } else {
        const code = answer !== null && typeof answer.code === "string" ? answer.code : null;
        error = {
          operation: "refresh",
          message: refreshRefusedText("The refresh of the list of files", code),
        };
      }
    } catch {
      if (controller.signal.aborted || !live()) {
        return;
      }
      error = { operation: "refresh", message: "The request to list the files failed." };
    } finally {
      if (refreshRequest === controller) {
        refreshRequest = null;
      }
    }
    render();
    // An answer that says the list holds files the tree has none of is read at once.
    scheduleNext(rowsDue());
  }

  /**
   * Expansion reads the cache first. A plain list refreshes once per freshness window.
   * A stack owns admission for the individual member jobs its list still needs.
   */
  function askIfDue() {
    if (!live() || error !== null || envelope === null) {
      return;
    }
    if (envelope.reason === "not_github") {
      return;
    }
    if (envelope.state === "current" && envelope.complete) {
      return;
    }
    const windowMs = envelope.fresh_for_s * 1000;
    const due =
      source.refreshDue?.() ??
      (!envelope.refreshing && (askedAt === null || deps.now() - askedAt >= windowMs));
    if (due) {
      void ask(false);
    }
  }

  /**
   * End the walk. One that jumped the page told it the walk would settle there, so a walk
   * that ends any other way than by opening its file says it will not.
   *
   * @param {boolean} [opening] Whether an address for the walk's file is about to open.
   */
  function clearWalk(opening = false) {
    if (walkTimer !== null) {
      deps.cancel(walkTimer);
      walkTimer = null;
    }
    const jumped = walkJumped && walkPath !== null;
    walkPath = null;
    walkJumped = false;
    if (jumped && !opening) {
      deps.page()?.walkCancelled?.();
    }
  }

  /** @param {string} path */
  function mute(path) {
    if (!muted.has(path)) {
      muted.add(path);
      deps.markMuted(path);
    }
  }

  /** @param {string | null} path */
  function markCurrent(path) {
    if (path !== current) {
      const previous = current;
      current = path;
      deps.markCurrent(previous, path);
    }
  }

  /**
   * @param {string} id
   * @param {boolean} focus
   */
  function setAnchor(id, focus) {
    const previous = anchor;
    anchor = id;
    deps.markAnchor(previous, id, focus);
  }

  /**
   * Jump the diff of this pull request's page to a file, when the comparison has it.
   *
   * @param {FilePage} page
   * @param {string} path
   */
  function jumpInPage(page, path) {
    if (page.fileForPath(path).kind === "not_in_comparison") {
      mute(path);
      return;
    }
    // The address follows once the walk stops, so the page shows what it will ask for. A
    // path the route cannot encode gets no address, so nothing would end that claim.
    const settling = deps.routable?.(path) === true;
    if (page.showFile(path, { settling }).kind === "not_in_comparison") {
      mute(path);
    }
  }

  /** The walk stopped: the address names the file it rests on. */
  function settleWalk() {
    const path = walkPath;
    const jumped = walkJumped;
    const opening = path !== null && !disposed;
    clearWalk(opening);
    if (opening) {
      deps.open({ file: path, replace: true, jumped });
    }
  }

  /**
   * A key moved to a file.
   *
   * @param {string} path
   * @param {boolean} repeat
   */
  function walkTo(path, repeat) {
    markCurrent(path);
    const page = deps.page();
    if (page !== null) {
      jumpInPage(page, path);
    }
    if (walkTimer !== null) {
      deps.cancel(walkTimer);
      walkTimer = null;
    }
    walkPath = path;
    walkJumped = page !== null;
    if (repeat) {
      walkTimer = deps.schedule(settleWalk, FILE_WALK_SETTLE_MS);
    } else {
      settleWalk();
    }
  }

  /**
   * Open a file's address, as a click or Enter does: it pushes.
   *
   * @param {string} path
   */
  function openFile(path) {
    clearWalk(true);
    markCurrent(path);
    const page = deps.page();
    if (page !== null && page.fileForPath(path).kind === "not_in_comparison") {
      mute(path);
    }
    deps.open({ file: path, replace: false, jumped: false });
  }

  /** @param {TreeRow} row */
  function toggle(row) {
    if (row.kind !== "folder" || expansion === null || shared === null) {
      return;
    }
    expansion = shared.toggleFolder(expansion, row);
    restate();
    render();
  }

  /** Follow a file already shown by the page, without invalidating an active walk. @param {string | null} path */
  function followCurrent(path) {
    if (disposed) {
      return;
    }
    markCurrent(path);
    if (path !== null && expansion !== null && shared !== null && !index.has(path)) {
      expansion = shared.revealPath(expansion, path);
      restate();
      render();
    }
  }

  return Object.freeze({
    /** Open the tree, then read its cached files before asking for a missing list. */
    expand() {
      if (disposed) {
        return;
      }
      const opens = !expanded;
      if (opens) {
        expanded = true;
        openedAt = deps.now();
        if (holder.rows().length === 0 && live()) {
          // No rows yet, on a first opening or a later one: read the cache before painting
          // open, briefly, since a list GitHub returned meanwhile is there to draw.
          opening = true;
          openTimer = deps.schedule(() => {
            openTimer = null;
            stopOpening("bound");
            render();
          }, FILES_OPEN_HOLD_MS);
        }
        render();
      }
      // Opening is the reader's own: rows the line offered are drawn.
      reveal();
      if (opens || envelope === null) {
        void poll();
      } else {
        askIfDue();
        scheduleNext();
      }
    },
    reveal,
    collapse() {
      if (disposed || !expanded) {
        return;
      }
      expanded = false;
      stopOpening("closed");
      endOffer("closed");
      clearTimer();
      cancelRequests();
      clearWalk();
      render();
    },
    /** @param {boolean} visible */
    setShown(visible) {
      if (disposed || visible === shown) {
        return;
      }
      shown = visible;
      if (!visible) {
        clearTimer();
        cancelRequests();
        clearWalk();
      } else if (expanded) {
        void poll();
      }
    },
    onVisibilityChange() {
      if (disposed) {
        return;
      }
      if (!deps.isVisible()) {
        clearTimer();
        cancelRequests();
        clearWalk();
      } else if (expanded && shown) {
        void poll();
      }
    },
    /** A route selected this file; any earlier delayed keyboard open is obsolete. @param {string | null} path */
    setCurrent(path) {
      clearWalk();
      followCurrent(path);
    },
    /** The diff reported its position; this can be feedback from the active walk itself. */
    followCurrent,
    /** Another route, focused tree, or panel owns the next navigation. */
    cancelWalk: () => clearWalk(),
    /**
     * Move by a key, over the rows a reader sees, folders and files alike. Clamped at the ends,
     * where it opens nothing again.
     *
     * @param {-1 | 1} delta
     * @param {{repeat?: boolean}} [how]
     * @returns {boolean} Whether the key was the tree's.
     */
    move(delta, how = {}) {
      if (disposed || !expanded || rows.length === 0) {
        return false;
      }
      const at = anchor === null ? -1 : (index.get(anchor) ?? -1);
      const target =
        at < 0
          ? delta > 0
            ? 0
            : rows.length - 1
          : Math.max(0, Math.min(rows.length - 1, at + delta));
      if (target === at) {
        return true;
      }
      const row = rows[target];
      setAnchor(row.id, true);
      if (row.kind === "file") {
        walkTo(row.path, how.repeat === true);
      }
      return true;
    },
    /** The key that was walking was let go: the address names the file it rests on. */
    released() {
      if (walkTimer !== null) {
        deps.cancel(walkTimer);
        walkTimer = null;
        settleWalk();
      }
    },
    /** Left: a folder that is open closes; anything else goes to the row that holds it. */
    left() {
      const at = anchor === null ? undefined : index.get(anchor);
      if (disposed || at === undefined) {
        return false;
      }
      const row = rows[at];
      if (row.kind === "folder" && row.expanded) {
        toggle(row);
        return true;
      }
      const parent = shared === null ? null : shared.parentIndex(rows, at);
      if (parent === null) {
        deps.leave();
      } else {
        setAnchor(rows[parent].id, true);
      }
      return true;
    },
    /** Right: a closed folder opens, and an open one goes to its first row. */
    right() {
      const at = anchor === null ? undefined : index.get(anchor);
      if (disposed || at === undefined) {
        return false;
      }
      const row = rows[at];
      if (row.kind !== "folder") {
        return true;
      }
      if (!row.expanded) {
        toggle(row);
      } else if (rows[at + 1] !== undefined && rows[at + 1].depth > row.depth) {
        const child = rows[at + 1];
        setAnchor(child.id, true);
        if (child.kind === "file") {
          walkTo(child.path, false);
        }
      }
      return true;
    },
    /** Enter or Space on the row that holds focus: a folder toggles, and a file opens. */
    activateAnchor() {
      const at = anchor === null ? undefined : index.get(anchor);
      if (disposed || at === undefined) {
        return false;
      }
      const row = rows[at];
      if (row.kind === "folder") {
        toggle(row);
      } else {
        openFile(row.path);
      }
      return true;
    },
    /**
     * A pointer chose a row: a folder toggles, as in the Files tab, and a file opens.
     *
     * @param {string} id
     */
    activate(id) {
      const at = index.get(id);
      if (disposed || at === undefined) {
        return;
      }
      if (anchor !== id) {
        setAnchor(id, false);
      }
      const row = rows[at];
      if (row.kind === "folder") {
        toggle(row);
      } else {
        openFile(row.path);
      }
    },
    /**
     * Focus reached a row by Tab or the pointer: it takes the anchor, and nothing opens.
     *
     * @param {string} id
     */
    focused(id) {
      if (!disposed && anchor !== id && index.has(id)) {
        setAnchor(id, false);
      }
    },
    /** Focus the row that takes Tab, as Right from the pull request's row does. */
    enter() {
      reveal();
      if (disposed || !expanded || anchor === null) {
        return false;
      }
      deps.markAnchor(anchor, anchor, true);
      return true;
    },
    /** Retry an unsuccessful list read or refresh. */
    retry() {
      if (disposed) {
        return Promise.resolve();
      }
      const readAgain = envelope === null || error?.operation === "read";
      error = null;
      if (readAgain) {
        render();
        return poll();
      }
      return ask(true);
    },
    /** Whether a row is one the comparison lacks. @param {string} id */
    isMuted: (id) => muted.has(id),
    current: () => current,
    anchor: () => anchor,
    /** The shared tree, once a read has had it: the paint windows its rows with it. */
    tree: () => shared,
    dispose() {
      disposed = true;
      stopOpening("closed");
      endOffer("closed");
      clearTimer();
      clearWalk();
      cancelRequests();
    },
    snapshot: () => ({
      expanded,
      opening,
      withheld,
      rows: rows.length,
      held: holder.rows().length,
      anchor,
      current,
      walking: walkTimer !== null ? walkPath : null,
      timer: timer === null ? null : "poll",
      muted: [...muted],
    }),
  });
}

/**
 * Which pull requests' rows are expanded, and why: a reader's own click or key, or the row of
 * the file address the pane shows. An address opens its owner temporarily. Pure.
 */
export function createRowExpansion() {
  /** @type {Map<number, "reader" | "shown">} */
  const by = new Map();
  /** @type {number | null} */
  let shownNumber = null;
  /** @type {string | null} */
  let shownFile = null;
  return Object.freeze({
    /** @param {number} number */
    isExpanded: (number) => by.has(number),
    /**
     * A reader's click on the row: it opens its files, or closes them.
     *
     * @param {number} number
     * @returns {boolean} Whether the row is now expanded.
     */
    toggle(number) {
      if (by.has(number)) {
        by.delete(number);
        return false;
      }
      by.set(number, "reader");
      return true;
    },
    /**
     * A reader's Right, or opening a file of it: it opens, and stays open.
     *
     * @param {number} number
     * @returns {boolean} Whether it changed.
     */
    expand(number) {
      const had = by.has(number);
      by.set(number, "reader");
      return !had;
    },
    /** @param {number} number @returns {boolean} Whether it changed. */
    collapse(number) {
      return by.delete(number);
    },
    /**
     * A file of *number* holds the pane, or none does. Its row opens. A previously shown
     * file's row closes again if the address was what opened it.
     *
     * @param {number | null} number
     * @param {string | null} file The file path the address names, or null for a PR preview.
     * @returns {{expand: number[], collapse: number[]}}
     */
    shown(number, file) {
      /** @type {{expand: number[], collapse: number[]}} */
      const changes = { expand: [], collapse: [] };
      const moved = number !== shownNumber;
      const opens = file !== null && (moved || file !== shownFile);
      if (moved && shownNumber !== null && by.get(shownNumber) === "shown") {
        by.delete(shownNumber);
        changes.collapse.push(shownNumber);
      }
      shownNumber = number;
      shownFile = file;
      if (opens && number !== null && !by.has(number)) {
        by.set(number, "shown");
        changes.expand.push(number);
      }
      return changes;
    },
    snapshot: () => Object.fromEntries(by),
  });
}
