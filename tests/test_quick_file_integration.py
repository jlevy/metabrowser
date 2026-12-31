"""Structural integration checks for the client-side quick-file finder.

The search modules have focused JavaScript behavior tests. These checks protect the
application-shell seams that feed those modules and route an accepted result through
the existing preview navigation path.
"""

from __future__ import annotations

import asyncio
import re

from metabrowser import server as proc_browser
from tests.shell_request import shell_request


def _read_app_js() -> str:
    return proc_browser.STATIC_DIR.joinpath("app.js").read_text()


def _function_source(js: str, name: str) -> str:
    """One top-level function's source, up to the next column-zero definition.

    A fixed character window fails when an unrelated option is added above the
    asserted call, which measures position rather than behavior.
    """

    start = js.index(f"function {name}(")
    end = js.find("\nfunction ", start + 1)
    return js[start:] if end == -1 else js[start:end]


def _render_index_html() -> str:
    response = asyncio.run(proc_browser.index(shell_request()))
    return (
        response.body.decode()
        if isinstance(response.body, (bytes, bytearray))
        else str(response.body)
    )


def test_quick_file_assets_load_in_deferred_dependency_order() -> None:
    html = _render_index_html()
    asset_paths = (
        "/static/known-file-catalog.js",
        "/static/catalog-feed.js",
        "/static/file-fuzzy-match.js",
        "/static/search-controller.js",
        "/static/keyboard-shortcuts.js",
        "/static/overlay-layer.js",
        "/static/keyboard-help.js",
        "/static/key-reveal.js",
        "/static/shell-keymap.js",
        "/static/plugin-shortcuts.js",
        "/static/tree-keyboard-navigation.js",
        "/static/search-palette.js",
    )
    positions = []
    for asset_path in asset_paths:
        assert asset_path in html
        positions.append(html.index(asset_path))
    assert positions == sorted(positions)
    assert all(f'<script src="{asset_path}' not in html for asset_path in asset_paths)


def test_preview_is_a_programmatic_focus_destination() -> None:
    html = _render_index_html()
    assert 'id="preview-pane" data-kpress-viewport tabindex="-1"' in html


def test_file_preview_claims_and_checks_shell_ownership() -> None:
    js = _read_app_js()
    select_start = js.index("async function selectFile(")
    select_block = js[select_start : select_start + 5200]
    assert 'claimPreview("file", {' in select_block
    assert "isPreviewClaimCurrent(previewClaim)" in select_block

    render_start = js.index("function renderFile(data, preferredViewId, claim, options = {})")
    render_block = js[render_start : render_start + 700]
    assert "isPreviewClaimCurrent(renderClaim)" in render_block


def test_application_initializes_one_injected_quick_file_finder() -> None:
    js = _read_app_js()
    init_block = _function_source(js, "initQuickFileFinder")
    assert "MetabrowserKnownFileCatalog.create()" in init_block
    assert "MetabrowserSearch.createController" in init_block
    assert "MetabrowserSearch.createLocalFileProvider" in init_block
    assert "registerProvider(localProvider)" in init_block
    assert "MetabrowserSearchPalette.create" in init_block
    assert "getCatalogSnapshot" in init_block
    assert "getFileIcon" in init_block
    assert "openFile" in init_block
    assert "onNotFound" in init_block
    assert "overlay: window.MetabrowserOverlay" in init_block
    assert "resolveFocusFallback: resolveApplicationFocusFallback" in init_block
    assert "shortcuts: shortcutRegistry" in init_block

    loaded_start = js.rindex('addEventListener("DOMContentLoaded", async () =>')
    loaded_block = js[loaded_start:]
    assert loaded_block.index("await loadTree();") < loaded_block.index("initDeferredShellTools()")
    assert loaded_block.index("initDeferredShellTools()") < loaded_block.index(
        "startInventoryEventStream();"
    )
    assert "await initDeferredShellTools();" not in loaded_block
    deferred = js[js.index("async function initDeferredShellTools()") : loaded_start]
    assert deferred.count("initQuickFileFinder();") == 1


