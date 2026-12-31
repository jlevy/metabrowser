# Feature: Instant Navigation and Smooth Large-Page Scrolling

**Date:** 2026-12-29

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Complete — Phase 1 shipped in #1302 (`079fcfdf1`); Phase 2 shipped in Stack
#1314 (`b976ef698`) and Stack #1321 (`5dd939056`); caching consolidation shipped in
#1331 (`7a7a5abc6`); Phase 3 shipped in Stack #1337 (`abcaf283b`); Phase 4 shipped in
Stack #1346 (`73be26693`); Phase 5 macOS `WKWebView` polish (`mb-6qnx`),
`click-audit.mjs` fixes, macOS memory profiling (`mb-h95i`), and upstream
[`vidtk` transition-performance proposals](../../research/research-2026-12-30-vidtk-transition-performance-proposals.md)
ship in the Phase 5 stack.

## Overview

Make every post-load navigation and large-page scroll in Metabrowser feel instant and
effortless while preserving exact functionality and CLI parity.
Modest eager background warm-up right after initial window open is explicitly acceptable
so that subsequent tab switches, file opens, commit inspections, pull-request switches,
and scrolls show final content immediately with no breathing boxes, skeleton flashes,
duplicate uploads, or frame drops.

This plan consolidates the newly audited front-end, back-end, and scrolling defects with
the unbuilt structural work from
[instant transitions and stable layout](plan-2026-11-11-ui-apparent-performance.md),
[performance campaigns](plan-2026-11-14-performance-campaigns.md),
[post-load navigation and fetch performance](plan-2026-11-26-post-load-performance.md),
and [prefetch what each view shows first](plan-2026-11-30-prefetch-visible-first.md)
into five high-level phases.
Each phase runs as its own measured performance loop.

## Goals

- **Eliminate wasteful duplicate work immediately.** Stop re-uploading unchanged
  Markdown source on revisits and hover-clicks, stop firing redundant `/api/git/repo`
  and serial Commits waterfalls, add missing server caches and HTTP validators on
  immutable and stable routes, and fix the verified synchronous scroll-jank bugs.
- **Instant transitions after warm-up.** Switching main tabs (`Files`, `Commits`,
  `Pulls`), switching PR or file view sub-tabs, navigating between PRs or commits, and
  using Back/Forward render final content on the next available frame with zero
  breathing-box or spinner flashes once warmed.
- **Smooth scrolling on large pages.** Scrolling multi-file Commit and PR diffs, large
  Markdown documents, large Source files, Structured Trees, Tables, and navigation lists
  stays smooth in both Chrome and macOS `WKWebView`, without blank unhydrated diff cards
  or Long Animation Frames.
- **Measured iteration per phase.** Every phase establishes a repeatable
  before-and-after measurement on the relevant local harness (`transitions.mjs`,
  `pr-view.mjs`, `capture-browser.js`, `wkprobe.mjs`, and a dedicated continuous scroll
  harness) while keeping `make verify` and the startup script budget green.

## Non-Goals

- Changing visible layout, information architecture, or feature semantics.
- Weakening content-trust boundaries, staleness revalidation, or `delivery.py`’s
  remote-tunnel gzip safety (`metab --remote` and SSH port forwards).
- Re-running cold `project-10` inventory-walk campaigns, which are tracked separately in
  [the load-time performance plan](plan-2026-08-21-load-time-performance.md).

## Background

A codebase audit and live baseline run on `main` using
[`transitions.mjs`](../../../../explorations/performance-loop/transitions.mjs) and a
diagnostic CDP wheel-scroll probe identified why post-load browsing still feels slow
despite extensive cold-startup optimization:

- **Duplicate Markdown uploads and uncached renders.**
  [`wiki-parser.js`](../../../../src/metabrowser/builtin_plugins/markdown/wiki-parser.js)
  injects Obsidian heading anchors into ordinary Markdown documents, setting
  `wiki.changed` and causing
  [`rendered.js`](../../../../src/metabrowser/builtin_plugins/markdown/rendered.js) to
  `POST` the entire document source to `/api/kpress/render` on every visit, revisit,
  Back/Forward jump, and hover-click.
  `/api/kpress/render` in [`server.py`](../../../../src/metabrowser/server.py) answers
  `Cache-Control: no-cache` with no ETag or parent-side completed-render cache, and tree
  hover prefetch in [`app.js`](../../../../src/metabrowser/static/app.js) fetches only
  `/api/file`.
