"""Structural tests for the FileStore and EventSource client wiring.

Follows the test_browser_v2.py convention: parse the static
``app.js`` source as text and assert specific structural
invariants. We don't run the JS — testing the structure catches
the kinds of regressions a refactor most often introduces (a
helper renamed, a selector moved, a listener removed).

Coverage:

* ``sizeHtml(null)``, ``countHtml(null)``, and ``formatAge(null)`` produce
  ``tally-pending`` skeleton cells (the spec contract for
  walker-in-progress dir aggregates). Omitted (``undefined``) values
  produce empty HTML: they are not pending.
* ``startInventoryEventStream()`` opens an ``EventSource``
  against ``/api/events?scope=root-depth-2`` and registers
  listeners for ``fs.snapshot`` / ``fs.change`` /
  ``fs.resync_required``.
* ``computeCellPatch`` is a pure function that returns a
  ``{sizeHtml, ageHtml, ...}`` shape; ``applyCellPatch`` calls
  it and mutates the DOM.
* ``fileStoreApplySnapshot`` rebuilds the store atomically
  before notifying subscribers.
* ``DOMContentLoaded`` calls ``startInventoryEventStream()``
  after ``loadTree``.
* ``DOMContentLoaded`` starts lightweight index-progress polling
  before ``loadTree`` so a slow first tree render still shows
  crawl liveness.
* The ``.tally-pending`` CSS rule + ``--tally-skeleton-bg``
  token exist in styles.css.
"""

from __future__ import annotations

import re

from metabrowser import server as proc_browser


def _read_app_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("app.js").read_text()


def _read_styles_css() -> str:
    return proc_browser.STATIC_DIR.joinpath("styles.css").read_text()


def _read_view_composition_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("view-composition.js").read_text()


def _read_view_header_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("view-header.js").read_text()


def _read_design_system_md() -> str:
    return proc_browser.STATIC_DIR.parents[2].joinpath("docs/design-system.md").read_text()


# ── sizeHtml / countHtml / formatAge null handling ────────────


def test_size_html_renders_tally_pending_for_null() -> None:
    js = _read_app_js()
    # Anchor on the function definition; assert the null branch
    # is structured and emits the expected class.
    fn_start = js.index("function sizeHtml(bytes, extraClass)")
    fn_block = js[fn_start : fn_start + 800]
    assert "if (bytes === undefined)" in fn_block
    assert "if (bytes === null)" in fn_block
    assert "tally-pending" in fn_block


def test_count_html_renders_tally_pending_for_null() -> None:
    js = _read_app_js()
    fn_start = js.index("function countHtml(n, extraClass)")
    fn_block = js[fn_start : fn_start + 800]
    assert "if (isPendingNumber(n))" in fn_block
    assert "count tally-pending" in fn_block
    assert "formatCount(n)" in fn_block


def test_format_age_renders_tally_pending_for_null() -> None:
    js = _read_app_js()
    fn_start = js.index("function formatAge(")
    fn_block = js[fn_start : fn_start + 600]
    assert "if (mtimeSec === null)" in fn_block
    assert "tally-pending tally-pending-narrow" in fn_block


# ── EventSource wiring ────────────────────────────────────────


def test_event_source_opens_against_api_events_scope_root_depth_2() -> None:
    js = _read_app_js()
    fn_start = js.index("function _createInventoryEventSource()")
    fn_block = js[fn_start : fn_start + 3000]
    assert 'scopedEventSource("/api/events?scope=root-depth-2")' in fn_block

    helper_start = js.index("function scopedEventSource(url)")
    helper = js[helper_start : js.index("\n}", helper_start)]
    assert "new EventSource(window.MetabrowserSourceRoutes?.rawHref(url) ?? url)" in helper


def test_event_source_registers_fs_snapshot_listener() -> None:
    js = _read_app_js()
    fn_start = js.index("function _createInventoryEventSource()")
    fn_block = js[fn_start : js.index("function startInventoryEventStream()", fn_start)]
    assert 'addEventListener("fs.snapshot"' in fn_block
    assert 'addEventListener("fs.change"' in fn_block
    assert 'addEventListener("fs.resync_required"' in fn_block


def test_resync_event_reconnects_for_a_fresh_snapshot() -> None:
    js = _read_app_js()
    start = js.index('addEventListener("fs.resync_required"')
    block = js[start : js.index("inventoryEventSource.onopen", start)]
    assert "_scheduleInventoryReconnect()" in block
    assert "_resetEsCircuitBreaker()" not in block
    assert "_createInventoryEventSource()" not in block
    assert block.index("quickFileCatalogFeed?.onResync()") < block.index(
        "_scheduleInventoryReconnect()"
    )


def test_truncated_index_completion_repairs_catalog_without_claiming_full_coverage() -> None:
    js = _read_app_js()
    start = js.index('addEventListener("capability.update"')
    block = js[start : start + 700]
    assert "data.index.complete === true" in block
    assert "data.index.truncated !== true" not in block
    assert "quickFileCatalogFeed?.onIndexComplete(data.index.truncated === true)" in block


def test_event_source_backoff_resets_only_after_a_stable_interval() -> None:
    js = _read_app_js()
    reconnect_start = js.index("function _scheduleInventoryReconnect()")
    reconnect_block = js[reconnect_start : reconnect_start + 1000]
    assert "var delay = _esBackoffMs" in reconnect_block
    assert "_esBackoffMs * 2" in reconnect_block
    assert "_ES_BACKOFF_CAP_MS" in reconnect_block
    assert reconnect_block.index("_esConsecutiveErrors = 0") < reconnect_block.index(
        "_createInventoryEventSource()"
    )
    assert "_esBackoffMs = 2000" not in reconnect_block

    stable_start = js.index("function _scheduleEsStableReset()")
    stable_block = js[stable_start : stable_start + 500]
    assert "_ES_STABLE_CONNECTION_MS" in stable_block
    assert "_resetEsCircuitBreaker()" in stable_block

    source_start = js.index("function _createInventoryEventSource()")
    source_block = js[source_start : js.index("function startInventoryEventStream()", source_start)]
    assert "inventoryEventSource.onopen" in source_block
    assert "_scheduleEsStableReset()" in source_block
    for event_name in ("fs.snapshot", "fs.change", "catalog.change", "capability.update"):
        event_start = source_block.index(f'addEventListener("{event_name}"')
        event_block = source_block[event_start : event_start + 250]
        assert "_resetEsCircuitBreaker()" not in event_block


def test_event_source_handles_typeof_undefined_for_graceful_fallback() -> None:
    """When EventSource isn't supported (older browsers, some
    SSE-stripping proxies), startInventoryEventStream short-
    circuits without crashing — /api/activity polling stays in
    place as the fallback."""

    js = _read_app_js()
    fn_start = js.index("function startInventoryEventStream()")
    fn_block = js[fn_start : fn_start + 800]
    assert 'typeof EventSource === "undefined"' in fn_block


# ── FileStore atomicity ───────────────────────────────────────


def test_apply_snapshot_rebuilds_store_before_notifying() -> None:
    """``fileStoreApplySnapshot`` must replace the store first,
    then call subscribers — never the other way around. Tests
    verify by ordering of code inside the function body."""

    js = _read_app_js()
    fn_start = js.index("function fileStoreApplySnapshotInner(scope, entries)")
    fn_block = js[fn_start : js.index("\nfunction ", fn_start + 1)]
    # The shared transaction installs the complete replacement Map before row
    # callbacks and subscribers can observe it.
    assert "MetabrowserNavigationRoute.replaceFileSnapshot" in fn_block
    assert fn_block.index("fileStore = next") < fn_block.index("applyCellPatch(entry, false)")
    assert fn_block.index("applyCellPatch(entry, false)") < fn_block.index(
        "notifyFileStoreSubscribers"
    )
    assert "_removeRenderedRowsImmediately(path)" in fn_block


