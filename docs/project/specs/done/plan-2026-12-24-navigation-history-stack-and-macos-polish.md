# Feature: Navigation History Stack Stabilization and macOS Native Polish

**Date:** 2026-12-24 (last updated 2026-12-25)

**Author:** Joshua Levy (github.com/jlevy), with Antigravity

**Status:** Done (`mb-b4sq` closed) — All 4 layers of formal GitHub stack #942 merged
onto `main` on 2026-12-25 (#930 at `113db55ee`, #940 at `5dae89531`, #941 at
`101e65b6c`, #1209 at `aa5589531`), and superseded draft design pull request #927 was
closed. Layer 4 additionally refined the swipe edge chevron into a continuous
rounded-square badge matching the title-bar Back/Forward buttons, unified the local URL
and trailing outward arrow into a single right-aligned clickable button leaving an open
center title-bar drag area, and added pure AppKit tooltips across enabled and disabled
navigation controls.
Separate P3 follow-up `mb-sysg` tracks optional SoftSchema `pinned_index` closed-scope
and cross-thread cleanup polish.

## Overview

The open navigation history stack (design pull request #927 and formal GitHub stack #942
comprising pull requests #930, #940, and #941) adds compact native Back, Forward, and
address controls to the macOS title bar, shared browser and native page labels, and
source-qualified Git routes (`/tree/...`). Those branches were authored on 2026-11-28
and now sit more than 840 commits behind `main`. Bringing them forward exposes concrete
bugs—including a fullscreen crash in the title bar, a startup-script budget overflow on
zero-headroom `main`, a path-validation regression in `navigation.js`, and subcommand
CLI cutover drift—alongside a macOS usability defect in how two-finger trackpad swipes
navigate history.

In `FolderPage`, `WKWebView.allowsBackForwardNavigationGestures = true` uses WebKit’s
multi-page snapshot controller on a single-page application.
Swiping left or right slides the entire Metabrowser frame—navigation sidebar
included—over a blank white backdrop before snapping back after `popstate`. Meanwhile,
`⌘[` and `⌘]` navigate instantly in place, and `⌘←` / `⌘→` are not yet wired as aliases.

This plan stabilizes all three existing layers of formal stack #942 against current
`main` with bug fixes in place, then adds Layer 4 as a strictly additive pull request on
top of the native app: replacing WebKit’s full-frame swipe on folder windows with native
AppKit fluid swipe tracking (edge chevron pill, title-bar button pulse,
horizontal-scroll boundary guard, and a subtle `#preview-pane`-only transition) and
making `⌘←` / `⌘→` equivalent to `⌘[` / `⌘]` outside text editing.

## Goals

- Stabilize and rebase formal stack #942 (pull requests #930, #940, and #941) cleanly
  onto current `main` with zero regressions against the redesigned subcommand CLI
  (#1170, #1182), fullscreen title-bar safety (#962), external link previews (#1017),
  tightened macOS copy (#1175), HTTP 409 repository-cache handling (#1178), macOS
  release packaging (#1167), and badge optical-alignment gates (#1193).
- Keep the final 32 pt centered native title bar, Source Sans 3 bundled typography,
  inline Copy (`link` to `checkmark`), inline Open in Default Browser, history menus,
  and source-qualified Git routes intact and verified end to end across all stack
  layers.
- Apply first-principles asset-loading discipline to eager startup scripts rather than
  trimming comments or bumping unmeasured limits: move non-first-paint logic into
  deferred or on-demand bundles so both local native parse/eval and remote SSH wire
  transfer stay lean.
- Add Layer 4 as a strictly additive native app layer (plus bug fixes):
  - Replace WebKit’s full-frame white-backdrop swipe on folder windows with native
    AppKit fluid swipe tracking (`NSEvent.isSwipeTrackingFromScrollEventsEnabled` and
    `NSEvent.trackSwipeEvent`) while keeping the sidebar and window frame completely
    anchored.
  - Provide tactile native swipe feedback: a translucent macOS edge chevron pill
    tracking finger movement, a brief highlight pulse on the title bar’s Back or Forward
    button on commit, and a subtle, fast content-only transition strictly inside
    `#preview-pane` (respecting `prefers-reduced-motion: reduce`).
  - Protect every horizontally scrollable surface (wide source files, split diffs, data
    tables, Markdown tables) by activating swipe tracking only on fresh non-momentum
    gestures starting at a horizontal scroll boundary.
  - Make `⌘←` and `⌘→` equivalent to `⌘[` and `⌘]` on the main folder window everywhere
    outside text editing, while preserving standard macOS line-start and line-end cursor
    movement in native `NSTextView` fields and web editable elements.
- Leave `WebPane` popovers (`View on GitHub` and external link previews) unchanged with
  respect to Back/Forward controls, shortcuts, and WebKit swipe gestures.

## Non-Goals

- Changing `WebPane` popover navigation or swipe behavior
  (`WebConfiguration.makeWebPaneView` keeps `allowsBackForwardNavigationGestures = true`
  because external sites perform real cross-document loads with WebKit snapshots).
- Adding an editable browser address bar or cross-window/cross-folder global history.
- Persisting Back/Forward stacks across app relaunch or background page discard.
- Redesigning native-app remote-server transport (`metab --remote` in the desktop app is
  tracked separately; this plan documents the local vs remote startup-script cost model
  so current work stays clean for both paths).
- Adding a web-side JavaScript replacement for AppKit’s trackpad swipe physics (regular
  desktop browsers keep their own native browser chrome and gestures).

## Background

### Audit of Formal Stack #942 Against Current `main`

An audit of pull requests #927, #930 (`47bb0de66`), #940 (`0bf6150bc`), and #941
(`62ac3e1a3`) against `origin/main` (`3316d5a40`, 847+ commits ahead of merge base
`31f1af0f3`), plus a trial rebase and `make lint-check` / Swift test run on pull request
#930, uncovered nine concrete defects and drift items that must be resolved across the
stack:

1. **Fullscreen crash in `NavigationTitleBar.refit()` (pull requests #930 and #941).**
   Both layers measure trailing title-bar width by querying
   `window.titlebarAccessoryViewControllers`. On `main`, pull request #962 replaced that
   query in `TitleBarTitleView` with an injected `trailingView: NSView` because AppKit
   moves title-bar accessories into a companion window during fullscreen, where reading
   `titlebarAccessoryViewControllers` raises an exception.
   `TitleAccessoryController` and `NavigationTitleBar` must accept `trailingView` and
   read `trailingView.frame.width` in both Layer 1 and Layer 3.
2. **Startup-script transfer budget exceeded (`make lint-check` fails).** On current
   `main`, the folder shell’s eager scripts sit at 225,791 bytes—zero bytes of headroom
   under the 220 KB transfer ceiling (`220 * 1024 + 511 = 225,791`) in
   `devtools/check_startup_scripts.py`. Rebased pull request #930 pushes transfer size
   to 225,806 bytes (15 bytes over) via a small `getFileIcon` addition in eager
   `app.js`, and pull request #941 adds more lines to eager `app.js` and
   `navigation.js`. See
   [First-Principles Startup-Script Budget Analysis](#first-principles-startup-script-budget-analysis)
   below.
3. **Path-validation regression in `navigation.js` (pull request #941).** On `main`,
   `navigation.js:parse` rejects decoded segments containing `/`,
   `\`, or `\0`. Pull request #941’s edit (`46b12d442`) simplified the non-Git branch to check only `segment.includes("/")`,
   silently dropping the backslash and NUL guards.
   Layer 3 must preserve all three checks.
4. **Post-cutover CLI, contract, and test drift (pull requests #930, #940, and #941).**
   - `tests/dom/page-labels-session.js` fails on `main` with
     `ReferenceError: setTimeout is not defined` because `plugin-sdk-views.js` added
     `registerPulseProjections`; its VM sandbox needs `setTimeout` and `clearTimeout`.
   - `LiveMetabTests.swift` (`SourceHistoryWebKitTests`, pull request #941) instantiates
     `FolderPage(session:configuration:)` without the `revealInFinder:` closure required
     on `main`.
   - `cli/show_cli.py`, `tests/golden/cli-api-shell.tryscript.md`,
     `devtools/check_parity.py`, and `docs/project/architecture/arch-parity-registry.md`
     must align with the redesigned subcommand CLI (#1170) and structured output formats
     (#1182).
   - `view-header.js` must preserve `main`’s repository standing line alongside
     `data-page-icon`; `checkout-ref-selector-chrome.mjs` must preserve `main`’s
     `result.names` and `branchHover` assertions alongside pull request #930’s
     `filePage()` wait helper.
5. **`page-labels.js` view-context gaps on newer `main` views.** `main` added the
   Contributors folder view and expanded Overview views
   (`builtin_plugins/folder/manifest.toml`). `page-labels.js` currently maps only
   `source` and `table` view parameters and should consistently label committed folder
   and file views from the active tab or view metadata so history menu entries stay
   distinguishable.
6. **Changelog queue split and renamed documentation links.** On `main`, user-visible
   macOS app changes belong in `apps/macos/changelog.d/` while runtime/CLI/browser
   changes belong in `changelog.d/`. Pull request #930 placed macOS title-bar entries in
   `changelog.d/mb-ijvp.md`. Docs also moved (`docs/macos-app.md` to
   `docs/guide-macos-app.md`, `docs/keyboard-shortcuts.md` to
   `docs/reference-keyboard-shortcuts.md`, `docs/browsing-files.md` to
   `docs/reference-files.md`); all spec and doc links must target current paths.
7. **Bundled font packaging checks against the overhauled macOS release scripts.** Pull
   request #941 updates `build-app.sh`, `check-dmg.sh`, `common.sh`, and `NOTICE.md` to
   ship `SourceSans3-Regular.otf`, `SourceSans3-Semibold.otf`, and `SourceSans3-OFL.txt`
   inside `Contents/Resources/Fonts/`. After pull request #1167 overhauled
   `apps/macos/scripts/`, `scripts/test-scripts.sh` and `check-dmg.sh` must be verified
   with those bundled resources.
8. **WebKit’s full-frame white-backdrop swipe on SPA folder windows (pull requests #930
   and #941).** Both layers leave `webView.allowsBackForwardNavigationGestures = true`
   in `FolderPage.makeWebView` and do not bind `⌘←` / `⌘→`.

### First-Principles Startup-Script Budget Analysis

The 220 KB ceiling (`startup_script_transfer_kb` in
`explorations/performance-loop/performance-budgets.toml`) is not an arbitrary round
number, but understanding *what it actually measures* prevents optimizing the wrong
thing. Direct measurements in
[What Eager Startup JavaScript Costs](../../research/research-2026-11-12-eager-startup-script-cost.md)
(`exp-084`) established two very different regimes:

| Delivery path | Transfer encoding | Dominant startup cost | Measured marginal cost of 1 KB |
| --- | --- | --- | --- |
| Local browser and macOS native app (loopback, post-H115) | Uncompressed (~630 KB decoded) | Main-thread evaluation (`~17 ms`) and avoiding server gzip overhead (`−32 ms` uncompressed vs gzipped); streaming parse is `0.010 ms/KB` | Effectively `0 ms` warm (HTTP + code cache); `<0.02 ms` cold parse |
| Remote SSH tunnel (`metab --remote`) | Gzip level 6 (`~220 KB` transferred) | HTTP/1.1 round trips (`startup_script_requests <= 25`, 4 rounds of 6 connections ≈ `320 ms` on 80 ms RTT) plus wire transfer | `0.28–0.32 ms/KB` cold on 80 ms / 20 Mbps link |

Why the gate failed by 15 bytes on rebased pull request #930:

- `exp-084` set 220 KB from `main`’s 174 KB plus 46 KB of directly measured headroom
  within 1.1x first-row latency.
  Subsequent features consumed all 46 KB without moving non-first-paint code out of
  `app.js` (currently 110.8 KB compressed / 378.5 KB decoded, half of all eager script
  bytes), leaving `origin/main` with **zero bytes of headroom**.
- On the macOS native app today, everything runs on loopback (uncompressed), so 15 bytes
  has zero user-perceptible impact.
  On remote browser sessions (`metab --remote`), and future remote support in the native
  app, keeping eager startup scripts lean still matters—especially keeping request
  counts bounded and preventing `app.js` from growing without bound.

First-principles rule applied across this stack:

1. **Never delete comments or JSDoc type annotations to satisfy a byte count.**
   `research-2026-11-12-eager-startup-script-cost.md` already proved that deleting 1 KB
   of documentation buys less than a quarter of a millisecond while hurting
   maintainability.
2. **Match every piece of code to the tier where it actually executes.**
   - Code that runs only after view composition, navigation labeling, keyboard
     shortcuts, native font syncing, or `popstate` transitions never runs before the
     first tree paint. In Layer 1, computing `icon.id` belongs in on-demand
     `view-header.js` (not eager `app.js`), reducing Layer 1’s eager-script delta to **0
     bytes**. In Layer 4, the subtle `#preview-pane` history transition lives in
     deferred shell code (`0` eager bytes), and `HorizontalScrollProbe` lives in a
     native `WKUserScript` (`0` server bytes).
   - Code that genuinely must parse the initial URL before first paint (such as Layer
     3’s `/tree/...` route prefix in `navigation.js`) stays in eager startup.
     Rather than bumping the 220 KB ceiling without a fresh remote measurement campaign,
     restore real headroom by moving genuinely non-first-paint helpers already sitting
     inside `app.js` (such as live-stream / deferred-only helpers) into deferred
     bundles—an improvement that speeds up **both** local native evaluation and remote
     transfer.

### Why `allowsBackForwardNavigationGestures` Fails on an SPA Shell

WebKit’s internal `ViewGestureController` captures back/forward snapshots in
`ViewSnapshotStore` on cross-document navigations.
Metabrowser’s folder window navigates in place via `history.pushState()` and `popstate`
([navigation.js](../../../../src/metabrowser/static/navigation.js)) while keeping the
navigation sidebar (`#tree-pane`) anchored.
Without a document snapshot, WebKit peels the entire `WKWebView` surface—sidebar, tabs,
and preview pane together—sideways over a blank white background, then fires `popstate`
only after the animation ends.
Direct calls to `webView.goBack()` / `webView.goForward()` (used by `⌘[` / `⌘]` and the
title-bar buttons) bypass `ViewGestureController` completely and update `#preview-pane`
in place.

## Design

### Stack Architecture (Formal GitHub Stack #942)

Keep the existing formal stack #942 intact, rebase and fix each existing layer in place
against `origin/main`, and append Layer 4 as a strictly additive layer on top of the
final 32 pt title bar and source-qualified history stack:

| Layer | Branch / PR | Child Beads | Scope |
| --- | --- | --- | --- |
| Layer 1 | `codex/native-navigation-history` (#930) | `mb-ueoy` | Rebased native title-bar history controls, fullscreen `trailingView` fix, zero-eager-byte `view-header.js` icon ID, `page-labels.js` view coverage, `page-labels-session.js` fix, split macOS changelog, plan spec |
| Layer 2 | `codex/source-qualified-routing` (#940) | `mb-rldo` | Rebased `/tree/worktree/`, `/tree/branch/`, `/tree/rev/`, `/tree/pull/` server routes, isolated checkout readers, subcommand CLI golden/parity alignment |
| Layer 3 | `codex/source-qualified-browser` (#941) | `mb-c5ab` | Rebased browser/CLI source-qualified integration, final 32 pt centered title bar + Source Sans 3 fonts + inline Copy/Open buttons, `trailingView` fullscreen fix, `navigation.js` `\\`/`\0` guard fix, `LiveMetabTests` fix, startup-budget headroom via deferred extraction |
| Layer 4 | `fix_webview_swipe_navigation` (#1209) | `mb-9hs0`, `mb-f94s` | Strictly additive native macOS polish + bug fixes: disable `WKWebView` swipe on `FolderPage` (`WebPane` unchanged), AppKit fluid swipe tracking + `HorizontalScrollProbe` + `SwipeIndicatorView` rounded-square edge chevron + `NavigationArrow.pulse()`, unified right-aligned clickable URL + trailing arrow button with pure AppKit tooltips, `⌘←`/`⌘→` equivalence outside text editing, subtle `#preview-pane` transition |

### Layer 4 Component Design: Native Swipe Navigation, `⌘←`/`⌘→`, and Content Transition

#### 1. Disable Built-in WebKit Swipe on Folder Pages Only

- Set `webView.allowsBackForwardNavigationGestures = false` in
  [FolderPage.swift](../../../../apps/macos/Sources/Metabrowser/FolderPage.swift).
- Keep `webView.allowsBackForwardNavigationGestures = true` in
  [WebConfiguration.swift](../../../../apps/macos/Sources/ShellCore/Web/WebConfiguration.swift)
  for `WebPane` popovers (`View on GitHub` and external previews).

#### 2. Pure Swipe State Machine (`ShellCore`)

Add a pure, AppKit-free state machine in `ShellCore` (mirroring
`TitleBarPressInteraction`) named `SwipeNavigation`:

- **Inputs:** gesture eligibility (`isSwipeTrackingEnabled`, `hasPreciseDeltas`,
  `historyAvailable`), horizontal boundary allowance (`canSwipeBack`, `canSwipeForward`
  from both WebKit `canGoBack`/`canGoForward` and the DOM horizontal-scroll probe),
  scroll phase (`.mayBegin`, `.began`, `.changed`, `.ended`, `.cancelled`, and non-empty
  `momentumPhase`), delta `(dx, dy)`, and `trackSwipeEvent` progress (`gestureAmount` in
  `[-1, 1]`, `phase`, `isComplete`).
- **Invariants:**
  - Never engage on non-precise scroll wheels, non-empty `momentumPhase`, or gestures
    where vertical motion dominates (`|dy| >= |dx|`).
  - Never switch from horizontal content scrolling into Back/Forward mid-gesture after
    hitting a scroll edge; require a fresh gesture starting at the boundary.
  - Reject swipes while a modal sheet, history menu, or `WebPopover` is open
    (`!historyAvailable`).
  - Compute normalized indicator state `(direction, progress, armed, visible)` and emit
    a single `.navigate(direction)` commit effect once a gesture completes across the
    commit threshold (never double-firing).

#### 3. Horizontal Scroll Boundary Probe (`ShellCore` + `DropAwareWebView`)

Metabrowser contains wide horizontally scrollable views (source code, side-by-side
diffs, data tables, Markdown tables).
Because `WKWebView.evaluateJavaScript` is asynchronous while `NSEvent.trackSwipeEvent`
must be entered synchronously on a `.began` or early `.changed` scroll event:

- Install a small app-content-world user script (`HorizontalScrollProbe` in `ShellCore`,
  registered in `WKContentWorld.defaultClient` alongside `WebViewRequests` and
  `OpenFileRequests`—zero bytes in page startup scripts and unreachable by page
  scripts).
- On `.mayBegin` or `.began` in
  [DropAwareWebView](../../../../apps/macos/Sources/ShellViews/WebContainerView.swift),
  convert the cursor location to CSS viewport coordinates (accounting for page zoom and
  coordinate flip, matching `WebPopoverLayout.anchor`) and query the probe for the
  element at `(x, y)` walking up scrollable ancestors to `document.scrollingElement`:
  - Compute `canScrollLeft` (any ancestor with horizontal overflow has
    `scrollLeft > 0`), `canScrollRight` (any ancestor has
    `scrollLeft + clientWidth < scrollWidth - 1`), and `blocksOverscroll` (any ancestor
    declares `overscroll-behavior-x: none` or `contain`).
- Cache the boundary result for the current gesture token.
  When the first horizontal `.changed` event arrives past a small axis-lock deadzone:
  - If the probe has not answered yet or reports that the DOM can scroll in that
    direction (or blocks overscroll), forward the event to `super.scrollWheel(with:)`
    and lock the gesture as content scroll—never hijacking wide tables or diffs.
  - If the boundary is clear and `canGoBack` / `canGoForward` allows it (or needs
    elastic boundary resistance), enter
    `event.trackSwipeEvent(options: [.lockDirection, .clampGestureAmount], dampenAmountThresholdMin: canGoForward ? -1 : 0, max: canGoBack ? 1 : 0, usingHandler:)`.
- Document every threshold constant (deadzone, arming threshold, pulse/transition
  durations) beside its definition in code.

#### 4. Native Edge Chevron Pill and Title-Bar Button Pulse

- Add `SwipeIndicatorView` to `ShellViews` and host it as a non-interactive overlay
  inside `WebContainerView` above the web view (never intercepting `hitTest(_:)`).
- Render a compact translucent vibrancy pill (`NSVisualEffectView`, `.hudWindow` /
  `.popover` material, hairline border, soft shadow) holding SF Symbol
  `chevron.backward` (leading edge for Back) or `chevron.forward` (trailing edge for
  Forward), mirrored in right-to-left layouts.
- As `gestureAmount` tracks from `0` to `±1`, slide the pill smoothly out from the
  corresponding edge while the entire Metabrowser frame and sidebar remain completely
  fixed. Keep the chevron muted below the commit threshold; brighten/tint it once armed
  so the user can tell whether releasing commits or cancels.
- On commit, hide/retract the pill, briefly pulse the matching `NavigationArrow` (`back`
  or `forward`) in `NavigationTitleBar`, and invoke
  `FolderPage.moveInHistory(direction)`.

#### 5. Equivalent `⌘[` / `⌘]` and `⌘←` / `⌘→` Shortcuts (Main Window Only)

- Keep `View > Back` (`⌘[`) and `View > Forward` (`⌘]`) in
  [MainMenu.swift](../../../../apps/macos/Sources/Metabrowser/MainMenu.swift) unchanged
  so menu dispatch works identically for `FolderPage` and `WebPane`.
- Add `⌘←` and `⌘→` equivalence for `FolderPage` **without** breaking macOS text editing
  or modifying `WebPane`:
  - **Native chrome focus (`BrowserWindowController`):** When focus is in
    `NavigationTitleBar` or the window itself (and never in an `NSTextView`, Find bar,
    sheet, or popover), map `⌘←` to Back and `⌘→` to Forward (exact `.command` modifier
    only—never `⌘⇧←` text selection or `⌘⌥←`).
  - **Web view focus (`DropAwareWebView` / `FolderPage`):** WebKit delivers key events
    to the page and its native text editor before falling back to AppKit, so a focused
    `<input>`, `<textarea>`, or `contentEditable` element consumes `⌘←` / `⌘→` for
    `moveToLeftEndOfLine:` / `moveToRightEndOfLine:`. When no editable DOM element has
    focus, WebKit leaves the event unhandled; `DropAwareWebView` intercepts unhandled
    `⌘←` / `⌘→` (never on `WebPane`’s plain `WKWebView`) and routes to
    `FolderPage.moveInHistory(.back / .forward)` plus the title-bar button pulse.
  - Keep `MainMenu.item` as the single site setting `keyEquivalentModifierMask` so
    `tests/test_modified_keys.py` continues to hold.

#### 6. Subtle, Fast Content-Only Transition on `#preview-pane`

- Keep `#tree-pane` (navigation sidebar), tabs, and native chrome completely stationary
  on every history transition.
- When `FolderPage` initiates Back or Forward (from swipe, title-bar `<`/`>`, `⌘[`/`⌘]`,
  `⌘←`/`⌘→`, or bare `[`/`]`), pass a lightweight directional hint (`back` or `forward`)
  through `window.MetabrowserNativeNavigation` right before calling `webView.goBack()` /
  `webView.goForward()` (consumed once on the next `popstate` commit).
- On `#preview-pane` commit after `popstate`, apply a short CSS transition class (target
  ~90 ms opacity fade and ~8 px directional translate—rightward for Back, leftward for
  Forward—clearing immediately after animation end or on the next navigation).
- Under `@media (prefers-reduced-motion: reduce)`, disable the translate and keep the
  swap instant or opacity-only.
- Implement the transition helper inside deferred shell code (`shell-tools`), adding
  zero bytes to eager startup scripts and never delaying data fetching or DOM commit.

### API and Contract Changes

- **`apps/macos/metab-contract.toml`:** Declares the optional `navigation-history`
  behavior (direction availability, shortcut requests, Shift hints, page labels,
  `interface-font` preference, and optional `prepareHistoryTransition(direction)` hint).
  Native controls, swipe navigation, and keyboard shortcuts degrade cleanly against an
  older runtime that lacks the bridge.
- **`HorizontalScrollProbe`:** Internal app-content-world user script
  (`WKContentWorld.defaultClient`), unreachable by page scripts and outside the `metab`
  server contract.
- **No `PLUGIN_SDK_VERSION` break:** Built-in and third-party plugins require no API
  changes.

## Implementation Plan

### Layer 1: Rebase and Stabilize Pull Request #930 (`mb-ueoy`)

- [x] (`mb-ueoy`) Rebase `codex/native-navigation-history` onto current `origin/main`,
  fix `NavigationTitleBar.refit()` with `trailingView: NSView` (fullscreen safety), move
  the file icon ID lookup out of eager `app.js` into on-demand `view-header.js` so eager
  startup scripts add 0 bytes and pass `devtools.check_startup_scripts`, fix
  `tests/dom/page-labels-session.js` VM globals, extend `page-labels.js` view-context
  labels for current `main` views, reconcile `view-header.js` and
  `checkout-ref-selector-chrome.mjs`, split macOS changelog bullets into
  `apps/macos/changelog.d/`, update renamed doc paths, and verify with `make lint-check`
  and `make -C apps/macos test`. Merged in #930 (`113db55ee`).

### Layer 2: Rebase and Stabilize Pull Request #940 (`mb-rldo`)

- [x] (`mb-rldo`) Rebase `codex/source-qualified-routing` onto Layer 1 (#930), resolving
  conflicts in `checkout_store.py`, `git/content_routes.py`, `server.py`,
  `arch-parity-registry.md`, `Makefile`, and `tests/golden/cli-api-shell.tryscript.md`
  against `main`’s subcommand CLI and checkout store, isolate SoftSchema `pinned_index`
  per `source_identity` with detached readers and scope cleanup, enforce `max_files` on
  `GitRootIndexMemo`, and verify with `make lint-check` and the checkout/route test
  suites. Merged in #940 (`5dae89531`).

### Layer 3: Rebase and Stabilize Pull Request #941 (`mb-c5ab`)

- [x] (`mb-c5ab`) Rebase `codex/source-qualified-browser` onto Layer 2 (#940),
  preserving its 32 pt centered `NavigationTitleBar`, `NativeInterfaceFont`, bundled
  Source Sans 3 faces, inline Copy/Open buttons, and source-qualified browser/CLI
  integration while fixing: `NavigationTitleBar.refit()` fullscreen `trailingView`,
  restored `\\` and `\0` guards in `navigation.js:parse`,
  `FolderPage.init(..., revealInFinder:)` in `LiveMetabTests.swift`, `cli/show_cli.py`,
  `counterpart.py`, `pull-page.js`, `main-tabs.js`, `source-freshness.js`,
  `source-ref-selector.js`, `check_parity.py`, `check_startup_scripts.py` (restoring
  eager headroom via moving view-phase helpers into `plugin-sdk-views.js` rather than
  deleting comments), and `apps/macos/scripts/test-scripts.sh`. Merged in #941
  (`101e65b6c`).

### Layer 4: Strictly Additive macOS Swipe, `⌘←`/`⌘→`, and Content Transition (`mb-9hs0`, `mb-f94s`)

- [x] (`mb-9hs0`) Disable `webView.allowsBackForwardNavigationGestures` on `FolderPage`
  (leaving `WebPane` unchanged); implement `SwipeNavigation` pure state machine and
  `HorizontalScrollProbe` in `ShellCore`, `SwipeIndicatorView` rounded-square edge
  chevron in `ShellViews` / `WebContainerView`, `DropAwareWebView.scrollWheel(with:)`
  wired to `NSEvent.trackSwipeEvent`, `NavigationArrow.pulse()` on commit, and the
  right-aligned unified clickable URL + trailing outward-arrow button with pure AppKit
  tooltips in `NavigationTitleBar` / `BrowserWindowController`, with unit and real
  `WKWebView` tests. Merged in #1209 (`aa5589531`).
- [x] (`mb-f94s`) Add `⌘←` / `⌘→` equivalence to `⌘[` / `⌘]` on `FolderPage` (preserving
  line-start/line-end cursor motion inside native `NSTextView` and web editable inputs,
  leaving `WebPane` unchanged); implement the subtle `#preview-pane`-only directional
  history transition in deferred shell code (honoring `prefers-reduced-motion: reduce`);
  add AppKit, WebKit, and browserless regression tests; update user/architecture docs,
  hand checks, and `apps/macos/changelog.d/`. Merged in #1209 (`aa5589531`).

## Testing Strategy

- **Pure `ShellCore` unit tests (`SwipeNavigationTests`):** Exercise horizontal vs
  vertical axis dominance, precise vs non-precise scroll wheels, non-empty
  `momentumPhase` rejection, mid-scroll edge-hit lock-out, unavailable-direction
  dampening, threshold arming, pull-back cancellation, and single-commit guarantee.
- **Real WebKit and AppKit tests (`FolderWindowTests`, `MainMenuTests`,
  `WebViewWebKitTests`, `SwipeNavigationWebKitTests`, `SourceHistoryWebKitTests`):**
  - Assert `FolderPage.webView.allowsBackForwardNavigationGestures == false` and
    `WebPane.webView.allowsBackForwardNavigationGestures == true`.
  - Exercise `HorizontalScrollProbe` in a real `WKWebView` over a non-scrollable
    element, a wide horizontal scroller at `scrollLeft == 0`, scrolled mid-way, at right
    edge, and inside `overscroll-behavior-x: none`.
  - Exercise `⌘[`, `⌘]`, `⌘←`, and `⌘→` in four focus states: normal web page (navigates
    Back/Forward), focused `<input>` / `<textarea>` inside `WKWebView` (moves caret to
    start/end of line, does not navigate), focused native `FindBar` `NSTextView` (moves
    caret, does not navigate), and focused `NavigationTitleBar` (navigates).
  - Verify 32 pt `NavigationTitleBar` centering, fullscreen safety (`trailingView`),
    font sync, copy checkmark, Open in Browser, `SwipeIndicatorView` RTL placement, and
    two-window moving-branch vs pinned-revision history traversal.
- **Browserless DOM, Python, and Chrome tests:** `native-history-shortcuts.js`,
  `page-labels-session.js`, `nav-reveal-chrome.mjs`, `checkout-ref-selector-chrome.mjs`,
  `test_modified_keys.py`, `test_icon_catalog.py`, `test_docs_discipline.py`,
  `test_checkout_tree_source.py`, `test_checkout_revisions.py`, `test_view_routes.py`,
  and `devtools.check_startup_scripts`.
- **Interactive macOS hand checks:** Update
  [qa-macos-app-hand-checks.md](../../qa/qa-macos-app-hand-checks.md) to cover live
  trackpad swipe on plain pages, wide split diffs, wide CSV tables, fullscreen mode,
  System Settings → Trackpad → “Swipe between pages” toggled off, `⌘←`/`⌘→` inside vs
  outside inputs, and `WebPane` popover swipe unchanged.
- **Handoff gate:** Full `make verify` and `make -C apps/macos test` (including
  `scripts/test-scripts.sh`), pushed to formal stack #942 with CI watched to completion.

## Rollout Plan

Update formal GitHub stack #942 in place:

1. Force-push rebased, verified Layers 1–3 (`codex/native-navigation-history` #930,
   `codex/source-qualified-routing` #940, `codex/source-qualified-browser` #941).
2. Add Layer 4 (`fix_webview_swipe_navigation`) onto the top of stack #942 via
   `gh stack` and verify formal stack membership via the GitHub Stacks API.
3. Close superseded draft design pull request #927 once the stack ships or with owner
   approval, referencing this plan spec.

## Settled Decisions

- **D1 — Swipe visual feedback:** Render a native translucent edge chevron pill
  (`NSVisualEffectView`, `chevron.backward` / `chevron.forward`, RTL-aware) tracking
  fingers via AppKit `trackSwipeEvent`, paired with a brief highlight pulse on the
  matching `NavigationArrow` in `NavigationTitleBar` on commit.
- **D2 — `WebPane` popover boundary:** Leave `WebPane` popovers unchanged with respect
  to Back/Forward buttons, shortcuts, and WebKit swipe gestures, because external sites
  are a separate multi-page browsing experience.
- **D3 — `⌘[` / `⌘]` and `⌘←` / `⌘→` equivalence:** Make `⌘←` / `⌘→` equivalent to `⌘[`
  / `⌘]` on the main folder window everywhere outside text editing, while preserving
  standard macOS line-start and line-end cursor movement inside native `NSTextView`
  fields and web editable elements.
- **D4 — Content-only transition:** Apply a subtle, fast directional fade and tiny
  horizontal nudge strictly to `#preview-pane` on history traversal, keeping
  `#tree-pane` and title-bar chrome completely stationary and honoring
  `prefers-reduced-motion: reduce`.
- **D5 — First-principles startup-script discipline:** Keep non-first-paint logic out of
  eager scripts (rather than deleting comments or raising unmeasured limits) and extract
  non-first-paint helpers from `app.js` where genuine eager routing code needs headroom.
- **D6 — Formal Stack #942 topology:** Rebase and stabilize existing Layers 1–3 (#930,
  #940, #941) in place and append Layer 4 (`fix_webview_swipe_navigation`) as a strictly
  additive pull request on top of the native app.

## References

- [What Eager Startup JavaScript Costs](../../research/research-2026-11-12-eager-startup-script-cost.md)
- [The macOS App Guide](../../../guide-macos-app.md)
- [Keyboard Shortcuts Reference](../../../reference-keyboard-shortcuts.md)
- [macOS App Architecture](../../architecture/arch-macos-app.md)
- [App Contract](../../architecture/arch-app-contract.md)
- [Browser Shell Architecture](../../architecture/arch-browser-shell.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md)
- [macOS App Hand Checks](../../qa/qa-macos-app-hand-checks.md)
- [Design System](../../../design-system.md)
- [Icon Catalog](../../../design-system-icons.md)
- [FolderPage.swift](../../../../apps/macos/Sources/Metabrowser/FolderPage.swift)
- [BrowserWindowController.swift](../../../../apps/macos/Sources/Metabrowser/BrowserWindowController.swift)
- [MainMenu.swift](../../../../apps/macos/Sources/Metabrowser/MainMenu.swift)
- [WebPane.swift](../../../../apps/macos/Sources/Metabrowser/WebPane.swift)
- [WebContainerView.swift](../../../../apps/macos/Sources/ShellViews/WebContainerView.swift)
- [WebConfiguration.swift](../../../../apps/macos/Sources/ShellCore/Web/WebConfiguration.swift)
- [navigation.js](../../../../src/metabrowser/static/navigation.js)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