- **Commits tab serial waterfall and zero client warm-up.**
  [`git-panel.js`](../../../../src/metabrowser/static/git-panel.js) loads late in the
  sequential `shell-tools` bundle, performs no idle warm-up, runs a serial `repo` →
  `refs` → `log` → `summary` → `diff` assets → `diff` sub-modules waterfall on first
  click, and blocks every revisit on `GET /api/git/repo`. A CSS shorthand override on
  `.git-history-skeleton` in
  [`styles.css`](../../../../src/metabrowser/static/styles.css) wipes out
  `.mb-delayed-loading`’s reveal animation, leaving a blank void instead of the
  skeleton. Local-folder comparisons in
  [`sidekick.py`](../../../../src/metabrowser/builtin_plugins/diff/sidekick.py) and
  commit detail routes in [`git/routes.py`](../../../../src/metabrowser/git/routes.py)
  have no server-side cache or HTTP validators.
- **No preview DOM retention.** Main-tab switches in
  [`main-tabs.js`](../../../../src/metabrowser/static/main-tabs.js), file switches in
  [`app.js`](../../../../src/metabrowser/static/app.js), and PR page and sub-tab
  switches in
  [`pull-page.js`](../../../../src/metabrowser/builtin_plugins/github/pull-page.js) tear
  down and rebuild the preview DOM on every navigation (`H112` / `mb-wki1` remains
  unbuilt). Retained file view tabs (`view-composition.js`) prove the contrast: switching
  already-mounted DOM settles in a few milliseconds with zero network requests, while
  unmounted non-default tabs flash blank frames on first click.
- **PR prefetch gaps and polling loops.** The GitHub plugin still runs five timer-based
  polling loops with no `/api/events` push, serializes GitHub prefetch items one at a
  time in
  [`pull_prefetch.py`](../../../../src/metabrowser/builtin_plugins/github/pull_prefetch.py)
  with hourly caps counted by items started rather than GitHub points charged, and does
  not pre-warm Conversation comments, Docs narrowed comparisons, or non-guided hover
  descriptions. `pull-rendered-diff` serves immutable commit-pair diffs with
  `Cache-Control: no-store`.
- **Direct scroll-jank bugs and narrow serial diff hydration.** Six scroll paths perform
  unthrottled or linear DOM/layout work during scrolling:
  [`structured-tree.js`](../../../../src/metabrowser/static/structured-tree.js) rewrites
  `innerHTML` synchronously on every scroll event;
  [`git-panel.js`](../../../../src/metabrowser/static/git-panel.js) runs `onTreeScroll`
  synchronously and rebuilds rows via `replaceChildren`;
  [`app.js`](../../../../src/metabrowser/static/app.js) runs `initNavScrollShadow` DOM
  queries on every scroll tick;
  [`inert-toc.js`](../../../../src/metabrowser/builtin_plugins/markdown/inert-toc.js)
  uses a non-passive scroll listener;
  [`pull-page.js`](../../../../src/metabrowser/builtin_plugins/github/pull-page.js)
  scans every card linearly with `getBoundingClientRect()` in `keepPlace`; and
  [`diff-summary.js`](../../../../src/metabrowser/builtin_plugins/diff/diff-summary.js)
  walks ancestors with `getComputedStyle()` per frame.
  In [`diff-view.js`](../../../../src/metabrowser/builtin_plugins/diff/diff-view.js),
  `HYDRATION_AHEAD_PX` and one-file-per-two-frame hydration leave visible blank cards
  during normal wheel scrolling, Split-layout intraline enhancement rebuilds each file
  DOM twice, `.diff-file`’s `overflow: hidden` traps sticky `.diff-file-bar`, and
  synchronous main-thread Highlight.js stalls large Source and Diff views.
- **Native `WKWebView` gaps.**
  [`FolderPage.swift`](../../../../apps/macos/Sources/Metabrowser/FolderPage.swift)
  reveals on `didCommit` rather than readiness, there is no `WKWebView` prewarm or
  sticky port per root, and `WKPreferences.inactiveSchedulingPolicy` is unset for live
  background pages.

## Design

### Approach

