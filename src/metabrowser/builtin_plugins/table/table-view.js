// The table view: one table of a tabular source, drawn from the table routes
// (/api/plugin/table/{schema,rows,record,card}) and steered by its address.
//
// A source plugin mounts it for its kind's Table view (`mountTable`, which index.js
// exports to a plugin that requires `table`). The view owns no data: the schema route
// says what the columns are and which sort and filter, the rows route answers each
// question the address asks, a page at a time, and the record and card routes answer
// one row. What the view decides (the state the address holds, how a cell is drawn, which
// columns fit, which rows the window draws, where a key moves the focus) is table-model.js,
// pure functions that tests/dom/table-view-session.js runs with this module from the
// command line.
//
// Layout. A toolbar (search, filter chips, the count, columns), then the grid in a scroll
// box of its own, so its header stays put and its window can be computed from its own
// scroll; the record opens in place of the grid, with a way back to it, as paraverse's
// browser opens one.
//
// Drawn whole or windowed (plan Decision 11). A table of at most WHOLE_TABLE_MAX_ROWS rows
// is read whole and every row drawn, so find in page, select all, copy, and print are the
// browser's. A larger one draws only the rows near the view over two spacers, at one fixed
// row height, reading the next page as the reader nears the last row held. There, Search
// stands in for find in page, Shift with Up, Down, Home, or End selects rows that copy as
// tab-separated values (a chord such as Command-A stays the browser's), and print draws
// every row held, saying on the page when rows past them were not read, as
// docs/arch-large-content-rendering.md asks of a windowed view. Either way the table is a
// role="grid", since its rows take focus and can be selected.
//
// The keyboard. The grid is one Tab stop with roving focus: Up and Down, or `k` and `j`,
// move a row; Left and Right move from the row to its cells, so a link in a cell is
// reachable; Enter on the row opens its record, and on a cell follows its link. Up from
// the first row moves to the header, whose sort and menu buttons Left and Right cross, so
// a column's controls add no Tab stop (keyStep in table-model.js).
//
// The place. Each history entry keeps its scroll and focused row, so Back to the table and
// a reload return to them. The browser bounds history writes (Chrome ignores those past
// 200 in 10 seconds, pushes too, and WebKit throws past 100 in 30), so the place is written
// only when it matters: before the view navigates, when the page is hidden, and once a
// pause after the last move or scroll (PLACE_SAVE_MS), never a key press each.
//
// A new answer to the same question (`refresh()`, for a source that changes under the
// view) keeps the reader where they were, by row key: the focused row, the row at the top
// of the view, and the selection.

import {
  ABSENT_TEXT,
  cellExportValue,
  columnWidths,
  countText,
  EMPTY_STATE,
  FILTER_OP_LABELS,
  FILTER_OPS,
  filterLabel,
  fitColumns,
  formatCount,
  isFiltered,
  joinPage,
  jsonValue,
  keyStep,
  literalField,
  liveFailure,
  liveMerge,
  livePillText,
  MAX_CURSOR_ANCHORS,
  MAX_RETAINED_ROWS,
  mergeEarlierWindow,
  noMatchText,
  pageNotes,
  parseState,
  planSegmentLoad,
  presentCell,
  rebaseSegmentToRow,
  reconcileState,
  recordAnchor,
  resolveScrollWindow,
  rowPosition,
  rowsCsv,
  rowsJson,
  rowsParams,
  rowsTsv,
  SEGMENT_REBASE_PX,
  SUBTABLE_INLINE_MAX_ROWS,
  SUBTABLE_PREVIEW_COLS,
  SUBTABLE_PREVIEW_ROWS,
  sameRows,
  sortRefused,
  stateQuery,
  trimRetainedWindow,
  withColumns,
  withFilter,
  withoutFilter,
  withRecord,
  withRef,
  withSearch,
  withSort,
} from "./table-model.js";

/** @typedef {import("./table-model.js").TableState} TableState */
/** @typedef {import("./table-model.js").TableField} TableField */
/** @typedef {import("./table-model.js").TableRow} TableRow */
/** @typedef {import("./table-model.js").TablePage} TablePage */
/** @typedef {import("./table-model.js").GridFocus} GridFocus */
/** @typedef {import("./table-model.js").CursorAnchor} CursorAnchor */
/** @typedef {import("./table-model.js").ScrollWindowLayout} ScrollWindowLayout */
/** @typedef {import("./table-model.js").SubtableView} SubtableView */
/** @typedef {{id: string, label: string, estimate?: number | null}} SiblingTable */
/** @typedef {Readonly<{label: string, path: string, query: string}>} TableReturnState */

export { MAX_CURSOR_ANCHORS, MAX_RETAINED_ROWS, SEGMENT_REBASE_PX };

// ── Bounds and timings ────────────────────────────────────────
//
// Measured with tests/dom/table-view-measure.mjs in headless Chrome on a shared
// 4-processor Linux container (2026-11-20), over generated tables of 12 columns of short
// text, numbers, dates, and booleans, one line a row, in a 1,280 x 800 window, three
// opens of each; rerun it for the current numbers.

// The most rows a table may hold and still be read and drawn whole, keeping the browser's
// own find, select all, copy, and print. Drawing a whole table is linear in its rows, and
// layout is most of it: from the last answer to laid out, at a load average near 2, 500
// rows took 64 to 93 ms, 1,000 rows 159 to 201 ms, and 2,000 rows 279 to 329 ms, and at a
// load average of 4 to 5 about half as long again, where the first window of a windowed
// table of 50,000 rows took 7 to 32 ms. Five hundred rows keeps a whole table under the
// 0.2 s past which a click stops feeling immediate on a busy machine as well as an idle
// one; a thousand reached it.
export const WHOLE_TABLE_MAX_ROWS = 500;

// Rows the first request asks for: a screen of them several times over, so a windowed
// table scrolls a while before its next request, in one answer the server encodes in a
// few milliseconds (TABLE_PAGE_ROWS_DEFAULT's measurement in table_source.py).
export const FIRST_PAGE_ROWS = 200;

// Rows each later request asks for: as many as the route gives at once
// (TABLE_PAGE_ROWS_MAX), so a table of WHOLE_TABLE_MAX_ROWS is read in two requests and a
// long scroll asks seldom.
//
// Both are what the view asks, not what it gets: a page of wide rows carries fewer
// (TABLE_PAGE_CELLS_MAX), and its `limit` says how many. The view counts the rows that
// came and reads on from `next_after` until the table, or the window's need, is met.
export const NEXT_PAGE_ROWS = 1000;

// A row's height before the first drawn row is measured, by its line count, so the
// window's first draw places its spacers where they end up: one line of the 14 px body
// text with the cell's padding measured 32.2 px in Chrome 152 (2026-11-20), and two lines
// 52.2 px. The view measures its first drawn row and uses that, drawing the window again
// when the estimate was more than half a pixel off, so tests/test_table_view_chrome.py
// checks that each estimate is within that of what Chrome measures.
export const ROW_HEIGHT_ESTIMATE_PX = Object.freeze({ 1: 32, 2: 52 });

// Rows the window draws past each edge of the view, so a scroll the compositor moves
// ahead of the page's own redraw shows rows already drawn: twelve rows is about a third
// of a view in the default window, more than a wheel step moves. Redrawing a window of the
// view's rows and twelve past each edge, 41 rows of 12 columns, took 1.5 to 8.1 ms a step
// while scrolling, and 1.7 to 6.6 ms at a load average near 2.
export const ROWS_OVERSCAN = 12;

// How near the last row held, in rows, the window comes before the next page is read.
export const READ_AHEAD_ROWS = 100;

// Rows held. A windowed table bounds its retained decoded rows to MAX_RETAINED_ROWS (4,000
// rows, defined and measured in table-model.js: ~1.5 MB for 12-column wire rows, giving
// four full NEXT_PAGE_ROWS pages of instant upward scroll buffer) while saving page-boundary
// cursor anchors (up to MAX_CURSOR_ANCHORS) to reload earlier segments on upward scroll and
// rebasing the physical scroll origin at SEGMENT_REBASE_PX (8,000,000 px) so `tbody` height
// stays below Chrome's 16,777,214 CSS px 2x element-height clamp. Historical unbounded
// measurement with tests/dom/table-view-measure.mjs's `held` mode in headless Chrome 152 on
// the shared 4-processor container (2026-11-20): at 139,676 rows of 12 columns the JS heap
// reached 38.8 MB (window redraw 1.7 to 14.2 ms), and at 500,000 rows of 2 columns 83.5 MB
// with a 16 million pixel scroll box — bounding retention keeps heap flat past those scales.

// Maximum logical rows a live refresh walks from row 0 under a new generation before
// resetting cleanly to the first page instead of issuing dozens of sequential page reads.
const MAX_LIVE_REFRESH_WALK_ROWS = MAX_RETAINED_ROWS * 4;
// Defensive cap when restoring a saved history place after Back or reload.
const MAX_PLACE_RESTORE_ROWS = 50_000;
// Maximum sequential page requests one demand-driven anchor reload/jump may issue.
const MAX_SEGMENT_FETCH_PAGES = 32;

// The most rows a printout of a windowed table draws: about what a table drawn whole may
// be, a few times over. Drawing every row held for print is linear in them and stops the
// page while it runs, as drawing a table whole is (WHOLE_TABLE_MAX_ROWS): in the
// measurement above, 10,200 rows took 3.4 s from `beforeprint` to laid out, 50,200 rows
// 6.8 to 15.7 s, and 500,000 rows of 2 columns 21.5 s, where 2,000 rows drawn whole took
// 0.28 to 0.33 s. Past it the printout says which rows it holds and how to print others.
export const PRINT_MAX_ROWS = 2000;

// The pause after the reader stops typing in Search before the table asks again: the same
// a quarter-second the shell's filter fields wait.
export const SEARCH_DEBOUNCE_MS = 250;

// How long the pointer rests on a reference before its hover card is read, and how long
// after it leaves before the card is put away.
export const CARD_DELAY_MS = 300;

// The pause after the last move of the focus or scroll before the place is written to the
// history entry. A held key or a long scroll restarts it, so it writes once, after it
// stops: well under WebKit's 100 history writes in 30 seconds, the stricter of the two
// engines' bounds, however long the reader keeps moving. Half a second is past a key's
// repeat interval (about 33 ms at a fast rate) and a wheel's gaps, and short of the time
// a reader takes to reach for Reload; the page's hiding writes it at once too.
export const PLACE_SAVE_MS = 500;

// How long the view gathers `file.changed` events before it reads its rows again. The
// window is bounded, as createInventoryWatch's is (static/inventory-scope.js): the first
// change starts it and later ones join it without extending it, so a writer that never
// pauses still gets a refresh every window. The server polls a watched file at most
// every FILE_WATCH_MIN_SPACING_S (metabrowser.file_watches), so two polls a window apart
// make one read here; a refresh reads the rows held, which for a table drawn whole is up
// to WHOLE_TABLE_MAX_ROWS rows in two requests.
export const LIVE_COALESCE_MS = 300;

// How far apart two live refreshes are, in multiples of what the last one took: the next
// starts no sooner than this many times the last's duration after a change, nor sooner
// than LIVE_COALESCE_MS. A refresh's cost is the server's, and for a delimited file it is
// a parse of the whole file at each new generation (the parse cache is keyed by it):
// measured for review A of #675 on a shared 4-core container at a load near 8, the read
// after one line appended to a 15 MB, 199,096-row CSV took 0.47 to 0.66 s, and to a 1 MB
// one 0.05 s. At twice the duration a writer that never pauses keeps the server reading
// for a tab at most a third of the time, and a cheap file still refreshes every window.
export const LIVE_COST_SPACING = 2;

// How long a changed or arrived row keeps its flash: the length of the shared
// `tree-row-flash-in` animation in static/styles.css, after which a row drawn again by a
// scroll is drawn plainly.
export const LIVE_FLASH_MS = 900;

// Maximum bounded scan slices automatically requested while a deep filtered search has
// found zero matches yet and the tab is visible; after this ceiling (or on Stop) a manual
// resume button takes over so runaway scans cannot spin indefinitely.
export const SEARCH_AUTO_SLICES = 16;

/** Bounded LRU capacity for reference hover card responses per mounted table. */
const CARDS_MAX_ENTRIES = 128;

/** The history state key under which the view keeps its scroll and focused row. */
const PLACE_KEY = "metabrowserTablePlace";
/** The ephemeral history state key carrying the parent table return target across drill-downs. */
const RETURN_KEY = "metabrowserTableReturn";
/**
 * Frames a saved place is tried for before it is given up: a fresh load lays the scroll
 * box out within a frame or two of the first draw, and a place the box can no longer
 * reach (a table that shrank) is not chased.
 */
const PLACE_TRIES = 10;
/** Links made and kept for reuse, a few dozen, the filter values of a drawing's columns. */
const HREFS_KEPT = 64;
/** A key no source mints, which a row's record link holds until its key replaces it. */
const RECORD_SLOT = "__record__";
/**
 * A cell's horizontal padding, both sides, where nothing is laid out to measure it, as in
 * the browserless session: --panel-cell-padding's 0.6rem twice, rounded up. A browser
 * measures it from a probe that carries that padding (measureCh).
 */
const CELL_PAD_PX = 20;

/**
 * What the view needs from its host: the SDK, and the platform services it uses, so the
 * browserless session can supply its own.
 *
 * @typedef {{
 *   fetchPluginData: Window["metabrowser"]["fetchPluginData"],
 *   navigation: Window["metabrowser"]["navigation"],
 *   fileTypeIcon: Window["metabrowser"]["fileTypeIcon"],
 *   tooltip?: Window["metabrowser"]["tooltip"],
 *   escapeHtml: Window["metabrowser"]["escapeHtml"],
 *   watchFile?: Window["metabrowser"]["watchFile"],
 *   anchoredScrollTop: Window["metabrowser"]["anchoredScrollTop"],
 *   menus: MetabrowserMenus,
 *   icons?: Window["metabrowser"]["icons"],
 *   showCopyResult?: Window["metabrowser"]["showCopyResult"],
 *   renderMarkdown?: (container: HTMLElement, markdown: string) => void,
 * }} TableSdk
 */
/**
 * @typedef {{
 *   sdk?: TableSdk,
 *   window?: Pick<Window, "addEventListener" | "removeEventListener" | "requestAnimationFrame" | "cancelAnimationFrame" | "setTimeout" | "clearTimeout" | "getSelection"> & {performance?: Pick<Performance, "now">, navigator?: {clipboard?: {writeText?: (text: string) => Promise<void>}}},
 *   history?: Pick<History, "back" | "replaceState" | "state"> & {length?: number},
 *   location?: Pick<Location, "search">,
 *   document?: Document,
 * }} TableHost
 */
/**
 * @typedef {{
 *   key: string,
 *   positional: boolean,
 *   label?: string,
 *   source_path?: string,
 *   diagnostics?: string[],
 *   field_diagnostics?: Record<string, string[]>,
 *   body_markdown?: string | null,
 *   generation_moved?: boolean | null,
 *   cells: Record<string, unknown>,
 *   referenced_by: Array<{table: string, table_label?: string, fields: string[], to: string[], count: number, count_complete: boolean}>,
 * }} RecordAnswer
 */
/**
 * @typedef {{
 *   ready: Promise<void>,
 *   dispose(): void,
 *   suspend(): void,
 *   resume(): void,
 *   state(): TableState,
 *   refresh(options?: {generation?: string, live?: boolean}): Promise<boolean | void>,
 * }} TableHandle
 */
/**
 * What a source's view hands the table: the address of the table, and how to draw a
 * JSON value or Markdown body in a record, which the table plugin, needing no other
 * plugin, cannot. The structured plugin passes its inline tree; without it a JSON value
 * is its text.
 *
 * @typedef {{
 *   path: string,
 *   table?: string,
 *   tableLabel?: string,
 *   collectionRoot?: string,
 *   catalogAddress?: {path: string, query?: string, fragment?: string},
 *   catalogLabel?: string,
 *   siblingTables?: ReadonlyArray<SiblingTable>,
 *   openCollectionAddress?: (
 *     target: {path: string, query: string, fragment?: string},
 *     options?: {state?: Record<string, unknown> | null},
 *   ) => void,
 *   rowAction?: {label: string, render(key: string, position: number | null): HTMLButtonElement | null},
 *   renderJson?: (container: HTMLElement, value: unknown, meta?: {field: TableField, record: RecordAnswer}) => ({dispose?: () => void, suspend?: () => void, resume?: () => void} | void),
 *   renderMarkdown?: (container: HTMLElement, markdown: string, meta?: {record: RecordAnswer}) => ({dispose?: () => void, suspend?: () => void, resume?: () => void} | void),
 *   live?: "watch" | "external",
 *   onGenerationChange?: (generation: string) => void,
 * }} TableContext
 */

/**
 * Mount the table at *ctx.path*, the address of one table, into *container*.
 *
 * @param {HTMLElement} container
 * @param {TableContext} ctx
 * @param {TableHost} [host]
 * @returns {TableHandle}
 */
