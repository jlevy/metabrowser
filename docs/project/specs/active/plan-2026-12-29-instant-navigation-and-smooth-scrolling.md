# Feature: Instant Navigation and Smooth Large-Page Scrolling

**Date:** 2026-12-29

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** In progress — Phase 1 shipped in #1302 (`079fcfdf1`); Phase 2 architecture
RFC drafted for adversarial technical design review (`mb-nc8f`) in
[Phase 2 surface retention architecture](plan-2026-12-29-phase2-surface-retention-architecture.md).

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

### Phase 2: Unified Surface Retention (`H112` / `mb-wki1`)

Detailed architecture, selector audit, cache-coherence matrix, and adversarial review
checklist live in
[Phase 2 surface retention architecture](plan-2026-12-29-phase2-surface-retention-architecture.md)
(`mb-nc8f`).

- [ ] **Retain preview hosts across main tabs** (`Files`, `Commits`, `Pulls`) using
  visibility toggling and `suspend()`/`resume()` hooks instead of `cancelPreview()`
  teardown.
- [ ] **Retain PR and Stack sub-tab DOMs** (`Guided Review`, `Conversation`, `Docs`,
  `Changes`, `Checks`) inside sibling hosts rather than destroying and rebuilding on
  each switch.
- [ ] **Bounded surface LRU for recent Files, Commits, and PR pages** wired into
  existing ETag, `fileNeedsRevalidate`, and `head_moved` staleness checks so stale
  content is never displayed.
- [ ] **Eliminate Markdown double layout and blank first-view-tab frames**: render
  directly into the retained host (`H100`), switch hidden view tabs to bounded
  `content-visibility: hidden` (`H99a`), and pre-mount sibling view tabs at idle
  (`H105`).
- [ ] **Run the Phase 2 performance loop** on `transitions.mjs` (including memory
  guards).

### Phase 3: Visible-First PR Prefetch, Push Updates, and Zero Breathing Boxes (`mb-fnfr` + `H114`)

- [ ] **First-screen PR content in one answer and tier-1 prefetch** (`mb-3zvb`,
  `mb-1n6b`): deliver or tier-1 pre-warm first-screen Conversation Markdown, Guided
  Review step 1, Docs narrowed comparison and rendered docs, Changes comparison and
  rendered files, `pull-size`, and `summaryBrief` for the open PR and visible Pulls
  rows; hold PR stage swap briefly when warmed so Guided Review and Changes do not flash
  skeletons or spinners.
- [ ] **Tiered concurrent prefetch lane with points-based caps**: upgrade
  `pull_prefetch.py` to tiered queues, bounded concurrent GitHub reads (files before
  records within each tier), and hourly caps counted against GitHub points charged
  (`304` costs zero).
- [ ] **Push updates over `/api/events` instead of polling** (`mb-3979`): retire the
  five timer-based GitHub plugin polling loops.
- [ ] **Run the Phase 3 performance loop** on
  `transitions.mjs --journeys pulls --first-visit --changes-hunks --wait-origin-ready`,
  `pr-view.mjs`, and the `gui-demo` loading and duplicate-read audit (`mb-8x43`).

### Phase 4: Large-Page Scrolling, Diff Hydration, and Off-Main-Thread Highlighting

- [ ] **Diff hydration and DOM overhaul**: widen lookahead beyond `HYDRATION_AHEAD_PX`,
  hydrate already-held files within a per-frame time budget instead of one file per two
  animation frames, eliminate Split-layout intraline double DOM rebuilds, fix
  `.diff-file` `overflow: hidden` trapping sticky `.diff-file-bar`, and measure CSS
  `contain` / `content-visibility: auto` on `.diff-file`, Markdown sections, and PR
  cards in Chrome and WebKit.
- [ ] **Off-main-thread or visible-first syntax highlighting and Source layout**
  (`mb-y04k`, `mb-1bh1`): move Highlight.js off the main thread for large Source and
  Diff views and avoid WebKit full-file reflow on Source gutter widening.
- [ ] **Table row recycling and large Files tree windowing** (`mb-z7zb`): reuse `<tr>`
  nodes and cache `thead` height in `table-view.js`; window large expanded Files trees.
- [ ] **Run the Phase 4 performance loop** on the continuous scroll harness and
  `capture-browser.js --scenario git-revisions` and `file-views`.

### Phase 5: Native macOS `WKWebView` Polish

- [ ] **Ready-time reveal and WebView prewarming** (`mb-25nv`): reveal `FolderPage` on
  `metabrowser:first-view-settled` instead of `didCommit`, prewarm one blank `WKWebView`
  at app launch, and set `WKPreferences.inactiveSchedulingPolicy` for live background
  pages.
- [ ] **Sticky port per root** (`mb-w4kd`, gated on `mb-qzny`) so relaunches hit
  `WKWebView`’s disk cache.
- [ ] **Parallel `shell-tools` re-evaluation (`mb-mjc0`) and remaining WebKit image
  fixes**: re-measure bounded parallel script fetches and replace remaining
  `loading="lazy"` sites (`inert-html.js`, `pdf/card.js`) that trigger WebKit blank
  re-fetches.
- [ ] **Run the Phase 5 performance loop** on `wkprobe.mjs` (extended with interactive
  transition and scroll scenarios).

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

## Open Questions

- How large should the Phase 2 surface LRU memory budget be in `WKWebView` versus
  Chrome? Phase 2’s retained-memory guard and `mb-r303` (U1) will set the default
  constants.
- Does `content-visibility: auto` on `.diff-file` cards help or regress scroll frame
  work in `WKWebView` (where binary byte blocks measured slower than Chrome)?
  Phase 4 will measure both engines before adopting it.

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

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
