# Feature: Pulls and Issues Overview Page Navigation and Parity

**Date:** 2026-12-28 (last updated 2026-12-28)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Implemented (beads `mb-g06n`, `mb-zyh8`; tentative open-question defaults
tracked in `mb-mfu6`).

## Overview

Metabrowser provides full-featured wide-row overview pages for both GitHub Issues
(`/issues`) and GitHub Pull Requests (`/pulls`), sharing one header frame, search bar,
state tabs with counts, faceted filter menus, sort controls, density toggle, and
`View on GitHub` split button.
The navigation flow into and back to those overview pages is currently incomplete on
Issues and asymmetric on Pulls:

- **Issues traps readers on detail pages.** Switching to the `Issues` tab the first time
  opens `/issues`. Once the reader selects any issue (`/issue/<n>`), there is no way in
  the tab bar, sidebar, or page header to return to `/issues`: clicking the
  already-active `Issues` tab is a no-op, switching away and back restores `/issue/<n>`,
  and `/issue/<n>` has no breadcrumb or Up control.
- **Pulls hides its overview page behind legacy auto-selection.** Switching to the
  `Pulls` tab from another tab runs `landOnTop` (`main-tabs.js` and `pulls-panel.js`),
  which skips `/pulls` and jumps straight to the newest pull request (`/pull/<top>`).
  That behavior dates from before `/pulls` had a wide-row overview page, when `/pulls`
  showed only an empty prompt.
  Worse, the same guard hijacks a saved `/pulls?...` destination when returning from
  another tab, so a reader who opened `/pulls?author=ada`, switched to `Files`, and
  switched back to `Pulls` loses their filtered list and lands on `/pull/<top>`.
- **Secondary parity bugs break sync and native history.** Clicking `Open`, `Closed`, or
  `All` in the sidebar while viewing a filtered `/issues?...` or `/pulls?...` page
  clobbers the URL query parameters and desynchronizes the URL from the main pane; the
  Issues sidebar lacks full item reveal (scroll into view, filter switching, focus
  tracking, and numbered filter shortcuts); `/issues` paints a `"Fetching issues…"`
  sentence during pending loads instead of a delayed skeleton; and `page-labels.js` plus
  macOS `BrowserWindowController.swift` mis-select `/issue/<n>` headers and omit issue
  icons in the native Back and Forward history menus.

This plan defines one symmetric navigation model for Pulls and Issues: both tabs open on
their overview page (`/pulls` and `/issues`) on first visit, preserve in-progress
reading context when switching between tabs, and give readers fast, discoverable paths
back to the overview page from any detail view by re-clicking the active tab or using a
shared `.view-header-eyebrow` breadcrumb and `U` parent shortcut.

## Goals

- Make `/pulls` and `/issues` first-class, symmetrically reachable overview pages for
  the `Pulls` and `Issues` navigation tabs.
- Ensure clicking the already-active `Issues` or `Pulls` tab from any detail page
  (`/issue/<n>`, `/pull/<n>[/...]`, or `/stack/<n>[/...]`) returns directly to `/issues`
  or `/pulls`, including during early page load before `shell-tools` finishes attaching.
- Provide an in-page `.view-header-eyebrow` breadcrumb and `↑` (`U`) parent control on
  `/issue/<n>`, `/pull/<n>`, and `/stack/<n>` using the shell’s existing view-header
  primitives, so returning to `/issues` or `/pulls` works even with the navigation pane
  collapsed (the Backslash key).
- Retire the obsolete `landOnTop` / `pullsLanding` auto-redirect on `Pulls` while
  keeping background idle prefetching of top pull requests intact.
- Fix sidebar and main-pane filter synchronization so toggling `Open`, `Closed`, or
  `All` from either surface never drops active search, facet, or density parameters or
  leaves the URL disagreeing with the main pane.
- Close the Issues sidebar reveal, keyboard shortcut, pending-skeleton, and macOS
  title-bar and history-label parity gaps against Pulls.
- Keep zero eager startup JavaScript byte growth (and remove dead eager branching in
  `app.js`) while pinning every navigation state transition with browserless DOM
  sessions, goldens, and headless Chrome checks.

## Non-Goals

- **Changing `Files` or `Commits` tab landing rules.** `Files` continues to land on
  `/view/` on first visit and restore its last file or folder on cross-tab return (with
  Home / `0` and `.view-header-eyebrow` returning to `/view/`). `Commits` has no
  `/commits` overview page and continues to land on the newest commit (`mb-7jeb`).
- **Adding new HTTP routes or breaking `PLUGIN_SDK_VERSION`.** All `/pulls`,
  `/pull/<n>`, `/stack/<n>`, `/issues`, and `/issue/<n>` routes and
  `/api/plugin/github/*` hooks already exist; this plan changes only internal shell,
  GitHub plugin, and macOS history-label modules shipped together.
- **Adding write actions or changing GitHub catalog storage.** Metabrowser remains
  read-only and keeps `CATALOG_SCHEMA` (`builtin_plugins/github/pull_catalog.py`)
  unchanged.
- **Putting search or facet menus inside the narrow sidebar.** Rich search, faceted
  filtering, sort, and row density belong on the full-width `/pulls` and `/issues`
  overview pages; the sidebars stay focused on quick scanning and `Open`, `Closed`, and
  `All` switching.

## Background

### Current-State Audit Across Navigation Tabs

Every behavior below was verified directly in `src/metabrowser/static/main-tabs.js`,
`src/metabrowser/static/app.js`, `src/metabrowser/static/pulls-nav.js`,
`src/metabrowser/static/issues-nav.js`, `src/metabrowser/static/pull-route.js`,
`src/metabrowser/static/issue-route.js`, `src/metabrowser/static/shell-keymap.js`,
`src/metabrowser/static/page-labels.js`, `src/metabrowser/builtin_plugins/github/`, and
`apps/macos/Sources/Metabrowser/BrowserWindowController.swift`.