def test_quick_file_uses_the_shared_command_and_modal_owners() -> None:
    palette = proc_browser.STATIC_DIR.joinpath("search-palette.js").read_text()
    assert "function registerCommands()" in palette
    assert "function renderShortcutHints()" in palette
    assert "options.overlay.createModal" in palette
    assert 'id: "quick-file.open"' in palette
    assert 'id: "quick-file.close"' in palette
    assert "OPEN_KEYS" not in palette
    assert "HINT_GROUPS" not in palette
    assert 'hostDocument.addEventListener("keydown"' not in palette


# A document-level key listener, however the call is wrapped across lines.
DOCUMENT_KEY_LISTENER = re.compile(
    r"\b(?:hostDocument|document)\.addEventListener\(\s*\"key(?:down|up)\""
)


def test_registry_is_the_only_application_shortcut_dispatcher() -> None:
    registry = proc_browser.STATIC_DIR.joinpath("keyboard-shortcuts.js").read_text()
    assert registry.count('hostDocument.addEventListener("keydown"') == 1
    # The key reveal hears keys only through the registry's observer, and the registry's
    # one keyup listener, which exists only while an observer does, dispatches nothing.
    assert registry.count('hostDocument.addEventListener("keyup"') == 1
    for filename in (
        "key-reveal.js",
        "keyboard-help.js",
        "main-tabs.js",
        "overlay-layer.js",
        "plugin-shortcuts.js",
        "pulls-nav.js",
        "search-palette.js",
        "shell-keymap.js",
        "tree-keyboard-navigation.js",
    ):
        source = proc_browser.STATIC_DIR.joinpath(filename).read_text()
        assert DOCUMENT_KEY_LISTENER.search(source) is None, filename


def test_every_browser_observation_seam_feeds_the_known_file_catalog() -> None:
    js = _read_app_js()

    load_tree = js[
        js.index("async function loadTree(") : js.index("function treeTruncationNoteHtml")
    ]
    assert "knownFileCatalog?.observeInitialTree(data.tree)" in load_tree
    assert load_tree.index("observeInitialTree") < load_tree.index('"renderTreeNodes:root"')

    # Lazily fetched rows are observed in fetchSubtree, so a subtree pulled in
    # by the idle prefetch reaches the catalog the same as an expanded one.
    fetch_subtree = js[
        js.index("function fetchSubtree(path, group)") : js.index("async function loadSubtree(")
    ]
    assert "knownFileCatalog?.observeLazyTree(data.tree)" in fetch_subtree
    assert fetch_subtree.index("observeLazyTree") < fetch_subtree.index(
        "subtreeCache.set(key, data.tree)"
    )

    fetch_recent = js[
        js.index("function fetchRecent(cursor, preserveRows)") : js.index(
            "function commitRecentResponse(data, cursor)"
        )
    ]
    assert "commit: () => commitRecentResponse(data, cursor)" in fetch_recent
    commit_recent = js[
        js.index("function commitRecentResponse(data, cursor)") : js.index(
            "function renderRecentFromBase()"
        )
    ]
    assert "knownFileCatalog?.observeRecent(flat)" in commit_recent

    snapshot = js[
        js.index("function fileStoreApplySnapshot(scope, entries)") : js.index(
            "function fileStoreApplyChange(ops)"
        )
    ]
    assert "knownFileCatalog?.observeEventSnapshot(entries)" in snapshot

    changes = js[
        js.index("function fileStoreApplyChange(ops)") : js.index("// Mirror entry.active")
    ]
    assert "quickFileCatalogFeed?.onEventChange(ops)" in changes

    resync_start = js.index('addEventListener("fs.resync_required"')
    resync_block = js[resync_start : js.index("inventoryEventSource.onopen", resync_start)]
    assert "knownFileCatalog?.clear()" in resync_block

    outcome_start = js.index("function openedFileOutcome(path, data, preview, previewClaim)")
    outcome_block = js[outcome_start : outcome_start + 700]
    assert "knownFileCatalog?.observeNavigation" in outcome_block
    assert 'data.kind !== "folder"' in outcome_block


