# Feature: Design-System Cleanup, Consistent Issue and Pull Request Presentation, Structured Events Model, and Infinite-Scrolling Feed

**Date:** 2026-12-29 (last updated 2026-12-29)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done (Phases 0A–0C and 1–3 merged in #1296–#1299 and #1304–#1306, plus
follow-up UI consistency fixes in #1303, #1308, and #1309; epic `mb-o1k5` closed;
next-phase tally formatting harmonization tracked separately in `mb-un65`)

## Overview

This plan sequences three foundational design-system and presentation cleanups (Phase
0A, 0B, and 0C) ahead of upgrading Metabrowser’s repository Events model, `Activity`
(`Y`) tab, and Repository Overview panel, and codifies the underlying rules directly in
`docs/design-system.md`’s top-level Principles so future work follows them by default:

1. **Phase 0A: Loading states are shapes, not sentences (cleanup and AST enforcement).**
   Inline status text such as `"Refreshing…"` currently appears directly on `/pulls` and
   `/issues` overview headers, alongside sibling `"Refreshing…"`, `"Fetching…"`,
   `"Checking…"`, `"Reading…"`, and `"Scanning…"` strings in detail headers, sidebars,
   and shell status slots.
   This violates `docs/design-system.md` (“Loading States Are Shapes, Not Sentences” and
   “Refreshing Content”), which requires quiet updates inside `--loading-state-delay`,
   breathing placeholders for missing content, and either breathing existing factual
   content or a delayed neutral spinner (`createLoadingProgress`) for updates—never raw
   status sentences written onto the page.
   Phase 0A removes every offending visible status string, tightens the SDK helpers, and
   upgrades `tests/test_loading_states.py` from a single-word regex to a TypeScript AST
   and HTML template gate so inline status text cannot bypass CI again.
2. **Phase 0B: Consistent Issue and Pull Request presentation model across all
   surfaces.** Issues and pull requests each appear across four surfaces: the narrow
   navigation column (compact head), the `/issues` and `/pulls` overview lists, the full
   `/issue/<N>` and `/pull/<N>` page header and sticky bar, and the Activity feed.
   Because four separate ad-hoc renderers build these surfaces, important cues such as
   the comment icon and tally diverge: Issues show a chat icon and count in the nav
   column and overview list (only when `> 0`) alongside the author’s full name, and
   iconless plain text (`· 5 comments`) on the detail page header and sticky bar, while
   Pull Requests show the chat icon and count on `/pulls` overview but omit comment
   counts completely from the Pulls nav column and `/pull/<N>` header even though
   `comments_count` is already indexed in SQLite.
   Phase 0B introduces one canonical entity-presentation module and shared comment-tally
   primitive so every rendering density stays consistent by construction.
3. **Phase 0C: Automatic scroll-driven pagination across all scrollable lists, feeds,
   and dropdowns (plus core Design Principles update).** Manual `"Show more"` and
   `"Load more"` buttons still interrupt scrolling in six paginated lists—including the
   **Network Events** dropdown (`event-log-views.js`, mounted by the Cloud Status
   popover in `health-status.js`), the full Event Log timeline, the `/pulls` and
   `/issues` overview pages (`github-list-chrome.js`), the Issues sidebar
   (`issues-panel.js`), the Contributors directory (`contributors-view.js`), Agent
   session logs (`agents/session.js`), and the expanded Releases list
   (`pulse-view.js`)—in addition to the Activity feed (`activity-view.js`, upgraded in
   Phase 2). Phase 0C adds a shared SDK infinite-scroll sentinel helper
   (`mb.mountInfiniteScrollSentinel`), converts all remaining manual-pagination lists to
   automatic scroll-triggered loading, adds a structural test gate banning manual
   list-pagination buttons outside huge-file raw partial-content bounds, and elevates
   all four foundational design rules (Principles 7–10) into `docs/design-system.md`’s
   top-level **Principles** section.
4. **Phases 1–3: Structured Events model, deterministic subsumption, infinite scrolling,
   and high-signal Overview highlights.** Metabrowser already composes local Git history
   and cached GitHub data into `/api/updates`, powering the root `Activity` (`Y`) tab
   and Repository Overview’s `Recent Activity` panel, but four structural defects limit
   both surfaces:
   - **Manual 50-item stop instead of infinite scrolling.** `activity-view.js` mounts
     `mb.objects.mountList` with `windowed: false` and stops behind a
     `"Showing 50 items"` footer and manual `Load more` button.
     `updates/routes.py` quantizes live `now` to the current UTC minute, so scrolling
     past a minute tick shifts `generation`, triggers `409 updates_stale`, and resets
     the reader to page 1. On long-lived repositories, `CommitsUpdateSource` also
     hard-caps walks at `UPDATES_COMMITS_CAP`.
   - **Unclear and inconsistent verbs.** Feed rows mix verb-prefixed titles
     (`"Created branch stack/foo"`), noun titles (`"Tag v0.20.0"`, `"Push to main"`),
     and bare subject titles with no verb on line 1. Overview (`pulse-digest-rows.js`)
     omits verbs and badges altogether, so opening, merging, closing, approving, and
     commenting on a pull request paint identically.
   - **Flat noise instead of higher-level event subsumption.** Publishing a release
     emits both `release` and `tag-created`; opening a PR emits `branch-created`,
     `push`, and `opened`; merging a PR emits `branch-deleted` beside `merged` while
     discarding the paired merge commit; and landing a five-PR formal stack floods the
     feed with 15 to 20 raw rows instead of one stack event.
     Meanwhile, already-fetched inline PR review comments
     (`PullRequestReviewCommentEvent`), PR ready-for-review transitions, cached
     `NativeStack` memberships, and `IssuesEvent` closer actors are dropped before
     composition.
   - **Low-signal Overview highlights.** Overview slices the first
     `OVERVIEW_RECENT_ITEMS` raw rows verbatim, letting branch creations and deletions
     crowd out PRs, stacks, releases, issues, and comments.