| Interaction | Issues (`/issues`, `/issue/<n>`) | Pulls (`/pulls`, `/pull/<n>`, `/stack/<n>`) | Files (`/view/`) | Commits (`/commit/<rev>`) |
| --- | --- | --- | --- | --- |
| **First visit to tab** (and first visit after Home `0`) | Opens `/issues` overview page (`main-tabs.js:openMainTab`) | Skips `/pulls` and opens `/pull/<top>` via `landingHref()` or replaces `/pulls` (`history.state.pullsLanding`) once rows arrive (`pulls-panel.js:landOnTop`) | Opens `/view/` (Folder Overview) | Opens newest commit (`git-panel.js:landOnNewestCommit`) |
| **Returning from another tab** | Restores `mainTabDestinations.get("issues")` (e.g., `/issue/42` or `/issues?label=bug`) | Restores saved `/pull/<n>` or `/stack/<n>`, **but hijacks any saved `/pulls` or `/pulls?...` to `/pull/<top>`** (`main-tabs.js` `onList` check) | Restores last `/view/...` path and tree scroll | Always lands on newest commit (never remembers destination) |
| **Re-clicking already-active tab** | No-op (`main-tabs.js` `if (panelId === activeNavPanelId) return;`, and pre-load guard in `app.js:initNavTabs`) | No-op (same guards) | No-op (Home `0` or `.header-path` resets to `/view/`) | No-op |
| **In-page return to overview / parent** | None on `/issue/<n>` (no `.view-header-eyebrow`, no `↑` / `U`, no breadcrumb) | None on `/pull/<n>` or `/stack/<n>` (no `.view-header-eyebrow`, no `↑` / `U`, no breadcrumb) | `.view-header-eyebrow` with `[↑]` (`U`) and clickable ancestor crumbs | None (no `/commits` overview route) |
| **Sidebar overview affordance** | None | None for `/pulls` (`Stack Overview` row exists per stack group) | `.header-path` Home link at top of nav | None |
| **Click item in sidebar list** | Pushes `/issue/<n>`, marks row `.selected` (`aria-selected="true"`, no `aria-current`) | Pushes `/pull/<n>` or `/stack/<n>`, marks row `.selected` (`aria-current="page"`, `aria-selected`) | Pushes `/view/<path>`, marks row selected | Pushes `/commit/<sha>`, marks row selected |
| **Click item in overview page** | Opens `/issue/<n>` via `mb.navigation.openRoute`; sidebar highlights row only if already in current filter, **does not scroll or switch filter** | Opens `/pull/<n>` via `activeSession.controller.activate` (or `openRoute`); sidebar highlights, opens closed stack, scrolls into view, and switches filter if needed (`readSought`) | Opens file or subfolder; tree expands, selects, and scrolls into view | N/A |
| **Browser Back and Forward** | `popstate` restores `/issues[?...]` (including query params) and `/issue/<n>`; sidebar marks row or clears highlight on `/issues` | `popstate` restores `/pulls[?...]` and `/pull/<n>`/`/stack/<n>`, except initial `Files → Pulls` leaves no `/pulls` entry because `landOnTop` replaced it | Restores exact file or folder and view | Restores exact commit |
| **Direct URL visit or reload** | SSR activates `Issues` tab; `/issues` mounts standalone controller then hands off to sidebar controller; pre-`shell-tools` active-tab click ignored | SSR activates `Pulls` tab; `/pulls` mounts standalone session then hands off to sidebar session; pre-`shell-tools` active-tab click ignored | SSR activates `Files` tab | SSR activates `Commits` tab |
| **Tab keyboard shortcuts (`F`/`P`/`I`/`H`)** | `I` switches to Issues (opening `/issues` on first visit) and focuses roving `.github-issues-row`; when active, moves focus only. Sidebar filter chips lack `1`–`9` numbers. `J`/`K`/arrows move focus only (Enter opens) | `P` switches to Pulls (opening `/pull/<top>` on first visit) and focuses roving `.github-pulls-row`; when active, moves focus only. Sidebar filter chips carry `1`–`9` numbers. `J`/`K`/arrows move focus and open row (replacing history) | `F` switches to Files and focuses roving tree row; `1`–`9` on filter controls; `U` goes to parent folder | `H` switches to Commits and focuses newest commit row |
| **Sidebar highlight when on overview** | No issue row highlighted (`setCurrent(null)`) | No PR or stack row highlighted (`setCurrent(null)`) | No file row highlighted on `/view/` | N/A |

### Concrete Gaps and Bugs Found in Code

1. **Obsolete `Pulls` auto-redirect hides `/pulls` and breaks saved filtered lists.** In
   `src/metabrowser/static/main-tabs.js` (`openMainTab`), `onList` matches any saved or
   default `/pulls` or `/pulls?...` address and replaces it with
   `MetabrowserPullsNav.landingHref()` (`topPull()` in `pulls-panel.js`). When the list
   has not finished loading yet, `openMainTab` tags the history entry
   `{ pullsLanding: true }`, and `pulls-panel.js:landOnTop` immediately replaces
   `/pulls` with `/pull/<top>` on the first paint that contains a row.
   On any repository with open pull requests, clicking the `Pulls` tab never lands on
   `/pulls`, and even visiting `/pulls?author=ada` via Overview or Pulse, switching to
   `Files`, and switching back to `Pulls` discards the filtered list in favor of
   `/pull/<top>`.

2. **Active-tab re-click is blocked in both the deferred controller and eager
   `app.js`.** `main-tabs.js:openMainTab` returns immediately when
   `panelId === activeNavPanelId`. Before `main-tabs.js` loads (such as right after a
   direct load of `/issue/42` or `/pull/42`, where the server already rendered `.active`
   on that tab button), `app.js:initNavTabs` checks
   `if (!button.classList.contains("active"))`, so early clicks on the active `Issues`
   or `Pulls` tab do not even trigger `ensureAsset("main-tabs")`.

3. **Detail pages have no eyebrow, breadcrumb, or `U` Up target.** `/pulls` and
   `/issues` mount `mb.mountViewHeaderFrame` with `.view-header-eyebrow`
   (`--pane-header-row-height`, aligned to `.app-header`’s bottom rule across the
   divider), while `/issue/<n>` (`issue-page.js`), `/pull/<n>` (`pull-page.js`), and
   `/stack/<n>` (`stack-page.js`) start directly with `.github-pull-header`
   (`page-header`) and render no eyebrow.
   Switching between `/issues` and `/issue/<n>` (or `/pulls` and `/pull/<n>`) makes the
   top divider rule vanish and shifts the `h1` title vertically, and leaves a reader
   with the sidebar hidden (the Backslash key) with no on-page control back to the
   overview list. In `shell-keymap.js`, `headerParent()` looks only inside `.file-header`
   for `.folder-up[data-nav-dir]`, so `U` is dead on every GitHub detail page.

4. **Sidebar state toggles clobber filtered overview URLs and desync the main pane.** In
   both `src/metabrowser/static/issues-nav.js` (`filterChanged`) and
   `src/metabrowser/static/pulls-nav.js` (`filterChanged`), clicking `Open`, `Closed`,
   or `All` in the sidebar toolbar while on `/issues?...` or `/pulls?...` pushes a bare
   `/issues?state=<state>` or `/pulls?state=<state>`, stripping `?q=`, `?author=`,
   `?label=`, `?sort=`, `?order=`, and `?density=`. Because `issues-page.js` (when
   `filteredController !== null`) and `pulls-page.js` (when
   `filteredPulls.snapshot() !== null`) ignore `baseController` filter changes in
   `syncChrome()`, the browser URL changes to `/issues?state=closed` while the main pane
   continues displaying the old Open filtered results.