def test_catalog_feed_is_wired_into_every_stream_signal() -> None:
    """The complete-coverage feed rides the existing stream: deltas
    via ``catalog.change``, refetch on the sentinel snapshot and on
    resync, terminal coverage via ``capability.update``, and the bulk
    fetch starting only once the stream is subscribed (first open;
    the no-EventSource degradation path starts it directly)."""

    js = _read_app_js()

    snapshot_start = js.index('addEventListener("fs.snapshot"')
    snapshot_block = js[snapshot_start : js.index('addEventListener("fs.change"')]
    assert "quickFileCatalogFeed?.onSentinelSnapshot()" in snapshot_block

    change_start = js.index('addEventListener("catalog.change"')
    change_block = js[change_start : change_start + 400]
    assert "quickFileCatalogFeed?.onCatalogChange(data)" in change_block

    capability_start = js.index('addEventListener("capability.update"')
    capability_block = js[capability_start : capability_start + 900]
    assert "quickFileCatalogFeed?.onIndexComplete(data.index.truncated === true)" in (
        capability_block
    )
    assert "data.index.complete === true" in capability_block
    # A capped walk is terminal and must repair membership, but the callback
    # receives its truncated state so it cannot promote root coverage.
    assert "data.index.truncated !== true" not in capability_block

    progress_start = js.index("async function refreshIndexProgress(force)")
    progress_block = js[progress_start : js.index("function startIndexProgressPolling()")]
    completion_guard = progress_block.index("if (meta?.complete === true)")
    completion_call = progress_block.index(
        "quickFileCatalogFeed?.onIndexComplete(meta.truncated === true)"
    )
    assert completion_guard < completion_call

    resync_start = js.index('addEventListener("fs.resync_required"')
    resync_block = js[resync_start : js.index("inventoryEventSource.onopen", resync_start)]
    assert "quickFileCatalogFeed?.onResync()" in resync_block
    # The catalog clears before the feed refetches, not after.
    assert resync_block.index("knownFileCatalog?.clear()") < resync_block.index("onResync")

    onopen_start = js.index("inventoryEventSource.onopen")
    onopen_block = js[onopen_start : onopen_start + 700]
    assert "catalogFeedCanStart = true" in onopen_block
    assert "quickFileCatalogFeed?.start()" in onopen_block

    degraded_start = js.index("function startInventoryEventStream()")
    degraded_block = js[degraded_start : degraded_start + 600]
    assert degraded_block.index("catalogFeedCanStart = true") < degraded_block.index(
        "quickFileCatalogFeed?.start()"
    )
    assert "quickFileCatalogFeed?.start()" in degraded_block

    init_start = js.index("function initQuickFileFinder()")
    init_block = js[init_start : init_start + 1500]
    assert "window.MetabrowserCatalogFeed.create" in init_block
    assert "if (catalogFeedCanStart)" in init_block
    assert "quickFileCatalogFeed.start()" in init_block


def test_catalog_delivery_is_attributed_with_bounded_work_volume() -> None:
    feed = proc_browser.STATIC_DIR.joinpath("catalog-feed.js").read_text()

    assert '"knownFileCatalog:applyCatalogChange"' in feed
    assert '"knownFileCatalog:applyEventChange"' in feed
    assert '"knownFileCatalog:applyBulkSnapshot"' in feed
    assert "const BULK_APPLY_SLICE_ITEMS = 4_096" in feed
    assert "application.step(BULK_APPLY_SLICE_ITEMS)" in feed
    assert "metadata.candidate_visits = step.candidateVisits" in feed
    assert "metadata.work_items = step.workItems" in feed
    assert "catalog.beginCatalogChange(change.payload, BULK_APPLY_SLICE_ITEMS)" in feed
    assert "catalog.beginEventChange(change.ops, BULK_APPLY_SLICE_ITEMS)" in feed


