# Design RFC: Phase 2 Unified Surface Retention Architecture (`MetabrowserSurfaceStore`)

**Date:** 2026-12-29 (revised 2026-12-30 after adversarial technical design review A)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done — shipped across Stack #1314 (#1311, #1313, `b976ef698`) and Stack
#1321 (#1318, #1319, `5dd939056`), closing `mb-nc8f`, `mb-3b9a`, and `mb-y2gx` under
epic `mb-5j51`
([instant navigation and smooth large-page scrolling](plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)).

## Overview

Phase 1 (#1302) eliminated duplicate Markdown `POST` uploads, Commits tab serial
waterfalls, missing server validators, and six synchronous scroll-jank bugs.
Even with zero network requests on revisits, returning to a large Markdown file still
takes roughly a quarter-second because the browser shell destroys `#preview-pane` on
every navigation and rebuilds and re-lays out the entire DOM from scratch.
Switching among the four main tabs (`Files`, `Pulls`, `Issues`, `Commits`) and switching
among Pull Request or Stack sub-tabs suffers the same teardown-and-rebuild tax.

This RFC specifies the Phase 2 **Unified Surface Retention** architecture (`H112`,
paired with empirically gated `H99a`, `H100`, and strictly allowlisted `H105`): a single
bounded `MetabrowserSurfaceStore` integrated directly with `previewPane` claim tokens,
two-tier retention, opt-in per-kind reversible `suspend()`/`resume()` hooks, scoped
`#preview-pane` consumers, split file-vs-render staleness revalidation, PR/Stack sibling
sub-tab slots, and coherent invalidation across every Phase 1 and existing cache layer.

## Goals

- **Sub-frame return to settled surfaces:** Switching main tabs (`F`/`P`/`I`/`H` or
  clicks), switching PR or Stack sub-tabs, and revisiting recent Files, Commits, Pull
  Requests, or Issues via clicks or Back/Forward paints the retained surface on the next
  frame with zero data requests and zero breathing boxes when still fresh.
- **Exact functional, accessibility, print, and CLI/UI parity:** No stale content after
  edits, embedded Markdown asset edits, SSE reconnects, manual Refresh, theme/fontset
  changes, `diff.layout` toggles, `head_moved`, ref moves, `savedGitHubData` reset, or
  `goHome()`. Keyboard shortcuts, focus management, ARIA/SVG IDs, `@media print`,
  find-in-page, infinite scroll, and directional history transitions behave identically
  to an uncached mount.
- **Honest bounded memory in Chrome and macOS `WKWebView`:** Hard composite caps on
  retained surface count, DOM nodes, raw payload bytes, and canvas/image backing stores
  prevent unbounded RSS growth during long sessions.
- **Zero blocking startup-script regression:** Keep `devtools/check_startup_scripts.py`
  under its 220 KB ceiling and preserve cold folder-open asset request counts.
- **Single ownership and single disposal by construction:** Every surface commit and
  resume binds to a `previewPane` claim token, at most one `active` and one `staged`
  host exist at any moment, and every retained surface or sub-tab handle is disposed at
  most once.

## Non-Goals

- Changing visible layout, chrome geometry, URL grammar, or route semantics.
- Retaining active/appending files (`activeFiles`), `<embed>` PDF views (`pdf`),
  `<iframe sandbox>` HTML previews (`html`), or arbitrary unaudited plugin kinds.
- Adding speculative compatibility shims; internal shell contracts and their browserless
  test harnesses update in lockstep in the same commit.
- Implementing Phase 3 PR server prefetch tiers or Phase 4 off-main-thread Highlight.js.

## Current Codebase Inventory (Merged `main` at `079fcfdf1`)

### Main Tabs and Preview Pane Owners

`src/metabrowser/static/main-tabs.js` registers **four** main tabs (Repository `Pulse`
is a root-folder view tab `L` in `builtin_plugins/folder/pulse-view.js`, not a main
tab):

| Main Tab | Key | Owned Routes | Nav Controller | Preview Claim Owner | Rendered Kinds |
| --- | --- | --- | --- | --- | --- |
| `files` | `F` | `/view/*` | `app.js` | `file` (`app.js#selectFile`) | File & folder kinds via `view-composition.js` (retention opt-in by kind) |
| `pulls` | `P` | `/pulls`, `/pull/<n>[/<tab>[/<file\|sha>]]`, `/stack/<n>[/<tab>[/<file>]]` | `pulls-nav.js` | `pull-request` (`pull-route.js`) | `pull-request-list`, `pull-request`, `pull-stack` |
| `issues` | `I` | `/issues`, `/issue/<n>` | `issues-nav.js` | `issue` (`issue-route.js`) | `issue-list`, `issue` |
| `git` | `H` | `/commit/<rev>[/<file>]`, neutral `{gitLanding: true}` | `git-panel.js` | `git` (`git-panel.js`) | Commit summary + diff plugin |

### Sub-Tabs Inside Preview Surfaces

- **File / Folder view tabs** (`view-composition.js`): `<div class="tab-bar">` plus
  sibling `[data-tab-content]` panels, currently toggled via `style.display = "none"`
  and lazy-mounted on first click.
- **PR sub-tabs** (`pull-page.js`): **6 tabs** — `guided` (`R`), `""`/`conversation`
  (`C`), `commits` (`M`), `docs` (`D`), `files`/Changes (`G`), `checks` (`E`). `paint()`
  currently tears down on every tab switch; `docs` and `files` also share one singleton
  `diffHandle`.
- **Stack sub-tabs** (`stack-page.js`): **3 tabs** — `guided`, `docs`, `changes`.
  `paintBody()` currently calls `disposeBody()` and `body.replaceChildren(...)` on every
  tab switch.
- **Issue detail** (`issue-page.js`): single surface (no sub-tabs).

### Complete `#preview-pane` and Global `document` Consumer Audit

Every shell module, plugin stylesheet, and DOM query that assumes `#preview-pane` holds
only one active view directly under `#preview-pane` must migrate in lockstep in Layer 2
via a single shared `activePreviewRoot(pane)` helper:

1. **Core layout & reading inset (`static/styles.css`):**
   - `.container[data-nav-collapsed] .preview-pane > *` (`--reading-inset`) →
     `.container[data-nav-collapsed] .preview-pane > .preview-surface-host[data-surface-state="active"] > *`
   - `:is(.tree-pane, .preview-pane) > *` and
     `:is(.preview-pane, .preview-file-stage) .tab-bar`
   - `#preview-pane` remains `container: kpress-doc tab-host / inline-size` and the
     `data-kpress-viewport` shared scroll root.
2. **Plugin `:has(> ...)` and direct-child layout selectors (7 plugin stylesheets):**
   All wide-band `--reading-unit` rules must target
   `.preview-surface-host[data-surface-state="active"] > *` — the exact same element
   where `--reading-inset` is computed — so registered `<length>` resolution matches
   byte-for-byte:
   - `builtin_plugins/folder/activity.css`:
     `.preview-pane:has(> .preview-surface-host[data-surface-state="active"] > .folder-activity-host[data-active-view="true"]) > .preview-surface-host[data-surface-state="active"] > *`
   - `builtin_plugins/folder/overview.css`: all 4
     `.preview-pane:has(> .folder-overview-host...)` rules
   - `builtin_plugins/folder/pulse-tab.css`, `contributors.css`, `styles.css` (treemap)
   - `builtin_plugins/markdown/markdown.css`:
     `.preview-pane:has(> ... > .metabrowser-markdown-document...)` AND the two
     direct-child `.preview-pane > .metabrowser-markdown-document` rules (wide tables
     and sticky TOC grid)
   - `builtin_plugins/github/styles.css`: `.github-pull` inherits `--reading-inset` from
     the active surface host’s child.
3. **Print rules (`static/styles.css` `@media print`):** Suspended and staged hosts set
   `display: none !important` under `@media print`. Active-host printing reads
   `.preview-pane[data-printable=...]` and
   `.preview-surface-host[data-surface-state="active"] [data-tab-content][data-active-view="true"][data-printable="true"]`.
4. **Keyboard shortcuts (`static/shell-keymap.js`):** `committed()` reads
   `Array.from(activePreviewRoot(pane)?.children ?? [])`, and `MetabrowserSurfaceStore`
   MUST invoke `shellKeymap?.syncPane()` on every `commit()` and `resume()` (and
   `view-composition.js` on tab switch) so view-tab letter shortcuts (`D`/`S`,
   `O`/`M`/`L`/`A`/`C`) and header `Up` always track the active surface.
5. **Nav-collapse glide (`static/nav-collapse.js`):** `GLIDING_CONTENT` targets
   `#preview-pane > .preview-surface-host[data-surface-state="active"] > ...`.
6. **Page labels and Back/Forward directional swipe (`static/page-labels.js`):**
   - Update all 6 `:scope > .view-header` / `.github-pull` / `.issue-host` /
     `.git-commit-stage` / `.pull-request-list-host` / `.issue-list-host` queries to
     read from `activePreviewRoot(pane)`.
   - `page-labels.js`’s `MutationObserver` only animates Back/Forward arrival on
     `childList` `addedNodes`, which does **not** fire on Tier 1 resume or `H100`
     attribute flips. Add an explicit `pageLabels.surfaceActivated(host)` notification
     invoked by `MetabrowserSurfaceStore` on every `commit()` and `resume()` so
     directional history animations and native title/icon bridging fire identically.
7. **Shell DOM queries in `static/app.js` and `static/source-append.js`:**
   - `loadMoreCurrentText` (`app.js`) and `source-append.js`: scope `appendSourceText`,
     `syncTruncationWarning`, `syncLoadMoreFooter`, and
     `MetabrowserSourceLineAnchors.refresh` to `activePreviewRoot(pane)` (never
     `document`, which would append chunks into an earlier suspended source file).
   - `metabrowser:view-print-state` listener (`app.js`) and `view-composition.js`
     `selectTab`: pass `activePreviewRoot(pane)` (not `#preview-pane`) to
     `setActiveView`, replace `view-composition.js`’s `host.id === "preview-pane"` guard
     with `isActivePreviewHost(host)` so view-tab switches update `entry.activeViewId`
     and mirror `dataset.activeView`, `dataset.renderedPath`, `dataset.printable`, and
     `dataset.printProfile` onto `#preview-pane` (and explicitly clear
     `preview.dataset.renderedPath` when a non-file surface activates).
   - `beginPreviewNavigation` (`app.js`): inspect
     `activePreviewRoot(pane)?.firstElementChild` (not `preview.firstElementChild`,
     which hits the first suspended host) when checking for `.preview-empty` /
     `[data-preview-empty]`.
   - `startFolderHeaderSubscription` (`app.js`): scope `.folder-header-summary` lookup
     to the active host.
   - `flagRunEndedBadge` and `_mirrorActiveFromFsEntry` (`app.js`): scope
     `.file-header-badge.badge-live` / `.badge-running` queries to
     `activePreviewRoot(pane)` (not `document`).
   - `enhanceCurrentFileAfterOptionalAsset` (`app.js`): pass `activePreviewRoot(pane)`
     to `scheduleHighlightCode` so suspended hosts are never walked offscreen.
   - `showPreviewTab` and `startPreviewAtTop` (`app.js`): read tab bar from
     `activePreviewRoot(pane)`.
8. **Refresh plan & infinite scroll (`static/refresh-plan.js`,
   `static/plugin-sdk-views.js`):**
   - `refresh-plan.js` continues reading `preview.dataset.previewOwner` (kept in sync by
     unified claim/resume) and scopes any pane child lookup to
     `activePreviewRoot(pane)`.
   - `plugin-sdk-views.js#isHiddenInTree` MUST return `true` for any ancestor matching
     `[data-surface-state="suspended"]`, `[data-surface-state="staged"]`,
     `[data-subtab-state="suspended"]`, `[inert]`, or `.view-tab-panel-hidden`, so
     infinite-scroll sentinels on suspended `pulls:list`, `issues:list`,
     `folder:activity`, or `event-log` surfaces never fire while another surface
     scrolls.
   - Plugins using `container.closest("#preview-pane")` (`pulls-page.js`,
     `issues-page.js`, `activity-view.js`, `event-log-views.js`, `plugin-sdk-views.js`)
     continue finding `#preview-pane` cleanly as an ancestor.

## Proposed Architecture

### 1. Cold-Boot Contract, Module Placement, and Startup-Script Budget

`devtools/check_startup_scripts.py` enforces a strict blocking `<head>` budget (25
requests, 220 KB transferred), and cold folder-open assertions in
`tests/test_preview_pane_state_js.py` and `tests/test_source_line_anchors.py` pin
`loadViewComposition()`’s request list.

- **Frame-0 wrapper invariant (fixes cold-load race):** Every preview mount — cold or
  warm, `/view/*`, `/pull/*`, `/stack/*`, `/issue/*`, `/commit/*` — ALWAYS mounts inside
  a `<div class="preview-surface-host" data-surface-state="active">` child of
  `#preview-pane` from frame 0. Scoped
  `.preview-surface-host[data-surface-state="active"]` CSS selectors and
  `activePreviewRoot(pane)` therefore work identically before and after
  `surface-store.js` loads.
- **Deterministic single-slot bootstrap adoption:** Create
  **`src/metabrowser/static/surface-store.js`** under strict `tsconfig.json`, registered
  as `"surface-store"` in `server.py` `on_demand_script_bundles` and included in
  `"shell-tools"` and `"main-tabs"` (before `main-tabs.js`), keeping 0 bytes in eager
  `<head>` scripts and 0 extra requests on cold `loadViewComposition()`.
  - Before `window.MetabrowserSurfaceStore` loads, a tiny synchronous bootstrap helper
    records at most one committed surface in `window.__metabrowserPendingSurface`
    (`{ host, key, tab, kind, claim, validator, lifecycle, activeViewId, paneAttrs }`).
  - If a second navigation commits before `surface-store.js` arrives, the bootstrap
    helper deterministically disposes the prior pending entry and removes its host
    before installing the new one.
  - When `surface-store.js` evaluates, it immediately adopts
    `window.__metabrowserPendingSurface` as its sole `active` entry (clearing the slot)
    so the very first main-tab switch or navigation suspends and retains the cold-loaded
    surface cleanly with zero double-active hosts and zero leaked disposers.
- **Startup-script budget and test-harness lockstep:** Move `createFilePreviewStage` and
  preview-staging commit helpers out of eager `app.js` into on-demand
  `view-composition.js` / `surface-store.js` (net-negative eager startup bytes), and
  update the internal shell test harnesses (`tests/dom/preview-pane-state-session.js`
  including its `ASSET_BUNDLES` fixture, `tests/dom/view-tab-hold-session.js`, and
  `tests/test_browser_client_filestore.py`) in lockstep in the same Layer 2 commit, per
  `AGENTS.md`.

### 2. Surface Keys, Retention Opt-In, and Composite Weight Model

Retention is **opt-in by kind/capability** — never blindly retain arbitrary plugin views
until audited for reversible `suspend()`/`resume()` and safe detachment:

- **Retainable (by layer):**
  - Layer 2: `markdown`, `mermaid`, `text`/source, `image`, `structured`, `delimited`/
    `table`, `sqlite`/`fsqlite`, `binary`, `folder` (with per-view
    `suspend()`/`resume()` guards), `event-log`, `agents`.
  - Layer 3: `git` commits (`git-panel.js` + `diff-view.js`).
  - Layer 4: `pull-request`, `pull-stack`, `pull-request-list`, `issue`, `issue-list`.
- **Explicitly non-retainable (dispose on leave):**
  - `pdf` (`<embed type="application/pdf">` pins a heavy viewer process and reloads on
    detach/reattach).
  - `html` (`<iframe sandbox=...>` reloads document state on detach/reattach).
  - Active/appending files (`activeFiles.has(path)`).
  - Any unknown/third-party plugin view that does not opt in (unless later audited) or
    any single surface exceeding the single-surface weight ceiling.

Every retained `SurfaceEntry` uses a canonical, source-qualified key:

| Surface | Canonical Key | Notes |
| --- | --- | --- |
| File or folder | `file:<sourceScope>:<path>` | `<sourceScope>` binds working tree vs `git:<rev>` vs `tree:<kind>:<selector>` |
| Git commit | `git:<fullSha>` | Always keyed by 40-hex OID; `resume(ctx)` updates `stage.dataset.revision`, counterpart link, and optional `/commit/<rev>/<file>` target |
| Pull request | `pull:<number>` | Holds per-sub-tab sibling slots internally |
| Pull stack | `stack:<number>` | Holds per-sub-tab sibling slots internally |
| Pulls list | `pulls:list` | `resume(ctx)` reconciles `location.search` filters/query and resets scroll on filter change |
| Issue | `issue:<number>` | Detail page `/issue/<number>` |
| Issues list | `issues:list` | `resume(ctx)` reconciles `location.search` filters/query and resets scroll on filter change |

Each `SurfaceEntry` owns:

- `key`, `tab` (`"files" | "pulls" | "issues" | "git"`), `kind`, `retainable: boolean`
- `host`:
  `<div class="preview-surface-host" data-surface-key="..." data-surface-state="staged|active|suspended">`
- `scrollTop`: saved `#preview-pane.scrollTop` captured on `suspend()`
- `activeViewId`: active view tab or sub-tab identifier
- `validator`:
  - `etag?: string | null`
  - `trustMode: "active" | "inert"`
  - `sourceScope: string`
  - `themeEpoch: number`, `fontEpoch: number`
  - `headSha?: string | null`, `recordRevision?: string | null`,
    `historyGeneration?: number`
  - `dependentPaths?: Set<string>` — repo-relative asset/transclusion paths collected
    from `rendered.raw_versions` and wiki transclusions at commit time, so
    `metabrowser:file-cache-cleared` with `detail.paths` marks every dependent Markdown
    surface `{ revalidateFile: true, rerenderRequired: true }` even if `renderCaches`
    already evicted that document under `MAX_RENDER_CACHE_BYTES`.
  - `revalidateFile: boolean` — `/api/file` must be conditionally checked with
    `If-None-Match`; a `304 Not Modified` may clear `revalidateFile` and resume the DOM
    host in place if `!rerenderRequired`.
  - `rerenderRequired: boolean` — rendered output may be stale even if `/api/file`
    returns `304` (e.g., embedded Markdown image edited on disk changing `raw_versions`,
    `renderCaches` cleared, SSE snapshot reconnect, manual Refresh, or `themeEpoch`/
    `fontEpoch` change on a view that cannot patch in place).
    Forces a fresh render pass (which hits server `_KPRESS_RENDER_CACHE` `304` if
    `raw_versions` did not change, or `200` if it did).
- `weight`: **composite memory model** (never DOM node count alone):
  - `domNodes`: `host.getElementsByTagName("*").length`
  - `rawPayloadBytes`: byte length of retained `ctx.raw` / text/JSON buffers captured by
    the surface’s closures
  - `backingBytes`: estimated GPU/decoded backing store for retained `<img>`
    (`naturalWidth
    * naturalHeight * 4`) and `<canvas>` (`width * height *
      4`) elements (treemap `suspend()`zeroes its 4 HiDPI`<canvas>`backing stores via`zeroCanvas`
      so a suspended treemap contributes ~0 backing bytes while keeping its layout
      tree!)
- `tier`: `"active" | "connected-hidden" | "detached"`
- `disposers`: per-`SurfaceEntry` disposer bag (replaces the singleton
  `pluginViewLifecycle` in `app.js`!)
- `lifecycle`: `{ suspend?(), resume?(ctx), dispose?(), flush?(), refresh?() }`
- `disposed`: boolean enforcing single-disposal invariant
- `lastUsedSeq`: monotonic sequence number for deterministic LRU ordering

### 3. Unified Ownership State Machine (`MetabrowserSurfaceStore` + `previewPane`)

`MetabrowserSurfaceStore` and `navigation.js#createPreviewPaneLifecycle()` are **one
unified ownership machine**, not two competing ones:

- **Claim-bound transitions:** Every `stage()`, `commit()`, and `resume()` takes the
  current `previewPane` `claim` token.
  - `stage({ key, tab, kind, claim, host? })` cancels and disposes any prior pending
    stage before creating the new `SurfaceStage`.
  - `commit(stage, meta)` checks `previewPane.isCurrent(stage.claim)` and
    `!stage.cancelled`. If stale or cancelled, it safely disposes `stage` and returns
    `null` (no-op). Otherwise it atomically suspends the prior `active` entry (or
    disposes it if `!prior.retainable`), flips `stage.host` to `active`, mirrors
    `paneAttrs` (including setting or clearing `preview.dataset.renderedPath`) onto
    `#preview-pane`, updates `tabPinned`, calls `shellKeymap?.syncPane()` and
    `pageLabels.surfaceActivated(entry.host)`, and enforces tier/eviction budgets.
  - `resume(key, { claim, ... })` verifies `previewPane.isCurrent(claim)`, cancels any
    pending stage, atomically suspends the prior `active` entry, activates `entry`,
    settles `previewPane` (`previewPane.settle(claim, "content")` and
    `preview.dataset.previewOwner`), mirrors `paneAttrs` (including setting or clearing
    `preview.dataset.renderedPath`), reconciles `themeEpoch`/`fontEpoch`/route context,
    calls `entry.lifecycle.resume?.(ctx)`, restores scroll (unless suppressed by
    `#fragment` or filter change), and calls `shellKeymap?.syncPane()` and
    `pageLabels.surfaceActivated(entry.host)`.
  - `suspendActive(reason?)` cancels any in-flight stage and suspends (or disposes if
    non-retainable) the current `active` entry; idempotent when `active() === null`.
  - `evict(keyOrPredicate?)` cleanly suspends and disposes every matching entry —
    including the currently `active` entry if it matches (resetting `active()` to
    `null`, required for source-pin, trust-mode, and `savedGitHubData` resets) — and is
    re-entrancy-safe.
- **Eliminate legacy conflicting ownership hooks:**
  - Remove `retainedPullPageDispose` in `app.js` in Layer 4 once pull/stack surfaces are
    retained by `MetabrowserSurfaceStore` (kept in Layer 2 so unmanaged PR pages retain
    their existing handoff until Layer 4).
  - Replace the singleton `pluginViewLifecycle` in `app.js` / `view-composition.js` with
    per-`SurfaceEntry` disposer bags.
  - Key `view-composition.js`’s `installedViews` `WeakMap` by `.preview-surface-host`
    (never `#preview-pane`), so two retained folders never overwrite or delete each
    other’s view state.
  - Replace destructive `pullPageHost.release()` / `issuePageHost.release()` /
    `gitPanel.cancelPending()` on tab switch with reversible `suspend()`; reserve
    `dispose()` strictly for eviction, error, reset, or terminal teardown.
- **Hard invariants (tested browserlessly in `tests/dom/surface-store-session.js`):**
  1. At most **1** `data-surface-state="active"` host in `#preview-pane` at any moment.
  2. At most **1** `data-surface-state="staged"` host in `#preview-pane` at any moment.
  3. Every entry’s `dispose()` runs **at most once**, even under nested/re-entrant
     `evict()` or `cancelStage()`.
  4. `previewPane.holds(...)`, `preview.dataset.previewOwner`, and
     `surfaceStore.active()` never disagree after any committed transition.

```ts
interface MetabrowserSurfaceStore {
  adopt(pending: PendingSurfaceRecord): SurfaceEntry;
  acquire(key: string): SurfaceEntry | null;
  stage(spec: {
    key: string;
    tab: MainTabId;
    kind: SurfaceKind;
    claim: number;
    retainable?: boolean;
    host?: HTMLElement;
  }): SurfaceStage;
  commit(
    stage: SurfaceStage,
    meta: {
      validator: SurfaceValidator;
      lifecycle: SurfaceLifecycle;
      disposers?: Array<() => void>;
      activeViewId?: string | null;
      paneAttrs?: Record<string, string | null>;
      rawPayloadBytes?: number;
    },
  ): SurfaceEntry | null;
  cancelStage(stage?: SurfaceStage): void;
  resume(
    key: string,
    options: {
      claim: number;
      restoreScroll?: boolean;
      scrollTop?: number;
      routeContext?: Record<string, unknown>;
      paneAttrs?: Record<string, string | null>;
    },
  ): SurfaceEntry | null;
  suspendActive(reason?: string): void;
  markDirty(
    keyOrPredicate: string | ((entry: SurfaceEntry) => boolean),
    flags: { revalidateFile?: boolean; rerenderRequired?: boolean },
  ): void;
  evict(keyOrPredicate?: string | ((entry: SurfaceEntry) => boolean)): void;
  clearPins(): void;
  active(): SurfaceEntry | null;
  stats(): SurfaceStoreStats;
}
```

### 4. Two-Tier Bounded Retention, Shared In-Flow CSS Primitive, and Connected-Check Safety

#### 4.1 Shared In-Flow Suspended-Panel CSS Primitive (No `position` Flip)

Flipping an in-flow flex item to `position: absolute; height: 0` changes its formatting
context and `ConstraintSpace`, forcing Blink to discard cached `NGLayoutResult`
fragments and perform a full re-layout on resume — defeating Tier 1. Instead, Tier 1
suspended surfaces, suspended PR/Stack sub-tab panels, and `H99a` hidden view-tab panels
all share **one** in-flow CSS primitive:

- **Active surface host (`.preview-surface-host[data-surface-state="active"]`):**
  `display: flex; flex-direction: column; flex: 1 1 0%; min-height: 0; min-width: 0;`
  (constrains pane-bounded flex children such as `.table-view-host`, `.preview-empty`,
  and Treemap to the `#preview-pane` height while keeping `position: sticky` headers and
  TOC pinned to `#preview-pane`).
- **Suspended Tier 1 host / panel (`[data-surface-state="suspended"]`,
  `[data-subtab-state="suspended"]`):**
  `content-visibility: hidden; flex: 0 0 0; min-height: 0; overflow: hidden; margin-block: 0; padding-block: 0; border-block-width: 0; pointer-events: none;`
  plus `inert = true` and `aria-hidden = "true"`. Omitting inherited
  `visibility: hidden` avoids an O(N) descendant style recalc on every switch, and
  keeping inline padding untouched preserves `NGLayoutResult` inline width.
  Because CSS Containment L2’s `content-visibility: hidden` applies
  `contain: size layout style paint`, the suspended host collapses cleanly to `0 px`
  block height **in-flow** with zero `position` flip and identical inline container
  width, contributing `0 px` to `#preview-pane.scrollHeight`. Hidden view-tab panels
  (`.view-tab-panel-hidden` on `[data-tab-content]`) use `display: none` so no selector
  naming `[data-tab-content]` introduces a fixed-position containing block under
  `tests/test_preview_frame_contract.py`. Under `@media print`, suspended and staged
  hosts add `display: none !important`.
- **Entry-gate micro-benchmark before locking Tier 1 / `H99a` / `H100` CSS:** Before
  merging Layer 2, measure Tier 1 (`content-visibility: hidden` in-flow) vs Tier 2
  (detached) and `H99a` vs `display: none` in both Chrome and macOS 26 `WKWebView`
  (checking layout cache hits, `position: sticky`, `Cmd+F` find-in-page, and WebContent
  RSS via `memory_guard.py` / `wkprobe.mjs`). If WebKit regresses RSS or layout under
  `content-visibility: hidden`, demote suspended surfaces directly to Tier 2 on WebKit
  behind one clean capability check.

#### 4.2 Zero-Collision ID Isolation (Vendored KPress TOC, Mermaid SVG `<defs>`, and ARIA)

Rewriting `[id]` attributes on suspend/resume invalidates style/layout across the
subtree and risks desyncing ARIA refs.
At the same time, vendored KPress (`kpress/format/static/js/toc.js`) resolves headings
via `document.getElementById(id)` with native `<a href="#slug">` links, and vendored
Mermaid 12.3.0 emits unprefixed `<marker id="arrowhead">` / `url(#arrowhead)` inside SVG
`<defs>`.

Solve both cleanly **by construction**:
1. **Default Tier 2 (detached) for surfaces holding document-global heading IDs or
   vendored Mermaid SVG `<defs>`:** On `suspend()`, any surface containing KPress
   rendered Markdown headings (`#slug`) or Mermaid SVGs (`markdown`, `mermaid`, and PR/
   Stack/Issue surfaces holding rendered Markdown/Mermaid) demotes directly to Tier 2
   (`host.remove()`). Detached re-attach preserves the entire parsed DOM tree (measured
   at ~6–37 ms in earlier research vs ~250 ms full rebuild) while guaranteeing **zero**
   `document.getElementById` collisions, **zero** Mermaid `url(#arrowhead)` collisions,
   **zero** vendored-KPress monkey-patching, and **zero** offscreen
   `IntersectionObserver` firing.
   Non-colliding surfaces (Source, Folder views, Commits/Diffs, Pulls/Issues lists,
   Tables, Structured Trees, Event Log) stay eligible for Tier 1
   (`content-visibility: hidden`).
2. **Scoped shell lookups and mount-unique plugin IDs:** Scope all shell/plugin fragment
   lookups (`#L10`, diff anchors) to `activePreviewRoot(pane)`, and give any newly
   generated diff/guide ARIA IDs a monotonic per-mount prefix.

#### 4.3 Tier 2 Detachment Safety (Fixing `!isConnected` Pruners and Global Listeners)

Demoting a surface to Tier 2 (`host.remove()`) is safe **only** after closing two
existing codebase traps in Layer 2:

1. **Retention-aware pruners in `plugin-sdk-views.js`:**
   - `MetabrowserSourceLineAnchors.prune()` currently disconnects `view.observer` and
     deletes `view` whenever `!view.pre.isConnected`. Mark retained detached hosts with
     `data-surface-retained="true"` (or a WeakSet queried by `isRetainedDetached(el)`)
     so `prune()` skips retained detached views and deletes only genuinely disposed
     ones; also wire explicit disposal in `SurfaceEntry.disposers`.
   - `pruneDisconnectedRepoStandings()` follows the same retention-aware guard so
     retained root folders never lose their `.view-header-standing` badge on Tier 2
     demotion.
2. **Reversible `suspend()`/`resume()` (or active-surface guards) on all retained
   kinds:**
   - `diff-view.js` (Layer 3): `suspend()` disconnects `IntersectionObserver`,
     `ResizeObserver`, `#preview-pane` `scroll` listener (`notifyCurrentFile`), and
     cancels pending hydration rAF ticks while preserving hydrated `.diff-file` DOM;
     `resume()` reconnects observers, re-reads `prefs.get("diff.layout")`, re-runs
     `fitLayout(view, currentWidth)`, and resumes hydration.
   - `table-view.js` (Layer 2): `suspend()` pauses `popstate`,
     `beforeprint`/`afterprint`, `visibilitychange`, `scroller` `scroll`, and
     `ResizeObserver`; `resume()` restores them.
   - `treemap.js` (Layer 2): `suspend()` pauses `window` `resize` + `ResizeObserver` and
     calls `zeroCanvas()` on all 4 HiDPI `<canvas>` layers; `resume()` re-measures and
     repaints from the retained layout tree.
   - `markdown/print-indicator.js` (Layer 2): `suspend()` decrements
     `holdLightPrintTheme` refcount and `resume()` restores it, so a suspended Markdown
     doc never forces light print theme onto an unrelated dark-mode view.
   - `markdown/inert-toc.js`, vendored `kpressInitToc`, and `markdown/diagrams.js`
     (Layer 2): `suspend()` detaches TOC scroll listeners and `IntersectionObserver`s
     and unsubscribes `diagrams.js`’s `subscribeTheme` redraw callback (so suspended
     Markdown docs never fire TOC scroll-spy on unrelated pages or redraw Mermaid SVGs
     offscreen on theme switches); `resume()` re-attaches TOC tracking and reconciles
     Mermaid theme only when `themeEpoch` moved.
   - `markdown/link-enhancer.js` and `folder/{pulse,activity,contributors}-view.js`
     (Layer 2): guard `window` listeners (`metabrowser:navigation-fragment`,
     `metabrowser:pin-changed`, `data-theme`) so suspended hosts ignore global events
     and reconcile lazily on `resume()`.

#### 4.4 Budgets, `goHome()`, and bfcache Lifecycle

- **Per-main-tab active pins (`tabPinned: Map<MainTabId, string>`):** Each of the 4 main
  tabs pins its latest surface key so cross-tab switches never evict another tab’s
  active surface unless the composite weight cap forces demotion to Tier 2.
- **Composite caps (constants defined beside `surface-store.js` with Chrome +
  `WKWebView` measurements):** Separate Tier 1 (connected) and Tier 2 (total retained)
  ceilings on `(surfaceCount, domNodes, rawPayloadBytes, backingBytes)`, plus a
  single-surface cap above which a surface is marked non-retainable on leave.
- **`goHome()` (`main-tabs.js`):** Calls `surfaceStore.clearPins()` and evicts/resets
  the root and list surfaces so switching to Pulls or Issues after Home never resurrects
  pre-Home detail state.
- **bfcache (`pagehide` / `pageshow`):**
  - `pagehide` with `!event.persisted`: dispose all non-active surfaces cleanly.
  - `pagehide` with `event.persisted === true`: call `suspend()` on the active surface
    so timers/observers pause while in bfcache; `pageshow` with
    `event.persisted === true` calls `resume()` on the active surface.

### 5. PR (6-Tab) and Stack (3-Tab) Sibling Sub-Tab Retention (Layer 4)

Inside `pull-page.js` and `stack-page.js` (built on Layer 3’s proven
`diffHandle.suspend()`/`resume()`):

- **Explicit per-sub-tab slot model:**
  `Map<SubTabId, { host: HTMLElement, dirty: boolean, renderedKey: string | null, scrollTop: number, handle?: SubTabHandle }>`
  - `pull-page.js`: 6 independent slots (`guided`, `conversation`, `commits`, `docs`,
    `files`, `checks`), with separate `docsDiffHandle` and `filesDiffHandle` (removing
    singleton `diffHandle` collisions and preserving `texts` / `drawnConversation`
    across switches).
  - `stack-page.js`: 3 independent slots (`guided`, `docs`, `changes`).
- **Scoped `keepPlace` binary search:** Pass an `activeRoot()` getter to `keepPlace` in
  both `pull-page.js` and `stack-page.js` so `PLACE_BLOCKS` queries ONLY the active
  sub-tab slot’s host (never scanning suspended sibling sub-tabs whose `top = 0` boxes
  would break binary-search monotonicity).
- **Scoped sidebar and health-provider ownership:**
  - Wire `pull-files-tree.js` (`onCurrentFile`, `showFile`) exclusively to the currently
    active diff slot (`docs` or `files`) and pause on PR `suspend()`.
  - Move `mb.objects.registerHealthProvider("github-pull", ...)` in `pull-page.js` and
    `mb.objects.registerHealthProvider("github-stack", ...)` in `stack-page.js` into
    `resume()` / `suspend()` (releasing the provider on `suspend()`, re-registering on
    `resume()`), so retaining one pull request or stack while viewing another never
    clobbers or unregisters the active page’s health provider.
- **Decoupled reversible `suspend()`/`resume()` vs terminal `dispose()`:**
  - `suspend()` pauses polling timers, timeline backoff timers, idle comparison
    prefetch, `keepPlace`, `sticky`, `tabKeys`, `headerNumbers`, `watchStacks`,
    `visibilitychange`, `online`/`offline`, `metabrowser:connectivity`, `hashchange`,
    and the active sub-tab handle — **without** calling `listening.abort()` or
    `controller.dispose()`.
  - `dispose()` remains the terminal teardown calling `listening.abort()`,
    `controller.dispose()`, and disposing every mounted sub-tab slot once.
- **Background poll reconciliation & sub-tab memory bound:**
  - When `controller.poll()` delivers updated record/checks/commits/timeline data, mark
    non-active sub-tab slots `dirty = true` (comparing against `renderedKey`); reconcile
    lazily when the user activates that sub-tab (zero background DOM churn, zero stale
    sub-tab content).
  - Under composite weight pressure, evict inactive heavy diff sub-tab handles (`files`
    or `docs`) inside suspended PR surfaces first before evicting the PR’s lightweight
    shell/header and Conversation slot.

### 6. Staging (`H100`), View Tabs (`H99a`), and Strictly Allowlisted Idle Pre-Mount (`H105`)

- **`H100` (In-place staging without scrolled `scrollHeight` jump):** Stage a new
  preview inside its `.preview-surface-host` with `data-surface-state="staged"` using an
  out-of-flow zero-height staging box
  (`position: absolute; inset-block-start: 0; inset-inline: 0; height: 0; overflow: hidden; pointer-events: none;`)
  paired with `.preview-file-stage` during mount so staging never jumps
  `#preview-pane.scrollHeight` or the scrollbar thumb while `scrollTop > 0`, and commits
  in place into the new `.preview-surface-host`.
- **`H99a` (Suspended view-tab panels):** Keep mounted sibling view-tab panels inside
  the active `.preview-surface-host` hidden via `.view-tab-panel-hidden`
  (`display: none`, `inert`, `aria-hidden="true"`, paired with
  `handle.suspend()`/`resume()` on tab switches and `isHiddenInTree` in shared
  observers) rather than tearing them down on every tab switch.
  This avoids adding `content-visibility` to `[data-tab-content]` (which
  `tests/test_preview_frame_contract.py` prohibits for KPress fixed-drawer pinning)
  while preserving mounted view DOM and state across tab switches.
- **`H105` (Isolated optional Layer 5, strict zero-fetch allowlist):** Move `H105` out
  of Layer 2 into its own optional, independently measured Layer 5. Restrict
  pre-mounting to an **explicit allowlist of zero-fetch, non-canvas, non-iframe,
  size-capped views** (starting strictly with cached `markdown` `source`/`rendered`
  below `H105_MAX_BYTES`), explicitly prohibiting `treemap` (4 canvases + 0x0 hidden
  layout + `watchTree`), `pulse`, `activity`, `contributors` (dynamic `import` +
  Git/GitHub fetches), `html:preview`, `pdf:preview`, `table`, `sqlite`, and `charts`.

### 7. Complete Cache & Staleness Coherence Matrix (Phase 1 + Existing Caches)

Every invalidation signal across the shell, plugins, and Phase 1 caches maps cleanly
onto `revalidateFile`, `rerenderRequired`, `evict()`, or `resume(ctx)` reconciliation:

| Cache / State Source | Invalidation Trigger | Phase 2 Store Action & Resume Semantics |
| --- | --- | --- |
| `fileCache` + `fileETags` + `fileNeedsRevalidate` (`app.js`) | `fs.change` on path, `fileNeedsRevalidate.add(path)` | `markDirty(key, { revalidateFile: true })`. On resume, keep retained host visible as handoff while `selectFile` sends `If-None-Match`: on `304` **and** `!rerenderRequired`, clear `revalidateFile` and resume in place (0 rebuild); on `200`, stage fresh host and dispose old entry. Active files (`activeFiles`) are never retained. |
| Markdown embedded images & `rendered.js` `renderCaches` (`raw_versions`, `metabrowser:file-cache-cleared`, `metabrowser:inventory-change` `snapshot`, manual Refresh) | Embedded image/asset `fs.change` matching `validator.dependentPaths`, SSE snapshot reconnect, `clearBrowserFileCache`, or `refresh-plan.js` manual Refresh | `markDirty((e) => e.validator.dependentPaths?.has(p), { revalidateFile: true, rerenderRequired: true })` (and all Markdown surfaces on full clear/snapshot/Refresh). Even when `/api/file` returns `304 Not Modified`, `rerenderRequired === true` **forbids** skipping the render pass: re-runs `mountRenderedMarkdown` → `/api/kpress/render` (hits server `_KPRESS_RENDER_CACHE` `304` if `raw_versions` unchanged, or `200` with fresh HTML if an embedded image changed). |
| Folder live subscriptions & `fileStore` (`app.js`, `view-composition.js`) | `fs.change` inside folder, `fs.snapshot`, `rereadFiles`, `metabrowser:file-ages-landed` | `markDirty(folderKey, { revalidateFile: true, rerenderRequired: true })`. On resume, show retained host as non-blank handoff and run `composition.refresh()` / reread in place. |
| Theme, Fontset, and Prose-Font switches (`fontset-switch.js`, `data-theme`, `app.js`) | User switches light/dark theme or fontset while surfaces are suspended | Increment global `themeEpoch` / `fontEpoch` (do NOT walk suspended/detached hosts offscreen). On `resume()`, if `entry.validator.themeEpoch !== themeEpoch` or `fontEpoch` changed, re-run `kpressInitMath(host, { force: true })` / Mermaid theme sync / treemap repaint lazily on the now-visible host. |
| Diff layout preference & viewport resize (`diff-settings.js`, `diff-view.js`, `nav-collapse.js`) | `prefs.get("diff.layout")` toggled (`Split` ↔ `Unified`), window resized, or `\` nav collapsed while suspended | `diffHandle.resume()` re-reads `prefs.get("diff.layout")` and re-runs `fitLayout(view, currentWidth)` before restoring scroll. |
| Commits (`COMMIT_DETAIL_ANSWERS`, `COMMIT_MARKDOWN_ANSWERS`, `ComparisonCache`, `git-panel.js`) | `historyGeneration` change, ref alias (`/commit/HEAD`, `/commit/main`), `/commit/<rev>/<file>`, or manual Refresh on non-pinned folder | `resume(ctx)` updates `stage.dataset.revision`, re-mounts `View on GitHub` counterpart if needed, jumps to `ctx.file` if specified, and runs `revalidateMountedSummary()` when `historyGeneration` changed. Manual Refresh on a local folder evicts retained `git:<sha>` surfaces so `.gitattributes`/textconv edits take effect immediately. |
| `_NODES_PARSE_CACHE` (`structured?projection=nodes`, `/parsed`) | File `fs.change`, SSE snapshot, manual Refresh | Covered by `file:<scope>:<path>` `revalidateFile` + `If-None-Match` on structured routes. |
| GitHub PRs, Stacks, Issues, `PullsNav`, `IssuesNav`, `mb.objects` | `head_moved`, catalog `recordRevision` advance, TTL expiry, URL query params (`?state=`, `?q=`, `?sort=`, `?density=`), or `savedGitHubData` reset | On `resume(ctx)`: reconcile list URL query params (resetting `scrollTop = 0` when filters changed); trigger quiet background `controller.poll()` if `recordRevision` moved or TTL expired; mark non-active sub-tabs `dirty`; dispose stale diff sub-tabs on accepted `head_moved`. `savedGitHubData` reset evicts all `pull:*`, `stack:*`, `issue:*`, `pulls:list`, `issues:list`, and folder `pulse`/`activity`/`contributors` surfaces immediately. |
| File route options (`?view=`, `?plain=1`, `#L10`, `#heading`) | Resuming `file:<scope>:<path>` with explicit view override or fragment | `resume(ctx)` switches to `preferredViewId` if it differs from `entry.activeViewId` and suppresses `restoreScroll` whenever a `#fragment` is present so `deliverNavigationFragment()` owns scroll position. |
| Trust mode (`active_content`) & Source Pin (`METABROWSER_SOURCE_PIN` / `METABROWSER_TREE_SOURCE`) | Source pin switch or trust state transition | Every key and validator encodes `sourceScope` and `trustMode`. Mismatched surfaces are evicted immediately (fail closed). |

## Formal Implementation Stack (4+1 Reviewable Layers)

Splitting along the frozen `MetabrowserSurfaceStore` seam isolates each failure domain
and proves `diffHandle.suspend()`/`resume()` before touching the 11.8k-LOC PR page:

- **Layer 1 (#1311, this PR):** Hardened Phase 2 Technical Design RFC (`mb-nc8f`).
- **Layer 2 — Core `MetabrowserSurfaceStore`, Unified Preview Lifecycle, `#preview-pane`
  Consumer Scoping, and File/Folder Retention (`mb-3b9a` core + `mb-y2gx`):**
  `surface-store.js`, `server.py` bundle wiring, frame-0 `.preview-surface-host` wrapper
  and bootstrap adoption, `view-composition.js` (per-entry disposers, host-keyed
  `installedViews`, measured `H99a`/`H100`), `app.js` + `source-append.js`,
  `main-tabs.js`, `shell-keymap.js`, `nav-collapse.js`, `page-labels.js`
  (`surfaceActivated`), `refresh-plan.js`, `plugin-sdk-views.js` (`isHiddenInTree` +
  retention-aware pruners), core + 7 plugin CSS files, `table-view.js` / `treemap.js` /
  `markdown/*` / `folder/*` reversible `suspend()`/`resume()`, `types.d.ts`, lockstep
  DOM session updates + new `surface-store-session.js`, plus Chrome & `WKWebView`
  `transitions.mjs` + `memory_guard.py` measurements.
- **Layer 3 — `diff-view.js` Reversible `suspend()`/`resume()` and Commits Retention
  (`mb-3b9a` Git + `mb-y2gx` commit LRU):** `diff-view.js` (`suspend()`/`resume()`,
  `diff.layout` + `fitLayout` sync), `git-panel.js` (`git:<fullSha>`,
  `landOnNewestCommit` resume, `stage.dataset.revision`, `/commit/<rev>/<file>`, ref
  revalidation, local-folder Refresh eviction), and focused Git/Diff DOM tests.
- **Layer 4 — GitHub Surface Retention and PR (6-Tab) / Stack (3-Tab) Sibling Sub-Tab
  Hosts (`mb-3b9a` GitHub):** `pull-route.js`, `issue-route.js`, `pull-page.js` (6
  sibling slots, separate `docsDiffHandle`/`filesDiffHandle`, active-root `keepPlace`,
  reversible `suspend()`/`resume()`, scoped health provider), `stack-page.js` (3 sibling
  slots), `pulls-page.js`, `issue-page.js`, `issues-page.js`, `github/styles.css`, and
  GitHub DOM + Chrome tests + `transitions.mjs --journeys pulls` & memory-guard
  measurements.
- **Layer 5 (optional, independently measured) — Strictly Allowlisted `H105` Idle
  Sibling Pre-Mount:** Zero-fetch, non-canvas, non-iframe, size-capped allowlist only,
  gated on paired `transitions.mjs` evidence.

## References

- [Instant navigation and smooth large-page scrolling](plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)
- [Instant transitions and stable layout](../active/plan-2026-11-11-ui-apparent-performance.md)
- [Browser shell architecture](../../architecture/arch-browser-shell.md)
- [Live delivery architecture](../../architecture/arch-live-delivery.md)
- [Storage, caching, schemas, and data flow](../../architecture/arch-storage-and-data-flow.md)
- [Rendering large content](../../../arch-large-content-rendering.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
