# Design RFC: Phase 2 Unified Surface Retention Architecture (`MetabrowserSurfaceStore`)

**Date:** 2026-12-29

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft — pending adversarial technical design review before implementation
(`mb-nc8f`, under epic `mb-5j51`, implementing Phase 2 beads `mb-3b9a` and `mb-y2gx`
from
[instant navigation and smooth large-page scrolling](plan-2026-12-29-instant-navigation-and-smooth-scrolling.md))

## Overview

Phase 1 (#1302) eliminated duplicate Markdown `POST` uploads, Commits tab serial
waterfalls, missing server validators, and six synchronous scroll-jank bugs.
Even with zero network requests on revisits, returning to a large Markdown file still
takes roughly a quarter-second because the browser shell destroys `#preview-pane` on
every navigation and rebuilds and re-lays out the entire DOM from scratch.
Switching among the four main tabs (`Files`, `Pulls`, `Issues`, `Commits`) and switching
among Pull Request or Stack sub-tabs suffers the same teardown-and-rebuild tax.

This RFC specifies the Phase 2 **Unified Surface Retention** architecture (`H112`,
paired with `H99a`, `H100`, and `H105`): a single bounded `MetabrowserSurfaceStore`
owning preview-surface lifecycle, two-tier retention, `suspend()`/`resume()` hooks,
DOM/ID isolation, staleness revalidation, and PR/Stack sub-tab retention, together with
its interaction contracts across every existing Phase 1 client and server cache.

## Goals

- **Sub-frame return to settled surfaces:** Switching main tabs (`F`/`P`/`I`/`H` or
  clicks), switching PR or Stack sub-tabs, and revisiting recent Files, Commits, Pull
  Requests, or Issues via clicks or Back/Forward paints the retained surface on the next
  frame with zero data requests and zero breathing boxes when still fresh.
- **Exact functional, accessibility, print, and CLI/UI parity:** No stale content after
  edits, SSE reconnects, manual Refresh, `head_moved`, ref moves, or `goHome()`.
  Keyboard shortcuts, focus management, ARIA/ID uniqueness, `@media print`,
  find-in-page, and directional history transitions behave identically to an uncached
  mount.
- **Bounded memory in both Chrome and macOS `WKWebView`:** Hard caps on retained surface
  count and retained DOM/resource weight prevent unbounded growth during long browsing
  sessions.
- **Zero blocking startup-script regression:** Keep `devtools/check_startup_scripts.py`
  under its 220 KB ceiling and preserve cold folder-open asset request counts.
- **Single disposal by construction:** Every retained surface and sub-tab handle is
  disposed at most once, even under overlapping async navigations, evictions, cache
  clears, or `pagehide`.

## Non-Goals

- Changing visible layout, chrome geometry, URL grammar, or route semantics.
- Retaining active/appending files (`activeFiles`) or bypassing ETag / `If-None-Match`
  revalidation on dirty or invalidated paths.
- Adding speculative compatibility shims; internal shell contracts update everywhere in
  lockstep.
- Implementing Phase 3 PR server prefetch tiers or Phase 4 off-main-thread Highlight.js.

## Current Codebase Inventory (Merged `main` at `079fcfdf1`)

### Main Tabs and Preview Pane Owners

`src/metabrowser/static/main-tabs.js` registers **four** main tabs (Repository `Pulse`
is a root-folder view tab `L` in `builtin_plugins/folder/pulse-view.js`, not a main
tab):

| Main Tab | Key | Owned Routes | Nav Controller | Preview Claim Owner | Rendered Kinds |
| --- | --- | --- | --- | --- | --- |
| `files` | `F` | `/view/*` | `app.js` | `file` (`app.js#selectFile`) | All file & folder kinds via `view-composition.js` |
| `pulls` | `P` | `/pulls`, `/pull/<n>[/<tab>[/<file\|sha>]]`, `/stack/<n>[/<tab>[/<file>]]` | `pulls-nav.js` | `pull-request` (`pull-route.js`) | `pull-request-list`, `pull-request`, `pull-stack` |
| `issues` | `I` | `/issues`, `/issue/<n>` | `issues-nav.js` | `issue` (`issue-route.js`) | `issue-list`, `issue` |
| `git` | `H` | `/commit/<rev>[/<file>]`, neutral `{gitLanding: true}` | `git-panel.js` | `git` (`git-panel.js`) | Commit summary + diff plugin |

### Sub-Tabs Inside Preview Surfaces

- **File / Folder view tabs** (`view-composition.js`): `<div class="tab-bar">` plus
  sibling `[data-tab-content]` panels, currently hidden with `style.display = "none"`
  and lazy-mounted on first click.
- **PR sub-tabs** (`pull-page.js`): **6 tabs** — `guided` (`R`), `""`/`conversation`
  (`C`), `commits` (`M`), `docs` (`D`), `files`/Changes (`G`), `checks` (`E`). `paint()`
  currently calls `disposeGuided()`, `disposeCommitsView()`, `disposeDiff()`, and
  `body.replaceChildren(...)` on every tab switch; `docs` and `files` also share one
  `diffHandle` and tear it down when switching between them.
- **Stack sub-tabs** (`stack-page.js`): **3 tabs** — `guided`, `docs`, `changes`.
  `paintBody()` currently calls `disposeBody()` and `body.replaceChildren(...)` on every
  tab switch.
- **Issue detail** (`issue-page.js`): single surface (no sub-tabs).

### Direct-Child `#preview-pane > *` and Scroller Consumers

Wrapping retained surfaces inside `#preview-pane` must explicitly satisfy **every**
existing shell and plugin consumer that queries `#preview-pane` or assumes direct-child
relationships:

1. **Core layout & reading inset (`static/styles.css`):**
   `.container[data-nav-collapsed] .preview-pane > *` (`--reading-inset`),
   `:is(.tree-pane, .preview-pane) > *`,
   `:is(.preview-pane, .preview-file-stage) .tab-bar`, `#preview-pane` as
   `container: kpress-doc tab-host / inline-size` and `data-kpress-viewport` scroll
   root.
2. **Plugin `:has(> ...)` layout selectors (6 plugin stylesheets):**
   - `builtin_plugins/folder/activity.css`:
     `.preview-pane:has(> .folder-activity-host[data-active-view="true"]) > *`
   - `builtin_plugins/folder/overview.css`:
     `.preview-pane:has(> .folder-overview-host[data-active-view="true"]) > *` (and 3
     companion rules)
   - `builtin_plugins/folder/pulse-tab.css`:
     `.preview-pane:has(> .folder-pulse-host[data-active-view="true"]) > *`
   - `builtin_plugins/folder/contributors.css`:
     `.preview-pane:has(> .folder-contributors-host[data-active-view="true"]) > *`
   - `builtin_plugins/folder/styles.css`:
     `.preview-pane:has(> .folder-treemap-host[data-active-view="true"]) > *`
   - `builtin_plugins/markdown/markdown.css`:
     `.preview-pane:has(> .metabrowser-markdown-document[data-active-view="true"]) > *`
     and `.preview-pane > .metabrowser-markdown-document`
   - `builtin_plugins/github/styles.css`: `.github-pull` inherits `--reading-inset` from
     `.preview-pane > *`.
3. **Print rules (`static/styles.css` `@media print`):**
   `.preview-pane[data-printable="false"]::before`, `.preview-pane [data-tab-content]`,
   and
   `.preview-pane [data-tab-content][data-active-view="true"][data-printable="true"]` —
   suspended hosts MUST be excluded from print (`display: none !important` under
   `@media print`), even when they remain connected in `#preview-pane`.
4. **Keyboard shortcuts (`static/shell-keymap.js`):** `committed()` inspects
   `Array.from(pane()?.children ?? [])` to find `.tab-bar`, `.file-header`,
   `.pull-request-host`, `.pull-stack-host`, and `.issue-host`.
5. **Nav-collapse glide (`static/nav-collapse.js`):** `GLIDING_CONTENT` selects
   `#preview-pane > .view-header`, `#preview-pane > .tab-bar`, and
   `#preview-pane > .content-body`.
6. **Page labels, refresh, and directional history transition (`static/page-labels.js`,
   `static/refresh-plan.js`, `static/app.js`):**
   - `app.js#startFolderHeaderSubscription` queries
     `#preview-pane .folder-header-summary` (must scope to the **active** host so a
     suspended folder surface is never patched instead of the active one).
   - `app.js#showPreviewTab` reads `preview.dataset.renderedPath` and
     `:scope > .tab-bar`.
   - `app.js#startPreviewAtTop` manages `preview.scrollTop` and
     `preview.dataset.scrollAddress`.
   - `view-composition.js` checks `host.id === "preview-pane"` when applying active-view
     metadata and printing state.
   - `page-labels.js` reads `#preview-pane` heading/title and animates directional
     Back/Forward history transitions on `#preview-pane`.
   - `refresh-plan.js` inspects `#preview-pane` to decide which refresh providers are
     currently on screen.
   - Plugins (`pulls-page.js`, `issues-page.js`, `activity-view.js`,
     `event-log-views.js`, `plugin-sdk-views.js`) use
     `container.closest("#preview-pane")` as the shared scroll viewport.

## Proposed Architecture

### 1. Module Placement and Startup-Script Budget

`devtools/check_startup_scripts.py` enforces a strict blocking `<head>` budget (25
requests, 220 KB transferred; `main` currently sits a few hundred bytes below the
ceiling), and `tests/test_preview_pane_state_js.py` and
`tests/test_source_line_anchors.py` pin cold folder-open on-demand requests to
`["view-composition.js", "plugin-sdk-views.js", "view-header.js"]`.

- Create **`src/metabrowser/static/surface-store.js`** under strict `tsconfig.json`,
  exposing `window.MetabrowserSurfaceStore` with a pure browserless-testable state
  machine plus thin DOM host helpers.
- Register `"surface-store"` in `server.py` `on_demand_script_bundles`, and include
  `surface-store.js` inside `"shell-tools"` and `"main-tabs"` (before `main-tabs.js`),
  so it loads immediately after first paint and never enters the eager `<head>` startup
  budget or adds a fourth request to cold `loadViewComposition()`.
- Keep `app.js` integration hooks tiny (`surfaceStore()?.…`), and offset them (net
  negative startup bytes) by moving preview staging helpers (`createFilePreviewStage`
  and stage-commit plumbing) out of eager `app.js` into on-demand `view-composition.js`
  while keeping verbatim-extracted `app.js` function boundaries compatible with
  `tests/dom/preview-pane-state-session.js` and `tests/dom/view-tab-hold-session.js`.

### 2. Surface Keys and Entry Model

Every rendered preview surface is a single `SurfaceEntry` in `MetabrowserSurfaceStore`,
keyed by a canonical, source-qualified surface key:

| Surface | Canonical Key | Notes |
| --- | --- | --- |
| File or folder | `file:<sourceScope>:<path>` | `<sourceScope>` binds the active source/pin (working tree vs `git:<rev>` vs `tree:<kind>:<selector>`), preventing cross-revision collisions |
| Git commit | `git:<fullSha>` | Always keyed by resolved 40-hex commit OID, never a mutable branch ref |
| Pull request | `pull:<number>` | Holds all 6 sub-tab sibling hosts internally |
| Pull stack | `stack:<number>` | Holds all 3 sub-tab sibling hosts internally |
| Pulls list | `pulls:list` | Overview list `/pulls` |
| Issue | `issue:<number>` | Detail page `/issue/<number>` |
| Issues list | `issues:list` | Overview list `/issues` |

Each `SurfaceEntry` holds:

- `key`, `tab` (`"files" | "pulls" | "issues" | "git"`), `kind`
- `host`:
  `<div class="preview-surface-host" data-surface-key="..." data-surface-state="staged|active|suspended">`
- `scrollTop`: saved `#preview-pane.scrollTop` captured on `suspend()`
- `activeViewId`: active view tab or sub-tab identifier
- `validator`:
  `{ etag?, trustMode?, sourceScope?, headSha?, recordRevision?, historyGeneration?, dirty: boolean }`
- `weight`: measured DOM node count (`host.getElementsByTagName("*").length`) plus
  optional heavy-resource estimate (e.g., canvas/PDF/image/Mermaid multiplier)
- `tier`: `"active" | "connected-hidden" | "detached"`
- `suspendedIds`: `Array<[Element, string]>` (see Section 5)
- `lifecycle`: `{ suspend?(), resume?(ctx), dispose?(), flush?(), refresh?() }`
- `disposed`: boolean enforcing single-disposal invariant
- `lastUsedSeq`: monotonic sequence number for deterministic LRU ordering

### 3. Frozen Public Contract (`window.MetabrowserSurfaceStore`)

To allow parallel implementation across Core/Files, GitHub, and Commits without merge
conflicts, all consumers talk to one small frozen seam:

```ts
interface MetabrowserSurfaceStore {
  acquire(key: string): SurfaceEntry | null;
  stage(spec: {
    key: string;
    tab: MainTabId;
    kind: SurfaceKind;
    host?: HTMLElement;
  }): SurfaceStage;
  commit(
    stage: SurfaceStage,
    meta: {
      validator?: SurfaceValidator;
      lifecycle: SurfaceLifecycle;
      activeViewId?: string | null;
      paneAttrs?: Record<string, string | null>;
    },
  ): SurfaceEntry;
  cancelStage(stage: SurfaceStage): void;
  resume(
    key: string,
    options?: {
      restoreScroll?: boolean;
      scrollTop?: number;
      paneAttrs?: Record<string, string | null>;
    },
  ): SurfaceEntry | null;
  suspendActive(reason?: string): void;
  markDirty(keyOrPredicate: string | ((entry: SurfaceEntry) => boolean)): void;
  evict(keyOrPredicate?: string | ((entry: SurfaceEntry) => boolean)): void;
  active(): SurfaceEntry | null;
  stats(): SurfaceStoreStats;
}
```

### 4. Two-Tier Bounded Retention and Memory Policy

Retention separates **laid-out instant surfaces** from **detached DOM surfaces**:

1. **Per-Main-Tab Active Pins (`tabPinned: Map<MainTabId, string>`):** Each of the 4
   main tabs pins its most recently active surface key so switching
   `Files ↔ Pulls ↔ Issues ↔ Commits` never evicts another tab’s current destination.
2. **Tier 1 — Connected-Hidden (`content-visibility: hidden`):**
   - Bounded by two named constants defined beside `surface-store.js` (to be tuned by
     Phase 2 Chrome + `WKWebView` measurements): a connected-surface count cap (target
     starting point: 6 — 4 main-tab pins + 2 recent) and a connected DOM-node budget.
   - Suspended Tier 1 hosts remain connected children of `#preview-pane` with
     `data-surface-state="suspended"`, `inert = true`, `aria-hidden = "true"`, and CSS:
     - `content-visibility: hidden` (skips paint and layout work while preserving
       computed style/layout boxes where the engine supports it)
     - `position: absolute; inset: 0; height: 0; min-height: 0; overflow: hidden; visibility: hidden; pointer-events: none; flex: 0 0 0;`
       so a suspended host **never** inflates `#preview-pane.scrollHeight`, disturbs
       scrollbar thumb geometry, intercepts pointer/scroll events, or appears in
       `@media print` (where suspended hosts additionally set
       `display: none !important`).
   - **WebKit / `WKWebView` caveat (explicitly flagged for adversarial review):** Verify
     `content-visibility: hidden` behavior in macOS 26 WebKit (including
     `getBoundingClientRect()`, `IntersectionObserver`, `ResizeObserver`, sticky
     headers, and memory retention of decoded images/canvases) before relying on it
     blindly; keep a clean CSS feature/engine fallback (`visibility: hidden` / detached
     Tier 2) if WebKit shows layout or memory pathologies.
3. **Tier 2 — Detached LRU:**
   - When Tier 1 count or node budget is exceeded, demote the least-recently-used
     non-active entry (evicting unpinned entries before other tabs’ pins) by restoring
     its `suspendedIds`, calling `host.remove()`, and setting `tier = "detached"`.
   - Bounded by total retained surface count and total retained DOM-node /
     heavy-resource caps (excluding the currently active surface, though an oversized
     single surface may be marked non-retainable on leave so it disposes immediately
     instead of blowing the budget).
   - Eviction sets `entry.disposed = true` before invoking `entry.lifecycle.dispose()`
     in a `try/finally`, removes `host`, releases any plugin shortcuts inside `host`,
     and unregisters any `tabPinned` pointer.
4. **Global teardown hooks:**
   - On `pagehide` (`!event.persisted`), dispose all non-active surfaces cleanly.
   - On root switch or full `metabrowser:file-cache-cleared`, evict or mark dirty all
     affected file/folder surfaces.
   - On browser memory pressure or heavy surfaces (e.g., giant PDFs, huge binary hex
     views, or very large DOM trees above a single-surface retention ceiling), bypass
     retention on leave and dispose immediately.

### 5. DOM, Selector, ID-Collision, and Focus Isolation

Retaining multiple `.preview-surface-host` nodes inside `#preview-pane` introduces four
subtle failure modes that the design must close by construction:

1. **Direct-child `#preview-pane > *` CSS contract:** Every `.preview-pane > *` and
   `.preview-pane:has(> ...)` selector listed in the inventory above must match the
   **active** surface host cleanly and **never** match a suspended or staged sibling
   host:
   - Scope `.preview-pane` wrapper selectors to
     `.preview-surface-host[data-surface-state="active"]` (for example,
     `.preview-surface-host[data-surface-state="active"] > *` for `--reading-inset` and
     `.preview-pane:has(> .preview-surface-host[data-surface-state="active"] > .folder-overview-host[data-active-view="true"])`).
   - Update `shell-keymap.js`, `nav-collapse.js`, `app.js`, `view-composition.js`,
     `page-labels.js`, and `refresh-plan.js` to resolve the active surface root via a
     single shared helper (`activePreviewRoot(pane)`) rather than scanning all children
     of `#preview-pane`.
2. **Duplicate DOM `id` collisions across connected-hidden hosts:** Multiple Markdown
   docs, PR conversations, or diff views can share identical heading IDs (`#overview`,
   `#installation`), TOC anchors, or ARIA `id`s.
   - On Tier 1 suspend, rewrite non-SVG element IDs (and evaluate `aria-labelledby`,
     `aria-describedby`, `aria-controls`, `for`, and internal `<a href="#...">`
     implications — **specifically flagged for adversarial review**: whether stripping
     `id` breaks internal `use`/`clipPath`/`linearGradient` inside SVG or ARIA refs on
     resume, and whether Tier 1 should only hold surfaces after IDs are scoped or
     restore them synchronously before paint/fragment scroll).
   - On resume or Tier 2 detach, restore original IDs deterministically before
     `resume()` or fragment scrolling runs.
3. **Focus, keyboard, and find-in-page isolation:**
   - Suspended hosts carry `inert = true` and `aria-hidden = "true"`.
   - Before suspending, if `document.activeElement` lies inside the leaving host, move
     focus cleanly (or let the incoming navigation/tab claim focus) so focus never gets
     trapped in an `inert` subtree.
   - Check Chrome/WebKit `Cmd+F` / find-in-page interaction with
     `content-visibility: hidden` (unlike `hidden="until-found"`,
     `content-visibility: hidden` + `inert` + `aria-hidden="true"` should not match
     find-in-page; verify in Chrome and WebKit).
4. **Scoped plugin shortcuts:** `view-composition.js` and `shell-keymap.js` must
   release/suspend pane-level plugin shortcuts when a surface suspends and re-bind them
   on `resume()`, without losing registered shortcut handlers until true `dispose()`.

### 6. `suspend()` / `resume()` Lifecycle Contracts

All `suspend()` and `resume()` hooks are additive on existing view/page handles;
`dispose()` remains the terminal teardown path:

- **Files / Folders (`app.js` + `view-composition.js`):**
  - `suspend()`: capture `#preview-pane.scrollTop`; set
    `MetabrowserViewState.setActive(activeView, false)` (pausing live
    subscribers/timers); stop `folderHeaderSubscription`; close any live file stream;
    call optional `handle.suspend?.()` on mounted plugin views; suspend pane shortcuts.
  - `resume()`: re-attach if detached; restore IDs; flip `active`; mirror pane dataset
    attributes (`renderedPath`, `activeView`, `printable`, `printProfile`); re-enable
    `MetabrowserViewState.setActive(activeView, true)` and `handle.resume?.()`; restart
    `folderHeaderSubscription` (for folders) and live stream (if applicable); restore
    `scrollTop` unless a `#fragment` or fresh navigation overrides it; sync
    `shellKeymap`.
- **Commits (`git-panel.js` + `diff-view.js`):**
  - `suspend()`: call `diffHandle.suspend()` (disconnects `IntersectionObserver` and
    cancels pending hydration rAF ticks while preserving already-hydrated `.diff-file`
    DOM); save `scrollTop`; release pane shortcuts.
  - `resume()`: call `diffHandle.resume()` (re-attaches `IntersectionObserver` and
    resumes hydration for any remaining unhydrated cards); if `historyGeneration` moved
    since commit, run `revalidateMountedSummary()` in place to refresh ref badges;
    restore `scrollTop`.
  - `landOnNewestCommit`: if `ensureHistory({ backgroundHeadCheck: true })` resolves to
    the same top `commit.id` already retained in `git:<sha>`, resume that surface
    directly with zero diff rebuild.
- **GitHub Pulls / Stacks / Issues (`pull-route.js`, `issue-route.js`, `pull-page.js`,
  `stack-page.js`, `pulls-page.js`, `issue-page.js`, `issues-page.js`):**
  - `suspend()`: flush `keepPlace` / `scrollPlace`; pause polling timers, timeline
    backoff timers, idle comparison prefetch, `IntersectionObserver`, and active sub-tab
    `diffHandle.suspend()` — reusing visibility-pause logic without aborting `owner` or
    disposing controllers.
  - `resume(routeTarget)`: reconnect observers, restore scroll/place, call
    `land(routeTarget)` if the target sub-tab or file changed (e.g.,
    `/pull/42/files/foo.py`), and trigger a quiet background `controller.poll()` if
    `head_moved`, catalog record revision moved, or the surface slept longer than its
    freshness TTL.
- **Main-tab switching (`main-tabs.js` + `app.js`):**
  - Replace destructive `deps.cancelPreview()` on tab switch and Back/Forward with
    `deps.suspendPreview(leavingTab)`: aborts any *in-flight* preview fetch/stage,
    suspends the currently committed surface into `MetabrowserSurfaceStore` (preserving
    its DOM, scroll, and pin), and leaves its lifecycle alive.
  - `goHome()` explicitly resets/evicts the root surface (or forces the default Home
    view and top scroll position) to preserve exact Home semantics.

### 7. PR (6-Tab) and Stack (3-Tab) Sub-Tab Retention

Inside `pull-page.js` and `stack-page.js`:

- Replace single-container `body.replaceChildren(...)` teardown with **per-sub-tab
  sibling host elements** inside `body`:
  - `pull-page.js`: 6 distinct hosts (`guided`, `conversation`, `commits`, `docs`,
    `files`, `checks`), separating `docs` and `files` (`Changes`) into independent
    `diffHandle` instances so `Docs ↔ Changes` never tears down and rebuilds.
  - `stack-page.js`: 3 distinct hosts (`guided`, `docs`, `changes`).
- Toggle sub-tab hosts via `data-subtab-state="active|suspended"` (same suspended CSS
  and `inert` / `aria-hidden` rules, plus `diffHandle.suspend()`/`resume()` and
  per-sub-tab `scrollTop` preservation coordinated with `keepPlace`).
- Dispose a sub-tab host **only** when its underlying revision/comparison invalidates
  (e.g., `head_moved` accepted, `comparison.key` changes) or when the enclosing PR/Stack
  page is disposed.

### 8. Single-Layout Staging (`H100`), `content-visibility` View Tabs (`H99a`), and Idle Pre-Mount (`H105`)

- **`H100` (Single-layout mount):** Stage new file/folder previews directly inside their
  final `.preview-surface-host` (already appended to `#preview-pane` at full inline size
  with `data-surface-state="staged"`,
  `position: absolute; inset: 0; opacity: 0; pointer-events: none; inert`). On commit,
  flip attributes (`staged → active`, previous `active → suspended`) with zero node
  reparenting (`replaceChildren` eliminated), cutting Markdown/KPress layout passes from
  2 to 1.
- **`H99a` (`content-visibility: hidden` view tabs):** In `view-composition.js`, toggle
  hidden `[data-tab-content]` panels using `.view-tab-panel-hidden`
  (`content-visibility: hidden; position: absolute; inset: 0; height: 0; overflow: hidden; visibility: hidden; pointer-events: none;`
  \+ `inert` + `aria-hidden="true"`), with a DOM-node fallback to `display: none` if
  hidden view tabs exceed the node cap.
- **`H105` (Idle sibling view-tab pre-mount):** After the active view settles, schedule
  one `window.metabrowser.whenIdle(...)` task (cancelled immediately on `suspend()`,
  navigation, or `dispose()`) to pre-mount eligible lightweight sibling view tabs (e.g.,
  folder `overview`/`treemap`, small/medium file `source`/`rendered` below a size cap),
  marking them inactive (`MetabrowserViewState.setActive(el, false)`).

### 9. Complete Cache & Staleness Interaction Matrix (Phase 1 + Existing Caches)

Phase 2 adds a DOM-level cache **above** all existing client and server caches.
Every invalidation path must stay coherent across every layer:

| Existing Cache Layer | Owner / Scope | How Phase 2 Interacts & Invalidation Rule |
| --- | --- | --- |
| `fileCache` + `fileETags` + `fileNeedsRevalidate` | `app.js` (working tree & pinned files; folders are no-store) | Before resuming `file:<scope>:<path>`: clean hit only if `!fileNeedsRevalidate.has(path) && !activeFiles.has(path) && fileCache.has(path) && entry.validator.etag === fileETags.get(path)` and `!entry.validator.dirty`. On dirty hit, keep retained host visible as handoff while `selectFile` sends `If-None-Match`; `304` clears dirty flag and resumes in place with 0 rebuild; `200` stages a fresh host and disposes the old entry. Active files (`activeFiles`) are never retained on leave. |
| Folder live subscriptions & `fileStore` SSE | `app.js`, `view-composition.js` | Folders are no-store in `fileCache`. Any `fs.change` inside the folder, `fs.snapshot`, `rereadFiles`, or `metabrowser:file-ages-landed` marks the retained folder surface `dirty`. On resume, show retained host immediately if non-empty and run `composition.refresh()` / reread in place if dirty. |
| `rendered.js` client Markdown LRU (`renderCaches`) + `metabrowser:inventory-change` / `refresh-plan.js` | `builtin_plugins/markdown/` | **Critical coherence hazard:** Editing an embedded image on disk changes `raw_versions` without changing the `.md` file’s own `fileETags` entry! Phase 1 D2 clears `renderCaches` on `fs.change`, `metabrowser:inventory-change` (`kind === "snapshot"`), and manual Refresh (`refresh-plan.js`). Phase 2 MUST mirror those exact signals onto retained Markdown/Mermaid surfaces (`markDirty` for Markdown surfaces on image/asset `fs.change`, SSE snapshot, and manual Refresh) so a retained Markdown DOM host never outlives a cleared `renderCaches` entry! |
| Server `_KPRESS_RENDER_CACHE` (`GET /api/kpress/render`) | `server.py` | Varies by `active_content`, `raw_versions`, `BUILD_TAG`, and `kpress_asset_url_prefix()`. When a retained Markdown surface is marked dirty and re-rendered, conditional `ETag` returns `304` when neither source nor `raw_versions` changed, or `200` with fresh HTML when an embedded asset changed. |
| `COMMIT_DETAIL_ANSWERS`, `COMMIT_MARKDOWN_ANSWERS`, `ComparisonCache` | `git/routes.py`, `diff/sidekick.py` | Commit content & diff for `<fullSha>` are immutable; only `refs` badges move with `historyGeneration`. Local-folder `.gitattributes` / config edits change `sidekick.py`’s `_folder_comparison_token` on the server; manual Refresh (`refresh-plan.js`) must evict retained `git:<sha>` surfaces on non-pinned folders so an attributes/textconv edit is visible after Refresh. |
| `_NODES_PARSE_CACHE` (`structured?projection=nodes`, `/parsed`) | `builtin_plugins/structured/` | Keyed by root/subject identity + fingerprint. File dirty/revalidation signals on `file:<scope>:<path>` automatically revalidate structured surfaces via `If-None-Match`. |
| `PullsNav`, `IssuesNav`, `mb.objects`, PR/Stack `controller.poll()` | `builtin_plugins/github/` | On PR/Stack/Issue resume, compare `entry.validator.recordRevision` against the nav/object store and `head_moved`. If newer metadata arrived while suspended, trigger quiet in-place refresh (`controller.poll()` / `paint()`) without flashing a skeleton; if `head_moved` invalidated comparisons, dispose stale diff sub-tab hosts and re-hydrate cleanly. |
| Trust mode (`active_content`) & Source Pin (`METABROWSER_SOURCE_PIN` / `METABROWSER_TREE_SOURCE`) | `server.py`, `app.js` | Every surface key and validator records `sourceScope` and `trustMode`. Changing source/pin or trust state evicts all mismatched retained surfaces immediately (fail closed — never resume an active-content DOM host under an untrusted/inert context or vice versa). |

## Adversarial Review Focus Checklist

Before any Phase 2 implementation code is written, an independent adversarial technical
design review (`mb-nc8f`) must try to break this design across:

1. **State-machine races and re-entrancy:** Overlapping `stage()` / `commit()` /
   `suspendActive()` / `resume()` / `cancelStage()` / `evict()` calls; async file or PR
   renders resolving after the user switched tabs twice; single-disposal guarantee.
2. **Connected-hidden DOM hazards (Chrome and `WKWebView`):**
   `content-visibility: hidden` layout/memory/observer quirks in WebKit,
   `position: absolute; height: 0` effects on sticky headers and scroll restoration, SVG
   `<defs>`/`clipPath` and ARIA ID scoping bugs, `@media print`, `Cmd+F` find-in-page,
   focus trapping, and `getBoundingClientRect()` returning zeros inside suspended hosts.
3. **`#preview-pane > *` consumer breakage:** Any missed CSS rule, plugin `:has(> ...)`,
   `shell-keymap.js`, `nav-collapse.js`, `page-labels.js` directional swipe animation,
   or `refresh-plan.js` visibility check.
4. **Staleness and cache-coherence holes:** Embedded image edits in Markdown, folder
   live updates, SSE reconnects, manual Refresh, `gitattributes`/textconv edits on
   commits, PR `head_moved` and sub-tab cross-invalidation, `Back`/`Forward`,
   `goHome()`, and trust-mode / source-pin transitions.
5. **Memory & resource leaks:** Node count under-estimating Canvas/PDF/Mermaid/Image/JS
   closure retention; detached DOM trees pinned by global listeners, timers, or
   observers; `H105` idle pre-mount triggering unexpected network fetches or CPU spikes.
6. **Budget and test-harness constraints:** Blocking `<head>` startup-script budget,
   cold folder-open request assertions, and verbatim function extraction in
   `tests/dom/preview-pane-state-session.js`, `tests/dom/view-tab-hold-session.js`, and
   `tests/test_browser_client_filestore.py`.

## Proposed Implementation Stack (After Design Review Sign-Off)

Once all adversarial review findings are resolved in this RFC (Layer 1 of the formal
`gh stack`), implementation lands in clean, reviewable layers on top of it:

- **Layer 2 — Core `MetabrowserSurfaceStore`, Shell Lifecycle, and View Composition
  (`mb-3b9a` core + `mb-y2gx`):** `surface-store.js`, `server.py` bundle wiring,
  `view-composition.js` (`H99a`/`H100`/`H105`), `app.js`, `main-tabs.js`,
  `shell-keymap.js`, `nav-collapse.js`, `page-labels.js`, `refresh-plan.js`,
  `styles.css`
  + plugin `:has(> ...)` CSS updates, `types.d.ts`, and browserless DOM sessions.
- **Layer 3 — GitHub PR/Stack/Issues Surface & Sub-Tab Retention (`mb-3b9a` GitHub) and
  Commits/Diff Surface Retention (`mb-3b9a` Git + `mb-y2gx` commit LRU):**
  `pull-route.js`, `issue-route.js`, `pull-page.js` (6 sibling sub-tab hosts),
  `stack-page.js` (3 sibling sub-tab hosts), `pulls-page.js`, `issue-page.js`,
  `issues-page.js`, `git-panel.js`, `diff-view.js`, and focused DOM/Chrome tests +
  interleaved `transitions.mjs` & memory-guard measurements.

## References

- [Instant navigation and smooth large-page scrolling](plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)
- [Instant transitions and stable layout](plan-2026-11-11-ui-apparent-performance.md)
- [Browser shell architecture](../../architecture/arch-browser-shell.md)
- [Live delivery architecture](../../architecture/arch-live-delivery.md)
- [Storage, caching, schemas, and data flow](../../architecture/arch-storage-and-data-flow.md)
- [Rendering large content](../../../arch-large-content-rendering.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
