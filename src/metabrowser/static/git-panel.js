// The Git nav panel: commit graph, ref badges, paging, hover cards, and
// the commit-detail view.
//
// Layering, and why it is split this way:
//
//   git-graph.js           pure lane assignment and SVG, ported from VS Code
//   git-history-window.js bounded decoded pages and logical row coordinates
//   git-panel.js           network, DOM ownership, selection, and lifecycle
//
// The row layout mirrors VS Code's `.history-item`: a fixed-width graph
// gutter, then ref badges, subject, author, and relative date. The
// gutter is one width for the whole panel — taken as the max over the
// rows loaded so far — so subjects line up in a column instead of
// stepping in and out as lanes open and close.
//
// Lane state at the end of one page is saved as the next page's checkpoint.
// Only the current virtual window expands those commits into graph-row models.

(() => {
  const settings = (typeof window !== "undefined" && window.METABROWSER_SETTINGS) || {};
  const LOG_LIMIT = settings.GIT_LOG_LIMIT || 250;
  const WINDOW_MAX_ROWS = settings.GIT_HISTORY_WINDOW_MAX_ROWS || 256;
  const WINDOW_OVERSCAN_ROWS = settings.GIT_HISTORY_WINDOW_OVERSCAN_ROWS || 64;
  const PAGE_CACHE_PAGES = settings.GIT_HISTORY_PAGE_CACHE_PAGES || 8;
  const SEGMENT_REBASE_PX = settings.GIT_HISTORY_SEGMENT_REBASE_PX || 8_000_000;
  const HOVER_DEBOUNCE_MS = settings.GIT_HOVER_DEBOUNCE_MS ?? 60;
  // Matches `GIT_REPO_INFO_TTL_S` (5 s) in `settings.py`: suppresses redundant `/api/git/repo`
  // round trips on rapid Commits tab revisits while still catching checkouts within 5 s.
  // Explicit manual Refresh always bypasses this cooldown.
  const REPO_HEAD_CHECK_COOLDOWN_MS = 5000;
  // Top visible commits warmed on idle: covers HEAD plus the initial rows exercised by
  // `click-audit.mjs` while staying well within `COMPARISON_CACHE_BYTES` and `DETAIL_CACHE_SIZE`.
  const IDLE_WARMUP_COMMIT_COUNT = 5;
  // Backoff before background idle warmup retries a revision whose fetch failed (transient
  // errors retry after 30 s or on any refresh instead of latching permanently or hot-looping).
  const WARMUP_RETRY_COOLDOWN_MS = 30_000;
  const DETAIL_CACHE_SIZE = settings.GIT_DETAIL_CACHE_SIZE || 200;
  // Kept commit comparisons, bounded by the length of their JSON. See settings.py for the
  // measurement the default is set from.
  const COMPARISON_CACHE_BYTES = settings.GIT_COMPARISON_CACHE_BYTES || 16 * 1024 * 1024;
  // A comparison larger than this is shown and not kept: one must not push out every other.
  const COMPARISON_ENTRY_BYTES = Math.floor(COMPARISON_CACHE_BYTES / 4);
  // A full SHA-1 or SHA-256 commit ID: the one revision that names the same commit later.
  const FULL_COMMIT_ID = /^[0-9a-f]{40}(?:[0-9a-f]{24})?$/;

  // Distance from the bottom at which the next page is requested. One
  // row height would fetch too late to feel seamless; three viewport
  // rows is enough that the page usually lands before the user reaches
  // the end.
  const PAGE_AHEAD_PX = 240;
  // Consecutive `history_stale` answers automatically retried in place before
  // surfacing a retryable page failure, so a repo mutating faster than a walk
  // can complete never loops unboundedly ("Automatic Live Updates" in
  // docs/design-system.md).
  const MAX_STALE_AUTO_REFRESHES = 2;

  /**
   * The panel's whole mutable state. Kept in one object so a reload can
   * reset it with a single assignment and no field can be missed.
   *
   * @typedef {object} PanelState
   * @property {MetabrowserGitHistoryPageCache} pageCache Bounded decoded wire pages.
   * @property {MetabrowserGitHistoryVirtualWindow} virtualWindow Logical row coordinates.
   * @property {number} rowCount Number of sequential rows loaded in this session.
   * @property {number} nextPageNumber Page expected from the next append.
   * @property {string | null} cursor Next-page cursor, null at the end.
   * @property {boolean} loading A page request is in flight.
   * @property {number | null} loadingPage Logical page currently requested.
   * @property {boolean} failed The last page request failed.
   * @property {number | null} failedPage Logical page whose request failed.
   * @property {string | null} retryCursor Cursor retained for an in-place retry.
   * @property {boolean} retryInitial Whether the failed request starts a session.
   * @property {boolean} retryStaleRefresh Whether Retry should start a fresh in-place walk.
   * @property {boolean} endReached Git reported the real end of this session.
   * @property {string | null} headRevision
   * @property {string | null} headRef
   * @property {string | null} selectedId
   * @property {number | null} focusedOrdinal Logical roving-focus target.
   * @property {number | null} pendingSelectionOrdinal Keyboard target awaiting its page.
   * @property {boolean} focusSuspended The scroller temporarily owns DOM focus.
   * @property {MetabrowserGitHistoryWindowRange | null} mountedRange
   * @property {string} scopeFingerprint
   * @property {Map<number, string>} cursorByPage Replay cursor for every visited page.
   * @property {Map<number, number>} pageRowCountByPage Row count for every visited page.
   * @property {Map<number, number>} pageCompactHeightByPage Compact pixel height for every visited page.
   * @property {WeakMap<MetabrowserGitHistoryPage, Uint8Array>} pageCompactHeights Per-row compact heights for cached pages.
   * @property {Set<string>} loadedRefNames Distinct ref names observed on loaded history pages.
   * @property {{commitCount: number, firstCommitAt: number | null} | null} summary
   */

  // Transient view state for the Commits tab's "Show merges" checkbox (mb-aw7x).
  // Defaults off on every fresh page load (matching Files' filter-state.js convention):
  // merge commits omit their repetitive commit message and compact via a spring height model;
  // checking "Show merges" restores full 22 px merge rows with subjects, author icons, and ages.
  let showMerges = false;
  // Which edge of each Commits row holds the commit graph ("left" by default, swappable to
  // "right" via `METABROWSER_SETTINGS.GIT_GRAPH_SIDE` or `setGraphSide` for a future preference).
  /** @type {"left" | "right"} */
  const DEFAULT_GRAPH_SIDE = settings.GIT_GRAPH_SIDE === "right" ? "right" : "left";
  /** @type {"left" | "right"} */
  let graphSide = DEFAULT_GRAPH_SIDE;
  /** @type {WeakSet<HTMLInputElement>} */
  const wiredShowMergesInputs = new WeakSet();

  /**
   * Count contiguous compact-merge commits at the start of *commits*.
   * @param {MetabrowserGitCommit[]} commits
   * @returns {number}
   */
  function countLeadingCompactMerges(commits) {
    const graph = graphModule();
    let count = 0;
    while (count < commits.length && graph.isCompactMergeCommit(commits[count], false)) {
      count += 1;
    }
    return count;
  }

  /**
   * Count contiguous compact-merge commits at the end of *commits*.
   * @param {MetabrowserGitCommit[]} commits
   * @returns {number}
   */
  function countTrailingCompactMerges(commits) {
    const graph = graphModule();
    let count = 0;
    while (
      count < commits.length &&
      graph.isCompactMergeCommit(commits[commits.length - 1 - count], false)
    ) {
      count += 1;
    }
    return count;
  }

  /**
   * Compute and store compact row heights for cached *pageNumber* in *targetState*,
   * threading adjacent compact-merge run lengths across page boundaries.
   *
   * @param {PanelState} targetState
   * @param {number} pageNumber
   */
  function computePageCompactHeights(targetState, pageNumber) {
    const page = targetState.pageCache.peek(pageNumber);
    if (!page) {
      return;
    }
    const prevPage = pageNumber > 0 ? targetState.pageCache.peek(pageNumber - 1) : null;
    const nextPage = targetState.pageCache.peek(pageNumber + 1);
    const heights = graphModule().computeRowHeights(page.commits, {
      showMerges: false,
      leadingCompactRun: prevPage ? countTrailingCompactMerges(prevPage.commits) : 0,
      trailingCompactRun: nextPage ? countLeadingCompactMerges(nextPage.commits) : 0,
    });
    targetState.pageCompactHeights.set(page, heights);
    let sum = 0;
    for (let i = 0; i < heights.length; i += 1) {
      sum += heights[i];
    }
    targetState.pageRowCountByPage.set(pageNumber, page.commits.length);
    targetState.pageCompactHeightByPage.set(pageNumber, sum);
  }

  /**
   * Recompute compact heights for *pageNumber* and its immediate cached neighbors so
   * multi-merge runs crossing a page boundary take one uniform pitch.
   *
   * @param {PanelState} targetState
   * @param {number} pageNumber
   */
  function updatePageCompactHeights(targetState, pageNumber) {
    computePageCompactHeights(targetState, pageNumber);
    if (pageNumber > 0 && targetState.pageCache.peek(pageNumber - 1)) {
      computePageCompactHeights(targetState, pageNumber - 1);
    }
    if (targetState.pageCache.peek(pageNumber + 1)) {
      computePageCompactHeights(targetState, pageNumber + 1);
    }
  }

  /**
   * Look up the cached page containing *ordinal*, O(1) in the normal `LOG_LIMIT`-sized page
   * layout and falling back across the bounded `pageCache` (at most `PAGE_CACHE_PAGES` entries)
   * when a synthetic page holds more than `LOG_LIMIT` rows.
   *
   * @param {PanelState} targetState
   * @param {number} ordinal
   * @returns {MetabrowserGitHistoryPage | null}
   */
  function cachedPageForOrdinal(targetState, ordinal) {
    if (ordinal < 0) {
      return null;
    }
    const direct = targetState.pageCache.peek(Math.floor(ordinal / LOG_LIMIT));
    if (
      direct &&
      ordinal >= direct.startOrdinal &&
      ordinal < direct.startOrdinal + direct.commits.length
    ) {
      return direct;
    }
    for (const pageNumber of targetState.pageCache.keys()) {
      const candidate = targetState.pageCache.peek(pageNumber);
      if (
        candidate &&
        ordinal >= candidate.startOrdinal &&
        ordinal < candidate.startOrdinal + candidate.commits.length
      ) {
        return candidate;
      }
    }
    return null;
  }

  /**
   * Ensure compact per-row heights are computed for *page* and return them.
   *
   * @param {PanelState} targetState
   * @param {MetabrowserGitHistoryPage} page
   * @returns {Uint8Array}
   */
  function ensurePageCompactHeights(targetState, page) {
    let heights = targetState.pageCompactHeights.get(page);
    if (!heights) {
      computePageCompactHeights(targetState, page.page);
      heights = targetState.pageCompactHeights.get(page);
    }
    if (!heights) {
      heights = graphModule().computeRowHeights(page.commits, { showMerges: false });
      targetState.pageCompactHeights.set(page, heights);
    }
    return heights;
  }

  /**
   * Prefix pixel height for the first *k* rows of an evicted page whose recorded compact
   * total is *savedHeight* across *rowCount* rows. Using prefix differences makes slice
   * heights and per-row heights strictly additive with zero rounding drift.
   *
   * @param {number} savedHeight
   * @param {number} rowCount
   * @param {number} k
   * @returns {number}
   */
  function evictedPagePrefixPx(savedHeight, rowCount, k) {
    if (k <= 0 || rowCount <= 0) {
      return 0;
    }
    if (k >= rowCount) {
      return savedHeight;
    }
    return Math.round((savedHeight * k) / rowCount);
  }

  /**
   * Exact pixel height for *ordinal* in *targetState* under the active `showMerges` mode.
   *
   * @param {PanelState} targetState
   * @param {number} ordinal
   * @returns {number}
   */
  function rowHeightForOrdinal(targetState, ordinal) {
    const full = graphModule().SWIMLANE_HEIGHT;
    if (showMerges) {
      return full;
    }
    const page = cachedPageForOrdinal(targetState, ordinal);
    if (page) {
      const heights = ensurePageCompactHeights(targetState, page);
      const local = ordinal - page.startOrdinal;
      return local >= 0 && local < heights.length ? heights[local] : full;
    }
    const pageNumber = Math.floor(ordinal / LOG_LIMIT);
    const savedPageHeight = targetState.pageCompactHeightByPage.get(pageNumber);
    const knownCount = targetState.pageRowCountByPage.get(pageNumber);
    if (savedPageHeight !== undefined && knownCount && knownCount > 0) {
      const local = ordinal - pageNumber * LOG_LIMIT;
      if (local >= 0 && local < knownCount) {
        return (
          evictedPagePrefixPx(savedPageHeight, knownCount, local + 1) -
          evictedPagePrefixPx(savedPageHeight, knownCount, local)
        );
      }
    }
    return full;
  }

  /**
   * Pixel height of `[from, to)` in *targetState*, visiting every ordinal once via a
   * strictly advancing cursor (O(pages) using cached page totals).
   *
   * @param {PanelState} targetState
   * @param {number} from
   * @param {number} to
   * @returns {number}
   */
  function rangeHeightForState(targetState, from, to) {
    if (to <= from) {
      return 0;
    }
    const full = graphModule().SWIMLANE_HEIGHT;
    if (showMerges) {
      return (to - from) * full;
    }
    let total = 0;
    let cursor = from;
    while (cursor < to) {
      const page = cachedPageForOrdinal(targetState, cursor);
      if (page) {
        const pageEnd = page.startOrdinal + page.commits.length;
        const hi = Math.min(to, pageEnd);
        if (
          cursor === page.startOrdinal &&
          hi === pageEnd &&
          targetState.pageCompactHeightByPage.has(page.page)
        ) {
          total += targetState.pageCompactHeightByPage.get(page.page) ?? (hi - cursor) * full;
        } else {
          const heights = ensurePageCompactHeights(targetState, page);
          for (let ord = cursor; ord < hi; ord += 1) {
            const local = ord - page.startOrdinal;
            total += local >= 0 && local < heights.length ? heights[local] : full;
          }
        }
        cursor = hi;
        continue;
      }
      const pageNumber = Math.floor(cursor / LOG_LIMIT);
      const pageStart = pageNumber * LOG_LIMIT;
      const knownCount = targetState.pageRowCountByPage.get(pageNumber) ?? LOG_LIMIT;
      const slotEnd = Math.max(cursor + 1, pageStart + Math.min(knownCount, LOG_LIMIT));
      const hi = Math.min(to, slotEnd);
      const savedPageHeight = targetState.pageCompactHeightByPage.get(pageNumber);
      if (savedPageHeight !== undefined && knownCount > 0) {
        total +=
          evictedPagePrefixPx(savedPageHeight, knownCount, hi - pageStart) -
          evictedPagePrefixPx(savedPageHeight, knownCount, cursor - pageStart);
      } else {
        total += (hi - cursor) * full;
      }
      cursor = hi;
    }
    return total;
  }

  /**
   * Resolve *pixelOffset* inside `[baseStart, baseEnd)` to its ordinal and intra-row offset.
   *
   * @param {PanelState} targetState
   * @param {number} baseStart
   * @param {number} pixelOffset
   * @param {number} baseEnd
   * @returns {{ordinal: number, offsetPx: number}}
   */
  function findOrdinalAtOffsetForState(targetState, baseStart, pixelOffset, baseEnd) {
    const clamped = Math.max(0, pixelOffset);
    if (baseEnd <= baseStart) {
      return { ordinal: baseStart, offsetPx: 0 };
    }
    const full = graphModule().SWIMLANE_HEIGHT;
    if (showMerges) {
      const step = Math.floor(clamped / full);
      const ordinal = Math.min(baseEnd, baseStart + step);
      return {
        ordinal,
        offsetPx: ordinal < baseEnd ? clamped - (ordinal - baseStart) * full : 0,
      };
    }
    let acc = 0;
    let cursor = baseStart;
    while (cursor < baseEnd) {
      const page = cachedPageForOrdinal(targetState, cursor);
      const hi = page
        ? Math.min(baseEnd, page.startOrdinal + page.commits.length)
        : Math.min(
            baseEnd,
            Math.max(
              cursor + 1,
              Math.floor(cursor / LOG_LIMIT) * LOG_LIMIT +
                Math.min(
                  targetState.pageRowCountByPage.get(Math.floor(cursor / LOG_LIMIT)) ?? LOG_LIMIT,
                  LOG_LIMIT,
                ),
            ),
          );
      const sliceHeight = rangeHeightForState(targetState, cursor, hi);
      if (acc + sliceHeight <= clamped) {
        acc += sliceHeight;
        cursor = hi;
        continue;
      }
      for (let ord = cursor; ord < hi; ord += 1) {
        const h = rowHeightForOrdinal(targetState, ord);
        if (clamped < acc + h) {
          return { ordinal: ord, offsetPx: clamped - acc };
        }
        acc += h;
      }
      cursor = hi;
    }
    return { ordinal: baseEnd, offsetPx: 0 };
  }

  /** @returns {PanelState} */
  function emptyState() {
    const historyWindow = historyWindowModule();
    /** @type {PanelState} */
    const created = {
      pageCache: historyWindow.createPageCache({ maxPages: PAGE_CACHE_PAGES }),
      virtualWindow: /** @type {MetabrowserGitHistoryVirtualWindow} */ (
        /** @type {unknown} */ (null)
      ),
      rowCount: 0,
      nextPageNumber: 0,
      cursor: null,
      loading: false,
      loadingPage: null,
      failed: false,
      failedPage: null,
      retryCursor: null,
      retryInitial: false,
      retryStaleRefresh: false,
      endReached: false,
      headRevision: null,
      headRef: null,
      selectedId: null,
      focusedOrdinal: null,
      pendingSelectionOrdinal: null,
      focusSuspended: false,
      mountedRange: null,
      scopeFingerprint: "",
      // One retained cursor string (~175 characters) per visited page:
      // the key that lets the server seek any visited spool frame in a
      // single request. Growth is one entry per LOG_LIMIT rows walked —
      // about 1 MiB at the validated 1,454,667-row corpus — not per row.
      cursorByPage: new Map(),
      pageRowCountByPage: new Map(),
      pageCompactHeightByPage: new Map(),
      pageCompactHeights: new WeakMap(),
      loadedRefNames: new Set(),
      // The header tally, loaded off the render path like the file
      // tree's summary row; null renders the pending shimmer.
      summary: null,
    };
    created.virtualWindow = historyWindow.createVirtualWindow({
      rowHeight: graphModule().SWIMLANE_HEIGHT,
      maxRows: WINDOW_MAX_ROWS,
      overscanRows: WINDOW_OVERSCAN_ROWS,
      rebasePx: SEGMENT_REBASE_PX,
      getRowHeight: (ordinal) => rowHeightForOrdinal(created, ordinal),
      getRangeHeight: (from, to) => rangeHeightForState(created, from, to),
      findOrdinalAtOffset: (baseStart, px, baseEnd) =>
        findOrdinalAtOffsetForState(created, baseStart, px, baseEnd),
    });
    return created;
  }

  /** @type {PanelState} */
  let state = emptyState();
  /** @type {MetabrowserDiffViewHandle | null} The mounted commit diff. */
  let commitDiffHandle = null;
  /** @type {WeakMap<HTMLElement, string>} Last counterpart route mounted per `.git-commit-stage`. */
  const counterpartPageByStage = new WeakMap();
  /** @type {Map<string, string>} */
  let refColors = new Map();
  /** @type {string[]} Known ref names from `/api/git/refs` for corpus-aware nav chip compaction. */
  let repoRefNames = [];
  /** @type {{repoRefs: string[], signature: string, labels: Map<string, string>} | null} */
  let compactNavRefCache = null;
  /** @type {Map<string, MetabrowserGitCommitDetail>} */
  const detailCache = new Map();
  /** @type {Map<string, Promise<MetabrowserGitCommitDetail | null>>} */
  const detailInFlight = new Map();
  /**
   * Answered comparisons, least recently used first, by the request that asked for them.
   * Only a comparison named by full commit IDs is kept, while a ref name or HEAD names
   * whatever it points at now. A revisit then mounts the diff with no request, where the
   * comparison route took 88 to 141 ms each time
   * (research-2026-11-11-ui-apparent-performance.md).
   *
   * A kept answer is kept until Refresh, teardown, or a history walk found stale. Four
   * inputs can change a served folder's answer for the same commit ID before then, and the
   * page does not see them: the working tree's `.gitattributes`, `.git/config`, the
   * reader's Git configuration (a diff driver), and a replace ref or graft that gives the
   * commit another first parent. A store's answers read none of them.
   *
   * @type {Map<string, {raw: unknown, bytes: number}>}
   */
  const comparisonCache = new Map();
  /**
   * @typedef {{
   *   promise: Promise<unknown>,
   *   controller: AbortController | null,
   *   waiters: number,
   *   settled: boolean,
   * }} SharedComparisonFlight
   */
  /** @type {Map<string, SharedComparisonFlight>} */
  const comparisonInFlight = new Map();
  let comparisonCacheBytes = 0;
  // Moved by every clear, so an answer requested before a clear is not kept after it.
  let comparisonGeneration = 0;

  // A commit's object id never changes, but its refs do as branches and tags move, so a
  // detail's refs are true only for the history session they were read in: the
  // `historyGeneration` every rebuild of the history advances. This records it per detail.
  // A detail from an older session is not served from the cache, not stored by a request
  // that outlives its session, and not drawn without being confirmed: by the current
  // session's row for it (adoptRowRefs) or by reading it again. The record goes with the
  // detail, so evicting a detail leaves nothing behind.
  /** @type {WeakMap<MetabrowserGitCommitDetail, number>} */
  const refsReadIn = new WeakMap();
  // The selected commit's summary on screen and the session its refs were confirmed in,
  // so its refs can be brought up to date in place without touching the diff under it.
  // Released when that view is relinquished or disposed. `token` names the mount without
  // holding its DOM, which is all a confirmation still on its way keeps.
  /** @typedef {{token: number, revision: string, commit: MetabrowserGitCommit, refs: string, generation: number, identity: Element, byline: HTMLElement | null}} MountedSummary */
  /**
   * What the repository gate answered: a repository, an answer that the root is not
   * one, or no answer at all.
   *
   * @typedef {{status: "repo", info: MetabrowserGitRepoInfo} | {status: "not-repo"} | {status: "failed"}} RepoRead
   */
  /** @type {MountedSummary | null} */
  let mountedSummary = null;
  let summaryMounts = 0;

  /**
   * Strictly offline cached GitHub contributor attribution lookup populated lazily via the
   * shared `sdk().objects.projection({ name: "github-contributors" })` handle when available,
   * or read-only `GET /api/plugin/github/contributors` with cached `ETag` / `If-None-Match`
   * revalidation otherwise. Never permanently latches `loaded = true` on a cold empty or failed
   * read, so commit rows and the mounted commit detail byline pick up canonical GitHub
   * identities automatically once hydrated without spamming redundant fetches.
   *
   * @typedef {{
   *   loaded: boolean,
   *   etag: string | null,
   *   inFlight: Promise<void> | null,
   *   sig: string,
   *   byGitId: Map<string, string>,
   *   byOid: Map<string, string>,
   *   profiles: Map<string, {login: string, name: string | null, avatarUrl: string | null}>,
   * }} ContributorIdentityStore
   */
  /** @returns {ContributorIdentityStore} */
  function emptyContributorIdentities() {
    return {
      loaded: false,
      etag: null,
      inFlight: null,
      sig: "",
      byGitId: new Map(),
      byOid: new Map(),
      profiles: new Map(),
    };
  }
  /** @type {ContributorIdentityStore} */
  let contributorIdentities = emptyContributorIdentities();
  let contributorIdentitiesGeneration = 0;
  /** @type {MetabrowserProjectionHandle | null} */
  let contributorProjectionHandle = null;
  /** @type {() => void} */
  let unsubContributorProjection = () => {};
  // Commits the server answered `commit_not_found` for: the repository does not have
  // them, which is not a failed request. Bounded like the detail cache.
  /** @type {Set<string>} */
  const missingRevisions = new Set();
  // The last revision the server refused to look up because it is not a full commit ID.
  /** @type {string | null} */
  let refusedRevision = null;
  // The selection that last claimed the pane, so that a history step within what it
  // shows changes nothing.
  /** @type {{revision: string, claim: number} | null} */
  let lastSelection = null;
  // The neutral Commits entry waiting for history to name its newest commit: the landing
  // it belongs to and the claim it holds on the pane (landOnNewestCommit). `keyFocus` is
  // where the Commits tab's key, `H`, put focus while it waited, if it did
  // (focusCommitRow), and `rowReplaced` says a refresh removed a history row that held
  // focus (refreshHistory).
  /**
   * @typedef {{landing: number, claim: number, keyFocus: "row" | "tab" | null,
   *   rowReplaced: boolean, rearmed?: boolean}} NewestLanding
   */
  /** @type {NewestLanding | null} */
  let newestLanding = null;
  // An optimistic newest-commit landing selected immediately on Commits revisit while
  // background HEAD verification is in flight; if HEAD actually moved, the panel re-arms
  // the landing and supersedes the walk cleanly.
  /** @type {{landing: number, revision: string, keyFocus: "row" | "tab" | null} | null} */
  let optimisticLanding = null;
  // A commit's address whose row waits for the page of history that holds it
  // (revealWaitingCommit).
  /** @type {string | null} */
  let waitingReveal = null;
  // How many commit selections have begun, so work that outlives one can tell that a
  // later selection placed the list (recoverHistorySession).
  let selectionCount = 0;
  /**
   * @typedef {object} RevisionPreparation
   * @property {string} revision
   * @property {Promise<MetabrowserGitCommitDetail | null>} detail
   * @property {Promise<void>} assets
   * @property {Promise<unknown> | undefined} comparison
   * @property {AbortController | null} controller
   * @property {boolean} speculative
   * @property {boolean} settled Its detail, assets, and comparison have each settled, so
   *   replacing it aborts no request (`prefetchCommit`).
   * @property {boolean} failed Whether a speculative preparation hit a transient load failure
   *   so a later real click must retry fresh instead of reusing it.
   */
  /** @type {RevisionPreparation | null} */
  let preparationSlot = null;
  /** @type {MetabrowserGitRepoInfo | null} */
  let initialRepoInfo = null;
  /** @type {(() => void) | null} */
  let cancelIdleWarmup = null;
  /** @type {(() => void) | null} */
  let cancelAdjacentWarmup = null;
  /** @type {(() => void) | null} */
  let clearPointerPauseListeners = null;
  let warmupRunGeneration = 0;
  /** @type {AbortController | null} */
  let warmupAbortController = null;
  /** @type {(() => void) | null} */
  let cancelWarmupYield = null;
  let firstViewSettled = false;
  window.addEventListener?.(
    "metabrowser:first-view-settled",
    () => {
      firstViewSettled = true;
    },
    { once: true },
  );
  /** @type {Set<string>} Full commit IDs already warmed in this historyGeneration. */
  const warmedRevisions = new Set();
  /** @type {Map<string, number>} Revisions whose background warmup recently failed (`Date.now()`). */
  const warmupFailedAt = new Map();
  /** @type {number | null} */
  let scrollFrameId = null;
  let rowDataVersion = 0;
  let mountedDataVersion = -1;
  let refColorsVersion = 0;
  /** @type {WeakMap<MetabrowserGitHistoryPage, {refColorsVersion: number, rows: MetabrowserGitGraphRow[]}>} */
  const pageSwimlaneCache = new WeakMap();
  /** @type {ReturnType<typeof setTimeout> | null} */
  let hoverTimer = null;
  /** @type {string | null} */
  let hoverRevision = null;
  /** @type {number | null} */
  let pendingPreviewClaim = null;
  let started = false;
  let viewHelpersReady = false;
  let viewHelpersFailed = false;
  /** @type {Promise<boolean> | null} */
  let viewHelpersPending = null;
  let viewHelpersForegroundRequested = false;
  let refreshing = false;
  // While a reader's Refresh reads the history again, the rows on screen stay as they are
  // until the new walk reaches them (refreshHistory, `inPlace`): nothing paints the panel.
  let paintHeld = false;
  // How many of ensureHistory's HEAD reads are on their way, by the history generation
  // each began in. While one of the current generation is, its walk may be about to be
  // replaced, so a waiting newest landing is not answered from it (selectNewestWhenReady).
  // A read from an earlier generation holds nothing: a refresh replaced its walk, read
  // HEAD itself, and answers the landing as it ends.
  /** @type {Map<number, number>} */
  const headReads = new Map();
  let recoveringSession = false;
  let staleAutoRefreshes = 0;
  /** @type {{shown: boolean, ordinal: number, offsetPx: number, through: number} | null} */
  let staleRecoveryPlace = null;
  /** @type {{start: number, end: number} | null} */
  let wantedRange = null;
  /** @type {Promise<void> | null} */
  let rangeLoadPromise = null;
  let historyGeneration = 0;
  let landingGeneration = 0;
  /** @type {{generation: number, pending: ReturnType<typeof readRepoInfo>} | null} */
  let repoInfoRead = null;
  /** @type {{generation: number, promise: Promise<void>} | null} */
  let repoHeadCheckInFlight = null;
  let lastRepoCheckAt = 0;
  // Discovery asks again when the repository read fails, starting here and doubling to
  // the cap: a refused or timed-out answer is not "no repository", and a page that
  // gave up on it never showed Commits.
  const REPO_RETRY_FIRST_MS = 1000;
  const REPO_RETRY_MAX_MS = 30000;
  let repoRetryMs = REPO_RETRY_FIRST_MS;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let repoRetryTimer = null;
  // Which discovery a scheduled retry belongs to. Teardown retires it, so a retry that
  // fires anyway cannot register a panel the page has given up.
  let discoveryGeneration = 0;
  let historyAbortController = new AbortController();
  /** @type {HTMLElement | null} */
  let scrollOwner = null;
  /** @type {number | null} Cached scroller-to-list offset; see historyOrigin(). */
  let historyOriginPx = null;
  /** @type {ResizeObserver | null} Watches the tally for height changes. */
  let summaryResizeObserver = null;

  function graphModule() {
    return window.MetabrowserGitGraph;
  }

  function historyWindowModule() {
    return window.MetabrowserGitHistoryWindow;
  }

  function shell() {
    return window.MetabrowserShell;
  }

  /** The plugin SDK, which owns the view registry this panel composes. */
  function sdk() {
    return window.metabrowser;
  }

  /** @returns {string} */
  function copyIcon() {
    return sdk()?.icons?.copy ?? "";
  }

  function perf() {
    return window.metabrowser?.perf;
  }

  /**
   * @template T
   * @param {string} label
   * @param {() => T} work
   * @param {Record<string, unknown>} [meta]
   * @returns {T}
   */
  function measure(label, work, meta) {
    return perf()?.measure?.(label, work, meta) ?? work();
  }

  /**
   * @template T
   * @param {string} label
   * @param {() => Promise<T>} work
   * @param {Record<string, unknown>} [meta]
   * @returns {Promise<T>}
   */
  function measureAsync(label, work, meta) {
    return perf()?.measureAsync?.(label, work, meta) ?? work();
  }

  const GITHUB_AVATAR_URL_RE =
    /^https:\/\/avatars\.githubusercontent\.com\/(?:u|in)\/[0-9]{1,20}\?s=(?:40|80)$/;

  /** @param {unknown} raw @returns {string | null} */
  function safeHttpsAvatarUrl(raw) {
    if (typeof raw !== "string") {
      return null;
    }
    const trimmed = raw.trim();
    return GITHUB_AVATAR_URL_RE.test(trimmed) ? trimmed : null;
  }

  /** @returns {boolean} */
  function isGithubRepository() {
    const ctx = typeof window !== "undefined" ? window.METABROWSER_REPOSITORY_CONTEXT : null;
    return Boolean(
      ctx &&
        typeof ctx === "object" &&
        (!ctx.host || ctx.host === "github.com") &&
        typeof ctx.owner === "string" &&
        ctx.owner.length > 0 &&
        typeof ctx.name === "string" &&
        ctx.name.length > 0,
    );
  }

  function resetContributorIdentities() {
    contributorIdentitiesGeneration += 1;
    unsubContributorProjection();
    unsubContributorProjection = () => {};
    contributorProjectionHandle?.release();
    contributorProjectionHandle = null;
    contributorIdentities = emptyContributorIdentities();
  }

  /**
   * Ingest a cached `GET /api/plugin/github/contributors` payload into `contributorIdentities`.
   * Returns `true` when the normalized identity maps changed from the previous signature.
   *
   * @param {unknown} payload
   * @returns {boolean}
   */
  function ingestContributorIdentities(payload) {
    if (!payload || typeof payload !== "object") {
      return false;
    }
    const env = /** @type {Record<string, unknown>} */ (payload);
    /** @type {Map<string, string>} */
    const byGitId = new Map();
    /** @type {Map<string, string>} */
    const byOid = new Map();
    /** @type {Map<string, {login: string, name: string | null, avatarUrl: string | null}>} */
    const profiles = new Map();

    if (env.attributions_by_git_id && typeof env.attributions_by_git_id === "object") {
      for (const [gitId, login] of Object.entries(
        /** @type {Record<string, unknown>} */ (env.attributions_by_git_id),
      )) {
        const cleanId = gitId.trim();
        if (cleanId && typeof login === "string" && login.trim()) {
          byGitId.set(cleanId, login.trim());
        }
      }
    }
    if (env.attributions_by_oid && typeof env.attributions_by_oid === "object") {
      for (const [oid, login] of Object.entries(
        /** @type {Record<string, unknown>} */ (env.attributions_by_oid),
      )) {
        const cleanOid = oid.trim().toLowerCase();
        if (cleanOid && typeof login === "string" && login.trim()) {
          byOid.set(cleanOid, login.trim());
        }
      }
    }
    if (env.profiles && typeof env.profiles === "object") {
      for (const [key, raw] of Object.entries(
        /** @type {Record<string, unknown>} */ (env.profiles),
      )) {
        if (!raw || typeof raw !== "object") {
          continue;
        }
        const rec = /** @type {Record<string, unknown>} */ (raw);
        const login =
          typeof rec.login === "string" && rec.login.trim() ? rec.login.trim() : key.trim();
        if (!login) {
          continue;
        }
        profiles.set(login.toLowerCase(), {
          login,
          name: typeof rec.name === "string" && rec.name.trim() ? rec.name.trim() : null,
          avatarUrl: safeHttpsAvatarUrl(rec.avatar_url),
        });
      }
    }

    const nextSig = JSON.stringify([
      [...byGitId.entries()].sort((a, b) => a[0].localeCompare(b[0])),
      [...byOid.entries()].sort((a, b) => a[0].localeCompare(b[0])),
      [...profiles.entries()].sort((a, b) => a[0].localeCompare(b[0])),
    ]);
    if (nextSig === contributorIdentities.sig) {
      return false;
    }
    contributorIdentities.byGitId = byGitId;
    contributorIdentities.byOid = byOid;
    contributorIdentities.profiles = profiles;
    contributorIdentities.sig = nextSig;
    return true;
  }

  /**
   * Whether a `GET /api/plugin/github/contributors` payload carries hydrated attribution or
   * profile data rather than a cold empty, absent, or in-progress response.
   *
   * @param {unknown} payload
   * @returns {boolean}
   */
  function isHydratedContributorPayload(payload) {
    if (!payload || typeof payload !== "object") {
      return false;
    }
    const env = /** @type {Record<string, unknown>} */ (payload);
    if (env.state === "absent" || env.refreshing === true) {
      return false;
    }
    const hasGitIds =
      Boolean(env.attributions_by_git_id) &&
      typeof env.attributions_by_git_id === "object" &&
      Object.keys(/** @type {Record<string, unknown>} */ (env.attributions_by_git_id)).length > 0;
    const hasOids =
      Boolean(env.attributions_by_oid) &&
      typeof env.attributions_by_oid === "object" &&
      Object.keys(/** @type {Record<string, unknown>} */ (env.attributions_by_oid)).length > 0;
    const hasProfiles =
      Boolean(env.profiles) &&
      typeof env.profiles === "object" &&
      Object.keys(/** @type {Record<string, unknown>} */ (env.profiles)).length > 0;
    return hasGitIds || hasOids || hasProfiles;
  }

  /**
   * Patch mounted `.git-graph-row` author identities in place when contributor identities
   * arrive or change, avoiding a full virtual-window teardown and avatar repaint flicker.
   */
  function patchVisibleCommitRowAuthors() {
    const panel = panelElement();
    if (!panel || !state.mountedRange) {
      return;
    }
    const pluginSdk = sdk();
    if (typeof pluginSdk?.actorIdentity !== "function") {
      return;
    }
    const byOrdinal = new Map(
      rowsForRange(state.mountedRange.start, state.mountedRange.end).map((item) => [
        item.ordinal,
        item.row.commit,
      ]),
    );
    for (const rawRowEl of panel.querySelectorAll(".git-graph-row")) {
      const rowEl = /** @type {HTMLElement} */ (rawRowEl);
      const ordinal = Number(rowEl.dataset?.ordinal ?? "");
      const commit = Number.isInteger(ordinal) ? (byOrdinal.get(ordinal) ?? null) : null;
      if (!commit || (rowEl.dataset?.revision && rowEl.dataset.revision !== commit.id)) {
        continue;
      }
      const resolved = resolveCommitAuthor(commit);
      const nextKey = `${resolved.name}\0${resolved.avatarUrl ?? ""}`;
      if (rowEl.dataset?.mbAuthorKey === nextKey) {
        continue;
      }
      const existing = rowEl.querySelector(".git-graph-meta > .actor-identity");
      if (!existing || typeof existing.replaceWith !== "function") {
        continue;
      }
      const existingImgSrc =
        existing.querySelector("img.actor-avatar-image")?.getAttribute("src") ?? "";
      const nextAvatarKey = resolved.avatarUrl ?? "";
      if (nextAvatarKey && existingImgSrc === nextAvatarKey) {
        const labelText = resolved.name.trim();
        if (labelText) {
          existing.setAttribute("role", "img");
          existing.setAttribute("aria-label", labelText);
          existing.removeAttribute("aria-hidden");
        } else {
          existing.removeAttribute("role");
          existing.removeAttribute("aria-label");
          existing.setAttribute("aria-hidden", "true");
        }
      } else {
        const nextIdentity = pluginSdk.actorIdentity(resolved.name, {
          avatar: resolved.avatarUrl,
          loading: "eager",
          iconOnly: true,
        });
        existing.replaceWith(nextIdentity);
      }
      if (rowEl.dataset) {
        rowEl.dataset.mbAuthorKey = nextKey;
      }
    }
  }

  /**
   * Apply a GitHub contributor envelope and patch mounted Commits surfaces in place when changed.
   *
   * @param {unknown} payload
   */
  function applyContributorIdentitiesPayload(payload) {
    const changed = ingestContributorIdentities(payload);
    if (changed) {
      if (mountedSummary?.byline && mountedSummary.byline.isConnected !== false) {
        applyCommitByline(mountedSummary.byline, mountedSummary.commit);
      }
      if (state.rowCount > 0 && !paintHeld) {
        patchVisibleCommitRowAuthors();
      }
    }
  }

  /**
   * Read cached GitHub contributor attributions and profiles strictly offline: subscribes to
   * the shared `"github-contributors"` projection when the SDK object store is available, or
   * uses conditional `GET /api/plugin/github/contributors` (`ETag` / `If-None-Match`) without
   * latching empty cold answers. Repaints visible Commits rows and patches the mounted commit
   * detail byline in place when mappings change, without touching the mounted diff.
   *
   * @param {boolean} [force]
   * @returns {Promise<void>}
   */
  function loadContributorIdentities(force = false) {
    if (!isGithubRepository()) {
      return Promise.resolve();
    }
    const objectsApi = sdk()?.objects;
    if (typeof objectsApi?.projection === "function") {
      if (!contributorProjectionHandle) {
        try {
          const handle = objectsApi.projection({ name: "github-contributors" });
          const generation = contributorIdentitiesGeneration;
          contributorProjectionHandle = handle;
          unsubContributorProjection = handle.subscribe(() => {
            if (generation !== contributorIdentitiesGeneration) {
              return;
            }
            applyContributorIdentitiesPayload(handle.get());
          });
        } catch {
          contributorProjectionHandle = null;
          unsubContributorProjection = () => {};
        }
      }
      if (contributorProjectionHandle) {
        applyContributorIdentitiesPayload(contributorProjectionHandle.get());
        return Promise.resolve();
      }
    }
    if (!force && contributorIdentities.loaded) {
      return Promise.resolve();
    }
    if (contributorIdentities.inFlight) {
      return contributorIdentities.inFlight;
    }
    const generation = contributorIdentitiesGeneration;
    /** @type {Record<string, string>} */
    const headers = { Accept: "application/json" };
    if (contributorIdentities.etag) {
      headers["If-None-Match"] = contributorIdentities.etag;
    }
    /** @type {Promise<void> | null} */
    let request = null;
    request = (async () => {
      try {
        const response = await apiFetch("/api/plugin/github/contributors", undefined, {
          method: "GET",
          headers,
          cache: "no-store",
        });
        if (generation !== contributorIdentitiesGeneration) {
          return;
        }
        if (response.status === 304) {
          return;
        }
        if (!response.ok) {
          return;
        }
        const nextEtag = response.headers?.get?.("etag");
        if (typeof nextEtag === "string" && nextEtag.trim()) {
          contributorIdentities.etag = nextEtag.trim();
        }
        const payload = await response.json();
        if (generation !== contributorIdentitiesGeneration) {
          return;
        }
        applyContributorIdentitiesPayload(payload);
        contributorIdentities.loaded = isHydratedContributorPayload(payload);
      } catch {
        // Strictly offline best-effort enrichment: stay on local Git author names on any error.
      } finally {
        if (generation === contributorIdentitiesGeneration) {
          if (contributorIdentities.inFlight === request) {
            contributorIdentities.inFlight = null;
          }
        }
      }
    })();
    contributorIdentities.inFlight = request;
    return request;
  }

  /**
   * Resolve a commit's canonical display identity from `commit.author.contributor_id`
   * (`git:<12-hex>`) and `commit.id` against the offline cached GitHub attribution lookup,
   * falling back cleanly to `commit.author.name` when absent or non-GitHub.
   *
   * @param {MetabrowserGitCommit | null | undefined} commit
   * @returns {{name: string, login: string | null, avatarUrl: string | null}}
   */
  function resolveCommitAuthor(commit) {
    const fallbackName = commit?.author?.name || "";
    const contributorId =
      typeof commit?.author?.contributor_id === "string" ? commit.author.contributor_id.trim() : "";
    const oid = typeof commit?.id === "string" ? commit.id.trim().toLowerCase() : "";
    const attributedLogin =
      (contributorId ? contributorIdentities.byGitId.get(contributorId) : undefined) ??
      (oid ? contributorIdentities.byOid.get(oid) : undefined) ??
      null;
    const profile = attributedLogin
      ? (contributorIdentities.profiles.get(attributedLogin.toLowerCase()) ?? null)
      : null;
    const canonicalLogin = profile?.login ?? attributedLogin;
    const canonicalName = profile?.name || fallbackName || canonicalLogin || "";
    return {
      name: canonicalName,
      login: canonicalLogin,
      avatarUrl: profile?.avatarUrl ?? null,
    };
  }

  /**
   * Upgrade or patch a mounted `.git-commit-byline` in place with a resolved GitHub avatar
   * and muted `@login` handle via `window.metabrowser.actorIdentity`, preserving the exact
   * avatar `<img>` DOM node whenever `avatarUrl` is unchanged.
   *
   * @param {Element | null} bylineEl
   * @param {MetabrowserGitCommit} commit
   */
  function applyCommitByline(bylineEl, commit) {
    if (!bylineEl) {
      return;
    }
    const resolved = resolveCommitAuthor(commit);
    if (!resolved.avatarUrl && !resolved.login) {
      const nameNode = bylineEl.querySelector(".git-commit-author");
      if (nameNode && nameNode.textContent !== resolved.name) {
        nameNode.textContent = resolved.name;
      }
      bylineEl.querySelector(".git-commit-author-login")?.remove();
      return;
    }
    const pluginSdk = sdk();
    if (typeof pluginSdk?.actorIdentity !== "function") {
      const nameNode = bylineEl.querySelector(".git-commit-author");
      if (nameNode && nameNode.textContent !== resolved.name) {
        nameNode.textContent = resolved.name;
      }
      return;
    }
    const avatarKey = resolved.avatarUrl ?? "";
    const existingIdentity = bylineEl.querySelector(".actor-identity");
    const existingImgSrc =
      existingIdentity?.querySelector("img.actor-avatar-image")?.getAttribute("src") ?? "";
    const existingAvatarKey =
      existingIdentity?.getAttribute("data-mb-avatar-url") ?? existingImgSrc;
    if (existingIdentity && existingAvatarKey === avatarKey) {
      existingIdentity.setAttribute("data-mb-avatar-url", avatarKey);
      const existingImg = existingIdentity.querySelector("img.actor-avatar-image");
      if (existingImg && existingImg.getAttribute("data-mb-fallback-bound") !== "1") {
        existingImg.setAttribute("data-mb-fallback-bound", "1");
        const swapToGlyph = () => {
          const fallback = pluginSdk.actorIdentity(resolved.name, {
            avatar: null,
            nameClass: "git-commit-author",
          });
          fallback.setAttribute("data-mb-avatar-url", avatarKey);
          existingIdentity.replaceWith(fallback);
        };
        if (
          "complete" in existingImg &&
          existingImg.complete &&
          "naturalWidth" in existingImg &&
          existingImg.naturalWidth === 0
        ) {
          swapToGlyph();
        } else {
          existingImg.addEventListener("error", swapToGlyph, { once: true });
        }
      }
      const nameNode = existingIdentity.querySelector(".git-commit-author");
      if (nameNode && nameNode.textContent !== resolved.name) {
        nameNode.textContent = resolved.name;
      }
    } else {
      const nextIdentity = pluginSdk.actorIdentity(resolved.name, {
        avatar: resolved.avatarUrl,
        nameClass: "git-commit-author",
        loading: "eager",
      });
      nextIdentity.setAttribute("data-mb-avatar-url", avatarKey);
      if (existingIdentity) {
        existingIdentity.replaceWith(nextIdentity);
      } else {
        bylineEl.prepend(nextIdentity);
      }
    }
    const existingLogin = bylineEl.querySelector(".git-commit-author-login");
    const showLogin = Boolean(
      resolved.login && resolved.login.toLowerCase() !== resolved.name.toLowerCase(),
    );
    if (showLogin && resolved.login) {
      const handleText = `@${resolved.login}`;
      if (existingLogin) {
        if (existingLogin.textContent !== handleText) {
          existingLogin.textContent = handleText;
        }
      } else {
        const loginSpan = document.createElement("span");
        loginSpan.className = "git-commit-author-login";
        loginSpan.textContent = handleText;
        bylineEl.append(loginSpan);
      }
    } else if (existingLogin) {
      existingLogin.remove();
    }
  }

  /**
   * @param {string} value
   * @returns {string}
   */
  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /**
   * A commit's file families in its hover card, in the Diff summary's order, added, deleted,
   * then modified (changed-files-tree.js, `STATUS_ORDER`), each with its letter, the badge
   * its rows carry, and its word. They are Git's, which the server counts before it bounds
   * the commit's list of files: A holds added and copied files, D deleted ones, and M
   * modified, renamed, and type-changed ones.
   */
  const COMMIT_FILE_FAMILIES = Object.freeze([
    Object.freeze({ key: "files_added", status: "added", letter: "A", word: "added" }),
    Object.freeze({ key: "files_deleted", status: "deleted", letter: "D", word: "deleted" }),
    Object.freeze({ key: "files_modified", status: "modified", letter: "M", word: "modified" }),
  ]);

  /**
   * A commit's changes in its hover card, in the Diff summary's words and paint
   * (docs/design-system.md, "Git Commit Summary"): "32 files changed · 4 A, 28 M · +1,921
   * −160", through the same parts (formatters.js, `changeSummary`) and painters
   * (`countPartsHtml`, and `changeLineHtml` for the brief change line after the file
   * count), so the file count is bold in the line's ink, each status count, "4 A", bold
   * in its status's ink, number and letter alike, and the commas and dots muted. A family
   * no file has is left out, and a count the commit does not know is "?". Each dot is one
   * item with the group before it, so a line that wraps breaks after a dot. A screen reader
   * is told the line in words, "32 files changed: 4 added, 28 modified; 1,921 lines added,
   * 160 deleted", in place of its letters and marks.
   *
   * @param {Record<string, unknown>} stats
   * @param {MetabrowserGitChangeSize | null} [size] The commit's size, once it is known.
   * @returns {string}
   */
  function renderCommitChangeStats(stats, size = null) {
    const formatters = window.MetabrowserFormatters;
    /** @param {unknown} value */
    const known = (value) => (typeof value === "number" ? value : null);
    const entries = COMMIT_FILE_FAMILIES.map(({ key, ...family }) => ({
      ...family,
      count: known(stats[key]),
    })).filter((entry) => entry.count !== 0);
    const said = formatters.changeSummary(
      {
        files: known(stats.files_changed),
        additions: known(stats.additions),
        deletions: known(stats.deletions),
        exact: true,
      },
      entries,
      formatters.formatInteger,
    );
    // The file count and the size on the size line, then the statuses and line totals,
    // as a commit's page says them (docs/design-system.md, "Change Size Line").
    return (
      `<div class="git-commit-size-line">${commitSizeLineHtml(stats, size)}</div>` +
      '<div class="git-commit-change-stats">' +
      `<span class="visually-hidden">${escapeHtml(said.line.label)}</span>` +
      '<span class="git-commit-change-line" aria-hidden="true">' +
      formatters.changeLineHtml(said.line) +
      "</span></div>"
    );
  }

  /**
   * A commit's size line, "32 files changed · 56.9 KB compressed (194.0 KB raw diff)": its file
   * count from its stats, and, once `GET /api/git/commit-size` answers it, what Git pushes for
   * it and its patch's size (docs/design-system.md, "Change Size Line"). A merge says how many
   * commits it brings in; one commit does not say it is one.
   *
   * @param {Partial<MetabrowserGitCommitStats> | Record<string, unknown>} stats
   * @param {MetabrowserGitChangeSize | null} size
   * @returns {string}
   */
  function commitSizeLineHtml(stats, size) {
    // The SDK's view helpers, which the panel waits for before it draws (`ensureViewHelpers`).
    const mb = window.metabrowser;
    const files = stats.files_changed;
    const measured = size?.state === "measured" ? size : null;
    const commits = measured?.commits ?? null;
    return mb.changeSizeLineHtml(
      mb.changeSizeLine({
        ...(commits !== null && commits > 1 ? { commits } : {}),
        files: typeof files === "number" && Number.isInteger(files) ? files : null,
        pushedBytes: measured?.pushed_bytes ?? null,
        diffBytes: measured?.diff_bytes ?? null,
      }),
    );
  }

  /**
   * The commit's own totals, which the server counts over the whole commit before it caps its
   * list of files (`git/detail.py`), or null where the detail has no count of files.
   *
   * @param {Partial<MetabrowserGitCommitStats>} stats
   * @returns {{files: number, additions: number | null, deletions: number | null, exact: boolean} | null}
   */
  function commitTotals(stats) {
    const files = stats.files_changed;
    if (typeof files !== "number" || !Number.isInteger(files)) {
      return null;
    }
    /** @param {unknown} value */
    const lines = (value) => (typeof value === "number" && Number.isInteger(value) ? value : null);
    return {
      files,
      additions: lines(stats.additions),
      deletions: lines(stats.deletions),
      exact: true,
    };
  }

  /**
   * The commit's totals as one line, "35 files changed · +1,234 −3,423", worded as a diff's line
   * is where its tree of files did not load (`plainTotals`, builtin_plugins/diff/diff-model.js):
   * what the Diff summary's place says until the commit's diff draws the summary there, and
   * keeps saying where the diff is not drawn, as when the diff plugin is absent or the
   * comparison fails, so the page always states its counts (A6 of review A on #470). Empty
   * where the detail has no count of files, and the place then takes no room. Its words and
   * paint are the Diff summary's line's, through the same parts (`changeSummary`) and painters
   * (`countPartsHtml`, and `changeLineHtml` for the totals): the file count bold, and the dot
   * muted, one item with the count before it, and said as a comma to a screen reader, as a
   * line has no name in words. The spaces around the dot are written, so the line reads
   * "35 files changed · +1,234 −3,423" without the diff plugin's stylesheet too, whose flex
   * line renders none of them (B3 of review B on #479).
   *
   * @param {Partial<MetabrowserGitCommitStats>} stats
   * @returns {string}
   */
  function renderCommitTotals(stats) {
    const totals = commitTotals(stats);
    if (totals === null) {
      return "";
    }
    const formatters = window.MetabrowserFormatters;
    const said = formatters.changeSummary(totals, [], formatters.formatInteger);
    // The file count is on the size line above; this place says the line totals alone, as
    // the Diff summary that replaces it does in a page's header.
    return `<div class="diff-summary">${formatters.changeLineHtml(said.line, { spoken: ", " })}</div>`;
  }

  /**
   * Render the complete commit summary as one component. The comparison,
   * out-of-root files, and bounds remain siblings because they describe the
   * rendered change rather than the commit's identity and message.
   *
   * The detail uses the shared page-header type and spacing (docs/design-system.md,
   * "Page Headers"). Its subject is followed by the author, the revision and its refs,
   * the committed age, the size line, and the Diff summary. The hover card keeps its
   * one line of metadata.
   *
   * @param {MetabrowserGitCommitDetail} detail
   * @param {{compact?: boolean, size?: MetabrowserGitChangeSize | null}} [options] *size* is
   *   the commit's size for the hover card, once it is known.
   * @returns {string}
   */
  function renderCommitSummary(detail, options = {}) {
    const commit = detail.commit;
    const stats = detail.stats || {};
    const compact = options.compact === true;
    const summaryClass = compact
      ? "git-commit-summary git-commit-summary-compact"
      : "git-commit-summary page-reading-column";
    const subjectTag = compact ? "div" : "h1";
    const subjectClass = compact ? "git-commit-subject" : "git-commit-subject page-heading";
    let html = `<section class="${summaryClass}" aria-label="Commit summary">`;
    html += `<div class="git-commit-header${compact ? "" : " page-header"}">`;
    // A conventional-commit prefix is regular and the rest bold (docs/design-system.md,
    // "Titles"). On a full commit page, lead with the vertical commit glyph (`gitCommitVertical`)
    // matching PR, Issue, Stack, and File headers (`mb-gcsq`).
    const commitGlyph = !compact
      ? (window.metabrowser?.pulseGlyph?.("gitCommitVertical") ?? "")
      : "";
    const subjectInner = commitGlyph
      ? `<span class="git-commit-title-icon" aria-hidden="true">${commitGlyph}</span>` +
        `<span class="git-commit-subject-text">${subjectHtml(commit.subject)}</span>`
      : subjectHtml(commit.subject);
    const fullSubjectClass = commitGlyph
      ? `${subjectClass} git-commit-subject-with-icon`
      : subjectClass;
    if (!compact && window.METABROWSER_REPOSITORY_CONTEXT) {
      // Pair the commit heading with `.view-header-end` on line 1 in `.git-commit-title-row`.
      html +=
        `<div class="git-commit-title-row">` +
        `<${subjectTag} class="${fullSubjectClass}">${subjectInner}</${subjectTag}>` +
        '<span class="view-header-end" data-counterpart></span>' +
        "</div>";
    } else {
      html += `<${subjectTag} class="${fullSubjectClass}">${subjectInner}</${subjectTag}>`;
    }
    // The revision and its refs, `.git-commit-identity`: the commit's own identity, not its
    // author's, which is the shell's `.actor-identity` below.
    let revisionGroup = '<span class="git-commit-identity">';
    revisionGroup += '<span class="git-commit-revision">';
    // The revision as every line names a commit, cut from its full ID, not Git's
    // abbreviation (docs/design-system.md, "Short Commit IDs"); the copy button has it whole.
    revisionGroup += `<span class="git-commit-sha">${escapeHtml(window.MetabrowserFormatters.shortCommit(commit.id))}</span>`;
    if (compact) {
      revisionGroup +=
        '<span class="git-commit-revision-copy-preview" aria-hidden="true">' +
        `${copyIcon()}</span>`;
    } else {
      revisionGroup +=
        '<button class="icon-btn icon-btn-reveal git-commit-revision-copy" type="button"' +
        ` data-mb-copy="text" data-mb-copy-text="${escapeHtml(commit.id)}"` +
        (sdk()?.delegateOwnerAttribute() ?? "") +
        ' data-mb-copy-label="Copy revision" data-tip-text="Copy revision"' +
        ` aria-label="Copy revision">${copyIcon()}</button>`;
    }
    revisionGroup += "</span>";
    if (commit.refs?.length) {
      revisionGroup += `<span class="git-commit-refs">${renderRefBadges(commit.refs, compact ? false : "inline", compact ? "compact" : "standard")}</span>`;
    }
    revisionGroup += "</span>";
    const resolvedAuthor = resolveCommitAuthor(commit);
    const author = resolvedAuthor.name;
    const age = ageHtml(commit.committed_at, {
      style: "relative",
      className: "git-commit-age",
      ...(compact ? {} : { tip: exactTime(commit.committed_at) }),
    });
    if (compact) {
      html += `<div class="git-commit-meta">${revisionGroup}`;
      html +=
        `${window.metabrowser.actorIdentityHtml(author, {
          nameClass: "git-commit-author",
          avatar: resolvedAuthor.avatarUrl,
          loading: "eager",
        })}` + `${age}</div>`;
    } else {
      // The author as a pull request's header draws its author: the shell's identity,
      // rendering cached contributor avatars directly on first paint and patched in place
      // by `applyCommitByline` when contributor identities arrive later.
      html +=
        '<div class="git-commit-byline page-header-line">' +
        `${window.metabrowser.actorIdentityHtml(author, {
          nameClass: "git-commit-author",
          avatar: resolvedAuthor.avatarUrl,
          loading: "eager",
        })}</div>`;
      html += `<div class="git-commit-revision-line page-header-line">${revisionGroup}</div>`;
      html += `<div class="git-commit-ages page-header-line">Committed ${age}</div>`;
    }
    // The page's Diff summary takes the change stats' place, under the identity (mb-pb35): the
    // diff below draws it here, its header the commit's file and line totals and its tree
    // the commit's files (`mountCommitDiff`). Until it does, and where it is not drawn, the
    // place says the commit's totals. The hover summary says its changes itself, in the Diff
    // summary's words and paint.
    if (compact) {
      html += renderCommitChangeStats(stats, options.size ?? null);
    } else {
      // The size line, the page header's line above its Diff summary: the file count at once,
      // and the size when `placeCommitSize` has it. None where the detail has no count.
      if (commitTotals(stats) !== null) {
        const kept = sizeCache.get(commit.id) ?? null;
        html += `<div class="git-commit-size page-header-line page-header-size">${commitSizeLineHtml(stats, kept)}</div>`;
      }
      html += `<div class="git-commit-diff-summary metabrowser-diff-host page-header-line">${renderCommitTotals(stats)}</div>`;
    }
    html += "</div>";
    if (!compact && detail.body) {
      // The message as written, until its Markdown replaces it (`placeCommitBody`): a
      // description's place on a pull request's page, in its type and face.
      html +=
        '<div class="git-commit-body page-card chrome-prose">' +
        `<div class="git-commit-body-plain">${escapeHtml(detail.body)}</div></div>`;
    }
    html += "</section>";
    return html;
  }

  /**
   * @param {MetabrowserGitCommitDetail} detail
   * @returns {string}
   */
  function renderCommitTooltip(detail) {
    return renderCommitSummary(detail, {
      compact: true,
      size: sizeCache.get(detail.commit.id) ?? null,
    });
  }

  /**
   * A commit's age as markup, from the shell's one age builder, so it reads and is inked
   * exactly as a file's: same abbreviations, same freshness class (docs/design-system.md,
   * "Age"). `options.className` places it; "" where the time is not known.
   *
   * @param {number} epochSeconds
   * @param {{style?: "compact" | "relative", className?: string, tip?: string}} [options]
   * @returns {string}
   */
  function ageHtml(epochSeconds, options) {
    return window.MetabrowserFormatters?.ageLabelHtml(epochSeconds, options) ?? "";
  }

  /**
   * The exact time an age stands for, its tooltip, as a pull request's ages give theirs.
   *
   * @param {number} epochSeconds
   * @returns {string}
   */
  function exactTime(epochSeconds) {
    return sdk()?.formatTimestamp?.(epochSeconds) ?? "";
  }

  /**
   * A commit's subject as escaped markup, from the shared title primitive, so a history
   * row, the commit's page, and its tooltip draw a conventional-commit prefix as a pull
   * request's title does: in `span.title-prefix`, at regular weight (docs/design-system.md,
   * "Titles").
   *
   * @param {string} subject
   * @returns {string}
   */
  function subjectHtml(subject) {
    return window.MetabrowserFormatters.titleHtml(subject);
  }

  /**
   * @param {string} path
   * @param {Record<string, string>} [params]
   * @param {RequestInit} [options]
   * @returns {Promise<Response>}
   */
  function apiFetch(path, params, options) {
    const query = params ? `?${new URLSearchParams(params).toString()}` : "";
    return fetch(`${path}${query}`, options);
  }

  /**
   * The typed `code` of an error response, or null when it carries none.
   *
   * @param {Response} response
   * @returns {Promise<string | null>}
   */
  async function errorCode(response) {
    try {
      const body = await response.json();
      return typeof body?.code === "string" ? body.code : null;
    } catch {
      return null;
    }
  }

  // ── Data ───────────────────────────────────────────────────

  /**
   * Fetch the repository gate. `failed` is a request that got no answer (a refused or
   * timed-out connection, an error status, an unreadable body), which init and the
   * visible panel retry; only an answer that says so is `not-repo`.
   *
   * @returns {Promise<RepoRead>}
   */
  function fetchRepoInfo() {
    const generation = historyGeneration;
    if (repoInfoRead?.generation === generation) {
      return repoInfoRead.pending;
    }
    const pending = readRepoInfo().finally(() => {
      if (repoInfoRead?.pending === pending) {
        repoInfoRead = null;
      }
    });
    repoInfoRead = { generation, pending };
    return pending;
  }

  /** @returns {Promise<RepoRead>} */
  async function readRepoInfo() {
    try {
      const response = await apiFetch("/api/git/repo");
      if (!response.ok) {
        return { status: "failed" };
      }
      /** @type {MetabrowserGitRepoInfo | null} */
      const info = await response.json();
      if (info?.is_repo) {
        lastRepoCheckAt = Date.now();
        return { status: "repo", info };
      }
      return { status: "not-repo" };
    } catch {
      return { status: "failed" };
    }
  }

  /**
   * Whether two ref-color maps hold identical entries.
   *
   * @param {Map<string, string>} left
   * @param {Map<string, string>} right
   * @returns {boolean}
   */
  function refColorsEqual(left, right) {
    if (left.size !== right.size) {
      return false;
    }
    for (const [key, value] of left) {
      if (right.get(key) !== value) {
        return false;
      }
    }
    return true;
  }

  /**
   * Apply a new ref-color map, bumping versions only when entries actually changed.
   *
   * @param {Map<string, string>} next
   * @returns {boolean} Whether refColors changed.
   */
  function applyRefColors(next) {
    if (refColorsEqual(refColors, next)) {
      return false;
    }
    refColors = next;
    refColorsVersion += 1;
    rowDataVersion += 1;
    return true;
  }

  /** @returns {Promise<void>} */
  async function loadRefColors() {
    const requestGeneration = historyGeneration;
    const requestState = state;
    const signal = historyAbortController.signal;
    /** @type {Map<string, string>} */
    let nextColors;
    /** @type {string[]} */
    let nextRepoRefNames = [];
    try {
      const response = await apiFetch("/api/git/refs", undefined, { signal });
      if (signal.aborted || requestGeneration !== historyGeneration || state !== requestState) {
        return;
      }
      if (!response.ok) {
        nextColors = graphModule().buildRefColors(null);
      } else {
        const payload = await response.json();
        if (signal.aborted || requestGeneration !== historyGeneration || state !== requestState) {
          return;
        }
        /** @type {MetabrowserGitRef[]} */
        const refs = payload.refs || [];
        const headRef = refs.find((ref) => ref.is_head);
        nextColors = graphModule().buildRefColors(headRef ? headRef.id : null);
        nextRepoRefNames = refs
          .map((ref) => ref.name)
          .filter((name) => typeof name === "string" && name.length > 0);
      }
    } catch {
      if (signal.aborted || requestGeneration !== historyGeneration || state !== requestState) {
        return;
      }
      nextColors = graphModule().buildRefColors(null);
    }
    const prevCompactLabels = compactNavRefCache?.labels ?? null;
    repoRefNames = nextRepoRefNames;
    compactNavRefCache = null;
    let changed = applyRefColors(nextColors);
    if (!changed && prevCompactLabels !== null) {
      const nextCompactLabels = compactNavRefLabels();
      if (nextCompactLabels === null || !refColorsEqual(prevCompactLabels, nextCompactLabels)) {
        refColorsVersion += 1;
        rowDataVersion += 1;
        changed = true;
      }
    }
    if (changed && state.rowCount > 0 && !paintHeld && viewHelpersReady) {
      renderVirtualRows(true);
    }
  }

  /**
   * Validate and translate the server checkpoint. A session page without one
   * cannot be replayed exactly, so it invalidates the session instead of
   * drawing a plausible graph from empty lanes.
   *
   * @param {Partial<MetabrowserGitLogPage>} wirePage
   * @param {number} pageNumber
   * @returns {MetabrowserGitGraphCheckpoint}
   */
  function checkpointFromWire(wirePage, pageNumber) {
    const checkpoint = wirePage.graph_checkpoint;
    if (!checkpoint) {
      throw new Error(`Git history page ${pageNumber} omitted its graph checkpoint`);
    }
    const fingerprint = wirePage.scope_fingerprint ?? "";
    if (
      !fingerprint ||
      checkpoint.version !== 1 ||
      checkpoint.scope_fingerprint !== fingerprint ||
      checkpoint.head_revision !== state.headRevision ||
      !Number.isSafeInteger(checkpoint.color_index) ||
      !Array.isArray(checkpoint.prior_swimlanes) ||
      checkpoint.prior_swimlanes.some(
        (lane) =>
          !lane || typeof lane.id !== "string" || typeof lane.color !== "string" || !lane.color,
      )
    ) {
      throw new Error(`Git history page ${pageNumber} has an invalid graph checkpoint`);
    }
    return {
      version: 1,
      priorSwimlanes: checkpoint.prior_swimlanes.map((lane) => ({ ...lane })),
      colorIndex: checkpoint.color_index,
      headRevision: checkpoint.head_revision,
      scopeFingerprint: checkpoint.scope_fingerprint,
    };
  }

  /**
   * Store a sequential or replayed page. Only a newly discovered tail page
   * extends logical height; replay replaces one cache entry in place.
   *
   * @param {MetabrowserGitCommit[]} commits
   * @param {string | null} cursor
   * @param {MetabrowserGitLogPage} wirePage
   * @returns {void}
   */
  function appendPage(commits, cursor, wirePage) {
    if (wirePage.page === undefined) {
      throw new Error("Git history session page omitted its page number");
    }
    const pageNumber = wirePage.page;
    if (pageNumber > state.nextPageNumber) {
      throw new Error(
        `Expected Git history page at most ${state.nextPageNumber}, received ${pageNumber}`,
      );
    }
    const fingerprint = wirePage.scope_fingerprint ?? state.scopeFingerprint;
    if (state.scopeFingerprint && fingerprint !== state.scopeFingerprint) {
      throw new Error("Git history scope changed while storing a page");
    }
    const checkpoint = checkpointFromWire(wirePage, pageNumber);
    if (typeof wirePage.page_cursor === "string" && wirePage.page_cursor) {
      state.cursorByPage.set(pageNumber, wirePage.page_cursor);
    }
    const startOrdinal = pageNumber * LOG_LIMIT;
    state.pageCache.put({
      page: pageNumber,
      startOrdinal,
      commits,
      checkpoint,
      pageCursor: wirePage.page_cursor ?? `loaded-page-${pageNumber}`,
      nextCursor: cursor,
      previousCursor: wirePage.previous_cursor ?? null,
    });
    updatePageCompactHeights(state, pageNumber);
    state.scopeFingerprint = fingerprint;
    let addedRefName = false;
    for (const commit of commits) {
      for (const ref of commit.refs || []) {
        if (ref.name && !state.loadedRefNames.has(ref.name)) {
          state.loadedRefNames.add(ref.name);
          addedRefName = true;
        }
      }
    }
    if (addedRefName) {
      const prevCompactLabels = compactNavRefCache?.labels ?? null;
      compactNavRefCache = null;
      if (prevCompactLabels !== null) {
        const nextCompactLabels = compactNavRefLabels();
        if (
          nextCompactLabels === null ||
          Array.from(prevCompactLabels.entries()).some(
            ([name, label]) => nextCompactLabels.get(name) !== label,
          )
        ) {
          refColorsVersion += 1;
        }
      }
    }
    adoptRowRefs(commits);
    if (!refreshing && !recoveringSession) {
      void revalidateMountedSummary();
    }

    if (pageNumber === state.nextPageNumber) {
      state.rowCount = startOrdinal + commits.length;
      state.virtualWindow.setRowCount(state.rowCount);
      state.nextPageNumber = pageNumber + 1;
      state.cursor = cursor;
      state.endReached = cursor === null;
    }
    rowDataVersion += 1;
  }

  /**
   * @param {string | null} cursor
   * @param {number} expectedPage
   * @param {{initial?: boolean, background?: boolean}} [options]
   * @returns {Promise<boolean>}
   */
  async function loadPage(cursor, expectedPage, options = {}) {
    if (state.loading || (!options.initial && !cursor)) {
      return false;
    }
    state.loading = true;
    state.loadingPage = expectedPage;
    state.failed = false;
    state.failedPage = null;
    state.retryStaleRefresh = false;
    const canPaint = () => !options.background || (viewHelpersReady && panelInFront());
    if (canPaint()) {
      renderPanel();
    }
    const requestGeneration = historyGeneration;
    const requestState = state;
    let recoverSession = false;
    let staleRefresh = false;
    let loaded = false;
    try {
      /** @type {Record<string, string>} */
      const params = { limit: String(LOG_LIMIT) };
      if (!options.initial && cursor) {
        params.cursor = cursor;
      }
      const response = await apiFetch("/api/git/log", params, {
        signal: historyAbortController.signal,
      });
      if (requestGeneration !== historyGeneration || state !== requestState) {
        return false;
      }
      if (!response.ok) {
        const failure = historyWindowModule().classifyPageFailure({
          status: response.status,
          code: await errorCode(response),
          initial: Boolean(options.initial),
        });
        if (requestGeneration !== historyGeneration || state !== requestState) {
          return false;
        }
        recoverSession = failure === "recover";
        if (failure === "stale") {
          // The refs moved, and a replace ref or a graft among them changes a commit's
          // first parent, so a kept comparison may no longer be the answer.
          clearComparisonCache();
          if (!refreshing && staleAutoRefreshes < MAX_STALE_AUTO_REFRESHES) {
            staleRefresh = true;
            staleAutoRefreshes += 1;
          } else {
            state.retryStaleRefresh = true;
          }
        }
        throw new Error(`HTTP ${response.status}`);
      }
      const page = /** @type {MetabrowserGitLogPage} */ (await response.json());
      if (!page.is_repo) {
        teardown();
        return false;
      }
      if (page.page !== undefined && page.page !== expectedPage) {
        recoverSession = !options.initial;
        throw new Error(`Expected Git history page ${expectedPage}, received ${page.page}`);
      }
      try {
        const commits = page.commits || [];
        if (page.page === undefined && commits.length === 0 && page.cursor == null) {
          state.cursor = null;
          state.endReached = true;
          state.virtualWindow.setRowCount(0);
          rowDataVersion += 1;
        } else {
          appendPage(commits, page.cursor ?? null, page);
        }
      } catch (error) {
        // A malformed continuation invalidates an established walk, but an
        // invalid first page has no older session to recover. Keep that first
        // failure visible so reopening or Refresh can retry from scratch.
        recoverSession = !options.initial;
        throw error;
      }
      state.retryCursor = null;
      state.retryInitial = false;
      state.retryStaleRefresh = false;
      if (!refreshing && (!options.initial || state.endReached)) {
        staleAutoRefreshes = 0;
        staleRecoveryPlace = null;
      }
      loaded = true;
    } catch {
      if (
        requestGeneration === historyGeneration &&
        state === requestState &&
        !recoverSession &&
        !staleRefresh
      ) {
        state.failed = true;
        state.failedPage = expectedPage;
        state.retryCursor = cursor;
        state.retryInitial = Boolean(options.initial);
        rowDataVersion += 1;
      }
    } finally {
      if (requestGeneration === historyGeneration && state === requestState) {
        state.loading = false;
        state.loadingPage = null;
        if (!recoverSession && !staleRefresh && canPaint()) {
          renderPanel();
          selectNewestWhenReady();
        }
      }
    }
    if (recoverSession && requestGeneration === historyGeneration && state === requestState) {
      await recoverHistorySession();
    } else if (staleRefresh && requestGeneration === historyGeneration && state === requestState) {
      await refreshHistory({
        inPlace: true,
        selectedId: state.selectedId,
        supersede: true,
        _stale: true,
      });
    } else if (
      loaded &&
      expectedPage === 0 &&
      !options.background &&
      requestGeneration === historyGeneration &&
      state === requestState
    ) {
      scheduleTopCommitsWarmup(requestGeneration);
    }
    return loaded;
  }

  /** @param {boolean} initial @returns {Promise<boolean>} */
  async function loadNextPage(initial) {
    if (!initial && (!state.cursor || state.endReached)) {
      return false;
    }
    return loadPage(initial ? null : state.cursor, state.nextPageNumber, { initial });
  }

  /**
   * Name the request that makes progress toward mounting target. A page
   * visited in this session replays in one request — the server seeks
   * its spool frame directly through the retained page cursor — so only
   * an unvisited page beyond the walk frontier steps one page at a time.
   *
   * @param {number} targetPage
   * @returns {{cursor: string, page: number} | null}
   */
  function replayStep(targetPage) {
    const direct = state.cursorByPage.get(targetPage);
    if (direct) {
      return { cursor: direct, page: targetPage };
    }
    let best = null;
    for (const pageNumber of state.pageCache.keys()) {
      const page = state.pageCache.peek(pageNumber);
      if (!page) {
        continue;
      }
      let candidate = null;
      if (pageNumber < targetPage && page.nextCursor) {
        candidate = { cursor: page.nextCursor, page: pageNumber + 1 };
      } else if (pageNumber > targetPage && page.previousCursor) {
        candidate = { cursor: page.previousCursor, page: pageNumber - 1 };
      }
      if (
        candidate &&
        (!best || Math.abs(candidate.page - targetPage) < Math.abs(best.page - targetPage))
      ) {
        best = candidate;
      }
    }
    return best;
  }

  /** @param {number} targetPage @returns {Promise<boolean>} */
  async function ensurePageLoaded(targetPage) {
    while (!state.pageCache.peek(targetPage)) {
      const step = replayStep(targetPage);
      if (!step || !(await loadPage(step.cursor, step.page))) {
        return false;
      }
    }
    state.pageCache.get(targetPage);
    return true;
  }

  /** @param {number} start @param {number} end @returns {Promise<void>} */
  async function ensureRangeLoaded(start, end) {
    if (end <= start) {
      return;
    }
    const firstPage = Math.floor(start / LOG_LIMIT);
    const lastPage = Math.floor((end - 1) / LOG_LIMIT);
    for (let page = firstPage; page <= lastPage; page += 1) {
      if (!(await ensurePageLoaded(page))) {
        return;
      }
    }
  }

  /** @param {{start: number, end: number}} range */
  function scheduleRangeLoad(range) {
    wantedRange = { start: range.start, end: range.end };
    if (rangeLoadPromise) {
      return;
    }
    const generation = historyGeneration;
    const loading = (async () => {
      while (wantedRange) {
        if (generation !== historyGeneration) {
          return;
        }
        const target = wantedRange;
        wantedRange = null;
        await ensureRangeLoaded(target.start, target.end);
        if (generation !== historyGeneration) {
          return;
        }
        renderVirtualRows(true);
        if (state.failed) {
          wantedRange = null;
        }
      }
    })();
    rangeLoadPromise = loading;
    void loading.finally(() => {
      if (rangeLoadPromise === loading) {
        rangeLoadPromise = null;
      }
    });
  }

  /**
   * Expand only cached commits intersecting a mounted logical range. Each
   * page starts from its stored graph checkpoint, so an evicted earlier page
   * is not required to draw it.
   *
   * @param {number} start
   * @param {number} end
   * @returns {Array<{ordinal: number, row: MetabrowserGitGraphRow}>}
   */
  function rowsForRange(start, end) {
    /** @type {Array<{ordinal: number, row: MetabrowserGitGraphRow}>} */
    const mounted = [];
    const pages = state.pageCache
      .keys()
      .map((pageNumber) => state.pageCache.peek(pageNumber))
      .filter((page) => page !== null)
      .sort((left, right) => left.startOrdinal - right.startOrdinal);
    for (const page of pages) {
      const pageEnd = page.startOrdinal + page.commits.length;
      if (pageEnd <= start || page.startOrdinal >= end) {
        continue;
      }
      state.pageCache.get(page.page);
      const localStart = Math.max(0, start - page.startOrdinal);
      const localEnd = Math.min(page.commits.length, end - page.startOrdinal);
      const result = graphModule().computeSwimlanes(page.commits, {
        priorSwimlanes: page.checkpoint.priorSwimlanes,
        colorIndex: page.checkpoint.colorIndex,
        headRevision: page.checkpoint.headRevision,
        refColors,
        rowStart: localStart,
        rowEnd: localEnd,
      });
      for (let index = 0; index < result.rows.length; index += 1) {
        const row = result.rows[index];
        if (row) {
          mounted.push({ ordinal: page.startOrdinal + localStart + index, row });
        }
      }
    }
    return mounted;
  }

  /**
   * A comparable key for a commit's refs: the same refs give the same key.
   *
   * @param {MetabrowserGitRef[] | undefined} refs
   * @returns {string}
   */
  function refsKey(refs) {
    return JSON.stringify(refs ?? []);
  }

  /**
   * Take the refs of rows the current history session just served.
   *
   * The history page is the session's word on a commit's refs, so a cached detail of the
   * same commit takes them, which is what its tooltip and summary draw, and the summary on
   * screen for it replaces its refs in place. The rest of the detail, and the diff mounted
   * under the summary, are left alone: recovery neither refetches nor redraws them.
   *
   * @param {MetabrowserGitCommit[]} commits
   * @returns {void}
   */
  function adoptRowRefs(commits) {
    for (const row of commits) {
      const cached = detailCache.get(row.id);
      if (cached) {
        let confirmed = cached;
        if (refsKey(cached.commit.refs) !== refsKey(row.refs)) {
          const { refs: _stale, ...rest } = cached.commit;
          confirmed = { ...cached, commit: row.refs?.length ? { ...rest, refs: row.refs } : rest };
          // Map.set on a key it has keeps the key's place in the eviction order.
          detailCache.set(row.id, confirmed);
        }
        refsReadIn.set(confirmed, historyGeneration);
      }
      if (mountedSummary?.revision === row.id) {
        applySummaryRefs(mountedSummary, row.refs, historyGeneration);
      }
    }
  }

  /**
   * Put a commit's current refs in the summary on screen for it, replacing only its refs
   * group. A summary no longer on screen is released instead.
   *
   * @param {MountedSummary} mounted
   * @param {MetabrowserGitRef[] | undefined} refs
   * @param {number} generation The session the refs were confirmed in.
   * @returns {void}
   */
  function applySummaryRefs(mounted, refs, generation) {
    if (!mounted.identity.isConnected) {
      releaseMountedSummary(mounted);
      return;
    }
    const key = refsKey(refs);
    if (mounted.refs !== key) {
      mounted.identity.querySelector(".git-commit-refs")?.remove();
      if (refs?.length) {
        const group = document.createElement("span");
        group.className = "git-commit-refs";
        group.innerHTML = renderRefBadges(refs, "inline", "standard");
        mounted.identity.append(group);
      }
      mounted.refs = key;
    }
    mounted.generation = generation;
  }

  /**
   * Confirm the refs of the summary on screen in the current session. Its row, when the
   * session serves it, does that; a summary whose row the session has not served, as a
   * commit past recovery's replay depth or off a refreshed first page, or one staged in
   * an older session, reads its commit again and takes only the refs.
   *
   * Refs from an older session are never shown: the summary drops them before it reads,
   * and a read that fails or is not of this session leaves it with none, still
   * unconfirmed, so the next page that arrives or the next showing of the panel tries
   * again.
   *
   * @returns {Promise<void>}
   */
  function revalidateMountedSummary() {
    const mounted = mountedSummary;
    if (!mounted || mounted.generation === historyGeneration) {
      return Promise.resolve();
    }
    if (!mounted.identity.isConnected) {
      releaseMountedSummary(mounted);
      return Promise.resolve();
    }
    dropSummaryRefs(mounted);
    return confirmSummaryRefs(mounted.token, mounted.revision, historyGeneration);
  }

  /**
   * Take the refs group out of a summary whose refs are not confirmed in this session.
   *
   * @param {MountedSummary} mounted
   * @returns {void}
   */
  function dropSummaryRefs(mounted) {
    mounted.identity.querySelector(".git-commit-refs")?.remove();
    mounted.refs = "";
  }

  /**
   * Read a commit and give its refs to the summary on screen, if that is still the mount
   * *token* names and the session is still *generation*. It holds no DOM while it waits,
   * so a summary disposed meanwhile is not kept alive by a slow or stalled read.
   *
   * @param {number} token
   * @param {string} revision
   * @param {number} generation
   * @returns {Promise<void>}
   */
  async function confirmSummaryRefs(token, revision, generation) {
    const detail = await fetchCommitDetail(revision);
    const mounted = mountedSummary;
    if (
      mounted?.token === token &&
      detail &&
      generation === historyGeneration &&
      refsReadIn.get(detail) === generation
    ) {
      applySummaryRefs(mounted, detail.commit.refs, generation);
    }
  }

  /**
   * Let go of the summary on screen. With *mounted*, only if it is still that one, so a
   * retired view never releases the summary that replaced it.
   *
   * @param {MountedSummary | null} [mounted]
   * @returns {void}
   */
  function releaseMountedSummary(mounted = mountedSummary) {
    if (mountedSummary === mounted) {
      mountedSummary = null;
    }
  }

  /**
   * Fetch one commit's detail, through a bounded cache.
   *
   * The cache is what makes hovering a row and then clicking it a single
   * request: both surfaces read the same payload.
   *
   * @param {string} revision
   * @param {AbortSignal | undefined} [signal]
   * @returns {Promise<MetabrowserGitCommitDetail | null>}
   */
  async function fetchCommitDetail(revision, signal) {
    const cached = detailCache.get(revision);
    if (cached && refsReadIn.get(cached) === historyGeneration) {
      return cached;
    }
    if (cached) {
      // Read in an older session: its refs may have moved since.
      detailCache.delete(revision);
    }
    const existing = detailInFlight.get(revision);
    if (existing) {
      return existing;
    }
    const generation = historyGeneration;
    const request = measureAsync(
      "gitRevision:detailData",
      async () => {
        try {
          const response = await apiFetch(`/api/git/commit/${revision}`, undefined, { signal });
          if (!response.ok) {
            const code = await errorCode(response);
            if (response.status === 404 && code === "commit_not_found") {
              if (missingRevisions.size >= DETAIL_CACHE_SIZE) {
                missingRevisions.clear();
              }
              missingRevisions.add(revision);
            } else if (response.status === 400 && code === "revision_not_full") {
              refusedRevision = revision;
            }
            return null;
          }
          const detail = await response.json();
          if (!detail?.is_repo) {
            return null;
          }
          missingRevisions.delete(revision);
          refsReadIn.set(detail, generation);
          // A request that outlived its session answers its caller, who checks the
          // generation, but does not put refs that may have moved into the cache.
          if (generation !== historyGeneration) {
            return detail;
          }
          // Insertion-ordered eviction: Map preserves insertion order, so
          // the first key is the oldest entry.
          if (detailCache.size >= DETAIL_CACHE_SIZE) {
            const oldest = detailCache.keys().next();
            if (!oldest.done) {
              detailCache.delete(oldest.value);
            }
          }
          detailCache.set(revision, detail);
          return detail;
        } catch {
          return null;
        }
      },
      { revision },
    );
    detailInFlight.set(revision, request);
    try {
      return await request;
    } finally {
      if (detailInFlight.get(revision) === request) {
        detailInFlight.delete(revision);
      }
    }
  }

  // ── A commit as another surface names it ───────────────────
  //
  // A link to a commit elsewhere on the page, in a rendered document or a pull request's
  // text, shows a card of the commit when the pointer rests on it
  // (static/link-preview-providers.js). The card reads the commit here, from the panel's own
  // detail cache and missing set, so a rest on the link, a hover on the commit's row, and a
  // click on either share one request, and a commit the repository lacks is asked for once.

  /** What `commitSummary` answers for a commit the server said the repository lacks. */
  const MISSING_COMMIT = Object.freeze({
    subject: null,
    author: null,
    committedAt: null,
    missing: true,
  });

  /**
   * A commit's subject, author, and commit time, or that the repository lacks it.
   *
   * It answers from the detail cache, from a read already on its way, or with one
   * `GET /api/git/commit/<id>`, which the panel then keeps for the commit's row and page. A
   * kept detail from an earlier history session serves too: only its refs can have moved,
   * and the summary names none. A commit the server answered `commit_not_found` for answers
   * missing with no request, until the panel's Refresh or a fetch clears that answer. Only a
   * full commit ID is read, as it names the same commit later; any other revision, a read
   * that fails, and a root that is not a repository answer null, and a read that fails is
   * read again the next time. Nothing here fetches from origin: offering that is a commit
   * page's (`openMissingCommit`), never a card's.
   *
   * @param {string} revision
   * @returns {Promise<MetabrowserGitCommitSummary | null>}
   */
  async function commitSummary(revision) {
    const kept = keptCommitSummary(revision);
    if (kept !== null || !FULL_COMMIT_ID.test(revision)) {
      return kept;
    }
    const detail = await fetchCommitDetail(revision);
    if (detail === null) {
      return missingRevisions.has(revision) ? MISSING_COMMIT : null;
    }
    return summaryOf(detail);
  }

  /**
   * What `commitSummary` answers for *revision* from what the panel holds now, with no read:
   * its kept detail, or that the server said the repository lacks it, and null otherwise.
   * A card shows it as the pointer arrives (static/link-preview-providers.js), so what the
   * panel keeps, and clears, is what the card says.
   *
   * @param {string} revision
   * @returns {MetabrowserGitCommitSummary | null}
   */
  function keptCommitSummary(revision) {
    if (!FULL_COMMIT_ID.test(revision)) {
      return null;
    }
    if (missingRevisions.has(revision)) {
      return MISSING_COMMIT;
    }
    const detail = detailCache.get(revision);
    return detail === undefined ? null : summaryOf(detail);
  }

  /**
   * @param {MetabrowserGitCommitDetail} detail
   * @returns {MetabrowserGitCommitSummary}
   */
  function summaryOf(detail) {
    const { subject, committed_at: committedAt } = detail.commit;
    return {
      subject,
      author: resolveCommitAuthor(detail.commit).name || null,
      committedAt: Number.isFinite(committedAt) && committedAt > 0 ? committedAt : null,
      missing: false,
    };
  }

  // ── Commit bodies as Markdown ──────────────────────────────

  /**
   * A commit body's Markdown, from `GET /api/git/commit-markdown/{revision}`
   * (src/metabrowser/git/message.py), as a pull request's description takes it from its own
   * route: KPress's render, reduced to the inert allowlist on the server, and here again by
   * static/inert-html.js, which builds the nodes the page inserts; the trailers as written,
   * a block of their own lines; the base the body's links resolve against; and what its
   * links into the served repository open, the resolver `metabrowser.loadRepositoryLinks()`
   * answered while the body was prepared, or null. Or the message stays as written, with the
   * sentence that says why when one is owed.
   *
   * @typedef {{kind: "rendered", html: string, trailers: string, linkBase: string,
   *   links: MetabrowserRepositoryLinksRuntime | null}
   *   | {kind: "plain", note: string | null}} CommitBodyOutcome
   */

  // Bodies whose outcome cannot change while the page is open, by commit ID, bounded as the
  // detail cache is: a render, and a body too long to render. A refusal the renderer may
  // not repeat, and a request that failed, are asked again on the next visit.
  /** @type {Map<string, CommitBodyOutcome>} */
  const bodyCache = new Map();
  // Requests on their way, each marked when a hover's preparation made it rather than a
  // reader's request (`prepareRevision`).
  /** @type {Map<string, {request: Promise<CommitBodyOutcome>, speculative: boolean}>} */
  const bodyInFlight = new Map();
  // Commit sizes, by commit ID, bounded as the detail cache is: a size names immutable
  // commits, so an answer is kept for the page (`GET /api/git/commit-size`, git/change_size.py).
  // A request that failed is not kept and is asked again on the next visit.
  /** @type {Map<string, MetabrowserGitChangeSize>} */
  const sizeCache = new Map();
  /** @type {Map<string, Promise<MetabrowserGitChangeSize | null>>} */
  const sizeInFlight = new Map();

  /**
   * A commit's size, asked once however many callers want it, and kept.
   *
   * @param {string} revision A full commit ID.
   * @returns {Promise<MetabrowserGitChangeSize | null>}
   */
  function fetchCommitSize(revision) {
    const kept = sizeCache.get(revision);
    if (kept) {
      return Promise.resolve(kept);
    }
    const existing = sizeInFlight.get(revision);
    if (existing) {
      return existing;
    }
    const request = (async () => {
      try {
        const response = await apiFetch(`/api/git/commit-size/${revision}`);
        /** @type {{is_repo?: boolean, size?: MetabrowserGitChangeSize} | null} */
        const body = await response.json().catch(() => null);
        const size = response.ok && body?.is_repo === true ? (body.size ?? null) : null;
        if (size !== null) {
          if (sizeCache.size >= DETAIL_CACHE_SIZE) {
            const oldest = sizeCache.keys().next();
            if (!oldest.done) {
              sizeCache.delete(oldest.value);
            }
          }
          sizeCache.set(revision, size);
        }
        return size;
      } catch {
        return null;
      } finally {
        sizeInFlight.delete(revision);
      }
    })();
    sizeInFlight.set(revision, request);
    return request;
  }

  /**
   * Put the commit's size on its page's size line once it is known; the file count is there
   * from the first paint, so nothing moves but the line's end.
   *
   * @param {ParentNode} root The stage or the page that holds the summary.
   * @param {MetabrowserGitCommitDetail} detail
   * @returns {Promise<void>}
   */
  function placeCommitSize(root, detail) {
    if (sizeCache.has(detail.commit.id) || root.querySelector(".git-commit-size") === null) {
      return Promise.resolve();
    }
    return fetchCommitSize(detail.commit.id).then((size) => {
      const line = root.querySelector(".git-commit-size");
      if (size !== null && line instanceof HTMLElement && line.isConnected !== false) {
        line.innerHTML = commitSizeLineHtml(detail.stats, size);
      }
    });
  }
  // KPress's stylesheets, loaded once for every body, as a pull request's page loads them
  // once for its texts. A load that failed is tried again by the next body.
  /** @type {Promise<void> | null} */
  let bodyStyles = null;

  /**
   * What the notice under a body shown as written says, from the route's refusal, or null
   * when the answer says nothing a reader needs, such as a request that never arrived.
   * The words of a pull request's text notices (`refusedTextNote` in
   * builtin_plugins/github/pull-page.js), said of a message.
   *
   * @param {Record<string, any> | null} body
   * @returns {string | null}
   */
  function commitBodyNote(body) {
    // The bound and the deadline are the answer's (`max_bytes`, `deadline_ms`), for an
    // agent; the note says what the reader sees (docs/design-system-messages.md).
    switch (typeof body?.code === "string" ? body.code : null) {
      case "body_too_large":
        return "This message is too long to render, so it is shown as written.";
      case "render_deadline":
        return "This message took too long to render, so it is shown as written.";
      case "renderer_exited":
      case "render_failed":
        return "This message could not be rendered, so it is shown as written.";
      case "renderer_unavailable":
      case "renderer_busy":
        return "This message could not be rendered, so it is shown as written. Reload the page to try again.";
      default:
        return null;
    }
  }

  /**
   * One commit body's outcome, asked once however many callers want it, and kept when it
   * cannot change. A render is answered only once the allowlist and KPress's stylesheets
   * have loaded, so a caller can insert it at once.
   *
   * A reader's request joins a hover's prefetch on its way, but not an outcome of it that
   * is not kept: a busy or stopped renderer, or a request that failed, answered the hover,
   * and the reader's own request is made when it does.
   *
   * @param {string} revision A full commit ID.
   * @param {boolean} [speculative] Whether a hover's preparation asks, not a reader.
   * @returns {Promise<CommitBodyOutcome>}
   */
  function fetchCommitBody(revision, speculative = false) {
    const kept = bodyCache.get(revision);
    if (kept) {
      return Promise.resolve(kept);
    }
    const existing = bodyInFlight.get(revision);
    if (existing?.speculative && !speculative) {
      // The prefetch leaves the requests on their way before this runs, so a body it did
      // not keep is asked for again.
      return existing.request.then(() => bodyCache.get(revision) ?? fetchCommitBody(revision));
    }
    if (existing) {
      return existing.request;
    }
    const request = measureAsync(
      "gitRevision:bodyMarkdown",
      async () => {
        /** @type {CommitBodyOutcome} */
        let outcome;
        let durable = false;
        try {
          const response = await apiFetch(`/api/git/commit-markdown/${revision}`);
          /** @type {Record<string, any> | null} */
          const body = await response.json().catch(() => null);
          if (response.ok && body?.is_repo === true && typeof body.html === "string") {
            outcome = await insertableBody(body);
            durable = outcome.kind === "rendered";
          } else {
            outcome = { kind: "plain", note: commitBodyNote(body) };
            durable = body?.code === "body_too_large";
          }
        } catch {
          outcome = { kind: "plain", note: null };
        }
        if (durable) {
          if (bodyCache.size >= DETAIL_CACHE_SIZE) {
            const oldest = bodyCache.keys().next();
            if (!oldest.done) {
              bodyCache.delete(oldest.value);
            }
          }
          bodyCache.set(revision, outcome);
        }
        return outcome;
      },
      { revision },
    );
    bodyInFlight.set(revision, { request, speculative });
    void request.finally(() => {
      if (bodyInFlight.get(revision)?.request === request) {
        bodyInFlight.delete(revision);
      }
    });
    return request;
  }

  /**
   * A render the page can insert now: the allowlist loaded, and KPress's stylesheets when
   * there is prose to set. Plain, with no notice, when either cannot load, as a pull
   * request's text stays plain then.
   *
   * @param {Record<string, any>} body The route's answer.
   * @returns {Promise<CommitBodyOutcome>}
   */
  async function insertableBody(body) {
    const pluginSdk = sdk();
    /** @type {MetabrowserRepositoryLinksRuntime | null} */
    let links = null;
    try {
      [, links] = await Promise.all([
        pluginSdk.ensureAsset("inert-html"),
        // What the body's links open (static/repository-links.js); without it they stay the
        // github.com links they are. A page with no repository identity asks for no
        // resolver, which it would answer with none.
        pluginSdk.repository ? pluginSdk.loadRepositoryLinks() : null,
        body.html !== "" && typeof pluginSdk.loadKpressAssets !== "function"
          ? pluginSdk.ensureAsset("sdk-views")
          : null,
      ]);
      if (body.html !== "") {
        bodyStyles ??= pluginSdk.loadKpressAssets(body.assets);
        await bodyStyles.catch((/** @type {unknown} */ error) => {
          bodyStyles = null;
          throw error;
        });
      }
    } catch (error) {
      console.warn("metabrowser git: a commit body's Markdown could not be shown", error);
      return { kind: "plain", note: null };
    }
    if (!window.MetabrowserInertHtml) {
      return { kind: "plain", note: null };
    }
    return {
      kind: "rendered",
      html: body.html,
      trailers: typeof body.trailers === "string" ? body.trailers : "",
      linkBase: typeof body.link_base === "string" ? body.link_base : "about:blank",
      links,
    };
  }

  /**
   * Show a commit's body as Markdown in the summary *root* holds: at once when its render is
   * kept, and otherwise when it comes, the message as written held out of sight meanwhile,
   * so the body's first sight is its Markdown, as a pull request's description's is
   * (mb-d59o). A body that will not render shows as written.
   *
   * @param {ParentNode} root
   * @param {MetabrowserGitCommitDetail} detail
   * @returns {Promise<void>} Settles once the body shows, as Markdown or as written.
   */
  function placeCommitBody(root, detail) {
    const box = root.querySelector(".git-commit-body");
    const plain = box?.querySelector(".git-commit-body-plain");
    if (!(box instanceof HTMLElement) || !(plain instanceof HTMLElement) || !detail.body) {
      return Promise.resolve();
    }
    const kept = bodyCache.get(detail.commit.id);
    if (kept) {
      showCommitBody(box, kept);
      return Promise.resolve();
    }
    plain.classList.add("git-commit-body-plain-pending");
    return fetchCommitBody(detail.commit.id).then((outcome) => showCommitBody(box, outcome));
  }

  /**
   * Put *outcome* in a body's *box*, in place of the message as written: the Markdown in a
   * KPress article, as a pull request's page sets a description (`kpressHost` in
   * builtin_plugins/github/pull-page.js), then the trailers, one block of their lines. A
   * body shown as written is shown, with its notice.
   *
   * @param {HTMLElement} box `.git-commit-body`
   * @param {CommitBodyOutcome} outcome
   */
  function showCommitBody(box, outcome) {
    const plain = box.querySelector(".git-commit-body-plain");
    if (!(plain instanceof HTMLElement)) {
      return;
    }
    const inert = window.MetabrowserInertHtml;
    /** @type {HTMLElement[]} */
    const parts = [];
    if (outcome.kind === "rendered" && inert) {
      if (outcome.html !== "") {
        parts.push(commitKpressHost(inert, outcome.html, outcome.linkBase, outcome.links));
      }
      if (outcome.trailers !== "") {
        const trailers = document.createElement("div");
        trailers.className = "git-commit-trailers";
        trailers.textContent = outcome.trailers;
        parts.push(trailers);
      }
    }
    if (parts.length > 0) {
      plain.replaceWith(...parts);
      return;
    }
    plain.classList.remove("git-commit-body-plain-pending");
    const note = outcome.kind === "plain" ? outcome.note : null;
    if (note !== null && !box.querySelector(".git-commit-body-notice")) {
      const notice = document.createElement("div");
      notice.className = "notice git-commit-body-notice";
      notice.dataset.severity = "warning";
      notice.setAttribute("role", "status");
      notice.textContent = note;
      box.append(notice);
    }
  }

  /**
   * A body's sanitized nodes in a KPress article, as a pull request's page builds one for a
   * description: the page's own article and classes, KPress's stylesheets setting the type,
   * each link into the served repository opening its page here (static/repository-links.js),
   * and each other kept link decorated as an outside link. A relative reference has no
   * address, as on github.com, where a commit's message is not Markdown.
   *
   * @param {MetabrowserInertHtmlRuntime} inert
   * @param {string} html The route's hardened HTML.
   * @param {string} linkBase What the server resolved the body's links against.
   * @param {MetabrowserRepositoryLinksRuntime | null} links What its links open, or null.
   * @returns {HTMLElement}
   */
  function commitKpressHost(inert, html, linkBase, links) {
    const article = document.createElement("article");
    article.className = "kpress kpress-inert";
    article.append(inert.kpressProse(inert.sanitizeHtml(html, linkBase), document));
    linkCommitProse(article, links, !window.MetabrowserSourcePinGuard?.hasChanged());
    const host = document.createElement("div");
    host.className = "metabrowser-kpress-host";
    host.append(article);
    return host;
  }

  /**
   * The commit bodies whose links have link cards (`linkCommitProse`), until their page goes.
   *
   * @type {Set<Element>}
   */
  const linkedBodies = new Set();

  /** @returns {string} */
  function gitSurfaceScope() {
    return window.MetabrowserSurfaceStore?.fileSurfaceScope?.() ?? "";
  }

  /** @param {string} fullSha @returns {string} */
  function gitSurfaceKey(fullSha) {
    return `git:${gitSurfaceScope()}:${fullSha}`;
  }

  /** @returns {"active" | "inert"} */
  function gitTrustMode() {
    return (
      window.MetabrowserSurfaceStore?.currentTrustMode?.() ??
      (window.METABROWSER_SETTINGS?.CAPABILITIES?.active_content === true ? "active" : "inert")
    );
  }

  /**
   * Return the shared `MetabrowserSurfaceStore` only when `#preview-pane` exists in
   * the document, keeping legacy browserless test harnesses untouched.
   *
   * @returns {MetabrowserSurfaceStore | null}
   */
  function gitSurfaceStore() {
    if (
      typeof document?.getElementById !== "function" ||
      !document.getElementById("preview-pane")
    ) {
      return null;
    }
    return window.MetabrowserSurfaceStore?.shell?.() ?? null;
  }

  /**
   * True when the rendered commit stage contains document-global heading IDs or
   * SVG/Mermaid IDs that require Tier 2 detachment on suspend to avoid collisions.
   *
   * @param {Element} stage
   * @returns {boolean}
   */
  function commitHasGlobalIds(stage) {
    return Boolean(
      stage.querySelector(".kpress-prose [id], .diff-markdown [id], svg [id], .mermaid"),
    );
  }

  /**
   * Evict retained `"git"` surfaces from `MetabrowserSurfaceStore`.
   *
   * @param {{keepActive?: boolean}} [options]
   */
  function evictGitSurfaces(options = {}) {
    const store = gitSurfaceStore();
    if (!store) {
      return;
    }
    const active = options.keepActive === true ? store.active() : null;
    store.evict((entry) => entry.tab === "git" && entry !== active);
  }

  /**
   * True when `node` lives inside a non-disposed `git:` surface host managed by
   * `MetabrowserSurfaceStore` (active, Tier 1 connected-hidden, or Tier 2 detached).
   *
   * @param {Element} node
   * @returns {boolean}
   */
  function isInRetainedGitSurface(node) {
    /** @type {Node | null | undefined} */
    let current = node.parentElement ?? node.parentNode;
    while (current) {
      const el = /** @type {HTMLElement} */ (current);
      const key = el.dataset?.surfaceKey;
      if (typeof key === "string" && key.startsWith("git:")) {
        return el.dataset?.surfaceDisposed !== "true";
      }
      current = el.parentElement ?? el.parentNode;
    }
    return false;
  }

  /**
   * Dispose link cards only for commit bodies inside `root`.
   *
   * @param {Element} root
   */
  function unlinkCommitBodiesIn(root) {
    for (const article of Array.from(linkedBodies)) {
      if (root.contains(article)) {
        sdk()?.disposePreviews(article);
        linkedBodies.delete(article);
      }
    }
  }

  /**
   * Put away the link cards of every unmanaged commit body but those in *keep*, and the one
   * up on any of their links, preserving bodies inside retained `git:` surface hosts until
   * those entries dispose.
   *
   * @param {Element | null} [keep]
   */
  function unlinkCommitBodies(keep = null) {
    for (const article of Array.from(linkedBodies)) {
      if ((keep === null || !keep.contains(article)) && !isInRetainedGitSurface(article)) {
        sdk()?.disposePreviews(article);
        linkedBodies.delete(article);
      }
    }
  }

  /**
   * Make *article*'s links open what *links* says they open, give each its link card,
   * registered with the article, which its page puts away with it (`unlinkCommitBodies`),
   * and mark each outside link. Without a resolver, as on a repository with no GitHub
   * identity, every link is the one the message wrote, and each to another site has the
   * card that says where it goes; one into the repository on github.com is such a link.
   *
   * @param {Element} article
   * @param {MetabrowserRepositoryLinksRuntime | null} links
   * @param {boolean} views
   */
  function linkCommitProse(article, links, views) {
    const pluginSdk = sdk();
    if (pluginSdk && links) {
      links.enhance(article, pluginSdk, { views });
    } else if (pluginSdk) {
      for (const anchor of article.querySelectorAll("a[href]")) {
        pluginSdk.previewLink(article, anchor, {
          kind: "external",
          url: anchor.getAttribute("href") ?? "",
        });
      }
    }
    if (pluginSdk) {
      linkedBodies.add(article);
    }
    for (const anchor of article.querySelectorAll("a[href]")) {
      if (anchor instanceof HTMLElement) {
        pluginSdk?.decorateExternalLink?.(anchor);
      }
    }
  }

  window.addEventListener?.(
    "metabrowser:pin-changed",
    () => {
      void sdk()
        ?.loadRepositoryLinks?.()
        .then((links) => {
          if (links) {
            for (const article of document.querySelectorAll(".git-commit-body .kpress-inert")) {
              linkCommitProse(article, links, false);
            }
          }
        });
    },
    { once: true },
  );

  /**
   * The key a comparison request is kept under, or null when its answer can change.
   *
   * The key is the request's own query, so every option the request sends is part of it;
   * what else the answer depends on, the served repository and the build, is the page's
   * own and does not change while it is open.
   *
   * @param {Record<string, string>} params
   * @returns {string | null}
   */
  function comparisonCacheKey(params) {
    const revision = params.revision;
    if (typeof revision !== "string" || !FULL_COMMIT_ID.test(revision)) {
      return null;
    }
    const names = Object.keys(params).sort();
    return new URLSearchParams(names.map((name) => [name, String(params[name])])).toString();
  }

  /**
   * The kept answer for *key*, marked most recently used, or undefined.
   *
   * @param {string} key
   */
  function keptComparison(key) {
    const kept = comparisonCache.get(key);
    if (kept) {
      comparisonCache.delete(key);
      comparisonCache.set(key, kept);
    }
    return kept;
  }

  /**
   * Keep *raw* under *key*, evicting the least recently used answers past the bound.
   *
   * The bound is on the answer's JSON length in characters; the parsed answer holds 0.97 to
   * 1.66 times that in V8's heap (see settings.py). Measuring it costs 0.45 ms for a 197 KB
   * answer and about 8 ms for a 3.3 MB one, so it runs in a task after the one that hands
   * the answer to the diff (review B of #368, B3).
   *
   * @param {string} key
   * @param {unknown} raw
   */
  function keepComparison(key, raw) {
    let bytes;
    try {
      bytes = JSON.stringify(raw)?.length ?? 0;
    } catch {
      return;
    }
    const previous = comparisonCache.get(key);
    if (previous) {
      comparisonCache.delete(key);
      comparisonCacheBytes -= previous.bytes;
    }
    if (bytes > COMPARISON_ENTRY_BYTES) {
      return;
    }
    comparisonCache.set(key, { raw, bytes });
    comparisonCacheBytes += bytes;
    for (const [oldest, entry] of comparisonCache) {
      if (comparisonCacheBytes <= COMPARISON_CACHE_BYTES) {
        break;
      }
      comparisonCache.delete(oldest);
      comparisonCacheBytes -= entry.bytes;
    }
  }

  function clearComparisonCache() {
    comparisonCache.clear();
    comparisonInFlight.clear();
    comparisonCacheBytes = 0;
    comparisonGeneration += 1;
  }

  function abortError() {
    if (typeof DOMException !== "undefined") {
      return new DOMException("The operation was aborted.", "AbortError");
    }
    const err = new Error("The operation was aborted.");
    err.name = "AbortError";
    return err;
  }

  /**
   * Join a shared in-flight comparison fetch with caller-scoped abort handling.
   * Aborting *signal* rejects only this caller's promise and cancels the shared
   * underlying fetch only when every joined caller has aborted.
   *
   * @param {string} key
   * @param {SharedComparisonFlight} flight
   * @param {AbortSignal | undefined} signal
   * @returns {Promise<unknown>}
   */
  function joinComparisonFlight(key, flight, signal) {
    if (signal?.aborted) {
      return Promise.reject(abortError());
    }
    flight.waiters += 1;
    if (!signal) {
      return flight.promise;
    }
    const longLivedSignal = signal === historyAbortController.signal;
    return new Promise((resolve, reject) => {
      let done = false;
      const onAbort = () => {
        flight.waiters = Math.max(0, flight.waiters - 1);
        if (flight.waiters === 0) {
          if (!flight.settled && comparisonInFlight.get(key) === flight) {
            comparisonInFlight.delete(key);
          }
          flight.controller?.abort();
        }
        if (!done) {
          done = true;
          reject(abortError());
        }
      };
      const releaseLongLived = () => {
        if (longLivedSignal) {
          signal.removeEventListener("abort", onAbort);
          flight.waiters = Math.max(0, flight.waiters - 1);
        }
      };
      signal.addEventListener("abort", onAbort, { once: true });
      flight.promise.then(
        (value) => {
          if (done) {
            return;
          }
          done = true;
          releaseLongLived();
          resolve(value);
        },
        (error) => {
          if (done) {
            return;
          }
          done = true;
          releaseLongLived();
          reject(error);
        },
      );
    });
  }

  /**
   * One revision's comparison: the kept answer, or a request whose answer is kept.
   *
   * A kept answer resolves at once, and the caller's claim checks after each await still
   * decide whether it is shown, exactly as for an answer that arrived over the network.
   *
   * @param {MetabrowserPublicSdk} pluginSdk
   * @param {string} revision
   * @param {AbortSignal | undefined} signal
   * @returns {Promise<unknown>}
   */
  function fetchComparison(pluginSdk, revision, signal) {
    const params = { revision };
    const key = comparisonCacheKey(params);
    const kept = key === null ? undefined : keptComparison(key);
    return measureAsync(
      "gitRevision:comparisonData",
      () => {
        if (kept) {
          return Promise.resolve(kept.raw);
        }
        if (key === null) {
          return pluginSdk.fetchPluginData("diff", "comparison", params, { signal });
        }
        if (signal?.aborted) {
          return Promise.reject(abortError());
        }
        const existing = comparisonInFlight.get(key);
        if (existing) {
          return joinComparisonFlight(key, existing, signal);
        }
        const generation = comparisonGeneration;
        const sharedController =
          typeof AbortController === "undefined" ? null : new AbortController();
        /** @type {SharedComparisonFlight} */
        const flight = {
          promise: Promise.resolve(),
          controller: sharedController,
          waiters: 0,
          settled: false,
        };
        const pending = pluginSdk
          .fetchPluginData("diff", "comparison", params, {
            signal: sharedController?.signal,
          })
          .then(
            (raw) => {
              flight.settled = true;
              // Size and index in the next task so JSON.stringify stays off the delivery
              // frame (review B of #368, B3), while keeping `flight` in `comparisonInFlight`
              // until `keepComparison` populates `comparisonCache` so concurrent callers
              // never observe a window where neither map holds the revision.
              setTimeout(() => {
                if (generation === comparisonGeneration) {
                  keepComparison(key, raw);
                }
                if (comparisonInFlight.get(key) === flight) {
                  comparisonInFlight.delete(key);
                }
              }, 0);
              return raw;
            },
            (error) => {
              flight.settled = true;
              if (comparisonInFlight.get(key) === flight) {
                comparisonInFlight.delete(key);
              }
              throw error;
            },
          );
        void pending.catch(() => {});
        flight.promise = pending;
        comparisonInFlight.set(key, flight);
        return joinComparisonFlight(key, flight, signal);
      },
      { revision, kept: kept !== undefined },
    );
  }

  /**
   * Start the independent diff work for one revision.
   *
   * @param {string} revision
   * @param {AbortController | null} controller
   */
  function beginDiffPreparation(revision, controller) {
    const pluginSdk = sdk();
    const assets = pluginSdk
      ? measureAsync("gitRevision:diffAssets", () => pluginSdk.ensureKindAssets("diff"), {
          revision,
        }).then(() => {
          // Preload diff sub-modules (changed-files-tree, diff-view-file, diff-type-filter)
          // as soon as the diff plugin loads, in parallel with `comparison` rather than
          // waiting until `mountCommitDiff` invokes `view.render`.
          const view =
            /** @type {{preloadChanges?: (target: {revision: string}, signal?: AbortSignal) => Promise<unknown>} | null} */ (
              /** @type {unknown} */ (pluginSdk.getRegisteredView?.("diff", "diff") ?? null)
            );
          const signal = controller?.signal;
          void view?.preloadChanges?.({ revision }, signal);
        })
      : Promise.resolve();
    const comparison =
      typeof pluginSdk?.fetchPluginData === "function"
        ? fetchComparison(pluginSdk, revision, controller?.signal)
        : undefined;
    // Speculative work may be replaced before the diff view awaits it. Attach
    // a rejection handler immediately while preserving the original promise
    // for the view's existing error path. The assets can fail too: the diff
    // plugin's load is refused when the SDK's view helpers cannot be fetched.
    void comparison?.catch(() => {});
    void assets.catch(() => {});
    return { assets, comparison };
  }

  /**
   * Prepare at most one revision. Pointer/focus work cannot displace an active
   * selected revision, while a new selection may replace stale work.
   *
   * @param {string} revision
   * @param {boolean} speculative
   * @returns {RevisionPreparation | null}
   */
  function prepareRevision(revision, speculative) {
    if (preparationSlot?.revision === revision && !preparationSlot.failed) {
      if (!speculative) {
        preparationSlot.speculative = false;
      }
      return preparationSlot;
    }
    if (speculative && preparationSlot && !preparationSlot.speculative) {
      return null;
    }
    abortPreparation(preparationSlot);
    const controller = typeof AbortController === "undefined" ? null : new AbortController();
    const diff = beginDiffPreparation(revision, controller);
    const detail = fetchCommitDetail(revision, controller?.signal);
    // The body's Markdown is asked for once the detail says there is a body, beside the
    // comparison, so a commit a hover prepared shows its body as Markdown when it opens. A
    // preparation given up before then asks for none.
    void detail.then((read) => {
      if (read?.body && controller?.signal.aborted !== true) {
        void fetchCommitBody(revision, speculative);
      }
    });
    /** @type {RevisionPreparation} */
    const preparation = {
      revision,
      detail,
      assets: diff.assets,
      comparison: diff.comparison,
      controller,
      speculative,
      settled: false,
      failed: false,
    };
    const markSpeculativeFailure = () => {
      if (!preparation.speculative) {
        return;
      }
      preparation.failed = true;
      if (preparationSlot === preparation) {
        preparationSlot = null;
      }
    };
    void diff.assets.catch(markSpeculativeFailure);
    void diff.comparison?.catch(markSpeculativeFailure);
    void detail.then((read) => {
      if (read === null) {
        markSpeculativeFailure();
      }
    }, markSpeculativeFailure);
    void preparationSettled(preparation).then(() => {
      preparation.settled = true;
    });
    preparationSlot = preparation;
    return preparation;
  }

  /**
   * When each of *preparation*'s reads has settled, whether answered, failed, or aborted.
   *
   * @param {RevisionPreparation} preparation
   * @returns {Promise<void>}
   */
  async function preparationSettled(preparation) {
    await Promise.allSettled([preparation.detail, preparation.assets, preparation.comparison]);
  }

  /** @param {RevisionPreparation | null} preparation */
  function abortPreparation(preparation) {
    if (!preparation) {
      return;
    }
    detailInFlight.delete(preparation.revision);
    preparation.controller?.abort();
  }

  /** @param {string | null} [revision] */
  function cancelSpeculativePreparation(revision = null) {
    if (
      !preparationSlot?.speculative ||
      (revision !== null && preparationSlot.revision !== revision)
    ) {
      return;
    }
    abortPreparation(preparationSlot);
    preparationSlot = null;
  }

  /**
   * Prepare *revision* as a rest on its row does, `prepareRevision(…, true)`: its detail,
   * the diff plugin's assets, its first-parent comparison, and its body's Markdown when it
   * has one, so the commit's page shows them at once. For a rest on a link to the commit
   * elsewhere on the page (static/link-preview-providers.js).
   *
   * It reads the detail first, as `commitSummary` does and sharing that read, and prepares
   * nothing more for a commit the repository lacks: a link to one asks for its detail once
   * and never for its comparison. It leaves the slot to work still on its way, a selected
   * commit's or another hover's, so a rest on a link aborts no request; the panel's own hover
   * and selection replace what it prepared as they replace any speculative preparation.
   * Settles once the preparation has, or at once when there is nothing to prepare.
   *
   * @param {string} revision
   * @returns {Promise<void>}
   */
  async function prefetchCommit(revision) {
    if (!FULL_COMMIT_ID.test(revision) || missingRevisions.has(revision)) {
      return;
    }
    const detail = await fetchCommitDetail(revision);
    const slot = preparationSlot;
    if (detail === null || (slot !== null && slot.revision !== revision && !slot.settled)) {
      return;
    }
    const preparation = prepareRevision(revision, true);
    if (preparation !== null) {
      await preparationSettled(preparation);
    }
  }

  // ── Panel rendering ────────────────────────────────────────

  function panelElement() {
    return document.getElementById("tab-git");
  }

  /** The Commits tab's toolbar in the navigation's slot (main-tabs.js), if the shell has one. */
  function historyToolbar() {
    return document.getElementById("nav-toolbar-git");
  }

  /** The Commits tab's metadata band beneath its toolbar, matching Files, Pulls, and Issues. */
  function historyMetadata() {
    return document.getElementById("nav-metadata-git");
  }

  /**
   * Narrow a DOM element to an `<input>` without relying on `globalThis.HTMLInputElement`
   * (lightweight Node DOM harnesses expose `HTMLElement` with `tagName`).
   *
   * @param {Element | null | undefined} element
   * @returns {HTMLInputElement | null}
   */
  function asInputElement(element) {
    if (element instanceof HTMLElement && element.tagName === "INPUT") {
      return /** @type {HTMLInputElement} */ (element);
    }
    return null;
  }

  /**
   * Ensure the Commits toolbar holds and wires the "Show merges" `.filter-check` checkbox.
   * Idempotent across repaints so keyboard focus on the checkbox is never disrupted.
   */
  function ensureHistoryToolbarControl() {
    const toolbar = historyToolbar();
    if (!(toolbar instanceof HTMLElement)) {
      return;
    }
    const existing = asInputElement(toolbar.querySelector('input[data-chip-check="show-merges"]'));
    /** @type {HTMLInputElement} */
    let input;
    if (existing) {
      input = existing;
    } else {
      const row = document.createElement("div");
      row.className = "nav-toolbar-row";
      const label = document.createElement("label");
      label.className = "filter-check git-history-show-merges";
      input = document.createElement("input");
      input.type = "checkbox";
      input.dataset.chipCheck = "show-merges";
      const text = document.createElement("span");
      text.textContent = "Show merges";
      label.append(input, text);
      row.append(label);
      toolbar.replaceChildren(row);
    }
    input.checked = showMerges;
    if (!wiredShowMergesInputs.has(input)) {
      wiredShowMergesInputs.add(input);
      input.addEventListener("change", () => {
        setShowMerges(Boolean(input.checked));
      });
    }
  }

  /**
   * Toggle whether merge commits display full 22 px rows with messages (`true`) or compact
   * physics-spaced graph connectors without messages (`false`, default). Preserves the top
   * visible commit on screen with zero network requests.
   *
   * @param {boolean} next
   */
  function setShowMerges(next) {
    const desired = Boolean(next);
    const toolbarInput = asInputElement(
      historyToolbar()?.querySelector('input[data-chip-check="show-merges"]'),
    );
    if (toolbarInput) {
      toolbarInput.checked = desired;
    }
    if (desired === showMerges) {
      return;
    }
    const scroller = historyScroller();
    const anchor =
      panelInFront() && scroller && state.mountedRange !== null && state.rowCount > 0
        ? state.virtualWindow.ordinalAtScrollTop(
            Math.max(0, (scroller.scrollTop || 0) - historyOrigin()),
          )
        : null;
    showMerges = desired;
    rowDataVersion += 1;
    state.mountedRange = null;
    /** @type {number | null} */
    let targetScrollTop = null;
    if (anchor && scroller && state.rowCount > 0) {
      const ordinal = Math.min(anchor.ordinal, state.rowCount - 1);
      const targetHeight = rowHeightForOrdinal(state, ordinal);
      const intraOffset = Math.min(anchor.offsetPx, Math.max(0, targetHeight - 1));
      targetScrollTop =
        historyOrigin() +
        state.virtualWindow.rebaseToOrdinal(ordinal, viewportHeight(scroller), "start") +
        intraOffset;
    }
    if (panelInFront()) {
      renderVirtualRows(true, targetScrollTop);
    }
  }

  /**
   * Switch which side of each Commits row renders the commit graph ("right" or "left").
   * Flips `data-graph-side` on `.git-graph-list` so CSS mirrors the graph and row layout
   * without recomputing swimlanes or rebuilding SVGs.
   *
   * @param {"left" | "right"} next
   */
  function setGraphSide(next) {
    const desired = next === "left" ? "left" : "right";
    graphSide = desired;
    const list = panelElement()?.querySelector(".git-graph-list");
    if (list instanceof HTMLElement) {
      list.dataset.graphSide = desired;
    }
  }

  /** Whether Commits is the panel in front: main-tabs.js hides every other panel. */
  function panelInFront() {
    const panel = panelElement();
    return panel instanceof HTMLElement && panel.style.display !== "none";
  }

  /**
   * The panel's one line and the walk again: Retry after a read that failed, Refresh where
   * nothing failed (docs/design-system.md, "Refresh, Retry, and Reload Page").
   *
   * @param {HTMLElement} panel
   * @param {string} message
   * @param {"Refresh" | "Retry"} action
   */
  function renderRefreshState(panel, message, action) {
    const empty = document.createElement("div");
    empty.className = "git-panel-empty";
    const label = document.createElement("div");
    label.textContent = message;
    empty.appendChild(label);

    const again = document.createElement("button");
    again.type = "button";
    again.className = action === "Retry" ? "btn git-panel-retry" : "btn git-panel-refresh";
    again.textContent = action;
    again.addEventListener("click", () => {
      void refreshHistory();
    });
    empty.appendChild(again);
    panel.replaceChildren(empty);
  }

  /** @returns {HTMLElement | null} */
  function historyScroller() {
    const element = scrollOwner ?? document.getElementById("tree-content") ?? panelElement();
    return element instanceof HTMLElement ? element : null;
  }

  /** @param {HTMLElement} scroller */
  function viewportHeight(scroller) {
    return scroller.clientHeight || graphModule().SWIMLANE_HEIGHT * 20;
  }

  /**
   * Distance from the scroller's origin to the first history row.
   *
   * `git-history-window.js` computes in coordinates relative to
   * `.git-graph-list`, but `#tree-content` scrolls everything inside
   * `#tab-git` — including the header tally that sits above the list. The
   * two spaces differ by this offset, so every value crossing the boundary
   * is converted: subtract before `read` and `rebaseToOrdinal`, add back
   * before assigning `scrollTop`. Without it the window reads a scroll
   * position carrying roughly one row it does not know about; overscan
   * hides that in the mounted range, but the `scrollTop` it writes back
   * lands a row off target.
   *
   * Cached because the conversion sits on the scroll path, where reading
   * `offsetHeight` would force a synchronous reflow every frame.
   * `invalidateHistoryOrigin` clears it whenever anything above the list
   * changes height.
   *
   * @returns {number}
   */
  function historyOrigin() {
    if (historyOriginPx !== null) {
      return historyOriginPx;
    }
    const panel = panelElement();
    const list = panel?.querySelector(".git-graph-list");
    if (!panel || !(list instanceof HTMLElement)) {
      return 0;
    }
    // Sum the panel chrome above the list rather than differencing
    // rectangles: heights do not move when the pane scrolls, so the
    // measurement is valid whenever it is taken, and any future sibling
    // added above the list is counted without touching this function.
    let offset = 0;
    for (const sibling of panel.children) {
      if (sibling === list) {
        break;
      }
      if (sibling instanceof HTMLElement) {
        offset += sibling.offsetHeight || 0;
      }
    }
    if (panelInFront()) {
      historyOriginPx = Math.max(0, Math.round(offset));
    }
    return Math.max(0, Math.round(offset));
  }

  /** Drop the cached origin; the next reader re-measures. */
  function invalidateHistoryOrigin() {
    historyOriginPx = null;
  }

  /**
   * Re-measure the origin whenever the tally's box changes.
   *
   * Render-time invalidation covers content changes, but the tally can
   * also reflow without one — its text wraps at a narrow pane width, and
   * that moves the list without any code here running. Observing the
   * element is exact: it fires when the box actually changes and stays
   * silent otherwise, unlike a resize listener that would fire for every
   * viewport change whether or not this row moved.
   *
   * @param {HTMLElement} summary
   */
  function observeSummaryHeight(summary) {
    summaryResizeObserver?.disconnect();
    summaryResizeObserver = null;
    if (typeof ResizeObserver !== "function") {
      // Absent in the DOM-test environment. The render-time invalidation
      // above still holds; only reflow-without-render goes unnoticed.
      return;
    }
    summaryResizeObserver = new ResizeObserver(() => {
      invalidateHistoryOrigin();
    });
    summaryResizeObserver.observe(summary);
  }

  /**
   * @typedef {object} MountedRowEntry
   * @property {number} ordinal
   * @property {string} revision
   * @property {number} generation
   * @property {number} refColorsVersion
   * @property {number} rowHeight
   * @property {"full" | "refs" | "compact"} compactMode
   * @property {string} neighborSig
   * @property {HTMLElement} item
   * @property {HTMLElement} rowElement
   * @property {() => void} releaseCopy
   */
  /** @type {Map<number, MountedRowEntry>} */
  const mountedRows = new Map();
  /** @type {{list: HTMLElement, top: HTMLElement, host: HTMLElement, bottom: HTMLElement} | null} */
  let mountedListParts = null;
  /** @type {HTMLElement | null} */
  let rovingAnchor = null;

  /** Secondary controls are released before their viewport rows are discarded. */
  function releaseRowCopies() {
    for (const entry of mountedRows.values()) {
      entry.releaseCopy();
    }
    mountedRows.clear();
    mountedListParts = null;
    rovingAnchor = null;
    mountedDataVersion = -1;
  }

  /**
   * Build a placeholder element for a contiguous run of evicted/missing rows.
   *
   * @param {number} startOrdinal
   * @param {number} endOrdinal
   * @returns {HTMLElement}
   */
  function buildWindowPlaceholder(startOrdinal, endOrdinal) {
    const placeholder = document.createElement("div");
    placeholder.className = "git-history-page-placeholder";
    const heightPx = rangeHeightForState(state, startOrdinal, endOrdinal);
    placeholder.style.height = `${heightPx}px`;
    placeholder.setAttribute("role", "status");
    if (state.failed && state.failedPage !== null) {
      placeholder.appendChild(failedPageNotice());
    } else {
      // A pending page shows the shape of the rows it is holding space
      // for, not the word "loading". See design-system.md, "Loading
      // States Are Shapes, Not Sentences".
      placeholder.classList.add("git-history-skeleton");
      placeholder.style.setProperty(
        "--git-skeleton-row-height",
        `${graphModule().SWIMLANE_HEIGHT}px`,
      );
      placeholder.setAttribute("aria-label", "Loading history");
    }
    return placeholder;
  }

  /**
   * @param {HTMLElement} list
   * @returns {HTMLElement[]}
   */
  function commitRows(list) {
    return Array.from(list.querySelectorAll(".git-graph-row")).filter(
      (element) => element instanceof HTMLElement,
    );
  }

  /**
   * Make a row collection one Tab stop while keeping every row
   * programmatically focusable for vertical navigation.
   *
   * @param {HTMLElement} list
   * @param {HTMLElement} anchor
   */
  function setCommitRowAnchor(list, anchor) {
    const previous =
      rovingAnchor?.parentNode && rovingAnchor !== anchor
        ? rovingAnchor
        : list.querySelector(".git-graph-row[data-roving-anchor]");
    if (previous instanceof HTMLElement && previous !== anchor) {
      previous.setAttribute("tabindex", "-1");
      delete previous.dataset.rovingAnchor;
    }
    anchor.setAttribute("tabindex", "0");
    anchor.dataset.rovingAnchor = "";
    rovingAnchor = anchor;
  }

  /** @param {HTMLElement} list */
  function synchronizeCommitRowFocus(list) {
    if (mountedRows.size > 0 && mountedListParts?.list === list) {
      const focused =
        state.focusedOrdinal !== null
          ? mountedRows.get(state.focusedOrdinal)?.rowElement
          : undefined;
      /** @type {HTMLElement | undefined} */
      let selected;
      /** @type {HTMLElement | undefined} */
      let existing;
      /** @type {HTMLElement | undefined} */
      let first;
      let firstOrdinal = Infinity;
      for (const entry of mountedRows.values()) {
        if (entry.ordinal < firstOrdinal) {
          firstOrdinal = entry.ordinal;
          first = entry.rowElement;
        }
        if (selected === undefined && entry.revision === state.selectedId) {
          selected = entry.rowElement;
        }
        if (existing === undefined && entry.rowElement.getAttribute("tabindex") === "0") {
          existing = entry.rowElement;
        }
      }
      const anchor = focused ?? selected ?? existing ?? first;
      if (anchor) {
        setCommitRowAnchor(list, anchor);
      }
      return;
    }
    const rows = commitRows(list);
    const focused = rows.find((row) => Number(row.dataset.ordinal) === state.focusedOrdinal);
    const selected = rows.find((row) => row.dataset.revision === state.selectedId);
    const existing = rows.find((row) => row.getAttribute("tabindex") === "0");
    const anchor = focused ?? selected ?? existing ?? rows[0];
    if (anchor) {
      setCommitRowAnchor(list, anchor);
    }
  }

  /**
   * Give the history's roving row focus, as the Commits tab's key, `H`, does after it
   * switches to the tab, so `↓` walks the history next. Reports whether a row took
   * focus; before the first page there is none, and the tab button keeps it.
   *
   * A switch to Commits lands on the newest commit (landOnNewestCommit), so while that
   * landing waits, the key's row is the newest, not the row the reader left: now when
   * it is mounted, or once the landing reveals it (focusAwaitsNewest).
   */
  function focusCommitRow() {
    const waiting = newestLanding;
    const bridge = shell();
    if (waiting && bridge && newestLandingHolds(waiting, bridge)) {
      // The landing began from the newest row (landOnNewestCommit), but the reader may have
      // focused another since, with Commits in front; that row, or a suspension that would
      // hand it focus again when a render mounts it, is not the key's.
      state.focusedOrdinal = 0;
      state.focusSuspended = false;
      waiting.keyFocus = focusNewestRow() ? "row" : "tab";
      return waiting.keyFocus === "row";
    }
    const list = panelElement()?.querySelector(".git-graph-list");
    const row =
      list?.querySelector(".git-graph-row[data-roving-anchor]") ??
      list?.querySelector(".git-graph-row");
    if (!(row instanceof HTMLElement)) {
      return false;
    }
    row.focus();
    return true;
  }

  /**
   * Focus the newest row, ordinal zero, and make it the list's Tab stop. Focus never scrolls
   * the list: the switch to Commits puts it at its top, and the landing's reveal scrolls it
   * there when it is not. False when the row is not mounted.
   */
  function focusNewestRow() {
    const list = panelElement()?.querySelector(".git-graph-list");
    const row = list?.querySelector('.git-graph-row[data-ordinal="0"]');
    if (!(list instanceof HTMLElement) || !(row instanceof HTMLElement)) {
      return false;
    }
    state.focusedOrdinal = 0;
    state.focusSuspended = false;
    setCommitRowAnchor(list, row);
    row.focus({ preventScroll: true });
    return true;
  }

  /**
   * Whether focus is still where the Commits key left it while its landing waited, so the
   * landing may move it to the newest row: on the tab, on the newest row, or on the
   * scroller, where the panel parks focus when the reader scrolls the focused row away. A
   * refresh forgets that parking, so the render that mounts the new rows hands nothing
   * back, and the landing must. Nowhere counts only when a refresh removed the row that
   * held focus (refreshHistory); focus a reader sent nowhere, by clicking text, stays.
   * Anywhere else, the reader moved it, and it stays.
   *
   * @param {NewestLanding} waiting
   */
  function focusAwaitsNewest(waiting) {
    const active = document.activeElement;
    if (!(active instanceof HTMLElement) || active === document.body || !active.isConnected) {
      return waiting.rowReplaced;
    }
    const list = panelElement()?.querySelector(".git-graph-list");
    return (
      (active.classList.contains("tab-btn") && active.dataset.tab === "git") ||
      active === historyScroller() ||
      (list instanceof HTMLElement &&
        active === list.querySelector('.git-graph-row[data-ordinal="0"]'))
    );
  }

  /** @param {Event} event */
  function handleCommitListFocus(event) {
    const row = event.target;
    if (!(row instanceof HTMLElement) || !row.classList.contains("git-graph-row")) {
      return;
    }
    const ordinal = Number(row.dataset.ordinal);
    if (Number.isSafeInteger(ordinal)) {
      state.focusedOrdinal = ordinal;
      state.focusSuspended = false;
    }
  }

  /**
   * Start speculative commit preparation on left-button pointerdown so even a
   * zero-hover click gets ~60–100 ms of head start before the `click` event fires.
   *
   * @param {Event} event
   */
  function handleCommitListPointerDown(event) {
    const pointer = /** @type {PointerEvent} */ (event);
    if (pointer.button !== 0 || pointer.metaKey || pointer.ctrlKey || pointer.altKey) {
      return;
    }
    const target = event.target;
    if (!(target instanceof Element) || typeof target.closest !== "function") {
      return;
    }
    const row = target.closest(".git-graph-row");
    if (!(row instanceof HTMLElement)) {
      return;
    }
    const revision = row.dataset.revision;
    if (!revision) {
      return;
    }
    const selectedHere =
      state.selectedId === revision &&
      lastSelection?.revision === revision &&
      shell()?.isPreviewClaimCurrent(lastSelection.claim);
    if (selectedHere) {
      return;
    }
    prepareRevision(revision, true);
    clearPointerPauseListeners?.();
    clearPointerPauseListeners = null;
    const warmup = sdk()?.warmup;
    const pointerPauseGen = warmup?.pauseForNavigation?.("git-commit-intent");
    if (pointerPauseGen !== undefined && typeof window.addEventListener === "function") {
      const cleanup = () => {
        window.removeEventListener("pointercancel", onPointerCancel, true);
        window.removeEventListener("pointerup", onPointerUp, true);
        if (clearPointerPauseListeners === cleanup) {
          clearPointerPauseListeners = null;
        }
      };
      const resumeIfStale = () => {
        if (warmup?.generation?.() === pointerPauseGen) {
          warmup.resumeWhenIdle?.();
        }
      };
      const onPointerCancel = () => {
        cleanup();
        resumeIfStale();
      };
      /** @param {Event} upEvent */
      const onPointerUp = (upEvent) => {
        cleanup();
        const upTarget = upEvent.target;
        const stillOnRow =
          upTarget instanceof Element &&
          typeof upTarget.closest === "function" &&
          upTarget.closest(".git-graph-row") === row;
        if (!stillOnRow) {
          resumeIfStale();
        }
      };
      clearPointerPauseListeners = cleanup;
      window.addEventListener("pointercancel", onPointerCancel, { capture: true, once: true });
      window.addEventListener("pointerup", onPointerUp, { capture: true, once: true });
    }
    void fetchCommitSize(revision);
  }

  /**
   * Reconcile only the mounted logical range, keeping existing row DOM nodes in place
   * and adding/removing only the newly entered/exited rows. Spacers account for every
   * cached row outside it, and a segment rebase rewrites the physical scroll offset
   * before any DOM is updated.
   *
   * @param {boolean} [force]
   * @param {number | null} [targetScrollTop]
   */
  function renderVirtualRows(force = false, targetScrollTop = null) {
    const list = panelElement()?.querySelector(".git-graph-list");
    const scroller = historyScroller();
    if (!(list instanceof HTMLElement) || !scroller || paintHeld) {
      return;
    }
    const visible = panelInFront();
    const origin = visible ? historyOrigin() : 0;
    const requestedScrollTop =
      targetScrollTop !== null && Number.isFinite(targetScrollTop)
        ? targetScrollTop
        : visible
          ? scroller.scrollTop || 0
          : 0;
    const range = state.virtualWindow.read(
      visible ? Math.max(0, requestedScrollTop - origin) : 0,
      viewportHeight(scroller),
    );
    const desiredScrollTop = range.rebased ? range.scrollTop + origin : requestedScrollTop;
    const previous = state.mountedRange;
    const partsValid =
      mountedListParts !== null &&
      mountedListParts.list === list &&
      mountedListParts.top.parentNode === list &&
      mountedListParts.host.parentNode === list &&
      mountedListParts.bottom.parentNode === list;
    if (
      !force &&
      partsValid &&
      mountedDataVersion === rowDataVersion &&
      previous?.start === range.start &&
      previous.end === range.end &&
      previous.segmentStart === range.segmentStart
    ) {
      if (visible && scroller.scrollTop !== desiredScrollTop) {
        scroller.scrollTop = desiredScrollTop;
      }
      return;
    }

    const active = visible ? document.activeElement : null;
    const activeOrdinal =
      active instanceof HTMLElement && active.classList.contains("git-graph-row")
        ? Number(active.dataset.ordinal)
        : null;
    if (activeOrdinal !== null && Number.isSafeInteger(activeOrdinal)) {
      state.focusedOrdinal = activeOrdinal;
    }

    // Preserve scrollTop across DOM updates: WebKit can clamp the outer scroller to 0
    // when replacing or recycling children momentarily shrinks the only child of #tab-git.
    // Prefer the virtual window's precomputed height on incremental updates to avoid
    // forcing a synchronous `list.scrollHeight` read before DOM mutation. Writing
    // `desiredScrollTop` after `list.style.minHeight` and the updated spacers are mounted
    // prevents browsers from clamping expanded scroll offsets (e.g. toggling Show merges on).
    // Never read or mutate the shared scroller while Commits is hidden behind another tab.
    const preservedScrollTop = visible ? desiredScrollTop : 0;
    const prevMinHeight = list.style.minHeight;
    const knownHeight = range.segmentHeightPx || range.topSpacerPx + range.bottomSpacerPx;
    const holdHeight =
      partsValid && knownHeight > 0 ? knownHeight : Math.max(list.scrollHeight || 0, knownHeight);
    if (visible && holdHeight > 0) {
      list.style.minHeight = `${holdHeight}px`;
    }

    /** @type {HTMLElement} */
    let top;
    /** @type {HTMLElement} */
    let host;
    /** @type {HTMLElement} */
    let bottom;
    if (partsValid && mountedListParts !== null) {
      ({ top, host, bottom } = mountedListParts);
      top.style.height = `${range.topSpacerPx}px`;
      bottom.style.height = `${range.bottomSpacerPx}px`;
    } else {
      releaseRowCopies();
      top = document.createElement("div");
      top.className = "git-history-spacer git-history-spacer-top";
      top.style.height = `${range.topSpacerPx}px`;
      top.setAttribute("aria-hidden", "true");
      host = document.createElement("div");
      host.className = "git-history-window";
      bottom = document.createElement("div");
      bottom.className = "git-history-spacer git-history-spacer-bottom";
      bottom.style.height = `${range.bottomSpacerPx}px`;
      bottom.setAttribute("aria-hidden", "true");
      list.replaceChildren(top, host, bottom);
      mountedListParts = { list, top, host, bottom };
    }

    // Identify which ordinals in [range.start, range.end) exist in pageCache and which
    // already have valid mounted DOM entries so we only run swimlane layout and DOM
    // creation for newly entered or invalidated rows.
    /**
     * Mode key for *commit* under the current `showMerges` state.
     * @param {MetabrowserGitCommit} commit
     * @returns {"full" | "refs" | "compact"}
     */
    const modeForCommit = (commit) => {
      if (showMerges || !graphModule().isMergeCommit(commit)) {
        return "full";
      }
      return Array.isArray(commit.refs) && commit.refs.length > 0 ? "refs" : "compact";
    };

    /**
     * Signature of adjacent cached rows (commit IDs + row heights) that shape this row's
     * passing-lane Fritsch–Carlson tangents, so boundary rows rebuild when a neighbor page
     * arrives, replays, or changes compact height (B1).
     *
     * @param {number} targetOrdinal
     * @returns {string}
     */
    const neighborSignatureFor = (targetOrdinal) => {
      const prevCommit = targetOrdinal > 0 ? cachedCommitAt(targetOrdinal - 1) : null;
      const nextCommit =
        targetOrdinal + 1 < state.rowCount ? cachedCommitAt(targetOrdinal + 1) : null;
      const prevPart = prevCommit
        ? `${prevCommit.id}@${rowHeightForOrdinal(state, targetOrdinal - 1)}`
        : "";
      const nextPart = nextCommit
        ? `${nextCommit.id}@${rowHeightForOrdinal(state, targetOrdinal + 1)}`
        : "";
      return `${prevPart}|${nextPart}`;
    };

    /**
     * Return cached swimlanes for *targetPage*, computing them once for the current
     * `refColorsVersion` when absent or stale.
     *
     * @param {MetabrowserGitHistoryPage} targetPage
     * @returns {MetabrowserGitGraphRow[]}
     */
    const ensurePageSwimlanes = (targetPage) => {
      let cachedPageRows = pageSwimlaneCache.get(targetPage);
      if (!cachedPageRows || cachedPageRows.refColorsVersion !== refColorsVersion) {
        cachedPageRows = {
          refColorsVersion,
          rows: graphModule().computeSwimlanes(targetPage.commits, {
            priorSwimlanes: targetPage.checkpoint.priorSwimlanes,
            colorIndex: targetPage.checkpoint.colorIndex,
            headRevision: targetPage.checkpoint.headRevision,
            refColors,
          }).rows,
        };
        pageSwimlaneCache.set(targetPage, cachedPageRows);
      }
      return cachedPageRows.rows;
    };

    /** @type {Map<number, {revision: string, rowHeight: number, compactMode: "full" | "refs" | "compact", neighborSig: string}>} */
    const presentMetaByOrdinal = new Map();
    /** @type {Map<number, MetabrowserGitGraphRow>} */
    const freshRowsByOrdinal = new Map();
    /** @type {Set<string>} */
    const mountedRevisions = new Set();
    const pages = state.pageCache
      .keys()
      .map((pageNumber) => state.pageCache.peek(pageNumber))
      .filter((page) => page !== null)
      .sort((left, right) => left.startOrdinal - right.startOrdinal);
    for (const page of pages) {
      const pageEnd = page.startOrdinal + page.commits.length;
      if (pageEnd <= range.start || page.startOrdinal >= range.end) {
        continue;
      }
      state.pageCache.get(page.page);
      const localStart = Math.max(0, range.start - page.startOrdinal);
      const localEnd = Math.min(page.commits.length, range.end - page.startOrdinal);
      let minMissing = localEnd;
      let maxMissing = -1;
      for (let local = localStart; local < localEnd; local += 1) {
        const commit = page.commits[local];
        if (!commit) {
          continue;
        }
        const ordinal = page.startOrdinal + local;
        const desiredHeight = rowHeightForOrdinal(state, ordinal);
        const desiredMode = modeForCommit(commit);
        const desiredNeighborSig = neighborSignatureFor(ordinal);
        presentMetaByOrdinal.set(ordinal, {
          revision: commit.id,
          rowHeight: desiredHeight,
          compactMode: desiredMode,
          neighborSig: desiredNeighborSig,
        });
        mountedRevisions.add(commit.id);
        const existing = mountedRows.get(ordinal);
        const reusable =
          existing !== undefined &&
          existing.revision === commit.id &&
          existing.generation === historyGeneration &&
          existing.refColorsVersion === refColorsVersion &&
          existing.rowHeight === desiredHeight &&
          existing.compactMode === desiredMode &&
          existing.neighborSig === desiredNeighborSig &&
          existing.item.parentNode === host;
        if (!reusable) {
          if (local < minMissing) {
            minMissing = local;
          }
          if (local > maxMissing) {
            maxMissing = local;
          }
        }
      }
      if (minMissing <= maxMissing) {
        const pageRows = ensurePageSwimlanes(page);
        for (let local = minMissing; local <= maxMissing; local += 1) {
          const row = pageRows[local];
          if (row) {
            freshRowsByOrdinal.set(page.startOrdinal + local, row);
          }
        }
      }
    }

    if (hoverRevision && !mountedRevisions.has(hoverRevision)) {
      cancelHover(hoverRevision);
    }

    /**
     * Look up the swimlane row for *targetOrdinal* (ensuring its cached page's swimlanes are
     * computed if present in `pageCache`), so cross-page diagonal tangents stay C1-continuous.
     *
     * @param {number} targetOrdinal
     * @returns {MetabrowserGitGraphRow | null}
     */
    const swimlaneRowAt = (targetOrdinal) => {
      if (targetOrdinal < 0 || targetOrdinal >= state.rowCount) {
        return null;
      }
      const neighborPage = cachedPageForOrdinal(state, targetOrdinal);
      if (!neighborPage) {
        return null;
      }
      const rows = ensurePageSwimlanes(neighborPage);
      const local = targetOrdinal - neighborPage.startOrdinal;
      return local >= 0 && local < rows.length ? rows[local] : null;
    };

    /** @type {HTMLElement[]} */
    const desiredNodes = [];
    /** @type {Set<number>} */
    const keptOrdinals = new Set();
    let ordinal = range.start;
    while (ordinal < range.end) {
      const present = presentMetaByOrdinal.get(ordinal);
      if (present !== undefined) {
        const existing = mountedRows.get(ordinal);
        const reusable =
          existing !== undefined &&
          existing.revision === present.revision &&
          existing.generation === historyGeneration &&
          existing.refColorsVersion === refColorsVersion &&
          existing.rowHeight === present.rowHeight &&
          existing.compactMode === present.compactMode &&
          existing.neighborSig === present.neighborSig &&
          existing.item.parentNode === host;
        if (reusable) {
          const selected = existing.revision === state.selectedId;
          if (selected) {
            existing.rowElement.classList.add("selected");
            existing.rowElement.setAttribute("aria-current", "true");
          } else {
            existing.rowElement.classList.remove("selected");
            existing.rowElement.removeAttribute("aria-current");
          }
          keptOrdinals.add(ordinal);
          desiredNodes.push(existing.item);
        } else {
          const fresh = freshRowsByOrdinal.get(ordinal);
          if (fresh) {
            if (existing) {
              existing.releaseCopy();
              existing.item.remove();
            }
            const prevRow = swimlaneRowAt(ordinal - 1);
            const nextRow = swimlaneRowAt(ordinal + 1);
            const built = buildMountedRow(
              fresh,
              ordinal,
              present.rowHeight,
              present.compactMode,
              present.neighborSig,
              {
                prevRow,
                nextRow,
                prevRowHeight: prevRow ? rowHeightForOrdinal(state, ordinal - 1) : undefined,
                nextRowHeight: nextRow ? rowHeightForOrdinal(state, ordinal + 1) : undefined,
              },
            );
            mountedRows.set(ordinal, built);
            keptOrdinals.add(ordinal);
            desiredNodes.push(built.item);
          }
        }
        ordinal += 1;
        continue;
      }
      const missingStart = ordinal;
      while (ordinal < range.end && !presentMetaByOrdinal.has(ordinal)) {
        ordinal += 1;
      }
      desiredNodes.push(buildWindowPlaceholder(missingStart, ordinal));
    }

    // Release and remove rows that exited the mounted window.
    for (const [mountedOrdinal, entry] of mountedRows) {
      if (!keptOrdinals.has(mountedOrdinal)) {
        entry.releaseCopy();
        entry.item.remove();
        mountedRows.delete(mountedOrdinal);
        if (rovingAnchor === entry.rowElement) {
          rovingAnchor = null;
        }
      }
    }

    // Remove stale non-row children (e.g. old placeholders) before placing desired nodes.
    const desiredSet = new Set(desiredNodes);
    for (const child of Array.from(host.children)) {
      if (!desiredSet.has(/** @type {HTMLElement} */ (child))) {
        child.remove();
      }
    }

    // Insert only newly entered or moved nodes; retained rows stay connected in place.
    if (typeof host.insertBefore === "function") {
      for (let index = 0; index < desiredNodes.length; index += 1) {
        const node = desiredNodes[index];
        const current = host.children[index] ?? null;
        if (current !== node) {
          host.insertBefore(node, current);
        }
      }
    } else {
      host.replaceChildren(...desiredNodes);
    }

    if (visible) {
      list.style.minHeight = prevMinHeight;
      if (scroller.scrollTop !== preservedScrollTop) {
        scroller.scrollTop = preservedScrollTop;
      }
    }
    list.dataset.historyEnd = state.endReached ? "true" : "false";
    list.dataset.historyRows = String(state.rowCount);
    list.setAttribute("aria-busy", state.loading ? "true" : "false");
    state.mountedRange = range;
    mountedDataVersion = rowDataVersion;
    synchronizeCommitRowFocus(list);
    renderTrailingState();

    const focusedRow =
      state.focusedOrdinal === null
        ? null
        : (mountedRows.get(state.focusedOrdinal)?.rowElement ??
          list.querySelector(`.git-graph-row[data-ordinal="${state.focusedOrdinal}"]`));
    if (visible) {
      if (focusedRow instanceof HTMLElement && (activeOrdinal !== null || state.focusSuspended)) {
        state.focusSuspended = false;
        if (document.activeElement !== focusedRow) {
          focusedRow.focus({ preventScroll: true });
        }
      } else if (activeOrdinal !== null) {
        scroller.setAttribute("tabindex", "-1");
        scroller.focus({ preventScroll: true });
        state.focusSuspended = true;
      }
    }
    if (presentMetaByOrdinal.size < range.end - range.start && !state.loading && !state.failed) {
      scheduleRangeLoad(range);
    }
    if (
      focusedRow instanceof HTMLElement &&
      state.pendingSelectionOrdinal === state.focusedOrdinal
    ) {
      state.pendingSelectionOrdinal = null;
      const revision = focusedRow.dataset.revision;
      if (revision) {
        void selectCommit(revision, { rowElement: focusedRow });
      }
    }
  }

  /**
   * Look up the cached commit at *ordinal*, or null if that page is not in `pageCache`.
   * @param {number} ordinal
   * @returns {MetabrowserGitCommit | null}
   */
  function cachedCommitAt(ordinal) {
    const page = cachedPageForOrdinal(state, ordinal);
    if (!page) {
      return null;
    }
    const local = ordinal - page.startOrdinal;
    return local >= 0 && local < page.commits.length ? page.commits[local] : null;
  }

  /**
   * @param {HTMLElement} row
   * @param {-1 | 1} delta
   * @returns {boolean} Whether the row belongs to a mounted commit list.
   */
  function moveCommitRowFocus(row, delta) {
    const list = panelElement()?.querySelector(".git-graph-list");
    if (!(list instanceof HTMLElement)) {
      return false;
    }
    const currentOrdinal = Number(row.dataset.ordinal);
    if (!Number.isSafeInteger(currentOrdinal)) {
      return false;
    }
    let requestedOrdinal = currentOrdinal + delta;
    if (!showMerges) {
      const graph = graphModule();
      while (requestedOrdinal >= 0 && requestedOrdinal < state.rowCount) {
        const candidate = cachedCommitAt(requestedOrdinal);
        if (!candidate || !graph.isCompactMergeCommit(candidate, false)) {
          break;
        }
        requestedOrdinal += delta;
      }
      if (requestedOrdinal < 0) {
        return true;
      }
    }
    if (requestedOrdinal >= state.rowCount && delta > 0 && state.cursor && !state.loading) {
      const nextOrdinal = state.rowCount;
      const requestGeneration = historyGeneration;
      const requestState = state;
      void loadNextPage(false).then((loaded) => {
        if (requestGeneration !== historyGeneration || requestState !== state) {
          return;
        }
        if (!loaded || nextOrdinal >= state.rowCount) {
          return;
        }
        let landed = nextOrdinal;
        if (!showMerges) {
          const graph = graphModule();
          while (landed < state.rowCount) {
            const candidate = cachedCommitAt(landed);
            if (!candidate || !graph.isCompactMergeCommit(candidate, false)) {
              break;
            }
            landed += 1;
          }
          if (landed >= state.rowCount) {
            return;
          }
        }
        const scroller = historyScroller();
        const activeList = panelElement()?.querySelector(".git-graph-list");
        if (!scroller || !(activeList instanceof HTMLElement)) {
          return;
        }
        const targetScrollTop =
          historyOrigin() +
          state.virtualWindow.rebaseToOrdinal(landed, viewportHeight(scroller), "nearest");
        state.mountedRange = null;
        renderVirtualRows(true, targetScrollTop);
        const landedRow = activeList.querySelector(`.git-graph-row[data-ordinal="${landed}"]`);
        if (!(landedRow instanceof HTMLElement)) {
          return;
        }
        state.focusedOrdinal = landed;
        state.pendingSelectionOrdinal = null;
        landedRow.focus({ preventScroll: true });
        landedRow.scrollIntoView({ block: "nearest" });
        const revision = landedRow.dataset.revision;
        if (revision) {
          void selectCommit(revision, { rowElement: landedRow });
        }
      });
      return true;
    }
    if (requestedOrdinal >= state.rowCount) {
      return true;
    }
    const nextOrdinal = Math.max(0, Math.min(state.rowCount - 1, requestedOrdinal));
    if (nextOrdinal === currentOrdinal) {
      return true;
    }
    state.focusedOrdinal = nextOrdinal;
    state.pendingSelectionOrdinal = nextOrdinal;
    let next = list.querySelector(`.git-graph-row[data-ordinal="${nextOrdinal}"]`);
    if (!(next instanceof HTMLElement)) {
      const scroller = historyScroller();
      if (!scroller) {
        return false;
      }
      scroller.scrollTop =
        historyOrigin() +
        state.virtualWindow.rebaseToOrdinal(nextOrdinal, viewportHeight(scroller), "center");
      state.mountedRange = null;
      renderVirtualRows();
      next = list.querySelector(`.git-graph-row[data-ordinal="${nextOrdinal}"]`);
    }
    if (!(next instanceof HTMLElement)) {
      return true;
    }
    next.focus({ preventScroll: true });
    next.scrollIntoView({ block: "nearest" });
    state.pendingSelectionOrdinal = null;
    const revision = next.dataset.revision;
    if (revision) {
      void selectCommit(revision, { rowElement: next });
    }
    return true;
  }

  /**
   * The key a commit row acts on. J and K alias Down and Up, as they do in the
   * file tree, and match in either case as the shortcut registry does, so Caps
   * Lock does not turn them off. The listener is on the row, and a row holds
   * only its graph and text, so a key here never comes from a text field.
   *
   * @param {KeyboardEvent} event
   * @returns {string}
   */
  function commitRowKey(event) {
    switch (event.key.toLowerCase()) {
      case "j":
        return "ArrowDown";
      case "k":
        return "ArrowUp";
      default:
        return event.key;
    }
  }

  /**
   * @param {KeyboardEvent} event
   * @param {HTMLElement} row
   * @param {string} revision
   */
  function handleCommitRowKeydown(event, row, revision) {
    // Shift never changes a row key, as in the shortcut registry; Ctrl, Alt,
    // and Meta leave the chord to the browser.
    if (
      !event.defaultPrevented &&
      !event.isComposing &&
      !event.altKey &&
      !event.ctrlKey &&
      !event.metaKey
    ) {
      switch (commitRowKey(event)) {
        case "ArrowUp":
          dismissHoverTooltip();
          if (moveCommitRowFocus(row, -1)) {
            event.preventDefault();
          }
          return;
        case "ArrowDown":
          dismissHoverTooltip();
          if (moveCommitRowFocus(row, 1)) {
            event.preventDefault();
          }
          return;
      }
    }
    if (event.key === "Enter" || event.key === " ") {
      dismissHoverTooltip();
      event.preventDefault();
      void selectCommit(revision, { rowElement: row });
    }
  }

  function renderPanel() {
    const panel = panelElement();
    if (!panel || paintHeld) {
      return;
    }

    if (state.rowCount === 0 && (state.loading || viewHelpersPending !== null)) {
      // The first paint of the Commits tab: the row geometry is known before
      // the data, so it is drawn as skeleton rows rather than announced.
      const skeleton = document.createElement("div");
      skeleton.className = "git-history-skeleton git-history-skeleton-first mb-delayed-loading";
      skeleton.style.setProperty("--git-skeleton-row-height", `${graphModule().SWIMLANE_HEIGHT}px`);
      skeleton.style.height = `${graphModule().SWIMLANE_HEIGHT * 12}px`;
      skeleton.setAttribute("role", "status");
      skeleton.setAttribute("aria-label", "Loading history");
      panel.replaceChildren(skeleton);
      return;
    }
    if (state.rowCount === 0 && (state.failed || viewHelpersFailed)) {
      ensureHistoryToolbarControl();
      // The metadata band's tally settles too: it has no count to wait for.
      const failed = document.createElement("div");
      failed.className = "git-history-summary nav-metadata nav-metadata-note";
      failed.textContent = "History unavailable";
      const metadataHost = historyMetadata();
      if (metadataHost) {
        metadataHost.replaceChildren(failed);
      }
      renderRefreshState(
        panel,
        viewHelpersFailed
          ? "Could not load Git view controls."
          : "Could not read repository history.",
        "Retry",
      );
      return;
    }
    if (state.rowCount === 0) {
      ensureHistoryToolbarControl();
      // A repository with no commits yet. Distinct from a failure, and
      // it should read that way.
      renderRefreshState(panel, "No commits yet.", "Refresh");
      return;
    }

    ensureHistoryToolbarControl();
    let list = panel.querySelector(".git-graph-list");
    if (!(list instanceof HTMLElement)) {
      const summary = document.createElement("div");
      summary.className = "git-history-summary nav-metadata";
      const createdList = document.createElement("div");
      createdList.className = "git-graph-list";
      createdList.dataset.graphSide = graphSide;
      createdList.addEventListener("focusin", handleCommitListFocus);
      createdList.addEventListener("pointerdown", handleCommitListPointerDown, { passive: true });
      list = createdList;
      // The tally sits in the metadata band beneath the Commits toolbar when the shell has one.
      const metadataHost = historyMetadata();
      if (metadataHost) {
        metadataHost.replaceChildren(summary);
        panel.replaceChildren(list);
      } else {
        panel.replaceChildren(summary, list);
      }
      invalidateHistoryOrigin();
      observeSummaryHeight(summary);
    }
    renderHistorySummary(panel);
    // The tally goes from a pending shimmer to real text, and its height
    // can change with it, so the origin is re-measured after it renders
    // rather than before.
    invalidateHistoryOrigin();
    state.mountedRange = null;
    renderVirtualRows(true);
  }

  /**
   * The header tally above the graph — the Commits tab's counterpart of the
   * file tree's summary row, deliberately under its own class names:
   * app.js live-patches the document's first `.tree-summary`, so this
   * row must not present itself as one. Pending until the summary
   * response lands.
   *
   * @param {HTMLElement} panel
   */
  function renderHistorySummary(panel) {
    const row = (historyMetadata() ?? panel).querySelector(".git-history-summary");
    if (!(row instanceof HTMLElement)) {
      return;
    }
    row.classList.remove("nav-metadata-note");
    if (!state.summary) {
      // In the count's own span, where the count will be, as the server ships it and as
      // the Files totals hold theirs: a lone flex item would sit at the top of the line.
      // Delayed so a fast or warmed summary never flashes a pending shimmer on frame 0.
      const pending = document.createElement("span");
      pending.className = "count tally-pending mb-delayed-loading";
      const countSpan = document.createElement("span");
      countSpan.className = "git-history-summary-count";
      countSpan.append(pending);
      row.replaceChildren(countSpan);
      return;
    }
    const count = state.summary.commitCount;
    const countSpan = document.createElement("span");
    countSpan.className = "git-history-summary-count";
    // The number bold and its word in the line's weight, as every count summary reads
    // (docs/design-system.md, "Count Summaries Bold Their Numbers").
    countSpan.replaceChildren(
      ...window.MetabrowserFormatters.countPartsNodes(document, [
        { number: count.toLocaleString() },
        count === 1 ? " commit" : " commits",
      ]),
    );
    const firstCommitAt = state.summary.firstCommitAt;
    // "begun 3mo ago" — the age is the shell's one age builder's, inked as commit rows'
    // are; the words around it stay ordinary row text.
    const ageSpan = window.MetabrowserFormatters.ageLabel(document, firstCommitAt, {
      className: "git-history-summary-age",
    });
    if (ageSpan.textContent === "") {
      row.replaceChildren(countSpan);
      return;
    }
    const firstSpan = document.createElement("span");
    firstSpan.className = "git-history-summary-first";
    const begun = document.createElement("span");
    begun.textContent = "begun";
    const ago = document.createElement("span");
    ago.textContent = "ago";
    firstSpan.replaceChildren(begun, ageSpan, ago);
    row.replaceChildren(countSpan, firstSpan);
  }

  /**
   * Load the header tally the way the file tree loads its own numbers:
   * after first paint, off the render path, replacing a pending shimmer.
   * A failed load keeps the shimmer; the next refresh retries.
   *
   * @returns {Promise<void>}
   */
  async function loadHistorySummary() {
    const requestGeneration = historyGeneration;
    const requestState = state;
    try {
      const response = await apiFetch("/api/git/summary", undefined, {
        signal: historyAbortController.signal,
      });
      if (!response.ok) {
        return;
      }
      const summary = /** @type {MetabrowserGitHistorySummary} */ (await response.json());
      if (requestGeneration !== historyGeneration || state !== requestState) {
        return;
      }
      if (!summary.is_repo || typeof summary.commit_count !== "number") {
        return;
      }
      state.summary = {
        commitCount: summary.commit_count,
        firstCommitAt: typeof summary.first_commit_at === "number" ? summary.first_commit_at : null,
      };
      const panel = panelElement();
      if (panel) {
        renderHistorySummary(panel);
      }
    } catch {
      // Leave the pending shimmer rather than blanking a number the
      // user may be reading; refreshHistory issues the retry.
    }
  }

  /**
   * A page of history that did not load, where its rows go or at the list's end: what
   * failed, and Retry, which asks for that page again (`retryFailedPage`).
   *
   * @returns {HTMLElement}
   */
  function failedPageNotice() {
    const notice = document.createElement("div");
    notice.className = "git-graph-more git-graph-more-failed git-history-failed";
    const text = document.createElement("span");
    text.textContent = "Could not load these commits.";
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn git-history-retry";
    retry.textContent = "Retry";
    retry.addEventListener("click", () => {
      void retryFailedPage();
    });
    notice.append(text, retry);
    return notice;
  }

  /** Retry the exact failed append or replay request (or restart a stale walk). */
  async function retryFailedPage() {
    if (!state.failed || state.failedPage === null) {
      return;
    }
    if (state.retryStaleRefresh) {
      const savedPlace = staleRecoveryPlace;
      staleRecoveryPlace = null;
      staleAutoRefreshes = 0;
      await refreshHistory({
        inPlace: true,
        selectedId: state.selectedId,
        supersede: true,
        ...(savedPlace !== null ? { _place: savedPlace } : {}),
      });
      return;
    }
    await loadPage(state.retryCursor, state.failedPage, { initial: state.retryInitial });
  }

  /**
   * Put the trailing append state at the end of the list. Replay state is
   * rendered at its missing logical rows, where its retry action belongs.
   */
  function renderTrailingState() {
    const list = panelElement()?.querySelector(".git-graph-list");
    if (!(list instanceof HTMLElement)) {
      return;
    }
    const desiredKind =
      state.loading && state.loadingPage === state.nextPageNumber
        ? "loading"
        : state.failed && state.failedPage === state.nextPageNumber
          ? "failed"
          : "none";
    const lastChild = list.lastElementChild;
    if (
      lastChild instanceof HTMLElement &&
      lastChild.classList.contains("git-graph-more") &&
      lastChild.dataset.trailingKind === desiredKind
    ) {
      return;
    }
    if (desiredKind === "none") {
      let hasTrailing = false;
      for (let i = 0; i < list.children.length; i += 1) {
        if (list.children[i].classList.contains("git-graph-more")) {
          hasTrailing = true;
          break;
        }
      }
      if (!hasTrailing) {
        return;
      }
    }
    for (const child of Array.from(list.children)) {
      if (child.classList.contains("git-graph-more")) {
        child.remove();
      }
    }
    let trailing = null;
    if (desiredKind === "loading") {
      trailing = document.createElement("div");
      trailing.className =
        "git-graph-more git-history-skeleton git-history-skeleton-more mb-delayed-loading";
      trailing.dataset.trailingKind = "loading";
      trailing.style.setProperty("--git-skeleton-row-height", `${graphModule().SWIMLANE_HEIGHT}px`);
      trailing.style.height = `${graphModule().SWIMLANE_HEIGHT * 2}px`;
      trailing.setAttribute("aria-label", "Loading more history");
    } else if (desiredKind === "failed") {
      trailing = failedPageNotice();
      trailing.dataset.trailingKind = "failed";
    }
    if (trailing) {
      list.appendChild(trailing);
    }
  }

  /**
   * @param {MetabrowserGitGraphRow} row
   * @param {number} ordinal
   * @param {number} rowHeight
   * @param {"full" | "refs" | "compact"} compactMode
   * @param {string} neighborSig
   * @param {{
   *   prevRow?: MetabrowserGitGraphRow | null,
   *   nextRow?: MetabrowserGitGraphRow | null,
   *   prevRowHeight?: number,
   *   nextRowHeight?: number,
   * }} [neighbors]
   * @returns {MountedRowEntry}
   */
  function buildMountedRow(row, ordinal, rowHeight, compactMode, neighborSig, neighbors = {}) {
    const commit = row.commit;
    const graph = graphModule();
    const isMerge = graph.isMergeCommit(commit);
    const compactMerge = compactMode === "compact";
    const refsOnlyMerge = compactMode === "refs";
    const element = document.createElement("div");
    element.className = compactMerge
      ? "git-graph-row git-graph-row-merge git-graph-row-compact"
      : refsOnlyMerge
        ? "git-graph-row git-graph-row-merge git-graph-row-merge-refs-only"
        : isMerge
          ? "git-graph-row git-graph-row-merge"
          : "git-graph-row";
    if (compactMerge) {
      element.style.setProperty("--git-row-height", `${rowHeight}px`);
    }
    if (compactMerge || refsOnlyMerge) {
      element.setAttribute("aria-label", commit.subject || "Merge commit");
    }
    element.dataset.revision = commit.id;
    element.dataset.ordinal = String(ordinal);
    element.setAttribute("role", "button");
    element.setAttribute("tabindex", "-1");
    if (commit.id === state.selectedId) {
      element.classList.add("selected");
      element.setAttribute("aria-current", "true");
    }

    const gutter = document.createElement("div");
    gutter.className = "git-graph-gutter";
    // The gutter is exactly this row's graph: the svg carries its own
    // width, and the gutter shrink-wraps it. A shared column would
    // reserve the widest row's lanes on every row — most of a panel's
    // width spent on empty lanes — and would also make every appended
    // page able to invalidate the rows above it.
    gutter.appendChild(
      graph.renderCommitGraph(row, {
        rowHeight,
        compact: compactMerge,
        prevRow: neighbors.prevRow ?? null,
        nextRow: neighbors.nextRow ?? null,
        prevRowHeight: neighbors.prevRowHeight,
        nextRowHeight: neighbors.nextRowHeight,
      }),
    );
    element.appendChild(gutter);

    if (!compactMerge) {
      const body = document.createElement("div");
      body.className = "git-graph-body";
      // Refs sit in their own group so they can yield space before the
      // subject does, and long before the age does: a row that cannot fit
      // everything should drop chip text, then ellipsize the subject, and
      // never push the age off the row.
      const rowRefs = commit.refs || [];
      const refs =
        rowRefs.length > 0
          ? renderRefBadges(rowRefs, "sibling", "compact", compactNavRefLabels(rowRefs))
          : "";
      if (refs) {
        const refsEl = document.createElement("span");
        refsEl.className = "git-graph-refs";
        refsEl.innerHTML = refs;
        body.appendChild(refsEl);
      }
      if (!refsOnlyMerge) {
        const subjectEl = document.createElement("span");
        subjectEl.className = "git-graph-subject";
        subjectEl.innerHTML = subjectHtml(commit.subject);
        body.appendChild(subjectEl);

        const metaEl = document.createElement("span");
        metaEl.className = "git-graph-meta";
        const resolvedAuthor = resolveCommitAuthor(commit);
        element.dataset.mbAuthorKey = `${resolvedAuthor.name}\0${resolvedAuthor.avatarUrl ?? ""}`;
        const pluginSdk = sdk();
        if (typeof pluginSdk?.actorIdentity === "function") {
          metaEl.appendChild(
            pluginSdk.actorIdentity(resolvedAuthor.name, {
              avatar: resolvedAuthor.avatarUrl,
              loading: "eager",
              iconOnly: true,
            }),
          );
        } else {
          const fallbackIdentity = document.createElement("span");
          fallbackIdentity.innerHTML = window.metabrowser.actorIdentityHtml(resolvedAuthor.name, {
            avatar: resolvedAuthor.avatarUrl,
            loading: "eager",
            iconOnly: true,
          });
          metaEl.appendChild(fallbackIdentity.firstElementChild ?? fallbackIdentity);
        }
        const ageSpan = window.MetabrowserFormatters?.ageLabel?.(document, commit.committed_at, {
          className: "git-graph-age",
        });
        if (ageSpan) {
          metaEl.appendChild(ageSpan);
        }
        body.appendChild(metaEl);
      }
      element.appendChild(body);
    }

    element.addEventListener("click", () => selectCommit(commit.id, { rowElement: element }));
    element.addEventListener("keydown", (event) =>
      handleCommitRowKeydown(event, element, commit.id),
    );
    element.addEventListener("mouseenter", () => scheduleHover(element, commit.id));
    element.addEventListener("mouseleave", () => cancelHover(commit.id));
    const item = document.createElement("div");
    item.className = "git-graph-item";
    if (compactMerge) {
      item.style.setProperty("--git-row-height", `${rowHeight}px`);
    }
    item.appendChild(element);
    const releaseCopy = window.metabrowser.mountRefMenus(element, item);
    return {
      ordinal,
      revision: commit.id,
      generation: historyGeneration,
      refColorsVersion,
      rowHeight,
      compactMode,
      neighborSig,
      item,
      rowElement: element,
      releaseCopy,
    };
  }

  /**
   * Compute (and memoize per distinct ref-corpus signature) the compacted visible labels
   * used ONLY by Commits navigation rows (`.git-graph-row`). Every other surface
   * (commit summary header, hover card, pull request header, Files revision selector)
   * keeps full-length ref labels.
   *
   * @param {MetabrowserGitRef[]} [rowRefs]
   * @returns {Map<string, string> | null}
   */
  function compactNavRefLabels(rowRefs = []) {
    const compactor = sdk()?.compactRefLabels;
    if (typeof compactor !== "function") {
      return null;
    }
    if (
      compactNavRefCache !== null &&
      compactNavRefCache.repoRefs === repoRefNames &&
      rowRefs.every((ref) => !ref.name || compactNavRefCache?.labels.has(ref.name))
    ) {
      return compactNavRefCache.labels;
    }
    if (state.loadedRefNames.size === 0 && state.rowCount > 0) {
      for (const pageNumber of state.pageCache.keys()) {
        const page = state.pageCache.peek(pageNumber);
        if (!page) {
          continue;
        }
        for (const commit of page.commits) {
          for (const ref of commit.refs || []) {
            if (ref.name) {
              state.loadedRefNames.add(ref.name);
            }
          }
        }
      }
    }
    /** @type {Set<string>} */
    const targets = new Set(state.loadedRefNames);
    for (const ref of rowRefs) {
      if (ref.name) {
        targets.add(ref.name);
      }
    }
    if (targets.size === 0) {
      return null;
    }
    const sortedTargets = [...targets].sort();
    const signature = sortedTargets.join("\0");
    if (
      compactNavRefCache !== null &&
      compactNavRefCache.repoRefs === repoRefNames &&
      compactNavRefCache.signature === signature
    ) {
      return compactNavRefCache.labels;
    }
    const labels = compactor(sortedTargets, { allLabels: repoRefNames });
    compactNavRefCache = { repoRefs: repoRefNames, signature, labels };
    return labels;
  }

  /**
   * @param {MetabrowserGitRef[]} refs
   * @param {"inline"|"sibling"|false} [menu]
   * @param {"compact"|"standard"} [size]
   * @param {ReadonlyMap<string, string> | null} [displayLabels]
   * @returns {string}
   */
  function renderRefBadges(refs, menu = "sibling", size = "compact", displayLabels = null) {
    return refs
      .map((ref) => {
        const displayLabel = displayLabels?.get(ref.name);
        return window.metabrowser.refChipHtml(ref.name, {
          label: ref.name,
          ...(displayLabel !== undefined && displayLabel !== ref.name ? { displayLabel } : {}),
          kind: ref.kind,
          head: ref.is_head,
          ref: ref.id,
          menu,
          size,
        });
      })
      .join("");
  }

  // ── Hover card ─────────────────────────────────────────────

  /**
   * @param {HTMLElement} rowElement
   * @param {string} revision
   */
  function scheduleHover(rowElement, revision) {
    if (hoverRevision !== revision) {
      cancelHover();
    } else if (hoverTimer !== null) {
      clearTimeout(hoverTimer);
    }
    hoverRevision = revision;
    // Both preparation and presentation wait for a stable target. Starting
    // detail and comparison requests on every pointer crossing made scrolling
    // the history compete with the commit the reader actually selected.
    hoverTimer = setTimeout(async () => {
      hoverTimer = null;
      // Hover still reads detail for the tooltip, but the current selection
      // already owns this comparison. Another preview owner invalidates the
      // claim, so returning to the same row can prepare it again.
      const selectedHere =
        state.selectedId === revision &&
        lastSelection?.revision === revision &&
        shell()?.isPreviewClaimCurrent(lastSelection.claim);
      // Join any in-flight shared comparison/detail fetch for `revision` BEFORE
      // preempting background warmup so a T2 flight for the hovered commit is
      // inherited rather than aborted.
      const preparation = selectedHere ? null : prepareRevision(revision, true);
      const warmup = sdk()?.warmup;
      const hoverPauseGen = selectedHere
        ? undefined
        : warmup?.pauseForNavigation?.("git-commit-intent");
      if (hoverPauseGen !== undefined) {
        const resumeHover = () => {
          if (warmup?.generation?.() === hoverPauseGen) {
            warmup.resumeWhenIdle?.();
          }
        };
        if (preparation) {
          void preparationSettled(preparation).finally(resumeHover);
        } else {
          resumeHover();
        }
      }
      // The size is asked beside the detail, so the card shows it when it is in by then; the
      // card is shown once and never redrawn for it, and a later hover has it kept.
      void fetchCommitSize(revision);
      let detail = await (preparation?.detail ?? fetchCommitDetail(revision));
      // The history was rebuilt while the detail was read: read it in this session, if
      // the hover is still wanted. A hover cancelled meanwhile, as by teardown, asks
      // nothing more.
      if (
        detail &&
        refsReadIn.get(detail) !== historyGeneration &&
        hoverRevision === revision &&
        rowElement.isConnected
      ) {
        detail = await fetchCommitDetail(revision);
      }
      if (!detail || refsReadIn.get(detail) !== historyGeneration) {
        return;
      }
      if (hoverRevision !== revision || !rowElement.matches(":hover")) {
        return;
      }
      sdk()?.tooltip?.show(renderCommitTooltip(detail), rowElement);
    }, HOVER_DEBOUNCE_MS);
  }

  function dismissHoverTooltip() {
    if (hoverTimer !== null) {
      clearTimeout(hoverTimer);
      hoverTimer = null;
    }
    // The history's tooltip, and no other surface's: a rebuild of the panel must not take
    // a Files row's from under the pointer (mb-alff).
    sdk()?.tooltip?.hide(panelElement());
    hoverRevision = null;
  }

  /** @param {string | null} [revision] */
  function cancelHover(revision = null) {
    if (revision !== null && hoverRevision !== revision) {
      return;
    }
    dismissHoverTooltip();
    cancelSpeculativePreparation(revision);
  }

  // ── Commit detail view ─────────────────────────────────────

  function clearPendingState() {
    if (pendingPreviewClaim !== null) {
      shell()?.endPreviewNavigation(pendingPreviewClaim);
      pendingPreviewClaim = null;
    }
  }

  /**
   * Stop work relinquished to another preview owner, retaining the useful DOM and history.
   *
   * The commit diff stays on screen until that owner's content replaces it, so it is
   * handed to the shell, which disposes it then as it does a retired pull-request page.
   * Its own keys end with it: a diff left mounted would keep `L` in Help on every later
   * page.
   *
   * @returns {(() => void) | null} Disposes the relinquished diff; null when none is mounted.
   */
  function cancelPending() {
    landingGeneration += 1;
    optimisticLanding = null;
    cancelPendingScrollFrame();
    // Another owner has the pane: a commit's row that waited for history is not revealed
    // over it (revealWaitingCommit).
    waitingReveal = null;
    clearPendingState();
    cancelHover();
    abortPreparation(preparationSlot);
    preparationSlot = null;
    const store = gitSurfaceStore();
    if (store?.active()?.tab === "git") {
      store.cancelStage();
      unlinkCommitBodies();
      return null;
    }
    store?.cancelStage();
    const relinquished = commitDiffHandle;
    commitDiffHandle = null;
    releaseMountedSummary();
    unlinkCommitBodies();
    relinquished?.cancelPending?.();
    return relinquished ? () => relinquished.dispose?.() : null;
  }

  /** @returns {Promise<void>} */
  function afterNextPaint() {
    if (typeof requestAnimationFrame !== "function") {
      return Promise.resolve();
    }
    return new Promise((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    });
  }

  /** A GitHub commit URL for a missing local object, from the served repository identity.
   * @param {string} revision
   */
  function missingCommitGitHubUrl(revision) {
    const repository = sdk()?.repository;
    if (repository?.host !== "github.com" || !FULL_COMMIT_ID.test(revision)) {
      return null;
    }
    const { owner, name } = repository;
    if (
      !/^[A-Za-z0-9-]{1,39}$/.test(owner) ||
      !/^[A-Za-z0-9._-]{1,100}$/.test(name) ||
      name === "." ||
      name === ".."
    ) {
      return null;
    }
    return `https://github.com/${owner}/${name}/commit/${revision}`;
  }

  /**
   * The preview for a commit the repository does not have, or could not be asked about.
   *
   * @param {MetabrowserMissingCommitModel} model
   * @param {(() => void) | null} retry
   * @param {string | null} [githubUrl]
   */
  function missingCommitNode(model, retry, githubUrl = null) {
    const node = document.createElement("div");
    node.className = "preview-empty preview-error git-commit-missing";
    node.dataset.state = model.state;
    node.setAttribute("role", model.state === "pending" ? "status" : "alert");
    if (model.state === "pending" && !model.title) {
      const spoken = model.ariaLabel || "Fetching this commit";
      const progress = sdk()?.createLoadingProgress?.("missing", spoken, document);
      if (progress) {
        node.appendChild(progress);
      } else {
        const fallback = document.createElement("div");
        fallback.className = "recent-loading mb-delayed-loading";
        fallback.setAttribute("role", "status");
        fallback.setAttribute("aria-label", spoken);
        node.appendChild(fallback);
      }
    } else if (model.title) {
      const title = document.createElement("strong");
      title.className = "preview-error-title";
      title.textContent = model.title;
      node.appendChild(title);
    }
    if (model.detail) {
      const detail = document.createElement("span");
      detail.className = "preview-error-detail";
      detail.textContent = model.detail;
      node.appendChild(detail);
    }
    if (model.retry && retry !== null) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn git-commit-missing-retry";
      button.textContent = "Retry";
      button.addEventListener("click", retry);
      node.appendChild(button);
    }
    if (githubUrl !== null) {
      const link = document.createElement("a");
      link.textContent = "View on GitHub";
      link.setAttribute("href", githubUrl);
      link.setAttribute("target", "_blank");
      link.setAttribute("rel", "noopener noreferrer");
      sdk()?.decorateExternalLink?.(link);
      node.appendChild(link);
    }
    return node;
  }

  /**
   * Say what is known about a commit the repository does not have, instead of that it
   * could not be loaded. A folder's repository simply lacks it. A served mirror may only
   * not have fetched it yet: static/source-freshness.js asks the page's freshness
   * controller for the fetch such a commit waits for and then opens the commit or says
   * why not. A page asks for that fetch by itself only when the mirror is older than
   * the freshness window; Retry, the reader's own click, always asks.
   *
   * Resolves once the first state is painted, so the pane stays busy until it shows
   * one. On a mirror a fetch from the origin goes on after that, and the view repaints
   * when it ends.
   *
   * @param {string} revision
   * @param {MetabrowserPreviewClaim} previewClaim
   * @param {{retry?: boolean}} [options]
   */
  async function showMissingCommit(revision, previewClaim, options = {}) {
    const bridge = shell();
    if (!bridge) {
      return;
    }
    const current = () =>
      state.selectedId === revision && bridge.isPreviewClaimCurrent(previewClaim);
    /** @type {() => void} */
    let painted = () => {};
    /** @type {Promise<void>} */
    const firstPaint = new Promise((resolve) => {
      painted = resolve;
    });
    const githubUrl = missingCommitGitHubUrl(revision);
    /** @param {MetabrowserMissingCommitModel} model */
    const paint = (model) => {
      if (current()) {
        const retry = () => void showMissingCommit(revision, previewClaim, { retry: true });
        bridge.renderPreviewNode(missingCommitNode(model, retry, githubUrl), previewClaim);
      }
      painted();
    };
    /** @type {MetabrowserSourceFreshnessController | null} */
    let controller = null;
    try {
      controller = await bridge.sourceFreshness();
    } catch {
      controller = null;
    }
    const freshness = window.MetabrowserSourceFreshness;
    if (!current()) {
      return;
    }
    if (controller === null || !freshness) {
      paint({
        state: "not_found",
        title: "This commit was not found.",
        detail: "This commit is not in the repository.",
        retry: false,
      });
      return;
    }
    void freshness
      .openMissingCommit(
        controller,
        {
          load: async () => {
            // A slot that found the commit missing holds that answer; ask again.
            if (preparationSlot?.revision === revision) {
              abortPreparation(preparationSlot);
              preparationSlot = null;
            }
            missingRevisions.delete(revision);
            const preparation = prepareRevision(revision, false);
            const detail = preparation ? await preparation.detail : null;
            if (!detail) {
              // Absent is an answer about the commit; anything else is a failed request.
              return missingRevisions.has(revision) ? "missing" : "failed";
            }
            if (current()) {
              await renderCommitDetail(detail, previewClaim, preparation);
            }
            return "found";
          },
          paint,
          isCurrent: current,
          now: () => Date.now(),
        },
        { retry: options.retry === true },
      )
      .catch((error) => {
        console.error("metabrowser git panel: opening a fetched commit failed", error);
      })
      .finally(painted);
    await firstPaint;
  }

  /**
   * Say what an address with a short commit ID or a ref name needs, instead of that the
   * commit could not be loaded.
   *
   * @param {MetabrowserPreviewClaim} previewClaim
   */
  function showRevisionNotFull(previewClaim) {
    shell()?.renderPreviewNode(
      missingCommitNode(
        {
          state: "not_full",
          title: "This address needs the full commit ID.",
          detail: "Use the commit’s full lowercase ID in the address, or open it from its row.",
          retry: false,
        },
        null,
      ),
      previewClaim,
    );
  }

  /**
   * @param {string} revision
   * @param {{
   *   fromRoute?: boolean,
   *   rowElement?: HTMLElement,
   *   file?: string,
   *   displayRevision?: string,
   *   forceReload?: boolean,
   * }} [options]
   *   `fromRoute` when the URL is already this commit (restore on load), so
   *   the route is not rewritten. Pointer and keyboard paths pass their row
   *   so immediate feedback does not search the mounted history.
   */
  async function selectCommit(revision, options = {}) {
    const bridge = shell();
    if (!bridge) {
      return;
    }
    const targetFile = typeof options.file === "string" && options.file ? options.file : "";
    selectionCount += 1;
    /** @type {number | null} */
    let selectionClaim = null;
    /** @type {HTMLElement | null} */
    let selectedRowForAnchor = null;
    /** @type {RevisionPreparation | null} */
    let selectedPreparation = null;
    /** @type {number | undefined} */
    let warmupPauseGen;
    const warmup = sdk()?.warmup;
    return measureAsync(
      "gitRevision:selectToReady",
      async () => {
        const feedback = measure(
          "gitRevision:selectionFeedback",
          () => {
            const { previewClaim, retainedPreview } = measure(
              "gitRevision:selectionFeedback:pending",
              () => {
                clearPendingState();
                const claim = bridge.claimPreview("git");
                selectionClaim = claim;
                lastSelection = { revision, claim };
                const retained = bridge.beginPreviewNavigation(claim);
                pendingPreviewClaim = claim;
                return { previewClaim: claim, retainedPreview: retained };
              },
              { revision },
            );
            selectionClaim = previewClaim;
            const revisionChanged = state.selectedId !== revision;
            measure(
              "gitRevision:selectionFeedback:route",
              () => {
                // A commit is a selection like any other, so it owns the URL while
                // it is shown: /commit/<rev> (Browser URL Grammar). Replacing rather
                // than pushing matches the tree's skim rule — walking a history list
                // must not bury the reader's entry point.
                const routes = window.MetabrowserNavigationRoute;
                if (
                  routes &&
                  !options.fromRoute &&
                  typeof window.history?.replaceState === "function"
                ) {
                  window.history.replaceState(
                    null,
                    "",
                    routes.commitHref(revision, targetFile || undefined),
                  );
                  bridge.rememberMainTabAddress();
                }
                state.selectedId = revision;
              },
              { revision },
            );
            measure(
              "gitRevision:selectionFeedback:rows",
              () => {
                const mountedPanel = panelElement();
                const priorRow =
                  mountedPanel instanceof HTMLElement
                    ? mountedPanel.querySelector(".git-graph-row.selected")
                    : null;
                const matchedRow =
                  options.rowElement?.dataset.revision === revision
                    ? options.rowElement
                    : mountedPanel
                      ? commitRows(mountedPanel).find((row) => row.dataset.revision === revision)
                      : null;
                const selectedRow = matchedRow instanceof HTMLElement ? matchedRow : null;
                selectedRowForAnchor = selectedRow;
                if (priorRow instanceof HTMLElement && priorRow !== selectedRow) {
                  priorRow.classList.remove("selected");
                  priorRow.removeAttribute("aria-current");
                }
                if (selectedRow) {
                  selectedRow.classList.add("selected");
                  selectedRow.setAttribute("aria-current", "true");
                  const ordinal = Number(selectedRow.dataset.ordinal);
                  if (Number.isSafeInteger(ordinal)) {
                    state.focusedOrdinal = ordinal;
                  }
                }
              },
              { revision },
            );
            return { previewClaim, retainedPreview, revisionChanged };
          },
          { revision },
        );
        const { previewClaim, retainedPreview, revisionChanged } = feedback;
        const store = gitSurfaceStore();
        if (!options.forceReload && FULL_COMMIT_ID.test(revision) && store) {
          const scope = gitSurfaceScope();
          const trustMode = gitTrustMode();
          store.evict(
            (entry) =>
              entry.tab === "git" &&
              (entry.validator.sourceScope !== scope || entry.validator.trustMode !== trustMode),
          );
          const key = gitSurfaceKey(revision);
          const retained = store.acquire(key);
          if (retained && !retained.disposed) {
            const wasAlreadyActive = store.active() === retained;
            const displayRevision = options.displayRevision || lastSelection?.revision || revision;
            const resumed = store.resume(key, {
              claim: previewClaim,
              restoreScroll: !targetFile,
              suppressScrollRestore: Boolean(targetFile),
              previewOwner: "git",
              paneAttrs: { scrollAddress: window.location?.pathname ?? "" },
              onBeforeResume: () => {
                window.MetabrowserSurfaceStore?.clearUnmanagedHosts?.(
                  document.getElementById("preview-pane"),
                );
              },
              routeContext: {
                revision: displayRevision,
                fullSha: revision,
                file: targetFile,
                historyGeneration,
              },
            });
            if (resumed) {
              if (wasAlreadyActive) {
                const activeStage = resumed.host.querySelector(".git-commit-stage");
                if (activeStage instanceof HTMLElement) {
                  activeStage.dataset.revision = displayRevision;
                  syncCommitCounterpart(activeStage, revision);
                }
                if (targetFile) {
                  commitDiffHandle?.scrollToFile?.(targetFile);
                }
              }
              if (pendingPreviewClaim === previewClaim) {
                clearPendingState();
              }
              warmupPauseGen = warmup?.pauseForNavigation?.("git-commit-intent");
              cancelActiveWarmup();
              scheduleAdjacentCommitWarmup(revision, historyGeneration);
              return;
            }
          }
        }
        if (revisionChanged && store?.active()?.tab !== "git") {
          // Keep the prior DOM as the handoff surface, but stop its deferred
          // hydration and syntax work from competing with the selected diff.
          // Pointer and keyboard paths have already updated their exact two
          // rows and the claim-owned busy state before this bounded cancellation
          // work. Store-managed git surfaces suspend atomically on commit/resume.
          commitDiffHandle?.cancelPending?.();
        }

        const preparation = prepareRevision(revision, false);
        // Preempt background warmup AFTER `prepareRevision` joins any shared in-flight
        // comparison fetch for `revision`, so clicking a commit already being warmed
        // inherits its in-flight fetch while aborting any unrelated background work.
        warmupPauseGen = warmup?.pauseForNavigation?.("git-commit-intent");
        cancelActiveWarmup();
        selectedPreparation = preparation;
        if (!preparation) {
          clearPendingState();
          return;
        }
        if (!retainedPreview) {
          // The shared CSS delays this initial status. Install it before staging:
          // a later timer could remove the connected mount or overwrite a ready
          // commit while the browser defers its paint callbacks.
          const loading = bridge.renderPreviewHtml(
            '<div class="loading mb-delayed-loading"><div class="spinner"></div>' +
              '<span class="sr-only">Loading commit…</span></div>',
            previewClaim,
          );
          if (loading) {
            bridge.beginPreviewNavigation(previewClaim);
          }
        }

        const detail = await preparation.detail;
        // A different commit or another preview owner won while this request
        // was in flight.
        if (state.selectedId !== revision || !bridge.isPreviewClaimCurrent(previewClaim)) {
          return;
        }
        if (!detail) {
          if (gitSurfaceStore()?.active()?.tab !== "git") {
            disposeCommitDiff();
          }
          if (missingRevisions.has(revision)) {
            // Waits for the first state only, so the pane stays busy until it shows
            // one; a mirror's fetch from the origin continues after it.
            await showMissingCommit(revision, previewClaim);
          } else if (refusedRevision === revision) {
            showRevisionNotFull(previewClaim);
          } else {
            bridge.renderPreviewHtml(
              '<div class="preview-empty">Could not load this commit.</div>',
              previewClaim,
            );
          }
          if (pendingPreviewClaim === previewClaim) {
            clearPendingState();
          }
          return;
        }
        await renderCommitDetail(detail, previewClaim, preparation, {
          ...(targetFile ? { file: targetFile } : {}),
          ...(options.displayRevision ? { displayRevision: options.displayRevision } : {}),
        });
        if (state.selectedId === revision && bridge.isPreviewClaimCurrent(previewClaim)) {
          await afterNextPaint();
          if (pendingPreviewClaim === previewClaim) {
            clearPendingState();
          }
          scheduleAdjacentCommitWarmup(revision, historyGeneration);
        }
      },
      { revision },
    ).finally(() => {
      // A render while the commit loaded replaced the row, and anchored the list's own; the
      // replaced row keeps its old window as a parent, so only the document can say so.
      if (state.selectedId === revision && selectedRowForAnchor?.isConnected === true) {
        measure(
          "gitRevision:rowAnchor",
          () => {
            if (selectedRowForAnchor?.isConnected === true) {
              const list = panelElement()?.querySelector(".git-graph-list");
              if (list instanceof HTMLElement) {
                setCommitRowAnchor(list, selectedRowForAnchor);
              }
            }
          },
          { revision },
        );
      }
      if (selectionClaim !== null && pendingPreviewClaim === selectionClaim) {
        clearPendingState();
      }
      if (preparationSlot === selectedPreparation && !preparationSlot?.speculative) {
        preparationSlot = null;
      }
      if (warmupPauseGen !== undefined && warmup?.generation?.() === warmupPauseGen) {
        warmup.resumeWhenIdle?.();
      }
    });
  }

  /**
   * @param {MetabrowserGitCommitDetail} detail
   * @param {number} [claim]
   * @param {RevisionPreparation | null} [preparation]
   * @param {{file?: string, displayRevision?: string}} [options]
   */
  async function renderCommitDetail(detail, claim, preparation = null, options = {}) {
    const bridge = shell();
    if (!bridge) {
      return;
    }
    const previewClaim = claim ?? bridge.claimPreview("git");
    const commit = detail.commit;
    const stats = detail.stats || {};
    const files = detail.files || [];

    let html = `<div class="git-commit-view" data-revision="${escapeHtml(commit.id)}">`;
    html += renderCommitSummary(detail);

    // Files outside the served root are the one thing the comparison
    // below cannot show: it renders paths this server can open, and
    // hiding the rest would misreport what the commit changed.
    const external = files.filter((file) => file.outside_root);
    if (external.length) {
      html += '<div class="git-commit-files">';
      html += '<div class="git-commit-files-summary">';
      // A count summary of the list under it: its number bold (docs/design-system.md,
      // "Count Summaries Bold Their Numbers"), and the count and its words one item of the
      // flex line, so its gap does not part them.
      html += `<span>${window.MetabrowserFormatters.countPartsHtml([
        { number: String(external.length) },
        ` file${external.length === 1 ? "" : "s"} outside this folder`,
      ])}</span>`;
      html += "</div>";
      html += external.map(renderFileRow).join("");
      html += "</div>";
    }
    if (detail.files_truncated) {
      // Say what was cut. A silently shortened list reads as a complete
      // one, which is the worse failure.
      html += `<div class="git-commit-file git-commit-file-note">This commit changes ${
        stats.files_changed || files.length
      } files; only some of them are shown below.</div>`;
    }
    // The commit's diff is rendered by the diff plugin's own view over
    // this commit's first-parent comparison — the history view composes
    // the comparison layer instead of growing a diff surface of its own
    // (arch-plugin-system.md, the general diff rendering plan).
    html += '<div class="git-commit-diff metabrowser-diff-host"></div>';
    html += "</div>";

    const stage = document.createElement("div");
    stage.className = "git-commit-stage";
    stage.dataset.revision = options.displayRevision || lastSelection?.revision || commit.id;
    measure(
      "gitRevision:commitMarkup",
      () => {
        stage.innerHTML = html;
      },
      { revision: commit.id },
    );
    const stageByline = stage.querySelector(".git-commit-byline");
    applyCommitByline(stageByline, commit);
    void loadContributorIdentities();
    const diffPreparation = preparation ?? {
      ...beginDiffPreparation(commit.id, null),
    };
    const store = gitSurfaceStore();
    if (store && FULL_COMMIT_ID.test(commit.id)) {
      const surfaceStage = store.stage({
        key: gitSurfaceKey(commit.id),
        tab: "git",
        kind: "git",
        claim: previewClaim,
        retainable: true,
        preferDetached: false,
      });
      surfaceStage.host.appendChild(stage);
      /** @type {SurfaceEntry | null} */
      let committedEntry = null;
      void placeCommitBody(stage, detail).then(() => {
        const activeStore = gitSurfaceStore();
        const host = committedEntry?.host ?? stage.parentElement;
        if (activeStore && host) {
          activeStore.updateEntryMeta(host, {
            preferDetached: commitHasGlobalIds(host) || committedEntry?.preferDetached === true,
          });
        }
      });
      void placeCommitSize(stage, detail);
      let committed = false;
      try {
        const nextHandle = await mountCommitDiff(
          stage,
          commit.id,
          diffPreparation,
          previewClaim,
          commitTotals(stats),
        );
        if (
          state.selectedId !== commit.id ||
          !bridge.isPreviewClaimCurrent(previewClaim) ||
          !store.isStageCurrent(surfaceStage.host)
        ) {
          nextHandle?.dispose?.();
          unlinkCommitBodiesIn(stage);
          store.cancelStage(surfaceStage);
          return;
        }

        wireCommitFileNavigation(stage);
        const identity = stage.querySelector(".git-commit-identity");
        const mountedByline = stage.querySelector(".git-commit-byline");
        // A detail the cache did not hand out is the caller's, which vouches for it.
        const generation = refsReadIn.get(detail) ?? historyGeneration;
        /** @type {MountedSummary | null} */
        const summary = identity
          ? {
              token: ++summaryMounts,
              revision: commit.id,
              commit,
              refs: refsKey(commit.refs),
              generation,
              identity,
              byline: mountedByline instanceof HTMLElement ? mountedByline : null,
            }
          : null;
        let entryDisposed = false;

        /** @type {SurfaceLifecycle} */
        const lifecycle = {
          suspend() {
            const activeStore = gitSurfaceStore();
            const host = committedEntry?.host ?? stage.parentElement;
            if (activeStore && host && committedEntry) {
              const hasIds = commitHasGlobalIds(host);
              activeStore.updateEntryMeta(host, {
                preferDetached: hasIds || committedEntry.preferDetached,
              });
            }
            nextHandle?.suspend?.();
            if (commitDiffHandle === nextHandle) {
              commitDiffHandle = null;
            }
            if (summary && mountedSummary === summary) {
              releaseMountedSummary(summary);
            }
            sdk()?.tooltip?.hide?.(stage);
          },
          resume(ctx) {
            if (entryDisposed) {
              return;
            }
            stage.dataset.revision =
              typeof ctx?.revision === "string" && ctx.revision
                ? ctx.revision
                : lastSelection?.revision || commit.id;
            commitDiffHandle = nextHandle || null;
            mountedSummary = summary;
            if (summary?.byline) {
              applyCommitByline(summary.byline, commit);
            }
            if (summary && summary.generation !== historyGeneration) {
              const cachedDetail = detailCache.get(commit.id);
              if (cachedDetail && refsReadIn.get(cachedDetail) === historyGeneration) {
                applySummaryRefs(summary, cachedDetail.commit.refs, historyGeneration);
              } else {
                void revalidateMountedSummary();
              }
            }
            syncCommitCounterpart(stage, commit.id);
            nextHandle?.resume?.();
            const file = typeof ctx?.file === "string" && ctx.file ? ctx.file : "";
            if (file) {
              nextHandle?.scrollToFile?.(file);
            }
          },
          dispose() {
            if (entryDisposed) {
              return;
            }
            entryDisposed = true;
            if (commitDiffHandle === nextHandle) {
              commitDiffHandle = null;
            }
            if (summary && mountedSummary === summary) {
              releaseMountedSummary(summary);
            }
            nextHandle?.dispose?.();
            unlinkCommitBodiesIn(stage);
          },
        };

        const cacheKey = comparisonCacheKey({ revision: commit.id });
        const cachedComparison = cacheKey === null ? undefined : comparisonCache.get(cacheKey);
        const rawPayloadBytes = (cachedComparison?.bytes ?? 0) + (detail.body?.length ?? 0);
        const previewPaneEl = document.getElementById("preview-pane");
        const prevScrollAddress = previewPaneEl?.dataset?.scrollAddress ?? "";
        const scrollAddress = window.location?.pathname ?? "";
        const entry = store.commit(surfaceStage, {
          validator: {
            sourceScope: gitSurfaceScope(),
            trustMode: gitTrustMode(),
            historyGeneration,
            headSha: state.headRevision ?? null,
            recordRevision: commit.id,
          },
          lifecycle,
          paneAttrs: { scrollAddress },
          previewOwner: "git",
          retainable: true,
          preferDetached: commitHasGlobalIds(surfaceStage.host),
          rawPayloadBytes,
        });
        if (!entry) {
          nextHandle?.dispose?.();
          unlinkCommitBodiesIn(stage);
          return;
        }
        committedEntry = entry;
        committed = true;
        store.updateEntryMeta(surfaceStage.host, {
          preferDetached: commitHasGlobalIds(surfaceStage.host) || entry.preferDetached,
        });
        const targetFile = typeof options.file === "string" && options.file ? options.file : "";
        if (previewPaneEl && !targetFile && prevScrollAddress !== scrollAddress) {
          previewPaneEl.scrollTop = 0;
        }
        const previousUnmanaged = commitDiffHandle;
        commitDiffHandle = nextHandle || null;
        if (previousUnmanaged && previousUnmanaged !== nextHandle) {
          previousUnmanaged.dispose?.();
        }
        unlinkCommitBodies(stage);
        mountedSummary = summary;
        syncCommitCounterpart(stage, commit.id);
        if (mountedSummary?.byline) {
          applyCommitByline(mountedSummary.byline, commit);
        }
        void revalidateMountedSummary();
        if (targetFile) {
          nextHandle?.scrollToFile?.(targetFile);
        }
      } finally {
        if (!committed) {
          store.cancelStage(surfaceStage);
        }
      }
      return;
    }

    // Before the stage is shown: a kept render is in place at once, and one on its way
    // lands in the stage or the page, whichever holds the body when it comes.
    void placeCommitBody(stage, detail);
    void placeCommitSize(stage, detail);
    // Keep the previous view visible while the diff measures a connected,
    // inert stage. A detached mount has no viewport geometry and draws every
    // hydrated file when its first width arrives.
    const unstage = bridge.stagePreviewNode(stage, previewClaim);
    if (!unstage) {
      return;
    }
    try {
      const nextHandle = await mountCommitDiff(
        stage,
        commit.id,
        diffPreparation,
        previewClaim,
        commitTotals(stats),
      );
      if (state.selectedId !== commit.id || !bridge.isPreviewClaimCurrent(previewClaim)) {
        nextHandle?.dispose?.();
        return;
      }

      wireCommitFileNavigation(stage);
      const preview = bridge.renderPreviewNode(stage, previewClaim);
      if (!preview) {
        nextHandle?.dispose?.();
        return;
      }
      const previousHandle = commitDiffHandle;
      commitDiffHandle = nextHandle || null;
      previousHandle?.dispose?.();
      unlinkCommitBodies(stage);
      syncCommitCounterpart(stage, commit.id);
      const identity = stage.querySelector(".git-commit-identity");
      const mountedByline = stage.querySelector(".git-commit-byline");
      // A detail the cache did not hand out is the caller's, which vouches for it.
      const generation = refsReadIn.get(detail) ?? historyGeneration;
      mountedSummary = identity
        ? {
            token: ++summaryMounts,
            revision: commit.id,
            commit,
            refs: refsKey(commit.refs),
            generation,
            identity,
            byline: mountedByline instanceof HTMLElement ? mountedByline : null,
          }
        : null;
      // Re-apply resolved identity in case offline contributor lookup settled while diff mounted.
      if (mountedSummary?.byline) {
        applyCommitByline(mountedSummary.byline, commit);
      }
      // Staged in an older session, as when the history was rebuilt while the diff's
      // assets loaded: confirm its refs now.
      void revalidateMountedSummary();
      const targetFile = typeof options.file === "string" && options.file ? options.file : "";
      if (targetFile) {
        nextHandle?.scrollToFile?.(targetFile);
      }
    } finally {
      unstage();
    }
  }

  /**
   * The page address the commit's View on GitHub counterpart corresponds to: the current
   * pathname when it names this commit (including `/commit/<rev>/<file>`), else the
   * commit's own route.
   *
   * @param {string} revision
   * @returns {string | null}
   */
  function commitCounterpartPage(revision) {
    const routes = window.MetabrowserNavigationRoute;
    if (!routes) {
      return null;
    }
    const pathname = window.location?.pathname ?? "";
    return routes.parseCommit(pathname)?.revision === revision
      ? pathname
      : routes.commitHref(revision);
  }

  /**
   * Ask for the commit page's View on GitHub button (plugin-sdk-views.js, mountCounterpart),
   * which the server answers for the page: the commit, or one of its files when the address
   * names one. The page is the address when the address names this commit, and the commit's
   * own route otherwise.
   *
   * @param {HTMLElement} root
   * @param {string} revision
   * @param {string | null} [pageOverride]
   * @returns {boolean}
   */
  function mountCommitCounterpart(root, revision, pageOverride = null) {
    const slot = root.querySelector(".git-commit-header .view-header-end[data-counterpart]");
    if (!slot || typeof window.metabrowser?.mountCounterpart !== "function") {
      return false;
    }
    const page = pageOverride ?? commitCounterpartPage(revision);
    if (!page) {
      return false;
    }
    void window.metabrowser.mountCounterpart(slot, page);
    return true;
  }

  /**
   * Mount the commit counterpart only when the target page pathname changed since this
   * stage last mounted it.
   *
   * @param {HTMLElement} root
   * @param {string} revision
   */
  function syncCommitCounterpart(root, revision) {
    const nextPage = commitCounterpartPage(revision);
    if (nextPage === null || counterpartPageByStage.get(root) === nextPage) {
      return;
    }
    if (mountCommitCounterpart(root, revision, nextPage)) {
      counterpartPageByStage.set(root, nextPage);
    }
  }

  /** @param {HTMLElement} root */
  function wireCommitFileNavigation(root) {
    for (const element of root.querySelectorAll(".git-commit-file[data-path]")) {
      element.addEventListener("click", () => {
        const path = element instanceof HTMLElement ? element.dataset.path : null;
        if (path) {
          // The documented navigation namespace. The `metabrowser:open-path`
          // event this used to dispatch was removed with the SDK 0.2 break,
          // with no shim, so dispatching it now navigates nowhere.
          void window.MetabrowserNavigationRoute.navigation.open({ path });
        }
      });
    }
  }

  /**
   * Mount the diff view for one commit, disposing any previous mount.
   *
   * @param {HTMLElement} preview
   * @param {string} revision
   * @param {{assets: Promise<void>, comparison?: Promise<unknown>}} preparation
   * @param {MetabrowserPreviewClaim} claim
   * @param {ReturnType<typeof commitTotals>} [totals] The commit's own totals, which its Diff
   *   summary says where the comparison's list of files is cut short at its bound (A3 of review
   *   A on #470).
   * @returns {Promise<MetabrowserDiffViewHandle | null>}
   */
  async function mountCommitDiff(preview, revision, preparation, claim, totals = null) {
    const host = preview.querySelector(".git-commit-diff");
    const bridge = shell();
    if (!(host instanceof HTMLElement) || !bridge) {
      return null;
    }
    const pluginSdk = sdk();
    if (!pluginSdk) {
      host.remove();
      return null;
    }
    // Another owner removes the staged node immediately. Never invoke the
    // renderer on that detached tree when its earlier preparation resolves.
    const current = () =>
      state.selectedId === revision && bridge.isPreviewClaimCurrent(claim) && host.isConnected;
    try {
      await preparation.assets;
      if (!current()) {
        return null;
      }
      const view = pluginSdk.getRegisteredView("diff", "diff");
      if (!view) {
        // The diff plugin is absent: the file list above still stands on
        // its own, so say nothing rather than showing an empty frame.
        host.remove();
        return null;
      }
      return await measureAsync(
        "gitRevision:diffMount",
        async () => {
          const raw = await preparation.comparison;
          if (!current()) {
            return null;
          }
          // The Diff summary at the page's top, under the commit's identity (mb-pb35).
          const summaryHost = preview.querySelector(".git-commit-diff-summary");
          return /** @type {MetabrowserDiffViewHandle | null} */ (
            await view.render(host, {
              revision,
              raw,
              ...(summaryHost instanceof HTMLElement ? { summaryHost } : {}),
              ...(totals === null ? {} : { summaryTotals: totals }),
            })
          );
        },
        { revision },
      );
    } catch (_error) {
      host.textContent = "Could not load this commit's diff.";
      return null;
    }
  }

  function disposeCommitDiff() {
    commitDiffHandle?.dispose?.();
    commitDiffHandle = null;
    releaseMountedSummary();
    unlinkCommitBodies();
  }

  /**
   * @param {MetabrowserGitFileChange} file
   * @returns {string}
   */
  function renderFileRow(file) {
    const classes = ["git-commit-file", `git-file-${escapeHtml(file.status)}`];
    // Files outside the served root are shown — hiding them would
    // misreport what the commit changed — but are not navigable, since
    // the safe-path layer would refuse to open them.
    const navigable = !file.outside_root && file.status !== "deleted";
    if (!navigable) {
      classes.push("git-commit-file-inert");
    }
    const tag = navigable ? "button" : "div";
    const attrs = navigable ? ` type="button" data-path="${escapeHtml(file.path)}"` : "";

    // A binary file says so; any other its lines as every lines summary says them, through
    // the shell's one component (formatters.js, `changeLine`; mb-ox6a).
    const formatters = window.MetabrowserFormatters;
    const counts = file.binary
      ? '<span class="git-stat-binary">binary</span>'
      : formatters.changeLineHtml(
          formatters.changeLine(
            { statuses: [], additions: file.additions ?? 0, deletions: file.deletions ?? 0 },
            formatters.formatInteger,
          ),
        );

    let name = escapeHtml(file.path);
    if (file.old_path) {
      name = `${escapeHtml(file.old_path)} → ${name}`;
    }

    return (
      `<${tag} class="${classes.join(" ")}"${attrs}>` +
      `<span class="git-file-status file-change-status" data-file-status="${escapeHtml(file.status)}" data-tip-text="${escapeHtml(file.status)}">` +
      `${escapeHtml(file.status.charAt(0).toUpperCase())}</span>` +
      `<span class="git-file-path">${name}</span>${counts}</${tag}>`
    );
  }

  // ── Paging on scroll ───────────────────────────────────────

  function cancelPendingScrollFrame() {
    if (scrollFrameId !== null) {
      if (typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(scrollFrameId);
      }
      scrollFrameId = null;
    }
  }

  function flushTreeScroll() {
    scrollFrameId = null;
    const content = historyScroller();
    const panel = panelElement();
    if (!content || !panel || panel.style.display === "none") {
      return;
    }
    renderVirtualRows();
    if (state.loading || state.failed || !state.cursor) {
      return;
    }
    const remaining = content.scrollHeight - content.scrollTop - content.clientHeight;
    if (remaining < PAGE_AHEAD_PX) {
      void loadNextPage(false);
    }
  }

  function onTreeScroll() {
    const content = historyScroller();
    const panel = panelElement();
    if (!content || !panel || panel.style.display === "none") {
      cancelPendingScrollFrame();
      return;
    }
    if (typeof requestAnimationFrame !== "function") {
      flushTreeScroll();
      return;
    }
    if (scrollFrameId !== null) {
      return;
    }
    scrollFrameId = requestAnimationFrame(flushTreeScroll);
  }

  // ── Lifecycle ──────────────────────────────────────────────

  function cancelActiveWarmup() {
    warmupRunGeneration += 1;
    cancelWarmupYield?.();
    cancelWarmupYield = null;
    warmupAbortController?.abort();
    warmupAbortController = null;
  }

  function cancelPendingIdleWarmup() {
    cancelIdleWarmup?.();
    cancelIdleWarmup = null;
    cancelAdjacentWarmup?.();
    cancelAdjacentWarmup = null;
    sdk()?.warmup?.cancelScope?.("panel:git");
    cancelActiveWarmup();
  }

  /** @param {PanelState} current */
  function disposeHistoryState(current) {
    releaseRowCopies();
    rowDataVersion += 1;
    current.pageCache.dispose();
    current.virtualWindow.dispose();
  }

  function resetHistoryRequests() {
    cancelPendingIdleWarmup();
    cancelPendingScrollFrame();
    historyAbortController.abort();
    historyAbortController = new AbortController();
    historyGeneration += 1;
    repoHeadCheckInFlight = null;
    warmedRevisions.clear();
    warmupFailedAt.clear();
    rowDataVersion += 1;
    // The summary on screen drops its refs the moment a new session begins, before any
    // read that could fail: until that session's row or a read in it confirms them, it
    // shows none (revalidateMountedSummary).
    if (mountedSummary) {
      dropSummaryRefs(mountedSummary);
    }
    wantedRange = null;
    rangeLoadPromise = null;
  }

  /**
   * Rebuild an invalid or expired server session without replacing the
   * already-rendered selected commit detail. Partial rows are discarded
   * before the new walk starts, and the prior logical position is rebuilt
   * up to a bounded replay depth.
   */
  async function recoverHistorySession() {
    // Recovery itself issues page requests, and one of those can come
    // back 400/409/410 while refs are churning — without this guard that
    // response recurses through a fresh refresh-and-replay cycle with no
    // depth bound.
    if (recoveringSession) {
      return;
    }
    recoveringSession = true;
    try {
      const selectedId = state.selectedId;
      const selectionsBefore = selectionCount;
      const landingsBefore = landingGeneration;
      // A neutral Commits landing waiting on this walk wants the newest row, ordinal zero,
      // not the position the expired session had (landOnNewestCommit).
      const landing = newestLanding;
      const forLanding = landing !== null;
      // The new walk replays its prefix one request per page, so the
      // restored position must be bounded: the cache retains at most
      // PAGE_CACHE_PAGES pages anyway, and at the measured 13-70 ms per
      // page request this cap costs well under a second. A deeper
      // pre-expiry position lands at the cap instead of issuing one
      // request per LOG_LIMIT rows of unbounded prefix.
      const restoreOrdinal = forLanding
        ? 0
        : Math.min(
            Math.max(0, state.focusedOrdinal ?? state.mountedRange?.visibleStart ?? 0),
            PAGE_CACHE_PAGES * LOG_LIMIT - 1,
          );
      await refreshHistory({ preserveDetail: true, selectedId });
      // Recovery may place the list only while nothing has placed it or taken it since it
      // began. A selection made while the walk is rebuilt, the landing's newest or the
      // reader's own, places the list and its Tab stop itself. Leaving Commits, or anything
      // else that takes the pane, cancels pending Git work and the landing with it, and the
      // scroller is shared: another tab owns its offset then. Either way the old position
      // no longer applies, and no page is fetched to reach it.
      const mayPlace = () =>
        selectionCount === selectionsBefore &&
        landingGeneration === landingsBefore &&
        panelInFront() &&
        (landing === null || shell()?.isPreviewClaimCurrent(landing.claim) === true);
      while (mayPlace() && state.rowCount <= restoreOrdinal && state.cursor && !state.failed) {
        if (!(await loadNextPage(false))) {
          break;
        }
      }
      // The replay confirmed the refs of the rows it served; the summary on screen may
      // be a commit it did not reach. Its refs are confirmed whether or not recovery may
      // still place the list.
      await revalidateMountedSummary();
      if (!mayPlace()) {
        return;
      }
      if (forLanding) {
        revealNewestRow();
        state.focusedOrdinal = 0;
        return;
      }
      const scroller = historyScroller();
      if (scroller && state.rowCount > 0) {
        const ordinal = Math.min(restoreOrdinal, state.rowCount - 1);
        scroller.scrollTop =
          historyOrigin() +
          state.virtualWindow.rebaseToOrdinal(ordinal, viewportHeight(scroller), "start");
        state.focusedOrdinal = ordinal;
        state.mountedRange = null;
        renderVirtualRows(true);
      }
    } finally {
      recoveringSession = false;
    }
  }

  /**
   * Load the required views once, retaining a visible, retryable Git panel on failure.
   *
   * @param {{background?: boolean}} [options]
   * @returns {Promise<boolean>}
   */
  async function ensureViewHelpers(options = {}) {
    if (viewHelpersReady) {
      return true;
    }
    const background = options.background === true;
    if (viewHelpersPending !== null) {
      if (!background && !viewHelpersForegroundRequested) {
        viewHelpersForegroundRequested = true;
        viewHelpersFailed = false;
        renderPanel();
      }
      return viewHelpersPending;
    }
    const generation = historyGeneration;
    viewHelpersForegroundRequested = !background;
    if (!background) {
      viewHelpersFailed = false;
    }
    /** @type {Promise<boolean>} */
    const pending = window.metabrowser.ensureAsset("sdk-views").then(
      () => {
        if (viewHelpersPending !== pending || generation !== historyGeneration) {
          return false;
        }
        viewHelpersPending = null;
        viewHelpersForegroundRequested = false;
        viewHelpersReady = true;
        return true;
      },
      () => {
        if (viewHelpersPending === pending && generation === historyGeneration) {
          const showFailure = viewHelpersForegroundRequested;
          viewHelpersPending = null;
          viewHelpersForegroundRequested = false;
          if (showFailure) {
            viewHelpersFailed = true;
            renderPanel();
          }
        }
        return false;
      },
    );
    viewHelpersPending = pending;
    if (!background) {
      renderPanel();
    }
    return pending;
  }

  /**
   * Where the reader has scrolled the list, for a Refresh in place to come back to: the row
   * at the top of the view and how far into it, and how many rows the new walk must read to
   * fill the view again. Bounded as recovery's replay is (recoverHistorySession). A list
   * behind another tab has no offset of its own, since the scroller is shared: the tab
   * puts its saved offset back when it shows, so the walk need only read that far.
   *
   * @returns {{shown: boolean, ordinal: number, offsetPx: number, through: number}}
   */
  function placeOnScreen() {
    const bound = PAGE_CACHE_PAGES * LOG_LIMIT;
    const range = state.mountedRange;
    const scroller = historyScroller();
    const shown = panelInFront() && scroller !== null && range !== null;
    const located =
      shown && range
        ? state.virtualWindow.ordinalAtScrollTop(
            Math.max(0, (scroller?.scrollTop || 0) - historyOrigin()),
          )
        : { ordinal: 0, offsetPx: 0 };
    const top = located.ordinal;
    const ordinal = Math.min(top, bound - 1);
    return {
      shown,
      ordinal,
      offsetPx: ordinal === top ? located.offsetPx : 0,
      through: Math.min(range?.visibleEnd ?? 0, bound),
    };
  }

  /**
   * Draw the new walk where the old one was (`placeOnScreen`), in one paint. A walk that
   * something else replaced meanwhile is drawn where it is: the place was the old walk's.
   *
   * @param {{shown: boolean, ordinal: number, offsetPx: number}} place
   * @param {boolean} current Whether the walk read for the place is still the panel's.
   */
  function returnToPlace(place, current) {
    const scroller = historyScroller();
    if (current && place.shown && panelInFront() && scroller && state.rowCount > 0) {
      const ordinal = Math.min(place.ordinal, state.rowCount - 1);
      scroller.scrollTop =
        historyOrigin() +
        state.virtualWindow.rebaseToOrdinal(ordinal, viewportHeight(scroller), "start") +
        (ordinal === place.ordinal ? place.offsetPx : 0);
    }
    state.mountedRange = null;
    renderPanel();
  }

  /**
   * `supersede` replaces the walk even while a page of it is on its way: HEAD moved, so
   * that page is obsolete, and the reset below aborts it. Without it a page on its way
   * defers the refresh to whoever reads HEAD next.
   *
   * `inPlace` is a reader's Refresh of a list on screen: the rows stay, with the scroll
   * position and the selected row, until the new walk has read as far as the reader had
   * scrolled, and then the new rows replace them where they were, with no skeleton between
   * (docs/design-system.md, "Refresh, Retry, and Reload Page").
   *
   * `reuseInitialRepo` consumes the fresh `/api/git/repo` response `init()` already read
   * instead of firing a duplicate request on the first Commits load; explicit Refresh and
   * Retry calls omit it so they always ask `/api/git/repo` again.
   *
   * @param {{inPlace?: boolean, preserveDetail?: boolean, selectedId?: string | null, supersede?: boolean, reuseInitialRepo?: boolean, _stale?: boolean, _place?: {shown: boolean, ordinal: number, offsetPx: number, through: number} | null}} [options]
   * @returns {Promise<void>}
   */
  async function refreshHistory(options = {}) {
    const restoreLanding = viewHelpersFailed;
    const generation = historyGeneration;
    if ((!viewHelpersReady && !(await ensureViewHelpers())) || generation !== historyGeneration) {
      return;
    }
    if ((state.loading && !options.supersede) || refreshing) {
      return;
    }

    refreshing = true;
    const reusedRepo = options.reuseInitialRepo === true ? initialRepoInfo : null;
    initialRepoInfo = null;
    if (!options._stale) {
      staleAutoRefreshes = 0;
      staleRecoveryPlace = null;
    }
    const place =
      options._place !== undefined
        ? options._place
        : options.inPlace === true && state.rowCount > 0
          ? placeOnScreen()
          : null;
    resetHistoryRequests();
    const walk = historyGeneration;
    // A selection's busy state is obsolete once its walk is replaced. A waiting newest
    // landing's is not: the new walk is what it waits for, and the pane stays busy until
    // the landing selects, says why it cannot, or loses the pane.
    if (!waitingLandingOwnsPending()) {
      clearPendingState();
    }
    abortPreparation(preparationSlot);
    preparationSlot = null;
    // The render below replaces every row, and a row that held focus takes it out of the
    // document; a waiting landing gives it to the newest row (focusAwaitsNewest).
    const active = document.activeElement;
    if (
      newestLanding !== null &&
      active instanceof HTMLElement &&
      active.isConnected &&
      active.classList.contains("git-graph-row")
    ) {
      newestLanding.rowReplaced = true;
    }
    disposeHistoryState(state);
    state = emptyState();
    compactNavRefCache = null;
    state.selectedId = options.selectedId ?? null;
    // The detail cache is keyed by object id, but a commit's *payload*
    // is not immutable: its refs move as branches and tags do. Keeping
    // the cache across a refresh would let the hover card and detail
    // view serve pre-refresh refs for a row the graph just redrew.
    // A comparison names no refs, but a served folder's answer also
    // reads its attributes, its configuration, and its replace refs and
    // grafts, which this panel cannot see change; a refresh is the
    // reader's way to ask again, so it asks again for both.
    // Recovery keeps the cache, for the rest of a detail and the mounted diff, but not
    // its refs: resetHistoryRequests began a new session, so a cached detail serves again
    // only once that session's row confirms its refs (adoptRowRefs). A detail request
    // already on its way belongs to the old session and is not joined.
    detailInFlight.clear();
    if (!options.preserveDetail) {
      detailCache.clear();
      missingRevisions.clear();
      clearComparisonCache();
    }
    paintHeld = place !== null;
    let retryStale = false;
    try {
      /** @type {RepoRead} */
      let read;
      if (reusedRepo !== null) {
        read = { status: "repo", info: reusedRepo };
      } else {
        state.loading = true;
        renderPanel();
        read = await fetchRepoInfo();
      }
      if (read.status !== "repo") {
        state.loading = false;
        state.failed = true;
        renderPanel();
        return;
      }
      const info = read.info;
      state.headRevision = info.head?.revision ?? null;
      state.headRef = info.head?.ref ?? null;
      // Seed HEAD's lane color from repoInfo immediately so page 0 can lay out
      // in parallel with /api/git/refs; if /api/git/refs differs, loadRefColors
      // repaints the mounted rows in place.
      applyRefColors(graphModule().buildRefColors(state.headRef));

      state.loading = false;
      // Run refs, first log page, summary, and offline contributor lookup in parallel
      // instead of serially. The tally walks the whole graph server-side and must never
      // hold up the first page of history.
      void loadRefColors();
      void loadHistorySummary();
      void loadContributorIdentities(options.inPlace === true && !options._stale);
      await loadNextPage(true);
      let replayed = false;
      while (
        place !== null &&
        walk === historyGeneration &&
        state.rowCount < place.through &&
        state.cursor &&
        !state.failed &&
        !state.endReached
      ) {
        if (!(await loadNextPage(false))) {
          break;
        }
        replayed = true;
      }
      if (
        walk === historyGeneration &&
        !state.failed &&
        (state.endReached ||
          !state.cursor ||
          (replayed && place !== null && state.rowCount >= place.through))
      ) {
        staleAutoRefreshes = 0;
        staleRecoveryPlace = null;
      }
      retryStale =
        walk === historyGeneration &&
        state.failed &&
        state.retryStaleRefresh &&
        staleAutoRefreshes < MAX_STALE_AUTO_REFRESHES;
      if (!retryStale && walk === historyGeneration && state.failed && state.retryStaleRefresh) {
        staleRecoveryPlace = place;
      }
    } finally {
      if (place !== null && !retryStale) {
        paintHeld = false;
        returnToPlace(place, walk === historyGeneration);
      }
      refreshing = false;
      if (!retryStale) {
        // The first page landed while the refresh still held the panel.
        selectNewestWhenReady();
      }
    }
    if (retryStale) {
      staleAutoRefreshes += 1;
      await refreshHistory({
        ...options,
        inPlace: true,
        selectedId: state.selectedId,
        supersede: true,
        _stale: true,
        _place: place,
      });
      return;
    }
    // Recovery confirms the summary after its replay; a full refresh does it here, for a
    // summary whose commit the first page does not hold.
    if (!options.preserveDetail) {
      await revalidateMountedSummary();
    }
    if (restoreLanding) {
      await restoreCommitLanding();
    }
  }

  /**
   * Navigation Refresh (static/refresh-plan.js): re-read history keeping selection.
   *
   * @returns {Promise<void>}
   */
  async function refresh() {
    const isLocalFolder = window.METABROWSER_SOURCE_KIND !== "git_revision";
    const store = gitSurfaceStore();
    const activeGit = store?.active()?.tab === "git" ? store.active() : null;
    const activeRevision =
      activeGit && typeof activeGit.validator.recordRevision === "string"
        ? activeGit.validator.recordRevision
        : null;
    if (isLocalFolder) {
      evictGitSurfaces({ keepActive: activeGit !== null });
    }
    if (!started || (state.rowCount === 0 && !state.endReached && !state.failed)) {
      if (isLocalFolder && activeGit && activeRevision) {
        detailInFlight.clear();
        detailCache.clear();
        bodyInFlight.clear();
        bodyCache.clear();
        missingRevisions.clear();
        clearComparisonCache();
        warmedRevisions.clear();
        warmupFailedAt.clear();
        const parsed = window.MetabrowserNavigationRoute?.parseCommit?.(
          window.location?.pathname ?? "",
        );
        const targetFile = parsed?.revision === activeRevision ? parsed.file : "";
        await selectCommit(activeRevision, {
          fromRoute: true,
          forceReload: true,
          ...(targetFile ? { file: targetFile } : {}),
        });
      }
      return;
    }
    staleAutoRefreshes = 0;
    staleRecoveryPlace = null;
    await refreshHistory({ inPlace: true, selectedId: state.selectedId });
    if (
      isLocalFolder &&
      activeGit !== null &&
      activeRevision !== null &&
      store?.active() === activeGit &&
      state.selectedId === activeRevision
    ) {
      const parsed = window.MetabrowserNavigationRoute?.parseCommit?.(
        window.location?.pathname ?? "",
      );
      const targetFile = parsed?.revision === activeRevision ? parsed.file : "";
      await selectCommit(activeRevision, {
        fromRoute: true,
        forceReload: true,
        ...(targetFile ? { file: targetFile } : {}),
      });
    }
  }

  /**
   * Re-read repository identity to detect a checkout made while another tab was showing.
   * Runs in the background on Commits revisits so the cached rows and newest commit show
   * immediately; only calls `refreshHistory({ supersede: true })` if HEAD actually moved.
   *
   * Coalesces concurrent calls for the same generation onto one promise so `onShow` and
   * `restoreCommitLanding` never issue duplicate `/api/git/repo` requests, and skips
   * background re-reads within `REPO_HEAD_CHECK_COOLDOWN_MS` when surface retention is active.
   *
   * @param {number} generation
   * @param {{allowCooldown?: boolean}} [options]
   * @returns {Promise<void>}
   */
  function checkRepoHead(generation, options = {}) {
    if (repoHeadCheckInFlight?.generation === generation) {
      return repoHeadCheckInFlight.promise;
    }
    const useCooldown =
      options.allowCooldown === true &&
      !state.failed &&
      REPO_HEAD_CHECK_COOLDOWN_MS > 0 &&
      gitSurfaceStore() !== null;
    if (
      useCooldown &&
      lastRepoCheckAt > 0 &&
      Date.now() - lastRepoCheckAt < REPO_HEAD_CHECK_COOLDOWN_MS
    ) {
      optimisticLanding = null;
      selectNewestWhenReady();
      return Promise.resolve();
    }
    const promise = runCheckRepoHead(generation).finally(() => {
      if (repoHeadCheckInFlight?.promise === promise) {
        repoHeadCheckInFlight = null;
      }
    });
    repoHeadCheckInFlight = { generation, promise };
    return promise;
  }

  /**
   * @param {number} generation
   * @returns {Promise<void>}
   */
  async function runCheckRepoHead(generation) {
    headReads.set(generation, (headReads.get(generation) ?? 0) + 1);
    /** @type {RepoRead} */
    let read;
    try {
      read = await fetchRepoInfo();
    } finally {
      const left = (headReads.get(generation) ?? 1) - 1;
      if (left > 0) {
        headReads.set(generation, left);
      } else {
        headReads.delete(generation);
      }
    }
    if (generation !== historyGeneration) {
      return;
    }
    if (read.status === "not-repo") {
      // The served root stopped being a repository under us.
      optimisticLanding = null;
      teardown();
      return;
    }
    if (read.status === "failed") {
      // No answer is not "no repository": keep the tab and the rows already read, and
      // check again the next time it shows. Tearing down here removed Commits from the
      // page for good on one refused or timed-out request.
      optimisticLanding = null;
      renderVirtualRows(true);
      // Nor is it news that HEAD moved: the walk the panel holds answers a landing that a
      // page settling during the read left to it, as it did before the read began.
      selectNewestWhenReady();
      return;
    }
    const info = read.info;
    if (
      (info.head?.revision ?? null) !== state.headRevision ||
      (info.head?.ref ?? null) !== state.headRef
    ) {
      // If we optimistically selected the cached newest commit while HEAD was checked
      // and the reader is still on that landing, re-arm the landing so the new walk
      // selects the new newest commit and preserves key focus semantics.
      const optimistic = optimisticLanding;
      optimisticLanding = null;
      const bridge = shell();
      if (
        optimistic !== null &&
        newestLanding === null &&
        bridge &&
        optimistic.landing === landingGeneration &&
        lastSelection?.revision === optimistic.revision &&
        bridge.isPreviewClaimCurrent(lastSelection.claim)
      ) {
        const claim = bridge.claimPreview("git");
        if (bridge.beginPreviewNavigation(claim)) {
          pendingPreviewClaim = claim;
        }
        newestLanding = {
          landing: optimistic.landing,
          claim,
          keyFocus: optimistic.keyFocus,
          rowReplaced: false,
          rearmed: true,
        };
      }
      // A page of the old walk that began during the read is obsolete with it.
      await refreshHistory({ supersede: true });
      return;
    }
    optimisticLanding = null;
    // A summary whose refs a read could not confirm tries again each time the panel shows.
    void revalidateMountedSummary();
    void loadContributorIdentities(Boolean(contributorIdentities.etag));

    if (state.failed) {
      if (state.failedPage !== null) {
        await retryFailedPage();
      } else if (state.cursor) {
        await loadNextPage(false);
      }
    } else {
      renderVirtualRows(true);
    }
    // HEAD did not move, so the walk can answer a landing that a page settling during the
    // read left to it.
    selectNewestWhenReady();
  }

  /**
   * @param {{backgroundHeadCheck?: boolean}} [options]
   * @returns {Promise<void>}
   */
  async function ensureHistory(options = {}) {
    cancelPendingIdleWarmup();
    const generation = historyGeneration;
    if ((!viewHelpersReady && !(await ensureViewHelpers())) || generation !== historyGeneration) {
      return;
    }
    if (state.loading) {
      if (state.rowCount === 0) {
        renderPanel();
      }
      return;
    }
    if (state.rowCount === 0 && state.endReached) {
      renderPanel();
      return;
    }
    if (state.rowCount === 0) {
      await refreshHistory({ reuseInitialRepo: !state.failed });
      return;
    }

    // If idle warm-up populated state while the panel was hidden (before view helpers
    // mounted the list), mount the panel now so rows and summary paint immediately.
    invalidateHistoryOrigin();
    if (!panelElement()?.querySelector(".git-graph-list")) {
      renderPanel();
    } else if (!state.failed) {
      renderVirtualRows(true);
    }

    // HEAD is an input to lane layout, baked into each row when the page was laid out.
    // On a Commits tab revisit (`backgroundHeadCheck`), show the cached rows and newest
    // commit immediately while checking `/api/git/repo` in the background; only rebuild
    // if HEAD actually moved.
    const check = checkRepoHead(generation, {
      allowCooldown: options.backgroundHeadCheck === true,
    });
    if (!options.backgroundHeadCheck) {
      await check;
    }
  }

  function teardown() {
    cancelDiscoveryRetry();
    clearPointerPauseListeners?.();
    clearPointerPauseListeners = null;
    cancelPendingIdleWarmup();
    cancelPendingScrollFrame();
    resetHistoryRequests();
    clearPendingState();
    cancelHover();
    abortPreparation(preparationSlot);
    preparationSlot = null;
    evictGitSurfaces();
    disposeCommitDiff();
    // The focus-suspension path writes ``tabindex`` onto the shared
    // ``#tree-content`` node, which the shell owns and other panels keep
    // using after this panel is gone; renderer state written onto a
    // borrowed node is restored here, its disposal path.
    historyScroller()?.removeAttribute("tabindex");
    if (scrollOwner) {
      scrollOwner.removeEventListener("scroll", onTreeScroll);
      scrollOwner = null;
    }
    invalidateHistoryOrigin();
    summaryResizeObserver?.disconnect();
    summaryResizeObserver = null;
    disposeHistoryState(state);
    state = emptyState();
    showMerges = false;
    graphSide = DEFAULT_GRAPH_SIDE;
    const toolbarInput = asInputElement(
      historyToolbar()?.querySelector('input[data-chip-check="show-merges"]'),
    );
    if (toolbarInput) {
      toolbarInput.checked = false;
    }
    detailCache.clear();
    detailInFlight.clear();
    bodyCache.clear();
    bodyInFlight.clear();
    mountedSummary = null;
    missingRevisions.clear();
    clearComparisonCache();
    refusedRevision = null;
    lastSelection = null;
    newestLanding = null;
    optimisticLanding = null;
    initialRepoInfo = null;
    repoHeadCheckInFlight = null;
    lastRepoCheckAt = 0;
    warmedRevisions.clear();
    warmupFailedAt.clear();
    waitingReveal = null;
    refColors = new Map();
    refColorsVersion += 1;
    repoRefNames = [];
    compactNavRefCache = null;
    resetContributorIdentities();
    started = false;
    viewHelpersReady = false;
    viewHelpersFailed = false;
    viewHelpersPending = null;
    viewHelpersForegroundRequested = false;
    window.removeEventListener("popstate", restoreCommitLanding);
    shell()?.removeNavPanel("git");
  }

  /**
   * The address names a commit: the page opened on one, or Back or Forward landed on one's
   * entry. The navigation controller holds no target for a /commit/ address and leaves the
   * pane to this panel, so without this the file an in-page open put over the commit would
   * stay on screen under the commit's address. It shows the Git panel and the commit, without
   * rewriting the route it came from. A step between entries of the commit already shown,
   * such as a fragment, changes nothing. A failure is reported here rather than rejected, so
   * a bad revision in a shared link degrades to an ordinary empty panel.
   *
   * The neutral Commits entry names no commit, and lands on the newest one
   * (landOnNewestCommit). An address that names a commit always wins over the newest.
   *
   * @returns {Promise<void>}
   */
  async function restoreCommitLanding() {
    const landing = ++landingGeneration;
    const routes = window.MetabrowserNavigationRoute;
    const bridge = shell();
    const pathname = window.location?.pathname ?? "";
    const parsed = routes?.parseCommit?.(pathname) ?? null;
    const wanted = parsed?.revision;
    const wantedFile = parsed?.file || "";
    if (!bridge) {
      return;
    }
    if (!wanted) {
      if (started && bridge.isGitHistoryLanding()) {
        await landOnNewestCommit(landing, bridge);
      }
      return;
    }
    if (lastSelection?.revision === wanted && bridge.isPreviewClaimCurrent(lastSelection.claim)) {
      if (wantedFile) {
        commitDiffHandle?.scrollToFile?.(wantedFile);
      }
      const activeStage = gitSurfaceStore()?.active()?.host?.querySelector?.(".git-commit-stage");
      if (activeStage instanceof HTMLElement) {
        syncCommitCounterpart(activeStage, wanted);
      }
      return;
    }
    try {
      bridge.activateNavPanel("git");
      if (!viewHelpersReady && !(await ensureViewHelpers())) {
        return;
      }
      await ensureHistory(
        state.rowCount > 0 && gitSurfaceStore() !== null
          ? { backgroundHeadCheck: true }
          : undefined,
      );
      // The panel may have gone, or the reader stepped on, while it caught up.
      if (
        started &&
        viewHelpersReady &&
        landing === landingGeneration &&
        window.location.pathname === pathname &&
        !(lastSelection?.revision === wanted && bridge.isPreviewClaimCurrent(lastSelection.claim))
      ) {
        // The selection marks the row as it begins, and the row is then revealed, now or
        // when the page of history that holds it settles.
        const selecting = selectCommit(wanted, {
          fromRoute: true,
          ...(wantedFile ? { file: wantedFile } : {}),
        });
        waitingReveal = wanted;
        revealWaitingCommit();
        await selecting;
      }
    } catch (error) {
      console.error(
        "metabrowser git panel: restoring a commit from its address failed",
        { revision: wanted },
        error,
      );
    }
  }

  /**
   * Switching to Commits names no commit: a tab click or its shortcut pushes the neutral
   * history entry (main-tabs.js), and Back or Forward can step onto one. The panel selects
   * the newest commit there, the top row, as soon as the first page of history is here,
   * and the selection replaces the entry with that commit's address, as every selection in
   * this panel does. A return to Commits after an older commit lands on the newest again.
   *
   * The pane is claimed now and keeps what it shows, marked busy, until the commit is
   * ready, so the switch paints neither a prompt nor a blank frame. The newest row becomes
   * the list's Tab stop, and the row the reader left gives up its claim on focus, so a
   * render that mounts it again does not hand it focus. A click or a history step leaves
   * focus where it was, on the tab for a click; the tab's key moves it to the newest row
   * (focusCommitRow). An empty history selects nothing and the pane says so.
   *
   * @param {number} landing
   * @param {MetabrowserShellRuntime} bridge
   * @returns {Promise<void>}
   */
  async function landOnNewestCommit(landing, bridge) {
    clearPendingState();
    optimisticLanding = null;
    const claim = bridge.claimPreview("git");
    if (bridge.beginPreviewNavigation(claim)) {
      pendingPreviewClaim = claim;
    }
    newestLanding = { landing, claim, keyFocus: null, rowReplaced: false };
    // The selection moves the Tab stop when it lands, so a landing that loses the pane
    // leaves the row the reader left as the list's Tab stop.
    state.focusSuspended = false;
    try {
      bridge.activateNavPanel("git");
      if (viewHelpersReady || (await ensureViewHelpers())) {
        await ensureHistory({ backgroundHeadCheck: true });
      }
    } catch (error) {
      console.error("metabrowser git panel: landing on the newest commit failed", error);
    }
    selectNewestWhenReady();
  }

  /**
   * Answer a waiting newest landing once history can. It runs when the landing has caught
   * up, whenever a page of history settles, and as a HEAD read ends, so the first page
   * selects the newest commit whichever arrives last, and nothing asks for history twice.
   * When history is already loaded, the cached newest commit is selected immediately while
   * HEAD verification runs in the background; if HEAD moved, `checkRepoHead` re-arms the
   * landing and supersedes the walk cleanly. Anything that took the pane or the address
   * since, a file, a pull request, or a commit's own address, ends the wait.
   */
  function selectNewestWhenReady() {
    revealWaitingCommit();
    const waiting = newestLanding;
    const bridge = shell();
    if (!waiting || !bridge) {
      return;
    }
    if (!newestLandingHolds(waiting, bridge)) {
      newestLanding = null;
      return;
    }
    if (refreshing || viewHelpersPending !== null || (state.rowCount === 0 && state.loading)) {
      return;
    }
    if (state.rowCount === 0) {
      // Still waiting: a refresh that finds commits, or a retry that loads them, selects one.
      const message =
        state.failed || viewHelpersFailed
          ? "Could not load the commit history."
          : state.endReached
            ? "No commits yet."
            : null;
      if (message) {
        bridge.renderPreviewHtml(`<div class="preview-empty">${message}</div>`, waiting.claim);
        if (pendingPreviewClaim === waiting.claim) {
          clearPendingState();
        }
      }
      return;
    }
    revealNewestRow();
    // An evicted first page is replayed by the window the reveal mounts, which comes back here.
    const newest = state.pageCache.peek(0)?.commits[0]?.id;
    if (!newest) {
      return;
    }
    if (headReads.has(historyGeneration)) {
      optimisticLanding = {
        landing: waiting.landing,
        revision: newest,
        keyFocus: waiting.keyFocus,
      };
    } else {
      optimisticLanding = null;
    }
    newestLanding = null;
    // The key asked for the newest row, and the reveal has mounted it.
    if (waiting.keyFocus !== null && focusAwaitsNewest(waiting)) {
      focusNewestRow();
    }
    void selectCommit(newest);
  }

  /**
   * Whether a newest landing still waits: no later landing replaced it, and nothing took the
   * pane or the address since it began.
   *
   * @param {NewestLanding} waiting
   * @param {MetabrowserShellRuntime} bridge
   */
  function newestLandingHolds(waiting, bridge) {
    return (
      started &&
      waiting.landing === landingGeneration &&
      bridge.isPreviewClaimCurrent(waiting.claim) &&
      (waiting.rearmed === true || bridge.isGitHistoryLanding())
    );
  }

  /** Whether the pane's busy state is the waiting newest landing's own, and still current. */
  function waitingLandingOwnsPending() {
    return (
      newestLanding !== null &&
      pendingPreviewClaim === newestLanding.claim &&
      shell()?.isPreviewClaimCurrent(newestLanding.claim) === true
    );
  }

  /**
   * Scroll a commit's row into view, mounting the window around it, when the history read
   * so far holds it: a commit's address reveals its row, as a file's reveals the Files
   * tree's (docs/design-system.md, "Navigation Reveals the Item"). A commit the history has
   * not read, or one on no branch it walks, has no row: the list reads a page at a time
   * from the newest and is not paged through for it, and the pane names the commit.
   *
   * @param {string} revision
   * @returns {boolean} Whether its row is shown.
   */
  function revealCommitRow(revision) {
    const ordinal = loadedOrdinalOf(revision);
    const scroller = historyScroller();
    const list = panelElement()?.querySelector(".git-graph-list");
    if (ordinal === null || !scroller || !(list instanceof HTMLElement)) {
      return false;
    }
    const rowAt = () => list.querySelector(`.git-graph-row[data-ordinal="${ordinal}"]`);
    if (!(rowAt() instanceof HTMLElement)) {
      scroller.scrollTop =
        historyOrigin() +
        state.virtualWindow.rebaseToOrdinal(ordinal, viewportHeight(scroller), "center");
      state.mountedRange = null;
      renderVirtualRows(true);
    }
    const row = rowAt();
    if (!(row instanceof HTMLElement)) {
      return false;
    }
    row.scrollIntoView({ block: "nearest" });
    return true;
  }

  /**
   * Reveal the row of a commit's address once the history holds it. It runs as the landing
   * selects the commit and whenever a page of history settles (`selectNewestWhenReady`), and
   * stops waiting once the first pages are read without it, or the reader moves on: the
   * selection moves, the address names another commit or none, or another tab is in front,
   * whose panel scrolls the same scroller.
   */
  function revealWaitingCommit() {
    const waiting = waitingReveal;
    if (waiting === null) {
      return;
    }
    const addressed = window.MetabrowserNavigationRoute?.parseCommit?.(
      window.location?.pathname ?? "",
    )?.revision;
    if (
      state.selectedId !== waiting ||
      addressed !== waiting ||
      !panelInFront() ||
      revealCommitRow(waiting)
    ) {
      waitingReveal = null;
    } else if (!state.loading && !refreshing && state.rowCount > 0) {
      waitingReveal = null;
    }
  }

  /** Where *revision* sits in the history read so far, or null. @param {string} revision */
  function loadedOrdinalOf(revision) {
    for (const pageNumber of state.pageCache.keys()) {
      const page = state.pageCache.peek(pageNumber);
      const index = page ? page.commits.findIndex((commit) => commit.id === revision) : -1;
      if (page && index >= 0) {
        return page.startOrdinal + index;
      }
    }
    return null;
  }

  /** Scroll the newest row into view when it is not, with the history tally above it. */
  function revealNewestRow() {
    const scroller = historyScroller();
    if (!scroller) {
      return;
    }
    // A window mounted from the first row, with the list at its top. A window from further
    // down is redrawn even at the top: a switch resets the scroll before any render reads it.
    const range = state.mountedRange;
    if (
      range?.segmentStart === 0 &&
      range.start === 0 &&
      (scroller.scrollTop || 0) <= historyOrigin()
    ) {
      return;
    }
    state.virtualWindow.rebaseToOrdinal(0, viewportHeight(scroller), "start");
    scroller.scrollTop = 0;
    state.mountedRange = null;
    renderVirtualRows(true);
  }

  /** Ask whether the served root is a repository again, after a read that got no answer. */
  function retryDiscovery() {
    if (repoRetryTimer !== null) {
      return;
    }
    const generation = discoveryGeneration;
    const delay = repoRetryMs;
    repoRetryMs = Math.min(repoRetryMs * 2, REPO_RETRY_MAX_MS);
    repoRetryTimer = setTimeout(() => {
      if (generation !== discoveryGeneration) {
        return;
      }
      repoRetryTimer = null;
      void init();
    }, delay);
  }

  /** Cancel a scheduled discovery retry and retire any that fires anyway. */
  function cancelDiscoveryRetry() {
    discoveryGeneration += 1;
    if (repoRetryTimer !== null) {
      clearTimeout(repoRetryTimer);
      repoRetryTimer = null;
    }
    repoRetryMs = REPO_RETRY_FIRST_MS;
  }

  /**
   * True when *revision* should not be background-warmed right now (already warmed,
   * known missing, or still within its bounded failure-retry cooldown).
   *
   * @param {string} revision
   * @returns {boolean}
   */
  function isWarmupSkipped(revision) {
    if (warmedRevisions.has(revision) || missingRevisions.has(revision)) {
      return true;
    }
    const failedAt = warmupFailedAt.get(revision);
    if (failedAt !== undefined) {
      if (Date.now() - failedAt < WARMUP_RETRY_COOLDOWN_MS) {
        return true;
      }
      warmupFailedAt.delete(revision);
    }
    return false;
  }

  /**
   * Keep priority revisions (`HEAD`, newest loaded commit, active selection) at the MRU end
   * of `comparisonCache` so warming neighbor commits does not evict them.
   */
  function touchPriorityComparisons() {
    const newestId = state.pageCache.peek(0)?.commits[0]?.id ?? null;
    for (const rev of [state.headRevision, newestId, state.selectedId]) {
      if (typeof rev === "string" && FULL_COMMIT_ID.test(rev)) {
        const key = comparisonCacheKey({ revision: rev });
        if (key !== null) {
          keptComparison(key);
        }
      }
    }
  }

  /** @returns {boolean} */
  function isDocumentHidden() {
    return document.hidden === true;
  }

  /**
   * Yield one idle turn between sequential background warmup entries via `metabrowser.whenIdle`
   * (never raw `setTimeout(0)`). Resolves `false` if preempted, aborted, or hidden.
   *
   * @param {number} runGen
   * @param {AbortSignal | undefined} signal
   * @returns {Promise<boolean>}
   */
  function waitForIdleTurn(runGen, signal) {
    if (runGen !== warmupRunGeneration || signal?.aborted || isDocumentHidden()) {
      return Promise.resolve(false);
    }
    const pluginSdk = sdk();
    if (typeof pluginSdk?.whenIdle !== "function") {
      return Promise.resolve(false);
    }
    return new Promise((resolve) => {
      let settled = false;
      /** @type {(() => void) | null} */
      let cancelIdle = null;
      const finish = (/** @type {boolean} */ ok) => {
        if (settled) {
          return;
        }
        settled = true;
        signal?.removeEventListener("abort", onAbort);
        if (cancelWarmupYield === cancel) {
          cancelWarmupYield = null;
        }
        resolve(ok);
      };
      const onAbort = () => {
        cancelIdle?.();
        cancelIdle = null;
        finish(false);
      };
      const cancel = () => {
        cancelIdle?.();
        cancelIdle = null;
        finish(false);
      };
      cancelWarmupYield = cancel;
      signal?.addEventListener("abort", onAbort, { once: true });
      cancelIdle = pluginSdk.whenIdle(
        () => {
          cancelIdle = null;
          finish(runGen === warmupRunGeneration && signal?.aborted !== true && !isDocumentHidden());
        },
        { timeout: 200 },
      );
    });
  }

  /**
   * Warm one commit's detail, comparison, size, body Markdown, and diff `view=types`
   * directly into the panel's caches without touching or aborting `preparationSlot`.
   * Marks *revision* in `warmedRevisions` only after required reads succeed so transient
   * failures or preempted warmups do not poison warming permanently.
   *
   * @param {string} revision
   * @param {number} generation
   * @param {AbortSignal | undefined} [warmupSignal]
   * @returns {Promise<void>}
   */
  async function warmCommitInBackground(revision, generation, warmupSignal) {
    if (
      !started ||
      generation !== historyGeneration ||
      !FULL_COMMIT_ID.test(revision) ||
      isWarmupSkipped(revision) ||
      warmupSignal?.aborted ||
      isDocumentHidden()
    ) {
      return;
    }
    const pluginSdk = sdk();
    const signal = warmupSignal ?? historyAbortController.signal;
    // Use `historyAbortController.signal` for the tiny commit-detail read so clicking this
    // commit while warming can join `detailInFlight` safely when `warmupSignal` is preempted.
    const detailPromise = fetchCommitDetail(revision, historyAbortController.signal).catch(
      () => null,
    );
    const sizePromise = fetchCommitSize(revision).catch(() => null);
    const hasComparisonRoute = typeof pluginSdk?.fetchPluginData === "function";
    let comparisonOk = !hasComparisonRoute;
    const comparisonPromise = hasComparisonRoute
      ? fetchComparison(pluginSdk, revision, signal).then(
          () => {
            comparisonOk = true;
          },
          () => {
            comparisonOk = false;
          },
        )
      : Promise.resolve();
    const diffView =
      /** @type {{preloadChanges?: (target: {revision: string}, signal?: AbortSignal) => Promise<unknown>} | null} */ (
        /** @type {unknown} */ (pluginSdk?.getRegisteredView?.("diff", "diff") ?? null)
      );
    const preloadPromise = Promise.resolve(diffView?.preloadChanges?.({ revision }, signal)).catch(
      () => {},
    );
    const detail = await detailPromise;
    let bodyOk = true;
    if (
      started &&
      generation === historyGeneration &&
      !signal.aborted &&
      !historyAbortController.signal.aborted &&
      detail?.body &&
      !bodyCache.has(revision)
    ) {
      const outcome = await fetchCommitBody(revision, true).catch(() => null);
      bodyOk = outcome !== null;
    }
    await Promise.allSettled([sizePromise, comparisonPromise, preloadPromise]);
    if (
      !started ||
      generation !== historyGeneration ||
      signal.aborted ||
      historyAbortController.signal.aborted
    ) {
      return;
    }
    if (detail !== null && comparisonOk && bodyOk) {
      warmedRevisions.add(revision);
      warmupFailedAt.delete(revision);
    } else if (!missingRevisions.has(revision)) {
      warmupFailedAt.set(revision, Date.now());
    }
  }

  /**
   * Sequentially background-warm a small list of revisions without displacing
   * `preparationSlot`, preempting any prior warmup loop and yielding between entries via
   * `metabrowser.whenIdle` so clicks stay responsive.
   *
   * @param {string[]} revisions
   * @param {number} generation
   * @param {AbortSignal | undefined} [externalSignal]
   * @returns {Promise<void>}
   */
  async function warmCommitsSequentially(revisions, generation, externalSignal) {
    if (
      revisions.length === 0 ||
      !started ||
      generation !== historyGeneration ||
      historyAbortController.signal.aborted ||
      externalSignal?.aborted ||
      isDocumentHidden()
    ) {
      return;
    }
    cancelActiveWarmup();
    const runGen = warmupRunGeneration;
    const controller = typeof AbortController === "undefined" ? null : new AbortController();
    warmupAbortController = controller;
    /** @type {(() => void) | null} */
    let detachExternalAbort = null;
    if (controller && externalSignal && typeof externalSignal.addEventListener === "function") {
      const onExternalAbort = () => controller.abort();
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
      detachExternalAbort = () => {
        externalSignal.removeEventListener("abort", onExternalAbort);
      };
    }
    const signal = controller?.signal ?? externalSignal;
    try {
      for (let i = 0; i < revisions.length; i += 1) {
        const revision = revisions[i];
        if (
          runGen !== warmupRunGeneration ||
          !started ||
          generation !== historyGeneration ||
          historyAbortController.signal.aborted ||
          signal?.aborted ||
          externalSignal?.aborted ||
          isDocumentHidden()
        ) {
          return;
        }
        if (isWarmupSkipped(revision)) {
          continue;
        }
        // Keep HEAD / newest / active commits at the MRU end and stop before filling the
        // last 25% (`COMPARISON_ENTRY_BYTES`) so background warmup never evicts them.
        touchPriorityComparisons();
        if (comparisonCacheBytes >= COMPARISON_CACHE_BYTES - COMPARISON_ENTRY_BYTES) {
          return;
        }
        await warmCommitInBackground(revision, generation, signal);
        touchPriorityComparisons();
        if (
          runGen !== warmupRunGeneration ||
          !started ||
          generation !== historyGeneration ||
          historyAbortController.signal.aborted ||
          signal?.aborted ||
          externalSignal?.aborted ||
          isDocumentHidden()
        ) {
          return;
        }
        if (i + 1 < revisions.length) {
          const canContinue = await waitForIdleTurn(runGen, signal);
          if (!canContinue) {
            return;
          }
        }
      }
    } finally {
      detachExternalAbort?.();
      if (warmupAbortController === controller) {
        warmupAbortController = null;
      }
    }
  }

  /**
   * Register a T2 commits warmup batch with the warmup coordinator when available,
   * falling back to `pluginSdk.whenIdle` in standalone DOM sessions.
   *
   * @param {string[]} revisions
   * @param {number} generation
   */
  function scheduleCommitsBatchWarmup(revisions, generation) {
    if (revisions.length === 0 || isDocumentHidden()) {
      return;
    }
    const pluginSdk = sdk();
    const warmup = pluginSdk?.warmup;
    if (typeof warmup?.registerWarmup === "function") {
      cancelAdjacentWarmup?.();
      cancelActiveWarmup();
      cancelAdjacentWarmup = warmup.registerWarmup(
        "T2",
        "git:commits-batch",
        ({ signal }) => {
          cancelAdjacentWarmup = null;
          if (
            !started ||
            generation !== historyGeneration ||
            signal.aborted ||
            isDocumentHidden()
          ) {
            return;
          }
          return warmCommitsSequentially(revisions, generation, signal);
        },
        { scope: "panel:git", timeoutMs: 200 },
      );
      return;
    }
    if (typeof pluginSdk?.whenIdle !== "function") {
      return;
    }
    cancelAdjacentWarmup?.();
    cancelActiveWarmup();
    cancelAdjacentWarmup = pluginSdk.whenIdle(
      () => {
        cancelAdjacentWarmup = null;
        if (started && generation === historyGeneration && !isDocumentHidden()) {
          void warmCommitsSequentially(revisions, generation);
        }
      },
      { timeout: 200 },
    );
  }

  /**
   * Schedule idle warming for top visible commits (`commits[1..4]`) when page 0 arrives
   * on a direct Commits open (before idle warmup ran).
   *
   * @param {number} generation
   */
  function scheduleTopCommitsWarmup(generation) {
    const pluginSdk = sdk();
    if (
      (typeof pluginSdk?.warmup?.registerWarmup !== "function" &&
        typeof pluginSdk?.whenIdle !== "function") ||
      isDocumentHidden()
    ) {
      return;
    }
    const page0 = state.pageCache.peek(0);
    const candidates = (page0?.commits ?? [])
      .slice(1, IDLE_WARMUP_COMMIT_COUNT)
      .map((commit) => commit.id)
      .filter((id) => FULL_COMMIT_ID.test(id) && !isWarmupSkipped(id));
    if (candidates.length === 0) {
      return;
    }
    scheduleCommitsBatchWarmup(candidates, generation);
  }

  /**
   * After a commit is selected, idle-warm its immediate neighbors (`i - 1`, `i + 1`)
   * in the loaded history pages so stepping through rows is instant.
   *
   * @param {string} revision
   * @param {number} generation
   */
  function scheduleAdjacentCommitWarmup(revision, generation) {
    const pluginSdk = sdk();
    if (
      (typeof pluginSdk?.warmup?.registerWarmup !== "function" &&
        typeof pluginSdk?.whenIdle !== "function") ||
      isDocumentHidden()
    ) {
      return;
    }
    const ordinal = loadedOrdinalOf(revision);
    if (ordinal === null) {
      return;
    }
    /** @type {string[]} */
    const neighbors = [];
    for (const candidateOrdinal of [ordinal + 1, ordinal - 1]) {
      if (candidateOrdinal < 0 || candidateOrdinal >= state.rowCount) {
        continue;
      }
      const page = state.pageCache.peek(Math.floor(candidateOrdinal / LOG_LIMIT));
      const neighborId = page?.commits[candidateOrdinal - page.startOrdinal]?.id;
      const compKey = neighborId ? comparisonCacheKey({ revision: neighborId }) : null;
      const alreadyCached =
        neighborId !== undefined &&
        detailCache.has(neighborId) &&
        (compKey === null || comparisonCache.has(compKey));
      if (
        neighborId &&
        FULL_COMMIT_ID.test(neighborId) &&
        !alreadyCached &&
        !isWarmupSkipped(neighborId)
      ) {
        neighbors.push(neighborId);
      }
    }
    if (neighbors.length === 0) {
      return;
    }
    scheduleCommitsBatchWarmup(neighbors, generation);
  }

  /**
   * Schedule post-paint idle warm-up for Commits history and the newest commits' diffs
   * so clicking Commits after Files settles paints rows and the newest commit immediately.
   * Coordinates under `metabrowser.warmup` (T1 `"git:head-and-log"`) when present, with
   * `metabrowser.whenIdle` fallback for standalone DOM tests.
   *
   * @param {number} generation
   */
  function scheduleIdleWarmup(generation) {
    const pluginSdk = sdk();
    const warmup = pluginSdk?.warmup;
    const hasCoordinator = typeof warmup?.registerWarmup === "function";
    if (!hasCoordinator && typeof pluginSdk?.whenIdle !== "function") {
      return;
    }
    cancelPendingIdleWarmup();
    let active = true;
    /** @type {(() => void) | null} */
    let cancelScheduled = null;
    /** @type {(() => void) | null} */
    let removeSettledListener = null;

    /** @param {AbortSignal | undefined} [signal] */
    const run = (signal) => {
      if (!active) {
        return;
      }
      active = false;
      cancelScheduled = null;
      removeSettledListener?.();
      removeSettledListener = null;
      cancelIdleWarmup = null;
      return runIdleWarmup(generation, signal);
    };

    const scheduleWithTimeout = (/** @type {number} */ timeout) => {
      cancelScheduled?.();
      if (hasCoordinator && warmup) {
        cancelScheduled = warmup.registerWarmup(
          "T1",
          "git:head-and-log",
          ({ signal }) => run(signal),
          { scope: "panel:git", timeoutMs: timeout },
        );
      } else if (typeof pluginSdk?.whenIdle === "function") {
        cancelScheduled = pluginSdk.whenIdle(
          () => {
            void run();
          },
          { timeout },
        );
      }
    };

    if (firstViewSettled) {
      scheduleWithTimeout(200);
    } else {
      scheduleWithTimeout(2000);
      const onSettled = () => {
        if (!active) {
          return;
        }
        removeSettledListener = null;
        scheduleWithTimeout(200);
      };
      window.addEventListener?.("metabrowser:first-view-settled", onSettled, { once: true });
      removeSettledListener = () => {
        window.removeEventListener?.("metabrowser:first-view-settled", onSettled);
      };
    }

    cancelIdleWarmup = () => {
      if (!active) {
        return;
      }
      active = false;
      removeSettledListener?.();
      removeSettledListener = null;
      cancelScheduled?.();
      cancelScheduled = null;
    };
  }

  /**
   * Track an idle `RevisionPreparation` and record *revision* in `warmedRevisions` only once
   * its detail, assets, and comparison succeed without error or abort.
   *
   * @param {string} revision
   * @param {RevisionPreparation | null} preparation
   * @param {number} generation
   */
  function trackIdleTopPreparation(revision, preparation, generation) {
    if (!preparation) {
      return;
    }
    void Promise.allSettled([
      preparation.detail,
      preparation.assets,
      preparation.comparison ?? Promise.resolve(null),
    ]).then(([detailRes, assetsRes, comparisonResult]) => {
      if (
        !started ||
        generation !== historyGeneration ||
        preparation.controller?.signal.aborted === true
      ) {
        return;
      }
      const ok =
        !preparation.failed &&
        detailRes.status === "fulfilled" &&
        detailRes.value !== null &&
        assetsRes.status === "fulfilled" &&
        comparisonResult.status === "fulfilled";
      if (ok) {
        warmedRevisions.add(revision);
        warmupFailedAt.delete(revision);
      } else if (!missingRevisions.has(revision)) {
        warmupFailedAt.set(revision, Date.now());
      }
    });
  }

  /**
   * Warm Commits history (`refs`, `log` page 0, `summary`), view helpers (`sdk-views`),
   * `inert-html`, contributor identities, hidden `#tab-git` sidebar DOM, diff assets and
   * sub-modules, and the top 5 commits' detail/body/size/comparison/`view=types` while
   * the panel is hidden.
   *
   * @param {number} generation
   * @param {AbortSignal | undefined} [warmupSignal]
   * @returns {Promise<void>}
   */
  async function runIdleWarmup(generation, warmupSignal) {
    if (
      !started ||
      generation !== historyGeneration ||
      panelInFront() ||
      warmupSignal?.aborted ||
      isDocumentHidden() ||
      state.rowCount > 0 ||
      state.loading ||
      refreshing ||
      newestLanding !== null
    ) {
      return;
    }
    initialRepoInfo = null;
    applyRefColors(graphModule().buildRefColors(state.headRef));
    const helpersReady = ensureViewHelpers({ background: true });
    void sdk()
      ?.ensureAsset?.("inert-html")
      ?.catch(() => {});
    void loadContributorIdentities();
    void loadRefColors();
    void loadHistorySummary();
    const head = state.headRevision;
    const warmedHead = head && FULL_COMMIT_ID.test(head) ? head : null;
    /** @type {RevisionPreparation | null} */
    let topPreparation = null;
    /** @type {Promise<unknown> | null} */
    let topSizePromise = null;
    if (warmedHead) {
      topPreparation = prepareRevision(warmedHead, true);
      trackIdleTopPreparation(warmedHead, topPreparation, generation);
      topSizePromise = fetchCommitSize(warmedHead);
    }
    const page0Loaded = loadPage(null, 0, { initial: true, background: true });
    const renderReady = Promise.all([page0Loaded, helpersReady]).then(([loaded, ready]) => {
      if (!started || generation !== historyGeneration) {
        return;
      }
      if (
        loaded &&
        ready &&
        !panelInFront() &&
        !paintHeld &&
        state.rowCount > 0 &&
        panelElement() &&
        !panelElement()?.querySelector(".git-graph-list")
      ) {
        renderPanel();
      }
    });
    const loaded = await page0Loaded;
    await renderReady;
    if (
      !loaded ||
      !started ||
      generation !== historyGeneration ||
      warmupSignal?.aborted ||
      isDocumentHidden()
    ) {
      return;
    }
    const page0 = state.pageCache.peek(0);
    const topIds = (page0?.commits ?? [])
      .slice(0, IDLE_WARMUP_COMMIT_COUNT)
      .map((commit) => commit.id)
      .filter((id) => FULL_COMMIT_ID.test(id));
    if (topIds.length === 0) {
      return;
    }
    if (topIds[0] !== warmedHead) {
      topPreparation = prepareRevision(topIds[0], true);
      trackIdleTopPreparation(topIds[0], topPreparation, generation);
      topSizePromise = fetchCommitSize(topIds[0]);
    }
    // Hold the warmup coordinator's single execution slot until HEAD's detail,
    // assets, comparison, and size requests have all settled.
    await Promise.allSettled([
      topPreparation ? preparationSettled(topPreparation) : Promise.resolve(),
      topSizePromise ?? Promise.resolve(),
    ]);
    // Re-check panel visibility and commit selection after awaiting so a user who
    // opened Commits or selected a commit mid-warmup never has their adjacent
    // warmup clobbered by the background batch.
    if (
      !started ||
      generation !== historyGeneration ||
      warmupSignal?.aborted ||
      isDocumentHidden() ||
      panelInFront() ||
      state.selectedId
    ) {
      return;
    }
    const rest = topIds.slice(1);
    if (rest.length > 0) {
      if (typeof sdk()?.warmup?.registerWarmup === "function") {
        scheduleCommitsBatchWarmup(rest, generation);
      } else {
        void warmCommitsSequentially(rest, generation);
      }
    }
  }

  /**
   * Register the Commits tab if the served root is a repository.
   *
   * The deferred shell awaits registration. The required view helpers load when
   * Git is shown (including a commit landing), with an in-panel retry on failure.
   * A directory outside a repository never asks for those helpers.
   *
   * @returns {Promise<void>}
   */
  async function init() {
    const bridge = shell();
    if (started || !graphModule() || !historyWindowModule() || !bridge) {
      return;
    }
    started = true;
    const generation = historyGeneration;

    const read = await fetchRepoInfo();
    if (read.status !== "repo") {
      if (generation === historyGeneration) {
        started = false;
        if (read.status === "failed") {
          retryDiscovery();
        }
      }
      return;
    }
    // A teardown while repository discovery ran relinquished this registration.
    if (!started || generation !== historyGeneration) {
      return;
    }
    repoRetryMs = REPO_RETRY_FIRST_MS;
    const info = read.info;
    initialRepoInfo = info;
    state.headRevision = info.head?.revision ?? null;
    state.headRef = info.head?.ref ?? null;

    bridge.registerNavPanel({
      id: "git",
      label: "Commits",
      focusRow: focusCommitRow,
      onFirstShow: null,
      onShow: () => {
        ensureHistoryToolbarControl();
        void ensureHistory({ backgroundHeadCheck: true });
      },
      home: () => setShowMerges(false),
    });
    ensureHistoryToolbarControl();

    scrollOwner = document.getElementById("tree-content");
    scrollOwner?.addEventListener("scroll", onTreeScroll, { passive: true });
    window.addEventListener("popstate", restoreCommitLanding);

    // Where the reader is now, not where the page opened: no listener heard a step taken
    // while the gate above was answering.
    await restoreCommitLanding();

    // Warm Commits history and HEAD diff once the browser goes idle while Commits is hidden.
    if (
      started &&
      generation === historyGeneration &&
      !info.head?.unborn &&
      state.headRevision &&
      !panelInFront() &&
      state.rowCount === 0 &&
      !state.loading &&
      !refreshing &&
      newestLanding === null
    ) {
      scheduleIdleWarmup(generation);
    }
  }

  window.MetabrowserGitPanel = Object.freeze({
    init,
    cancelPending,
    refresh,
    restoreCommitLanding,
    commitSummary,
    keptCommitSummary,
    prefetchCommit,
    // Exposed for tests, which drive the panel without a network.
    _internals: {
      appendPage,
      beginDiffPreparation,
      clearComparisonCache,
      comparisonCacheKey,
      comparisonCacheStats: () => ({
        bytes: comparisonCacheBytes,
        entries: comparisonCache.size,
        keys: [...comparisonCache.keys()],
      }),
      teardown,
      ensurePageLoaded,
      emptyState,
      focusCommitRow,
      ageHtml,
      renderCommitSummary,
      renderCommitTooltip,
      renderCommitDetail,
      renderFileRow,
      renderPanel,
      renderVirtualRows,
      compactNavRefLabels,
      renderRefBadges,
      historyOrigin,
      invalidateHistoryOrigin,
      rowsForRange,
      loadNextPage,
      loadContributorIdentities,
      resolveCommitAuthor,
      resetContributorIdentities,
      retryFailedPage,
      selectCommit,
      fetchCommitDetail,
      fetchCommitBody,
      prepareRevision,
      cancelSpeculativePreparation,
      placeCommitBody,
      commitBodyNote,
      keptCommitBodies: () => [...bodyCache.keys()],
      mountedSummaryRevision: () => mountedSummary?.revision ?? null,
      getShowMerges: () => showMerges,
      setShowMerges,
      getGraphSide: () => graphSide,
      setGraphSide,
      rowHeightForOrdinal: (/** @type {number} */ ordinal) => rowHeightForOrdinal(state, ordinal),
      wireCommitFileNavigation,
      setStateForTests: (/** @type {PanelState} */ next) => {
        if (state.pageCache !== next.pageCache) {
          disposeHistoryState(state);
        } else {
          releaseRowCopies();
          rowDataVersion += 1;
        }
        staleAutoRefreshes = 0;
        staleRecoveryPlace = null;
        repoHeadCheckInFlight = null;
        lastRepoCheckAt = 0;
        warmedRevisions.clear();
        warmupFailedAt.clear();
        repoRefNames = [];
        compactNavRefCache = null;
        state = next;
        for (const pageNumber of state.pageCache.keys()) {
          updatePageCompactHeights(state, pageNumber);
        }
      },
      stateForTests: () => {
        const mounted = rowsForRange(0, state.rowCount);
        return {
          ...state,
          rows: mounted.map((item) => item.row),
          commits: mounted.map((item) => item.row.commit),
        };
      },
    },
  });
})();