def test_apply_change_handles_upsert_and_remove_ops() -> None:
    """``fileStoreApplyChange`` consumes the two op shapes the wire
    schema defines after the metabrowser-stability spec dropped
    ``FsMove``: ``upsert`` and ``remove``. A future rename-detection
    contract can re-introduce ``move``."""
    js = _read_app_js()
    fn_start = js.index("function fileStoreApplyChangeInner(ops)")
    fn_block = js[fn_start : js.index("function invalidateFilePreviews(ops)", fn_start)]
    assert 'op.op === "upsert"' in fn_block
    assert 'op.op === "remove"' in fn_block
    assert 'op.op === "move"' not in fn_block


# ── computeCellPatch / applyCellPatch ─────────────────────────


def test_compute_cell_patch_is_pure_returns_html_shape() -> None:
    js = _read_app_js()
    fn_start = js.index("function computeCellPatch(entry, options)")
    fn_block = js[fn_start : fn_start + 1200]
    # Returns the patch object with the keys applyCellPatch reads.
    assert "sizeHtml:" in fn_block
    assert "ageHtml:" in fn_block
    assert "tipFiles:" in fn_block
    assert "tipSize:" in fn_block
    assert "tipMtime:" in fn_block


def test_dir_metric_patch_preserves_pending_state() -> None:
    js = _read_app_js()
    fn_start = js.index("function computeCellPatch(entry, options)")
    fn_block = js[fn_start : fn_start + 1400]
    assert "treeDirChipHtml(totalFiles, totalSize, options)" in fn_block
    assert "countHtml(totalFiles == null ? 0 : totalFiles" not in fn_block
    assert "tipFiles: nullableDataValue(totalFiles)" in fn_block
    assert "tipSize: nullableDataValue(totalSize)" in fn_block


def test_tree_tooltips_do_not_coerce_pending_aggregates_to_zero() -> None:
    js = _read_app_js()
    assert "function parseTipNumber(value)" in js
    assert "function nullableDataValue(n)" in js
    assert "function dataTipNumberAttr(key, n)" in js
    assert "+d.tipFiles" not in js
    assert "+d.tipSize" not in js
    assert 'dataTipNumberAttr("files", node.total_files)' in js
    assert 'dataTipNumberAttr("size", node.total_size)' in js
    assert 'dataTipNumberAttr("size", node.size)' in js
    assert 'data-tip-size="${node.size || 0}"' not in js
    assert 'data-tip-mtime="${node.mtime || 0}"' not in js
    # Pending aggregates render as tally skeleton blocks named for screen
    # readers, not as visible "Loading …" copy. See docs/design-system.md,
    # "Loading States Are Shapes, Not Sentences", enforced by
    # tests/test_loading_states.py.
    assert 'aria-label="Loading file count"' in js
    assert 'aria-label="Loading size"' in js
    assert "Loading file count…" not in js
    assert "Loading size…" not in js


def test_omitted_tally_facts_are_not_pending() -> None:
    """Git listings omit size/mtime; that is not a still-finalizing walker."""

    js = _read_app_js()
    size_start = js.index("function sizeHtml(bytes, extraClass)")
    size_block = js[size_start : size_start + 700]
    assert "if (bytes === undefined)" in size_block
    assert "if (bytes === null)" in size_block
    count_start = js.index("function countHtml(n, extraClass)")
    count_block = js[count_start : count_start + 400]
    assert "if (n === undefined)" in count_block
    chip_start = js.index("function treeDirChipHtml(totalFiles, totalSize, options)")
    chip_block = js[chip_start : chip_start + 500]
    assert "totalFiles === undefined && totalSize === undefined" in chip_block
    header_js = _read_view_header_js()
    header_start = header_js.index("function renderFolderHeader(data)")
    header_block = header_js[header_start : header_start + 1400]
    assert "data.dir || {}" not in header_block
    assert 'typeof data.dir === "object"' in header_block
    parse_start = js.index("function parseTipNumber(value)")
    parse_block = js[parse_start : parse_start + 500]
    assert "if (value === undefined)" in parse_block
    assert "return undefined" in parse_block


def test_tree_tooltips_omit_duplicative_name() -> None:
    js = _read_app_js()
    # treeTooltipNameHtml still supports an optional name (the header path tooltip
    # uses it); passing includeName === false drops the name.
    assert "function treeTooltipNameHtml(name, includeName)" in js
    assert "includeName === false" in js

    listener_start = js.index('treePane.addEventListener(\n  "mouseenter"')
    listener_block = js[listener_start : listener_start + 2000]
    # Every tree row already shows its name and a size or count, so the hover tooltip
    # omits the name and what the chip shows exactly, and gives the exact date, a folder's
    # other total, and the exact size behind one the chip rounds (mb-8mpo, mb-qg4z);
    # tests/dom/files-tab-chrome.mjs reads it in Chrome.
    assert "var includeName = false" in listener_block
    assert "folderTooltipHtml(" in listener_block
    assert "fileTooltipHtml(" in listener_block
    assert 'shows === "count" ? undefined : parseTipNumber(d.tipFiles)' in listener_block
    assert 'typeof size === "number" && size >= 1024' in listener_block
    assert 'shows === "size" && !chipRoundsSize ? undefined : size' in listener_block
    # The folder's tooltip and the file's take that one size.
    assert listener_block.count("tipSize,") == 2
    assert "fileTooltipHtml(d.tipName, tipSize," in listener_block
    assert listener_block.count("parseTipNumber(d.tipSize)") == 1


def test_apply_cell_patch_targets_data_path_rows_in_dom() -> None:
    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : fn_start + 2500]
    # data-path attribute selector lookup
    assert '.tree-folder[data-path="' in fn_block
    # idempotent: only mutate when content differs
    assert "outerHTML !== patch.sizeHtml" in fn_block


def test_apply_cell_patch_uses_subtree_empty_state_for_empty_class() -> None:
    """A dir initially painted gray during inventory startup
    (walker-pending ``total_files=null`` historically conflated
    with ``0`` server-side) used to keep its ``tree-item-empty``
    class even after fs.change delivered a positive count. File totals
    cannot identify link-only folders, so live patches use the explicit
    subtree-empty field and retain a positive-count fallback for older
    event payloads."""

    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : js.index("function _removeRenderedRows(path)")]
    assert 'classList.toggle("tree-item-empty"' in fn_block
    assert 'typeof entry.empty === "boolean"' in fn_block
    assert "entry.empty" in fn_block
    assert "totalFiles > 0" in fn_block
    assert "totalFiles === 0" not in fn_block


def test_apply_cell_patch_syncs_gitignored_class() -> None:
    """The muted ``tree-item-gitignored`` class was set at first
    paint and never updated. Sync it on every patch so a
    .gitignore edit (or a freshly-arrived row whose ignored
    state differs from any cached DOM state) reflects in the UI
    without a hard reload."""

    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : js.index("function _removeRenderedRows(path)")]
    assert 'classList.toggle("tree-item-gitignored"' in fn_block


def test_apply_cell_patch_called_from_apply_change_upsert() -> None:
    """The fs.change handler should trigger applyCellPatch on
    each upsert. Otherwise skeleton cells never get filled."""

    js = _read_app_js()
    fn_start = js.index("function fileStoreApplyChangeInner(ops)")
    fn_block = js[fn_start : js.index("function invalidateFilePreviews(ops)", fn_start)]
    assert "applyCellPatch(op.entry, inventoryChangeHighlightingActive)" in fn_block