Execute five ordered performance loops, starting with unambiguous engineering fixes and
duplicate-transfer elimination before larger architectural retention and native-shell
changes:

1. **Fix wasteful work and bugs first (Phase 1).** Remove redundant uploads, serial
   waterfalls, missing caches/validators, and synchronous scroll handlers immediately.
   Add a reusable continuous scroll-jank harness alongside `transitions.mjs`.
2. **Retain rendered surfaces instead of rebuilding (Phase 2).** Introduce a bounded
   surface store (`H112`) for main tabs, PR/Stack sub-tabs, and recent Files, Commits,
   and PR pages, with `suspend()`/`resume()` hooks and strict staleness revalidation.
3. **Pre-warm visible destinations and push updates (Phase 3).** Finish the
   visible-first PR prefetch tiers, points-based caps, and `/api/events` push
   notifications so no breathing boxes appear on settled surfaces.
4. **Optimize large-page DOM, hydration, and scrolling (Phase 4).** Widen and batch diff
   hydration, eliminate double DOM builds and trapped sticky rules, apply measured CSS
   containment, and move heavy syntax highlighting off the main thread.
5. **Close the `WKWebView` gap in the macOS app (Phase 5).** Align native reveal,
   prewarming, background scheduling, sticky ports, and WebKit image handling.

Eager client warm-up runs immediately after first paint and `shell-tools` readiness via
the existing idle scheduler so it never inflates blocking `<head>` startup budgets
(`devtools/check_startup_scripts.py`).

### Components

- **Browser shell:** `src/metabrowser/static/` (`app.js`, `main-tabs.js`,
  `navigation.js`, `view-composition.js`, `plugin-sdk.js`, `git-panel.js`,
  `structured-tree.js`, `styles.css`).
- **Built-in plugins:** `src/metabrowser/builtin_plugins/` (`markdown/`, `diff/`,
  `github/`, `structured/`, `table/`, `pdf/`).
- **Server and Git backend:** `src/metabrowser/server.py`, `src/metabrowser/git/`,
  `src/metabrowser/diff/`, `src/metabrowser/builtin_plugins/diff/sidekick.py`.
- **Native macOS shell:** `apps/macos/Sources/`.
- **Performance harnesses:** `explorations/performance-loop/` (`transitions.mjs`,
  `pr-view.mjs`, `capture-browser.js`, `wkprobe.mjs`, plus a new continuous scroll
  probe).

### API Changes

All affected routes (`/api/kpress/render`, `/api/git/*`, `/api/plugin/diff/comparison`,
`/api/plugin/github/*`, `/api/events`) are internal contracts shipped in one artifact.
Where Phase 3 changes `POST /api/plugin/github/pulls-prefetch` to tiered payloads or
adds GitHub refresh events to `/api/events`, the server, browser client, parity
registry, and golden transcripts update in the same commit.

## Implementation Plan

Each phase is one performance loop: establish the phase baseline on the named harness,
land the phase’s changes in a clean PR or small stack, verify with `make verify`, and
record the paired before-and-after measurements before advancing.

### Phase 1: Immediate Triage — Duplicate Transfers, Commits Waterfall, and Direct Scroll Bugs *(Shipped in #1302)*

- [x] **Eliminate duplicate Markdown POST uploads and uncached renders** (`mb-zx0z` /
  `H113`): bounded client render-payload cache keyed by path, envelope ETag, trust mode,
  and source pin; ETag/`304` and parent-side `_KPRESS_RENDER_CACHE` on
  `/api/kpress/render`; post-render heading anchors avoiding full-source `POST` uploads;
  Markdown hover render warm-up and SSE/refresh cache invalidation.
- [x] **Eliminate the Commits tab waterfall and add eager warm-up** (`mb-qgvd`): reused
  `init()`’s `/api/git/repo` response; parallelized `refs`, `log`, and `summary`;
  preloaded `diff` sub-modules alongside comparison; non-blocking Commits revisits;
  server + post-paint browser idle warm-up; bounded `COMMIT_DETAIL_ANSWERS`,
  `COMMIT_MARKDOWN_ANSWERS`, and local-folder `ComparisonCache` with config/attributes
  validation; fixed `.git-history-skeleton.mb-delayed-loading` and `.tally-pending`.