export function mountTable(container, ctx, host = {}) {
  const sdk = /** @type {TableSdk} */ (host.sdk ?? window.metabrowser);
  const win = host.window ?? window;
  const history = host.history ?? window.history;
  const loc = host.location ?? window.location;
  const doc = host.document ?? container.ownerDocument ?? document;
  const path = ctx.path;
  const abort = new AbortController();
  let disposed = false;
  let suspended = false;
  let suspendedScrollTop = 0;
  let lastSuspendedWidth = -1;
  let layoutDirtyWhileSuspended = false;
  let lastObservedWidth = -1;
  let lastObservedHeight = -1;

  // ── State ────────────────────────────────────────────────────
  /** @type {TableState} */
  let state = stateFromAddress();
  /** @type {ReadonlyArray<TableField>} */
  let fields = [];
  /** @type {string[]} */
  let defaultColumns = [];
  /** @type {Map<string, TableField>} */
  let fieldsByName = new Map();
  /** The retained rows for the current question, in order, starting at `baseIndex`. @type {TableRow[]} */
  let rows = [];
  /** 0-based logical row offset of `rows[0]` in the current query's result stream. */
  let baseIndex = 0;
  /** Highest logical exclusive row end reached in the current query (`>= baseIndex + rows.length`). */
  let highWater = 0;
  /** First logical row mapped to pixel 0 of the physical scroll segment (`0` below SEGMENT_REBASE_PX). */
  let segmentStart = 0;
  /** Saved page-boundary cursor anchors (`index: 0` always has `after: null`). @type {CursorAnchor[]} */
  let anchors = [Object.freeze({ index: 0, after: null })];
  /** The answer held: the first page's count and columns, the last's cursor, and the retained rows (`rows`). @type {(TablePage & {rows: TableRow[]}) | null} */
  let page = null;
  /** The table id the schema answered for, "" for a source that is its own table. */
  /** @type {string | null} */
  let tableId = null;
  /** The generation whose field metadata is mounted. @type {string | null} */
  let schemaGeneration = null;
  /** The question `page` answers, whose rows its `next_after` continues. @type {TableState} */
  let answered = state;
  /** @type {string[]} */
  let columns = [];
  /** @type {Record<string, number>} */
  let widths = Object.create(null);
  let widthsFiltered = false;
  let lastScrollLeft = 0;
  /** @type {1 | 2} */
  let rowLines = 1;
  let windowed = false;
  let rowHeight = /** @type {number} */ (ROW_HEIGHT_ESTIMATE_PX[1]);
  let rowHeightMeasured = false;
  /** Cached `thead` height in pixels; invalidated on header, layout, or metric changes. @type {number | null} */
  let theadHeight = null;
  /**
   * Persistent spacer rows bracketing the drawn window; mutated in place rather than
   * recreated on every scroll frame.
   * @type {{tr: HTMLTableRowElement, td: HTMLTableCellElement, height: number, span: number} | null}
   */
  let beforeSpacer = null;
  /** @type {{tr: HTMLTableRowElement, td: HTMLTableCellElement, height: number, span: number} | null} */
  let afterSpacer = null;
  /** @type {{visible: string[], hidden: string[], pinned: boolean}} */
  let fit = { visible: [], hidden: [], pinned: false };
  /** @type {{start: number, end: number}} */
  let drawn = { start: 0, end: 0 };
  /** @type {GridFocus} */
  let focus = { row: 0, col: -1 };
  /** @type {{anchor: number, head: number} | null} */
  let selection = null;
  let loadSeq = 0;
  /** @type {AbortController | null} */
  let loading = null;
  /** @type {AbortController | null} */
  let scanLoading = null;
  let readingMore = false;
  // A scan with no matches pauses so automatic read-ahead cannot chase it indefinitely,
  // while demand-driven auto-continuation advances bounded slices up to SEARCH_AUTO_SLICES.
  let scanPaused = false;
  let autoScanActive = false;
  let autoScanStopped = false;
  let autoScanSlices = 0;
  /** @type {ReturnType<typeof setTimeout> | 0} */
  let autoScanTimer = 0;
  let autoScanFrame = 0;
  let metricsFrame = 0;
  /** Whether reading the next page failed, so scrolling does not ask again. */
  let moreFailed = false;
  /** Whether a keyboard move targeted an evicted row whose focus should restore on mount. */
  let pendingFocusRestore = false;
  /** Most recent non-final page size returned for NEXT_PAGE_ROWS requests (byte-cap aware). */
  let observedPageRows = NEXT_PAGE_ROWS;
  let printing = false;
  /**
   * The query of the record entry this view pushed, so its Back link returns to the
   * table entry behind it; null when the record was not opened from this table's grid.
   * @type {string | null}
   */
  let pushedRecord = null;
  /** @type {Map<number, HTMLTableRowElement>} */
  const rowElements = new Map();
  /** @type {Map<string, Promise<unknown>>} */
  const cards = new Map();
  /** @type {Map<string, string>} */
  const hrefs = new Map();
  /** @type {{before: string, after: string} | null} */
  let recordTemplate = null;

  // Live: the file watch, and what a change does while it is on or paused.
  /** @type {(() => void) | null} */
  let unwatch = null;
  let paused = false;
  /** Changes held back while paused. */
  let heldBack = 0;
  /** Whether a live change was queued, in flight, or received while paused. */
  let liveDirty = false;
  /** Latest externally-published generation waiting for a live refresh. @type {string | null} */
  let pendingExternalGeneration = null;
  /** Permission-to-commit token for live work; incremented on pause and disposal. */
  let liveEpoch = 0;
  /** Active AbortController for an in-flight live read, so Pause cancels only live work.
   * @type {AbortController | null} */
  let liveLoading = null;
  /** Active AbortController for an in-flight live record read, so Pause cancels it too.
   * @type {AbortController | null} */
  let liveRecordLoading = null;
  /** Active AbortController for an in-flight non-live rows read, so live work defers to it.
   * @type {AbortController | null} */
  let userLoading = null;
  /** @type {ReturnType<typeof setTimeout> | 0} */
  let liveTimer = 0;
  let refreshing = false;
  let refreshAgain = false;
  /** Keys of rows that flash when they are next drawn. @type {Set<string>} */
  let flashing = new Set();
  /** @type {ReturnType<typeof setTimeout> | 0} */
  let flashTimer = 0;
  /** A notice that outlives a redraw: a live refresh that failed, or a column the view dropped. @type {HTMLElement | null} */
  let liveNotice = null;
  /** @type {HTMLElement | null} */
  let stateNotice = null;
  /** The open record's cells and details as last drawn, and whether it may now be another row. */
  let shownRecord = { key: "", cells: "", details: "", moved: false };
  /** The open record header's actions container for Prev/Next sync. @type {HTMLElement | null} */
  let recordActionsEl = null;
  /** How long the last live refresh took, in ms: the next is spaced by it. */
  let liveCost = 0;
  /** A change arrived while the page was hidden: one refresh when it is shown. */
  let hiddenHeld = false;
  /** Whether a failed refresh has been announced, so it does not repeat. */
  let failureAnnounced = false;
  /** A notice that the file's watch was refused, so the table does not follow it. @type {HTMLElement | null} */
  let watchNotice = null;
  /** Ephemeral return target captured from history.state when drilled into from a parent table. @type {TableReturnState | null} */
  let activeReturn = readReturnState(history.state);
  /** The open record's controls by a name that survives a redraw, to put focus back on. @type {Map<string, HTMLElement>} */
  let recordControls = new Map();
  /** What the open record's JSON values and Markdown body drew, suspended/released with the record. @type {Array<{dispose?: () => void, suspend?: () => void, resume?: () => void}>} */
  let recordMounts = [];
  /** Schema metadata updated while a record is open; forces the next live record redraw even if cells match. */
  let recordSchemaDirty = false;

  // ── Markup ───────────────────────────────────────────────────
  const root = el("div", { class: "table-view" });
  const toolbar = el("div", { class: "table-toolbar" });
  const search = /** @type {HTMLInputElement} */ (
    el("input", {
      class: "field table-search",
      type: "search",
      placeholder: "Search",
      "aria-label": "Search rows",
      spellcheck: "false",
    })
  );
  const chips = el("span", { class: "table-chips" });
  const clearAllButton = el(
    "button",
    { type: "button", class: "btn table-clear-all", hidden: "" },
    "Clear all",
  );
  const status = el("span", { class: "table-status" });
  const fitNote = el("button", { type: "button", class: "table-fit-note", hidden: "" });
  const columnsButton = el(
    "button",
    {
      type: "button",
      class: "btn table-columns-button",
      "aria-haspopup": "dialog",
      "aria-expanded": "false",
    },
    "Columns",
  );
  const exportButton = el(
    "button",
    {
      type: "button",
      class: "btn table-export-button",
      "aria-haspopup": "dialog",
      "aria-expanded": "false",
    },
    "Copy",
  );
  // Shown once the file's watch is live; pressing it pauses the table, and again resumes
  // it. Its label is its state, and its accessible name the action. The record pane has
  // its own, since the toolbar is hidden while a record shows.
  const livePill = el("button", { type: "button", class: "btn table-live-pill", hidden: "" });
  const recordPill = el("button", { type: "button", class: "btn table-live-pill", hidden: "" });
  // After the fit note, and before Columns, which its own margin holds at the toolbar's
  // end, so neither moves as the Live pill comes and goes; once shown, it keeps its slot
  // while hidden (styles.css).
  /** @type {HTMLAnchorElement | null} */
  let returnLinkEl = null;
  if (activeReturn || ctx.catalogAddress) {
    returnLinkEl = /** @type {HTMLAnchorElement} */ (parentLink("table-catalog-link", "#", ""));
    toolbar.append(returnLinkEl);
    syncToolbarNav();
  }
  /** @type {HTMLElement | null} */
  let siblingButton = null;
  const siblingList =
    Array.isArray(ctx.siblingTables) &&
    ctx.siblingTables.length > 1 &&
    ctx.table !== undefined &&
    ctx.siblingTables.some((item) => item.id === ctx.table)
      ? ctx.siblingTables
      : null;
  if (siblingList) {
    const activeSibling = siblingList.find((item) => item.id === ctx.table);
    const switcherLabel = activeSibling?.label ?? currentTableLabel();
    const caret = el("span", { class: "chip-menu-caret", "aria-hidden": "true" });
    caret.innerHTML =
      sdk.icons?.withClass?.("toggle", "toggle-chevron") ?? sdk.icons?.toggle ?? "▾";
    siblingButton = el(
      "button",
      {
        type: "button",
        class: "chip chip-menu-trigger disclosure-toggle table-sibling-switcher",
        "aria-haspopup": "menu",
        "aria-expanded": "false",
        "aria-label": `Switch table (${switcherLabel})`,
      },
      el("span", { class: "table-sibling-label" }, switcherLabel),
      caret,
    );
    toolbar.append(siblingButton);
  }
  toolbar.append(
    search,
    chips,
    clearAllButton,
    status,
    fitNote,
    livePill,
    columnsButton,
    exportButton,
  );
  const notes = el("div", { class: "table-notes" });
  /** On paper only: which rows a windowed table printed, when rows past them were not read. */
  const printNote = el("p", { class: "table-print-note" });
  const scroller = el("div", { class: "table-scroll" });
  const table = /** @type {HTMLTableElement} */ (el("table", { class: "data-grid" }));
  const colgroup = el("colgroup", {});
  const thead = el("thead", {});
  const tbody = el("tbody", {});
  table.append(colgroup, thead, tbody);
  scroller.append(table);
  const recordPane = el("div", { class: "table-record", hidden: "" });
  const live = el("div", { class: "sr-only", "aria-live": "polite" });
  root.append(toolbar, notes, printNote, scroller, recordPane, live);
  container.replaceChildren(root);
  /** The open menu, and the control that opened it. @type {{menu: HTMLElement, opener: HTMLElement} | null} */
  let openMenu = null;
  // The Columns and header menus close as every menu does (docs/design-system.md, "Every
  // Menu Closes Alike"): a press, focus, or the window leaving the menu and its opener, or
  // Escape, which gives focus back to the opener; its opener's click toggles it.
  const dismissal = sdk.menus?.dismissible({
    name: "table-menu",
    trigger: () => openMenu?.opener ?? null,
    inside: (node) => Boolean(openMenu?.menu.contains(node)),
    isOpen: () => openMenu !== null,
    close: () => closeMenu(false),
  });

  // ── The address ──────────────────────────────────────────────

  /** @returns {TableState} */
  function stateFromAddress() {
    const current = sdk.navigation.current();
    if (!current || normalPath(current.path) !== normalPath(path)) {
      return EMPTY_STATE;
    }
    return parseState(current.query ?? "");
  }

  /** @param {TableState} next */
  function scopedStateQuery(next) {
    const query = stateQuery(next);
    if (ctx.table === undefined) {
      return query;
    }
    const scoped = new URLSearchParams(query);
    scoped.set("table", ctx.table);
    return scoped.toString();
  }

  /** @returns {string} */
  function currentTableLabel() {
    if (typeof ctx.tableLabel === "string" && ctx.tableLabel.trim()) {
      return ctx.tableLabel.trim();
    }
    if (typeof ctx.table === "string" && ctx.table.trim()) {
      return ctx.table.trim();
    }
    const clean = normalPath(path);
    const slash = clean.lastIndexOf("/");
    return (slash >= 0 ? clean.slice(slash + 1) : clean) || "Table";
  }

  /** @returns {Record<string, unknown>} */
  function buildReturnState() {
    return {
      [RETURN_KEY]: {
        label: currentTableLabel(),
        path,
        query: scopedStateQuery(state),
      },
    };
  }

  /** @param {{path: string, table: string | null}} target @returns {{path: string, query: string}} */
  function subtableAddress(target) {
    return {
      path: target.path,
      query: target.table ? new URLSearchParams({ table: target.table }).toString() : "",
    };
  }

  function syncToolbarNav() {
    if (!returnLinkEl) {
      return;
    }
    if (activeReturn) {
      const dest = activeReturn.query
        ? { path: activeReturn.path, query: activeReturn.query }
        : { path: activeReturn.path };
      returnLinkEl.setAttribute("href", sdk.navigation.href(dest));
      returnLinkEl.classList.remove("table-catalog-link");
      returnLinkEl.classList.add("table-return-link");
      returnLinkEl.replaceChildren(
        el("span", { class: "parent-nav-arrow", "aria-hidden": "true" }, "←"),
        ` ${activeReturn.label}`,
      );
      returnLinkEl.hidden = false;
      return;
    }
    if (ctx.catalogAddress) {
      returnLinkEl.setAttribute("href", sdk.navigation.href(ctx.catalogAddress));
      returnLinkEl.classList.remove("table-return-link");
      returnLinkEl.classList.add("table-catalog-link");
      returnLinkEl.replaceChildren(
        el("span", { class: "parent-nav-arrow", "aria-hidden": "true" }, "←"),
        ` ${ctx.catalogLabel || "Tables"}`,
      );
      returnLinkEl.hidden = false;
      return;
    }
    returnLinkEl.hidden = true;
  }

  /**
   * Put *next* in the address and show it. A step the reader takes (a sort, a filter, a
   * record) is an entry Back returns from; typing in Search replaces the entry.
   *
   * @param {TableState} next
   * @param {{replace?: boolean}} [how]
   */
  function go(next, how = {}) {
    // The place belongs to the entry the reader leaves: written to it now, or, for an entry
    // replaced, not at all.
    if (how.replace) {
      cancelPlace();
    } else {
      flushPlace();
    }
    const query = scopedStateQuery(next);
    const liveReturn = how.replace ? readReturnState(history.state) : null;
    const openOpts = liveReturn
      ? { replace: true, state: { ...(history.state ?? {}), [RETURN_KEY]: liveReturn } }
      : { replace: Boolean(how.replace) };
    void sdk.navigation
      .open(query ? { path, query } : { path }, openOpts)
      .catch((/** @type {unknown} */ error) => {
        console.warn("metabrowser table: could not put the table's state in the address", error);
      });
    apply(next);
  }

  /** @param {TableState} next */
  function href(next) {
    const query = scopedStateQuery(next);
    let made = hrefs.get(query);
    if (made === undefined) {
      made = sdk.navigation.href(query ? { path, query } : { path });
      if (hrefs.size >= HREFS_KEPT) {
        hrefs.clear();
      }
      hrefs.set(query, made);
    }
    return made;
  }

  /**
   * A row's record link: the table's address with the row's key as `record`. Each row's
   * differs from the next only in its key, so one address is made per drawing and each
   * row's key put in its place, rather than one per row.
   *
   * @param {string} key
   */
  function recordHref(key) {
    if (recordTemplate === null) {
      const address = href(withRecord(state, RECORD_SLOT));
      // Other query values (including the collection table's name) can equal the slot.
      const at = address.search(/[?&]record=/) + "?record=".length;
      recordTemplate = {
        before: address.slice(0, at),
        after: address.slice(at + RECORD_SLOT.length),
      };
    }
    const encoded = new URLSearchParams({ k: key }).toString().slice(2);
    return `${recordTemplate.before}${encoded}${recordTemplate.after}`;
  }

  /** @param {{path: string, query?: string}} current */
  function matchesCurrentAddress(current) {
    if (normalPath(current.path) !== normalPath(path)) {
      return false;
    }
    if (ctx.table === undefined) {
      return true;
    }
    const currentParams = new URLSearchParams(current.query ?? "");
    const qTable = currentParams.get("table");
    if (qTable === ctx.table) {
      return true;
    }
    // Single-table auto-open mounts on the clean folder address while its catalog
    // address carries distinguishing query params (such as `catalog=1`).
    if (qTable === null && ctx.catalogAddress?.query) {
      const catalogParams = new URLSearchParams(ctx.catalogAddress.query);
      let matchesCatalog = false;
      for (const [key, val] of catalogParams.entries()) {
        matchesCatalog = true;
        if (currentParams.get(key) !== val) {
          matchesCatalog = false;
          break;
        }
      }
      return !matchesCatalog;
    }
    return false;
  }

  // A suspended grid misses popstate. A same-file link, unlike Back, doesn't
  // fire it at all. Reconcile both from the same address, once per change.
  function reconcileAddress() {
    if (disposed || suspended) {
      return false;
    }
    const current = sdk.navigation.current();
    if (current && matchesCurrentAddress(current)) {
      const next = parseState(current.query ?? "");
      if (stateQuery(next) !== stateQuery(state)) {
        cancelPlace();
        releasePlace();
        win.clearTimeout(searchTimer);
        searchTimer = 0;
        search.value = next.q;
        pushedRecord = null;
        apply(next);
        return true;
      }
    }
    return false;
  }

  /**
   * Show *next*: ask the rows route again when its question changed, and open or close
   * the record.
   *
   * @param {TableState} next
   */
  function apply(next) {
    const previous = state;
    state = next;
    stateNotice = null;
    recordTemplate = null;
    if (doc.activeElement !== search) {
      search.value = state.q;
    }
    drawChips();
    if (!sameRows(previous, next) || page === null) {
      void loadRows();
    }
    if (next.record) {
      void showRecord(next.record);
    } else if (!recordPane.hidden) {
      showGrid();
    }
  }

  // ── Reading ──────────────────────────────────────────────────

  /**
   * @param {string} route
   * @param {Record<string, string | string[]>} params
   * @param {AbortSignal} signal
   */
  function ask(route, params, signal) {
    const scope = ctx.table === undefined ? { path } : { path, table: ctx.table };
    return sdk.fetchPluginData("table", route, { ...scope, ...params }, { signal });
  }

  /**
   * @param {{signal?: AbortSignal, canCommit?: () => boolean}} [how]
   */
  async function loadSchema(how = {}) {
    const schema =
      /** @type {{table?: unknown, generation?: string, fields: TableField[], default_columns?: string[]}} */ (
        /** @type {unknown} */ (await ask("schema", {}, how.signal ?? abort.signal))
      );
    if (disposed || (how.canCommit && !how.canCommit())) {
      return;
    }
    schemaGeneration = schema.generation ?? null;
    // The table this view shows, from the answer awaited before anything is drawn, so a
    // record's links are right before, and whatever, the rows answer.
    tableId = typeof schema.table === "string" ? schema.table : "";
    fields = schema.fields;
    defaultColumns = Array.isArray(schema.default_columns)
      ? schema.default_columns.filter((name) => typeof name === "string")
      : [];
    fieldsByName = new Map(fields.map((field) => [field.name, field]));
    const reconciled = reconcileState(state, fields);
    if (reconciled.dropped.length) {
      state = reconciled.state;
      recordTemplate = null;
      stateNotice = noticeBox(
        "warning",
        `This table has no ${reconciled.dropped.map((name) => `“${name}”`).join(", ")} now, so the view no longer uses it.`,
      );
      notes.append(stateNotice);
      const query = scopedStateQuery(state);
      void sdk.navigation
        .open(query ? { path, query } : { path }, { replace: true })
        .catch(() => {});
    }
  }

  /** Whether *answer* paused an empty bounded scan that can still find matches. @param {TablePage} answer */
  function canContinueEmptyScan(answer) {
    return (
      answer.reason === "budget" &&
      answer.rows.length === 0 &&
      Boolean(answer.next_after) &&
      !(answer.count_complete && answer.count === 0)
    );
  }

  function cancelAutoScan() {
    if (autoScanFrame) {
      win.cancelAnimationFrame?.(autoScanFrame);
      autoScanFrame = 0;
    }
    if (autoScanTimer) {
      win.clearTimeout(autoScanTimer);
      autoScanTimer = 0;
    }
    if (scanLoading) {
      scanLoading.abort();
      scanLoading = null;
    }
    autoScanActive = false;
  }

  /** @param {number} seq */
  function startAutoScan(seq) {
    autoScanStopped = false;
    autoScanSlices = 0;
    if (
      !scanPaused ||
      rows.length > 0 ||
      !page?.next_after ||
      (page.count_complete && page.count === 0) ||
      pageHidden()
    ) {
      autoScanActive = false;
      return;
    }
    autoScanActive = true;
    drawNotes();
    scheduleAutoScan(seq);
  }

  /** @param {number} seq */
  function scheduleAutoScan(seq) {
    if (
      autoScanFrame ||
      autoScanTimer ||
      disposed ||
      autoScanStopped ||
      pageHidden() ||
      !autoScanActive ||
      seq !== loadSeq ||
      autoScanSlices >= SEARCH_AUTO_SLICES ||
      !scanPaused ||
      rows.length > 0 ||
      !page?.next_after ||
      (page.count_complete && page.count === 0) ||
      !sameRows(answered, state)
    ) {
      return;
    }
    const runSlice = () => {
      autoScanFrame = 0;
      autoScanTimer = 0;
      if (
        disposed ||
        autoScanStopped ||
        pageHidden() ||
        !autoScanActive ||
        seq !== loadSeq ||
        !scanPaused ||
        rows.length > 0 ||
        !page?.next_after ||
        (page.count_complete && page.count === 0) ||
        !sameRows(answered, state)
      ) {
        return;
      }
      void readMore({ auto: true, seq });
    };
    if (typeof win.requestAnimationFrame === "function") {
      autoScanFrame = win.requestAnimationFrame(runSlice);
    } else {
      autoScanTimer = win.setTimeout(runSlice, 16);
    }
  }

  /**
   * Read the first page of the current question, and the rest of a table small enough to
   * draw whole. With *keep*, the question is the one answered and this is its new answer
   * (a refresh): it reads as far as the rows the reader has reached, and the drawing keeps
   * their place by key. A question whose history entry holds a place (Back, or a reload)
   * reads as far as that place, so its row and scroll are held to return to.
   *
   * A live refresh (*live*, liveRefresh) is a refresh that merges the new answer with
   * the rows held (table-model.js's liveMerge): every new and changed row is drawn
   * automatically and flashes, `anchoredScrollTop` keeps the reader's visible row
   * stationary when rows arrive above it, an answer whose rows are the same draws nothing,
   * and a failure is the caller's, after the schema is read again in case the question moved.
   *
   * @param {{keep?: boolean, live?: boolean, canCommit?: () => boolean, rechecked?: boolean}} [how]
   */
  async function loadRows(how = {}) {
    const seq = ++loadSeq;
    cancelAutoScan();
    if (!how.live) {
      autoScanStopped = false;
    }
    autoScanSlices = 0;
    loading?.abort();
    const controller = new AbortController();
    loading = controller;
    if (how.live) {
      liveLoading = controller;
    } else {
      userLoading = controller;
    }
    moreFailed = false;
    const question = state;
    const refresh = Boolean(how.keep) && page !== null && sameRows(answered, question);
    if (!refresh) {
      observedPageRows = NEXT_PAGE_ROWS;
    }
    const place = refresh ? null : savedPlace(question);
    const refreshReached = () => {
      // Keep the active viewport inside the retained refresh window even when `focus.row`
      // was left thousands of rows away after scrolling elsewhere.
      const viewportBottom =
        drawn.end > drawn.start
          ? drawn.end
          : segmentStart +
            Math.ceil((scroller.scrollTop + (scroller.clientHeight || rowHeight * 20)) / rowHeight);
      const focusTarget =
        focus.row >= 0 && focus.row + 1 <= viewportBottom + MAX_RETAINED_ROWS - READ_AHEAD_ROWS
          ? focus.row + 1
          : 0;
      return Math.max(viewportBottom, focusTarget) + READ_AHEAD_ROWS;
    };
    const reached = refresh
      ? how.live
        ? refreshReached()
        : Math.min(MAX_PLACE_RESTORE_ROWS, refreshReached())
      : place
        ? Math.min(
            MAX_PLACE_RESTORE_ROWS,
            Math.max(place.row + 1, Math.ceil(place.top / ROW_HEIGHT_ESTIMATE_PX[1])) +
              READ_AHEAD_ROWS,
          )
        : 0;
    const deepLiveReset = Boolean(how.live) && refresh && reached > MAX_LIVE_REFRESH_WALK_ROWS;
    root.setAttribute("aria-busy", "true");
    try {
      const first = /** @type {TablePage} */ (
        /** @type {unknown} */ (
          await ask("rows", rowsParams(question, { limit: FIRST_PAGE_ROWS }), controller.signal)
        )
      );
      let nextBaseIndex = 0;
      /** @type {CursorAnchor[]} */
      let nextAnchors = [Object.freeze({ index: 0, after: null })];
      /** @type {TablePage & {rows: TableRow[]}} */
      let held = { ...first, baseIndex: 0, rows: [...first.rows] };
      if (held.count_complete && held.count === 0 && held.rows.length === 0) {
        held = { ...held, next_after: null, complete: true, reason: null };
      }
      if (held.rows.length > 0 && held.next_after) {
        nextAnchors = recordAnchor(nextAnchors, held.rows.length, held.next_after);
      }
      const whole =
        held.count_complete && held.count !== null && held.count <= WHOLE_TABLE_MAX_ROWS;
      const wanted = whole ? WHOLE_TABLE_MAX_ROWS : deepLiveReset ? 0 : reached;
      let paused = canContinueEmptyScan(held);
      while (held.next_after && nextBaseIndex + held.rows.length < wanted && !paused) {
        const next = /** @type {TablePage} */ (
          /** @type {unknown} */ (
            await ask(
              "rows",
              rowsParams(question, { after: held.next_after, limit: NEXT_PAGE_ROWS }),
              controller.signal,
            )
          )
        );
        paused = canContinueEmptyScan(next);
        if (next.rows.length > 0 && next.next_after) {
          observedPageRows = next.rows.length;
        }
        held = joinPage({ ...held, baseIndex: nextBaseIndex }, next);
        const heldEnd = nextBaseIndex + held.rows.length;
        if (next.rows.length > 0 && held.next_after) {
          nextAnchors = recordAnchor(nextAnchors, heldEnd, held.next_after, {
            protectStart: nextBaseIndex,
            protectEnd: heldEnd,
          });
        }
        if (!whole && held.rows.length > MAX_RETAINED_ROWS) {
          const trimmed = trimRetainedWindow(
            {
              baseIndex: nextBaseIndex,
              rows: held.rows,
              anchors: nextAnchors,
              next_after: held.next_after,
              complete: held.complete,
            },
            { maxRows: MAX_RETAINED_ROWS, prefer: "front" },
          );
          nextBaseIndex = trimmed.baseIndex;
          held = {
            ...held,
            baseIndex: nextBaseIndex,
            rows: trimmed.rows,
            next_after: trimmed.next_after,
            complete: trimmed.complete,
          };
        }
        if (held.count_complete && held.count === 0 && held.rows.length === 0) {
          held = { ...held, next_after: null, complete: true, reason: null };
          paused = false;
        }
        if (next.rows.length === 0 && !paused) {
          moreFailed = Boolean(held.next_after);
          break;
        }
      }
      if (seq !== loadSeq || disposed) {
        return;
      }
      if (how.canCommit && !how.canCommit()) {
        if (!suspended) {
          drawNotes();
        }
        return;
      }
      if (how.live && !how.rechecked && refresh && held.columns.join("\n") !== columns.join("\n")) {
        // The columns moved: the schema again, and the question with it if one it names
        // is gone.
        if (await questionMoved(seq, { signal: controller.signal, canCommit: how.canCommit })) {
          return;
        }
        if (how.canCommit && !how.canCommit()) {
          if (!suspended) {
            drawNotes();
          }
          return;
        }
      }
      if (held.generation && page?.generation && held.generation !== page.generation) {
        cards.clear();
        ctx.onGenerationChange?.(held.generation);
      }
      scanPaused = held.rows.length === 0 ? canContinueEmptyScan(held) : paused;
      const kept = refresh && !deepLiveReset ? keptPlace() : null;
      if (how.live && (kept || deepLiveReset)) {
        liveNotice = null;
        failureAnnounced = false;
        if (kept) {
          kept.live = true;
        }
      }
      if (how.live && kept && rows.length > 0 && held.rows.length > 0) {
        const merged = liveDrawn(held, nextBaseIndex, kept);
        if (merged === null) {
          const prevHighWater = highWater;
          const prevSegmentStart = segmentStart;
          baseIndex = nextBaseIndex;
          anchors = nextAnchors;
          highWater = nextBaseIndex + held.rows.length;
          if (highWater * rowHeight <= SEGMENT_REBASE_PX) {
            segmentStart = 0;
          } else {
            const capacity = Math.max(1, Math.floor(SEGMENT_REBASE_PX / rowHeight));
            segmentStart = Math.max(0, Math.min(segmentStart, Math.max(0, highWater - capacity)));
          }
          rows = held.rows;
          page = { ...held, baseIndex };
          windowed = !whole || Boolean(held.next_after) || baseIndex > 0;
          if (windowed) {
            table.setAttribute(
              "aria-rowcount",
              page.count_complete && page.count !== null ? String(page.count + 1) : "-1",
            );
            if (highWater !== prevHighWater || segmentStart !== prevSegmentStart) {
              drawWindow(true);
            }
          } else {
            table.removeAttribute("aria-rowcount");
          }
          syncRecordNav();
          return;
        }
        held = { ...held, rows: merged };
      }
      baseIndex = nextBaseIndex;
      anchors = nextAnchors;
      highWater = nextBaseIndex + held.rows.length;
      if (highWater * rowHeight <= SEGMENT_REBASE_PX) {
        segmentStart = 0;
      } else {
        const capacity = Math.max(1, Math.floor(SEGMENT_REBASE_PX / rowHeight));
        segmentStart = Math.max(0, Math.min(segmentStart, Math.max(0, highWater - capacity)));
      }
      rows = held.rows;
      page = { ...held, baseIndex };
      answered = question;
      windowed = !whole || Boolean(held.next_after) || baseIndex > 0;
      drawTable(kept);
      syncRecordNav();
      watchFile();
      if (scanPaused && rows.length === 0 && page.next_after && !pageHidden() && !autoScanStopped) {
        startAutoScan(seq);
      }
    } catch (error) {
      if (seq === loadSeq && !disposed) {
        if (isAbort(error)) {
          if (!suspended) {
            drawNotes();
          }
        } else if (!how.canCommit || how.canCommit()) {
          if (!how.live) {
            failed(error);
          } else if (
            how.rechecked ||
            !(await questionMoved(seq, { signal: controller.signal, canCommit: how.canCommit }))
          ) {
            throw error;
          }
        }
      }
    } finally {
      if (liveLoading === controller) {
        liveLoading = null;
      }
      if (userLoading === controller) {
        userLoading = null;
        drainRefreshAgain();
      }
      if (seq === loadSeq) {
        root.removeAttribute("aria-busy");
      }
    }
  }

  /**
   * Read the next page of a windowed table, once the window nears the last row held, or
   * the next slice of an auto-continuing bounded scan. The cursor continues only the
   * question it was made for, so while a new question's first page is on its way, the
   * rows held for the last one read no further.
   *
   * @param {{auto?: boolean, seq?: number}} [how]
   */
  async function readMore(how = {}) {
    if (
      readingMore ||
      moreFailed ||
      !page?.next_after ||
      !windowed ||
      !sameRows(answered, state) ||
      (how.seq !== undefined && how.seq !== loadSeq)
    ) {
      return;
    }
    readingMore = true;
    const wasEmpty = rows.length === 0;
    const seq = loadSeq;
    const sliceController = new AbortController();
    scanLoading = sliceController;
    const parentSignal = loading?.signal ?? abort.signal;
    const relayAbort = () => sliceController.abort();
    if (parentSignal.aborted) {
      sliceController.abort();
    } else {
      parentSignal.addEventListener("abort", relayAbort, { once: true });
    }
    let read = false;
    try {
      const next = /** @type {TablePage} */ (
        /** @type {unknown} */ (
          await ask(
            "rows",
            rowsParams(answered, { after: page.next_after, limit: NEXT_PAGE_ROWS }),
            sliceController.signal,
          )
        )
      );
      if (seq !== loadSeq || disposed || !page) {
        return;
      }
      if (next.rows.length > 0 && next.next_after) {
        observedPageRows = next.rows.length;
      }
      page = joinPage({ ...page, baseIndex }, next);
      const newEnd = baseIndex + page.rows.length;
      if (next.rows.length > 0 && page.next_after) {
        anchors = recordAnchor(anchors, newEnd, page.next_after, {
          protectStart: baseIndex,
          protectEnd: newEnd,
        });
      }
      highWater = Math.max(highWater, newEnd);
      if (page.count_complete && page.count === 0 && page.rows.length === 0) {
        page = { ...page, next_after: null, complete: true, reason: null };
        scanPaused = false;
      } else {
        scanPaused =
          page.rows.length === 0 ? canContinueEmptyScan(page) : canContinueEmptyScan(next);
        if (next.rows.length === 0 && page.next_after && !scanPaused) {
          moreFailed = true;
        }
      }
      if (!scanPaused && page.rows.length > MAX_RETAINED_ROWS) {
        const viewportLayout = resolveScrollWindow({
          scrollTop: scroller.scrollTop,
          viewport: (scroller.clientHeight || rowHeight * 20) - measuredTheadHeight(),
          rowHeight,
          overscan: ROWS_OVERSCAN,
          total: Math.max(highWater, baseIndex + page.rows.length),
          baseIndex,
          retainedCount: page.rows.length,
          segmentStart,
          rebasePx: SEGMENT_REBASE_PX,
        });
        const trimmed = trimRetainedWindow(
          {
            baseIndex,
            rows: page.rows,
            anchors,
            next_after: page.next_after,
            complete: page.complete,
          },
          {
            maxRows: MAX_RETAINED_ROWS,
            prefer: "front",
            protectStart: viewportLayout.start,
            protectEnd: viewportLayout.end,
          },
        );
        baseIndex = trimmed.baseIndex;
        page = {
          ...page,
          baseIndex,
          rows: trimmed.rows,
          next_after: trimmed.next_after,
          complete: trimmed.complete,
        };
      }
      rows = page.rows;
      read = true;
      if (how.auto) {
        autoScanSlices += 1;
      }
    } catch (error) {
      if (seq === loadSeq && !disposed && !isAbort(error)) {
        // Said once; the next question, or a reload, asks again.
        moreFailed = true;
        autoScanActive = false;
        drawNotes();
        notice("error", `The next rows could not be read. ${errorText(error)}`);
      }
    } finally {
      parentSignal.removeEventListener("abort", relayAbort);
      if (scanLoading === sliceController) {
        scanLoading = null;
      }
      readingMore = false;
    }
    if (!read || !page || seq !== loadSeq || disposed) {
      return;
    }
    const stillSearchingEmpty =
      Boolean(how.auto) &&
      !autoScanStopped &&
      !pageHidden() &&
      scanPaused &&
      rows.length === 0 &&
      Boolean(page.next_after) &&
      autoScanSlices < SEARCH_AUTO_SLICES;
    if (!stillSearchingEmpty) {
      autoScanActive = false;
    }
    if (wasEmpty && rows.length > 0) {
      drawTable();
    } else if (rows.length === 0) {
      status.textContent = countText(page, isFiltered(state));
      drawNotes();
      if (stillSearchingEmpty) {
        scheduleAutoScan(seq);
      }
    } else {
      status.textContent = countText(page, isFiltered(state));
      // Drawn once the read is over, so a page shorter than the window's need, as a page
      // of wide rows is, reads the next at once; `drawWindow(false)` keeps mounted visible
      // rows intact in place and updates only the spacer heights.
      drawNotes();
      drawWindow(false);
    }
  }

  /**
   * Reload an earlier evicted segment or jump directly to a saved cursor anchor, sharing
   * single-flight exclusion (`readingMore`) with `readMore` so concurrent page mutations
   * cannot interleave or corrupt `baseIndex`, `rows`, `next_after`, or `anchors`.
   *
   * @param {ReturnType<typeof planSegmentLoad>} plan
   */
  async function readSegment(plan) {
    if (
      readingMore ||
      moreFailed ||
      !page ||
      !windowed ||
      !plan.anchor ||
      !sameRows(answered, state)
    ) {
      return;
    }
    readingMore = true;
    const seq = loadSeq;
    const expectedGen = page.generation ?? null;
    const sliceController = new AbortController();
    scanLoading = sliceController;
    const parentSignal = loading?.signal ?? abort.signal;
    const relayAbort = () => sliceController.abort();
    if (parentSignal.aborted) {
      sliceController.abort();
    } else {
      parentSignal.addEventListener("abort", relayAbort, { once: true });
    }
    // Capture the visible top row before the reload so scrollTop re-anchors by key if
    // the server's cursor ever shifts slightly while reloading an evicted segment.
    const topBefore = scroller.scrollTop;
    const logicalBefore = segmentStart + Math.floor(Math.max(0, topBefore) / rowHeight);
    const anchorRowBefore = rowAt(logicalBefore);
    const anchorKeyBefore = anchorRowBefore?.key ?? null;
    const anchorOffsetBefore = anchorRowBefore
      ? topBefore - (logicalBefore - segmentStart) * rowHeight
      : 0;

    let updated = false;
    let generationExpired = false;
    try {
      let cursorIndex = plan.anchor.index;
      let cursorAfter = plan.anchor.after;
      let fetchedBase = plan.anchor.index;
      /** @type {TableRow[]} */
      let fetchedRows = [];
      let fetchedNextAfter = plan.anchor.after;
      let fetchedComplete = false;
      /** @type {string | null} */
      let fetchedReason = null;
      let fetchedTruncated = false;
      /** @type {number | null | undefined} */
      let fetchedExamined = null;
      let segmentPaused = false;
      let localAnchors = anchors;

      for (let stepCount = 0; stepCount < MAX_SEGMENT_FETCH_PAGES; stepCount++) {
        const remaining = plan.joinToBase ? plan.targetEnd - cursorIndex : NEXT_PAGE_ROWS;
        const limit = plan.joinToBase
          ? Math.max(1, Math.min(NEXT_PAGE_ROWS, remaining))
          : NEXT_PAGE_ROWS;
        const next = /** @type {TablePage} */ (
          /** @type {unknown} */ (
            await ask(
              "rows",
              rowsParams(answered, { after: cursorAfter, limit }),
              sliceController.signal,
            )
          )
        );
        if (seq !== loadSeq || disposed || !page) {
          return;
        }
        if (expectedGen && next.generation && next.generation !== expectedGen) {
          generationExpired = true;
          break;
        }
        if (next.rows.length > 0 && next.next_after && limit === NEXT_PAGE_ROWS) {
          observedPageRows = next.rows.length;
        }
        fetchedRows.push(...next.rows);
        cursorIndex += next.rows.length;
        fetchedNextAfter = next.next_after;
        fetchedComplete = next.complete;
        fetchedReason = next.reason ?? null;
        fetchedTruncated = fetchedTruncated || next.truncated;
        fetchedExamined = next.reason === "budget" ? (next.examined ?? null) : null;
        segmentPaused = canContinueEmptyScan(next);
        if (next.rows.length > 0 && next.next_after) {
          localAnchors = recordAnchor(localAnchors, cursorIndex, next.next_after, {
            protectStart: fetchedBase,
            protectEnd: Math.max(cursorIndex, baseIndex + rows.length),
          });
        }
        if (fetchedRows.length > MAX_RETAINED_ROWS) {
          const trimmedFetch = trimRetainedWindow(
            {
              baseIndex: fetchedBase,
              rows: fetchedRows,
              anchors: localAnchors,
              next_after: fetchedNextAfter,
              complete: fetchedComplete,
            },
            { maxRows: MAX_RETAINED_ROWS, prefer: "front" },
          );
          fetchedBase = trimmedFetch.baseIndex;
          fetchedRows = trimmedFetch.rows;
        }
        if (
          !next.next_after ||
          (next.rows.length === 0 && !segmentPaused) ||
          cursorIndex >= plan.targetEnd
        ) {
          break;
        }
        cursorAfter = next.next_after;
      }

      if (seq !== loadSeq || disposed || !page) {
        return;
      }
      if (generationExpired) {
        moreFailed = true;
        page = {
          ...page,
          next_after: null,
          complete: false,
          reason: "cursor_expired",
        };
        updated = true;
      } else if (fetchedRows.length > 0) {
        const prevBase = baseIndex;
        const priorEnd = baseIndex + rows.length;
        const fetchedEnd = fetchedBase + fetchedRows.length;
        const viewportLayout = resolveScrollWindow({
          scrollTop: scroller.scrollTop,
          viewport: (scroller.clientHeight || rowHeight * 20) - measuredTheadHeight(),
          rowHeight,
          overscan: ROWS_OVERSCAN,
          total: Math.max(highWater, priorEnd, fetchedEnd),
          baseIndex,
          retainedCount: rows.length,
          segmentStart,
          rebasePx: SEGMENT_REBASE_PX,
        });
        const viewportInHeld =
          viewportLayout.visibleStart < priorEnd && viewportLayout.visibleEnd > prevBase;
        const viewportInFetched =
          viewportLayout.visibleStart < fetchedEnd && viewportLayout.visibleEnd > fetchedBase;
        if (plan.joinToBase && fetchedEnd < prevBase && viewportInHeld && !viewportInFetched) {
          // Short byte-capped pages hit MAX_SEGMENT_FETCH_PAGES before bridging to baseIndex.
          // Persist the intermediate anchors so the next upward scroll resumes from fetchedEnd
          // without discarding and blanking the currently visible rows.
          anchors = localAnchors;
        } else {
          const merged = mergeEarlierWindow(
            {
              baseIndex,
              rows: page.rows,
              anchors: localAnchors,
              next_after: page.next_after,
              complete: page.complete,
            },
            {
              baseIndex: fetchedBase,
              rows: fetchedRows,
              next_after: fetchedNextAfter,
              complete: fetchedComplete,
            },
            {
              maxRows: MAX_RETAINED_ROWS,
              protectStart: viewportLayout.start,
              protectEnd: viewportLayout.end,
            },
          );
          baseIndex = merged.baseIndex;
          anchors = merged.anchors;
          highWater = Math.max(highWater, baseIndex + merged.rows.length);
          const truncated = page.truncated || fetchedTruncated;
          const finished = merged.next_after === null && merged.complete && !truncated;
          const keptOldTail =
            merged.next_after === page.next_after && baseIndex + merged.rows.length === priorEnd;
          const nextReason =
            keptOldTail && fetchedReason === null ? (page.reason ?? null) : fetchedReason;
          const nextExamined =
            keptOldTail && fetchedReason === null ? page.examined : fetchedExamined;
          scanPaused = segmentPaused;
          page = {
            ...page,
            baseIndex,
            rows: merged.rows,
            next_after: merged.next_after,
            complete: merged.complete,
            reason: nextReason,
            truncated,
            examined: nextExamined,
            count: finished ? baseIndex + merged.rows.length : page.count,
            count_complete: finished ? true : page.count_complete,
          };
          rows = page.rows;
          if (
            baseIndex === prevBase &&
            baseIndex + rows.length === priorEnd &&
            merged.evictedFront === 0 &&
            merged.evictedBack === 0 &&
            fetchedBase >= prevBase &&
            fetchedEnd <= priorEnd
          ) {
            // Only mark a reload stalled when viewport-protection trimming did not evict
            // the fetched rows and the response covered nothing outside `[prevBase, priorEnd)`.
            moreFailed = true;
          }
          updated = true;
        }
      } else if (segmentPaused) {
        // Budget-paused empty slices during segment reload leave paging resumable.
        scanPaused = true;
        page = {
          ...page,
          reason: fetchedReason,
          examined: fetchedExamined,
        };
        updated = true;
      } else {
        moreFailed = true;
      }
    } catch (error) {
      if (seq === loadSeq && !disposed && !isAbort(error)) {
        moreFailed = true;
        drawNotes();
        notice("error", `The earlier rows could not be read. ${errorText(error)}`);
      }
    } finally {
      parentSignal.removeEventListener("abort", relayAbort);
      if (scanLoading === sliceController) {
        scanLoading = null;
      }
      readingMore = false;
    }
    if (!updated || !page || seq !== loadSeq || disposed) {
      return;
    }
    if (generationExpired) {
      drawNotes();
      return;
    }
    let cursorShifted = false;
    if (
      !generationExpired &&
      anchorKeyBefore !== null &&
      Math.abs(scroller.scrollTop - topBefore) < 1
    ) {
      const relocated = keyIndex().get(anchorKeyBefore);
      if (relocated !== undefined && relocated !== logicalBefore) {
        cursorShifted = true;
        scroller.scrollTop = sdk.anchoredScrollTop({
          anchorIndex: relocated - segmentStart,
          rowHeight,
          offset: anchorOffsetBefore,
          fallbackTop: scroller.scrollTop,
        });
      }
    }
    status.textContent = countText(page, isFiltered(state));
    drawNotes();
    drawWindow(cursorShifted);
  }

  // ── Live ─────────────────────────────────────────────────────
  //
  // The view watches its file through the page's event stream (metabrowser.watchFile).
  // A change, gathered for LIVE_COALESCE_MS and spaced by LIVE_COST_SPACING, asks the
  // question again as refresh() does (loadRows with keep), reading as far as the reader
  // has reached, and table-model.js's liveMerge merges every new and changed row directly:
  // rows arriving above the viewport compensate `scrollTop` via `anchoredScrollTop`, and
  // the focus and selection follow their rows by key. A read that fails keeps the rows on
  // screen and says so. Nothing is read while the page is hidden.

  function showExternalLivePills() {
    for (const pill of [livePill, recordPill]) {
      pill.hidden = false;
      pill.dataset.slot = "";
    }
    drawPill();
  }

  function watchFile() {
    if (disposed) {
      return;
    }
    if (ctx.live === "external") {
      showExternalLivePills();
      return;
    }
    if (unwatch || typeof sdk.watchFile !== "function") {
      return;
    }
    unwatch = sdk.watchFile(path, {
      generation: page?.generation ?? null,
      onChange: onFileChange,
      onState: (watchState) => {
        const shown = watchState === "live" || paused;
        for (const pill of [livePill, recordPill]) {
          pill.hidden = !shown;
          if (shown) {
            pill.dataset.slot = "";
          }
        }
        drawPill();
        // A refused watch is asked again when the page's other watches make room.
        watchNotice =
          watchState === "refused"
            ? noticeBox(
                "warning",
                // Why, `reason`, is the watch's, for an agent (docs/design-system-messages.md).
                "This table is not following changes to its file now.",
              )
            : null;
        drawNotes();
      },
    });
  }

  /** @param {{path: string, generation: string | null}} change */
  function onFileChange(change) {
    if (disposed || (page && change.generation === page.generation)) {
      return;
    }
    if (paused) {
      liveDirty = true;
      heldBack += 1;
      drawPill();
      return;
    }
    scheduleLive();
  }

  /** Whether the page or retained surface is hidden, when nothing reads a refresh. */
  function pageHidden() {
    return suspended || doc.visibilityState === "hidden";
  }

  function scheduleLive() {
    if (liveTimer || disposed || paused) {
      return;
    }
    if (pageHidden()) {
      hiddenHeld = true;
      return;
    }
    const epoch = liveEpoch;
    liveTimer = win.setTimeout(
      () => {
        liveTimer = 0;
        if (disposed || paused || epoch !== liveEpoch) {
          return;
        }
        if (pageHidden()) {
          hiddenHeld = true;
        } else {
          void liveRefresh();
        }
      },
      Math.max(LIVE_COALESCE_MS, LIVE_COST_SPACING * liveCost),
    );
  }

  /** The page was shown: one refresh for whatever changed while it was hidden, and resume any paused auto-scan. */
  function onVisibility() {
    if (!pageHidden() && hiddenHeld) {
      hiddenHeld = false;
      if (paused) {
        liveDirty = true;
      } else {
        scheduleLive();
      }
    }
    if (
      !pageHidden() &&
      !autoScanActive &&
      scanPaused &&
      rows.length === 0 &&
      sameRows(answered, state)
    ) {
      if (
        !moreFailed &&
        page?.next_after &&
        !(page.count_complete && page.count === 0) &&
        !autoScanStopped &&
        autoScanSlices < SEARCH_AUTO_SLICES
      ) {
        autoScanActive = true;
        drawNotes();
        scheduleAutoScan(loadSeq);
      } else {
        drawNotes();
      }
    }
  }

  /** @returns {number} */
  function now() {
    return win.performance?.now() ?? Date.now();
  }

  function drawPill() {
    const external = ctx.live === "external";
    for (const pill of [livePill, recordPill]) {
      pill.textContent = livePillText(paused, heldBack);
      pill.setAttribute(
        "aria-label",
        `${pill.textContent}: ${paused ? "resume live updates" : "pause live updates"}`,
      );
      pill.dataset.tipText = paused
        ? external
          ? "Changes are held back; press to show them"
          : "Changes to the file are held back; press to show them"
        : external
          ? "The table follows changes; press to pause it"
          : "The table follows changes to its file; press to pause it";
    }
  }

  function togglePaused() {
    paused = !paused;
    if (paused) {
      liveEpoch += 1;
      const hadQueued = liveTimer !== 0;
      if (liveTimer) {
        win.clearTimeout(liveTimer);
        liveTimer = 0;
      }
      const hadWork = hadQueued || refreshing || refreshAgain || hiddenHeld;
      refreshAgain = false;
      hiddenHeld = false;
      if (liveLoading !== null) {
        liveLoading.abort();
        liveLoading = null;
      }
      if (liveRecordLoading !== null) {
        liveRecordLoading.abort();
        liveRecordLoading = null;
      }
      if (hadWork) {
        liveDirty = true;
        heldBack = Math.max(heldBack, 1);
      }
    } else {
      const shouldRefresh = liveDirty || heldBack > 0;
      liveDirty = false;
      heldBack = 0;
      if (shouldRefresh) {
        scheduleLive();
      }
    }
    drawPill();
    live.textContent = paused ? "Paused" : "Live";
  }

  /** Reschedule a deferred live refresh once in-flight live or user work settles. */
  function drainRefreshAgain() {
    if (
      !refreshAgain ||
      refreshing ||
      userLoading !== null ||
      recordPane.getAttribute("aria-busy") === "true" ||
      disposed
    ) {
      return;
    }
    refreshAgain = false;
    if (paused) {
      liveDirty = true;
    } else {
      scheduleLive();
    }
  }

  /**
   * Ask the question again, as refresh() does, and draw what changed automatically.
   *
   * @returns {Promise<boolean>} True when the live refresh committed without error or pause abort.
   */
  async function liveRefresh() {
    if (disposed || paused || !page) {
      return false;
    }
    if (refreshing || userLoading !== null) {
      refreshAgain = true;
      return false;
    }
    refreshing = true;
    const epoch = liveEpoch;
    const canCommit = () => !disposed && !paused && epoch === liveEpoch;
    const began = now();
    let recordTask = Promise.resolve();
    /** @type {AbortController | null} */
    let recordController = null;
    const nextGen = pendingExternalGeneration;
    let schemaChanged = false;
    let committed = false;
    try {
      if (nextGen !== null && nextGen !== schemaGeneration) {
        pendingExternalGeneration = null;
        await schemaReady;
        if (!canCommit()) {
          if (pendingExternalGeneration === null) {
            pendingExternalGeneration = nextGen;
          }
          return false;
        }
        const schemaController = new AbortController();
        liveLoading = schemaController;
        try {
          hideCard();
          cards.clear();
          await loadSchema({ signal: schemaController.signal, canCommit });
        } finally {
          if (liveLoading === schemaController) {
            liveLoading = null;
          }
        }
        if (!canCommit()) {
          if (pendingExternalGeneration === null) {
            pendingExternalGeneration = nextGen;
          }
          return false;
        }
        schemaChanged = true;
        recordSchemaDirty = true;
        syncToolbarNav();
        drawChips();
      } else if (nextGen !== null) {
        pendingExternalGeneration = null;
      }
      if (state.record && !recordPane.hidden) {
        if (recordPane.getAttribute("aria-busy") === "true") {
          refreshAgain = true;
        } else {
          recordController = new AbortController();
          liveRecordLoading = recordController;
          recordTask = showRecord(
            state.record,
            true,
            schemaChanged || recordSchemaDirty,
            canCommit,
            recordController.signal,
          ).catch(() => {});
        }
      }
      await loadRows({ keep: true, live: true, canCommit, rechecked: schemaChanged });
      await recordTask;
      committed = canCommit() && (nextGen === null || page?.generation === nextGen);
      return committed;
    } catch (error) {
      await recordTask;
      if (nextGen !== null && page?.generation !== nextGen && pendingExternalGeneration === null) {
        pendingExternalGeneration = nextGen;
      }
      if (canCommit() && !isAbort(error)) {
        liveFailed(error);
      }
      return false;
    } finally {
      if (recordController && liveRecordLoading === recordController) {
        liveRecordLoading = null;
      }
      refreshing = false;
      liveCost = now() - began;
      drainRefreshAgain();
    }
  }

  /**
   * Merge a live refresh's answer, *held*, into the rows drawn: the rows to draw, or null
   * when they read the same and need no drawing. Every new row is drawn automatically,
   * while `kept.anchorKey` pins the first visible row so `anchoredScrollTop` prevents any
   * viewport jump when rows insert above the reader's place.
   *
   * @param {TablePage} held
   * @param {number} heldBaseIndex
   * @param {ReturnType<typeof keptPlace>} kept
   * @returns {TableRow[] | null}
   */
  function liveDrawn(held, heldBaseIndex, kept) {
    const atTop = segmentStart === 0 && scroller.scrollTop <= 0;
    const anchorAt = atTop ? -1 : rows.findIndex((row) => row.key === kept.anchorKey);
    const merged = liveMerge({
      before: rows,
      after: held.rows,
      anchor: anchorAt >= 0 ? anchorAt : null,
    });
    const same =
      heldBaseIndex === baseIndex &&
      held.columns.join("\n") === columns.join("\n") &&
      merged.changed.length === 0 &&
      merged.arrived.length === 0 &&
      merged.rows.length === rows.length &&
      merged.rows.every((row, index) => row.key === rows[index].key);
    liveNotice = null;
    failureAnnounced = false;
    if (same) {
      // Nothing the grid shows changed (a touched file, or a change outside the
      // question): the rows, the selection, and any text selected in them stay drawn.
      status.textContent = countText(held, isFiltered(state));
      drawNotes();
      return null;
    }
    flashing = new Set([...merged.changed, ...merged.arrived]);
    win.clearTimeout(flashTimer);
    flashTimer = win.setTimeout(() => {
      flashTimer = 0;
      flashing = new Set();
    }, LIVE_FLASH_MS);
    kept.live = true;
    if (atTop) {
      // At the top nothing is above the reader: rows that arrived first are in view.
      kept.anchorKey = null;
      kept.top = 0;
    } else if (merged.anchorKey !== null) {
      if (merged.anchorKey !== kept.anchorKey) {
        kept.offset = 0;
      }
      kept.anchorKey = merged.anchorKey;
    }
    return merged.rows;
  }

  /**
   * Read the schema again: whether the question the rows answer moved, as when a column
   * it named is gone, in which case its rows are read afresh.
   *
   * @param {number} seq the load the refresh began in
   * @param {{signal?: AbortSignal, canCommit?: () => boolean}} [how]
   */
  async function questionMoved(seq, how = {}) {
    await loadSchema(how);
    if (seq !== loadSeq || disposed || (how.canCommit && !how.canCommit())) {
      return true;
    }
    if (sameRows(answered, state)) {
      return false;
    }
    await loadRows(how.canCommit ? { live: true, canCommit: how.canCommit, rechecked: true } : {});
    return true;
  }

  /**
   * A live read failed: keep the rows on screen, and say why they may be old.
   *
   * @param {unknown} error
   */
  function liveFailed(error) {
    const payload = /** @type {{payload?: {code?: unknown}}} */ (error)?.payload;
    const code = typeof payload?.code === "string" ? payload.code : null;
    liveNotice = noticeBox("warning", liveFailure(code));
    drawNotes();
    // Said once, until a refresh reads the file again.
    if (!failureAnnounced) {
      failureAnnounced = true;
      live.textContent = liveNotice.textContent ?? "";
    }
  }

  // ── Drawing the grid ─────────────────────────────────────────

  /** Exclusive logical end of the currently retained slice. */
  function retainedEnd() {
    return baseIndex + rows.length;
  }

  /** Total logical rows known to the virtual scroller (`>= retainedEnd()`). */
  function logicalTotal() {
    return Math.max(highWater, retainedEnd());
  }

  /** Row at 0-based logical index *logicalIndex*, or undefined if evicted / out of range. @param {number} logicalIndex */
  function rowAt(logicalIndex) {
    const local = logicalIndex - baseIndex;
    return local >= 0 && local < rows.length ? rows[local] : undefined;
  }

  /** Reset retained-window bookkeeping for an empty or failed table. */
  function resetRetainedWindow() {
    baseIndex = 0;
    highWater = 0;
    segmentStart = 0;
    anchors = [Object.freeze({ index: 0, after: null })];
  }

  /**
   * Where the reader is in the answer held, by row key, so a new answer to the same
   * question can put them back: the focused row (or header control), the row at the top
   * of the view and how far into it the view is scrolled, and the selection's ends.
   */
  function keptPlace() {
    const top = scroller.scrollTop;
    const logicalTop = segmentStart + Math.floor(Math.max(0, top) / rowHeight);
    const inSlice = logicalTop >= baseIndex && logicalTop < retainedEnd();
    const anchorRow = inSlice ? rowAt(logicalTop) : undefined;
    return {
      header: focus.row < 0 ? focus.col : null,
      focusKey: focus.row >= 0 ? (rowAt(focus.row)?.key ?? null) : null,
      col: focus.col,
      anchorKey: /** @type {string | null} */ (anchorRow?.key ?? null),
      offset: anchorRow ? top - (logicalTop - segmentStart) * rowHeight : 0,
      top: segmentStart * rowHeight + top,
      selection: selection
        ? {
            anchor: rowAt(selection.anchor)?.key ?? null,
            head: rowAt(selection.head)?.key ?? null,
          }
        : null,
      hadFocus: scroller.contains(doc.activeElement),
      // A live refresh's (liveDrawn), which says nothing of the count in the live region.
      live: false,
    };
  }

  /**
   * Draw the answer held. A new question's answer starts at its first row, unless Back
   * restores a place below; a new answer to the same question (*kept*, from keptPlace)
   * keeps the reader's rows by key, and the first row in view where it was.
   *
   * @param {ReturnType<typeof keptPlace> | null} [kept]
   */
  function drawTable(kept = null) {
    if (!page) {
      return;
    }
    if (suspended) {
      layoutDirtyWhileSuspended = true;
    }
    // A place held for the last answer is not this one's; restorePlace holds this one's.
    releasePlace();
    // A header control the keyboard was on (a sort just pressed) keeps the keyboard there.
    const headAt = headControls().indexOf(/** @type {HTMLElement} */ (doc.activeElement));
    const linesBefore = rowLines;
    /** @type {Map<string, number> | null} */
    let keptIndex = null;
    if (kept) {
      const at = keyIndex();
      keptIndex = at;
      const row = kept.focusKey !== null ? (at.get(kept.focusKey) ?? -1) : -1;
      focus =
        kept.header !== null
          ? { row: -1, col: kept.header }
          : row >= 0
            ? { row, col: kept.col }
            : { row: Math.max(0, Math.min(focus.row, logicalTotal() - 1)), col: -1 };
      const ends = kept.selection;
      const anchor = ends?.anchor != null ? (at.get(ends.anchor) ?? -1) : -1;
      const head = ends?.head != null ? (at.get(ends.head) ?? -1) : -1;
      selection = anchor >= 0 && head >= 0 ? { anchor, head } : null;
    } else {
      pendingFocusRestore = false;
      scroller.scrollTop = 0;
      focus = headAt >= 0 ? { row: -1, col: headAt } : { row: 0, col: -1 };
      selection = null;
      // Nothing in a new answer flashes: only a live read again says what changed.
      flashing = new Set();
    }
    const sample = rows.slice(0, FIRST_PAGE_ROWS);
    columns = [...page.columns];
    if (Array.isArray(page.searched) && page.searched.length > 0) {
      const names = page.searched.map((name) => fieldsByName.get(name)?.title || name);
      search.dataset.tipText = `Searches ${names.join(", ")}`;
    } else {
      delete search.dataset.tipText;
    }
    // Widths hold across pagination and live refreshes, but do not stay permanently
    // frozen from an initial narrow filtered query when filters clear or a wider sample
    // arrives on a new question.
    const filteredNow = isFiltered(state);
    if (!kept && widthsFiltered && !filteredNow) {
      widths = Object.create(null);
      widthsFiltered = false;
    }
    const baseWidths = !kept && widthsFiltered ? Object.create(null) : widths;
    const expand =
      sample.length > 0 && !kept && !widthsFiltered && Object.keys(baseWidths).length > 0
        ? { expandMargin: 4 }
        : undefined;
    const measured = columnWidths(columns, sample, fields, baseWidths, expand);
    rowLines = measured.lines;
    if (sample.length) {
      widths = measured.widths;
      if (Object.keys(baseWidths).length === 0) {
        widthsFiltered = filteredNow;
      }
    }
    // A refresh keeps the height measured while the rows' lines are the same.
    if (!kept || rowLines !== linesBefore) {
      rowHeight = ROW_HEIGHT_ESTIMATE_PX[rowLines];
      rowHeightMeasured = false;
    }
    status.textContent = countText(page, isFiltered(state));
    // A live refresh announces only failures, once each.
    if (!kept?.live) {
      live.textContent = status.textContent;
    }
    drawNotes();
    if (rows.length === 0) {
      thead.replaceChildren();
      colgroup.replaceChildren();
      tbody.replaceChildren();
      theadHeight = null;
      resetRetainedWindow();
      resetWindowState();
      table.hidden = true;
      fitNote.hidden = true;
      exportButton.setAttribute("disabled", "disabled");
      return;
    }
    exportButton.removeAttribute("disabled");
    table.hidden = false;
    if (recordPane.hidden) {
      toolbar.hidden = false;
    }
    table.classList.toggle("table-lines-2", rowLines === 2);
    // A grid whether drawn whole or windowed: its rows take focus and can be selected.
    table.setAttribute("role", "grid");
    table.setAttribute("aria-multiselectable", "true");
    if (windowed) {
      table.setAttribute(
        "aria-rowcount",
        page.count_complete && page.count !== null ? String(page.count + 1) : "-1",
      );
    } else {
      table.removeAttribute("aria-rowcount");
    }
    if (kept) {
      const anchor = kept.anchorKey !== null ? (keptIndex?.get(kept.anchorKey) ?? -1) : -1;
      const targetRow = anchor >= 0 ? anchor : Math.floor(Math.max(0, kept.top) / rowHeight);
      const rebased = rebaseSegmentToRow({
        row: targetRow,
        total: logicalTotal(),
        viewport: (scroller.clientHeight || rowHeight * 20) - measuredTheadHeight(),
        rowHeight,
        segmentStart,
        rebasePx: SEGMENT_REBASE_PX,
      });
      segmentStart = rebased.segmentStart;
      refit(true);
      clampHeaderFocus();
      const localFallbackTop = Math.max(0, kept.top - segmentStart * rowHeight);
      scroller.scrollTop = sdk.anchoredScrollTop({
        anchorIndex: anchor >= 0 ? anchor - segmentStart : -1,
        rowHeight,
        offset: kept.offset,
        fallbackTop: Math.min(
          localFallbackTop,
          Math.max(0, (logicalTotal() - segmentStart) * rowHeight),
        ),
      });
      if (windowed) {
        drawWindow(true);
      }
      syncFocusable();
      if (kept.hadFocus) {
        focusElement()?.focus({ preventScroll: true });
      }
      return;
    }
    refit(true);
    clampHeaderFocus();
    if (!restorePlace() && focus.row < 0) {
      syncFocusable();
      focusElement()?.focus({ preventScroll: true });
    }
  }

  /** Keep header focus in range if a refresh dropped or hid columns. */
  function clampHeaderFocus() {
    if (focus.row >= 0) {
      return;
    }
    const heads = headControls().length;
    if (heads === 0) {
      focus = { row: 0, col: -1 };
    } else if (focus.col >= heads) {
      focus = { row: -1, col: heads - 1 };
    }
  }

  /** Each retained row's 0-based logical index by its key. */
  function keyIndex() {
    return new Map(rows.map((row, local) => [row.key, baseIndex + local]));
  }

  /**
   * The header's controls, in order: each column's sort button, if it sorts, then its
   * menu button. They are the header's stops in the grid's roving focus.
   *
   * @returns {HTMLElement[]}
   */
  function headControls() {
    /** @type {HTMLElement[]} */
    const found = [];
    const row = /** @type {HTMLElement | null} */ (thead.firstChild);
    for (const th of /** @type {HTMLElement[]} */ (Array.from(row?.childNodes ?? []))) {
      for (const node of /** @type {HTMLElement[]} */ (Array.from(th.childNodes ?? []))) {
        if (node.localName === "button") {
          found.push(node);
        }
      }
    }
    return found;
  }

  /** Each shown column's first header control, as headControls counts them. */
  function headStarts() {
    /** @type {number[]} */
    const starts = [];
    let count = 0;
    for (const name of fit.visible) {
      starts.push(count);
      count += fieldsByName.get(name)?.sortable ? 2 : 1;
    }
    return starts;
  }

  /**
   * Choose the columns that fit the scroll box's width, and draw the header and rows
   * again when the choice changed or *force* is set.
   *
   * @param {boolean} [force]
   */
  function refit(force = false) {
    const available = scroller.clientWidth || 0;
    lastObservedWidth = available;
    lastObservedHeight = scroller.clientHeight || 0;
    const next = fitColumns({
      columns,
      widths: Object.fromEntries(columns.map((name) => [name, columnPx(name)])),
      chPx: 1,
      fixedPx: positionPx() + measureCh().action,
      padPx: 0,
      available,
      chosen: state.cols !== null,
    });
    const changed =
      next.visible.join("\n") !== fit.visible.join("\n") || next.pinned !== fit.pinned;
    fit = next;
    fitNote.hidden = fit.hidden.length === 0;
    fitNote.textContent = fit.hidden.length
      ? `${fit.hidden.length} ${fit.hidden.length === 1 ? "column" : "columns"} hidden to fit`
      : "";
    if (fit.hidden.length) {
      fitNote.dataset.tipText = `Hidden at this width: ${fit.hidden.join(", ")}. Widen the pane, or choose columns.`;
    }
    table.classList.toggle("table-pinned", fit.pinned);
    // Columns hidden to fit are hidden from the right, so each drawn cell's index is its
    // place among all of them, and the count says there are more.
    if (fit.hidden.length) {
      table.setAttribute(
        "aria-colcount",
        String(
          fit.visible.length + fit.hidden.length + (positional() ? 1 : 0) + Number(!!ctx.rowAction),
        ),
      );
    } else {
      table.removeAttribute("aria-colcount");
    }
    theadHeight = null;
    if (changed || force) {
      drawHeader();
      if (windowed && !printing) {
        resetWindowState();
        drawWindow(true);
      } else {
        drawAllRows();
      }
    }
  }

  /** One character's width in the table's face, and in a literal value's, and a cell's padding. @type {{sans: number, mono: number, pad: number, action: number, lineHeightPx: number} | null} */
  let chPx = null;
  let appliedLineHeightPx = 0;

  function measureCh() {
    if (chPx) {
      return chPx;
    }
    const lineProbe = el("span", { class: "table-line-probe", "aria-hidden": "true" }, "Ag");
    // A cell's padding, both sides: a probe carrying it and nothing else is that wide.
    const padProbe = el("span", { class: "table-pad-probe", "aria-hidden": "true" });
    const sansProbe = el("span", { class: "table-ch-probe ", "aria-hidden": "true" }, "0000000000");
    const monoProbe = el(
      "span",
      { class: "table-ch-probe data-literal", "aria-hidden": "true" },
      "0000000000",
    );
    const actionProbe = ctx.rowAction
      ? el("span", { class: "table-ch-probe icon-btn", "aria-hidden": "true" })
      : null;
    if (actionProbe) {
      table.append(lineProbe, padProbe, sansProbe, monoProbe, actionProbe);
    } else {
      table.append(lineProbe, padProbe, sansProbe, monoProbe);
    }
    const measuredLine = lineProbe.getBoundingClientRect?.().height ?? 0;
    const pad = padProbe.getBoundingClientRect?.().width ?? 0;
    const sansWidth = sansProbe.getBoundingClientRect?.().width ?? 0;
    const monoWidth = monoProbe.getBoundingClientRect?.().width ?? 0;
    let action = 0;
    if (actionProbe) {
      const actionWidth = actionProbe.getBoundingClientRect?.().width ?? 0;
      const token = actionWidth
        ? ""
        : (doc.defaultView
            ?.getComputedStyle(doc.documentElement)
            .getPropertyValue("--icon-btn-size") ?? "");
      action = (actionWidth || Number.parseFloat(token) || 0) + pad;
    }
    lineProbe.remove();
    padProbe.remove();
    sansProbe.remove();
    monoProbe.remove();
    actionProbe?.remove();
    const lineHeightPx = measuredLine > 0 ? Math.max(16, Math.round(measuredLine)) : 0;
    if (lineHeightPx > 0 && lineHeightPx !== appliedLineHeightPx) {
      appliedLineHeightPx = lineHeightPx;
      root.style.setProperty("--table-line-height", `${lineHeightPx}px`);
    }
    chPx = {
      action,
      sans: sansWidth > 0 ? sansWidth / 10 : 8,
      mono: monoWidth > 0 ? monoWidth / 10 : 8,
      pad: pad > 0 ? pad : CELL_PAD_PX,
      lineHeightPx,
    };
    return chPx;
  }

  function cancelMetricsFrame() {
    if (metricsFrame) {
      win.cancelAnimationFrame?.(metricsFrame);
      metricsFrame = 0;
    }
  }

  /** Coalesce font/metric invalidation bursts onto one animation frame. */
  function scheduleInvalidateMetrics() {
    if (disposed) {
      return;
    }
    theadHeight = null;
    if (suspended) {
      chPx = null;
      rowHeightMeasured = false;
      layoutDirtyWhileSuspended = true;
      return;
    }
    if (metricsFrame) {
      return;
    }
    if (typeof win.requestAnimationFrame === "function") {
      metricsFrame = win.requestAnimationFrame(() => {
        metricsFrame = 0;
        invalidateMetrics();
      });
    } else {
      invalidateMetrics();
    }
  }

  /** Re-measure font-sensitive character, line-height, and row-height metrics. */
  function invalidateMetrics() {
    if (disposed) {
      return;
    }
    const previous = chPx;
    chPx = null;
    theadHeight = null;
    if (suspended) {
      rowHeightMeasured = false;
      layoutDirtyWhileSuspended = true;
      return;
    }
    if (!page || rows.length === 0 || table.hidden) {
      rowHeightMeasured = false;
      return;
    }
    const next = measureCh();
    const unchanged =
      previous !== null &&
      Math.abs(next.sans - previous.sans) < 0.05 &&
      Math.abs(next.mono - previous.mono) < 0.05 &&
      Math.abs(next.pad - previous.pad) < 0.05 &&
      Math.abs(next.action - previous.action) < 0.05 &&
      Math.abs(next.lineHeightPx - previous.lineHeightPx) < 1;
    if (unchanged) {
      return;
    }
    rowHeightMeasured = false;
    refit(true);
    if (measureRowHeight()) {
      drawWindow(true);
    }
  }

  /**
   * A column's width in pixels: its width in characters, in the face its values are drawn
   * in (a literal's monospaced face is wider than the table's), and the cell's padding.
   *
   * @param {string} name
   */
  function columnPx(name) {
    const ch = measureCh();
    const widthCh = Object.hasOwn(widths, name) ? widths[name] : 8;
    return Math.ceil(widthCh * (literalField(fieldsByName.get(name)) ? ch.mono : ch.sans)) + ch.pad;
  }

  /** The row's own column's width in pixels: its largest number, room, and padding; none for keyed rows. */
  function positionPx() {
    if (!positional()) {
      return 0;
    }
    // As many digits as the largest position the table can show: its rows, or a
    // filtered row's place in the file, which can be later than the count.
    const largest = Math.max(
      page?.count ?? 0,
      logicalTotal(),
      ...rows.slice(0, FIRST_PAGE_ROWS).map((row) => rowPosition(row.key) ?? 0),
    );
    return Math.ceil((String(largest).length + 2) * measureCh().sans) + measureCh().pad;
  }

  /** Whether rows are named by position, so the row's own column shows its number. */
  function positional() {
    return rows.length > 0 && rowPosition(rows[0].key) !== null;
  }

  function drawHeader() {
    const cols = [];
    const heads = [];
    if (positional()) {
      cols.push(
        el("col", {
          class: "table-col-position",
          style: `width: ${positionPx()}px`,
        }),
      );
      heads.push(
        el("th", { scope: "col", class: "table-position-head", "aria-label": "Row" }, "#"),
      );
    }
    for (const name of fit.visible) {
      const field = fieldsByName.get(name);
      cols.push(el("col", { style: `width: ${columnPx(name)}px` }));
      heads.push(headerCell(name, field));
    }
    if (ctx.rowAction) {
      cols.push(el("col", { class: "table-action-col", style: `width: ${measureCh().action}px` }));
      /** @type {Record<string, string>} */
      const actionAttrs = {
        scope: "col",
        class: "table-action-cell",
        "aria-label": ctx.rowAction.label,
      };
      if (fit.hidden.length > 0) {
        actionAttrs["aria-colindex"] = String(columns.length + (positional() ? 1 : 0) + 1);
      }
      heads.push(el("th", actionAttrs));
    }
    colgroup.replaceChildren(...cols);

    // The table is as wide as its columns, so each holds the width its 'col' gives it
    // rather than one its widest value would take.
    const px = fit.visible.reduce(
      (sum, name) => sum + columnPx(name),
      positionPx() + measureCh().action,
    );
    table.style.setProperty("width", `${px}px`);
    const row = el("tr", windowed ? { "aria-rowindex": "1" } : {}, ...heads);
    thead.replaceChildren(row);
    theadHeight = null;
  }

  /**
   * @param {string} name
   * @param {TableField | undefined} field
   */
  function headerCell(name, field) {
    const title = field?.title || name;
    const sorted = state.sort === name;
    const th = el("th", {
      scope: "col",
      class: field?.numeric ? "data-num" : "",
      "data-field": name,
    });
    if (sorted) {
      th.setAttribute("aria-sort", state.order === "desc" ? "descending" : "ascending");
    }
    if (field?.sortable) {
      const arrow = sorted ? (state.order === "desc" ? " ↓" : " ↑") : "";
      const button = el(
        "button",
        { type: "button", class: "table-sort", "data-field": name, tabindex: "-1" },
        el("span", { class: "table-head-label" }, title),
        el("span", { class: "table-sort-arrow", "aria-hidden": "true" }, arrow),
      );
      button.dataset.tipText = sorted
        ? state.order === "asc"
          ? `Sorted ascending; press to sort descending`
          : `Sorted descending; press to show the table's own order`
        : "Sort ascending";
      th.append(button);
    } else {
      const label = el("span", { class: "table-head-label" }, title);
      if (field?.sort_note) {
        label.dataset.tipText = `Not sortable: ${field.sort_note}`;
      }
      th.append(label);
    }
    th.append(
      el(
        "button",
        {
          type: "button",
          class: "table-head-menu",
          "data-field": name,
          tabindex: "-1",
          "aria-haspopup": "dialog",
          "aria-expanded": "false",
          "aria-label": `${title}: sort, filter, or hide`,
        },
        "▾",
      ),
    );
    return th;
  }

  /**
   * Read the sticky header height once after header or metric changes so scroll frames
   * and row reveals avoid forcing layout with `getBoundingClientRect()` on every frame.
   *
   * @returns {number}
   */
  function measuredTheadHeight() {
    if (theadHeight !== null) {
      return theadHeight;
    }
    const measured = thead.getBoundingClientRect?.().height ?? 0;
    if (measured > 0) {
      theadHeight = measured;
    }
    return measured;
  }

  /** Clear tracked windowed row elements, range bounds, and persistent spacer nodes. */
  function resetWindowState() {
    rowElements.clear();
    drawn = { start: 0, end: 0 };
    beforeSpacer = null;
    afterSpacer = null;
  }

  /** Draw every retained row, or for print, the first PRINT_MAX_ROWS of them. */
  function drawAllRows() {
    resetWindowState();
    const count = printing ? Math.min(rows.length, PRINT_MAX_ROWS) : rows.length;
    const drawnRows = [];
    for (let local = 0; local < count; local++) {
      drawnRows.push(rowElement(rows[local], baseIndex + local));
    }
    tbody.replaceChildren(...drawnRows);
    drawn = { start: baseIndex, end: baseIndex + count };
    syncFocusable();
    measureRowHeight();
  }

  /**
   * Draw the rows near the view, over two spacers. With *force*, draw them even when the
   * range is the one drawn, as after more rows arrive or the columns change.
   *
   * @param {boolean} [force]
   */
  function drawWindow(force = false) {
    if (!windowed || printing) {
      return;
    }
    const layout = resolveScrollWindow({
      scrollTop: scroller.scrollTop,
      viewport: (scroller.clientHeight || rowHeight * 20) - measuredTheadHeight(),
      rowHeight,
      overscan: ROWS_OVERSCAN,
      total: logicalTotal(),
      baseIndex,
      retainedCount: rows.length,
      segmentStart,
      rebasePx: SEGMENT_REBASE_PX,
    });
    // The keyboard in the grid, on a row this draw replaces; not in a menu or the toolbar.
    const hadFocus = scroller.contains(doc.activeElement);
    if (
      pendingFocusRestore &&
      !hadFocus &&
      doc.activeElement !== null &&
      doc.activeElement !== doc.body
    ) {
      pendingFocusRestore = false;
    }
    const restoreFocus =
      pendingFocusRestore &&
      (hadFocus || doc.activeElement === null || doc.activeElement === doc.body);
    if (
      !force &&
      !layout.rebased &&
      layout.drawnStart === drawn.start &&
      layout.drawnEnd === drawn.end &&
      beforeSpacer?.height === layout.beforeSpacerPx &&
      afterSpacer?.height === layout.afterSpacerPx
    ) {
      if (restoreFocus) {
        const target = focusElement();
        if (target) {
          pendingFocusRestore = false;
          if (doc.activeElement !== target) {
            target.focus({ preventScroll: true });
          }
        }
      }
      maybeReadMore(layout);
      return;
    }
    segmentStart = layout.segmentStart;
    const previousStart = drawn.start;
    const previousEnd = drawn.end;
    const span = fit.visible.length + (positional() ? 1 : 0) + Number(!!ctx.rowAction);
    const beforeHeight = layout.beforeSpacerPx;
    const afterHeight = layout.afterSpacerPx;
    const overlapStart = Math.max(previousStart, layout.drawnStart);
    const overlapEnd = Math.min(previousEnd, layout.drawnEnd);
    const firstKept = overlapStart < overlapEnd ? (rowElements.get(overlapStart) ?? null) : null;
    const canRetainOverlap =
      !force &&
      beforeSpacer !== null &&
      afterSpacer !== null &&
      beforeSpacer.tr.parentNode === tbody &&
      afterSpacer.tr.parentNode === tbody &&
      overlapStart < overlapEnd &&
      firstKept !== null &&
      firstKept.parentNode === tbody &&
      rowElements.size === previousEnd - previousStart;

    drawn = { start: layout.drawnStart, end: layout.drawnEnd };
    if (canRetainOverlap && beforeSpacer !== null && afterSpacer !== null && firstKept !== null) {
      updateSpacer(beforeSpacer, beforeHeight, span);
      updateSpacer(afterSpacer, afterHeight, span);
      for (let index = previousStart; index < overlapStart; index++) {
        rowElements.get(index)?.remove();
        rowElements.delete(index);
      }
      for (let index = overlapEnd; index < previousEnd; index++) {
        rowElements.get(index)?.remove();
        rowElements.delete(index);
      }
      /** @param {number} from @param {number} to @param {Node} before */
      const insertRowRange = (from, to, before) => {
        if (from >= to) {
          return;
        }
        if (typeof doc.createDocumentFragment === "function") {
          const fragment = doc.createDocumentFragment();
          for (let index = from; index < to; index++) {
            const row = rowAt(index);
            if (row) {
              fragment.append(rowElement(row, index));
            }
          }
          tbody.insertBefore(fragment, before);
          return;
        }
        for (let index = from; index < to; index++) {
          const row = rowAt(index);
          if (row) {
            tbody.insertBefore(rowElement(row, index), before);
          }
        }
      };
      insertRowRange(layout.drawnStart, overlapStart, firstKept);
      insertRowRange(overlapEnd, layout.drawnEnd, afterSpacer.tr);
    } else {
      rowElements.clear();
      if (force || beforeSpacer === null || afterSpacer === null) {
        beforeSpacer = createSpacer(beforeHeight, span);
        afterSpacer = createSpacer(afterHeight, span);
      } else {
        updateSpacer(beforeSpacer, beforeHeight, span);
        updateSpacer(afterSpacer, afterHeight, span);
      }
      const drawnRows = [];
      for (let index = layout.drawnStart; index < layout.drawnEnd; index++) {
        const row = rowAt(index);
        if (row) {
          drawnRows.push(rowElement(row, index));
        }
      }
      tbody.replaceChildren(beforeSpacer.tr, ...drawnRows, afterSpacer.tr);
    }
    if (layout.rebased) {
      scroller.scrollTop = layout.scrollTop;
    }
    syncFocusable();
    if (hadFocus || restoreFocus) {
      const target = focusElement();
      if (target) {
        pendingFocusRestore = false;
        if (doc.activeElement !== target) {
          target.focus({ preventScroll: true });
        }
      } else if (hadFocus) {
        // The focused row scrolled out of the window: keep the keyboard in the grid, and
        // the next key brings the row back.
        scroller.focus({ preventScroll: true });
      }
    }
    if (measureRowHeight()) {
      drawWindow(true);
      return;
    }
    maybeReadMore(layout);
  }

  /** @param {ScrollWindowLayout} layout */
  function maybeReadMore(layout) {
    if (!page || moreFailed || page.reason === "cursor_expired") {
      return;
    }
    const segmentPageRows = Math.min(
      NEXT_PAGE_ROWS,
      Math.max(ROWS_OVERSCAN * 2, observedPageRows * 4),
    );
    const plan = planSegmentLoad({
      start: layout.start,
      end: layout.end,
      baseIndex,
      retainedCount: rows.length,
      nextAfter: page.next_after,
      anchors,
      ahead: READ_AHEAD_ROWS,
      pageRows: segmentPageRows,
      maxRows: MAX_RETAINED_ROWS,
      scanPaused,
    });
    if (plan.kind === "forward") {
      void readMore();
    } else if (plan.kind === "earlier" || plan.kind === "jump") {
      void readSegment(plan);
    }
  }

  /**
   * Take the row height from the first drawn row, once. Returns whether it changed the
   * height the window computes with.
   */
  function measureRowHeight() {
    if (rowHeightMeasured) {
      return false;
    }
    const first = rowElements.get(drawn.start);
    const measured = first?.getBoundingClientRect?.().height ?? 0;
    if (!(measured > 0)) {
      return false;
    }
    rowHeightMeasured = true;
    const changed = Math.abs(measured - rowHeight) > 0.5;
    rowHeight = measured;
    return changed && windowed;
  }

  /**
   * @param {number} height
   * @param {number} span
   * @returns {{tr: HTMLTableRowElement, td: HTMLTableCellElement, height: number, span: number}}
   */
  function createSpacer(height, span) {
    const safeHeight = Math.max(0, height);
    const safeSpan = Math.max(1, span);
    const td = /** @type {HTMLTableCellElement} */ (
      el("td", { colspan: String(safeSpan), style: `height: ${safeHeight}px` })
    );
    const tr = /** @type {HTMLTableRowElement} */ (
      el("tr", { class: "table-spacer", "aria-hidden": "true", role: "presentation" }, td)
    );
    return { tr, td, height: safeHeight, span: safeSpan };
  }

  /**
   * @param {{tr: HTMLTableRowElement, td: HTMLTableCellElement, height: number, span: number}} current
   * @param {number} height
   * @param {number} span
   */
  function updateSpacer(current, height, span) {
    const safeHeight = Math.max(0, height);
    const safeSpan = Math.max(1, span);
    if (current.span !== safeSpan) {
      current.span = safeSpan;
      current.td.setAttribute("colspan", String(safeSpan));
    }
    if (current.height !== safeHeight) {
      current.height = safeHeight;
      current.td.setAttribute("style", `height: ${safeHeight}px`);
    }
  }

  /**
   * @param {TableRow} row
   * @param {number} index
   * @returns {HTMLTableRowElement}
   */
  function rowElement(row, index) {
    const tr = /** @type {HTMLTableRowElement} */ (
      el("tr", { "data-index": String(index), tabindex: "-1" })
    );
    if (windowed) {
      tr.setAttribute("aria-rowindex", String(index + 2));
    }
    if (flashing.has(row.key)) {
      tr.classList.add("table-row-flash");
    }
    if (
      selection &&
      index >= Math.min(selection.anchor, selection.head) &&
      index <= Math.max(selection.anchor, selection.head)
    ) {
      tr.setAttribute("aria-selected", "true");
    }
    const position = rowPosition(row.key);
    if (position !== null) {
      const link = el(
        "a",
        { class: "table-position", href: recordHref(row.key), tabindex: "-1" },
        String(position),
      );
      tr.append(el("th", { scope: "row", class: "table-position-cell" }, link));
    }
    // Keyed rows have no position permalink. Their first plain scalar carries the
    // record address, leaving reference and filter links their own destinations.
    let needsRecordLink = position === null;
    for (const name of fit.visible) {
      const field = fieldsByName.get(name);
      const cellVal = Object.hasOwn(row.cells, name) ? row.cells[name] : undefined;
      const view = presentCell(cellVal, field);
      const useRecordLink =
        needsRecordLink &&
        !view.filter &&
        !view.href &&
        !view.missing &&
        (view.kind === "text" || view.kind === "number") &&
        Boolean(view.text.trim());
      tr.append(cellElement(view, field, useRecordLink ? row.key : null, row.key));
      if (useRecordLink) {
        needsRecordLink = false;
      }
    }
    if (ctx.rowAction) {
      const action = ctx.rowAction.render(row.key, position);
      /** @type {Record<string, string>} */
      const actionCellAttrs = {
        class: "table-action-cell data-grid-row-action",
      };
      if (fit.hidden.length > 0) {
        actionCellAttrs["aria-colindex"] = String(columns.length + (positional() ? 1 : 0) + 1);
      }
      const cell = el("td", actionCellAttrs);
      if (action) {
        action.tabIndex = -1;
        cell.append(action);
      }
      tr.append(cell);
    }
    rowElements.set(index, tr);

    return tr;
  }

  /**
   * @param {ReturnType<typeof presentCell>} view
   * @param {TableField | undefined} field
   * @param {string | null} recordKey
   * @param {string | null} [rowKey]
   */
  function cellElement(view, field, recordKey, rowKey = null) {
    const classes = ["table-cell", `table-cell-${view.kind}`];
    if (view.literal) {
      classes.push("data-literal");
    }
    const td = el("td", field?.numeric ? { class: "data-num" } : {});
    const box = el("div", { class: classes.join(" ") });
    if (view.kind === "ref" && view.ref) {
      const target = referenceTarget(view.ref);
      box.append(
        el(
          "a",
          {
            class: "table-ref",
            href: sdk.navigation.href(target),
            tabindex: "-1",
            "data-ref-table": view.ref.table,
            "data-ref-key": view.ref.key,
          },
          view.text,
        ),
      );
    } else if (view.kind === "subtable" && view.subtable) {
      const sub = view.subtable;
      if (sub.count === 0) {
        box.append(el("span", { class: "table-cell-null table-subtable-zero" }, "0"));
      } else if (sub.target) {
        const dest = subtableAddress(sub.target);
        /** @type {Record<string, string>} */
        const chipAttrs = {
          class: "table-subtable",
          href: sdk.navigation.href(dest),
          tabindex: "-1",
          "data-subtable-path": sub.target.path,
        };
        if (sub.target.table !== null) {
          chipAttrs["data-subtable-table"] = sub.target.table;
        }
        const chipLink = el("a", chipAttrs, view.text);
        if (view.tip) {
          chipLink.dataset.tipText = view.tip;
        }
        box.append(chipLink);
      } else if (rowKey !== null) {
        const chipLink = el(
          "a",
          {
            class: "table-subtable table-subtable-inline",
            href: recordHref(rowKey),
            tabindex: "-1",
            "data-subtable-record": rowKey,
          },
          view.text,
        );
        if (view.tip) {
          chipLink.dataset.tipText = view.tip;
        }
        box.append(chipLink);
      } else {
        const chipSpan = el("span", { class: "table-subtable table-subtable-inline" }, view.text);
        if (view.tip) {
          chipSpan.dataset.tipText = view.tip;
        }
        box.append(chipSpan);
      }
    } else if (view.href) {
      box.append(
        el(
          "a",
          {
            class: "table-url",
            href: view.href,
            target: "_blank",
            rel: "noopener noreferrer",
            tabindex: "-1",
          },
          view.text,
        ),
      );
    } else if (view.kind === "list" && view.refItems && view.refItems.length > 0) {
      view.refItems.forEach((entry, idx) => {
        if (idx > 0) {
          box.append(" ");
        }
        if (entry.ref) {
          const target = referenceTarget(entry.ref);
          box.append(
            el(
              "a",
              {
                class: "table-ref",
                href: sdk.navigation.href(target),
                tabindex: "-1",
                "data-ref-table": entry.ref.table,
                "data-ref-key": entry.ref.key,
              },
              entry.text,
            ),
          );
        } else if (entry.missing) {
          const chip = el("span", { class: "table-list-chip" }, entry.text);
          chip.append(
            el("span", { class: "table-stored-mark", "aria-label": "missing" }, "missing"),
          );
          if (entry.tip) {
            chip.dataset.tipText = entry.tip;
          }
          box.append(chip);
        } else {
          box.append(el("span", { class: "table-list-chip" }, entry.text));
        }
      });
    } else if (view.kind === "list" && view.items && view.items.length > 0) {
      const filterable = Boolean(field?.filterable);
      view.items.forEach((item, idx) => {
        if (idx > 0) {
          box.append(" ");
        }
        if (filterable && field) {
          const itemFilter = {
            field: field.name,
            op: /** @type {const} */ ("contains"),
            value: item,
          };
          box.append(
            el(
              "a",
              {
                class: "table-list-chip table-value-filter",
                href: href(withFilter(state, itemFilter)),
                tabindex: "-1",
                "data-filter-field": field.name,
                "data-filter-op": "contains",
                "data-filter-value": item,
              },
              item,
            ),
          );
        } else {
          box.append(el("span", { class: "table-list-chip" }, item));
        }
      });
    } else if (view.filter) {
      box.append(
        el(
          "a",
          {
            class: "table-value-filter",
            href: href(withFilter(state, view.filter)),
            tabindex: "-1",
            "data-filter-field": view.filter.field,
            "data-filter-op": view.filter.op,
            "data-filter-value": view.filter.value ?? "",
          },
          view.text,
        ),
      );
    } else if (recordKey !== null) {
      box.append(
        el(
          "a",
          {
            class: "table-row-link",
            href: recordHref(recordKey),
            tabindex: "-1",
          },
          view.text,
        ),
      );
    } else {
      box.append(view.kind === "absent" ? "—" : view.text);
    }
    if ((view.cut !== null || view.size !== null || view.truncated) && view.kind === "text") {
      box.append(el("span", { class: "table-cut", "aria-hidden": "true" }, "…"));
    }
    if (view.missing) {
      box.append(el("span", { class: "table-stored-mark", "aria-label": "missing" }, "missing"));
    }
    if (view.stored) {
      box.append(
        el(
          "span",
          { class: "table-stored-mark", "aria-label": `stored as ${view.stored}` },
          view.stored,
        ),
      );
    }
    if (view.tip && view.kind !== "subtable") {
      box.dataset.tipText = view.tip;
    }
    td.append(box);
    return td;
  }

  /**
   * The address of the record a reference names. A reference within the table opens on
   * this table's own address; one to another table opens on that table's address, a
   * sibling of this one in its source.
   *
   * @param {{table: string, key: string}} ref
   * @returns {{path: string, query: string}}
   */
  function referenceTarget(ref) {
    if (ctx.table !== undefined) {
      const query = new URLSearchParams({ table: ref.table, record: ref.key }).toString();
      return { path: ctx.collectionRoot ?? path, query };
    }
    const address = referenceAddress(path, tableOf(), ref.table);
    return { path: address, query: stateQuery(withRecord(EMPTY_STATE, ref.key)) };
  }

  /** The table id the schema answered for, "" for a source that is its own table. */
  function tableOf() {
    return tableId ?? "";
  }

  function drawEmpty() {
    const refused = page ? sortRefused(page) : null;
    if (refused !== null) {
      // A sort that could not be done in time answers no rows; the table has them.
      const name = fieldsByName.get(refused)?.title || refused;
      // One remedy, the one that always works: the table's own order needs no sort
      // (docs/design-system-messages.md).
      const box = noticeBox(
        "warning",
        `This table is too large to sort by “${name}”.`,
        el(
          "a",
          { href: href(withSort(state, refused, null)), class: "table-unsort" },
          "Show the table’s own order",
        ),
      );
      box.append(".");
      notes.append(box);
      return;
    }
    const filtered = isFiltered(state);
    const message = el(
      "p",
      { class: "table-empty" },
      filtered && page ? `${noMatchText(page)} ` : "This table has no rows.",
    );
    if (filtered) {
      const clear = el(
        "a",
        { href: href(withoutFilter(state)), class: "table-clear" },
        "Clear the search and filters",
      );
      message.append(clear);
    }
    notes.append(message);
  }

  function drawNotes() {
    notes.replaceChildren();
    for (const text of page ? pageNotes(page) : []) {
      notice("warning", text);
    }
    const currentPage = sameRows(answered, state) ? page : null;
    if (
      autoScanActive &&
      !autoScanStopped &&
      scanPaused &&
      currentPage?.next_after &&
      rows.length === 0
    ) {
      const progressText =
        typeof currentPage.examined === "number"
          ? `${formatCount(currentPage.examined)} rows checked`
          : "Scanning continues.";
      const stop = el("button", { type: "button", class: "btn table-stop-scan" }, "Stop");
      stop.addEventListener("click", () => {
        autoScanStopped = true;
        cancelAutoScan();
        drawNotes();
      });
      const row = el(
        "div",
        { class: "table-scan-progress", role: "status", "aria-label": "Searching rows" },
        el("span", { class: "table-scan-count" }, progressText),
        stop,
      );
      notes.append(row);
    } else if (scanPaused && currentPage?.next_after) {
      const resume = el(
        "button",
        { type: "button", class: "btn table-continue" },
        isFiltered(state) ? "Continue search" : "Continue reading",
      );
      resume.addEventListener("click", () => {
        resume.setAttribute("disabled", "disabled");
        moreFailed = false;
        if (rows.length === 0 && !pageHidden()) {
          startAutoScan(loadSeq);
        } else {
          void readMore();
        }
      });
      notes.append(resume);
    }
    for (const kept of [stateNotice, liveNotice, watchNotice]) {
      if (kept) {
        notes.append(kept);
      }
    }
    if (currentPage && rows.length === 0 && !autoScanActive) {
      drawEmpty();
    }
  }

  /**
   * @param {"warning" | "error"} severity
   * @param {string} text
   * @param {HTMLElement} [extra]
   */
  function notice(severity, text, extra) {
    notes.append(noticeBox(severity, text, extra));
  }

  /**
   * The host's notice: an error is an alert, a warning a status.
   *
   * @param {"warning" | "error"} severity
   * @param {string} text
   * @param {HTMLElement} [extra]
   */
  function noticeBox(severity, text, extra) {
    const box = el(
      "div",
      {
        class: "notice table-notice",
        "data-severity": severity,
        role: severity === "error" ? "alert" : "status",
      },
      text,
    );
    if (extra) {
      box.append(" ", extra);
    }
    return box;
  }

  /** @param {unknown} error */
  function failed(error) {
    cancelAutoScan();
    page = null;
    rows = [];
    resetRetainedWindow();
    tbody.replaceChildren();
    thead.replaceChildren();
    theadHeight = null;
    resetWindowState();
    table.hidden = true;
    exportButton.setAttribute("disabled", "disabled");
    status.textContent = "";
    notes.replaceChildren();
    if (errorCode(error) === "source_unreadable") {
      // The file is there but holds no table, as a JSON document that is not a list of
      // records: the source's own words say why, and no query of the view can change it.
      toolbar.hidden = true;
      notice("warning", errorText(error));
      return;
    }
    const hasQuery = stateQuery(withRecord(state, null)) !== "";
    if (!hasQuery) {
      const retry = el("button", { type: "button", class: "btn table-retry" }, "Retry");
      retry.addEventListener("click", () => {
        retry.setAttribute("disabled", "disabled");
        void (async () => {
          try {
            if (fields.length === 0) {
              await loadSchema();
            }
            if (!disposed) {
              await loadRows();
            }
          } catch (retryError) {
            if (!disposed && !isAbort(retryError)) {
              failed(retryError);
            }
          }
        })();
      });
      notice("error", `The table could not be read. ${errorText(error)}`, retry);
      return;
    }
    notice(
      "error",
      `The table could not be read. ${errorText(error)}`,
      el("a", { href: href(EMPTY_STATE), class: "table-reset" }, "Show the whole table"),
    );
  }

  function drawChips() {
    const made = [];
    if (state.ref) {
      made.push(referenceChip(state.ref, state.via, withRef(state, null)));
    }
    for (const filter of state.filters) {
      made.push(
        chip(
          filter.field,
          filterLabel(filter, fieldsByName.get(filter.field)),
          withoutFilter(state, filter.field, filter.op, filter.value),
          filter.op,
          filter.value,
        ),
      );
    }
    chips.replaceChildren(...made);
    const activeCount = state.filters.length + (state.q ? 1 : 0) + (state.ref ? 1 : 0);
    clearAllButton.hidden = activeCount < 2;
  }

  /** @param {string | undefined} via */
  function relationshipContext(via) {
    if (via === undefined) {
      return "";
    }
    try {
      const [names] = JSON.parse(via);
      if (Array.isArray(names) && names.length && names.every((name) => typeof name === "string")) {
        return ` via ${names.map((name) => fieldsByName.get(name)?.title || name).join(", ")}`;
      }
    } catch {
      // The rows route reports invalid filters.
    }
    return "";
  }

  /** @param {string} raw @param {string | undefined} via @param {TableState} without */
  function referenceChip(raw, via, without) {
    const boundary = raw.lastIndexOf(":");
    const context = relationshipContext(via);
    const pill = chip("ref", `Referencing ${raw}${context}`, without);
    if (boundary < 0 || tableId === null) {
      return pill;
    }
    const ref = { table: raw.slice(0, boundary), key: raw.slice(boundary + 1) };
    const target = referenceTarget(ref);
    const link = el(
      "a",
      {
        class: "table-open-ref",
        href: sdk.navigation.href(target),
        "data-path": target.path,
        "data-query": target.query,
        "data-tip-text": raw,
      },
      raw,
    );
    const label = /** @type {HTMLElement} */ (pill.firstChild);
    const remove = /** @type {HTMLElement} */ (pill.lastChild);
    label.replaceChildren("Referencing ", link, context);
    void getCard(ref).then(
      (answer) => {
        if (!pill.isConnected) {
          return;
        }
        const display = presentCell(answer.label, undefined);
        if (["text", "number"].includes(display.kind) && display.text) {
          link.textContent = display.text;
          remove.setAttribute(
            "aria-label",
            `Remove the filter Referencing ${display.text}${context}`,
          );
        }
      },
      () => {},
    );
    return pill;
  }

  /** The table filter-chip remove control glyph (matches KPress's `x` icon). */
  const REMOVE_GLYPH = // Lucide `x`
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

  /**
   * @param {string} name
   * @param {string} label
   * @param {TableState} without
   * @param {string} [op]
   * @param {string | null} [value]
   */
  function chip(name, label, without, op, value) {
    /** @type {Record<string, string>} */
    const attrs = {
      class: "table-chip-remove",
      href: href(without),
      "aria-label": `Remove the filter ${label}`,
      "data-chip": name,
    };
    if (op !== undefined) {
      attrs["data-chip-op"] = op;
    }
    const remove = el("a", attrs);
    if (value !== undefined && value !== null) {
      remove.setAttribute("data-chip-value", value);
    }
    remove.innerHTML = REMOVE_GLYPH;
    return el(
      "span",
      { class: "table-chip" },
      el("span", { class: "table-chip-label" }, label),
      remove,
    );
  }

  // ── Focus and selection ──────────────────────────────────────

  /** The element the focus stands on, if it is drawn. */
  function focusElement() {
    if (focus.row < 0) {
      return headControls()[focus.col] ?? null;
    }
    const tr = rowElements.get(focus.row);
    if (!tr) {
      return null;
    }
    if (focus.col < 0) {
      return tr;
    }
    const hasPos = positional();
    if (hasPos && focus.col === 0) {
      const posCell = /** @type {HTMLElement | undefined} */ (
        Array.from(tr.childNodes).find(
          (node) => /** @type {HTMLElement} */ (node).localName === "th",
        )
      );
      const posLink = /** @type {HTMLElement | undefined} */ (
        Array.from(posCell?.childNodes ?? []).find(
          (node) => /** @type {HTMLElement} */ (node).localName === "a",
        )
      );
      return posLink ?? posCell ?? tr;
    }
    const cells = /** @type {HTMLElement[]} */ (Array.from(tr.childNodes)).filter(
      (node) => node.localName === "td",
    );
    const cell = cells[focus.col - (hasPos ? 1 : 0)];
    if (!cell) {
      return tr;
    }
    if (cell.firstElementChild?.localName === "button") {
      return /** @type {HTMLButtonElement} */ (cell.firstElementChild);
    }
    const link = /** @type {HTMLElement | undefined} */ (
      Array.from(cell.firstChild?.childNodes ?? []).find(
        (node) => /** @type {HTMLElement} */ (node).localName === "a",
      )
    );
    return link ?? cell;
  }

  /** Make the focused element the grid's one Tab stop. */
  function syncFocusable() {
    for (const [index, tr] of rowElements) {
      tr.setAttribute("tabindex", index === focus.row && focus.col < 0 ? "0" : "-1");
    }
    for (const control of headControls()) {
      control.setAttribute("tabindex", "-1");
    }
    const target = focusElement();
    if (target) {
      target.setAttribute("tabindex", "0");
    }
  }

  /**
   * Move the focus to *next*, scrolling it into the window.
   *
   * @param {GridFocus} next
   */
  function moveFocus(next) {
    const wasInGrid = scroller.contains(doc.activeElement) || pendingFocusRestore;
    const previous = focusElement();
    if (previous && previous.localName !== "tr") {
      previous.setAttribute("tabindex", "-1");
    }
    focus = next;
    if (windowed && !printing && next.row >= 0) {
      revealRow(next.row);
    }
    syncFocusable();
    const target = focusElement();
    if (target) {
      pendingFocusRestore = false;
      target.focus({ preventScroll: true });
      // The header stays at the top of the box as it scrolls, so it needs no scroll.
      if (!windowed && next.row >= 0) {
        target.scrollIntoView?.({ block: "nearest" });
      }
      showCardFor(target);
    } else if (wasInGrid && next.row >= 0) {
      // The target row is currently evicted; restore focus onto it once readSegment mounts it.
      pendingFocusRestore = true;
    }
    schedulePlace();
  }

  /**
   * Scroll a windowed table so logical row *index* is in view, and draw it.
   *
   * @param {number} index
   */
  function revealRow(index) {
    const head = measuredTheadHeight();
    const view = Math.max(rowHeight, (scroller.clientHeight || rowHeight * 20) - head);
    const rebased = rebaseSegmentToRow({
      row: index,
      total: logicalTotal(),
      viewport: view,
      rowHeight,
      segmentStart,
      rebasePx: SEGMENT_REBASE_PX,
    });
    if (rebased.rebased) {
      segmentStart = rebased.segmentStart;
      scroller.scrollTop = rebased.rowTopPx;
    } else {
      const top = (index - segmentStart) * rowHeight;
      const scrollTop = scroller.scrollTop;
      if (top < scrollTop) {
        scroller.scrollTop = top;
      } else if (top + rowHeight > scrollTop + view) {
        scroller.scrollTop = top + rowHeight - view;
      }
    }
    drawWindow(false);
    if (index >= baseIndex && index < retainedEnd() && !rowElements.has(index)) {
      drawWindow(true);
    }
  }

  /** @param {{anchor: number, head: number} | null} next */
  function select(next) {
    selection = next;
    for (const [index, tr] of rowElements) {
      const on =
        next !== null &&
        index >= Math.min(next.anchor, next.head) &&
        index <= Math.max(next.anchor, next.head);
      if (on) {
        tr.setAttribute("aria-selected", "true");
      } else {
        tr.removeAttribute("aria-selected");
      }
    }
  }

  /** @param {KeyboardEvent} event */
  function onKeyDown(event) {
    releasePlace();
    // A chord is the browser's: Command-R reloads, Command-A selects (tests/test_modified_keys.py).
    if (event.altKey || event.ctrlKey || event.metaKey) {
      return;
    }
    const target = /** @type {Node | null} */ (event.target);
    if (target && event.key === "Escape" && !recordPane.hidden && recordPane.contains(target)) {
      // Escape in the record goes back to the table, as its Back link does.
      event.preventDefault();
      closeRecord();
      return;
    }
    if (!target || !scroller.contains(target) || rows.length === 0) {
      return;
    }
    const hasPos = positional();
    const actionCol = fit.visible.length + (hasPos ? 1 : 0);
    if (
      (event.key === "Enter" || event.key === " ") &&
      target === focusElement() &&
      focus.row >= 0 &&
      ctx.rowAction &&
      focus.col === actionCol
    ) {
      return;
    }
    if (event.key === " " && /** @type {HTMLElement} */ (target).localName === "button") {
      return;
    }
    const step = keyStep(focus, event, {
      rows: logicalTotal(),
      cols: actionCol + Number(!!ctx.rowAction),
      pageRows: Math.max(1, Math.floor((scroller.clientHeight || rowHeight * 10) / rowHeight) - 1),
      heads: headControls().length,
      headStarts: headStarts(),
      hasPosition: hasPos,
    });
    if (step.action === "none") {
      return;
    }
    if (step.action === "clear") {
      if (selection !== null) {
        event.preventDefault();
        select(null);
      }
      return;
    }
    event.preventDefault();
    switch (step.action) {
      case "move":
        select(null);
        moveFocus(step.focus);
        break;
      case "extend":
        select({ anchor: selection?.anchor ?? focus.row, head: step.focus.row });
        moveFocus({ row: step.focus.row, col: -1 });
        break;
      case "toggle":
        if (selection !== null && selection.anchor === focus.row && selection.head === focus.row) {
          select(null);
        } else {
          select({ anchor: focus.row, head: focus.row });
        }
        break;
      case "open": {
        const focusedRow = rowAt(focus.row);
        if (focusedRow) {
          openRecord(focusedRow.key);
        }
        break;
      }
      case "follow": {
        const link = focusElement();
        if (link?.localName === "a") {
          if (
            !activateLink(/** @type {HTMLAnchorElement} */ (link)) &&
            link.classList.contains("table-url")
          ) {
            link.click?.();
          }
        } else {
          const focusedRow = rowAt(focus.row);
          if (focusedRow) {
            openRecord(focusedRow.key);
          }
        }
        break;
      }
    }
  }

  /** Retained rows intersecting the active row selection, or all retained rows if unselected. */
  function selectedRows() {
    if (!selection) {
      return rows;
    }
    const low = Math.max(baseIndex, Math.min(selection.anchor, selection.head));
    const high = Math.min(retainedEnd() - 1, Math.max(selection.anchor, selection.head));
    if (high < low) {
      return [];
    }
    return rows.slice(low - baseIndex, high - baseIndex + 1);
  }

  /** @param {ClipboardEvent} event */
  function onCopy(event) {
    if (!selection || !event.clipboardData) {
      return;
    }
    const native = win.getSelection?.();
    if (native && !native.isCollapsed && String(native).length > 0) {
      return;
    }
    event.clipboardData.setData("text/plain", rowsTsv(fit.visible, selectedRows(), fields));
    event.preventDefault();
  }

  // ── Pointer ──────────────────────────────────────────────────

  /** @param {MouseEvent} event */
  function onClick(event) {
    pendingFocusRestore = false;
    const target = /** @type {HTMLElement | null} */ (event.target);
    if (!target) {
      return;
    }
    if (target === fitNote) {
      toggleColumnsMenu();
      return;
    }
    if (target === clearAllButton || isWithin(target, clearAllButton)) {
      go(withoutFilter(state));
      return;
    }
    if (siblingButton && (target === siblingButton || isWithin(target, siblingButton))) {
      toggleSiblingMenu();
      return;
    }
    if (target === columnsButton || isWithin(target, columnsButton)) {
      toggleColumnsMenu();
      return;
    }
    if (target === exportButton || isWithin(target, exportButton)) {
      toggleExportMenu();
      return;
    }
    const menuButton = ancestor(target, (node) => node.classList?.contains("table-head-menu"));
    if (menuButton) {
      toggleHeaderMenu(menuButton);
      return;
    }
    const sort = ancestor(target, (node) => node.classList?.contains("table-sort"));
    if (sort) {
      const name = sort.dataset.field ?? "";
      go(withSort(state, name));
      return;
    }
    const link = /** @type {HTMLAnchorElement | null} */ (
      ancestor(target, (node) => node.localName === "a")
    );
    if (link) {
      if (plainClick(event) && activateLink(link)) {
        event.preventDefault();
      }
      return;
    }
    if (
      ctx.rowAction &&
      ancestor(target, (node) => node.classList?.contains("table-action-cell"))
    ) {
      return;
    }
    const tr = ancestor(
      target,
      (node) => node.localName === "tr" && node.dataset.index !== undefined,
    );
    if (
      tr &&
      event.button === 0 &&
      event.shiftKey &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.altKey
    ) {
      const index = Number(tr.dataset.index);
      const anchor = selection?.anchor ?? (focus.row >= 0 ? focus.row : index);
      event.preventDefault();
      win.getSelection?.()?.removeAllRanges?.();
      select({ anchor, head: index });
      moveFocus({ row: index, col: -1 });
      return;
    }
    if (tr && plainClick(event) && !hasTextSelection()) {
      const index = Number(tr.dataset.index);
      const clicked = rowAt(index);
      if (clicked) {
        focus = { row: index, col: -1 };
        openRecord(clicked.key);
      }
    }
  }

  /**
   * Follow one of the view's own links: a filter, a chip's removal, a reference, a row's
   * number, a refused sort's way back, or a reset.
   *
   * @param {HTMLAnchorElement} link
   */
  function activateLink(link) {
    if (link.classList.contains("table-value-filter")) {
      const field = link.dataset.filterField ?? "";
      const op = /** @type {import("./table-model.js").TableFilterOp} */ (
        link.dataset.filterOp || "eq"
      );
      // From a record too: the filter shows the table it narrows.
      const filter = {
        field,
        op,
        value: link.dataset.filterValue ?? "",
      };
      go(withRecord(withFilter(state, filter), null));
    } else if (link.classList.contains("table-chip-remove")) {
      const name = link.dataset.chip ?? "";
      const chipOp = link.dataset.chipOp;
      const chipValue = link.dataset.chipValue;
      go(
        name === "ref"
          ? withRef(state, null)
          : withoutFilter(state, name, chipOp, chipValue !== undefined ? chipValue : undefined),
      );
    } else if (link.classList.contains("table-clear")) {
      go(withoutFilter(state));
    } else if (link.classList.contains("table-reset")) {
      go(EMPTY_STATE);
    } else if (link.classList.contains("table-unsort")) {
      go(withSort(state, state.sort ?? "", null));
    } else if (
      link.classList.contains("table-position") ||
      link.classList.contains("table-row-link")
    ) {
      const tr = ancestor(link, (node) => node.localName === "tr");
      const index = Number(tr?.dataset.index ?? baseIndex);
      const targetRow = rowAt(index);
      if (targetRow) {
        focus = { row: index, col: -1 };
        openRecord(targetRow.key);
      }
    } else if (link.classList.contains("table-ref")) {
      const ref = { table: link.dataset.refTable ?? "", key: link.dataset.refKey ?? "" };
      openAddress(referenceTarget(ref));
    } else if (link.classList.contains("table-subtable-inline")) {
      const targetKey = link.dataset.subtableRecord ?? "";
      const tr = ancestor(link, (node) => node.localName === "tr");
      if (tr?.dataset.index !== undefined) {
        const index = Number(tr.dataset.index);
        if (Number.isInteger(index)) {
          focus = { row: index, col: -1 };
        }
      }
      if (targetKey) {
        openRecord(targetKey);
      }
    } else if (
      (link.classList.contains("table-subtable") ||
        link.classList.contains("table-subtable-open")) &&
      link.dataset.subtablePath
    ) {
      flushPlace();
      const dest = subtableAddress({
        path: link.dataset.subtablePath,
        table: link.dataset.subtableTable || null,
      });
      openAddress(dest, { viewId: "table", state: buildReturnState() });
    } else if (link.classList.contains("table-sibling-option")) {
      const nextTable = link.dataset.siblingTable ?? "";
      closeMenu(false);
      if (nextTable && nextTable !== ctx.table) {
        flushPlace();
        openAddress(
          { path, query: new URLSearchParams({ table: nextTable }).toString() },
          { viewId: "table" },
        );
      }
    } else if (link.classList.contains("table-return-link") && activeReturn) {
      const currentEntryReturn = readReturnState(history.state);
      const canGoBack =
        currentEntryReturn !== null &&
        currentEntryReturn.path === activeReturn.path &&
        currentEntryReturn.query === activeReturn.query &&
        (typeof history.length !== "number" || history.length > 1);
      if (canGoBack) {
        history.back();
      } else {
        openAddress({ path: activeReturn.path, query: activeReturn.query }, { viewId: "table" });
      }
    } else if (link.classList.contains("table-back")) {
      closeRecord();
    } else if (link.classList.contains("table-catalog-link") && ctx.catalogAddress) {
      openAddress({
        path: ctx.catalogAddress.path,
        query: ctx.catalogAddress.query ?? "",
        ...(ctx.catalogAddress.fragment ? { fragment: ctx.catalogAddress.fragment } : {}),
      });
    } else if (link.classList.contains("table-open-ref")) {
      openAddress({ path: link.dataset.path ?? path, query: link.dataset.query ?? "" });
    } else if (link.dataset.sourcePath !== undefined) {
      void sdk.navigation
        .open({ path: link.dataset.sourcePath })
        .catch((/** @type {unknown} */ error) => {
          console.warn("metabrowser table: could not open the source file", error);
        });
    } else {
      return false;
    }
    return true;
  }

  /**
   * Open another table's address, or this table's in another state. The shell keeps the
   * view of the file it shows when only the query changes, so this table's own address is
   * applied here.
   *
   * @param {{path: string, query: string, fragment?: string}} target
   * @param {{viewId?: string, state?: Record<string, unknown> | null}} [options]
   */
  function openAddress(target, options) {
    const targetTable = new URLSearchParams(target.query).get("table") ?? undefined;
    if (
      ctx.openCollectionAddress &&
      (normalPath(target.path) !== normalPath(path) || targetTable !== ctx.table)
    ) {
      ctx.openCollectionAddress(
        target,
        options?.state !== undefined ? { state: options.state } : undefined,
      );
      return;
    }
    if (normalPath(target.path) === normalPath(path)) {
      go(parseState(target.query));
      return;
    }
    /** @type {{replace?: boolean, viewId?: string, state?: Record<string, unknown> | null} | undefined} */
    const openOpts =
      options && (options.viewId !== undefined || options.state !== undefined)
        ? {
            ...(options.viewId !== undefined ? { viewId: options.viewId } : {}),
            ...(options.state !== undefined ? { state: options.state } : {}),
          }
        : undefined;
    void sdk.navigation.open(target, openOpts).catch((/** @type {unknown} */ error) => {
      console.warn("metabrowser table: could not open the table", error);
    });
  }

  /** @param {Event} event */
  function onScroll(event) {
    if (event.target !== scroller) {
      return;
    }
    const scrollLeft = scroller.scrollLeft ?? 0;
    if (scrollLeft !== lastScrollLeft) {
      lastScrollLeft = scrollLeft;
      if (openMenu?.opener.classList?.contains("table-head-menu")) {
        closeMenu(false);
      }
    }
    scheduleWindow();
    hideCard();
    if (pendingPlace) {
      holdPlace();
    } else {
      schedulePlace();
    }
  }

  let frame = 0;
  function scheduleWindow() {
    if (frame || !windowed) {
      return;
    }
    frame = win.requestAnimationFrame(() => {
      frame = 0;
      drawWindow(false);
    });
  }

  /** @type {ReturnType<typeof setTimeout> | 0} */
  let searchTimer = 0;
  function onSearchInput() {
    win.clearTimeout(searchTimer);
    searchTimer = win.setTimeout(() => {
      searchTimer = 0;
      if (search.value.trim() !== state.q) {
        go(withSearch(state, search.value), { replace: true });
      }
    }, SEARCH_DEBOUNCE_MS);
  }

  /** @param {KeyboardEvent} event */
  function onSearchKey(event) {
    if (event.key === "Enter") {
      win.clearTimeout(searchTimer);
      searchTimer = 0;
      if (search.value.trim() !== state.q) {
        go(withSearch(state, search.value), { replace: true });
      }
    }
  }

  // ── Menus ────────────────────────────────────────────────────

  /** @param {string} text @param {HTMLElement} [button] */
  function copyText(text, button) {
    const clipboard = win.navigator?.clipboard ?? globalThis.navigator?.clipboard;
    const writing =
      clipboard && typeof clipboard.writeText === "function"
        ? clipboard.writeText(text)
        : Promise.reject(new Error("Clipboard unavailable"));
    if (button && typeof sdk.showCopyResult === "function") {
      sdk.showCopyResult(button, writing);
    } else {
      void writing.catch(() => {});
    }
    return writing;
  }

  function toggleSiblingMenu() {
    if (!siblingButton || !siblingList) {
      return;
    }
    if (openMenu?.opener === siblingButton) {
      closeMenu(true);
      return;
    }
    closeMenu(false);
    const menu = el("div", {
      class: "menu table-menu",
      "data-menu": "sibling",
      role: "menu",
      "aria-label": "Tables in this file",
    });
    for (const item of siblingList) {
      const isCurrent = item.id === ctx.table;
      const dest = { path, query: new URLSearchParams({ table: item.id }).toString() };
      const optionAttrs = /** @type {Record<string, string>} */ ({
        class: "menu-item chip-menu-item table-sibling-option",
        role: "menuitem",
        href: sdk.navigation.href(dest),
        "data-sibling-table": item.id,
      });
      if (isCurrent) {
        optionAttrs["aria-current"] = "page";
      }
      const option = el(
        "a",
        optionAttrs,
        el("span", { class: "chip-menu-check", "aria-hidden": "true" }, isCurrent ? "✓" : ""),
        el("span", { class: "menu-item-label" }, item.label),
      );
      if (typeof item.estimate === "number") {
        option.append(el("span", { class: "chip-menu-count" }, formatCount(item.estimate)));
      }
      menu.append(option);
    }
    showMenu(menu, siblingButton);
  }

  function toggleExportMenu() {
    if (openMenu?.opener === exportButton) {
      closeMenu(true);
      return;
    }
    closeMenu(false);
    if (rows.length === 0) {
      return;
    }
    const targetRows = selectedRows();
    const scopeLabel = selection
      ? `${formatCount(targetRows.length)} selected ${targetRows.length === 1 ? "row" : "rows"}`
      : "visible rows";
    const menu = el("div", {
      class: "menu table-menu",
      role: "dialog",
      "aria-label": "Copy rows",
    });
    /** @param {string} label @param {() => string} build */
    const add = (label, build) => {
      const btn = el("button", { type: "button", class: "menu-item" }, label);
      btn.addEventListener("click", () => {
        closeMenu(true);
        void copyText(build(), exportButton);
      });
      menu.append(btn);
    };
    add(`Copy ${scopeLabel} as TSV`, () => rowsTsv(fit.visible, targetRows, fields));
    add(`Copy ${scopeLabel} as CSV`, () => rowsCsv(fit.visible, targetRows, fields));
    add(`Copy ${scopeLabel} as JSON`, () => rowsJson(fit.visible, targetRows, fields));
    showMenu(menu, exportButton);
  }

  function toggleColumnsMenu() {
    if (openMenu?.opener === columnsButton) {
      closeMenu(true);
      return;
    }
    closeMenu(false);
    const shown = new Set(state.cols ?? fit.visible);
    const menu = el("div", { class: "menu table-menu", role: "dialog", "aria-label": "Columns" });
    /** @type {Array<{heading: HTMLElement, rows: Array<{label: HTMLElement, search: string}>}>} */
    const sections = [];
    /** @type {HTMLInputElement[]} */
    const checkboxes = [];
    if (fields.length > 12) {
      const filterInput = /** @type {HTMLInputElement} */ (
        el("input", {
          type: "search",
          class: "field table-columns-filter",
          placeholder: "Filter columns",
          "aria-label": "Filter columns",
          spellcheck: "false",
        })
      );
      filterInput.addEventListener("input", () => {
        const needle = filterInput.value.trim().toLowerCase();
        for (const section of sections) {
          let visibleCount = 0;
          for (const row of section.rows) {
            const match = !needle || row.search.includes(needle);
            row.label.hidden = !match;
            if (match) {
              visibleCount += 1;
            }
          }
          section.heading.hidden = visibleCount === 0;
        }
      });
      menu.append(filterInput);
    }
    const plain = fields.filter((field) => !field.ref);
    const refs = fields.filter((field) => field.ref);
    for (const [heading, group] of /** @type {Array<[string, TableField[]]>} */ ([
      ["Fields", plain],
      ["References", refs],
    ])) {
      if (!group.length) {
        continue;
      }
      const headingEl = el("div", { class: "group-heading" }, heading);
      menu.append(headingEl);
      /** @type {Array<{label: HTMLElement, search: string}>} */
      const sectionRows = [];
      for (const field of group) {
        const box = /** @type {HTMLInputElement} */ (
          el("input", { type: "checkbox", "data-field": field.name })
        );
        box.checked = shown.has(field.name);
        checkboxes.push(box);
        const title = field.title || field.name;
        const label = el("label", { class: "menu-item table-menu-check" }, box, title);
        if (field.description) {
          box.setAttribute("aria-description", field.description);
          label.dataset.tipText = field.description;
        }
        sectionRows.push({
          label,
          search: `${field.name} ${title}`.toLowerCase(),
        });
        menu.append(label);
      }
      sections.push({ heading: headingEl, rows: sectionRows });
    }
    menu.append(
      el("button", { type: "button", class: "menu-item table-columns-reset" }, "Default columns"),
    );
    menu.addEventListener("change", (event) => {
      const box = /** @type {HTMLInputElement} */ (event.target);
      if (box.dataset.field === undefined) {
        return;
      }
      const name = box.dataset.field;
      const current = state.cols ? [...state.cols] : [...fit.visible];
      const next = box.checked
        ? fields
            .map((field) => field.name)
            .filter((item) => item === name || current.includes(item))
        : current.filter((item) => item !== name);
      const nextCols = next.length ? next : null;
      go(withColumns(state, nextCols), { replace: true });
      if (nextCols === null) {
        const defaults = new Set(
          defaultColumns.length ? defaultColumns : fit.visible.length ? fit.visible : columns,
        );
        for (const checkbox of checkboxes) {
          checkbox.checked = defaults.has(checkbox.dataset.field ?? "");
        }
      }
    });
    menu.addEventListener("click", (event) => {
      if (
        ancestor(/** @type {HTMLElement} */ (event.target), (node) =>
          node.classList?.contains("table-columns-reset"),
        )
      ) {
        go(withColumns(state, null), { replace: true });
        closeMenu(true);
      }
    });
    showMenu(menu, columnsButton);
  }

  /** @param {HTMLElement} button */
  function toggleHeaderMenu(button) {
    if (openMenu?.opener === button) {
      closeMenu(true);
      return;
    }
    closeMenu(false);
    const name = button.dataset.field ?? "";
    const field = fieldsByName.get(name);
    // A dialog, not a menu: it holds a form, and Tab, not the arrows, moves through it.
    const menu = el("div", {
      class: "menu table-menu",
      role: "dialog",
      "aria-label": `${field?.title || name}: sort, filter, or hide`,
    });
    /** @param {string} label @param {() => void} run */
    const item = (label, run) => {
      const control = el("button", { type: "button", class: "menu-item" }, label);
      control.addEventListener("click", () => {
        closeMenu(true);
        run();
      });
      menu.append(control);
    };
    if (field?.sortable) {
      item("Sort ascending", () => go(withSort(state, name, "asc")));
      item("Sort descending", () => go(withSort(state, name, "desc")));
      if (state.sort === name) {
        item("The table's own order", () => go(withSort(state, name, null)));
      }
    } else if (field?.sort_note) {
      menu.append(el("div", { class: "table-menu-note" }, `Not sortable: ${field.sort_note}`));
    }
    if (field?.filterable) {
      menu.append(filterForm(name, field));
    }
    // Which columns show is how the table is viewed, not a step Back walks: the address
    // is replaced, as the Columns menu replaces it.
    item("Hide column", () => {
      const current = state.cols ? [...state.cols] : [...fit.visible];
      const next = current.filter((item) => item !== name);
      go(withColumns(state, next.length ? next : null), { replace: true });
    });
    showMenu(menu, button);
  }

  /**
   * The header menu's filter: an operator and a value, applied with Enter or Filter.
   *
   * @param {string} name
   * @param {TableField} field
   */
  function filterForm(name, field) {
    const matching = state.filters.filter((filter) => filter.field === name);
    const current = matching.length ? matching[matching.length - 1] : undefined;
    const form = el("form", {
      class: "table-filter-form",
      "aria-label": `Filter ${field.title || name}`,
    });
    const op = /** @type {HTMLSelectElement} */ (
      el("select", { class: "field table-filter-op", "aria-label": "Operator" })
    );
    const allowContains =
      field.type === "text" ||
      field.type === "date" ||
      field.type === "datetime" ||
      field.type === "unknown" ||
      Boolean(field.list);
    const hideOrder = field.type === "boolean" || field.type === "json" || Boolean(field.list);
    /** @type {string[]} */
    const allowedOps = [];
    for (const candidate of FILTER_OPS) {
      if (candidate === "contains" && !allowContains) {
        continue;
      }
      if (
        hideOrder &&
        (candidate === "lt" || candidate === "le" || candidate === "gt" || candidate === "ge")
      ) {
        continue;
      }
      allowedOps.push(candidate);
      const option = /** @type {HTMLOptionElement} */ (
        el("option", { value: candidate }, FILTER_OP_LABELS[candidate])
      );
      option.selected = (current?.op ?? "eq") === candidate;
      op.append(option);
    }
    const initialOp =
      current?.op && allowedOps.includes(current.op) ? current.op : (allowedOps[0] ?? "eq");
    op.value = initialOp;

    const textInput = /** @type {HTMLInputElement} */ (
      el("input", {
        class: "field table-filter-value",
        type: "text",
        "aria-label": "Value",
        spellcheck: "false",
      })
    );
    textInput.value = current?.value ?? "";

    const choiceValues =
      field.type === "boolean"
        ? ["true", "false"]
        : Array.isArray(field.enum) && field.enum.length > 0
          ? [...field.enum]
          : null;
    /** @type {HTMLSelectElement | null} */
    let choiceSelect = null;
    if (choiceValues) {
      choiceSelect = /** @type {HTMLSelectElement} */ (
        el("select", { class: "field table-filter-value", "aria-label": "Value" })
      );
      for (const item of choiceValues) {
        const option = /** @type {HTMLOptionElement} */ (el("option", { value: item }, item));
        option.selected = current?.value === item;
        choiceSelect.append(option);
      }
      choiceSelect.value =
        current?.value && choiceValues.includes(current.value) ? current.value : choiceValues[0];
    }

    function syncValueControl() {
      const chosen = op.value;
      const valueless = chosen === "null" || chosen === "notnull";
      const useSelect = choiceSelect !== null && !valueless && (chosen === "eq" || chosen === "ne");
      textInput.hidden = valueless || useSelect;
      if (valueless || useSelect) {
        textInput.setAttribute("disabled", "disabled");
      } else {
        textInput.removeAttribute("disabled");
      }
      if (choiceSelect) {
        choiceSelect.hidden = !useSelect;
        if (useSelect) {
          choiceSelect.removeAttribute("disabled");
        } else {
          choiceSelect.setAttribute("disabled", "disabled");
        }
      }
    }

    op.addEventListener("change", syncValueControl);
    syncValueControl();

    const submit = el("button", { type: "submit", class: "btn" }, "Filter");
    if (choiceSelect) {
      form.append(op, choiceSelect, textInput, submit);
    } else {
      form.append(op, textInput, submit);
    }
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const chosen = /** @type {import("./table-model.js").TableFilterOp} */ (op.value);
      const valueless = chosen === "null" || chosen === "notnull";
      const useSelect = choiceSelect !== null && !valueless && (chosen === "eq" || chosen === "ne");
      const rawValue = valueless
        ? null
        : useSelect && choiceSelect
          ? choiceSelect.value
          : textInput.value;
      closeMenu(true);
      go(withFilter(state, { field: name, op: chosen, value: rawValue }));
    });
    return form;
  }

  /**
   * @param {HTMLElement} menu
   * @param {HTMLElement} opener
   */
  function showMenu(menu, opener) {
    openMenu = { menu, opener };
    opener.setAttribute("aria-expanded", "true");
    // Focusable itself, so a press on its text keeps the focus in it; it closes when the
    // focus leaves it for anything but its opener, as Tab past its last control does.
    menu.setAttribute("tabindex", "-1");
    root.append(menu);
    dismissal?.opened();
    const anchor = opener.getBoundingClientRect?.();
    const frameBox = root.getBoundingClientRect?.();
    if (anchor && frameBox) {
      const menuBox = menu.getBoundingClientRect?.();
      const menuWidth = menuBox?.width || 0;
      const menuHeight = menuBox?.height || 0;
      let left = anchor.left - frameBox.left;
      if (frameBox.width > 0 && menuWidth > 0 && left + menuWidth > frameBox.width) {
        left = anchor.right - frameBox.left - menuWidth;
      }
      if (frameBox.width > 0) {
        left = Math.max(0, Math.min(left, Math.max(0, frameBox.width - menuWidth)));
      } else {
        left = Math.max(0, left);
      }
      let top = anchor.bottom - frameBox.top + 2;
      if (frameBox.height > 0 && menuHeight > 0 && top + menuHeight > frameBox.height) {
        const above = anchor.top - frameBox.top - menuHeight - 2;
        top = above >= 0 ? above : Math.max(0, frameBox.height - menuHeight);
      }
      menu.style.setProperty("top", `${top}px`);
      menu.style.setProperty("left", `${left}px`);
    }
    const first = /** @type {HTMLElement | null} */ (
      menu.querySelector?.(
        "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled])",
      ) ?? null
    );
    first?.focus();
  }

  /** @param {boolean} restore */
  function closeMenu(restore) {
    if (!openMenu) {
      return;
    }
    const { menu, opener } = openMenu;
    openMenu = null;
    dismissal?.closed();
    opener.setAttribute("aria-expanded", "false");
    menu.remove();
    if (restore && opener.isConnected) {
      opener.focus();
    }
  }

  /** @param {PointerEvent} event */
  function onPointerDown(event) {
    releasePlace();
    if (event.shiftKey && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.altKey) {
      const target = /** @type {HTMLElement | null} */ (event.target);
      if (
        target &&
        !ancestor(target, (node) => node.localName === "a") &&
        ancestor(target, (node) => node.localName === "tr" && node.dataset.index !== undefined)
      ) {
        // Prevent browser text-range highlighting from breaking Shift+Click row selection and TSV copy.
        event.preventDefault();
      }
    }
  }

  // ── The record ───────────────────────────────────────────────

  /** @param {string} key */
  function openRecord(key) {
    const next = withRecord(state, key);
    // go writes the place to the table's entry before it pushes the record's.
    go(next);
    pushedRecord = stateQuery(parseState(scopedStateQuery(next)));
  }

  /**
   * Back to the table. When the browser's address is the record entry this view pushed
   * from the grid, the table's entry is the one behind it, so this is Back. Otherwise (a
   * record opened from its link, one a link inside a record opened, or a push the browser
   * dropped, which left the address as it was) the table's address replaces the entry, so
   * the reader never leaves the table for whatever page came before it.
   */
  function closeRecord() {
    const behind = pushedRecord !== null && addressQuery() === pushedRecord;
    pushedRecord = null;
    if (behind) {
      history.back();
      return;
    }
    go(withRecord(state, null), { replace: true });
  }

  /**
   * The query the browser's address holds, as the view writes it, or null when it cannot
   * be read. The shell's own target follows the view even when the browser drops a
   * history write; the address does not.
   */
  function addressQuery() {
    try {
      return stateQuery(parseState((loc.search ?? "").replace(/^\?/, "")));
    } catch {
      return null;
    }
  }

  let recordSeq = 0;
  /** @type {HTMLElement | null} */
  let recordLiveNotice = null;
  /**
   * @param {string} key
   * @param {boolean} [again] a live refresh of the record on screen
   * @param {boolean} [metadataChanged] Refresh field descriptions and backlinks even when cells agree.
   * @param {() => boolean} [canCommit] Permission check for live record updates.
   * @param {AbortSignal} [signal] Optional caller signal (live refresh passes its own so Pause aborts immediately).
   */
  async function showRecord(key, again = false, metadataChanged = false, canCommit, signal) {
    const seq = ++recordSeq;
    if (!again) {
      hideCard();
      closeMenu(false);
      recordLiveNotice = null;
      toolbar.hidden = true;
      notes.hidden = true;
      scroller.hidden = true;
      recordPane.hidden = false;
      recordPane.setAttribute("aria-busy", "true");
    }
    /** @type {Record<string, string>} */
    const params = { key };
    if (!again && page?.generation && rowPosition(key) !== null) {
      params.generation = page.generation;
    }
    try {
      const record = /** @type {RecordAnswer} */ (
        /** @type {unknown} */ (await ask("record", params, signal ?? abort.signal))
      );
      if (seq !== recordSeq || disposed || (canCommit && !canCommit())) {
        return;
      }
      if (fields.length === 0) {
        await schemaReady;
        if (seq !== recordSeq || disposed || (canCommit && !canCommit())) {
          return;
        }
      }
      if (recordLiveNotice) {
        recordLiveNotice.remove();
        recordLiveNotice = null;
      }
      // A row named by position may be another row once its file changed: the server
      // says so for a key read under an older generation, and the view when a live
      // refresh finds other cells at the position.
      const cells = JSON.stringify(record.cells);
      const details = JSON.stringify([
        record.label ?? null,
        record.source_path ?? null,
        record.body_markdown ?? null,
        record.diagnostics ?? null,
        record.field_diagnostics ?? null,
        record.referenced_by ?? null,
      ]);
      const shown = shownRecord;
      if (shownRecord.key !== key) {
        shownRecord = { key, cells, details, moved: false };
      } else if (again && record.positional && cells !== shownRecord.cells) {
        shownRecord = { key, cells, details, moved: true };
      } else if (again) {
        shownRecord = { ...shownRecord, cells, details };
      }
      if (
        again &&
        !metadataChanged &&
        shown.key === key &&
        shown.cells === cells &&
        shown.details === details &&
        shown.moved === shownRecord.moved
      ) {
        // Read again and the same: keep pane focus/scroll, only sync Prev/Next against rows.
        syncRecordNav();
        return;
      }
      recordSchemaDirty = false;
      drawRecord(shownRecord.moved ? { ...record, generation_moved: true } : record, again);
    } catch (error) {
      if (seq !== recordSeq || disposed || isAbort(error) || (canCommit && !canCommit())) {
        return;
      }
      if (again && shownRecord.key === key && recordPane.childNodes.length > 0) {
        // Preserve the last rendered record on transient live-refresh errors.
        const code = errorCode(error);
        const warning = noticeBox("warning", liveFailure(code, "record"));
        warning.classList.add("table-record-live-notice");
        if (recordLiveNotice) {
          recordLiveNotice.replaceWith(warning);
        } else {
          const headEl = recordPane.firstChild;
          if (headEl?.nextSibling) {
            recordPane.insertBefore(warning, headEl.nextSibling);
          } else {
            recordPane.append(warning);
          }
        }
        recordLiveNotice = warning;
        return;
      }
      releaseRecord();
      recordPane.replaceChildren(
        backLink(),
        noticeBox("error", `This record could not be read. ${errorText(error)}`),
      );
    } finally {
      if (seq === recordSeq) {
        recordPane.removeAttribute("aria-busy");
        if (!again) {
          drainRefreshAgain();
        }
      }
    }
  }

  /** Dispose of what the open record's JSON values and Markdown body drew. */
  function releaseRecord() {
    recordActionsEl = null;
    recordSchemaDirty = false;
    const mounts = recordMounts;
    recordMounts = [];
    for (const mount of mounts) {
      mount.dispose?.();
    }
  }

  /** @param {-1 | 1} delta */
  function stepRecord(delta) {
    if (!shownRecord.key) {
      return;
    }
    const currentIndex = rows.findIndex((item) => item.key === shownRecord.key);
    const targetIndex = currentIndex + delta;
    if (currentIndex < 0 || targetIndex < 0 || targetIndex >= rows.length) {
      return;
    }
    const target = rows[targetIndex];
    if (!target) {
      return;
    }
    focus = { row: baseIndex + targetIndex, col: -1 };
    const nextState = withRecord(state, target.key);
    if (pushedRecord !== null && addressQuery() === pushedRecord) {
      pushedRecord = stateQuery(parseState(scopedStateQuery(nextState)));
    } else {
      pushedRecord = null;
    }
    go(nextState, { replace: true });
  }

  /** Synchronize Previous/Next buttons in the open record inspector with current `rows`. */
  function syncRecordNav() {
    if (recordPane.hidden || !recordActionsEl || !shownRecord.key) {
      return;
    }
    const rowIndex = rows.findIndex((item) => item.key === shownRecord.key);
    let prev = /** @type {HTMLButtonElement | null} */ (recordControls.get("prev") ?? null);
    let nextBtn = /** @type {HTMLButtonElement | null} */ (recordControls.get("next") ?? null);
    if (rowIndex < 0 || rows.length <= 1) {
      prev?.remove();
      nextBtn?.remove();
      recordControls.delete("prev");
      recordControls.delete("next");
      return;
    }
    if (!prev || !nextBtn) {
      prev = /** @type {HTMLButtonElement} */ (
        el("button", { type: "button", class: "btn table-record-prev" }, "Previous")
      );
      prev.addEventListener("click", () => stepRecord(-1));
      nextBtn = /** @type {HTMLButtonElement} */ (
        el("button", { type: "button", class: "btn table-record-next" }, "Next")
      );
      nextBtn.addEventListener("click", () => stepRecord(1));
      recordControls.set("prev", prev);
      recordControls.set("next", nextBtn);
      const firstChild = recordActionsEl.firstChild;
      if (firstChild) {
        recordActionsEl.insertBefore(prev, firstChild);
        recordActionsEl.insertBefore(nextBtn, firstChild);
      } else {
        recordActionsEl.append(prev, nextBtn);
      }
    }
    if (rowIndex === 0) {
      prev.setAttribute("disabled", "disabled");
    } else {
      prev.removeAttribute("disabled");
    }
    if (rowIndex >= rows.length - 1) {
      nextBtn.setAttribute("disabled", "disabled");
    } else {
      nextBtn.removeAttribute("disabled");
    }
  }

  /**
   * Build formatted JSON or TSV text for a single record.
   * @param {RecordAnswer} record
   * @param {"json" | "tsv"} format
   */
  function serializeRecord(record, format) {
    const names = fields.map((field) => field.name);
    if (format === "tsv") {
      return rowsTsv(names, [{ key: record.key, cells: record.cells }], fields);
    }
    /** @type {Record<string, unknown>} */
    const out = Object.create(null);
    for (const field of fields) {
      const rawCell = Object.hasOwn(record.cells, field.name)
        ? record.cells[field.name]
        : undefined;
      const val = cellExportValue(rawCell, field);
      if (val !== undefined) {
        out[field.name] = val;
      }
    }
    return `${JSON.stringify(out, null, 2)}\n`;
  }

  /**
   * Render one nested object-array field inside Record Detail:
   * - `count === 0`: static muted `Empty (0 rows)`
   * - `1 <= count <= SUBTABLE_INLINE_MAX_ROWS`: all rows inline in `.data-grid` + compact
   *   `Open as table` link (when addressable) + optional raw JSON toggle
   * - `count > SUBTABLE_INLINE_MAX_ROWS`: bounded 5-row × up-to-6-col preview +
   *   `"Showing <k> of <N> rows"` + prominent `Open full table` button (when addressable)
   *
   * @param {SubtableView} sub
   * @param {TableField} field
   */
  function renderRecordSubtable(sub, field) {
    if (sub.count === 0) {
      return el("span", { class: "table-cell-null table-record-subtable-empty" }, "Empty (0 rows)");
    }
    const isInline = sub.count <= SUBTABLE_INLINE_MAX_ROWS;
    const rawRows = sub.previewRows ?? [];
    const shownRows = isInline
      ? rawRows.slice(0, SUBTABLE_INLINE_MAX_ROWS)
      : rawRows.slice(0, SUBTABLE_PREVIEW_ROWS);
    const cols = isInline ? [...sub.columns] : sub.columns.slice(0, SUBTABLE_PREVIEW_COLS);
    const wrap = el("div", { class: "table-record-subtable-wrap" });

    if (shownRows.length > 0 && cols.length > 0) {
      const numericCols = new Set(
        cols.filter((col) => {
          let sawNumber = false;
          for (const item of shownRows) {
            if (!Object.hasOwn(item, col) || item[col] === null || item[col] === undefined) {
              continue;
            }
            if (typeof item[col] === "number") {
              sawNumber = true;
            } else {
              return false;
            }
          }
          return sawNumber;
        }),
      );
      const subHeadRow = el("tr", {});
      for (const col of cols) {
        subHeadRow.append(
          el("th", { scope: "col", class: numericCols.has(col) ? "data-num" : "" }, col),
        );
      }
      const subBody = el("tbody", {});
      for (const item of shownRows) {
        const subTr = el("tr", {});
        for (const col of cols) {
          const hasCol = Object.hasOwn(item, col);
          const rawVal = hasCol ? item[col] : undefined;
          const isNum = numericCols.has(col) || typeof rawVal === "number";
          const subTd = el("td", {
            class: isNum ? "table-record-subtable-cell data-num" : "table-record-subtable-cell",
          });
          if (rawVal === undefined) {
            subTd.append(el("span", { class: "table-cell-absent" }, "—"));
          } else if (rawVal === null) {
            subTd.append(el("span", { class: "table-cell-null data-literal" }, "null"));
          } else {
            subTd.append(String(rawVal));
          }
          subTr.append(subTd);
        }
        subBody.append(subTr);
      }
      const subGrid = el(
        "table",
        { class: "data-grid table-record-subtable" },
        el("thead", {}, subHeadRow),
        subBody,
      );
      wrap.append(el("div", { class: "table-record-subtable-scroll" }, subGrid));
    }

    const footer = el("div", { class: "table-record-subtable-footer" });
    if (!isInline) {
      const shownCount = shownRows.length;
      const summary =
        shownCount > 0
          ? `Showing ${formatCount(shownCount)} of ${formatCount(sub.count)} rows`
          : `${formatCount(sub.count)} rows`;
      footer.append(el("span", { class: "table-record-subtable-summary" }, summary));
    }
    if (sub.target) {
      const dest = subtableAddress(sub.target);
      /** @type {Record<string, string>} */
      const openAttrs = {
        class: isInline ? "table-subtable-open" : "btn table-subtable-open",
        href: sdk.navigation.href(dest),
        "data-subtable-path": sub.target.path,
      };
      if (sub.target.table !== null) {
        openAttrs["data-subtable-table"] = sub.target.table;
      }
      const openLink = el("a", openAttrs, isInline ? "Open as table" : "Open full table");
      recordControls.set(`field:${field.name}`, openLink);
      footer.append(openLink);
    }
    if (isInline && shownRows.length > 0) {
      const rawPre = el(
        "pre",
        { class: "table-record-subtable-raw data-literal", hidden: "" },
        JSON.stringify(shownRows, null, 2),
      );
      const rawToggle = el(
        "button",
        {
          type: "button",
          class: "btn table-subtable-raw-toggle",
          "aria-expanded": "false",
        },
        "Raw JSON",
      );
      rawToggle.addEventListener("click", (event) => {
        event.stopPropagation();
        const nextShown = rawPre.hidden;
        rawPre.hidden = !nextShown;
        rawToggle.setAttribute("aria-expanded", nextShown ? "true" : "false");
        rawToggle.textContent = nextShown ? "Hide raw JSON" : "Raw JSON";
      });
      recordControls.set(`raw:${field.name}`, rawToggle);
      footer.append(rawToggle);
      if (footer.childNodes.length > 0) {
        wrap.append(footer);
      }
      wrap.append(rawPre);
      return wrap;
    }
    if (footer.childNodes.length > 0) {
      wrap.append(footer);
    }
    return wrap;
  }

  /**
   * @param {RecordAnswer} record
   * @param {boolean} [again] a live redraw, which keeps the focus on its control and the
   *   pane's scroll, where a record opened puts the focus on Back
   */
  function drawRecord(record, again = false) {
    const focused = again
      ? [...recordControls].find(([, control]) => control === doc.activeElement)?.[0]
      : undefined;
    const scrolled = recordPane.scrollTop;
    recordControls = new Map();
    recordLiveNotice = null;
    releaseRecord();
    const position = rowPosition(record.key);
    const heading = el(
      "h2",
      { class: "table-record-title" },
      record.label || (position !== null ? `Row ${formatCount(position)}` : recordLabel(record)),
    );
    const back = backLink();
    recordControls.set("back", back);
    recordControls.set("live", recordPill);
    const actions = el("div", { class: "table-record-actions" });
    recordActionsEl = actions;
    const copyRecordBtn = el(
      "button",
      {
        type: "button",
        class: "btn table-record-copy",
        "aria-haspopup": "dialog",
        "aria-expanded": "false",
      },
      "Copy record",
    );
    copyRecordBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      if (openMenu?.opener === copyRecordBtn) {
        closeMenu(true);
        return;
      }
      closeMenu(false);
      const menu = el("div", {
        class: "menu table-menu",
        role: "dialog",
        "aria-label": "Copy record",
      });
      for (const [label, fmt] of /** @type {Array<[string, "json" | "tsv"]>} */ ([
        ["Copy as JSON", "json"],
        ["Copy as TSV", "tsv"],
      ])) {
        const option = el("button", { type: "button", class: "menu-item" }, label);
        option.addEventListener("click", () => {
          closeMenu(true);
          void copyText(serializeRecord(record, fmt), copyRecordBtn);
        });
        menu.append(option);
      }
      showMenu(menu, copyRecordBtn);
    });
    recordControls.set("copy-record", copyRecordBtn);
    actions.append(copyRecordBtn, recordPill);
    syncRecordNav();
    const head = el("div", { class: "table-record-head" }, back, heading, actions);
    const parts = [head];
    if (record.source_path) {
      const icon = sdk.fileTypeIcon(record.source_path);
      const mark = el("span", {
        class: `file-identity-icon ${icon.className}`,
        style: icon.style,
        "aria-hidden": "true",
      });
      mark.innerHTML = icon.svg;
      const source = el(
        "a",
        {
          class: "table-source-link",
          href: sdk.navigation.href({ path: record.source_path }),
          "data-source-path": record.source_path,
        },
        mark,
        el("span", {}, record.source_path),
      );
      recordControls.set("source", source);
      parts.push(el("p", { class: "table-record-note" }, source));
    }
    for (const diagnostic of record.diagnostics ?? []) {
      parts.push(noticeBox("warning", diagnostic));
    }
    if (record.positional) {
      parts.push(
        el(
          "p",
          { class: "table-record-note" },
          record.label && position !== null
            ? `Row ${formatCount(position)}. This row is named by its position in the table.`
            : "This row is named by its position in the table.",
        ),
      );
    }
    if (record.generation_moved) {
      parts.push(
        noticeBox(
          "warning",
          "This table changed since this row was read, so the row at this position may be a different one.",
        ),
      );
    }
    const list = el("dl", { class: "table-record-fields" });
    for (const field of fields) {
      const cell = Object.hasOwn(record.cells, field.name) ? record.cells[field.name] : undefined;
      const view = presentCell(cell, field);
      const fieldTitle = field.title || field.name;
      const dt = el("dt", {}, fieldTitle, el("span", { class: "table-record-type" }, field.type));
      const dd = el("dd", {});
      const value = el("div", {
        class: `table-record-value table-cell-${view.kind}${view.literal ? " data-literal" : ""}${field.numeric ? " data-num-value" : ""}`,
      });
      if (view.kind === "ref" && view.ref) {
        const link = el(
          "a",
          {
            class: "table-ref",
            href: sdk.navigation.href(referenceTarget(view.ref)),
            "data-ref-table": view.ref.table,
            "data-ref-key": view.ref.key,
          },
          view.text,
        );
        recordControls.set(`field:${field.name}`, link);
        value.append(link);
      } else if (view.href) {
        const link = el(
          "a",
          {
            class: "table-url",
            href: view.href,
            target: "_blank",
            rel: "noopener noreferrer",
          },
          view.text,
        );
        recordControls.set(`field:${field.name}`, link);
        value.append(link);
      } else if (view.kind === "list" && view.refItems && view.refItems.length > 0) {
        view.refItems.forEach((entry, idx) => {
          if (idx > 0) {
            value.append(" ");
          }
          if (entry.ref) {
            const link = el(
              "a",
              {
                class: "table-ref",
                href: sdk.navigation.href(referenceTarget(entry.ref)),
                "data-ref-table": entry.ref.table,
                "data-ref-key": entry.ref.key,
              },
              entry.text,
            );
            recordControls.set(`field:${field.name}:${idx}`, link);
            value.append(link);
          } else if (entry.missing) {
            const chip = el("span", { class: "table-list-chip" }, entry.text);
            chip.append(
              el("span", { class: "table-stored-mark", "aria-label": "missing" }, "missing"),
            );
            if (entry.tip) {
              chip.dataset.tipText = entry.tip;
            }
            value.append(chip);
          } else {
            value.append(el("span", { class: "table-list-chip" }, entry.text));
          }
        });
      } else if (view.kind === "list" && view.items && view.items.length > 0) {
        const filterable = Boolean(field?.filterable);
        view.items.forEach((item, idx) => {
          if (idx > 0) {
            value.append(" ");
          }
          if (filterable) {
            const itemFilter = {
              field: field.name,
              op: /** @type {const} */ ("contains"),
              value: item,
            };
            value.append(
              el(
                "a",
                {
                  class: "table-list-chip table-value-filter",
                  href: href(withRecord(withFilter(state, itemFilter), null)),
                  "data-filter-field": field.name,
                  "data-filter-op": "contains",
                  "data-filter-value": item,
                },
                item,
              ),
            );
          } else {
            value.append(el("span", { class: "table-list-chip" }, item));
          }
        });
      } else if (view.filter) {
        const link = el(
          "a",
          {
            class: "table-value-filter",
            href: href(withRecord(withFilter(state, view.filter), null)),
            "data-filter-field": view.filter.field,
            "data-filter-op": view.filter.op,
            "data-filter-value": view.filter.value ?? "",
          },
          view.text,
        );
        recordControls.set(`field:${field.name}`, link);
        value.append(link);
      } else if (view.kind === "subtable" && view.subtable) {
        value.append(renderRecordSubtable(view.subtable, field));
      } else if (view.kind === "json" && ctx.renderJson && jsonValue(cell)) {
        value.classList.add("table-record-json");
        const mount = ctx.renderJson(value, jsonValue(cell)?.value, { field, record });
        if (mount) {
          recordMounts.push(mount);
        }
      } else {
        value.append(view.kind === "absent" ? `${ABSENT_TEXT}.` : view.text);
      }
      const canCopyField =
        view.kind !== "absent" &&
        view.kind !== "empty" &&
        view.kind !== "error" &&
        view.kind !== "unpreviewed";
      if (canCopyField) {
        const copyLabel = `Copy ${fieldTitle}`;
        const copyBtn = el("button", {
          type: "button",
          class: "icon-btn icon-btn-reveal table-record-copy-field",
          "aria-label": copyLabel,
          "data-tip-text": copyLabel,
          "data-mb-copy-label": copyLabel,
        });
        copyBtn.innerHTML = sdk.icons?.copy ?? "";
        copyBtn.addEventListener("click", (event) => {
          event.stopPropagation();
          const jv = jsonValue(cell);
          const payload =
            view.kind === "subtable"
              ? JSON.stringify(cellExportValue(cell, field), null, 2)
              : jv !== null
                ? JSON.stringify(jv.value, null, 2)
                : view.kind === "list" && view.items
                  ? view.items.join(", ")
                  : view.text;
          void copyText(payload, copyBtn);
        });
        recordControls.set(`copy:${field.name}`, copyBtn);
        dd.append(el("div", { class: "table-record-value-row" }, value, copyBtn));
      } else {
        dd.append(value);
      }
      const fieldDiags = record.field_diagnostics?.[field.name];
      if (Array.isArray(fieldDiags)) {
        for (const message of fieldDiags) {
          dd.append(el("p", { class: "table-record-diagnostic", role: "status" }, message));
        }
      }
      if (field.description) {
        dd.append(el("p", { class: "table-record-note" }, field.description));
      }
      if (view.cut !== null && view.kind === "text") {
        dd.append(
          el(
            "p",
            { class: "table-record-note" },
            `Showing the first ${formatCount(view.text.length)} of ${formatCount(view.cut)} characters.`,
          ),
        );
      }
      if (view.size !== null && view.kind === "text") {
        dd.append(
          el(
            "p",
            { class: "table-record-note" },
            `Showing the first ${formatCount(view.text.length)} characters of ${formatCount(view.size)} bytes.`,
          ),
        );
      }
      if (view.truncated && view.kind === "text") {
        dd.append(
          el(
            "p",
            { class: "table-record-note" },
            `Showing the first ${formatCount(view.text.length)} characters of a truncated value.`,
          ),
        );
      }
      if (view.kind === "blob" && (view.cut !== null || view.size !== null)) {
        const totalBytes = view.size ?? view.cut;
        const shownBytes = Math.floor(view.text.replace(/\s+/g, "").length / 2);
        if (totalBytes !== null) {
          dd.append(
            el(
              "p",
              { class: "table-record-note" },
              shownBytes > 0 && shownBytes < totalBytes
                ? `Showing the first ${formatCount(shownBytes)} of ${formatCount(totalBytes)} bytes.`
                : `${formatCount(totalBytes)} bytes.`,
            ),
          );
        }
      }
      if (view.missing) {
        dd.append(
          el("p", { class: "table-record-note" }, "No row of the referenced table has this value."),
        );
      }
      if (view.stored) {
        dd.append(
          el("p", { class: "table-record-note" }, `Stored as ${view.stored}, not ${field.type}.`),
        );
      }
      if (view.invalid) {
        dd.append(
          el(
            "p",
            { class: "table-record-note" },
            "Not valid UTF-8: unreadable bytes are shown as �.",
          ),
        );
      }
      list.append(dt, dd);
    }
    parts.push(list);
    if (typeof record.body_markdown === "string" && record.body_markdown.trim()) {
      const bodyHost = el("div", { class: "table-record-markdown" });
      if (typeof ctx.renderMarkdown === "function") {
        const mount = ctx.renderMarkdown(bodyHost, record.body_markdown, { record });
        if (mount) {
          recordMounts.push(mount);
        }
      } else if (typeof sdk.renderMarkdown === "function") {
        sdk.renderMarkdown(bodyHost, record.body_markdown);
      } else {
        bodyHost.append(el("div", { class: "table-record-markdown-plain" }, record.body_markdown));
      }
      parts.push(
        el(
          "section",
          { class: "table-record-body" },
          el("h3", { class: "table-record-subtitle" }, "Body"),
          bodyHost,
        ),
      );
    }
    if (record.referenced_by.length) {
      const section = el(
        "section",
        { class: "table-record-backrefs" },
        el("h3", { class: "table-record-subtitle" }, "Referenced by"),
      );
      for (const ref of record.referenced_by) {
        const count = `${ref.count_complete ? "" : "at least "}${formatCount(ref.count)}`;
        const target = referenceTarget({ table: ref.table, key: "" });
        const query = new URLSearchParams(
          stateQuery(
            withRef(
              EMPTY_STATE,
              `${tableOf()}:${record.key}`,
              JSON.stringify([ref.fields, ref.to]),
            ),
          ),
        );
        if (ctx.table !== undefined) {
          query.set("table", ref.table);
        }
        target.query = query.toString();
        const open = el(
          "a",
          {
            class: "table-open-ref",
            href: sdk.navigation.href(target),
            "data-path": target.path,
            "data-query": target.query,
          },
          "Open as table",
        );
        recordControls.set(JSON.stringify([ref.table, ref.fields, ref.to]), open);
        section.append(
          el(
            "p",
            { class: "table-record-backref" },
            `${ref.table_label || ref.table} (${ref.fields.join(", ")}): ${count} `,
            open,
          ),
        );
      }
      parts.push(section);
    }
    recordPane.replaceChildren(...parts);
    if (!again) {
      back.focus({ preventScroll: true });
      return;
    }
    recordPane.scrollTop = scrolled;
    if (focused !== undefined) {
      (recordControls.get(focused) ?? back).focus({ preventScroll: true });
    }
  }

  /** @param {RecordAnswer} record */
  function recordLabel(record) {
    const first = fields[0];
    const firstCell =
      first && Object.hasOwn(record.cells, first.name) ? record.cells[first.name] : undefined;
    const view = first ? presentCell(firstCell, first) : null;
    return view?.text ? view.text : "Record";
  }

  function backLink() {
    return parentLink("table-back", href(withRecord(state, null)), "Back to the table");
  }

  /** @param {string} purpose @param {string} destination @param {string} label */
  function parentLink(purpose, destination, label) {
    return el(
      "a",
      { class: `btn parent-nav-btn table-parent-link ${purpose}`, href: destination },
      el("span", { class: "parent-nav-arrow", "aria-hidden": "true" }, "←"),
      ` ${label}`,
    );
  }

  function showGrid() {
    recordSeq += 1;
    shownRecord = { key: "", cells: "", details: "", moved: false };
    releaseRecord();
    // The keyboard was in the record: it goes back to the row the record was opened from.
    const refocus = recordPane.contains(doc.activeElement);
    recordPane.removeAttribute("aria-busy");
    recordPane.hidden = true;
    recordPane.replaceChildren();
    toolbar.hidden = false;
    notes.hidden = false;
    scroller.hidden = false;
    restorePlace();
    if (refocus) {
      focusElement()?.focus({ preventScroll: true });
    }
    drainRefreshAgain();
  }

  // ── Hover cards ──────────────────────────────────────────────

  /** @type {ReturnType<typeof setTimeout> | 0} */
  let cardTimer = 0;
  /** @type {HTMLElement | null} */
  let cardAnchor = null;

  /** @param {HTMLElement | null} target */
  function showCardFor(target) {
    if (target?.classList?.contains("table-ref")) {
      scheduleCard(target);
    } else {
      hideCard();
    }
  }

  /** @param {HTMLElement} anchor */
  function scheduleCard(anchor) {
    if (cardAnchor === anchor) {
      return;
    }
    hideCard();
    cardAnchor = anchor;
    cardTimer = win.setTimeout(() => {
      cardTimer = 0;
      void showCard(anchor);
    }, CARD_DELAY_MS);
  }

  /** @param {HTMLElement} anchor */
  async function showCard(anchor) {
    const ref = { table: anchor.dataset.refTable ?? "", key: anchor.dataset.refKey ?? "" };
    let answer;
    try {
      answer = await getCard(ref);
    } catch {
      return;
    }
    if (cardAnchor !== anchor || disposed || !anchor.isConnected) {
      return;
    }
    sdk.tooltip?.show(cardHtml(answer), anchor);
  }

  /** @param {{table: string, key: string}} ref */
  async function getCard(ref) {
    const target = referenceTarget(ref);
    const generation = page?.generation ?? schemaGeneration ?? "";
    const cacheKey = `${generation}\n${target.path}\n${ref.table}\n${ref.key}`;
    let card = cards.get(cacheKey);
    if (card) {
      // Refresh LRU recency.
      cards.delete(cacheKey);
      cards.set(cacheKey, card);
    } else {
      const asked = sdk.fetchPluginData(
        "table",
        "card",
        {
          path: target.path,
          key: ref.key,
          ...(ctx.table === undefined ? {} : { table: ref.table }),
        },
        { signal: abort.signal },
      );
      asked.catch(() => {
        if (cards.get(cacheKey) === asked) {
          cards.delete(cacheKey);
        }
      });
      if (cards.size >= CARDS_MAX_ENTRIES) {
        const oldest = cards.keys().next().value;
        if (oldest !== undefined) {
          cards.delete(oldest);
        }
      }
      cards.set(cacheKey, asked);
      card = asked;
    }
    return /** @type {{label: unknown, cells: Record<string, unknown>}} */ (await card);
  }

  /** @param {{label: unknown, cells: Record<string, unknown>}} answer */
  function cardHtml(answer) {
    const esc = sdk.escapeHtml;
    const label = presentCell(answer.label, undefined).text;
    const lines = Object.entries(answer.cells).map(
      ([name, cell]) =>
        `<div class="table-card-field"><span class="table-card-name">${esc(name)}</span> ${esc(presentCell(cell, undefined).text)}</div>`,
    );
    return `<div class="table-card"><div class="table-card-label">${esc(label)}</div>${lines.join("")}</div>`;
  }

  function hideCard() {
    if (cardTimer) {
      win.clearTimeout(cardTimer);
      cardTimer = 0;
    }
    if (cardAnchor) {
      sdk.tooltip?.hide(cardAnchor);
      cardAnchor = null;
    }
  }

  /** @param {PointerEvent} event */
  function onPointerOver(event) {
    const ref = ancestor(/** @type {HTMLElement} */ (event.target), (node) =>
      node.classList?.contains("table-ref"),
    );
    if (ref) {
      scheduleCard(ref);
    }
  }

  /** @param {PointerEvent} event */
  function onPointerOut(event) {
    const ref = ancestor(/** @type {HTMLElement} */ (event.target), (node) =>
      node.classList?.contains("table-ref"),
    );
    const to = /** @type {Node | null} */ (event.relatedTarget);
    if (ref && !(to && ref.contains(to))) {
      hideCard();
    }
  }

  // ── Place: scroll and focus kept across Back ─────────────────

  /** @type {ReturnType<typeof setTimeout> | 0} */
  let placeTimer = 0;
  /**
   * A place read from the history entry, held until the reader acts (a key, a press, a
   * wheel, or a touch in the view). While it is held a scroll the reader did not make is
   * put back, and no place is written, so a scroll the browser clamped or reset does not
   * replace it: on a fresh load the shell takes the view's host out of the page and puts
   * it back after the first draw, which resets every scroll in it to the top (seen in
   * Chrome 152, 2026-11-20), and a box not yet as tall as the place clamps it.
   * @type {{query: string, top: number, row: number} | null}
   */
  let pendingPlace = null;
  let placeTries = 0;
  let placeFrame = 0;

  /** The reader acted: the place is theirs from here, and is written as it moves. */
  function releasePlace() {
    pendingPlace = null;
    if (placeFrame) {
      win.cancelAnimationFrame(placeFrame);
      placeFrame = 0;
    }
  }

  /** Write the place once a pause after the last move or scroll (PLACE_SAVE_MS). */
  function schedulePlace() {
    if (placeTimer) {
      win.clearTimeout(placeTimer);
    }
    placeTimer = win.setTimeout(() => {
      placeTimer = 0;
      rememberPlace();
    }, PLACE_SAVE_MS);
  }

  function cancelPlace() {
    if (placeTimer) {
      win.clearTimeout(placeTimer);
      placeTimer = 0;
    }
  }

  /** Write the place now, if it moved since it was written: before navigating, or hiding. */
  function flushPlace() {
    cancelPlace();
    rememberPlace();
  }

  function rememberPlace() {
    if (disposed || !recordPane.hidden || pendingPlace || !page) {
      return;
    }
    const place = {
      query: stateQuery(withRecord(state, null)),
      top: segmentStart * rowHeight + scroller.scrollTop,
      row: Math.max(0, focus.row),
    };
    const saved = /** @type {{query?: string, top?: number, row?: number} | undefined} */ (
      history.state?.[PLACE_KEY]
    );
    if (
      saved &&
      saved.query === place.query &&
      saved.top === place.top &&
      saved.row === place.row
    ) {
      return;
    }
    try {
      history.replaceState({ ...(history.state ?? {}), [PLACE_KEY]: place }, "");
    } catch {
      // A browser that refuses the write (WebKit past its rate) keeps the place unsaved.
    }
  }

  /**
   * The place the history entry holds for *question*, if it holds one.
   *
   * @param {TableState} question
   * @returns {{query: string, top: number, row: number} | null}
   */
  function savedPlace(question) {
    const place = /** @type {{query: string, top: number, row: number} | undefined} */ (
      history.state?.[PLACE_KEY]
    );
    return place && place.query === stateQuery(withRecord(question, null)) ? place : null;
  }

  /** Put the reader back where the history entry says they were. Returns whether it had a place. */
  function restorePlace() {
    const place = savedPlace(state);
    if (!place || logicalTotal() === 0) {
      return false;
    }
    focus = { row: Math.min(place.row, logicalTotal() - 1), col: -1 };
    pendingPlace = place;
    placeTries = 0;
    applyPlace();
    return true;
  }

  /**
   * Scroll to the held place. A box that cannot reach it yet (not laid out, or not as
   * tall) is tried again on the next frames, and when it is resized, for PLACE_TRIES
   * frames, and then let go.
   */
  function applyPlace() {
    placeFrame = 0;
    const place = pendingPlace;
    if (!place || disposed) {
      return;
    }
    const targetRow = Math.max(0, Math.floor(place.top / rowHeight));
    const rebased = rebaseSegmentToRow({
      row: Math.min(targetRow, Math.max(0, logicalTotal() - 1)),
      total: logicalTotal(),
      viewport: (scroller.clientHeight || rowHeight * 20) - measuredTheadHeight(),
      rowHeight,
      segmentStart,
      rebasePx: SEGMENT_REBASE_PX,
    });
    segmentStart = rebased.segmentStart;
    const physicalTop = Math.max(0, place.top - segmentStart * rowHeight);
    scroller.scrollTop = physicalTop;
    if (windowed) {
      drawWindow(true);
    }
    syncFocusable();
    if (Math.abs(scroller.scrollTop - physicalTop) < 1) {
      placeTries = 0;
      return;
    }
    if (placeTries >= PLACE_TRIES) {
      releasePlace();
      return;
    }
    placeTries += 1;
    placeFrame = win.requestAnimationFrame(applyPlace);
  }

  /** A scroll while a place is held that the reader did not make: back to the place. */
  function holdPlace() {
    if (!pendingPlace || placeFrame) {
      return;
    }
    const physicalTop = Math.max(0, pendingPlace.top - segmentStart * rowHeight);
    if (Math.abs(scroller.scrollTop - physicalTop) >= 1) {
      placeFrame = win.requestAnimationFrame(applyPlace);
    }
  }

  // ── Print ────────────────────────────────────────────────────

  function onBeforePrint() {
    if (windowed && page) {
      printing = true;
      drawAllRows();
      // The toolbar, with the count, is not printed: the page says which rows are, when
      // earlier rows were evicted, rows past them were not read, or past PRINT_MAX_ROWS.
      const printedCount = drawn.end - drawn.start;
      const firstRowNumber = drawn.start + 1;
      const lastRowNumber = drawn.end;
      if (baseIndex > 0 || page.next_after || printedCount < rows.length) {
        const total =
          page.count_complete && page.count !== null
            ? ` of ${formatCount(page.count)}`
            : page.count !== null
              ? ` of at least ${formatCount(Math.max(page.count, logicalTotal()))}`
              : "";
        const why =
          printedCount < rows.length
            ? `A printout holds at most ${formatCount(PRINT_MAX_ROWS)} rows; search or filter for the ones to print.`
            : baseIndex > 0 && page.next_after
              ? "Only the rows currently retained in memory are printed; search or filter for others."
              : baseIndex > 0
                ? "Earlier rows were released from memory, so they are not printed; search or filter for others."
                : "The rows after them were not read, so they are not printed.";
        printNote.textContent = `Rows ${formatCount(firstRowNumber)} to ${formatCount(lastRowNumber)}${total}. ${why}`;
      }
    }
  }

  function onAfterPrint() {
    if (printing) {
      printing = false;
      printNote.textContent = "";
      theadHeight = null;
      resetWindowState();
      drawWindow(true);
    }
  }

  function onPageHide() {
    flushPlace();
  }

  function onVisibilityChange() {
    if (doc.visibilityState === "hidden") {
      flushPlace();
    }
  }

  // ── Wiring ───────────────────────────────────────────────────

  /** @type {ResizeObserver | null} */
  let resize = null;
  if (typeof ResizeObserver === "function") {
    resize = new ResizeObserver(() => {
      if (suspended || !page || !rows.length) {
        return;
      }
      const width = scroller.clientWidth || 0;
      const height = scroller.clientHeight || 0;
      if (width !== lastObservedWidth) {
        lastObservedWidth = width;
        lastObservedHeight = height;
        refit(false);
        scheduleWindow();
        applyPlace();
      } else if (height !== lastObservedHeight) {
        lastObservedHeight = height;
        scheduleWindow();
        applyPlace();
      }
    });
    resize.observe(scroller);
  }
  /** @type {MutationObserver | null} */
  let fontObserver = null;
  if (typeof MutationObserver === "function" && doc.documentElement) {
    fontObserver = new MutationObserver(() => {
      const sheet = doc.getElementById?.("app-fontset-css");
      if (sheet) {
        sheet.addEventListener(
          "load",
          () => {
            scheduleInvalidateMetrics();
            void doc.fonts?.ready?.then(() => {
              scheduleInvalidateMetrics();
            });
          },
          { once: true },
        );
      } else {
        void doc.fonts?.ready?.then(() => {
          scheduleInvalidateMetrics();
        });
      }
      scheduleInvalidateMetrics();
    });
    fontObserver.observe(doc.documentElement, {
      attributes: true,
      attributeFilter: ["data-app-font"],
    });
  }
  void doc.fonts?.ready?.then(() => {
    scheduleInvalidateMetrics();
  });
  root.addEventListener("click", onClick);
  root.addEventListener("keydown", onKeyDown);
  root.addEventListener("copy", onCopy);
  root.addEventListener("pointerdown", onPointerDown);
  root.addEventListener("pointerover", onPointerOver);
  root.addEventListener("pointerout", onPointerOut);
  root.addEventListener("focusin", (event) => {
    const target = /** @type {HTMLElement} */ (event.target);
    if (!scroller.contains(target)) {
      pendingFocusRestore = false;
    }
    const actionCol = fit.visible.length + (positional() ? 1 : 0);
    if (ctx.rowAction && target.parentElement?.classList.contains("table-action-cell")) {
      const row = Number(target.parentElement.parentElement?.dataset.index);
      if (Number.isInteger(row) && (focus.row !== row || focus.col !== actionCol)) {
        focusElement()?.setAttribute("tabindex", "-1");
        focus = { row, col: actionCol };
        syncFocusable();
      }
    }
    // A row the pointer or keyboard focused becomes the grid's roving focus target.
    if (target.localName === "tr" && target.dataset.index !== undefined) {
      const row = Number(target.dataset.index);
      if (Number.isInteger(row) && (focus.row !== row || focus.col !== -1)) {
        focus = { row, col: -1 };
        syncFocusable();
      }
    }
    // A header control the pointer focused is where the keyboard's roving focus stands.
    const head = headControls().indexOf(target);
    if (head >= 0 && (focus.row >= 0 || focus.col !== head)) {
      focus = { row: -1, col: head };
      syncFocusable();
    }
    showCardFor(target);
  });
  scroller.addEventListener("scroll", onScroll, { passive: true });
  scroller.addEventListener("wheel", releasePlace, { passive: true });
  scroller.addEventListener("touchstart", releasePlace, { passive: true });
  search.addEventListener("input", onSearchInput);
  search.addEventListener("keydown", onSearchKey);
  win.addEventListener("popstate", reconcileAddress);
  win.addEventListener("metabrowser:navigation-fragment", reconcileAddress);
  win.addEventListener("beforeprint", onBeforePrint);
  win.addEventListener("afterprint", onAfterPrint);
  livePill.addEventListener("click", togglePaused);
  recordPill.addEventListener("click", togglePaused);
  doc.addEventListener?.("visibilitychange", onVisibility);
  win.addEventListener("pagehide", onPageHide);
  win.addEventListener("visibilitychange", onVisibilityChange);
  scroller.setAttribute("tabindex", "-1");
  search.value = state.q;
  drawChips();

  const schemaReady = loadSchema();
  const ready = (async () => {
    try {
      await schemaReady;
    } catch (error) {
      if (!disposed && !isAbort(error)) {
        failed(error);
      }
      return;
    }
    drawChips();
    if (state.record) {
      void showRecord(state.record);
    }
    await loadRows();
  })();

  return {
    ready,
    state: () => state,
    suspend() {
      if (disposed || suspended) {
        return;
      }
      suspended = true;
      // Save scroll and container width in closure state; never call flushPlace() here
      // because navigation has already pushed the incoming URL onto history.state.
      // The same record can next arrive by a link from another file. Only
      // use history.back() while we still own the original push.
      pushedRecord = null;
      suspendedScrollTop = scroller.scrollTop;
      lastSuspendedWidth = scroller.clientWidth || 0;
      cancelPlace();
      if (placeFrame) {
        win.cancelAnimationFrame(placeFrame);
        placeFrame = 0;
      }
      if (searchTimer) {
        win.clearTimeout(searchTimer);
        searchTimer = 0;
      }
      if (liveTimer) {
        win.clearTimeout(liveTimer);
        liveTimer = 0;
        hiddenHeld = true;
      }
      cancelAutoScan();
      cancelMetricsFrame();
      if (flashTimer) {
        win.clearTimeout(flashTimer);
        flashTimer = 0;
        flashing = new Set();
      }
      hideCard();
      sdk.tooltip?.hide(root);
      closeMenu(false);
      for (const mount of recordMounts) {
        mount.suspend?.();
      }
      if (frame) {
        win.cancelAnimationFrame(frame);
        frame = 0;
      }
      resize?.disconnect();
      scroller.removeEventListener("scroll", onScroll);
      win.removeEventListener("popstate", reconcileAddress);
      win.removeEventListener("metabrowser:navigation-fragment", reconcileAddress);
      win.removeEventListener("beforeprint", onBeforePrint);
      win.removeEventListener("afterprint", onAfterPrint);
      doc.removeEventListener?.("visibilitychange", onVisibility);
      win.removeEventListener("pagehide", onPageHide);
      win.removeEventListener("visibilitychange", onVisibilityChange);
    },
    resume() {
      if (disposed || !suspended) {
        return;
      }
      suspended = false;
      activeReturn = readReturnState(history.state);
      syncToolbarNav();
      const changed = reconcileAddress();
      search.value = state.q;
      const scrollMoved = !changed && Math.abs(scroller.scrollTop - suspendedScrollTop) >= 1;
      if (scrollMoved) {
        scroller.scrollTop = suspendedScrollTop;
      }
      const currentWidth = scroller.clientWidth || 0;
      const widthChanged = lastSuspendedWidth >= 0 && currentWidth !== lastSuspendedWidth;
      const metricsDirty = layoutDirtyWhileSuspended;
      const needsLayout = metricsDirty || widthChanged;
      layoutDirtyWhileSuspended = false;
      lastObservedWidth = currentWidth;
      lastObservedHeight = scroller.clientHeight || 0;
      resize?.observe(scroller);
      scroller.addEventListener("scroll", onScroll, { passive: true });
      win.addEventListener("popstate", reconcileAddress);
      win.addEventListener("metabrowser:navigation-fragment", reconcileAddress);
      win.addEventListener("beforeprint", onBeforePrint);
      win.addEventListener("afterprint", onAfterPrint);
      doc.addEventListener?.("visibilitychange", onVisibility);
      win.addEventListener("pagehide", onPageHide);
      win.addEventListener("visibilitychange", onVisibilityChange);
      if (page && rows.length) {
        if (needsLayout) {
          theadHeight = null;
          if (metricsDirty) {
            chPx = null;
            rowHeightMeasured = false;
          }
          measureCh();
          refit(metricsDirty);
          measureRowHeight();
        }
        if (needsLayout || scrollMoved) {
          scheduleWindow();
        }
      }
      if (!pageHidden()) {
        onVisibility();
      }
      for (const mount of recordMounts) {
        mount.resume?.();
      }
    },
    /**
     * Ask the current question again and draw its new answer in place: the focused row,
     * the row at the top of the view, and the selection stay, by key, when the answer
     * still holds them. A published collection generation invalidates its schema,
     * cards and open record as well as its rows. When `live: true`, Pause gates the
     * update and applies it on Resume through the same live refresh loop.
     * @param {{generation?: string, live?: boolean}} [options]
     */
    async refresh(options = {}) {
      if (disposed) {
        return;
      }
      if (options.live) {
        if (ctx.live === "external") {
          showExternalLivePills();
        }
        if (
          options.generation !== undefined &&
          page &&
          options.generation === page.generation &&
          options.generation === schemaGeneration
        ) {
          return true;
        }
        if (options.generation !== undefined) {
          pendingExternalGeneration = options.generation;
        }
        if (paused) {
          liveDirty = true;
          heldBack += 1;
          drawPill();
          return false;
        }
        if (pageHidden()) {
          hiddenHeld = true;
          return false;
        }
        if (!page) {
          if (userLoading !== null) {
            refreshAgain = true;
            return false;
          }
          await ready;
          if (disposed) {
            return false;
          }
          if (paused) {
            liveDirty = true;
            heldBack += 1;
            drawPill();
            return false;
          }
          if (pageHidden()) {
            hiddenHeld = true;
            return false;
          }
          if (!page) {
            // Cold-load recovery: initial load failed (e.g. 422 while collection index
            // was building) leaving `page === null`. Restore the table chrome and reload
            // schema + rows when a later generation arrives.
            try {
              pendingExternalGeneration = null;
              toolbar.hidden = false;
              notes.replaceChildren();
              await loadSchema();
              if (disposed) {
                return false;
              }
              if (paused) {
                liveDirty = true;
                heldBack += 1;
                drawPill();
                return false;
              }
              if (pageHidden()) {
                hiddenHeld = true;
                return false;
              }
              drawChips();
              if (state.record) {
                void showRecord(state.record);
              }
              await loadRows();
              return Boolean(page);
            } catch (error) {
              if (!disposed && !isAbort(error)) {
                failed(error);
              }
              return false;
            }
          }
        }
        return await liveRefresh();
      }
      if (options.generation !== undefined) {
        pendingExternalGeneration = null;
        await schemaReady;
        if (disposed) {
          return;
        }
        if (options.generation !== schemaGeneration) {
          hideCard();
          cards.clear();
          await loadSchema();
          if (disposed) {
            return;
          }
          drawChips();
          if (state.record && !recordPane.hidden) {
            await showRecord(state.record, true, true);
          }
        }
      }
      if (!disposed) {
        await loadRows({ keep: true });
      }
    },
    dispose() {
      if (disposed) {
        return;
      }
      disposed = true;
      pendingFocusRestore = false;
      suspended = false;
      liveEpoch += 1;
      liveLoading = null;
      liveRecordLoading?.abort();
      liveRecordLoading = null;
      userLoading = null;
      cancelAutoScan();
      cancelMetricsFrame();
      abort.abort();
      loading?.abort();
      resize?.disconnect();
      fontObserver?.disconnect();
      if (frame) {
        win.cancelAnimationFrame(frame);
      }
      win.clearTimeout(searchTimer);
      win.clearTimeout(placeTimer);
      win.clearTimeout(liveTimer);
      win.clearTimeout(flashTimer);
      unwatch?.();
      unwatch = null;
      releasePlace();
      hideCard();
      sdk.tooltip?.hide(root);
      closeMenu(false);
      dismissal?.dispose();
      scroller.removeEventListener("scroll", onScroll);
      win.removeEventListener("popstate", reconcileAddress);
      win.removeEventListener("metabrowser:navigation-fragment", reconcileAddress);
      win.removeEventListener("beforeprint", onBeforePrint);
      win.removeEventListener("afterprint", onAfterPrint);
      doc.removeEventListener?.("visibilitychange", onVisibility);
      win.removeEventListener("pagehide", onPageHide);
      win.removeEventListener("visibilitychange", onVisibilityChange);
      releaseRecord();
      theadHeight = null;
      resetWindowState();
    },
  };

  // ── Helpers ──────────────────────────────────────────────────

  /**
   * @param {string} tag
   * @param {Record<string, string>} attrs
   * @param {...(Node | string)} children
   * @returns {HTMLElement}
   */
  function el(tag, attrs, ...children) {
    const node = doc.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) {
      if (name === "hidden") {
        node.hidden = true;
      } else if (value !== "") {
        node.setAttribute(name, value);
      }
    }
    node.append(...children);
    return node;
  }

  /**
   * The nearest of *node* and its ancestors, inside the view, for which *test* holds.
   *
   * @param {HTMLElement | null} node
   * @param {(node: HTMLElement) => boolean} test
   * @returns {HTMLElement | null}
   */
  function ancestor(node, test) {
    for (let at = node; at && at !== root; at = /** @type {HTMLElement | null} */ (at.parentNode)) {
      if (test(at)) {
        return at;
      }
    }
    return null;
  }

  /** @param {HTMLElement} node @param {HTMLElement} within */
  function isWithin(node, within) {
    return within.contains(node);
  }

  function hasTextSelection() {
    const selected = win.getSelection?.();
    return Boolean(selected && !selected.isCollapsed && String(selected).length > 0);
  }
}