def test_initial_inventory_upserts_do_not_flash_until_completion() -> None:
    """The startup crawl establishes the navigation baseline.

    Snapshot rows and walker changes received before its terminal capability event
    must not look like user-visible file changes.  Once the first crawl completes,
    later upserts may use the live-change flash.
    """

    js = _read_app_js()
    state_start = js.index("var inventoryChangeHighlightingActive")
    state_block = js[state_start : state_start + 120]
    assert "= false" in state_block

    snapshot_start = js.index("function fileStoreApplySnapshotInner(scope, entries)")
    snapshot_block = js[snapshot_start : snapshot_start + 1400]
    assert "applyCellPatch(entry, false)" in snapshot_block

    change_start = js.index("function fileStoreApplyChangeInner(ops)")
    change_block = js[change_start : js.index("function invalidateFilePreviews(ops)", change_start)]
    assert "applyCellPatch(op.entry, inventoryChangeHighlightingActive)" in change_block

    source_start = js.index("function _createInventoryEventSource()")
    source_block = js[source_start : source_start + 5000]
    snapshot_listener = source_block[
        source_block.index('addEventListener("fs.snapshot"') : source_block.index(
            'addEventListener("fs.change"'
        )
    ]
    assert snapshot_listener.index("fileStoreApplySnapshot") < snapshot_listener.index(
        "inventoryChangeHighlightingActive = true"
    )
    capability_listener = source_block[
        source_block.index('addEventListener("capability.update"') : source_block.index(
            'addEventListener("fs.resync_required"'
        )
    ]
    assert "data.index.complete === true" in capability_listener
    assert "inventoryChangeHighlightingActive = true" in capability_listener

    insert_start = js.index("function _insertRowSorted(container, entry, options")
    insert_block = js[insert_start : insert_start + 3200]
    flash_add = insert_block.index('node.classList.add("tree-item-flash-in")')
    assert "if (highlightChange" in insert_block[:flash_add]


def test_apply_cell_patch_skips_root_entry() -> None:
    """The root (path "") is the implicit tree container, never a row.
    The fs.snapshot includes it for aggregate totals, but applyCellPatch
    must early-return on the empty path — otherwise it falls through to
    the insert branch (the root's parent resolves to the panel root) and
    grafts a phantom row for the served dir *inside itself*, flashed
    yellow like a new file on every (re)connect."""

    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    # The guard must be the first thing the function does, before the
    # data-path selector that would otherwise match nothing and fall
    # through to insertion.
    fn_block = js[fn_start : js.index("function _removeRenderedRows(path)", fn_start)]
    assert "if (!entry.path)" in fn_block
    assert fn_block.index("if (!entry.path)") < fn_block.index("escapePathForSelector(entry.path)")


def test_root_entry_refreshes_summary_and_tooltip_before_row_guard() -> None:
    js = _read_app_js()
    helper_start = js.index("function updateRootAggregatePresentation(entry)")
    helper_block = js[helper_start : helper_start + 1800]
    assert 'queryHtml(".tree-summary-count")' in helper_block
    assert 'queryHtml(".tree-summary-size")' in helper_block
    assert 'queryHtml(".header-path")' in helper_block
    # The fallback's own words, "4 files (38 B)", which the split row says too: the
    # line's figures are navigation.js's (tests/dom/tree-summary-line-session.js).
    assert "window.MetabrowserNavigationRoute.treeSummaryCountHtml(" in helper_block
    assert "window.MetabrowserNavigationRoute.treeSummarySizeHtml(" in helper_block
    assert "totalFiles," in helper_block and "totalSize," in helper_block
    assert "pathEl.dataset.tipFiles" in helper_block
    assert "pathEl.dataset.tipSize" in helper_block

    patch_start = js.index("function applyCellPatch(entry, highlightChange)")
    patch_block = js[patch_start : patch_start + 700]
    assert patch_block.index("updateRootAggregatePresentation(entry)") < patch_block.index("return")


# ── DOMContentLoaded ──────────────────────────────────────────


def test_dom_content_loaded_starts_inventory_event_stream() -> None:
    js = _read_app_js()
    # The DOMContentLoaded async handler near the bottom of app.js wires the
    # stream after loadTree, but does not await deferred shell tools. The
    # stream can populate rendered cells without taking their loading cost.
    handler_start = js.rindex('addEventListener("DOMContentLoaded", async () =>')
    handler_block = js[handler_start : handler_start + 3000]
    assert "await loadTree();" in handler_block
    assert "startInventoryEventStream();" in handler_block
    # Order matters — start the stream after the initial render
    # so applyCellPatch has cells to mutate.
    assert handler_block.index("await loadTree();") < handler_block.index(
        "startInventoryEventStream();"
    )
    assert "await initDeferredShellTools();" not in handler_block


def test_dom_content_loaded_starts_index_progress_before_load_tree() -> None:
    js = _read_app_js()
    handler_start = js.rindex('addEventListener("DOMContentLoaded", async () =>')
    handler_block = js[handler_start : handler_start + 3000]
    assert "startIndexProgressPolling();" in handler_block
    assert "await loadTree();" in handler_block
    assert handler_block.index("startIndexProgressPolling();") < handler_block.index(
        "await loadTree();"
    )


def test_index_progress_polling_uses_lightweight_progress_endpoint() -> None:
    js = _read_app_js()
    fn_start = js.index("function refreshIndexProgress(force)")
    fn_block = js[fn_start : fn_start + 2000]
    assert 'fetch("/api/index/progress"' in fn_block
    assert 'cache: "no-store"' in fn_block
    assert '"If-None-Match"' not in fn_block
    assert "indexProgressEtag" not in js
    assert "resp.status === 304" in fn_block


def test_index_progress_completion_refreshes_pending_tallies() -> None:
    js = _read_app_js()
    assert "function refreshTreeIfPendingTallies()" in js
    fn_start = js.index("function refreshTreeIfPendingTallies()")
    fn_block = js[fn_start : fn_start + 900]
    assert 'document.querySelector("#tab-files .tally-pending")' in fn_block
    tree_refresh = fn_block.index("await loadTree({ reconcileMountedRoot: true });")
    current_recency = fn_block.index("filterState.get().recency")
    assert tree_refresh < current_recency
    assert "loadRecent(currentRecentFilterCursor());" in fn_block

    progress_start = js.index("async function refreshIndexProgress(force)")
    progress_block = js[progress_start : progress_start + 2000]
    assert "await refreshTreeIfPendingTallies();" in progress_block
    assert progress_block.index("renderIndexProgress(meta);") < progress_block.index(
        "await refreshTreeIfPendingTallies();"
    )


def test_pending_tally_watchdog_is_wired_to_client_and_server_logging() -> None:
    js = _read_app_js()
    assert "MetabrowserPendingTallyDiagnostics.create" in js
    assert "Folder totals are still loading after ${delaySeconds} seconds" in js
    assert 'fetch("/api/diagnostics/pending-tallies"' in js
    assert "reconcilePendingTallyDiagnostics();" in js


def test_pending_tally_recovery_rechecks_recency_after_tree_refresh() -> None:
    """A filter change during the tree request must win over its old window."""

    js = _read_app_js()
    start = js.index("async function refreshAfterPendingTallyDiagnostic")
    block = js[start : js.index("async function reportPendingTallyDiagnostic", start)]
    tree_refresh = block.index("await loadTree({ reconcileMountedRoot: true });")
    current_recency = block.index("filterState.get().recency")
    assert tree_refresh < current_recency
    assert "loadRecent(currentRecentFilterCursor());" in block