- [x] **Fix backend validator, parse-cache, and local-compression bugs** (`mb-3zvk`):
  pre-`.gz` `If-None-Match` in `_api_file_impl`; bounded root-isolated
  `_NodesParseCache` and ETag/`304` on `structured?projection=nodes` and `/parsed`;
  Git-pin content route `304` short-circuits; loopback non-gzip `sidekick.py` delivery
  without blocking `gzip.compress`.
- [x] **Fix the six verified scroll-jank bugs** (`mb-v01t`): rAF-throttled
  `structured-tree.js` and `git-panel.js` with row recycling and cached swimlanes;
  dirty-state guard in `initNavScrollShadow`; passive O(1) `inert-toc.js`; binary-search
  `keepPlace` in `pull-page.js`; cached scroll-container lookup in `diff-summary.js`.
- [x] **Add a continuous scroll-jank harness** (`mb-dilo`): added
  `explorations/performance-loop/scroll-probe.mjs` and recorded Phase 1 before-and-after
  measurements.

### Phase 2: Unified Surface Retention (`H112` / `mb-wki1`) *(Shipped in Stack #1314 and Stack #1321)*

Detailed architecture, selector audit, cache-coherence matrix, and adversarial review
checklist live in
[Phase 2 surface retention architecture](plan-2026-12-29-phase2-surface-retention-architecture.md)
(`mb-nc8f`), and the unifying engineering and testing guide lives in
[Performance Engineering and Testing Architecture](../../../arch-performance.md).