All design decisions across Phase 0 and Phases 1–3 are resolved and recorded in
[Decisions (Resolved)](#decisions-resolved) at the end of this specification.

## Goals

- **Eliminate inline status text and close the enforcement gap (Phase 0A).** Replace
  every visible `"Refreshing…"`, `"Fetching…"`, `"Checking…"`, `"Reading…"`,
  `"Listing…"`, and bare `"Scanning…"` status string with design-system shapes
  (`createLoadingProgress("missing" | "updating", label)` or breathing existing factual
  text), tighten string-accepting SDK helpers, clarify `docs/design-system.md`, and
  upgrade `tests/test_loading_states.py` to an AST-backed zero-debt gate.
- **Unify Issue and Pull Request presentation across all densities (Phase 0B).** Build
  one shared presentation model and `renderCommentTally` primitive covering the narrow
  nav head, `/issues` and `/pulls` overview wide rows, `/issue/<N>` and `/pull/<N>`
  headers and sticky bars, and Activity rows, pinned by structural parity tests so
  comment icons, tallies, state badges, and label placement stay aligned everywhere.
- **Replace manual `"Show more"` / `"Load more"` pagination buttons with automatic
  scroll-driven fetching and codify the core principles (Phase 0C).** Provide one shared
  SDK scroll-sentinel helper (`mb.mountInfiniteScrollSentinel`), convert the Network
  Events dropdown / Event Log, `/pulls` and `/issues` overview pages, Issues sidebar,
  Contributors directory, Agent session logs, and expanded Pulse releases list to
  auto-fetch on scroll, enforce the rule via static gate, and add Principles 7–10 to
  `docs/design-system.md`.
- **Deliver true virtualized infinite scrolling (Phases 1–2).** Replace the
  `"Showing 50 items"` manual stop on the Activity/Events tab with automatic
  `IntersectionObserver` infinite scrolling on `#preview-pane` and `windowed: true`
  variable-height virtualization, backed by `anchored_now` pagination stability and `v2`
  multi-span Git history continuation past `UPDATES_COMMITS_CAP`.
- **Standardize a complete, verb-first event taxonomy and enrich zero-cost GitHub
  signals (Phase 1).** Share one pure verb/badge descriptor across `/api/updates`, the
  Activity/Events tab, and Overview; recover `NativeStack` membership
  (`include_stacks=True`), inline PR diff review comments
  (`PullRequestReviewCommentEvent`), `ready_for_review` transitions, and `IssuesEvent`
  closer actors.
- **Subsume lower-level events deterministically with zero data loss (Phases 1–2).**
  Fold Release → Tag, PR Merged → Merge Commit, Activity Merge, and Branch Deleted, PR
  Opened → Branch Created and Initial Push, PR Closed → Branch Deleted, Open-PR pushes →
  PR context, and Stack Landed / Stack Opened → Member PRs under a pre-collapsed
  **`Associated events`** disclosure, keeping unmatched standalone tags, commits, and
  branches visible on their own.
- **Elevate Repository Overview highlights (Phase 3).** Show clear verbs and prioritize
  Tier-1 milestones (stacks landed, releases, PR lifecycle, issues, comments) over ref
  plumbing, with graceful local-Git fallback.
- **Preserve strict CLI and functional UI parity.** Keep every route, interaction
  session, and golden transcript aligned (`metab api /api/updates`,
  `metab api /api/updates/item`, browserless DOM sessions) with zero eager startup
  JavaScript growth.

## Non-Goals

- **Adding write operations or mutating GitHub.** Metabrowser remains strictly
  read-only; no event, issue, or pull request control mutates Git or GitHub.
- **Changing fonts or touching the Design System Playground.** Font-face selection and
  `devtools/design_playground/` are tracked separately and remain untouched by this
  plan.
- **Polling deeper pages of GitHub’s `/events` REST API on every load.** GitHub’s
  repository `/events` endpoint is hard-bounded by GitHub (at most 300 events and
  roughly 90 days) and spends rate-limit points per page.
  Infinite scroll across deep history draws from unbounded local Git commits and tags
  plus the SQLite WAL `pulls`, `issues`, and `releases` catalogs, marking the `/events`
  / `/activity` horizon honestly inline.
- **Replacing the diagnostic Event Log.** `Help > Open Event Log` (`/api/event-log/*`)
  records Metabrowser’s own HTTP, Git, and server telemetry spans and remains distinct.
- **Changing `CATALOG_SCHEMA`.** Both `pulls` and `issues` SQLite tables already store
  and index `comments_count`, and all required GitHub event inputs live in existing WAL
  tables and `ProviderBlobStore`. (`PLUGIN_SDK_VERSION` bumps to `"0.10"` in Phase 0A
  because `renderIndexProgress` narrows from a raw string to a typed
  `MetabrowserIndexProgress` descriptor.)
- **Preserving speculative backward-compatibility shims.** Per
  [Compatibility and Legacy Code](../../../dev-workflow.md#compatibility-and-legacy-code),
  the server, shell, and built-in plugins ship as one artifact; wire and helper changes
  update producer, browser modules, and goldens in lockstep.

## Background

### Process Postmortem: How Inline Status Text Bypassed the Design System

Auditing why `"Refreshing…"` appeared inline on `/pulls` and `/issues` overview pages
uncovered three concrete structural failures in our tests, helper contracts, and
documentation:

1. **A single-word regex test gate (`tests/test_loading_states.py`).**
   `tests/test_loading_states.py` was written precisely because prose alone drifted when
   the Git panel regressed to `"Loading history…"`. However, its check relies on one
   literal regex:

   ```python
   _LOADING_TEXT = re.compile(r'["\'>]\s*Loading\b[^"\'<]*')
   ```

   That regex checks only the word `"Loading"`. Every progressive-participle synonym
   (`Refreshing…`, `Fetching…`, `Checking…`, `Reading…`, `Listing…`, `Scanning…`,
   `Updating…`, `Searching…`, `Opening…`, `Grouping…`, `Looking for…`, `Indexing…`)
   slipped straight through CI, as did template literals.
   Meanwhile, `tests/test_reader_messages.py` already parses every shipped JavaScript
   file with the TypeScript compiler AST via `tests/dom/reader-message-literals.mjs`,
   but `tests/test_loading_states.py` never reused it.

2. **A cargo-culted synthetic `"Refreshing…"` anti-pattern and broken utility usage.**
   `docs/design-system.md` (“Refreshing Content”) says: *“An age or the label of a
   record being rechecked can briefly breathe as freshness feedback.”* That permits
   breathing an **existing** factual datum (`"Updated 3 min ago"` or row titles), not
   injecting synthetic `"Refreshing…"` text.
   Yet `pull-page.js` defined `const REFRESH_PROGRESS = "Refreshing…"` and replaced the
   age line with that synthetic string while breathing it (`paintRefreshing`). Later
   changes in `issue-page.js` and `github-list-chrome.js` copied the anti-pattern.
   In `github-list-chrome.js:631`, the author wrote
   `<span class="view-header-item mb-refreshing-text mb-delayed-loading">Refreshing…</span>`
   inside `.view-header-line` with **no enclosing `.mb-refreshing-group`**. Because
   `static/styles.css:8174` scopes `.mb-refreshing-text` strictly under
   `.mb-refreshing-group .mb-refreshing-text`, `/pulls` and `/issues` painted static,
   non-breathing inline `"Refreshing…"` text—two lines above
   `github-list-chrome.js:636`, which already rendered
   `mb.createLoadingProgress("updating", ...)` for `replacing`!

3. **Unconstrained string-accepting helper APIs.** `mb.createLoadingProgress` is already
   correct by construction (its second argument writes only to `aria-label`, and
   `test_only_the_sdk_constructs_browser_progress_markup` keeps internal classes inside
   `plugin-sdk-views.js`). Escape hatches remained in two places:
   - `renderIndexProgress(container, message)` accepts an arbitrary string `message`
     instead of a typed factual count, allowing `app.js:4557` to pass `"Scanning…"` when
     `files == null` and `app.js:1321` to pass `"Grouping by file type…"`.
   - `treeLazyLoadingHtml(message)` in `app.js:2769` accepts an optional visible
     `message` string (`"Still scanning this folder…"`).

### Audit of Inline Status-Text Sites Across the Codebase

Every ellipsis and progressive-status string across `src/metabrowser/static/` and
`src/metabrowser/builtin_plugins/` was inspected directly:

| Location | Current Literal / Mechanism | Status | Compliant Target Construction |
| --- | --- | --- | --- |
| `github/github-list-chrome.js:632` | `<span class="view-header-item mb-refreshing-text mb-delayed-loading">Refreshing…</span>` in `.view-header-line` on `/pulls` and `/issues` | **Violation** (user-reported) | Mount `mb.createLoadingProgress("updating", "Refreshing pull requests" \| "Refreshing issues", doc)` in `.view-header-line` (reusing the exact same slot as `replacing` on line 636; breathe existing count if desired). Zero visible `"Refreshing…"` text. |
| `github/issue-page.js:349, 517` | `model.freshness = "Fetching issue…"` (pending) and `"Refreshing…"` (refreshing) | **Violation** | Pending: Case 2 `createLoadingProgress("missing", "Fetching issue")` in the content placeholder slot (empty freshness line). Refreshing: keep existing factual age (`"Updated 3 min ago"`) and toggle `.mb-refreshing` (`aria-busy="true"`), or mount delayed `"updating"` spinner if no age exists yet. |
| `github/issues-panel.js:1657` | `emptyEl.textContent = "Fetching issues…"` when pending or refreshing an empty list | **Violation** | Mount `mb.createLoadingProgress("missing", "Fetching issues")` inside the empty/pending slot, matching `pulls-panel.js`. |
| `github/pull-page.js:619, 2056, 2119` | `REFRESH_PROGRESS = "Refreshing…"` replaces age text in `meta.line` | **Violation** | Keep the factual `"Updated X ago"` age text visible and breathe it via `.mb-refreshing` (`aria-busy="true"`). When a core preview has no full-record age yet, render delayed `createLoadingProgress("updating", "Refreshing pull request")` in the note slot. |
| `github/pull-page.js:2189` | `model.filesUnavailable = "Fetching changes…"` on Changes tab | **Violation** | Render `createLoadingProgress("missing", "Fetching changes")` in the diff body slot while `model.changesPending` is true; keep `filesUnavailable` strictly for terminal states (absent, refused, failed). |
| `github/pull-page.js:5583, 8384` | `CHECKS_BEING_LISTED = "Reading the list of checks…"` inside Checks panel | **Violation** | Render `createLoadingProgress("missing", "Reading checks")` in the checks list slot. |
| `github/pull-files-view.js:500` and `pull-files-tree.js:299` | `LISTING_FILES = "Listing changed files…"` rendered into visible `lineText` | **Violation** | Keep `LISTING_FILES` only in `sr-only` `model.live` / `aria-label`; render `createLoadingProgress("missing", LISTING_FILES)` in the visual tree placeholder while loading, and breathe existing file names (`.mb-refreshing-group`) while refreshing. |
| `agents/home.js:303` | `<p class="agents-empty">Checking…</p>` in Active Sessions slot | **Violation** | Render `mb.createLoadingProgress("missing", "Checking active sessions")` while `!liveKnown`. |
| `agents/home-model.js:120, 128` and `agents/session.js:60` | `"Looking for sessions…"`, `"Indexing session details…"`, `"Reading the session catalog…"` when `total === 0` | **Violation** | Use `createLoadingProgress("missing" \| "updating", label)` when no factual count exists; keep visible count copy strictly for measured counts (`"34 of 120 sessions checked"`). |
| `static/app.js:3028, 4557, 5605` and `static/revision-ages.js:188` | `"Still scanning this folder…"`, bare `"Scanning…"` (`files == null`), `"Reading file ages…"` | **Violation** | `renderIndexProgress`: show the neutral spinner alone (`aria-label="Scanning files"`) while `files == null`, and show factual `"~1,200 files scanned"` once `files > 0`. `treeLazyLoadingHtml`: spinner and `sr-only` label only. Recent empty state while dating: `createLoadingProgress("missing", "Reading file ages")`. |
| `static/app.js:1321` and `tree-filter-model.js:729` | `"Grouping by file type…"` / `"Grouping by age…"` in `#index-progress` | **Violation (`D1`)** | Dim tree with `--loading-dim-opacity` and show delayed neutral spinner (`aria-label="Grouping by file type"`), with the active `Group by` control already naming the grouping (see [D1](#decisions-resolved)). |
| `static/plugin-sdk-views.js:1878`, `static/search-palette.js:408, 731`, `static/source-freshness.js:262, 265, 462, 540` | `"Opening…"`, `"Searching…"`, `"Opening <name>…"`, `"Refreshing…"`, `"Updating to <ref>…"`, `"Fetching this commit…"` | **Violation (`D1`)** | Replace all with delayed `createLoadingProgress("updating", label)` or `createLoadingProgress("missing", label)`, letting the surrounding ref chip, chooser, or search input name the target; zero visible status text (see [D1](#decisions-resolved)). |
| `static/health-status.js:4238` | `inflightChip.textContent = "Refreshing"` inside diagnostic Cloud Status popover | **Violation (`D2`)** | Replace with neutral spinner glyph or factual `"Active"` state so zero exceptions remain in the AST gate (see [D2](#decisions-resolved)). |
| `folder/distribution-view.js:208`, `github/pulls-panel.js:254, 721, 788`, `static/source-ref-selector.js:485` | `sr-only` `"Loading file types…"` and `mountOperationalStatus` `{ state: "working", text }` (`aria-label` only) | **Compliant** | Verified non-visual accessible names; AST gate explicitly recognizes `sr-only` and `mountOperationalStatus` working labels. |

### Audit of Issue and Pull Request Presentation Drift

Comparing every surface where an Issue or Pull Request renders exposes why comment
counts and metadata feel inconsistent today:

| Surface | Issues Today | Pull Requests Today | Inconsistency |
| --- | --- | --- | --- |
| **Nav column (narrow head)** | `issues-panel.js`: `[StateIcon] [Title]` on line 1; `[#N] [Avatar + Full Name] [💬 N (hidden when 0)] [Age]` on line 2. | `pulls-panel.js`: `[StateIcon] [Title] [Avatar]` on line 1; `[+add −del ▸] [Age] [· #N Readiness]` on line 2. **No comment icon or count.** | Issues nav still renders the author’s full name in the narrow sidebar (unlike Commits and Pulls nav), while Pulls nav omits comment counts completely even though `pulls` SQLite catalog already stores and serves `comments_count`. |
| **Overview list (`/issues`, `/pulls`)** | `issues-page.js`: `[StateIcon] [Title] [#N]`, `[Labels]`, `[Author] [Milestone] [Sub-issues] [Age]`, and right rail `[Assignees] [💬 N (hidden when 0)]`. | `pulls-page.js`: `[StateIcon] [Title] [#N]`, `[Labels]`, `[Author] [Branches] [Milestone] [Review] [Age]`, and right rail `[Assignees] [💬 N (hidden when 0)] [Diff stats] [Readiness]`. | Both use `renderCommentCount`, but hide `0` comments and duplicate row-building plumbing instead of sharing one entity descriptor. |
| **Detail page header (`/issue/<N>`, `/pull/<N>`)** | `issue-page.js`: `stateRow` appends plain text `· 5 comments` (**no chat icon**); sticky bar shows plain `"5 comments"` (**no chat icon**). | `pull-page.js`: Header and sticky bar show **no comment icon or count at all** (counts appear only as plain numbers on tab buttons below). | Neither detail page uses the shared chat-icon comment tally; Pull Requests omit the comment count from the header completely. |
| **Events / Activity and Overview rows** | `activity-view.js` and `pulse-digest-rows.js`: no comment icon or tally on issue rows; plain text `"3 comments"` on clumped comment updates. | Same: no comment icon or tally on PR rows. | Events and Overview do not reuse the shared comment-tally primitive. |

### Audit of Manual Pagination (`"Show more"` / `"Load more"`) Buttons Across Lists

Auditing every `"Show more"` and `"Load more"` control across `src/metabrowser/static/`
and `src/metabrowser/builtin_plugins/` separated scrollable lists and event streams from
raw huge-file safety caps:

| Surface | File and Line | Current Control | Classification and Target |
| --- | --- | --- | --- |
| **Network Events dropdown and Event Log timeline** | `event_log/event-log-views.js:1240` (mounted in `health-status.js:3737`) | `Show more (<N> left)` button | **Convert (Phase 0C):** mount `mb.mountInfiniteScrollSentinel` on the popover/pane scroller for top-level timeline paging (`line.parent === null`) so scrolling fetches older spans automatically; show `createLoadingProgress("updating", ...)` while fetching and `Retry` only on failure. |
| **`/pulls` and `/issues` overview pages** | `github/github-list-chrome.js:460` | `Load more pull requests` / `Load more issues` button | **Convert (Phase 0C):** replace manual footer button in `createListPageShell` with `mb.mountInfiniteScrollSentinel` on `#preview-pane`. |
| **Issues sidebar** | `github/issues-panel.js:1152` | `Load more` button | **Convert (Phase 0C):** replace with `mb.mountInfiniteScrollSentinel` matching `pulls-panel.js`’s automatic scroll loading. |
| **Contributors directory** | `folder/contributors-view.js:561` | `Load more` button | **Convert (Phase 0C):** replace pagination button with `mb.mountInfiniteScrollSentinel` on `#preview-pane`. |
| **Agent session event stream** | `agents/session.js:249` | `Load more events` button | **Convert (Phase 0C):** replace `.agents-more` button with `mb.mountInfiniteScrollSentinel`. |
| **Repository Pulse expanded Releases list** | `folder/pulse-view.js:1938` | `Load more` button | **Convert (Phase 0C):** keep compact Band-2 preview expansion (`Show all`) as a deliberate section toggle, and once expanded, auto-fetch subsequent release pages via `mb.mountInfiniteScrollSentinel`. |
| **Activity feed** | `folder/activity-view.js:718` | `Showing 50 items` and `Load more` button | **Convert (Phase 2):** virtualized `windowed: true` list with `mb.mountInfiniteScrollSentinel`, `anchored_now`, and `v2` multi-span cursors. |
| **Huge single-file raw partial-content chunks** | `static/plugin-sdk-views.js:2822` (`.metabrowser-load-more` used by `app.js`, `source-append.js`, `bytes-view.js`, `structured-node-table.js`) | `Load more` partial-content safety cap | **Named Exception:** explicitly bounds unbounded raw-file byte decoding (e.g., 500 MB binaries or minified logs) per `docs/design-system.md` partial-content notice rules. |

### Audit of Current Activity and Events Implementation

Every gap below was verified directly in `src/metabrowser/updates/`,
`src/metabrowser/builtin_plugins/github/activity.py`,
`src/metabrowser/builtin_plugins/folder/activity-model.js`,
`src/metabrowser/builtin_plugins/folder/activity-view.js`,
`src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js`,
`src/metabrowser/builtin_plugins/folder/pulse-digest-rows.js`, and
`src/metabrowser/static/plugin-sdk-views.js`:

| Area | Current Behavior | Concrete Gap |
| --- | --- | --- |
| **Feed scrolling and pagination** | `activity-view.js` passes `windowed: false` to `mb.objects.mountList` and renders `Showing <N> items` and manual `Load more`. `routes.py` computes `clock_key = min:<minute>` for live queries; `CommitsUpdateSource` stops at `UPDATES_COMMITS_CAP`. | Stops at 50 items unless clicked; crossing a 60-second UTC minute boundary changes `since_s` and `generation`, causing `409 updates_stale` to reset the reader to page 1; history older than `UPDATES_COMMITS_CAP` is unreachable in `window=all` / `window=1y`. |
| **Verb and title grammar** | `GithubActivityUpdateSource` and `RefsUpdateSource` bake verbs or nouns into `title` (`"Created branch foo"`, `"Tag v1.0"`, `"Push to main"`), whereas PR, issue, release, and commit rows put bare subject titles in `title` and rely on `describeActivityKind` badges on line 2. Overview (`paintRecentActivityList`) renders no verb or badge at all. | Readers cannot tell at a glance what happened to a PR or issue on Overview, and on the Activity tab line 1 mixes verbs, nouns, and bare titles while duplicating verbs on line 2. |
| **Release vs. Tag** | `GithubActivityUpdateSource` emits `release` from `repo_metadata` and `tag-created` from `CreateEvent`; `RefsUpdateSource` also emits `tag-created`. `clump.py` deduplicates duplicate `tag-created` rows against each other, but never links `tag-created` to `release`. | Every published GitHub Release shows up twice: once as a release and once as a raw tag. |
| **PR vs. Branch and Merge Commit** | `clump.py` pairs PR `merged` with its merge commit and `/activity` merge row, then **deletes** (`suppressed.add`) the commit row. `branch-created`, `branch-deleted`, and `push` on `head_ref` stay as independent top-level rows. | Opening and merging one PR emits 3 to 5 separate rows (branch created, pushes, PR opened, PR merged, branch deleted), and the linked merge commit is discarded instead of inspectable as an associated event. |
| **PR Stacks** | `_SharedUpdatesSnapshot` reads `read_activity_snapshot(..., include_stacks=False)`. `_build_commit_groups` uses `NativeStack` for the Pulse chart, but `/api/updates` never sees stack membership. | Landing a 5-PR stack emits 5 separate merges plus 5 branch deletions and prior branch creations, drowning both the feed and Overview. |
| **Dropped GitHub signals** | `_parse_single_event` ignores `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review` / `converted_to_draft`. `IssuesUpdateSource` supersedes `github-activity`’s `issue-closed` while emitting `actor=None`. | Inline PR code-review comments and PR ready-for-review transitions never appear, and closed issues lose their closer’s identity even when `IssuesEvent` recorded it. |
| **Overview panel** | `mapUpdatesRowsToRecentActivity` takes the first `OVERVIEW_RECENT_ITEMS` rows of `/api/updates?window=30d&scope=default` verbatim and paints `[icon] [sha?] [title] [ref?] [actor] [age]`. | No verbs, no badges, and branch creations/deletions push PRs, stacks, releases, and comments off the 4-row preview. |

## Design

### Core Design Principles Update (`docs/design-system.md`)

`docs/design-system.md` currently opens with six top-level principles (selected item is
primary; color has one meaning; text remains selectable; large content degrades
gracefully; light and dark themes share semantics; everything is effortlessly fast).
None of those six explicitly forbids manual `"Show more"` pagination, inline
`"Refreshing…"` prose, or divergent cross-density entity renderers, which is why each
issue had to be caught by hand.

Phase 0 structures **all ten** top-level principles in `docs/design-system.md` using one
uniform pattern—a concise, reusable **high-level principle** followed by **concrete
examples** (and, where applicable, the `make verify` gate that enforces it)—adding
Principles 7–10 alongside Principles 1–6:

- **Principle 7: Never make the user click for the obvious.** When the reader’s intent
  is already clear, fetch and update automatically in place rather than gating progress
  behind a manual button; reserve explicit controls for real safety bounds, user pins or
  pauses, and error recovery.
  - *Examples:* Scrolling toward the end of the Activity feed, Network Events dropdown,
    Event Log, `/pulls`, `/issues`, Issues sidebar, Contributors directory, or Agent
    session log automatically loads the next page without `"Show more"` or `"Load more"`
    buttons; live views update in place while preserving scroll position; only huge
    raw-file partial-content chunks (`.metabrowser-load-more`) and failed-fetch `Retry`
    controls ask for a click.
  - *Enforced by:* `test_live_updates_follow_automatically_by_construction` and
    `test_no_manual_pagination_buttons_in_lists` (`tests/test_design_vocabulary.py`).
- **Principle 8: States are shapes, never status prose.** Communicate transient waiting
  and background refreshing through silence inside the quiet period, breathing
  placeholders, breathing existing factual data, or a single delayed neutral spinner—
  never by writing status sentences onto the page.
  - *Examples:* Missing lists or panels reserve space with
    `createLoadingProgress("missing", ...)` placeholders; refreshing `/pulls`,
    `/issues`, `/pull/<N>`, or `/issue/<N>` breathes the existing `"Updated 3 min ago"`
    age or mounts a delayed neutral spinner instead of painting `"Refreshing…"`,
    `"Fetching…"`, `"Checking…"`, or bare `"Scanning…"`; visible words beside a spinner
    appear strictly for measured numeric progress (`"~1,200 files scanned"`,
    `"34 of 120 checked"`).
  - *Enforced by:* TypeScript AST and HTML template gate
    (`tests/test_loading_states.py`, zero debt allowlist `{}`).
- **Principle 9: Reflect the true underlying model consistently at every density.** Stay
  faithful to how Git and GitHub actually work without hiding real objects or dumping
  low-level plumbing into tight spaces: keep one canonical visual vocabulary across
  densities, lead with high-signal cues at a glance, and expose every underlying object
  type cleanly on inspection.
  - *Examples:* Issues and pull requests carry the same Lucide `message-square` comment
    tally across nav (`[Avatar] [💬 N]`, avatar-only with no author name), overview wide
    rows, detail headers (`[💬 N comments]`, with constituent `IssueComment` / `Review` /
    `ReviewComment` breakdown in PR tooltips), and Activity rows; PR reviews show
    semantic verdicts (`Approved`, `Changes requested`, `Review required`, plus
    per-reviewer rail icons) rather than noisy wrapper-review counts; Activity leads
    with Tier-1 milestones (`Stack landed`, `Released`, `Merged`, `Opened`) while
    exposing every subsumed commit, tag, branch creation/deletion, and member PR under
    **`Associated events`**, lower-level filter chips, and **`Raw`** mode.
  - *Enforced by:* `tests/test_github_entity_presentation.py` and single-source verb
    parity tests.
- **Principle 10: Minimize visual tiers, and make real distinctions unmistakable across
  more than one dimension.** Keep the visual vocabulary sparse—never invent
  near-duplicate font sizes, weights, or borders when fewer tiers are clearer—and when
  two elements carry an essential difference in role or state, coordinate at least two
  quiet, intentional dimensions rather than a timid single-axis tweak or color alone.
  - *Examples:* Avoid three subtly different text sizes where two suffice, and when
    genuine fine print sits beneath serif prose, separate it across size, typeface
    (sans), and muted ink together; keep chooser options at identical font size and
    weight (zero layout jitter) while signaling selection through both a surface/ink
    change and a pre-budgeted checkmark; distinguish merged PRs from unmerged closed PRs
    by semantic hue, shape, and completion mark together (purple merge glyph plus
    upper-right checkmark vs.
    red glyph plus `×`, matching the completed issue checkmark)—ensuring legibility even
    on monochrome displays and for readers with color-vision impairments.
  - *Enforced by:* Chooser weight/layout and badge/icon contract checks
    (`tests/test_design_vocabulary.py`) and Chrome layout regression tests.

### Phase 0A: Loading States Are Shapes, Not Sentences (Structural Gate)

Phase 0A enforces `docs/design-system.md` by construction across three layers so raw
inline status text cannot return:

1. **AST-backed loading-text gate (`tests/test_loading_states.py` and
   `tests/dom/reader-message-literals.mjs`).**
   - Replace the regex-only scan in `tests/test_loading_states.py` with the TypeScript
     compiler AST extractor (`tests/dom/reader-message-literals.mjs`), extended to tag
     each string and template literal with its exact DOM/API sink:
     - **Allowed non-visual accessible-name sinks:** `aria-label` attribute or property,
       `setAttribute("aria-label", ...)`, `createLoadingProgress(kind, label)` second
       argument, `mountOperationalStatus` models with `state: "working"`, an element
       explicitly classed `sr-only`, `data-tip-text` tooltips, and `<input>`
       `placeholder` attributes.
     - **Forbidden visible text sinks:** every other string or template literal in
       `context === "text"` that begins with or contains a progressive loading/status
       verb (`Loading`, `Refreshing`, `Fetching`, `Scanning`, `Updating`, `Syncing`,
       `Checking`, `Preparing`, `Waiting`, `Retrieving`, `Reading`, `Listing`,
       `Searching`, `Opening`, `Indexing`, `Looking for`, `Grouping`, or standalone
       `Still <verb>ing`)—whether terminated by `…`, `...`, or bare.
   - Extend the scan to shipped HTML templates (`src/metabrowser/templates/*.html` and
     inline HTML strings in JS) as well as JS string/template literals so no markup path
     can bypass the gate.
   - Keep `KNOWN_VISIBLE_LOADING_TEXT: dict[str, int] = {}` empty once Phase 0A converts
     every site, with negative-probe unit tests verifying that `"Refreshing…"`,
     `` `Fetching ${name}…` ``, and `"Checking…"` all fail the gate while `aria-label`,
     `sr-only`, `createLoadingProgress`, and factual measured counts
     (`"~1,200 files scanned"`, `"34 of 120 checked"`) pass.
2. **Typed SDK helpers that prevent raw status copy.**
   - **`mb.createLoadingProgress("missing" | "updating", ariaLabel, doc)`** remains the
     sole constructor for skeleton placeholders and delayed neutral spinners.
   - **`mb.renderIndexProgress(container, progress, options)`** narrows from an
     arbitrary string to a typed measured-progress descriptor
     (`{ label: string, count: number | null, total?: number | null, unit: string }`):
     when `count === null`, it renders only the neutral spinner with `aria-label=label`
     (no `"Scanning…"` text); when `count > 0`, it formats the factual count
     (`"~1,200 files scanned"` or `"34 of 120 sessions checked"`).
   - **`treeLazyLoadingHtml()`** in `static/app.js` drops its visible `message`
     parameter and always paints the delayed neutral spinner plus an `sr-only` name.
   - **Breathing existing content (`.mb-refreshing` / `.mb-refreshing-group`).**
     Document and enforce in `docs/design-system.md` that `.mb-refreshing` breathes only
     existing factual content (a record’s `"Updated X ago"` age, row titles, or file
     names) and never wraps synthetic `"Refreshing…"` text.
     On `/pulls` and `/issues` (`github-list-chrome.js`), `renderListHeaderLine` uses
     `mb.createLoadingProgress("updating", ...)` identically for both `refreshing` and
     `replacing`—keeping the node mounted across updates so `--loading-state-delay`
     holds cleanly without flashing.

### Phase 0B: Canonical Issue and Pull Request Entity Presentation Model

Phase 0B eliminates presentation drift between Issues and Pull Requests by introducing
one shared presentation module,
`src/metabrowser/builtin_plugins/github/entity-presentation.js`, that owns the
normalized descriptor, the shared comment-tally primitive, and the four density
projections.

#### Single Canonical Descriptor, Comment Count, and Review-Verdict Contract

- **`GitHubEntityDescriptor`** normalizes any Issue or Pull Request record or catalog
  row into one typed shape:
  - Shared core: `kind` (`"issue" | "pull"`), `number`, `title`, `displayState`,
    `stateLabel`, `author` (`{ name, avatarUrl, isBot }`), `createdAt`, `updatedAt`,
    `closedAt`, `closedVerb`, `commentsCount`, `labels`, `assignees`, `milestone`.
  - Issue-only facets: `subIssues`, `issueType`.
  - Pull-request-only facets: `headRef`, `baseRef`, `headLabel`, `baseLabel`, `changes`,
    `readiness`, `reviewDecision`, `stack`.
- **Unified `commentsCount` definition (resolved `D5`):**
  - For **Issues**, `commentsCount` is `row.comments_count` (and `record.comments_count`
    or `record.comments.length` on `IssueRecord`).
  - For **Pull Requests**, GitHub models three distinct discussion objects
    (`IssueComment`, `Review`, and `ReviewComment` in `pull_record.py`). Because every
    standalone inline diff comment or reply is also wrapped in an empty-body `COMMENTED`
    `Review`, a raw `len(reviews)` tally is noisy and overlaps with discussion volume.
    Instead, `commentsCount` everywhere represents **total discussion comments**:
    `row.comments_count` from GitHub GraphQL `totalCommentsCount` in the catalog,
    matched on `PullRecord` (`pull-page.js`) by one pure helper `pullCommentsCount`
    summing `issue_comments`, `review_comments`, and non-empty `reviews` bodies (falling
    back to the catalog’s `comments_count` during core preview) so the count stays
    identical between nav, overview, and detail page.
    On `/pull/<N>`, the tally’s tooltip breaks down the real underlying GitHub object
    types whenever multiple kinds exist (for example,
    `"5 comments (2 conversation, 3 review)"`) without cluttering the header.
- **Semantic review-verdict indicators (not a raw review count):**
  - Reviews are surfaced by **verdict**, never by raw `Review` record count:
    - Compact nav (`pulls-panel.js`): `[Avatar] [💬 N]` alongside the existing
      `[Readiness]` status glyph.
    - Overview wide rows (`pulls-page.js`): semantic verdict cue (`Approved`,
      `Changes requested`, `Review required`) from `reviewDecision` (with GraphQL cost
      measured before optionally adding `latestOpinionatedReviews(first: 10)` for
      repositories without branch-protection review rules).
    - Full detail page (`pull-page.js`): header `[Readiness]`, per-reviewer verdicts
      (`Approved`, `Changes requested`, `Commented`, `Pending`) in the right-hand
      `Reviewers` metadata rail (`metadata-rail.js`), formal `Review` cards with commit
      IDs in Conversation, and actual `ReviewComment` diff threads in Files changed.
    - Activity feed (Phases 1–3): distinct Tier-1 `Approved` and `Changes requested`
      verb events separate from `Commented`.

#### Shared `renderCommentTally` Primitive

Every surface renders comments through one shared function in `entity-presentation.js`
(replacing `renderCommentCount` in `github-list-chrome.js` and raw text in
`issue-page.js`):

- Always paints the Lucide `message-square` SVG glyph inside `.github-inline-meta-icon`
  plus a tabular numeral (`font-variant-numeric: tabular-nums`) using the design
  system’s optical vertical-centerline alignment
  (`icon ink == text x-height == container midpoint`).
- Sets `aria-label` and `data-tip-text` to `"<N> comment"` / `"<N> comments"` (or the
  constituent breakdown tooltip on `/pull/<N>` when a full `PullRecord` is loaded).
- **Zero-comment and label policy (resolved `D3` and `D4`):**
  - **List and compact densities (`nav`, `overview`, `sticky`, `event`):**
    `showZero: false`, `verbose: false`—renders compact **`[💬 N]`** when `N > 0` and
    hides when `N === 0` so active discussions stand out cleanly when scanning lists.
  - **Full detail page header (`detail` on `/issue/<N>` and `/pull/<N>`):**
    `showZero: true`, `verbose: true`—always renders **`[💬 0 comments]`**,
    **`[💬 1 comment]`**, or **`[💬 5 comments]`** with the `message-square` icon, wired
    as a smooth-scroll conversation anchor (on `/pull/<N>`, switching to the
    `Conversation` tab if clicked from `Changes`, `Commits`, or `Checks`).

#### Systematic Four-Density Layout Specification

Both Issues and Pull Requests follow the exact same structural hierarchy at every
density:

1. **Narrow Nav Head (`density: "nav"`, `issues-panel.js` and `pulls-panel.js`):**

   ```text
   Issue nav row:
     [IssueStateIcon]  Title wrapping up to two lines cleanly
     #42  [Avatar] [💬 5]                                            2h ago

   Pull Request nav row:
     [PullStateIcon]   Title wrapping up to two lines  [Avatar] [💬 5]
     [+48 −12 ▸]                                       2h ago · #42 [Checks]
   ```

   In the compact nav column, **both** Issues and Pull Requests show **only the author’s
   profile icon (avatar)**—never the author’s full name (which remains in the tooltip,
   accessible name, Overview wide row, and full detail page, matching the Commits nav
   column)—followed immediately by **`[💬 N]`** via `renderCommentTally`. Removing the
   full name from `issues-panel.js` also frees substantial width in narrow sidebars so
   `[Avatar] [💬 N]` stays cleanly aligned and updates in place when catalog refreshes
   change `comments_count`.

2. **Overview Wide Row (`density: "overview"`, `issues-page.js` and `pulls-page.js`):**

   ```text
   [StateIcon]  Title of the issue or pull request  #42             [Assignees] [💬 5] [+48 −12?] [Checks?]
                [label-1] [label-2]
                [Avatar Author] · [head → base | Milestone | 2/5 sub-issues] · opened/updated 2h ago
   ```

   Both `/issues` and `/pulls` share one row-skeleton builder with consistent
   badge-sized GitHub labels, uniform actor identity, and the right-rail **`[💬 N]`**
   tally.

3. **Full Detail Page Header and Sticky Bar (`density: "detail"`, `issue-page.js` and
   `pull-page.js`):**

   ```text
   TitleRow:    [StateIcon]  Full issue or pull request title  #42                 [GitHub ↗]
   OpenedRow:   [StateBadge: Open] [Readiness?]  Opened 2d ago · updated 2h ago · [💬 5 comments]  [Browse code?] [Stack?]
   LabelsRow:   [bug] [ui] [design-system]                            (omitted when empty)
   StateRow:    [Avatar Author] opened this issue / pull request      (breathing age on refresh)
   BranchesRow: [head-branch] → [base-branch]                         (pull requests only)

   Sticky bar:  [StateIcon]  Full issue or pull request title  #42                 [💬 5]
   ```

   Issues and Pull Requests share the exact same header row order: both always display
   **`[💬 N comments]`** (including `[💬 0 comments]`) with the `message-square` icon in
   `OpenedRow`—retiring iconless `· 5 comments` prose from `issue-page.js` and adding
   the missing tally to `pull-page.js`—and compact **`[💬 N]`** (hidden when `0`) in the
   sticky scroll bar.

4. **Events / Activity and Repository Overview Rows (`density: "event"`, Phases 2 and
   3):** Issue and PR event rows and clumped comment rows reuse the same
   `message-square` comment-tally token whenever comment counts are displayed.

A dedicated structural contract test (`tests/test_github_entity_presentation.py` plus
DOM session assertions) feeds a fixture Issue and Pull Request into all four surface
builders and asserts that `.github-comment-count` with the `message-square` SVG glyph
and matching formatted numeral appears in every surface.

### Phase 0C: Automatic Scroll-Driven Pagination (SDK Primitive and Gate)

Phase 0C pairs a new **`### Automatic Scroll-Driven Pagination`** section right beside
`### Automatic Live Updates` in `docs/design-system.md` with one shared SDK primitive so
every scrollable list, feed, and dropdown gets seamless automatic paging by
construction:

1. **Shared SDK helper `mb.mountInfiniteScrollSentinel(host, options)` in
   `src/metabrowser/static/plugin-sdk-views.js`:**
   - Inputs:
     `{ scroller, label, canLoadMore, isLoading, hasError, onLoadMore, onRetry, rootMargin, signal }`
     (defaulting `rootMargin` to `"0px 0px 400px 0px"` on full panes and
     `"0px 0px 160px 0px"` inside compact popovers such as the Cloud Status Network
     Events dropdown).
   - Mounts a lightweight sentinel element inside `host` observed by an
     `IntersectionObserver` rooted at `scroller` (falling back gracefully when a test
     environment lacks `IntersectionObserver`).
   - Whenever the sentinel enters the lookahead band and
     `canLoadMore() && !isLoading() && !hasError()`, invokes `onLoadMore()` and
     re-checks after each append if the rendered items still do not overflow `scroller`
     (so short initial pages on tall monitors fill automatically without stranding the
     reader).
   - Paints only Phase-0A-compliant chrome: a persistent
     `mb.createLoadingProgress("updating", label)` delayed neutral spinner while
     fetching, an inline error notice with explicit `Retry` button when `hasError()` is
     true (pausing automatic retries until clicked), and nothing when `canLoadMore()` is
     false.
   - Cleans up its observer and listeners on `signal.abort()` / `dispose()`.
2. **Convert all six remaining manual-pagination list surfaces (plus Activity in Phase
   2):**
   - **Network Events dropdown and Event Log (`event_log/event-log-views.js`):** replace
     the top-level `Show more (<N> left)` button (`line.parent === null`) with
     `mb.mountInfiniteScrollSentinel` attached to the active scroll container (the Cloud
     Status popover body in compact mode, or `#preview-pane` in the standalone Event Log
     page). Nested child-span continuations (`line.parent !== null`) inside an expanded
     parent span auto-load when scrolled into view as well (or expand cleanly inline
     without asking the user to click a top-level pagination button).
   - **`/pulls` and `/issues` overview pages (`github/github-list-chrome.js`):** replace
     the footer `Load more pull requests` / `Load more issues` button in
     `createListPageShell` with `mb.mountInfiniteScrollSentinel` on `#preview-pane`.
   - **Issues sidebar (`github/issues-panel.js`):** replace the manual `Load more`
     button with `mb.mountInfiniteScrollSentinel` on the sidebar scroller, matching
     `pulls-panel.js`.
   - **Contributors directory (`folder/contributors-view.js`):** replace the manual
     `Load more` button with `mb.mountInfiniteScrollSentinel` on `#preview-pane`.
   - **Agent session log (`agents/session.js`):** replace `Load more events` with
     `mb.mountInfiniteScrollSentinel` on `#preview-pane`.
   - **Pulse Releases list (`folder/pulse-view.js`):** keep the collapsed Band-2 preview
     toggle (`Show all`) as a section expansion, and replace the subsequent paginated
     `Load more` button with `mb.mountInfiniteScrollSentinel`.
3. **Structural enforcement gate (`test_no_manual_pagination_buttons_in_lists` in
   `tests/test_design_vocabulary.py`):**
   - Scans shipped browser JavaScript and HTML templates via the TypeScript AST literal
     extractor (`tests/dom/reader-message-literals.mjs`) and fails CI if any
     `"Show more"` or `"Load more"` button copy appears outside the single documented
     huge-file raw partial-content helper (`static/plugin-sdk-views.js`
     `.metabrowser-load-more`).

### First-Principles Event Taxonomy and Verb Grammar (Phases 1–3)

Every repository activity item describes an **action** performed by an **actor** on a
**subject** at a **timestamp**, optionally carrying **associated lower-level events**
that occurred as part of that action.

To keep every surface consistent by construction, the Events model enforces three rules:

1. **Titles name the subject, never the verb.** `row.title` is always the subject’s
   clean name or headline: the PR title, issue title, release name, stack title, commit
   headline, branch name, or tag name.
   Strings such as `"Created branch foo"` or `"Tag v0.20.0"` are retired from `title`.
2. **Verbs live in one shared table.** Every canonical event `kind` (refined by
   structured `detail` attributes such as `draft`, `action: "reopened"`,
   `is_prerelease`, or `state_reason`) maps through a single pure descriptor function
   (`describeEventVerb` in Python and its mirrored contract in `activity-model.js`,
   parity-pinned in tests) to:
   - a **past-tense inline verb phrase** (e.g., `landed stack`, `published release`,
     `merged`, `opened draft`, `approved`, `commented on`, `completed issue`,
     `committed`, `tagged`, `created branch`);
   - a **compact semantic verb badge** (`Stack landed`, `Released`, `Merged`, `Opened`,
     `Draft`, `Ready`, `Closed`, `Approved`, `Changes requested`, `Commented`,
     `Issue opened`, `Completed`, `Not planned`, `Committed`, `Pushed`, `Tagged`,
     `Branch created`, `Branch deleted`, `Force-pushed`);
   - a **semantic tone token** mapped strictly to host OKLCH status and badge design
     tokens (`docs/design-system.md`); and
   - an **elevation tier** (`1` milestone/workflow, `2` standalone Git change, `3`
     low-level ref lifecycle).
3. **Structured target and context stay in typed fields.** Base branch (`base_ref`),
   head branch (`head_ref`), commit SHA (`short_id` / `merge_commit`), entity number
   (`#42`), stack number (`Stack #12`), and count (`5 PRs`, `[💬 3]`) render using the
   shared design-system chips (`.git-ref`, `.git-commit-sha`, `.github-comment-count`,
   status badges) rather than ad-hoc string concatenation.

#### Complete Event Taxonomy

| Tier | Filter Group | Canonical `kind` | Subject Type | Inline Verb Phrase | Compact Verb Badge | Tone | Source(s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | Pull Requests | `stack-merged` *(new)* | `pull-stack` | landed stack | `Stack landed` | `merged` | `pull-requests` and `NativeStack` |
| **1** | Pull Requests | `stack-opened` *(new)* | `pull-stack` | opened stack | `Stack opened` | `info` | `pull-requests` and `NativeStack` |
| **1** | Releases | `release` | `release` | published release / published pre-release | `Released` / `Pre-release` | `success` | `github-activity` (`repo_metadata`, `ReleaseEvent`) |
| **1** | Pull Requests | `merged` | `pull-request` | merged | `Merged` | `merged` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `opened` | `pull-request` | opened / opened draft / reopened | `Opened` / `Draft` / `Reopened` | `info` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `ready-for-review` *(new)* | `pull-request` | marked ready for review | `Ready` | `info` | `github-activity` (`PullRequestEvent`) |
| **1** | Pull Requests | `closed` | `pull-request` | closed | `Closed` | `danger` | `pull-requests` (fallback: `github-activity`) |
| **1** | Pull Requests | `approved` | `pull-request` | approved | `Approved` | `success` | `github-activity` (`PullRequestReviewEvent`) |
| **1** | Pull Requests | `changes-requested` | `pull-request` | requested changes on | `Changes requested` | `warning` | `github-activity` (`PullRequestReviewEvent`) |
| **1** | Comments and Reviews *(or Pull Requests)* | `comment` | `pull-request` | commented on / N comments on | `Commented` | `neutral` | `github-activity` (`IssueCommentEvent`, `PullRequestReviewEvent`, `PullRequestReviewCommentEvent`) |
| **1** | Issues | `issue-opened` | `issue` | opened issue / reopened issue | `Issue opened` / `Reopened` | `info` | `issues` (fallback: `github-activity`) |
| **1** | Issues | `issue-closed` | `issue` | completed issue / closed issue (not planned) / closed issue | `Completed` / `Not planned` / `Issue closed` | `merged` / `neutral` | `issues` enriched with `github-activity` closer actor |
| **1** | Issues | `issue-comment` | `issue` | commented on issue / N comments on | `Commented` | `neutral` | `github-activity` (`IssueCommentEvent`) |
| **2** | Commits | `commit` | `commit` | committed / merged commit | `Committed` | `neutral` | `commits` (`git log`) |
| **2** | Commits | `push` | `ref` (or `pull-request`) | pushed to / pushed N times to | `Pushed` | `info` | `github-activity` (`/activity`) |
| **2** | Branches and Tags | `tag-created` | `ref` | tagged | `Tagged` | `info` | `refs` (`git for-each-ref`), `github-activity` (`CreateEvent`) |
| **3** | Branches and Tags | `branch-created` | `ref` | created branch | `Branch created` | `info` | `github-activity` (`/activity`, `CreateEvent`) |
| **3** | Branches and Tags | `branch-deleted` | `ref` | deleted branch | `Branch deleted` | `warning` | `github-activity` (`/activity`, `DeleteEvent`) |
| **3** | Branches and Tags | `force-push` | `ref` (or `pull-request`) | force-pushed | `Force-pushed` | `warning` | `github-activity` (`/activity`) |
| **3** | Branches and Tags | `ref-moved` | `ref` | updated branch | `Branch updated` | `neutral` | `refs` (local-Git fallback when `github-activity` absent) |
| **3** | Files *(extensible)* | `file-modified` | `file` | modified | `Modified` | `neutral` | Plugin / working-tree source |

Notes on capturing missing signals at zero extra GitHub API cost:

- **Inline PR diff review comments (`PullRequestReviewCommentEvent`).** Extend
  `_parse_single_event` in `src/metabrowser/builtin_plugins/github/activity.py` to
  normalize `PullRequestReviewCommentEvent` (`action == "created"`) into `EventItem`
  (carrying `number`, `title`, `comment_id`, optional `path`, and `url`) and emit it as
  a clumping `comment` change under `Reference(type="pull-request", id=str(number))`
  using `UPDATES_COMMENT_GAP_S`, so a review wave of 8 inline comments and a review
  summary clumps into one readable PR comment update instead of vanishing.
- **PR ready-for-review transitions.** Extend `_parse_single_event` for
  `PullRequestEvent` `action == "ready_for_review"`, emitting `ready-for-review`.
- **Issue closer enrichment.** Before `IssuesUpdateSource` supersedes
  `("github-activity", "issue-closed")`, pass a lookup of `IssuesEvent`
  (`action == "closed"`) actors by `(issue_number, closed_at_within_window)` from the
  shared `ActivitySnapshot` so `IssuesUpdateSource` populates `actor` with the actual
  closer whenever `/events` observed the close, falling back to `actor=None` only for
  older historical closes outside `/events`.
- **Formal stack awareness.** Set `include_stacks=True` in `_SharedUpdatesSnapshot`
  (matching `read_activity_snapshot` and `_read_catalog_cache_token` in
  `github/activity.py`) so `PullRequestsUpdateSource` reads already-cached `NativeStack`
  objects (`pull_stacks.py`) offline in the same snapshot with zero extra GitHub
  requests.

### Event Elevation and Subsumption Model

Higher-level workflow events subsume their corresponding lower-level events through a
pure, deterministic, clock-parameterized pass in
`src/metabrowser/updates/subsumption.py` invoked by `compose_rows` (`clump.py`) right
before clumping and final sorting.

```mermaid
flowchart TD
    subgraph T1["Tier 1: High-Level Workflow Events (Primary Feed and Overview)"]
        SM["stack-merged: Stack #12 landed"]
        SO["stack-opened: Stack #12 opened"]
        REL["release: v0.20.0 published"]
        PRM["merged: pull request #42 merged"]
        PRO["opened: pull request #42 opened"]
        PRC["closed: pull request #42 closed"]
        REV["approved / changes-requested / comment / issue-*"]
    end

    subgraph T2["Tier 2: Standalone Git Events (Primary When Unmatched)"]
        CMT["commit: merge or direct commit"]
        PSH["push: branch push burst"]
        TAG["tag-created: refs/tags/v0.20.0"]
    end

    subgraph T3["Tier 3: Low-Level Ref Events (Associated by Default)"]
        BRC["branch-created: refs/heads/stack/..."]
        BRD["branch-deleted: refs/heads/stack/..."]
        FP["force-push: refs/heads/stack/..."]
    end

    SM -->|"subsumes member PRs"| PRM
    SO -->|"subsumes member PRs"| PRO
    REL -->|"R1: exact tag_name match"| TAG
    PRM -->|"R2: 4-tier merge pairing"| CMT
    PRM -->|"R2: head_ref post-merge"| BRD
    PRO -->|"R3: head_ref pre-open"| BRC
    PRO -->|"R3: initial push near open"| PSH
    PRC -->|"R4: head_ref post-close"| BRD
    PRO -.->|"R5: active PR context"| FP
```

#### Deterministic Subsumption Rules

All six rules execute in strict precedence order, claim each lower-level event at most
once (preventing duplicate attachment), and preserve every subsumed event inside its
parent’s `associated` list rather than discarding it:

- **Rule R1: Release subsumes Tag (`release` → `tag-created`).** First deduplicate
  cross-source `tag-created` events by `subject.id` (`refs/tags/<T>`), preferring an
  actor-bearing non-`refs` row as today.
  Then match each non-draft `release` (`detail.tag_name == T`) against the surviving
  `tag-created` row with `subject.id == f"refs/tags/{T}"`. Attach that `tag-created` row
  (preserving its tagged commit SHA in `detail`) to the `release` event’s `associated`
  list and promote the `release` row alone to the primary feed.
  If a tag has no matching non-draft release, `tag-created` stays visible as a primary
  Tier-2 feed row.
- **Rule R2: PR Merged subsumes Merge Commit, Activity Merge, and Head Branch Deletion
  (`merged` → `commit`, `/activity pr_merge`, `branch-deleted`).** Keep the existing
  4-tier cryptographic and deterministic pairing in `clump.py` (Tier 1 explicit
  `merge_commit_oid`, Tier 2a 2-parent `parent_ids[1] == pull_head_oid`, Tier 2b
  default-branch ` (#<N>)` within `SQUASH_PAIR_WINDOW_S`, Tier 3 unambiguous `/activity`
  merge row). Instead of dropping the paired `commit` row with `suppressed.add`, attach
  it as a typed associated event on the `merged` PR row (the redundant `/activity`
  `pr_merge` duplicate is folded into the same merge metadata so one merge commit is not
  listed twice). Next, claim any `branch-deleted` row whose `branch == pr.head_ref` when
  either `branch_deleted.before == pr.head_oid` (exact OID match, within 24 hours) or
  `0 <= deleted.at - merged.at <= BRANCH_DELETE_PAIR_WINDOW_S` (proposed default: `600`
  s, measured against GitHub’s automatic head-branch deletion and
  `gh stack sync --prune` latencies) and no newer PR opened on `head_ref` in between.
  Attach that `branch-deleted` row to the PR’s `associated` list.
- **Rule R3: PR Opened subsumes Head Branch Creation and Initial Push (`opened` →
  `branch-created`, initial `push`).** Match a `branch-created` row
  (`branch == pr.head_ref`) to the earliest PR `opened` on `head_ref` where
  `-BRANCH_CREATE_SKEW_S <= opened.at - created.at <= BRANCH_CREATE_PAIR_WINDOW_S`
  (proposed defaults: `120` s clock skew after open, `24 * 3600` s before open),
  preferring matching actor and refusing branches created earlier than an intervening
  closed/merged PR on the same branch name.
  Also subsume an initial `push` to `head_ref` within `±SQUASH_PAIR_WINDOW_S` of
  `opened.at` when no earlier `opened` event exists on that branch.
  Branches created without an associated PR inside the window remain visible as
  standalone `branch-created` rows.
- **Rule R4: PR Closed (Unmerged) subsumes Head Branch Deletion (`closed` →
  `branch-deleted`).** Same deterministic 1-to-1 `head_ref` and OID/window rule as R2,
  attaching the deleted branch event under the closed PR.
- **Rule R5: Open-PR Pushes and Force-Pushes Gain PR Context.** When a `push` or
  `force-push` targets `refs/heads/<branch>` while a cached PR has `head_ref == branch`
  and `pr.created_at <= event.at <= (pr.merged_at or pr.closed_at or now)`, annotate the
  event with `detail.pull_number = pr.number` and `detail.pull_title` so it reads as an
  update to `#<N>` (and links to `/pull/<N>` or `/commit/<after>`) rather than an
  anonymous branch mutation.
  Force-pushes occurring immediately alongside a PR merge or open inside the same
  `SQUASH_PAIR_WINDOW_S` attach as associated events of that PR transition; standalone
  iterative pushes on an open PR remain visible as contextualized PR updates.
- **Rule R6: Stack Landed and Stack Opened subsume Member PRs (`stack-merged`,
  `stack-opened` → member PRs and transitive associated events).** Using cached
  `NativeStack` objects (`stack.number`, `stack.base_ref`, `stack.open`, `stack.pulls`
  in bottom-to-top order):
  - **Stack landed (`stack-merged`):** When at least two member PRs of `stack` have
    `merged` events inside the query bounds whose merge timestamps cluster within
    `STACK_LAND_WINDOW_S` (proposed default: `1800` s, covering atomic `gh stack merge`
    and sequential bottom-up merges), or when every member of a closed multi-PR stack
    (`not stack.open` and `len(stack.pulls) >= 2`) merged within the same UTC day,
    synthesize one Tier-1 `stack-merged` `EventRow`
    (`subject = Reference(type="pull-stack", id=str(stack.number))`,
    `href = f"/stack/{stack.number}"`, `updated_at = max(merged_at)`,
    `title = f"Stack #{stack.number}"` enriched with top-layer or common summary,
    `detail = {stack_number, base_ref, pr_count, pr_numbers, complete_stack}`). Attach
    the member PR `merged` events (in stack bottom-to-top order, each keeping its merge
    commit SHA and nested/flattened ref events) inside `associated`.
  - **Stack opened (`stack-opened`):** When at least two member PRs of `stack` have
    `opened` events clustered within `STACK_OPEN_WINDOW_S` (proposed default: `600` s, a
    `gh stack submit` burst), synthesize one Tier-1 `stack-opened` `EventRow` whose
    `associated` list holds the member PR `opened` events and their created branches.
  - **Single-PR or staggered stack activity:** When only one member PR of a stack lands
    or opens alone, do **not** synthesize a stack event; keep the individual PR row and
    annotate `detail.stack_number` and `detail.stack_position` so the row displays a
    compact `Stack #12 (2/5)` chip.

#### Filter and Ungrouping Semantics

Subsumption must never hide events from a reader who explicitly asks to inspect them:

- **Default grouped view (`grouped=1`, the default for `All` and `Overview`):** Primary
  rows are the unsubsumed highest-level events.
  Each parent row carries `associated_count` and its inline `associated` rows (up to
  `UPDATES_INLINE_ASSOCIATED_MAX`, proposed default `12`, with `associated_truncated`
  indicating full resolution via `/api/updates/item`).
- **Explicit lower-level filter (`kinds=...`) or flat view (`grouped=0`):**
  - When a reader selects a specific filter group that targets lower-level kinds (such
    as `Branches and Tags` or `Commits`), or toggles **“Show raw events”**
    (`grouped=0`), the API returns those matching events directly as top-level rows,
    each annotated with `detail.parent_event = {type, id, kind, title, href}` so the row
    displays a subtle provenance link (`via #42`, `via Release v0.20.0`,
    `via Stack #12`).
  - `counts_by_kind` continues to report accurate per-kind counts computed before kind
    filtering: in `grouped=1` mode it reports top-level feed counts alongside
    `raw_counts_by_kind` so clicking a filter chip whose badge says `12` always displays
    12 matching rows, never an empty list.

### Infinite Scrolling, Snapshot Anchoring, and Multi-Span History

Removing the `"Showing 50 items"` wall requires coordinated fixes at three layers so
scrolling stays smooth, never resets on minute ticks, and reaches past 1,000 commits:

1. **Snapshot-anchored pagination (`anchored_now`).**
   - `GET /api/updates` returns `anchored_now: int` (the exact quantized UTC epoch
     `now_s` used to evaluate `window_bounds` and `UpdateRow.open` for page 1).
   - When `plugin-sdk-views.js`’s `"updates"` projection fetches page 2 and beyond
     (`after=...`), it passes `now=<anchored_now>` from page 1’s snapshot alongside
     `after`.
   - Because `now` is held fixed across pages of the same scroll session, crossing a UTC
     minute boundary no longer shifts `since_s` or `generation`, eliminating spurious
     `409 updates_stale` resets mid-scroll.
   - If actual repository refs or cached GitHub state change while scrolling
     (`ref_state` or source tokens move), `409 updates_stale` still fires honestly, and
     the UI offers a non-disruptive `"New activity available"` refresh control (or
     reloads cleanly when the reader is near the top) rather than silently yanking
     scroll position from row 250 back to row 1.
2. **Multi-span Git history continuation past `UPDATES_COMMITS_CAP`.**
   - `clump.py` already aligns every clumped `UpdateRow` strictly inside fixed
     `UPDATES_SPAN_S` UTC boundaries specifically so multi-span continuation resumes
     cleanly with zero server sessions.
   - Extend `UpdatesCursor` (`clump.py`) with an optional `span_before_s: int | None`
     continuation token (versioned `v2:...`, replacing `v1:...` in lockstep).
   - When a page reaches the end of the current `UPDATES_COMMITS_CAP` slice and
     `CommitsUpdateSource` reported `truncated=True` with `oldest_kept_ts`, instead of
     terminating `next_after = None`, emit a span-boundary continuation cursor anchored
     at the UTC span edge containing `oldest_kept_ts` (excluding already-emitted IDs at
     the boundary via the exact keyset tuple `(updated_at, type, id_hash)`).
   - The next `GET /api/updates?after=<cursor>` call narrows `CommitsUpdateSource`’s
     `--until` to that boundary and reads the next bounded `UPDATES_COMMITS_CAP` slice,
     combining it with cached PRs, Issues, and Releases in that historical time range.
   - Each request remains strictly bounded (at most `UPDATES_COMMITS_CAP` commits and
     one read-only SQLite snapshot), while the reader can scroll back through the entire
     repository history without hitting an artificial ceiling.
3. **Virtualized infinite scroll in `activity-view.js` (`mb.objects.mountList`).**
   - Switch `activity-view.js`’s `mb.objects.mountList` call from `windowed: false` to
     `windowed: true` with `scrollRoot: #preview-pane` so `createVariableWindow` in
     `object-list.js` keeps mounted DOM rows proportional to the viewport even after
     loading 20 or more pages (1,000 or more events), preserving focus, expanded
     `"Associated events"` disclosures, scroll anchor, and decoded avatar `<img>` nodes.
   - Mount a lightweight sentinel element at the bottom of the feed observed by an
     `IntersectionObserver` rooted at `#preview-pane` with
     `rootMargin: 0px 0px 400px 0px` (mirroring `pulls-panel.js`’s proven `atEnd`
     observer). Whenever the sentinel approaches the viewport and
     `feed.hasMore && !loadingMore && !loadMoreError`, automatically invoke
     `loadNextFeedPage()`.
   - Replace the static `"Showing 50 items"` and `Load more` wall with three
     design-system-compliant footer states (conforming to Phase 0A):
     - **Loading next page:**
       `mb.createLoadingProgress("updating", "Loading older events")` (delayed neutral
       spinner with `aria-label`, zero visible status text).
     - **Error loading next page:** inline notice with an explicit `Retry` button
       (auto-scroll pauses until retried so a failing server never loops).
     - **End of window / history:** quiet completion line naming the bound (e.g.,
       `End of 30d window` with a one-click `Switch to 90d` or `Show all history`
       control when a bounded window ends, or `End of repository history` on `All`).
   - **Inline source-horizon markers:** When scrolling past `github-activity`’s
     `covers_since` timestamp on a GitHub repository (where `/events` and `/activity`
     stop while Git commits, PRs, Issues, and Releases continue), insert one quiet
     non-interactive section divider
     (`GitHub comment and branch events end here; showing commits, pull requests, issues, and releases`)
     so readers immediately understand why older history contains PRs, issues, releases,
     and commits without comment bursts.

### Row Anatomy and `"Associated events"` Disclosure UX

#### Events / Activity Tab Row (`wide-row`)

```text
[Icon]  [Verb Badge: Merged]  #42 Enclose wrapped button text and fix guided review padding   into [main]        2h ago
        [Avatar Ada Lovelace @ada] · [abc1234] · [💬 4] · [▸ Associated events (2)]
```

And when **`▸ Associated events (2)`** is clicked (or `→` is pressed on the focused
row):

```text
[Icon]  [Verb Badge: Merged]  #42 Enclose wrapped button text and fix guided review padding   into [main]        2h ago
        [Avatar Ada Lovelace @ada] · [abc1234] · [💬 4] · [▾ Associated events (2)]
        ├─ [commit icon]  Committed       [abc1234]  Merge pull request #42 from ...           @ada     2h ago
        └─ [branch icon]  Branch deleted  [stack/polish-3-buttons-and-guide]                   @ada     2h ago
```

Example of a **Landed Stack** row expanded:

```text
[Stack] [Verb Badge: Stack landed]  Stack #12 · 5 PRs into [main]                                                3h ago
        [Avatar Ada Lovelace @ada] · [▾ Associated events (15)]
        ├─ [pull icon]    Merged  #40  Fix header 2-line title overlap            [a08df25]   @ada     3h ago
        ├─ [pull icon]    Merged  #41  Match GitHub label styling to badges       [0ed9dcb]   @ada     3h ago
        ├─ [pull icon]    Merged  #42  Enclose wrapped button text and guide      [29e3a2f]   @ada     3h ago
        ├─ [pull icon]    Merged  #43  Reserve diff gutter padding                [36fe2bf]   @ada     3h ago
        ├─ [pull icon]    Merged  #44  Add layout regression gate                 [2ff2e97]   @ada     3h ago
        └─ ▸ 5 merge commits, 5 deleted branches
```

Example of a **Release** row (with its subsumed tag):

```text
[Tag]   [Verb Badge: Released]  v0.20.0                                                                          1d ago
        [Avatar Ada Lovelace @ada] · [tag: v0.20.0] · [▸ Associated events (1)]
```

And a **Standalone Tag** with no matching Release:

```text
[Tag]   [Verb Badge: Tagged]  [tag: v0.20.0-rc1]  [9f4c12a]                                                      2d ago
        [Avatar Ada Lovelace @ada]
```

Key UI details:

- The **`Associated events (N)`** toggle button sits cleanly inside the metadata line
  (styled as a compact borderless disclosure control matching Metabrowser’s optical
  vertical-alignment tokens in `docs/design-system.md`), hidden by default when
  `associated_count === 0`.
- Clicking the toggle expands or collapses the nested list **without** triggering the
  row’s primary `<a href>` navigation (`stopPropagation` and `preventDefault`, matching
  `object-list.js`’s `isListKeyTarget` button exclusion).
- Keyboard navigation (`↑`/`↓`, `→` expand, `←` collapse, `Enter` open) works uniformly
  across both `EventRow` (with `associated_count > 0`) and `UpdateRow` (with
  `members.length > 0`) via `mb.objects.mountList`’s `canExpand` and `renderChildren`.
- When `row.associated` is already present inline and `associated_truncated === false`,
  expansion paints synchronously with **zero network round-trip**; when
  `associated_truncated === true` (or for `UpdateRow` member summaries), expansion
  fetches `GET /api/updates/item` lazily as today.
- **Default window and toolbar chips (`D6`, `D8`, `D9`, `D10`):** Keep the tab named
  **`Activity` (`Y`, `#activity`)**, default `ACTIVITY_DEFAULT_WINDOW` to **`All`**
  (after confirming page-1 latency stays within bounded `UPDATES_COMMITS_CAP` cost),
  include a dedicated **`Comments`** filter chip (and show a **`Stacks`** chip when
  cached stacks exist, while keeping stacks grouped under `Pull Requests` otherwise),
  auto-ungroup when clicking `Branches and Tags` or `Commits` with `"via #42"` /
  `"via Release v0.20.0"` provenance links, and provide a subtle **`Raw`** (`grouped=0`)
  toggle under `All`.
- **Keyboard and anchor parity:** `→` / `←` expand and collapse **`Associated events`**
  on focused rows, and clicking `[💬 N]` on Issue/PR rows opens directly to the
  conversation.

#### Repository Overview (`Recent Activity` / `Recent Events`)

Upgrade `repo-pulse-panel.js` (`mapUpdatesRowsToRecentActivity`) and
`pulse-digest-rows.js` (`paintRecentActivityList`) so the Overview panel becomes a true
high-signal milestone digest:

- **Shared projection, zero extra requests.** Overview reads the same
  `/api/updates?window=30d&scope=default` snapshot (`grouped=1` by default) that warms
  the Activity/Events tab.
- **Deterministic highlight selection (`selectOverviewEvents`).**
  1. Filter the grouped rows to **Tier-1 workflow events** (`stack-merged`,
     `stack-opened`, `release`, `merged`, `opened`, `ready-for-review`, `closed`,
     `approved`, `changes-requested`, `comment`, `issue-opened`, `issue-closed`,
     `issue-comment`) plus **Tier-2 milestones** (`tag-created` with no release, and
     direct default-branch `commit` rows not subsumed by any PR/stack).
  2. Suppress **Tier-3 standalone ref plumbing** (`branch-created`, `branch-deleted`,
     `force-push`, `ref-moved`) from Overview whenever at least one Tier-1 or Tier-2
     event exists in the window; fall back to Tier-3 rows only if the window contains
     nothing else.
  3. Preserve chronological order (newest first) among the selected rows so Overview
     reads cleanly as recent repository history without confusing out-of-order jumps.
- **Verb-first compact row anatomy.** Each Overview row renders:
  `[Icon] [Compact Verb Badge] [Ref/ID (#12, #42, v0.20.0, abc1234)] [Title] [💬 N?] [Actor avatar and name] [Relative age]`
  using the exact same `describeActivityKind` / `describeEventVerb` table as the
  Activity/Events tab and the shared Phase 0B comment-tally primitive.

### Components

| Layer | Files | Responsibility |
| --- | --- | --- |
| **Phase 0A: Loading compliance, AST gate, and merged PR check glyph** | `tests/test_loading_states.py`, `tests/dom/reader-message-literals.mjs`, `static/plugin-sdk-views.js`, `static/app.js`, `static/revision-ages.js`, `static/source-freshness.js`, `static/search-palette.js`, `static/health-status.js`, `github/github-list-chrome.js`, `github/issue-page.js`, `github/issues-panel.js`, `github/pull-page.js`, `github/pull-files-view.js`, `github/pull-state.js`, `agents/home.js`, `agents/home-model.js`, `agents/session.js`, `docs/design-system.md`, `docs/design-system-icons.md` | Replace all visible inline loading/refreshing/fetching status text with design-system shapes or breathing factual content; narrow `renderIndexProgress` and `treeLazyLoadingHtml`; enforce zero visible progressive-status text via TypeScript AST and HTML template gate; add upper-right checkmark to `gitMerge` (`pull-state.js`) in `--github-pull-merged` purple. |
| **Phase 0B: Unified Issue and PR presentation** | `github/entity-presentation.js` *(new)*, `github/github-list-chrome.js`, `github/issues-panel.js`, `github/issues-page.js`, `github/issue-page.js`, `github/pulls-panel.js`, `github/pulls-page.js`, `github/pull-page.js`, `github/styles.css`, `tests/test_github_entity_presentation.py` *(new)*, `docs/design-system.md` | Single canonical `GitHubEntityDescriptor`, unified `pullCommentsCount`, shared `renderCommentTally` (Lucide `message-square` glyph and tabular numeral), consistent 4-density rendering (nav head, overview row, detail header and sticky bar, events row), and structural parity tests. |
| **Phase 0C: Automatic scroll pagination and principles** | `static/plugin-sdk-views.js`, `static/types.d.ts`, `event_log/event-log-views.js`, `github/github-list-chrome.js`, `github/issues-panel.js`, `folder/contributors-view.js`, `agents/session.js`, `folder/pulse-view.js`, `tests/test_design_vocabulary.py`, `docs/design-system.md` | Shared `mb.mountInfiniteScrollSentinel` SDK primitive, conversion of all six remaining manual `"Show more"` / `"Load more"` lists (starting with Network Events dropdown / Event Log), AST gate banning manual list-pagination buttons, and top-level Principles 7–10 in `docs/design-system.md`. |
| **Wire models and verb table** | `src/metabrowser/updates/models.py`, `src/metabrowser/updates/verbs.py` *(new)*, `src/metabrowser/updates/registry.py` | Extend `CANONICAL_UPDATE_KINDS` (`stack-merged`, `stack-opened`, `ready-for-review`); add `EventTier`, `EventRow.associated`, `associated_count`, `associated_truncated`, `tier`, `verb`, `UpdatesResponse.anchored_now`, `raw_counts_by_kind`; add pairing fields on `UpdateChange`. |
| **Subsumption and multi-span paging** | `src/metabrowser/updates/subsumption.py` *(new)*, `src/metabrowser/updates/clump.py`, `src/metabrowser/updates/composer.py`, `src/metabrowser/updates/sources.py`, `src/metabrowser/updates/routes.py` | Pure deterministic R1–R6 subsumption engine; `grouped=1\|0` query parameter; `v2` span-continuation cursor for multi-span `CommitsUpdateSource` paging past `UPDATES_COMMITS_CAP`; `anchored_now` response field; `/api/updates/item` resolution for expanded `associated` events on `EventRow`. |
| **GitHub update sources** | `src/metabrowser/builtin_plugins/github/activity.py` | Normalize `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review`; enrich `IssuesUpdateSource` `issue-closed` closer actor from `IssuesEvent`; enable `include_stacks=True` in `_SharedUpdatesSnapshot`; remove baked-in verbs from emitted `title` strings. |
| **Shared projection and list host** | `src/metabrowser/static/plugin-sdk-views.js`, `src/metabrowser/static/object-list.js` | Pin `anchored_now` across `"updates"` projection page appends; verify `windowed: true` expansion measurement in `object-list.js` so expanding `"Associated events"` inside a virtualized list updates variable row heights smoothly without scroll jumps. |
| **Activity/Events tab UI** | `src/metabrowser/builtin_plugins/folder/activity-model.js`, `activity-view.js`, `activity.css`, `pulse-digest-rows.js` | Verb-first wide-row layout; pre-collapsed **`Associated events (N)`** toggle and nested child list (with stack PR sub-grouping); `windowed: true` and `IntersectionObserver` infinite scroll with neutral-spinner paging footer, source-horizon divider, and window-expansion end footer; `"Show raw events"` (`grouped=0`) toggle and provenance links (`via #42`). |
| **Overview panel** | `src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js`, `pulse-digest-rows.js`, `pulse.css` | `selectOverviewEvents` Tier-1/Tier-2 milestone selector and verb-first Overview digest rows reusing the single-source verb descriptor, badge tokens, and shared comment-tally cue. |
| **Architecture and design docs** | `docs/design-system.md`, `docs/project/architecture/arch-object-model.md`, `arch-interface-files.md`, `arch-plugin-github.md`, `arch-plugin-github-interface.md`, `arch-parity-registry.md` | Document AST-enforced loading rules, canonical 4-density Issue/PR presentation model, `Event/v1` `associated` fields, verb-first row grammar, virtualized infinite scroll, and updated parity rows. |

### API Changes

#### `GET /api/updates`

- **New query parameter:** `grouped=1|0` (default `1`).
  - `grouped=1`: runs R1–R6 subsumption; higher-level events carry their subsumed
    lower-level events in `associated` (`associated_count`, `associated_truncated`).
    When `kinds` explicitly selects only lower-level kinds (Tier 2 or Tier 3),
    subsumption automatically lifts for those matching kinds and attaches
    `detail.parent_event` provenance links.
  - `grouped=0`: returns the flat unsubsumed stream (keeping only exact cross-source
    deduplication, such as duplicate `tag-created` rows) with `detail.parent_event`
    provenance links attached to every event that would be subsumed under `grouped=1`.
- **New `UpdatesResponse` fields:**
  - `anchored_now: int`: UTC epoch seconds used to bound the query; clients pass
    `now=<anchored_now>` on subsequent `after=<cursor>` requests to keep pagination
    generation-stable across minute ticks.
  - `grouped: bool`: echoes whether subsumption was applied.
  - `raw_counts_by_kind: dict[str, int]`: pre-kind counts across the ungrouped stream so
    lower-level filter chips (`Commits`, `Branches and Tags`) display the exact number
    of items the reader will see upon clicking them.
- **Extended `EventRow` fields:**
  - `tier: Literal[1, 2, 3]`: elevation tier.
  - `verb: str`: canonical past-tense verb phrase (e.g., `"merged"`, `"landed stack"`,
    `"published release"`).
  - `associated_count: int = 0`: total number of subsumed lower-level events (omitted or
    `0` when none).
  - `associated: tuple[EventRow, ...] = ()`: inline subsumed events up to
    `UPDATES_INLINE_ASSOCIATED_MAX` (omitted when empty to keep wire envelopes compact).
  - `associated_truncated: bool = False`: `true` when additional associated events must
    be fetched via `GET /api/updates/item`.
- **Cursor evolution (`v2`):**
  - `v2:<16-hex-generation>:<base64url([updated_at, type, id_hash, span_before_s])>`
    supports seamless multi-span Git commit continuation when `CommitsUpdateSource`
    reaches `UPDATES_COMMITS_CAP`.

#### `GET /api/updates/item`

- Resolves **both** `type=update` (returning `member_summaries`) and `type=event`
  (returning the full un-truncated `associated_events: tuple[EventRow, ...]` list when
  `associated_truncated` was `true` on the feed row).

## Implementation Plan

Work is organized into four focused, independently reviewable phases, starting with
Phase 0 prerequisites before the Events model changes.

### Phase 0: Prerequisite Design-System Principles, Loading Gate, Unified Issue/PR Presentation, and Automatic Scroll Pagination

- [x] **Phase 0A: Loading-state cleanup and AST gate**
  - [x] Fix `/pulls` and `/issues` overview headers (`github-list-chrome.js:632`) to
    replace inline `"Refreshing…"` text with `mb.createLoadingProgress("updating", ...)`
    in `.view-header-line`.
  - [x] Convert all remaining audited inline status-text violations (`issue-page.js`,
    `issues-panel.js`, `pull-page.js`, `pull-files-view.js`, `agents/home.js`,
    `agents/home-model.js`, `agents/session.js`, `static/app.js`,
    `static/revision-ages.js`, `static/plugin-sdk-views.js`, `static/search-palette.js`,
    `static/source-freshness.js`, `static/health-status.js`) per decisions D1 and D2.
  - [x] Narrow `renderIndexProgress` to accept a typed factual count descriptor (never a
    bare `"Scanning…"` string) and drop the visible `message` argument from
    `treeLazyLoadingHtml`.
  - [x] Upgrade `tests/test_loading_states.py` and
    `tests/dom/reader-message-literals.mjs` to AST-scan all progressive status verbs in
    visible text sinks across JS and HTML templates with an empty debt allowlist (`{}`)
    and negative probes.
  - [x] Add a crisp upper-right checkmark stroke (matching the `[14..21, 3..9]`
    upper-right slot of `gitPullRequestClosed`’s `×` and inheriting
    `--github-pull-merged` purple) to `gitMerge` in
    `src/metabrowser/builtin_plugins/github/pull-state.js` (and any mirrored activity
    glyph) and update `docs/design-system-icons.md`, making merged completion
    unmistakably distinct from unmerged closed PRs per Principle 10.
  - [x] Restructure `docs/design-system.md`’s top-level **Principles** section (1–10,
    adding Principles 7–10) into the uniform **high-level principle and concrete
    examples** format, and clarify “Loading States Are Shapes, Not Sentences” and
    “Refreshing Content” so synthetic `"Refreshing…"` text is explicitly forbidden and
    the AST gate is cited.
- [x] **Phase 0B: Canonical Issue and Pull Request presentation model**
  - [x] Create `src/metabrowser/builtin_plugins/github/entity-presentation.js` defining
    `GitHubEntityDescriptor`, `pullCommentsCount`, and the shared `renderCommentTally`
    primitive (Lucide `message-square` glyph, tabular numeral, optical centerline
    alignment, accessible name, and constituent breakdown tooltip on `/pull/<N>`).
  - [x] Update `issues-panel.js` and `pulls-panel.js` compact nav rows so both show
    **only the author’s profile icon (avatar)**—not their full name—followed immediately
    by `[💬 N]` (hidden when `0`, using already-indexed `comments_count`), keeping the
    author’s full name in tooltips, accessible names, Overview wide rows, and full
    detail pages.
  - [x] Align `issues-page.js` and `pulls-page.js` overview wide rows onto the shared
    entity descriptor and `renderCommentTally` (keeping semantic review verdicts and no
    raw `len(reviews)` count).
  - [x] Update `issue-page.js` and `pull-page.js` detail headers and sticky scroll bars
    to share one unified header layout carrying `[💬 N comments]` (always shown,
    including `[💬 0 comments]`, with chat icon and smooth conversation anchor) on full
    headers and compact `[💬 N]` (hidden when `0`) on sticky bars.
  - [x] Add `tests/test_github_entity_presentation.py`, update browserless DOM sessions
    and Chrome layout tests, and document the 4-density Issue/PR presentation contract
    in `docs/design-system.md` and `arch-plugin-github-interface.md`.
- [x] **Phase 0C: Automatic scroll-driven pagination across lists and dropdowns**
  - [x] Add `mb.mountInfiniteScrollSentinel` to `static/plugin-sdk-views.js` (and
    `static/types.d.ts`) with `IntersectionObserver` lookahead, short-viewport refill,
    Phase-0A neutral spinner, error `Retry` pause, and `AbortSignal` cleanup.
  - [x] Convert Network Events dropdown and Event Log timeline
    (`event_log/event-log-views.js`) from `Show more (<N> left)` to automatic
    scroll-driven fetching in both compact popover and full-page modes.
  - [x] Convert `/pulls` and `/issues` overview pages (`github/github-list-chrome.js`),
    Issues sidebar (`github/issues-panel.js`), Contributors directory
    (`folder/contributors-view.js`), Agent session log (`agents/session.js`), and
    expanded Pulse Releases list (`folder/pulse-view.js`) to
    `mb.mountInfiniteScrollSentinel`.
  - [x] Add `### Automatic Scroll-Driven Pagination` right beside
    `### Automatic Live Updates` in `docs/design-system.md` and enforce it with
    `test_no_manual_pagination_buttons_in_lists` in `tests/test_design_vocabulary.py`
    (allowing only the bounded huge-file raw partial-content exception in
    `static/plugin-sdk-views.js`), plus DOM and Chrome scroll-paging tests for the
    Network Events popover and converted lists.

### Phase 1: Structured Events Model, Signal Enrichment, and Subsumption Engine

- [x] Define the canonical event taxonomy, `EventTier`, and single-source verb table in
  `src/metabrowser/updates/verbs.py` and extend `EventRow` / `UpdatesResponse` /
  `UpdateItemResponse` in `src/metabrowser/updates/models.py` and `registry.py`.
- [x] Enrich `src/metabrowser/builtin_plugins/github/activity.py`: parse
  `PullRequestReviewCommentEvent` and `PullRequestEvent` `ready_for_review`, attach
  `IssuesEvent` closer actors onto `IssuesUpdateSource` `issue-closed`, enable
  `include_stacks=True` in `_SharedUpdatesSnapshot`, and clean subject titles across
  `sources.py` and `activity.py` so titles never bake in verbs.
- [x] Implement pure deterministic subsumption
  (`src/metabrowser/updates/subsumption.py`) covering rules R1–R6 (Release → Tag, PR
  Merged → Commit and Branch Deleted, PR Opened → Branch Created and Initial Push, PR
  Closed → Branch Deleted, Open-PR push context, Stack Landed / Stack Opened → Member
  PRs), plus `grouped=1|0` and `detail.parent_event` provenance.
- [x] Add `anchored_now` and `v2` multi-span Git continuation cursors in `clump.py`,
  `composer.py`, `sources.py`, and `routes.py`, plus full `associated_events` resolution
  in `GET /api/updates/item`.
- [x] Update and expand unit tests (`test_updates_clump.py`, `test_updates_routes.py`,
  `test_github_activity.py`, new `test_updates_subsumption.py`) and CLI API goldens
  (`cli-api-updates.tryscript.md`, `cli-github-activity.tryscript.md`).

### Phase 2: Infinite-Scrolling Activity/Events Tab and `"Associated events"` Disclosures

- [x] Update `"updates"` projection in `src/metabrowser/static/plugin-sdk-views.js` to
  pin `anchored_now` across `after` pagination calls and surface non-disruptive stale
  notifications instead of resetting scroll depth mid-feed.
- [x] Verify and harden `mb.objects.mountList` (`src/metabrowser/static/object-list.js`)
  for `windowed: true` with dynamically expanding/collapsing inline child disclosures so
  variable-height re-measurement keeps scroll position and focus stable.
- [x] Update `activity-model.js`, `activity-view.js`, `activity.css`, and
  `pulse-digest-rows.js`:
  - Verb-first wide-row layout using the shared verb/badge descriptor and Phase 0B
    comment-tally cue (zero verb duplication in titles).
  - Pre-collapsed **`Associated events (N)`** toggle on every `EventRow` with
    `associated_count > 0` (synchronous inline render when complete, lazy
    `/api/updates/item` fetch when truncated; sub-grouped PR and commit/ref layout for
    landed stacks; live contributor identity normalization).
  - `windowed: true` and `IntersectionObserver` infinite scroll on `#preview-pane`,
    neutral-spinner next-page footer (`createLoadingProgress("updating", ...)`), retry
    notice, end-of-window expansion control (`30d` to `90d` / `All`), and inline
    source-horizon dividers where GitHub `/events` ends.
  - Honest filter chip counts (`raw_counts_by_kind`), `"Show raw events"` toggle
    (`grouped=0`), and `"via #42"` / `"via Release vX"` provenance links when viewing
    ungrouped lower-level events.
- [x] Update browserless DOM session (`tests/dom/activity-session.js`), golden
  (`tests/golden/cli-ui-activity.tryscript.md`), and headless Chrome tests
  (`tests/test_activity_chrome.py`) including multi-page infinite scroll, virtualized
  disclosure stability, and light/dark theme checks.

### Phase 3: High-Signal Overview Highlights, Architecture Docs, and Parity Alignment

- [x] Implement `selectOverviewEvents` in `repo-pulse-panel.js` to prioritize Tier-1
  workflow milestones (stacks landed, releases, PRs opened/merged/closed, issues,
  comments) and standalone Tier-2 Git events while filtering out Tier-3 ref noise when
  higher-level events exist, with graceful local-Git fallback.
- [x] Upgrade `paintRecentActivityList` (`pulse-digest-rows.js`) and `pulse.css` to
  render crisp verb badges, entity refs (`Stack #N`, `#N`, `vX.Y.Z`, short SHA), shared
  comment-tally cues, and preserved actor avatars on Overview rows, verified against
  `docs/design-system.md` optical centerline and single-line overflow rules.
- [x] Update `docs/design-system.md`, `arch-object-model.md`, `arch-interface-files.md`,
  `arch-plugin-github.md`, `arch-plugin-github-interface.md`, and
  `arch-parity-registry.md` in the same change, plus `tests/dom/repo-pulse-session.js`,
  `tests/golden/cli-ui-repo-pulse.tryscript.md`, and `tests/test_repo_pulse_chrome.py`.

## Testing Strategy

- **AST loading-state gate (`tests/test_loading_states.py`):**
  - Positive and negative probes proving every progressive status verb (`Loading…`,
    `Refreshing…`, `Fetching…`, `Checking…`, `Scanning…`, template literals) fails in
    visible text sinks while `aria-label`, `sr-only`, `createLoadingProgress`,
    `mountOperationalStatus` (`state: "working"`), tooltips, input placeholders, and
    factual measured counts pass.
  - Zero-debt invariant asserting `KNOWN_VISIBLE_LOADING_TEXT == {}`.
- **Issue and Pull Request presentation contract
  (`tests/test_github_entity_presentation.py` and DOM sessions):**
  - Verify `GitHubEntityDescriptor`, `pullCommentsCount` parity between catalog and
    `PullRecord`, avatar-only author rendering (no visible full name) with `[💬 N]`
    immediately following the profile icon in both Issue and Pull Request compact nav
    rows, and presence of `.github-comment-count` with Lucide `message-square` glyph
    across all four densities (`nav`, `overview`, `detail`, `sticky`), plus headless
    Chrome optical centerline and narrow-pane overflow checks.
- **Pure Python Events invariant tests (`tests/test_updates_subsumption.py`,
  `test_updates_clump.py`, `test_updates_routes.py`, `test_github_activity.py`):**
  - Property and edge-case tests for every subsumption rule (R1–R6): release with tag,
    tag without release, PR open/merge/close with branch creation and deletion, reused
    branch names across two sequential PRs (never cross-claimed), 5-PR stack landing vs.
    1-PR partial stack merge, inline PR diff comment clumping, issue-closer enrichment,
    and `grouped=0` provenance round-trips.
  - Multi-span pagination invariance: walking all pages at `limit=10` and `limit=50`
    across a repository exceeding `UPDATES_COMMITS_CAP` yields the exact same ordered
    row sequence with zero duplicates, zero skips, and stable `generation` across
    simulated clock ticks when `anchored_now` is pinned.
  - Single-source verb parity test checking that every token in `CANONICAL_UPDATE_KINDS`
    has a complete descriptor in both Python (`updates/verbs.py`) and JavaScript
    (`activity-model.js`).
- **CLI API goldens (`tests/golden/cli-api-updates.tryscript.md`,
  `tests/golden/cli-github-activity.tryscript.md`):**
  - Pin `grouped=1` (with `associated` events), `grouped=0` (with `parent_event`
    provenance), `anchored_now`, multi-span cursor continuation, and `/api/updates/item`
    for `type=event`.
- **Browserless interaction sessions (`tests/dom/activity-session.js`,
  `tests/dom/repo-pulse-session.js`, `tests/dom/github-pulls-session.js`,
  `tests/dom/github-issues-session.js`):**
  - Exercise verb-first row descriptions, pre-collapsed `"Associated events"` toggle
    expand/collapse (inline and lazy `/api/updates/item`), keyboard `→`/`←` disclosure,
    infinite-scroll sentinel trigger, `anchored_now` minute-boundary immunity,
    source-horizon divider placement, lower-level filter ungrouping with provenance,
    Overview Tier-1 milestone selection, and Phase 0 loading-shape and comment-tally
    invariants.
- **Headless Chrome verification (`tests/test_activity_chrome.py`,
  `tests/test_repo_pulse_chrome.py`, `tests/test_github_pulls_chrome.py`,
  `tests/test_github_issues_chrome.py`):**
  - Verify real `#preview-pane` scrolling triggers `IntersectionObserver` page loads
    past 50 items with bounded virtualized DOM node counts, zero scroll jump when
    expanding `"Associated events"`, zero horizontal overflow on wide and narrow panes,
    preserved avatar `<img>` identity, and AA contrast in light and dark themes.
- **Automatic scroll-pagination gate (`tests/test_design_vocabulary.py` and DOM/Chrome
  sessions):**
  - `test_no_manual_pagination_buttons_in_lists` verifies zero `"Show more"` /
    `"Load more"` buttons exist across shipped browser scripts and templates outside the
    bounded huge-file partial-content exception (`.metabrowser-load-more` in
    `static/plugin-sdk-views.js`).
  - Behavioral tests for `mb.mountInfiniteScrollSentinel` (lookahead trigger,
    short-viewport refill, error `Retry` pause, disposal) and scroll-triggered loading
    in the Network Events popover (`event-log-views.js`), `/pulls`, `/issues`, Issues
    sidebar, Contributors, Agent session log, and expanded Pulse releases.
- **Full repository gate:** `make verify` (formatting, Ruff, BasedPyright, Biome, strict
  `tsconfig.json`, `check_parity`, `public_hygiene`, full test suite, audits, and
  installed-wheel smoke tests).

## Rollout Plan

- Land Phase 0 (0A loading compliance and AST gate, 0B unified Issue/PR presentation)
  first as a clean, independently reviewed PR stack so every subsequent phase builds on
  the enforced design-system invariants.
- Land Phases 1, 2, and 3 as focused, independently reviewed PR stacks (each green on
  `ci-ok` and verified locally in both default browser and native macOS `WKWebView`
  before merge).
- Add user-visible changelog fragments under `changelog.d/` covering the Phase 0
  presentation and loading-state polish and the upgraded Events/Activity model, infinite
  scrolling, associated-event disclosures, and Overview highlights.
- No cache migration or manual user setup is required: existing SQLite WAL catalogs and
  `ProviderBlobStore` caches already store `comments_count` and work immediately on
  upgrade; new `EventItem` fields (`PullRequestReviewCommentEvent`, `ready_for_review`)
  populate automatically on the next conditional GitHub activity refresh.

## Decisions (Resolved)

All ten design decisions across Phase 0 and Phases 1–3 were reviewed and resolved on
2026-12-29:

| ID | Topic | Decision | Rationale |
| --- | --- | --- | --- |
| **D1** | User-triggered target waits (`source-freshness.js`, `app.js` grouping, `search-palette.js`) | **Strict shape-only everywhere** | Delayed neutral spinner or breathing placeholder only; visible text alongside a spinner is strictly for measured numeric counts (`~1,200 files scanned`, `34 of 120 checked`). Keeps the AST gate unambiguous with zero allowlist entries (`{}`). |
| **D2** | Cloud Status popover `"Refreshing"` chip (`health-status.js:4238`) | **Neutral spinner glyph or factual `"Active"`** | Even diagnostic popovers follow the design system, keeping the AST gate allowlist completely empty (`{}`). |
| **D3** | Zero-comment display (`commentsCount === 0`) | **Hide `0` in Nav and Overview; always show on Detail headers** | Keeps Nav and Overview lists scannable so active discussions stand out, while full `/issue/<N>` and `/pull/<N>` headers always show explicit comment state (`[💬 0 comments]`). |
| **D4** | Detail-page header comment format | **`[💬 5 comments]` on full headers; compact `[💬 5]` elsewhere** | Explicit noun and icon on spacious `/issue/<N>` and `/pull/<N>` headers; compact `[💬 5]` across nav, overview, sticky bar, and Activity rows. |
| **D5** | Pull Request comment count and review modeling | **Total discussion comments (`totalCommentsCount`); semantic review verdicts (no raw review count)** | Matches GitHub’s PR list badge (issue comments, inline review comments, and non-empty review bodies) across every surface, with constituent object breakdown in detail tooltips; avoids noisy raw `len(reviews)` counts inflated by inline wrapper reviews while keeping semantic review verdicts (`Approved`, `Changes requested`, `Review required`, and per-reviewer rail icons) clear and faithful to GitHub’s true model. |
| **D6** | Tab naming and shortcut | **Keep `Activity` (`Y`, `#activity`)** | Preserves existing muscle memory and URLs while staying distinct from the diagnostic **Event Log**. |
| **D7** | Overview `Recent Activity` row count | **Keep `4` rows (`OVERVIEW_PREVIEW_LIMIT`)** | Tier-1 subsumption fills all 4 slots with high-signal milestones while keeping README visible above the fold. |
| **D8** | Lower-level filter ungrouping and flat view | **Auto-ungroup on `Branches and Tags` and `Commits` (with `"via #42"` provenance), plus subtle `"Raw"` (`grouped=0`) toggle** | Natural drill-down on lower-level chips plus a full flat chronological view exposing every real underlying Git and GitHub object type on demand. |
| **D9** | Filter chip set | **Add dedicated `Comments` chip; keep `Stacks` under `Pull Requests` (or show `Stacks` chip when cached stacks exist)** | Makes high-level review and discussion activity directly filterable without cluttering narrow toolbars. |
| **D10** | Default time window on `Activity` tab | **Default to `All`** (verified against page-1 latency bounds) | Virtualized infinite scrolling only fetches 50 rows on page 1, so quieter repositories scroll smoothly into older history without hitting an artificial 30-day fence. |

## References

- [Repository pulse, contributors, activity feed, issues, and comprehensive overviews](plan-2026-12-14-repository-pulse-and-overview.md)
- [GitHub issues browsing and pull request parity](plan-2026-12-24-github-issues-and-pr-parity.md)
- [Badge, chip, and icon system rigor](plan-2026-12-24-badge-chip-and-icon-system-rigor.md)
- [Pulls and Issues overview page navigation and parity](plan-2026-12-28-pulls-and-issues-overview-pages.md)
- [Optical vertical alignment and View on GitHub button polish](plan-2026-12-28-optical-vertical-alignment-and-github-button.md)
- [Object data model, store, and views](../../architecture/arch-object-model.md)
- [Files interface implementation](../../architecture/arch-interface-files.md)
- [GitHub plugin architecture](../../architecture/arch-plugin-github.md)
- [GitHub plugin interface](../../architecture/arch-plugin-github-interface.md)
- [Parity registry](../../architecture/arch-parity-registry.md)
- [Design system](../../../design-system.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