def test_load_tree_renders_single_file_tally() -> None:
    """The root file count + total bytes render once, in the scrollable
    tree-summary row above the file tree. The header-stats line that
    duplicated the same totals below the top-level path was removed (it
    showed twice). During an active scan (envelope
    `tally_cache_status === "scanning"`) the summary forces a pending
    state instead of a partial "0 files / 0 B" snapshot."""

    js = _read_app_js()
    fn_start = js.index("async function loadTree(")
    fn_block = js[fn_start : js.index("function treeSummaryHtml", fn_start)]
    summary_start = js.index("function treeSummaryHtml")
    summary_block = js[
        summary_start : js.index("function scheduleRootSummaryRefresh", summary_start)
    ]
    # The single tally lives in the tree-summary row, drawn from the root's totals the
    # page already has, since a row request carries none, and never from a provisional
    # tally, which the reducer does not take (createRootTotals; mb-h3hc).
    assert "rootTotals().fromSummary(data.summary, data.tally_cache_status);" in fn_block
    assert "var stableSummary = rootTotals().totals();" in fn_block
    assert (
        "treeSummaryHtml(\n        stableSummary,\n        holding ? null : summaryFiles,"
        in fn_block
    )
    # The line's markup is navigation.js's, which app.js hands its text helpers.
    assert "window.MetabrowserNavigationRoute.treeSummaryHtml(" in summary_block
    navigation = proc_browser.STATIC_DIR.joinpath("navigation.js").read_text(encoding="utf-8")
    line = navigation[navigation.index("  function treeSummaryHtml(") :]
    line = line[: line.index("\n  }\n")]
    assert '"tree-summary nav-metadata"' in line
    assert "tree-summary-count" in line
    assert "tree-summary-size" in line
    # The duplicate header tally must not come back.
    assert "updateHeaderStats" not in js
    assert "header-stats" not in js
    # The scanning-state pending gate stays.
    assert 'data.tally_cache_status === "scanning"' in fn_block
    scanning_start = fn_block.index('if (data.tally_cache_status === "scanning")')
    scanning_end = fn_block.index("pathEl.dataset.tipFiles", scanning_start)
    assert "startIndexProgressPolling();" in fn_block[scanning_start:scanning_end]


def test_styles_css_has_no_duplicate_header_stats() -> None:
    css = _read_styles_css()
    assert ".header-stat" not in css


def test_lazy_subtree_keeps_spinner_for_scanning_empty_subtree() -> None:
    js = _read_app_js()
    assert "function treeLazyLoadingHtml(message)" in js
    assert 'class="spinner spinner-sm"' in js
    assert "const subtreeRetryTimers = new WeakMap()" in js


def test_render_index_progress_gates_count_on_positive_value() -> None:
    """``renderIndexProgress`` shows ``"Scanning…"`` until the scan reports
    a positive ``indexed_files`` count; rendering ``"~0 files scanned"``
    reads as a stuck scan.
    """

    js = _read_app_js()
    fn_start = js.index("function renderIndexProgress(meta)")
    fn_block = js[fn_start : fn_start + 2000]
    # Positive-count gate present.
    assert "rawFiles > 0" in fn_block
    # The "Scanning…" label is the fallback when no positive count exists.
    assert '"Scanning…"' in fn_block or "'Scanning…'" in fn_block


def test_enhance_after_optional_asset_only_schedules_highlight() -> None:
    """Optional visual libraries must not trigger a second document render."""

    js = _read_app_js()
    fn_start = js.index("function enhanceCurrentFileAfterOptionalAsset()")
    fn_block = js[fn_start : fn_start + 160]
    assert "scheduleHighlightCode(document);" in fn_block
    assert "renderFile(" not in fn_block


def test_plugin_mount_schedules_scoped_post_paint_highlighting() -> None:
    """Default and lazy views share one post-mount enhancement lifecycle."""
    js = _read_app_js()
    mount_block = _read_view_composition_js()
    assert "async function mount(container, renderer, context, disposers" in mount_block
    assert "await Promise.resolve(renderer.render(container, context))" in mount_block
    assert "await handle.ready" in mount_block
    assert "if (record.disposed)" in mount_block
    assert "handle?.dispose?.()" in mount_block
    assert "requestAnimationFrame(afterFrame)" in js
    assert "root !== document && !root.isConnected" in js
    assert 'rawLogHost.closest(".log-event.expanded")' in js

    # The whole of renderFile, bounded by the function that follows it: a fixed
    # character window broke whenever code or comments grew above the last assertion.
    render_start = js.index("async function renderFile(data, preferredViewId, claim, options = {})")
    render_end = js.index("\nfunction toggleEvent(header)", render_start)
    render_block = js[render_start:render_end]
    assert "viewComposition.composition.mount(" in render_block
    assert "afterMount: scheduleHighlightCode" in render_block
    assert "const mount = (" in render_block
    assert "var mount = (" not in render_block
    assert '"fileNavigation:activeView"' in render_block
    assert "await _perf.measureAsync(" in render_block
    assert "container._metabrowserMount = () =>" in render_block
    assert 'await measureNextPaint("fileNavigation:paintReady"' in render_block


def test_user_visible_strings_dropped_crawling_label() -> None:
    """The user-visible UI says ``"scanning"`` everywhere; ``"crawling"``
    was the previous label. Asserting absence pins the
    rename so a partial revert is caught here.
    """

    js = _read_app_js()
    css = _read_styles_css()
    for haystack, label in [(js, "app.js"), (css, "styles.css")]:
        assert "Crawling" not in haystack, f"{label} still contains 'Crawling'"
        assert "crawling" not in haystack, f"{label} still contains 'crawling'"

    # The scanning gate lives in fetchSubtree, which owns the request shared by
    # an expansion and the idle prefetch; loadSubtree owns what the reader sees.
    fetch_start = js.index("function fetchSubtree(path, group)")
    fetch_block = js[fetch_start : js.index("async function loadSubtree(")]
    assert 'data.tally_cache_status === "scanning"' in fetch_block
    # Caching an empty subtree because the scan has not reached it yet would
    # answer every later expansion with a folder that has contents.
    assert fetch_block.index("const scanning =") < fetch_block.index(
        "subtreeCache.set(key, data.tree)"
    )
    assert "if (!scanning)" in fetch_block

    fn_start = js.index("async function loadSubtree(path, childrenEl, options)")
    fn_block = js[fn_start : js.index("\n// ── Subtree prefetch", fn_start)]
    # No visible label for the plain case: the spinner alone says "loading",
    # and the row it replaces already says which folder. Only the
    # still-scanning state below earns visible copy.
    assert "childrenEl.innerHTML = treeLazyLoadingHtml()" in fn_block
    assert "if (result.scanning)" in fn_block
    assert 'treeLazyLoadingHtml("Still scanning this folder…")' in fn_block
    assert "scheduleSubtreeRetry(path, childrenEl)" in fn_block


def test_every_lazy_stub_lookup_is_scoped_to_direct_children() -> None:
    """A folder is unloaded only if it carries a stub of its own.

    Descendant folders carry their own stubs, so an unscoped lookup answers
    "unloaded" for a folder whose rows are already rendered. Reloading such a
    folder replaces its rows with a loading placeholder and then restores them,
    which reads on screen as the folder closing and reopening. `revealInTree`
    walks every ancestor of the target on each navigation, so one unscoped
    lookup there flickers a folder on ordinary keyboard browsing.
    """

    js = _read_app_js()
    lookups = re.findall(r"querySelector(?:All)?\(\s*([\"'])(.*?tree-lazy-placeholder.*?)\1", js)
    assert lookups, "expected at least one lazy-stub lookup to guard"
    unscoped = [selector for _quote, selector in lookups if not selector.startswith(":scope >")]
    assert not unscoped, f"lazy-stub lookups must be scoped to direct children: {unscoped}"