def test_navigation_returns_explicit_palette_outcomes_and_revalidates_hits() -> None:
    js = _read_app_js()
    navigation = proc_browser.STATIC_DIR.joinpath("navigation.js").read_text()
    select_file = js[
        js.index("function fileSelectionFailureOutcome(") : js.index("// ── File rendering")
    ]
    assert 'status: "opened"' in select_file
    for status in ("not-found", "error", "cancelled"):
        assert f'status: "{status}"' in navigation
    assert "resp.status === 404" in select_file
    assert "fileNeedsRevalidate.capture(path)" in select_file
    assert "fileNeedsRevalidate.settle(path, revalidationMarker)" in select_file

    apply_navigation = js[
        js.index("async function applyNavigationTarget(target, context)") : js.index(
            "async function revealInTree("
        )
    ]
    # The palette's view wins; otherwise an anchored address asks for the Source view.
    assert "await selectFile(path, context.viewId || preferredView || " in apply_navigation
    # The file already shown takes the view a caller names too: the event log's Show in
    # timeline goes from its Errors view to its Timeline without leaving the file. The
    # target lets the compositor resolve an address when no explicit view won.
    assert "showPreviewTab(path, context.viewId || shownView, target)" in apply_navigation

    init_block = _function_source(js, "initQuickFileFinder")
    assert "fileNeedsRevalidate.add(path)" in init_block
    assert "return navigateToPath(path)" in init_block
    assert 'quickFileCatalogFeed?.onEventChange([{ op: "remove", path }])' in init_block


def test_selected_file_cancels_or_joins_matching_hover_prefetch() -> None:
    js = _read_app_js()
    helper = js[
        js.index("async function settleHoverPrefetchForSelection(path)") : js.index(
            "function shouldPrefetchFile"
        )
    ]
    assert "clearTimeout(hoverPrefetchTimer)" in helper
    assert "hoverPrefetchPath !== path" in helper
    assert "abortHoverPrefetch()" in helper
    assert "await hoverPrefetchPromise" in helper

    select_file = js[js.index("async function selectFile(") : js.index("// ── File rendering")]
    assert select_file.index("beginPreviewNavigation(previewClaim)") < select_file.index(
        "await settleHoverPrefetchForSelection(path)"
    )
    assert select_file.index("await settleHoverPrefetchForSelection(path)") < select_file.index(
        "const cached = fileCache.get(path)"
    )


def test_plugin_navigation_can_prefer_a_destination_view() -> None:
    """Folder visualizations can carry their view intent across navigation."""
    js = _read_app_js()
    sdk = (proc_browser.STATIC_DIR / "plugin-sdk.js").read_text()
    composition = (proc_browser.STATIC_DIR / "view-composition.js").read_text()
    types = (proc_browser.STATIC_DIR / "types.d.ts").read_text()
    folder = proc_browser.STATIC_DIR.parent / "builtin_plugins" / "folder"
    treemap = (folder / "treemap.js").read_text()
    treemap_map = (folder / "treemap-map.js").read_text()
    compact = (folder / "treemap-compact.js").read_text()

    assert "navigation: global.MetabrowserNavigationRoute.navigation" in sdk
    assert "function openPath(" not in sdk
    assert "type MetabrowserNavigationOpenOptions" in types
    assert "navigation: MetabrowserNavigationApi;" in types

    assert "async function selectFile(path, preferredViewId, refreshMounted = false)" in js
    assert "function renderFile(data, preferredViewId, claim, options = {})" in js
    assert "async function navigateToPath(path, preferredViewId, routeOptions)" in js
    assert "MetabrowserNavigationRoute.attachController(navigationController)" in js
    assert "metabrowser:open-path" not in js

    render_start = js.index("function renderFile(data, preferredViewId, claim, options = {})")
    render = js[render_start : render_start + 5000]
    assert 'const path = data.path || "";' in render
    # The caller's view, unless one was asked for by name while the file loaded.
    assert "preferredViewId: takeAwaitedPreviewView(path) ?? preferredViewId" in render
    assert "options.views.find((view) => view.id === options.preferredViewId)" in composition
    assert "options.views.find((view) => view.default)" in composition

    assert 'export const TREEMAP_VIEW_ID = "treemap";' in treemap_map
    assert "mb.navigation.open({ path: cell.path }, { viewId: TREEMAP_VIEW_ID })" in treemap
    # A compact map's cell opens the Treemap view at its folder.
    assert "{ viewId: TREEMAP_VIEW_ID }" in compact


def test_local_quick_file_modules_define_no_search_endpoint() -> None:
    for filename in (
        "known-file-catalog.js",
        "file-fuzzy-match.js",
        "search-controller.js",
        "search-palette.js",
    ):
        source = proc_browser.STATIC_DIR.joinpath(filename).read_text()
        assert "/api/search" not in source