/**
 * The address of *table* in the source whose table at *address* is *current*: the same
 * address for the same table, and otherwise its sibling in the source, `<source>/<table>`.
 *
 * @param {string} address
 * @param {string} current
 * @param {string} table
 */
export function referenceAddress(address, current, table) {
  if (table === current) {
    return address;
  }
  const source =
    current && address.endsWith(`/${current}`) ? address.slice(0, -(current.length + 1)) : address;
  return table ? `${source}/${table}` : source;
}

/**
 * Read a validated ephemeral return target from browser history.state.
 *
 * @param {unknown} raw
 * @returns {TableReturnState | null}
 */
function readReturnState(raw) {
  if (!raw || typeof raw !== "object") {
    return null;
  }
  const entry = /** @type {Record<string, unknown>} */ (raw)[RETURN_KEY];
  if (!entry || typeof entry !== "object") {
    return null;
  }
  const candidate = /** @type {Record<string, unknown>} */ (entry);
  if (
    typeof candidate.label !== "string" ||
    !candidate.label.trim() ||
    typeof candidate.path !== "string" ||
    typeof candidate.query !== "string"
  ) {
    return null;
  }
  return Object.freeze({
    label: candidate.label.trim(),
    path: candidate.path,
    query: candidate.query,
  });
}

/** @param {string} value */
function normalPath(value) {
  return value.replace(/\/$/, "");
}

/** @param {MouseEvent} event */
function plainClick(event) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** @param {unknown} error */
function isAbort(error) {
  return /** @type {{name?: string}} */ (error)?.name === "AbortError";
}

/**
 * A refusal's code, from the route's `table_error` body, or "".
 *
 * @param {unknown} error
 */
function errorCode(error) {
  const payload = /** @type {{payload?: {code?: unknown}}} */ (error)?.payload;
  return typeof payload?.code === "string" ? payload.code : "";
}

/**
 * A refusal's own words, from the route's `table_error` body, or the error's message.
 *
 * @param {unknown} error
 */
function errorText(error) {
  const payload = /** @type {{payload?: {error?: unknown}}} */ (error)?.payload;
  const text = typeof payload?.error === "string" ? payload.error : "";
  if (text) {
    return `${text.charAt(0).toUpperCase()}${text.slice(1)}${/[.!?]$/.test(text) ? "" : "."}`;
  }
  return "Try again.";
}