def test_lazy_subtree_reports_failures_without_plain_failed_load() -> None:
    js = _read_app_js()
    fetch_start = js.index("function fetchSubtree(path, group)")
    fetch_block = js[fetch_start : js.index("async function loadSubtree(")]
    assert "if (!resp.ok)" in fetch_block
    assert "throw new Error(`HTTP ${resp.status}`)" in fetch_block

    fn_start = js.index("async function loadSubtree(path, childrenEl, options)")
    fn_block = js[fn_start : js.index("\n// ── Subtree prefetch", fn_start)]
    assert "treeLazyFailureHtml(" in fn_block
    assert "Could not load this folder. Collapse and reopen it to try again." in fn_block
    assert "Failed to load</div>" not in fn_block


def test_inserted_rows_clear_lazy_placeholder() -> None:
    js = _read_app_js()
    fn_start = js.index("function _insertRowSorted(container, entry, options, highlightChange)")
    fn_block = js[fn_start : fn_start + 1000]
    assert 'querySelectorAll(":scope > .tree-lazy-placeholder")' in fn_block
    assert "el.remove()" in fn_block


def test_snapshot_entries_already_in_a_deferred_page_stay_deferred() -> None:
    js = _read_app_js()
    helper_start = js.index("function _updateDeferredTreePageEntry(container, entry)")
    helper_block = js[helper_start : helper_start + 1000]
    assert "_deferredTreePageForContainer(container, entry.path)" in helper_block
    assert "node.path === entry.path" in helper_block
    assert "deferred.page.nodes[index]" in helper_block
    assert "current.type !== entry.type" in helper_block
    assert "deferred.page.nodes.splice(index, 1)" in helper_block
    assert "_synchronizeDeferredTreePage(deferred.pageId, deferred.page)" in helper_block

    insert_start = js.index("function _insertRowSorted(container, entry, options, highlightChange)")
    insert_block = js[insert_start : insert_start + 900]
    assert "_updateDeferredTreePageEntry(container, entry)" in insert_block
    assert insert_block.index("_updateDeferredTreePageEntry") < insert_block.index(
        "treeKeyboard?.prepareForMutation()"
    )


def test_live_removals_update_deferred_pages_before_mounting() -> None:
    js = _read_app_js()
    change_start = js.index("function fileStoreApplyChangeInner(ops)")
    change_block = js[change_start : js.index("function invalidateFilePreviews", change_start)]
    assert "_removeDeferredTreePageEntries(op.path)" in change_block

    remove_start = js.index("function _removeDeferredTreePageEntries(path)")
    remove_block = js[remove_start : remove_start + 1200]
    assert "page.nodes.filter" in remove_block
    assert "_synchronizeDeferredTreePage(pageId, page)" in remove_block
    assert "pendingTreePages.delete(pageId)" in js


def test_type_replacement_discards_deferred_pages_in_removed_subtree() -> None:
    js = _read_app_js()
    sync_start = js.index("function _synchronizeDeferredTreePage(pageId, page")
    sync_block = js[sync_start : sync_start + 500]
    assert "if (!sentinel)" in sync_block
    assert "pendingTreePages.delete(pageId)" in sync_block

    remove_start = js.index("function _removeRenderedRowsImmediately(path)")
    remove_block = js[remove_start : remove_start + 1200]
    assert 'querySelectorAll(".tree-page-more[data-page-id]")' in remove_block
    assert "pendingTreePages.delete" in remove_block
    assert remove_block.index("pendingTreePages.delete") < remove_block.index("children.remove()")


def test_index_progress_updates_by_file_count_bucket() -> None:
    js = _read_app_js()
    assert "INDEX_PROGRESS_UPDATE_FILES" in js
    fn_start = js.index("function shouldRenderIndexProgress(meta, force)")
    fn_block = js[fn_start : fn_start + 1000]
    assert "indexProgressBucket(meta.indexed_files)" in fn_block


def test_view_header_eyebrow_links_the_root_and_titles_the_item() -> None:
    """The eyebrow carries the address of what holds the item; the item is the title.

    The served root's whole address is one crumb to the root: the directories above it
    are not open, so none is a crumb of its own. Each folder under the root that holds the
    item is its own crumb, and every crumb is followed by a slash that is text, so the
    address reads `~/wrk/project / docs / specs /` and a slash ends it. On the root's own
    page the eyebrow is the directory that holds the root, dimmed, and opens nothing. The
    item's own name is the title under the eyebrow, not a crumb, so the address has no
    segment that reopens the page it is on (docs/design-system.md, "View Headers").
    """

    app = _read_app_js()
    js = _read_view_header_js()
    fn_start = js.index("function headerEyebrowAddressHtml(path)")
    fn_block = js[fn_start : js.index("\n    }\n", fn_start)]
    # The root's address is the root's crumb, its tip its own text, which the shell shows
    # only while a long root is cut short; no "/" control of its own stands beside it.
    assert (
        'class="folder-crumb folder-crumb-root" data-nav-dir=""${ownedControlAttr()} '
        'data-tip-text="${address}"><bdi>${address}</bdi></button>${separator}'
    ) in fn_block
    assert "const address = esc(root);" in fn_block
    assert ">/</button>" not in fn_block
    assert "Served root" not in fn_block
    # Every crumb is followed by its separator, which is text and never a control.
    assert """const separator = '<span class="folder-crumb-sep">/</span>';""" in fn_block
    assert fn_block.count("</button>${separator}") == 2
    # At the root, the directory that holds it is dimmed text, and no crumb.
    at_root = fn_block[
        fn_block.index("if (segments.length === 0) {") : fn_block.index("const separator")
    ]
    assert 'class="file-header-root"' in at_root
    assert "<button" not in at_root
    # Every crumb is an owner-marked control; the click delegate ignores unmarked
    # copies a document could write (tests/dom/shell-delegate-owner-session.js).
    assert fn_block.count("${ownedControlAttr()}") == 2
    # The crumbs stop at the item's folder: the item is the title, so no crumb is current
    # and none opens a file.
    assert "i < segments.length - 1" in fn_block
    assert "folder-crumb-current" not in js + app
    assert "data-nav-file" not in js + app

    # Both headers build their eyebrow from this one helper, through one builder, and
    # app.js builds none of its own.
    assert "headerEyebrowAddressHtml(" not in app
    assert js.count("headerEyebrowAddressHtml(") == 2
    assert js.count("viewHeaderEyebrowHtml(path)") == 3

    # A narrow pane ellipsizes the crumbs, so each one names its whole
    # component on hover rather than only the head of it — through the app's
    # own tooltip, because the browser's would be a second one on the same
    # surface. See devtools/check_tooltips.py. The tip is the crumb's own name,
    # which the shell shows only while the crumb is cut short: the trail already
    # shows the path (mb-8mpo, "Tooltips Add Information"). One name is the tip
    # and the text, so they cannot drift apart (mb-ex5r).
    assert (
        "const name = esc(window.MetabrowserNavigationRoute.displayPath(segments[i]));" in fn_block
    )
    assert 'data-tip-text="${name}">${name}</button>${separator}' in fn_block
    assert "displayPath(walked)" not in fn_block
    assert "title=" not in fn_block