5. **Issues sidebar lacks reveal, ARIA, shortcut, and `home()` parity with Pulls.**
   - `issues-panel.js:setCurrent(number)` ignores `options` (`preserveScroll`, `again`),
     never scrolls the selected row into view, never updates `focusedIndex` to match the
     selected issue, and never switches `Open`, `Closed`, or `All` when an issue opened
     from Quick Search, `/issues?state=closed`, or a link sits outside the active
     sidebar filter.
   - `issues-panel.js` sets `aria-selected` without `aria-current="page"` (whereas
     `pulls-panel.js` sets `aria-current="page"` on the shown item).
   - `issues-panel.js` does not attach `mb.shortcuts.attach(..., { numbered: true })` to
     its sidebar `Open`, `Closed`, and `All` chips (whereas `pulls-panel.js` does).
   - `issues-nav.js:home()` resets the filter to `"open"` but `issues-panel.js` exposes
     no `home()` handler to reset `focusedIndex` back to row 0.
   - Quick Search `openIssue` in `app.js` calls `window.MetabrowserMainTabs?.openRoute`
     and returns `{ status: "cancelled" }` if `mainTabs` has not finished loading,
     whereas `openQuickSearchPull` awaits `loadPullPageHost()`.

6. **Overview page chrome and loading-state discrepancies.**
   - In `issues-page.js` (`renderEmpty`), when
     `model.state === "pending" || model.refreshing`, the page writes the literal
     sentence `"Fetching issues…"` into `.mb-object-empty`, violating the design-system
     rule
     [Loading States Are Shapes, Not Sentences](../../../design-system.md#loading-states-are-shapes-not-sentences).
     `pulls-page.js` relies on `object-list.js`’s delayed skeleton during `"pending"`
     and prints empty text only once a state is known.
   - Title casing differs between `/pulls` (`"Pull Requests"` in `pulls-page.js` vs.
     `"Pull requests"` in `page-labels.js` and `ariaLabel`).
   - On `/pulls` and `/issues`, the eyebrow renders
     `<span class="file-header-path">owner/repo</span>` as plain non-interactive text,
     while `docs/design-system.md`
     ([Where It Appears](../../../design-system.md#where-it-appears)) still contains a
     stale sentence stating that `/pulls` has no header to hold `View on GitHub`.
   - Wide-row age formatting differs slightly: `/issues` prefixes `"opened "` or
     `"closed "` (`github-age-verb`), while `/pulls` renders bare `updated_at`.

7. **Broken `/issue/<n>` page labels and missing macOS history icons.**
   - `src/metabrowser/static/page-labels.js` looks for
     `:scope > .issue-page-host .github-pull-title, :scope > .github-issue .github-pull-title`,
     but `issue-route.js` and `issue-page.js` actually mount
     `#preview-pane > .content-body.issue-host.github-pull.github-issue-page`. As a
     result, `committed` is always `false` on `/issue/<n>`, so the page never publishes
     its real issue title or state icon over the native navigation bridge.
   - `page-labels.js` uses `icon: "list"` for `/pulls` instead of `"gitPullRequest"`
     (while `/issues` uses `"circleDot"`).
   - `apps/macos/Sources/Metabrowser/BrowserWindowController.swift` (`historyFallback`
     and `historyIcon`) handles `pull`, `stack`, `commit`, and `view`, but has no
     fallback cases for `pulls`, `issues`, or `issue` and no SF Symbol mappings for
     `circleDot`, `circleCheck`, or `circleSlash` (all issue entries fall back to a
     generic `"document"` glyph in native Back and Forward menus).

## Design

### Approach

Unify `Pulls` and `Issues` around one symmetric **overview-first,
active-tab-to-overview, eyebrow-breadcrumb** navigation model that fits Metabrowser’s
existing tab bar, view headers, and keymap without adding clutter or new control
families:

1. **Both tabs open on their overview page by default.** Visiting `Pulls` or `Issues`
   for the first time (or after Home `0`) opens `/pulls` or `/issues`, matching how
   `Files` opens `/view/` (Folder Overview).
   Retire `landOnTop` and `pullsLanding` completely while preserving idle background
   metadata prefetching in `pulls-panel.js`.
2. **Cross-tab switches restore your place; re-clicking the active tab returns to
   Overview.** Switching `Issues (/issue/42) → Files (/view/src/app.py) → Issues`
   restores `/issue/42` so cross-referencing code against an issue or pull request never
   loses your place. Clicking the already-active `Issues` or `Pulls` tab pops directly to
   the tab’s overview page (`/issues` or `/pulls`), matching standard macOS and web
   tab-bar muscle memory.
3. **Every GitHub detail page carries a shared `.view-header-eyebrow` breadcrumb and `↑`
   (`U`) Up control.** `/issue/<n>`, `/pull/<n>`, and `/stack/<n>` display the exact
   `--pane-header-row-height` eyebrow used by `/view/`, `/pulls`, and `/issues`, aligned
   with `.app-header`’s bottom rule across the divider: `[↑] owner/repo / Issues /` on
   `/issue/<n>` and `[↑] owner/repo / Pull requests /` on `/pull/<n>` and `/stack/<n>`.
   Both `↑` and the list crumb open `/issues` or `/pulls` in place (preserving standard
   link semantics for modified and middle clicks), and `U` (`header.parent`) activates
   `↑` from the keyboard with its Shift-reveal badge.
4. **One state invariant across URL, overview page, and sidebar.** Whenever `/pulls` or
   `/issues` holds the main pane, `url.state === page.state === sidebar.state`, and
   changing `Open`, `Closed`, or `All` from either the sidebar toolbar or the main-pane
   tabs preserves active `?q=`, facet, sort, and `?density=` query parameters.

#### Rationale for Cross-Tab Restore Plus Active-Tab Return

Three navigation policies were compared for switching back to `Pulls` or `Issues` from
another tab after viewing an item:

- **Option A (Recommended): Restore last destination on cross-tab switch; re-clicking
  the active tab returns to Overview.** Preserves the primary multi-tab workflow
  (reading an issue or pull request, checking a source file in `Files` or a commit in
  `Commits`, and returning to that exact issue or pull request tab), while making the
  overview page always one click away on the active tab or in the detail header’s
  eyebrow (`↑` / `U`). Matches `Files`’s destination retention and Apple HIG’s
  active-tab-to-root convention.
- **Option B (Rejected): Always open Overview on every tab switch (Commits-style).**
  Guarantees any click on `Issues` or `Pulls` lands on `/issues` or `/pulls`, but
  destroys context every time a reader switches to `Files` to check a file mentioned in
  a pull request or issue.
- **Option C (Rejected): Auto-open top item on first visit (`landOnTop` on both tabs).**
  Hides both search-and-filter overview pages behind an extra navigation step and
  creates racy behavior depending on whether idle prefetch finished before the first tab
  click.

### Symmetric Navigation State Machine

Every trigger below behaves identically across `Pulls` (`/pulls`, `/pull/<n>`,
`/stack/<n>`) and `Issues` (`/issues`, `/issue/<n>`):

| Trigger | Current State | Target Behavior (Pulls and Issues) | History Action | Sidebar and Focus |
| --- | --- | --- | --- | --- |
| **1. Click inactive tab (first visit or after Home `0`)** | No saved destination for target tab | Open `/pulls` or `/issues` (or `?state=<sidebarFilter>` if the sidebar filter is non-default) | `pushState` | Tab activates; no item row highlighted; main pane scrolls to top |
| **2. Click inactive tab (returning)** | Saved destination is detail (`/pull/<n>`, `/stack/<n>`, `/issue/<n>`) or overview (`/pulls[?...]`, `/issues[?...]`) | Restore exact saved destination including query params and sub-tab; **never** redirect `/pulls[?...]` to `topPull()` | `pushState` | Tab activates; saved sidebar scroll preserved (`preserveScroll: true`); detail item marked if detail page |
| **3. Re-click already-active tab on a detail page** | Active tab on `/pull/<n>[/...]`, `/stack/<n>[/...]`, or `/issue/<n>` | Flush current detail page state and open overview matching sidebar state (`/pulls[?state=...]` or `/issues[?state=...]`) | `pushState` | Item row highlight clears (`setCurrent(null)`); sidebar scroll kept; main pane scrolls to top |
| **4. Re-click already-active tab on a filtered or non-default overview** | On `/pulls?...` or `/issues?...` with active search, facet, custom sort, or non-default `state` | Reset to clean default overview (`/pulls` or `/issues`, preserving `density` preference in query if compact or resetting to default; see [Open Questions](#open-questions)) and scroll main pane to top | `pushState` (when URL changes) | Sidebar filter syncs to `open`; no item row highlighted |
| **5. Re-click already-active tab on clean default overview** | Already on `/pulls` or `/issues` with default query | Scroll `#preview-pane` to top (`scrollTop = 0`); no refetch or remount | None | Unchanged |
| **6. Click eyebrow `↑` or `Pull requests` / `Issues` crumb** | On `/pull/<n>[/...]`, `/stack/<n>[/...]`, or `/issue/<n>` | Open overview matching sidebar state (`/pulls[?state=...]` or `/issues[?state=...]`); modified or middle click on the `<a href>` crumb opens in a new tab | `pushState` | Item highlight clears; main pane scrolls to top |
| **7. Press `U` (`header.parent`)** | On `/pull/<n>[/...]`, `/stack/<n>[/...]`, or `/issue/<n>` outside text inputs | Runs the eyebrow `↑` action (same as trigger 6) | `pushState` | Same as trigger 6 |
| **8. Press `P` or `I` keyboard shortcut** | Inactive tab: switches to tab (same as triggers 1–2) and focuses roving sidebar row. Already-active tab: keeps current page and moves focus to the roving sidebar row so `P` then `↓` or `I` then `↓` walks the list without leaving the current item (see [Open Questions](#open-questions)) | Symmetric across `P` and `I` | `pushState` only when switching from another tab | Focus moves to roving row (or tab button while list has no rows) |
| **9. Click item in sidebar list** | On overview or another item | Opens `/pull/<n>`, `/stack/<n>`, or `/issue/<n>` | `pushState` | Selected row gets `.selected` and `aria-current="page"` |
| **10. Click item in overview wide-row list** | On `/pulls[?...]` or `/issues[?...]` | Opens `/pull/<n>` or `/issue/<n>` | `pushState` | Focus stays in main pane; sidebar marks row, expands closed stack (Pulls), switches filter if out-of-filter, and scrolls row into view |
| **11. Browser Back and Forward, macOS swipe, `⌘[`/`⌘]`, `⌘←`/`⌘→`, `[`/`]`** | Any history sequence (for example `/view/` → `/pulls?label=bug` → `/pull/42` → `/pulls`) | Restores exact pathname, search query, and fragment; activates owning tab; reveals detail item or clears row highlight on overview | Native `popstate` | Subtle macOS `#preview-pane` history transition (`BrowserWindowController.swift`); accurate title-bar label and history icon |
| **12. Direct URL load or reload** | `/pulls[?...]`, `/issues[?...]`, `/pull/<n>`, `/stack/<n>`, or `/issue/<n>` | SSR marks owning tab active; standalone list session hands off to sidebar controller with zero flicker; early click on active tab loads `main-tabs` and runs trigger 3/4/5 | Direct load | No duplicate history entries or redundant fetches |
| **13. Home (`.header-path` click or `0`)** | From any tab or page | Clears `mainTabDestinations` and `navPanelScroll`; resets Files, Pulls, and Issues panels (filter → `open`, stacks expanded, files collapsed, roving focus → row 0); opens `/view/` | `pushState("/view/")` | Next visit to `Pulls` or `Issues` lands on `/pulls` or `/issues` |
| **14. Overview, Pulse, Activity, or localized GitHub link to `/pulls` or `/issues`** | From Files Overview KPIs, Pulse velocity cards, or rendered Markdown | `openRoute("/pulls")` or `openRoute("/issues")` activates tab and opens overview page | `pushState` | Clears item highlight in sidebar |
| **15. Source-qualified `/tree/...` route** | Viewing `/tree/branch/<name>/...` or `/tree/rev/<oid>/...` | Clicking `Pulls` or `Issues` assigns `/pulls` or `/issues` (`main-tabs.js:land`) | Full navigation | Leaves explicit revision source cleanly onto overview |

### In-Page Eyebrow Breadcrumb and Parent Navigation (`U`)

Reuse `.view-header-eyebrow`, `.icon-btn.folder-up`, `.parent-nav-arrow`,
`.folder-crumb`, and `.folder-crumb-sep` from `src/metabrowser/static/styles.css` rather
than inventing a new back-button style:

```text
On /pulls and /issues (overview pages):
+------------------------------------------------------------------------------+
| owner/repo                                                                   |  --pane-header-row-height
+------------------------------------------------------------------------------+
| [icon] Pull requests  [GitHub | v]                                           |
| OPEN 3   CLOSED 28   ALL 31                                                  |
+------------------------------------------------------------------------------+

On /pull/<n>, /stack/<n>, and /issue/<n> (detail pages):
+------------------------------------------------------------------------------+
| [↑] owner/repo / Pull requests /      (or: [↑] owner/repo / Issues /)        |  --pane-header-row-height
+------------------------------------------------------------------------------+
| [icon] Title #42  [GitHub | v]                                               |
| [Open] [Ready to merge] Opened 2d ago · Browse code             [⧉ 2/4]     |
```

Design rules for the eyebrow:

- **One top-bar rule across the window.** Every page across Files, Pulls, and Issues now
  begins with a `--pane-header-row-height` eyebrow whose `1px solid var(--border)` rule
  lines up with `.app-header`’s bottom rule across the divider.
  Moving from `/issues` to `/issue/<n>` or `/pulls` to `/pull/<n>` keeps the top bar and
  title baseline aligned.
- **Frame-0 layout stability on cold loads.** The eyebrow depends only on the route kind
  (`pull`, `stack`, or `issue`) and `window.METABROWSER_REPOSITORY_CONTEXT`, both known
  synchronously before any `/api/plugin/github/*` fetch returns.
  It renders outside `.github-pull-cold`’s opacity hold so it paints on frame 0 and
  never shifts the header or tab bar when the record lands.
- **Real links for crumbs.** `owner/repo` links to `/view/`
  (`<a class="folder-crumb" href="/view/">`), and `Pull requests` / `Issues` links to
  `/pulls` or `/issues` (adjusted for the sidebar’s active state on plain click via
  `mb.navigation.openRoute`, while preserving native modified-click and context-menu
  behavior). When `METABROWSER_REPOSITORY_CONTEXT` is absent, the eyebrow omits
  `owner/repo /` and shows `[↑] Pull requests /` or `[↑] Issues /`.
- **Unified `U` (`header.parent`) shortcut.** The leading `[↑]` button reuses the
  shell’s shared `.icon-btn.folder-up` arrow primitive (so if `plan-optical.md` Q3
  migrates `.folder-up` from text `↑` to a Lucide `arrow-up` SVG, detail eyebrows stay
  identical without hardcoding `"↑"`), carries `data-nav-route="/pulls"` or
  `data-nav-route="/issues"`, tooltip `"Open Pull requests"` or `"Open Issues"`, and
  `aria-label` matching the tooltip.
  `shell-keymap.js:headerParent()` recognizes both `.folder-up[data-nav-dir]` (files and
  folders) and `.folder-up[data-nav-route]` (PR, stack, and issue pages), attaching the
  existing `header.parent` (`U`) command and its Shift-reveal badge with zero new
  reserved keys and zero keymap collisions.
  On non-retained direct loads (where `issue-route.js` and `pull-route.js` call
  `shell.renderNode(host, claim)` before `await view.render(host, ...)` populates
  `host`), `endPreviewNavigation` in `app.js` calls `shellKeymap?.syncPane()` once
  `view.render()` settles so `U` attaches on direct URL loads as well as retained
  navigations.
- **Sticky scroll header stays intact.** `.github-sticky-slot` sits directly below the
  eyebrow inside `#preview-pane`, so scrolling past `.github-pull-header` still docks
  the condensed sticky bar cleanly at the top of `#preview-pane`.

### Sidebar Selection Highlight and Chrome Discipline

- **On `/pulls` or `/issues` (overview page):** Every item row in `#tab-pulls` and
  `#tab-issues` clears `.selected`, `aria-current`, and `aria-selected="true"`
  (`setCurrent(null)`). The active `Pulls` or `Issues` tab in `.nav-tab-bar` indicates
  the active section, matching how `Files` shows no highlighted file row while `/view/`
  (Folder Overview) is displayed.
- **On `/pull/<n>`, `/stack/<n>`, or `/issue/<n>` (detail page):** The corresponding row
  in `#tab-pulls` or `#tab-issues` carries `.selected` (`--highlight-bg` and a 2 px
  `--highlight-bar`) and `aria-current="page"`.
- **No extra sidebar overview row by default (open for confirmation).** Adding a pinned
  `All pull requests` / `All issues` row at the top of the sidebar would add a fourth
  stacked chrome band under `.nav-tab-bar`, `Show [Open | Closed | All]`, and the
  `.nav-metadata` total line.
  Relying on active-tab re-click plus the detail-page eyebrow keeps sidebar density high
  and matches `Files`. Because a pinned top row (analogous to `Stack Overview` inside
  stack groups) is a plausible alternative for readers who want an explicit highlighted
  row in the sidebar while on the overview page, it is listed in
  [Open Questions](#open-questions) for confirmation before implementation.
- **Active-tab tooltip when on a detail page.** While the active `Pulls` or `Issues` tab
  is showing a detail page (`/pull/<n>`, `/stack/<n>`, or `/issue/<n>`), set
  `data-tip-text` on that tab button to `"Show all pull requests"` or
  `"Show all issues"` (clearing it when already on the overview page or inactive),
  following
  [Tooltips Add Information](../../../design-system.md#tooltips-add-information).

### Filter, Search, and Density Synchronization

Define one clean contract between the sidebar (`Open`, `Closed`, `All`) and the overview
page (`Open`, `Closed`, `All`, substate, `?q=`, facets, sort, order, density):

1. **Overview page visible (`/pulls[?...]` or `/issues[?...]`):**
   - `url.state === page.state === sidebar.state` always holds.
   - Toggling `Open`, `Closed`, or `All` in the **main-pane** `.view-header-tabs`
     updates `pageQuery.state`, clears incompatible `substate`, pushes the updated URL
     via `formatListPageHref` (preserving `?q=`, facets, sort, and `?density=`), and
     syncs the sidebar controller’s `state` with `{ fromAddress: true }` so the sidebar
     chip matches without double-pushing history.
   - Toggling `Open`, `Closed`, or `All` in the **sidebar** toolbar while `/pulls` or
     `/issues` is mounted delegates state transitions through the active overview page’s
     query updater (when mounted) instead of pushing bare `/pulls?state=<state>` or
     `/issues?state=<state>`. Active `?q=`, facets, sort, and `?density=` stay intact,
     and the URL, sidebar, and main pane remain synchronized.
2. **Detail page visible (`/pull/<n>`, `/stack/<n>`, or `/issue/<n>`):**
   - Toggling `Open`, `Closed`, or `All` in the sidebar filters only the sidebar browse
     list; the detail URL does not change.
   - Returning to the overview page via active-tab click, eyebrow `↑`, `U`, or
     breadcrumb opens `/pulls[?state=<sidebarState>]` or
     `/issues[?state=<sidebarState>]` so the overview page opens on the state the
     sidebar is already showing.
3. **Browser Back and Forward across overview queries:**
   - Stepping between `/issues?label=bug` and `/issues?state=closed&label=bug` fires
     `popstate`, updates `issues-page.js`
     (`applyIssuesQuery(..., { fromAddress: true })`), and updates the sidebar filter to
     match `state` without pushing a new entry.

### Overview Chrome, Counterpart, and Edge-Case Parity

- **`View on GitHub` counterpart parity:** Both `/pulls`
  (`https://github.com/<o>/<r>/pulls`) and `/issues`
  (`https://github.com/<o>/<r>/issues`) already mount `mb.mountCounterpart` in
  `.view-header-end`. Remove the stale sentence in `docs/design-system.md` claiming
  `/pulls` has no header for the button.
- **Loading shapes, not sentences:** Update `issues-page.js` (`renderEmpty`) so a
  pending load with zero rows renders no `"Fetching issues…"` text and lets
  `object-list.js` paint the standard delayed skeleton, matching `pulls-page.js`.
- **Consistent title casing:** Standardize the `/pulls` header title, `ariaLabel`,
  breadcrumb label, and `page-labels.js` label on `"Pull requests"` (sentence case,
  matching `docs/design-system.md` and
  `docs/project/architecture/arch-plugin-github-interface.md`), or keep
  `"Pull Requests"` consistently across all four (see
  [Open Questions](#open-questions)).
- **Non-GitHub plain folders:** SSR omits both `Pulls` and `Issues` tabs and scripts
  (zero eager startup bytes).
  Direct visits to `/pulls` or `/issues` display the non-GitHub empty state
  (`"This server serves no GitHub repository."`) with no `gh` invocation.
- **Repositories with Issues disabled (`has_issues_enabled: false`):** Cached disabled
  status omits the `Issues` tab at SSR; cold discovery removes the tab via
  `removeNavPanel("issues")` and falls back to `Files` if `Issues` was active.
  Direct visits to `/issues` or `/issue/<n>` display
  `"Issues are disabled for this repository."`.
- **Offline, cold-cache, and empty repositories:** `GET /api/plugin/github/pulls` and
  `GET /api/plugin/github/issues` stay strictly offline.
  Cached rows render immediately on overview return; cold offline repositories show the
  shared operational status notice and truthful empty state (`"No open pull requests."`
  / `"No open issues."` only when the saved catalog is known empty).

### Browser History and macOS Native App Alignment

- **Symmetric Back and Forward history stacks:** Because `Files → Pulls → /pull/42` now
  pushes `/pulls` and then `/pull/42` (no silent `replaceState` eating `/pulls`),
  browser Back and Forward, macOS AppKit fluid trackpad swipe, title-bar `<`/`>`,
  `⌘[`/`⌘]`, `⌘←`/`⌘→`, and `[`/`]` traverse cleanly between `/pulls` and `/pull/42`,
  identical to `/issues` and `/issue/42`.
- **Fix `page-labels.js` selectors and icons:**
  - Match the actual mounted issue host selector
    `:scope > .issue-host .github-pull-title, :scope > .github-issue-page .github-pull-title`
    and observe `.issue-host, .github-issue-page` in the `MutationObserver` so
    `/issue/<n>` publishes `committed: true`, the real issue title, `#N` context, and
    its state icon (`circleDot`, `circleCheck`, or `circleSlash`).
  - Publish `icon: "gitPullRequest"` for `/pulls` (symmetric with `icon: "circleDot"`
    for `/issues`) and include active filter context when a non-default state or search
    query is present (for example, `"Closed"` or `"Open · Search"`).
- **Complete macOS history fallbacks and SF Symbols (`BrowserWindowController.swift`):**
  - Extend `historyFallback(_:)` to handle `"pulls"`
    (`("Pull requests", "gitPullRequest")`), `"issues"` (`("Issues", "circleDot")`), and
    `"issue"` (`("Issue #\(value)", "circleDot")`).
  - Extend `historyIcon(_:)` to map `"circleDot"` (`"circle.inset.filled"` or
    `"smallcircle.filled.circle"`), `"circleCheck"` (`"checkmark.circle"`), and
    `"circleSlash"` (`"circle.slash"`).

### Components

| File | Responsibility and Changes | Loading Tier |
| --- | --- | --- |
| `src/metabrowser/static/main-tabs.js` | Remove `onList` / `landingHref` / `pullsLanding` hijack in `openMainTab`; support active-tab re-click (`{ fromClick: true }`) returning from detail pages to `/pulls[?state=...]` or `/issues[?state=...]`, resetting filtered/non-default overview to default overview, and scrolling `#preview-pane` to top when already on clean overview; update active-tab `data-tip-text` cue; flush active issue or pull page via `deps.flushPage()` | Deferred (`shell-tools`) |
| `src/metabrowser/static/app.js` | In `initNavTabs()`, pass `{ fromClick: true }` and allow early click on active `pulls`/`issues` tabs to load `main-tabs`; replace `flushPull` with `flushPage` covering both hosts; make Quick Search `openIssue` await `loadIssuePageHost()` when `mainTabs` is not yet attached (matching `openQuickSearchPull`) | Eager (net byte reduction) |
| `src/metabrowser/static/pulls-nav.js` | Remove `landing` / `landingHref`; add `currentFilter()` and `onFilterSelected` / list-page sync hook so sidebar state changes preserve overview query params when `/pulls` is mounted | Deferred (`shell-tools`) |
| `src/metabrowser/static/issues-nav.js` | Add `currentFilter()`, `home()` delegation to `handle.home()`, and list-page sync hook matching `pulls-nav.js` (`setCurrent` already forwards `{ preserveScroll, again }`) | Deferred (`shell-tools`) |
| `src/metabrowser/static/shell-keymap.js` and `src/metabrowser/static/app.js` | Generalize `headerParent()` to recognize `.view-header-eyebrow > .folder-up[data-nav-route]` on `.pull-request-host`, `.pull-stack-host`, and `.issue-host`, dispatching through `shell.openRoute`; sync `shellKeymap?.syncPane()` in `endPreviewNavigation` so `U` attaches on non-retained direct loads; update `header.parent` Help copy | Deferred (`shell-tools`) / Eager |
| `src/metabrowser/static/page-labels.js` | Fix `/issue/<n>` host selector (`.issue-host`, `.github-issue-page`) and `MutationObserver` filter; switch `/pulls` icon from `"list"` to `"gitPullRequest"` | Deferred (`shell-tools`) |
| `src/metabrowser/builtin_plugins/github/pulls-panel.js` | Remove `landOnTop()` auto-navigation and `landing` dep while keeping `topPull()` as a private idle-prefetch target in `warmAhead()`; expose `currentFilter()` | On demand |
| `src/metabrowser/builtin_plugins/github/issues-panel.js` | Implement full `setCurrent(number, options)` reveal (scroll into view respecting `preserveScroll` and `again`, update `focusedIndex`, switch sidebar filter when an opened issue sits outside the active filter via single-issue catalog lookup), add `aria-current="page"`, attach numbered shortcuts (`mb.shortcuts.attach`) to sidebar `Open`/`Closed`/`All` chips, and expose `home()` resetting `focusedIndex` and filter | On demand |
| `src/metabrowser/builtin_plugins/github/pulls-page.js` and `issues-page.js` | Wire overview page `applyStateFromSidebar(state)` so sidebar state toggles preserve active `?q=`/facets/`?density=`; make eyebrow `owner/repo` a clickable `.folder-crumb` to `/view/`; remove `"Fetching issues…"` sentence in `issues-page.js:renderEmpty` in favor of delayed skeleton; align `/pulls` title casing | On demand |
| `src/metabrowser/builtin_plugins/github/github-ui.js`, `issue-page.js`, `pull-page.js`, and `stack-page.js` | Add shared `detailEyebrow({ entity, repoName, overviewHref, mb, onOpenRoute })` helper rendering `.view-header-eyebrow` with `[↑]` (`data-nav-route`), `owner/repo`, and `Issues` or `Pull requests` crumb; mount as first child of `.issue-host`, `.pull-request-host`, and `.pull-stack-host` outside `.github-pull-cold` | On demand |
| `src/metabrowser/builtin_plugins/github/styles.css` | Style `.github-detail-eyebrow` cleanly with existing `.view-header-eyebrow` tokens (`--pane-header-row-height`, `--reading-inset` centering when sidebar is hidden) and verify sticky bar stacking | On demand |
| `apps/macos/Sources/Metabrowser/BrowserWindowController.swift` | Add `pulls`, `issues`, and `issue` cases in `historyFallback(_:)` and `circleDot`, `circleCheck`, `circleSlash` SF Symbols in `historyIcon(_:)` | Native macOS app |

No changes are required in `src/metabrowser/server.py` or
`src/metabrowser/counterpart.py`: SSR already renders `/pulls`, `/issues`, `/pull/<n>`,
`/stack/<n>`, and `/issue/<n>` with the owning tab active, and `counterpart.py` already
maps `/pulls` → `pulls`, `/issues` → `issues`, and `/issue/<n>` → `issues/<n>`.

### API Changes

- **HTTP routes:** None added or changed.
  All existing routes under `/api/plugin/github/*`, `/pulls`, `/issues`, `/pull/<n>`,
  `/stack/<n>`, and `/issue/<n>` keep their wire contracts.
- **Internal shell contracts (updated together in one commit):**
  - `MetabrowserMainTabs.open(panelId, { fromClick?: boolean })` distinguishes pointer
    tab clicks from `P`/`I` focus shortcuts (see [Open Questions](#open-questions), item
    2).
  - `MetabrowserPullsNav` and `MetabrowserIssuesNav` drop `landingHref()` and add
    `overviewHref()` (returning `/pulls[?state=<filter>]` or `/issues[?state=<filter>]`)
    and `syncListState(state)` coordination with mounted overview pages.
  - `MetabrowserPublicShellKeymapShell` adds `openRoute(href)` for `header.parent` (`U`)
    on `data-nav-route` eyebrows.
- **`PLUGIN_SDK_VERSION`:** No bump required; third-party plugin contracts are
  unchanged.

## Implementation Plan

### Phase 1: Symmetric Overview Navigation, Active-Tab Return, and Detail Eyebrows (`mb-g06n`)

- [x] Retire `landOnTop()`, `pullsLanding`, and `landingHref()` across
  `src/metabrowser/static/main-tabs.js`, `src/metabrowser/static/pulls-nav.js`, and
  `src/metabrowser/builtin_plugins/github/pulls-panel.js` while retaining `topPull()`
  for hidden idle metadata warming (`warmAhead()`).
- [x] Implement active-tab-to-overview navigation in `main-tabs.js:openMainTab` (detail
  page → overview matching sidebar state; filtered or non-default overview → default
  overview; clean overview → scroll `#preview-pane` to top without pushing history), add
  the active-tab tooltip cue when on a detail page, and update `app.js:initNavTabs` so
  early clicks before `shell-tools` loads trigger the same flow.
- [x] Fix sidebar and main-pane filter synchronization across `pulls-nav.js`,
  `issues-nav.js`, `pulls-page.js`, and `issues-page.js` so toggling `Open`, `Closed`,
  or `All` from either surface preserves `?q=`, facets, sort, and `?density=` and keeps
  `url.state === page.state === sidebar.state`.
- [x] Add shared `detailEyebrow` in `builtin_plugins/github/github-ui.js` (reusing the
  shell’s `.folder-up` arrow primitive) and mount `.view-header-eyebrow`
  (`[↑] owner/repo / Pull requests /` and `[↑] owner/repo / Issues /`) on
  `pull-page.js`, `stack-page.js`, and `issue-page.js` (outside `.github-pull-cold`),
  wire `U` (`header.parent`) via `data-nav-route` in `shell-keymap.js`, call
  `shellKeymap?.syncPane()` in `app.js:endPreviewNavigation` so `U` attaches on
  non-retained direct detail loads (pinned by a non-retained assertion in
  `tests/dom/key-reveal-session.js`), and make `owner/repo` on `/pulls` and `/issues`
  link to `/view/`.
- [x] Remove the `"Fetching issues…"` sentence in `issues-page.js:renderEmpty` so
  pending loads show the delayed skeleton matching `pulls-page.js`, and align `/pulls`
  title casing.
- [x] Update existing tests that assert `landOnTop` (`nav-reveal-session.js`,
  `folder-home-chrome.mjs`, `tab-switching-and-list-parity-chrome.mjs`,
  `pulls-nav-session.js`, `github-pulls-panel-session.js`) and header geometry
  (`github-pull-header-chrome.mjs`), add full symmetric Pulls and Issues overview
  navigation coverage in browserless sessions, goldens, and headless Chrome, and update
  `docs/design-system.md`, `docs/project/architecture/arch-plugin-github-interface.md`,
  `docs/project/architecture/arch-parity-registry.md`,
  `docs/reference-keyboard-shortcuts.md`, and `docs/reference-plugin-github.md`.

### Phase 2: Issues Sidebar Reveal Parity and macOS History Polish (`mb-g06n`)

- [x] Upgrade `builtin_plugins/github/issues-panel.js` to reach full reveal and keyboard
  parity with `pulls-panel.js`: scroll revealed rows into view (`preserveScroll` and
  `again`), update `focusedIndex`, switch `Open`/`Closed`/`All` when opening an issue
  outside the active filter, set `aria-current="page"` on the active row, attach
  numbered shortcuts (`1`–`9`) to the sidebar filter chips, and add `home()` resetting
  `focusedIndex` to 0.
- [x] Align Quick Search `openIssue` in `src/metabrowser/static/app.js` with
  `openQuickSearchPull` so selecting an issue before `mainTabs` attaches awaits
  `loadIssuePageHost()`.
- [x] Fix `/issue/<n>` header selectors (`.issue-host`, `.github-issue-page`) and
  `/pulls` icon (`"gitPullRequest"`) in `src/metabrowser/static/page-labels.js`, and add
  `pulls`, `issues`, `issue` fallbacks and `circleDot`, `circleCheck`, `circleSlash` SF
  Symbols in `apps/macos/Sources/Metabrowser/BrowserWindowController.swift`.
- [x] Add browserless session, golden, Chrome, and Swift test coverage for Issues
  sidebar reveal, `page-labels.js`, and macOS history icons, and add release entries in
  `changelog.d/` and `apps/macos/changelog.d/`.

## Testing Strategy

Follow
[CLI and Functional UI Parity](../../../../AGENTS.md#cli-and-functional-ui-parity) so
every state-machine rule is pinned browserlessly and layout geometry is checked in
headless Chrome and native macOS tests:

- **Browserless interaction sessions and goldens (`node tests/dom/*.js` and
  `tests/golden/*.tryscript.md`):**
  - `tests/dom/nav-reveal-session.js` (`tests/golden/cli-ui-nav-reveal.tryscript.md`):
    replace `landingStory`’s `landOnTop` expectation with symmetric first-visit overview
    landing for both `Pulls` and `Issues`; pin cross-tab restore (including saved
    `/pulls?author=ada` and `/issues?label=bug`), active-tab re-click from `/pull/<n>`,
    `/stack/<n>`, and `/issue/<n>` to overview, active-tab re-click on filtered overview
    to clean overview, active-tab re-click on clean overview (zero history pushes),
    `P`/`I` focus behavior, and Home (`0`) reset.
  - `tests/dom/pulls-nav-session.js` (`tests/golden/cli-ui-pulls-nav.tryscript.md`) and
    `tests/dom/issues-nav-session.js` (`tests/golden/cli-ui-issues-nav.tryscript.md`):
    pin `overviewHref()`, sidebar `Open`/`Closed`/`All` sync preserving
    `?q=`/`?label=`/`?density=`, and `issues-panel.js` reveal (scroll, filter switch,
    `aria-current="page"`, `home()`).
  - `tests/dom/github-issues-page-session.js`
    (`tests/golden/cli-ui-github-issues-page.tryscript.md`) and
    `tests/dom/github-pulls-page-session.js`
    (`tests/golden/cli-ui-github-pulls-page.tryscript.md`): pin delayed pending skeleton
    on `/issues` (no `"Fetching issues…"`), sidebar-to-page state sync on filtered
    pages, and eyebrow `owner/repo` navigation.
  - `tests/dom/key-reveal-session.js` (`tests/golden/cli-ui-key-reveal.tryscript.md`):
    pin `U` (`header.parent`) on `/issue/<n>`, `/pull/<n>`, and `/stack/<n>` eyebrows
    and numbered shortcuts on Issues sidebar filter chips.
  - `tests/dom/page-labels-session.js` (`tests/golden/cli-ui-page-labels.tryscript.md`):
    pin committed `/issue/<n>` title and state icon on `.issue-host.github-issue-page`
    and `gitPullRequest` icon on `/pulls`.
- **Headless Chrome layout and flow checks:**
  - `tests/test_tab_switching_and_list_parity_chrome.py`
    (`tests/dom/tab-switching-and-list-parity-chrome.mjs`): exercise the full user flow
    on both Pulls and Issues (Files → Issues → select issue in sidebar → click active
    Issues tab → back on `/issues` with no row highlighted and zero blank frames →
    select issue → click eyebrow `Issues` and `↑` / press `U` → back on `/issues`;
    identical flow on Pulls and Stack Overview) and assert `<= 0.5 px` eyebrow rule and
    title alignment across list and detail pages.
  - `tests/test_github_pull_header_chrome.py`
    (`tests/dom/github-pull-header-chrome.mjs`) and `tests/test_folder_home_chrome.py`
    (`tests/dom/folder-home-chrome.mjs`): verify zero cold-landing shift with the new
    `.view-header-eyebrow` and verify Home (`0`) followed by `Pulls` / `Issues` lands on
    `/pulls` and `/issues`.
- **Native macOS tests (`make -C apps/macos test`):**
  - Widen `BrowserWindowController.historyFallback(_:)` and `historyIcon(_:)` from
    `private static func` to `internal` (or extract them into `ShellCore`) and extend
    `apps/macos/Tests/ShellCoreTests/FolderWindowTests.swift` (or a focused history
    label test) to assert `historyFallback` and `historyIcon` for `/pulls`, `/issues`,
    `/issue/<n>`, `circleDot`, `circleCheck`, and `circleSlash`.
- **Repository gates:** `devtools/check_parity.py`, `devtools/check_startup_scripts.py`,
  `tests/test_keymap.py`, `tests/test_docs_discipline.py`, and full `make verify`.

## Rollout Plan

Ship as two small, independently verifiable pull requests (or a two-layer stack) under
bead `mb-g06n`, updating shell, GitHub plugin, parity registry, architecture docs, user
guides, and changelog fragments (`changelog.d/` and `apps/macos/changelog.d/`) in
lockstep with zero compatibility shims.

## Open Questions

Confirm these five UX decisions before implementation begins (each lists the recommended
default):

1. **Cross-tab return after selecting an item (`Issues (/issue/42) → Files → Issues`):**
   - *Recommended default:* Restore `/issue/42` (and `/pull/42` on Pulls) when switching
     from another tab, and return to `/issues` (or `/pulls`) when clicking the
     already-active tab or the detail page’s eyebrow (`↑` / `U` / breadcrumb).
   - *Alternative:* Always jump to `/issues` or `/pulls` on every switch to that tab
     (Commits-style), discarding the last viewed item on cross-tab switches.
2. **Keyboard shortcuts `P` and `I` when the tab is already active:**
   - *Recommended default:* Keep `P` and `I` moving focus to the sidebar’s roving row
     without navigating away from the current PR or issue (preserving the documented `P`
     → `↓` list-walk flow), and use `U` (`header.parent`) to jump from `/pull/<n>`,
     `/stack/<n>`, or `/issue/<n>` up to `/pulls` or `/issues`.
   - *Alternative:* Make pressing `P` or `I` while already on `Pulls` or `Issues` also
     navigate to `/pulls` or `/issues`, matching a pointer click on the active tab.
3. **Optional pinned overview row inside the sidebar list (`All pull requests` /
   `All issues`):**
   - *Recommended default:* Omit an extra sidebar row so the dense sidebar keeps
     vertical space for PR and issue rows (matching `Files`, which has no row for
     `/view/` inside `#tab-files`), relying on active-tab re-click plus the detail
     page’s eyebrow breadcrumb.
   - *Alternative:* Pin a compact `All pull requests` / `All issues` row at the top of
     `#tab-pulls` and `#tab-issues` (analogous to `Stack Overview` inside stack groups),
     highlighted whenever `/pulls` or `/issues` is shown.
4. **Filter preservation when returning to Overview from a detail page:**
   - *Recommended default:* Active-tab click and eyebrow navigation open
     `/pulls[?state=<sidebarState>]` or `/issues[?state=<sidebarState>]` (matching the
     sidebar’s current `Open`, `Closed`, or `All` filter with a clean search box), while
     Browser Back (`⌘[` / swipe) returns to any prior filtered URL such as
     `/issues?label=bug&q=crash`. Re-clicking the active tab while on a filtered or
     non-default overview resets to clean `/pulls` or `/issues` (retaining
     `?density=compact` if set).
   - *Alternative:* Remember the last filtered overview query (`lastOverviewHref`) per
     tab so the first active-tab click from `/issue/42` restores
     `/issues?label=bug&q=crash` and a second click resets to `/issues`.
5. **Title casing on `/pulls` (`"Pull requests"` vs.
   `"Pull Requests"`):**
   - *Recommended default:* Use sentence case (`"Pull requests"`) consistently across
     the `/pulls` page heading, detail-page eyebrow crumb, `ariaLabel`, and
     `page-labels.js` to match [Design System](../../../design-system.md) chrome rules.
   - *Alternative:* Keep `"Pull Requests"` on the `/pulls` page heading and match it in
     `page-labels.js`.

## References

- [GitHub Issues Browsing and Pull Request Parity](../done/plan-2026-12-24-github-issues-and-pr-parity.md)
- [GitHub Pulls Tab for Mirrors and Local Checkouts](../done/plan-2026-10-01-github-pulls-tab.md)
- [Navigation History Stack Stabilization and macOS Native Polish](../done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md)
- [GitHub Plugin Interface](../../architecture/arch-plugin-github-interface.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Object Data Model, Store, and Views](../../architecture/arch-object-model.md)
- [Browser Shell Architecture](../../architecture/arch-browser-shell.md)
- [Design System](../../../design-system.md)
- [The Tab Bar](../../../design-system.md#the-tab-bar)
- [Cross-Tab Visual Stability and Shared List Pages](../../../design-system.md#cross-tab-visual-stability-and-shared-list-pages)
- [View Headers](../../../design-system.md#view-headers)
- [Navigation Reveals the Item](../../../design-system.md#navigation-reveals-the-item)
- [Keyboard Shortcuts Reference](../../../reference-keyboard-shortcuts.md)
- [GitHub Plugin Reference](../../../reference-plugin-github.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