- [x] **Core `MetabrowserSurfaceStore` and File/Folder retention** (Stack #1314: #1311 +
  #1313, `b976ef698`): two-tier connected-hidden (`content-visibility: hidden`) and
  detached retention, frame-0 `.preview-surface-host` invariant, `navigation.js` claim
  ownership, composite `DEFAULT_BUDGETS`, SSE `markFilesDirty` split
  `revalidateFile`/`rerenderRequired` staleness, and view-tab `.view-tab-panel-hidden`
  retention (`files.cold.markdown_large` 3,983 → 795 ms, `files.revisit.source_large`
  228 → 93 ms, `files.history_back` 512 → 22 ms, Chrome `domNodes` -57%).
- [x] **Diff `suspend()`/`resume()`, Commits retention, and post-paint Commits warm-up**
  (Stack #1321, #1318, `mb-3b9a`): reversible `suspend()`/`resume()` across
  `diff-view.js`, `diff-summary.js`, `diff-markdown.js`, `diff-type-filter.js`, and
  `diff/index.js`; `git:<scope>:<fullSha>` retention; shared single-flight
  `comparisonInFlight` handoff; preemptible idle and visibility-gated top-5 + adjacent
  commit warm-up; hidden `#tab-git` sidebar pre-render; 60 ms hover (`settings.py`) +
  `pointerdown`.
- [x] **GitHub Pull Request, Stack, Issue, and list retention with sibling sub-tabs and
  bounded `trim()`** (Stack #1321, #1319, `mb-y2gx`): 6 sibling sub-tab slots on PR
  pages (independent `docs` and `files` diff handles), 3 sibling sub-tab slots on Stack
  pages, `pulls:list`/`issues:list` Tier 2 retention with `object-list.js`
  `suspend()`/`resume()` and URL query reconciliation, `issue-page.js` retention,
  clock-based `pollIfStale` (0 GETs on fresh revisit), and unconditional suspend weight
  refresh + throw-safe bounded `trim()` in `surface-store.js`.
- [x] **Standalone performance-only `vidtk` click-walk transition auditor** (Stack
  #1321, #1318/#1319): `explorations/performance-loop/click-audit.mjs`,
  `click-audit.vidtk.md`, and `click-audit-targets.yaml` (strictly separate from
  `explorations/gui-demo/`), classifying all 54 local and GitHub transitions as
  `INSTANT`, `SLOW`, `MISSED_PREFETCH`, `BUSY`, or `FAILED` with `--compare` regression
  detection.
- [x] **Unifying Performance Engineering and Testing Architecture doc** (Stack #1321,
  #1320): added `docs/arch-performance.md` cross-referenced from `AGENTS.md`,
  `docs/dev-workflow.md`, `docs/README.md`, `docs/metabrowser-architecture.md`,
  `arch-browser-shell.md`, `arch-server-and-content.md`, `arch-macos-app.md`, and
  `explorations/performance-loop/README.md`.

### Phase 3: Top-Down Tiered Prefetch, Caching, Push Updates, and Zero Breathing Boxes *(Shipped in Stack #1337: #1333–#1336, `abcaf283b`)*

- [x] **Unified Top-Down Tiered Warm-Up Coordinator (`warmup-scheduler.js` in
  `shell-tools`, 0 eager bytes):** Replaced decentralized module timers with one
  explicit, prioritized, preemptible repo-open and page-local warm-up ladder (T0–T5)
  plus parallel `<script async=false>` `asset-loader.js` bundle loading and parallelized
  `loadKpressAssets()`.
- [x] **`/api/counterpart` server and client caching + clean `nav.home`:** Cached
  `/api/counterpart` on both server and client and made `nav.home` resume a clean root
  Overview in place without re-fetching `/api/tree`.
- [x] **Tiered concurrent GitHub prefetch lane with points-based caps** (`mb-3zvb`,
  `mb-1n6b`): upgraded `pull_prefetch.py` to tiered queues, bounded concurrent GitHub
  reads, and hourly caps counted against GitHub points charged (`304` costs zero).
- [x] **Run the Phase 3 performance loop** and verified `devtools/check_startup_scripts`
  stayed within the eager startup budget (`startup_script_transfer_kb` in
  `explorations/performance-loop/performance-budgets.toml`).

### Phase 4: Large-Page Scrolling, Diff Hydration, and Off-Main-Thread Highlighting *(Shipped in Stack #1346: #1343–#1345, `73be26693`)*

- [x] **Diff hydration and DOM overhaul** (`#1343`, `mb-wdig`): widened hydration
  lookahead, batched held-file hydration within a per-frame time budget, eliminated
  Split-layout intraline double DOM rebuilds, and fixed `.diff-file` `overflow: clip`
  restoring sticky `.diff-file-bar`.
- [x] **Off-main-thread syntax highlighting and Source gutter stability** (`#1344`,
  `mb-7huq`): added lazy shared classic Web Worker (`static/syntax-worker.js`) for
  Highlight.js (routed between `SYNTAX_WORKER_MIN_BYTES` in `plugin-sdk-views.js` and
  `SYNTAX_HIGHLIGHT_MAX_BYTES` in `settings.py`) with zero eager startup bytes added and
  fixed Source gutter width reservation preventing WebKit full-file reflow
  (`source:static/app.js` initial DOM nodes cut from `20,091 -> 3,663`, scroll P50
  `16.7 ms`, P95 `16.8 ms`).
- [x] **Table row recycling and Files tree CSS containment** (`#1345`, `mb-wdig`):
  recycled `<tr>` nodes and cached `thead` height in `table-view.js` and added
  `.tree-node` CSS layout/style containment.
- [x] **Run the Phase 4 performance loop** on `scroll-probe.mjs` and verified zero eager
  startup bytes added (`python -m devtools.check_startup_scripts`).

### Phase 5: Native macOS `WKWebView` Polish *(Shipped in Phase 5 Stack #1350: #1348–#1349, `mb-6qnx`, `mb-h95i`)*

- [x] **Ready-time reveal, launch WebView prewarm, and background scheduling**
  (`mb-6qnx` / `mb-25nv`): added `PageReadyRequests` (`metabrowser:first-view-settled` /
  non-SPA `DOMContentLoaded` in `.defaultClient`), 2-stage `PageReveal` bounded by
  `PageReadyRequests.fallbackTimeout`, `WebContainerView.prepareWebViewForReveal()`
  (keeping `webView.isHidden = false` behind the opaque `StatusView` so WebKit keeps
  `visibilityState === "visible"` while painting), launch-time `WebViewPrewarmer`, and
  `WKPreferences.inactiveSchedulingPolicy = .throttle`.
- [x] **Sticky port per root** (`mb-6qnx` / `mb-w4kd`): added `StickyPortStore`
  persisting deterministic FNV-1a preferred loopback ports per `SessionRoot.key` inside
  disjoint per-lane sticky blocks (`StickyPortStore.stickyRange(for:)`, sized by
  `StickyPortStore.stickySlotCount` and spaced by `CLIServeLaunch.portSearchCount`) so
  relaunches preserve WebKit origin-keyed `localStorage` and HTTP disk caches without
  altering `CLIServeLaunch` pinned constants.
- [x] **Parallel `shell-tools` re-evaluation (`mb-mjc0`) and PDF WebKit image fix**:
  parallel ordered `shell-tools` landed in Phase 3 (`asset-loader.js`), and
  `src/metabrowser/builtin_plugins/pdf/card.js:previewImage` switched from redundant
  `loading="lazy"` (already `whenNear()` IntersectionObserver-gated) to
  `loading="eager"`.
- [x] **Phase 5 verification and upstream `vidtk` proposals** (`mb-h95i`): fixed
  `click-audit.mjs` `hasStackGuided` probe, verified `make macos-test` and release
  `make macos-app`, profiled local Chrome transitions (13–64 ms across retained views)
  and macOS 26.5.2 host memory (`memory_guard.py`: normal pressure `1`, `166 MiB` tree
  RSS / `124 MiB` physical footprint across 4 processes), and documented upstream
  `vidtk` transition-performance features in
  [Proposals for upstream `vidtk` transition-performance auditing](../../research/research-2026-12-30-vidtk-transition-performance-proposals.md).
  Paired quiet-desktop `wkprobe.mjs` and `--backend macos` click-audit runs remain a
  standalone measurement follow-up when run on an unlocked idle desktop.

## Testing Strategy

- **Functional and parity gates:** Every change passes `make verify`, including Python
  tests, browserless DOM-session state-machine tests under `tests/dom/`, golden
  transcripts, Biome, strict TypeScript `check-js`, startup-script budgets, and
  documentation discipline checks.
- **Retention and caching invariants:** Add focused browserless and HTTP tests for cache
  invalidation on file edits, ETag `304` hits, single disposal on eviction or
  replacement, suspended views doing no background work, and exact functional parity
  with uncached reads.
- **Per-phase performance loops:** Measure interleaved control-versus-candidate runs on
  the phase’s harness (`transitions.mjs`, `pr-view.mjs`, `capture-browser.js`,
  `wkprobe.mjs`, and the new continuous scroll harness) and record results in
  `explorations/performance-loop/`.

## Rollout Plan

Land each phase as its own PR or small formal stack on `main`, starting with Phase 1 so
duplicate uploads, Commits waterfalls, and scroll bugs disappear immediately while later
phases build on the cleaner baseline.
Update Linear and close corresponding beads as each phase merges.

## Resolved Questions and Remaining Follow-Ups

- **Surface LRU memory budgets in Chrome and `WKWebView`:** Resolved via composite
  `DEFAULT_BUDGETS` and unconditional `trim()` in `static/surface-store.js` (cutting
  active Chrome DOM nodes by 57%) paired with `PageDiscardPolicy` and
  `inactiveSchedulingPolicy = .throttle` in the macOS shell (`memory_guard.py` observed
  normal pressure `1` and `166 MiB` tree RSS / `124 MiB` physical footprint).
- **CSS containment on `.diff-file` cards and Files tree rows:** Adopted
  `overflow: clip` on `.diff-file` (restoring sticky `.diff-file-bar` without breaking
  WebKit scroll anchoring) and `contain: layout style` on `.tree-node` rows while
  skipping risky `content-visibility: auto` on variable-height diff cards.
- **Quiet-desktop `wkprobe.mjs` and `--backend macos` paired runs:** Deferred as a
  standalone measurement follow-up when run interactively on an unlocked idle desktop.

## References

- [Instant transitions and stable layout](plan-2026-11-11-ui-apparent-performance.md)
- [Performance campaigns](plan-2026-11-14-performance-campaigns.md)
- [Post-load navigation and fetch performance](plan-2026-11-26-post-load-performance.md)
- [Prefetch what each view shows first](plan-2026-11-30-prefetch-visible-first.md)
- [End-to-end load time, from the CLI to first paint](plan-2026-08-21-load-time-performance.md)
- [Architecture review of the performance design](../../research/research-2026-11-14-performance-architecture-review.md)
- [Apparent UI performance for the native app](../../research/research-2026-11-11-ui-apparent-performance.md)
- [Rendering large content](../../../arch-large-content-rendering.md)
- [Performance-loop runbook](../../../../explorations/performance-loop/README.md)
- [Proposals for upstream `vidtk` transition-performance auditing](../../research/research-2026-12-30-vidtk-transition-performance-proposals.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