def test_address_gives_way_from_the_root_end_and_never_cuts_a_segment() -> None:
    """A squeezed address loses width at the start, and shows that it did.

    The root's address is the first to narrow, then the directories,
    then the folder that holds the item — the one its title is in. Every
    part that can narrow ellipsizes, so the eyebrow's clip never cuts a crumb
    mid-word, and nothing after the run is pushed outside the clipped box
    where it cannot be reached.

    Pinned as the ordering between the shrink weights rather than as their
    values, which are free to move as long as the order survives.
    """

    css = _read_styles_css()

    def shrink(selector: str) -> float:
        start = css.index(f"{selector} {{")
        block = css[start : css.index("}", start)]
        match = re.search(r"flex(?:-shrink)?:\s*(?:[\d.]+\s+)?([\d.]+)", block)
        assert match is not None, f"{selector} declares no shrink weight"
        return float(match.group(1))

    # The root's crumb, and on the root's own page the dimmed directory that holds it,
    # share one rule, so they narrow the same way.
    root = shrink(".file-header-root,\n.folder-breadcrumb .folder-crumb-root")
    directory = shrink(".folder-breadcrumb .folder-crumb")
    current = shrink(".folder-breadcrumb .folder-crumb:not(.folder-crumb-root):last-of-type")
    structure = shrink(".folder-breadcrumb .folder-crumb-sep")

    assert root > directory > current > structure == 0

    # Whatever narrows says so, instead of being cut against the clip.
    crumb_start = css.index(".folder-breadcrumb .folder-crumb {")
    crumb_block = css[crumb_start : css.index("}", crumb_start)]
    assert "text-overflow: ellipsis" in crumb_block
    assert "min-width: 0" in crumb_block
    assert "overflow: hidden" in crumb_block


def test_a_mirrors_note_takes_nothing_from_the_address_and_is_whole_or_absent() -> None:
    """The rules that place a served mirror's note, its name, and its commit's copy control.

    What they do to a heading is layout, which needs a rendered page; the widths are
    measured in Chrome and recorded beside the note's rule. This pins what orders it.

    The note is written with the address and drawn after a file's copy control. It
    grows from a zero basis into only the space left by the address, so the root
    loses no subpixel width while the note is visible. Gone, it occupies nothing: it has
    no padding, its spacers are content, and its negative margin is the breadcrumb's
    gap. And it is never a stub: the text has a basis the row must fit, or it wraps out
    of the one line the note shows. What it does show ends in an ellipsis, because the
    start of the path says it is the cache and the end is a store's hexadecimal key.
    """

    css = _read_styles_css()

    def block(selector: str) -> str:
        start = css.index(f"\n{selector} {{")
        return css[start : css.index("}", start)]

    note = block(".file-header-mirror")
    assert "flex: 1 1 0;" in note
    assert "order: 1;" in note
    gap = re.search(r"gap: (\d+px);", block(".folder-breadcrumb"))
    assert gap is not None
    assert f"margin: 0 -{gap.group(1)} 0 auto;" in note
    assert "padding" not in note
    for declaration in ("min-width: 0;", "overflow: hidden;", "flex-wrap: wrap;", "height: "):
        assert declaration in note, declaration
    # Its two spacers are flex items of the note, so they shrink away with it.
    assert "flex: 0 0 10px;" in block(".file-header-mirror::before")
    assert f"flex: 0 0 {gap.group(1)};" in block(".file-header-mirror::after")
    text = block(".file-header-mirror-text")
    assert re.search(r"flex: 1 0 \d+em;", text), "the text has no basis to wrap below"
    for declaration in ("min-width: 0;", "overflow: hidden;", "text-overflow: ellipsis;"):
        assert declaration in text, declaration
    # The end is cut, not the start, and the same for a mirror's name in both headings:
    # a path's own rule reverses the direction, and a mirror's root undoes that.
    assert "direction" not in note + text
    assert "direction: ltr;" in block(
        ".mirror-source .file-header-root,\n.mirror-source .folder-crumb-root"
    )
    assert "direction: rtl;" in block(".file-header-root,\n.folder-breadcrumb .folder-crumb-root")
    # In the design's tokens: muted, at the header's size, which it inherits as the header's
    # other metadata does, and no color of its own (docs/design-system.md, "Type Scale").
    assert "color: var(--muted);" in note and "font-size" not in note
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(|oklch\(", note + text)

    # A mirror's navigation heading and a checkout's revision's are the name alone, so no
    # rule styles a ref beside a name. A pin with no mirror's ref is its name, which
    # narrows, and its commit never does.
    assert ".header-ref" not in css
    assert "min-width: 0;" in block(".header-home-name:has(> .header-revision) > .path")
    assert "flex: none;" in block(".header-revision")
    assert "flex: none;" in block(".root-details")
    assert "\n.header-copy " not in css
    assert "overflow-wrap: anywhere;" in block(
        ".root-details-info,\n.root-details-status:not(:empty)"
    )


def test_navigation_heading_shows_only_the_root_name() -> None:
    """The heading renders the basename; the served root rides alongside.

    The root itself is written once, by the shell, because it is a property
    of the server process rather than of a tree response and cannot change
    while the page lives. Re-deriving it per response is how the tooltip and
    the file header's prefix came to disagree about whether the home
    directory is spelled out or abbreviated.
    """

    js = _read_app_js()
    fn_start = js.index("function pathBaseHtml(path)")
    fn_block = js[fn_start : fn_start + 500]
    assert 'class="path-base"' in fn_block
    assert "path-dir" not in fn_block
    # loadTree refreshes the label, and reads the root rather than rewriting it. A pin
    # keeps the ref and commit the server rendered; tests/dom/source-kind-session.js
    # runs both branches.
    heading_start = js.index("function renderServedRootHeading(pathEl, root)")
    heading = js[heading_start : heading_start + 700]
    # Home draws the tree again: the same name is not written again under the pointer. The
    # name's text is compared, so a name with a quote, which the markup escapes and the
    # element's serialization does not, is the same name too (source-kind-session.js).
    assert (
        "if (pathEl.textContent !== pathBaseName(root)) {\n"
        "    pathEl.innerHTML = pathBaseHtml(root);"
    ) in heading
    tree_start = js.index('renderServedRootHeading(queryHtml("#header-home-name"), data.root)')
    assert "setServedRoot" not in js
    assert "updateRootDetailsStats()" in js[tree_start : tree_start + 2600]


def test_scan_completion_is_announced_on_the_inventory_change_channel() -> None:
    """Finishing a crawl must reach the rollup watches.

    Nothing changes at the end of a scan — no entry is added or removed —
    so the file store emits no op and no inventory-change event. Rollup
    watches refresh on that event alone, so without an explicit
    announcement a folder keeps rendering the last rollup it fetched,
    which still reports ``index_status: "scanning"``. The counts were
    right; the label above them never cleared.
    """

    js = _read_app_js()
    fn_start = js.index("async function refreshIndexProgress(force)")
    fn_end = js.index("function startIndexProgressPolling()", fn_start)
    fn_block = js[fn_start:fn_end]
    # Read before rendering: renderIndexProgress overwrites the record the
    # transition is detected against.
    assert fn_block.index('indexProgressLastRendered?.status === "scanning"') < fn_block.index(
        "renderIndexProgress(meta)"
    )
    assert "announceScanCompletion()" in fn_block

    announce_start = js.index("function announceScanCompletion()")
    announce_end = js.index("async function refreshTreeIfPendingTallies()", announce_start)
    announce_block = js[announce_start:announce_end]
    assert 'new CustomEvent("metabrowser:inventory-change"' in announce_block
    # Null paths mean "anything may have changed", which is what makes every
    # watch re-fetch rather than only those matching some path list.
    assert "paths: null" in announce_block


def test_styles_css_defines_index_progress_footer() -> None:
    css = _read_styles_css()
    assert ".index-progress {" in css
    assert ".index-progress-spinner {" in css
    assert ".tree-lazy-error {" in css
    spinner_start = css.index(".index-progress-spinner {")
    spinner_block = css[spinner_start : spinner_start + 400]
    assert "border: 2px solid var(--spinner-track)" in spinner_block
    assert "border-top-color: var(--spinner-accent)" in spinner_block
    assert "animation: spin 0.8s linear infinite" in spinner_block
    assert "var(--link)" not in spinner_block
    assert "@keyframes index-progress-spin" not in css


def test_progress_spinners_use_neutral_gray_tokens() -> None:
    """A spinner must not borrow an accent hue.

    Asserted as the property rather than as literals: the tokens are
    neutral when their chroma is zero, which stays true however the
    palette is written.
    """
    css = _read_styles_css()
    design_system = _read_design_system_md()

    light = css[: css.index('[data-theme="dark"] {')]
    for token in (
        "--spinner-track",
        "--spinner-accent",
        "--spinner-mini-track",
        "--spinner-mini-accent",
    ):
        match = re.search(rf"{token}: oklch\(\s*[\d.]+%?\s+([\d.]+)\s", light)
        assert match is not None, f"{token} must be defined as an oklch color"
        assert float(match.group(1)) == 0.0, (
            f"{token} carries chroma {match.group(1)}; a spinner stays neutral"
        )
    assert "Progress Spinners Stay Neutral" in design_system


# ── CSS skeleton tokens ───────────────────────────────────────


def test_styles_css_defines_tally_skeleton_bg_token() -> None:
    css = _read_styles_css()
    # :root token exists.
    assert "--tally-skeleton-bg:" in css


def test_styles_css_defines_tally_pending_class() -> None:
    css = _read_styles_css()
    # Rule body present and references the token.
    assert ".tally-pending {" in css
    assert "var(--tally-skeleton-bg)" in css
    # Slow opacity pulse, not a spinner.
    assert "@keyframes tally-pending-pulse" in css
    # Narrow variant for inline age cells.
    assert ".tally-pending.tally-pending-narrow {" in css
    # .tip-loading held italic "Loading …" copy in tooltips; the pending
    # cells now reuse the tally skeleton block instead.
    assert ".tip-loading {" not in css


# ── Activity poll fallback retained ──────────────────────────


def test_activity_polling_retired_in_favor_of_fs_change_ops() -> None:
    """The SPA no longer polls /api/activity; the inventory's
    background ActiveFileTracker emits fs.change ops with
    active/labels populated, mirrored into activeFiles via
    _mirrorActiveFromFsEntry."""

    js = _read_app_js()
    # No setInterval kicking pollActivity, no fetch("/api/activity").
    assert "setInterval(pollActivity" not in js
    assert 'fetch("/api/activity")' not in js
    # The new path: fs.change → _mirrorActiveFromFsEntry → active set.
    assert "_mirrorActiveFromFsEntry" in js
    assert "function refreshActivityBadge(path)" in js


def test_mirror_active_from_fs_entry_handles_transitions() -> None:
    """active→inactive flips trigger cache invalidation; the
    inactive→active flip switches the header badge to Live and
    can open a live stream. These behaviours moved out of
    pollActivity into the fs.change pipe."""

    js = _read_app_js()
    fn_start = js.index("function _mirrorActiveFromFsEntry(entry)")
    fn_block = js[fn_start : fn_start + 5000]
    # Inactive→active: switch badge + maybeOpenLiveStream
    assert "badge-running" in fn_block
    assert "maybeOpenLiveStream" in fn_block
    # Active→inactive: cache invalidation + revalidate
    assert "fileNeedsRevalidate.add" in fn_block


# ── Renderer filesystem-entry live update path ────────────────


def test_compute_cell_patch_returns_each_filesystem_row_shape() -> None:
    """Pre-fix, ``computeCellPatch`` returned ``null`` for any
    entry whose ``type !== "dir"`` — so file ops were silently
    dropped by ``applyCellPatch``. The fix routes file entries
    through their own patch shape (size + age + active class)."""

    js = _read_app_js()
    fn_start = js.index("function computeCellPatch(entry, options)")
    fn_block = js[fn_start : fn_start + 2500]
    # Each inventory type returns its own populated patch object.
    assert 'kind: "dir"' in fn_block
    assert 'kind: "symlink"' in fn_block
    assert 'kind: "file"' in fn_block


def test_apply_cell_patch_handles_every_tree_row_type() -> None:
    """Pre-fix, ``applyCellPatch`` only looked up
    ``.tree-folder[data-path=…]``. The fix picks the right
    selector by entry.type so existing file rows update on touch."""

    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : fn_start + 3000]
    assert ".tree-folder[data-path=" in fn_block
    assert ".tree-symlink[data-path=" in fn_block
    assert ".tree-file[data-path=" in fn_block
    assert "computeCellPatch(entry, treeRenderOptionsForElement(row))" in fn_block


def test_apply_cell_patch_replaces_a_stale_differently_typed_row() -> None:
    """A watcher may report file-to-link replacement as one upsert.

    The old row must leave synchronously so path de-duplication cannot reject
    the replacement. Former folders also lose their rendered child container.
    """

    js = _read_app_js()
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : fn_start + 1800]
    assert 'queryHtmlAll(`.tree-item[data-path="${safePath}"]`)' in fn_block
    assert "pathRows.length !== rows.length || removingRow" in fn_block
    assert "_removeRenderedRowsImmediately(entry.path)" in fn_block

    remove_start = js.index("function _removeRenderedRowsImmediately(path)")
    remove_block = js[remove_start : remove_start + 800]
    assert "tree-folder" in remove_block
    assert "tree-children" in remove_block
    assert "row.remove()" in remove_block


def test_apply_cell_patch_inserts_new_rows_under_expanded_parent() -> None:
    """When the entry's parent is rendered AND expanded, a new
    row is inserted in sorted position. Locks in the helper
    functions that compose this."""

    js = _read_app_js()
    # Helpers exist:
    assert "function _findChildContainerFor(parentRel, panelEl)" in js
    assert "function _insertRowSorted(container, entry, options, highlightChange)" in js
    assert "function _buildRowHtml(entry, options)" in js
    # applyCellPatch references them when no row exists.
    fn_start = js.index("function applyCellPatch(entry, highlightChange)")
    fn_block = js[fn_start : js.index("function _removeRenderedRows(path)")]
    assert "_findChildContainerFor" in fn_block
    assert "_insertRowSorted" in fn_block
    assert (
        "_insertRowSorted(container, entry, treeRenderOptionsForElement(panel), highlightChange)"
        in fn_block
    )


def test_remove_rendered_rows_is_called_from_fs_change_remove_branch() -> None:
    """The remove branch in ``fileStoreApplyChange`` must drop
    the rendered row(s) for the path (and any descendant rows
    when a folder is removed)."""

    js = _read_app_js()
    assert "function _removeRenderedRows(path)" in js
    fn_start = js.index("function fileStoreApplyChangeInner(ops)")
    fn_block = js[fn_start : js.index("function invalidateFilePreviews(ops)", fn_start)]
    assert "_removeRenderedRows(op.path)" in fn_block


def test_insert_row_sorted_respects_dirs_first_then_name_order() -> None:
    """The walker and ``_dir_tree`` both order children dirs-first
    then by name; the live insert path must match so a freshly
    inserted file lands in the same position the next ``/api/tree``
    fetch would put it."""

    js = _read_app_js()
    fn_start = js.index("function _treeSortKey(node)")
    fn_block = js[fn_start : fn_start + 600]
    # dirs map to 0, files to 1 — the comparator yields dirs first.
    assert 'node.type === "dir" ? 0 : 1' in fn_block


def test_remove_rendered_rows_drops_descendant_subtree_on_folder_remove() -> None:
    """When a directory row is removed, its sibling
    ``.tree-children`` subtree must go too — otherwise the rows
    remain visible (as orphans) even though the FileStore Map has
    dropped them."""

    js = _read_app_js()
    fn_start = js.index("function _removeRenderedRows(path)")
    fn_block = js[fn_start : fn_start + 800]
    assert "tree-folder" in fn_block
    assert "tree-children" in fn_block
    assert ".remove()" in fn_block


# ── Walker truncation banner ──────────────────────────────────


def test_load_tree_renders_truncation_banner_when_status_truncated() -> None:
    """When ``/api/tree`` returns ``tally_cache_status="truncated"``
    the SPA paints a banner above the tree summary so the user
    knows the walker hit ``INVENTORY_MAX_FILES`` and the tree is
    partial."""

    js = _read_app_js()
    fn_start = js.index("async function loadTree(")
    # To the end of the function rather than a fixed window: a hand-tuned
    # character count silently stops covering the branch it was written for the
    # first time anything above it grows.
    fn_block = js[fn_start : js.index("\n}\n", fn_start)]
    assert 'data.tally_cache_status === "truncated"' in fn_block
    assert "treeTruncationNoteHtml(data.tally_cache_max_files)" in fn_block
    assert "tree-truncation-note" in js
    assert "Bump <code>INVENTORY_MAX_FILES</code>" not in fn_block
    assert "function treeTruncationNoteHtml(maxFiles)" in js
    assert "File list incomplete." in js
    assert "some files and folders are not shown." in js


def test_index_progress_completion_inserts_truncation_banner() -> None:
    js = _read_app_js()
    fn_start = js.index("async function refreshIndexProgress(force)")
    fn_block = js[fn_start : fn_start + 2500]
    assert "meta?.truncated" in fn_block
    assert "ensureTreeTruncationNote(meta.max_files)" in fn_block


def test_styles_css_defines_tree_truncation_note() -> None:
    """The truncation banner ships its own CSS rule."""

    css = _read_styles_css()
    assert ".tree-truncation-note {" in css


def test_tree_pane_allows_selection_for_informational_text() -> None:
    """The nav pane contains warnings and status text that users may
    need to copy. Selection should be disabled on clickable controls,
    not inherited by every child of ``.tree-pane``."""

    css = _read_styles_css()
    tree_pane_start = css.index(".tree-pane {")
    tree_pane_block = css[tree_pane_start : css.index("}", tree_pane_start)]
    truncation_start = css.index(".tree-truncation-note {")
    truncation_block = css[truncation_start : css.index("}", truncation_start)]
    assert "user-select" not in tree_pane_block
    assert "user-select" not in truncation_block


def test_clickable_nav_controls_disable_selection() -> None:
    css = _read_styles_css()
    for selector in (".tree-item {", ".tree-page-more {", ".tab-btn {"):
        start = css.index(selector)
        block = css[start : css.index("}", start)]
        assert "user-select: var(--toggle-user-select);" in block


def test_text_selection_rule_is_documented_in_design_system() -> None:
    css = _read_styles_css()
    design_doc = _read_design_system_md()
    assert "Informational text" in css
    assert "Never put `user-select: none` on a container" in css
    assert "Text selection is content behavior" in design_doc
    assert "Do not set `user-select: none` on a broad container" in design_doc


def test_summary_refresh_is_not_gated_on_the_row_it_installs() -> None:
    """The tally refresh must reach the fallback summary row too.

    Two summary rows exist and they refresh by different means. The plain
    ``.tree-summary`` row carries ``.tree-summary-count`` /
    ``.tree-summary-size``, which ``updateRootAggregatePresentation`` patches
    live from the walker's root upsert. The split row owns the filter tallies
    and refreshes them by refetching ``/api/tree?depth=0``.

    Gating that refetch on ``.tree-summary-split`` made it unreachable from the
    fallback: a first paint that landed before the index could answer rendered
    the plain row, and the refresh that would replace it was the only thing
    that could — so the type and age menus kept their partial counts for the
    life of the page while the totals beside them stayed live. Measured on a
    400,000-file tree: the menu offered "past day 198,998" against a server
    reporting 400,002, and no refresh was issued for the whole crawl.
    """

    js = _read_app_js()
    start = js.index("function rootSummaryWanted()")
    guard = js[start : js.index("\nfunction ", start + 1)]
    assert '.querySelector(".tree-summary")' in guard, (
        "the refresh must run for either summary row, not only the split one"
    )
    assert '.querySelector(".tree-summary-split")' not in guard, (
        "gating on the split row makes the refresh unreachable from the fallback row"
    )
    start = js.index("async function fetchRootSummary()")
    block = js[start : js.index("\nfunction ", start + 1)]
    assert "paintTreeSummary(" in block
    start = js.index("function paintTreeSummary(html)")
    block = js[start : js.index("\n}\n", start)]
    # Either row is replaced in place, in the Files metadata band outside the panel, and no
    # cached copy of the panel's chrome holds one to go stale after it is replaced: a
    # source swap repaints the panel and leaves the band as it is.
    assert 'document.querySelector(".tree-summary")' in block
    assert 'filesMetadataBand()?.insertAdjacentHTML("afterbegin", html)' in block
    assert "_lastTreeSummaryHtml" not in js
    assert "chromeHtml: truncationHtml," in js


def test_the_navigation_path_row_takes_one_height_and_the_view_header_its_rows() -> None:
    """The navigation column's path row is a fixed height; the main view's header is rows.

    The navigation's path row reads its height from one token, so its rule sits where it
    sits whatever the path's font set measures. The main view's header is a view header
    (docs/design-system.md, "View Headers"): rows on the main view's ground, with no fixed
    height of its own. Its first row, the eyebrow, is the path row's twin across the
    divider (mb-ch82): the same height token, the same rule, and the same text size, so the
    two rules are one line and the two rows' text one baseline;
    tests/dom/view-header-chrome.mjs measures both in Chrome. Under the heading row the
    one rule is the tab bar's.
    """

    css = _read_styles_css()

    def block(selector: str) -> str:
        start = css.index(f"{selector} {{")
        return css[start : css.index("}", start)]

    nav = block(".app-header")
    assert "height: var(--pane-header-row-height)" in nav
    assert "border-bottom: 1px solid var(--border)" in nav
    assert "min-height: var(--pane-header-row-height)" not in css
    assert "--pane-header-row-height:" in css
    view = block(".view-header")
    assert "background: var(--bg);" in view
    assert "flex-direction: column;" in view
    assert "border" not in view and "height" not in view
    eyebrow = block(".view-header-eyebrow")
    assert "height: var(--pane-header-row-height);" in eyebrow
    assert "border-bottom: 1px solid var(--border);" in eyebrow
    assert "align-items: center;" in eyebrow
    assert "font-size: var(--nav-font-size);" in eyebrow
    bar = block(":is(.preview-pane, .preview-file-stage) .tab-bar")
    assert "background: var(--bg);" in bar
