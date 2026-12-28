# Feature: GitHub Issues Browsing and Pull Request Parity

**Date:** 2026-12-24 (last updated 2026-12-27)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Done (epic `mb-hbtv` closed).
All three phases (13 pull requests) merged to `main` on 2026-12-26: Phase 1 (`mb-07ky`;
#1200–#1204), Phase 2 (`mb-vwkd`; #1212–#1216), and Phase 3 (`mb-iny2`; #1218–#1220).
Expands and replaces the Phase 4 and Phase 5 sketches in
[Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](plan-2026-12-14-repository-pulse-and-overview.md)
and builds directly on Object Model Phase 1 (`mb-ihv9`), with all four design decisions
(`ID-1`–`ID-4`) settled as Option A. Post-merge list-chrome parity and tab-switch
stabilization also landed in #1265 (`8c7750175`; `mb-anlr`, `mb-nzhc`, and `mb-vijg`),
unifying `/pulls` and `/issues` empty-state layout and summary tallies through shared
chrome and eliminating cross-tab flicker and layout shift.
Three separate follow-up beads remain tracked independently: `mb-14z0` (prune deleted or
transferred issues on completed sweeps), `mb-03dc` (`WeakKeyDictionary` scoping for
`pull_files_route._FILE_JOBS`), and `mb-1w9n` (grouped `added N commits` runs on PR
Conversation and per-row `<>` browse-at-commit buttons on `/pull/<n>/commits`).

## Overview

Metabrowser can browse GitHub pull requests across a sidebar panel (`Pulls`), a wide-row
collection page (`/pulls`), and a full detail page (`/pull/<n>`), backed by a unified
SQLite WAL catalog, a content-addressed blob store, and the `mb.objects` store.
It does not yet support browsing GitHub issues, and its pull-request list, conversation,
and commit surfaces still omit controls, metadata, and visual consistency that GitHub’s
own pages provide.

This plan delivers complete read-only GitHub Issues browsing beside Pull Requests while
bringing **both** Issues and Pull Requests to systematic visual and functional parity
with GitHub.com, using `github.com/jlevy/metabrowser` as the live reference model:

- **Parallel `Issues` (`I`) navigation tab, `/issues` wide-row page, and `/issue/<n>`
  detail page**, sharing the same object model (`metabrowser.objects`, `mb.objects`,
  `mb.objects.mountList`, `mb.mountViewHeaderFrame`), unified SQLite WAL catalog
  (`sources/<slug>/pulls/catalog.sqlite3`), Model 3 `ProviderBlobStore`, rate-limit
  governor, offline `GET` / async `POST` contract, and flicker-free loading discipline
  established by `stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch`.
- **Shared list, filter, sort, conversation, and metadata-rail components** extracted
  once inside `builtin_plugins/github/` so Pull Requests and Issues never drift into
  parallel renderers or duplicated caching logic.
- **Systematic Pull Request parity upgrades** shipped on the same shared primitives:
  in-list FTS5 search, faceted filters (Author, Labels, Assignees, Milestones, Reviews,
  Draft/Merged), sort and order controls, comfortable/compact density toggle, comment
  counts and assignee/milestone/stack/check cues on wide rows, a responsive 15 rem
  right-hand metadata rail on `/pull/<n>` and `/issue/<n>`, sticky condensed scroll
  headers, author association and bot badges, reactions, edited cues, comment permalinks
  and fragment scrolling, minimized-comment disclosures, full GitHub lifecycle and
  cross-reference timeline events, chronologically threaded inline review discussions
  with resolved/unresolved status, bidirectional `#N` autolinking, and enriched hover
  link previews.
- **Dedicated Pull Request `Commits` (`M`) tab (`/pull/<n>/commits` and
  `/pull/<n>/commits/<sha>`) and unified commit and mention visual vocabulary**:
  day-grouped PR commits with expandable bodies, normalized authors, check status,
  per-commit diff stats, copyable 7-character SHAs, and in-PR single-commit diffs with
  `Prev` and `Next` navigation on both mirrors and checkout overlay stores—paired with a
  cross-surface audit unifying how commits, short SHAs, `#N` numbers, refs, and
  cross-reference mentions render across Pull Requests, Issues, Pulse, Activity,
  Contributors, and Guided Review.
- **Repository-wide integration**: automatic hiding of the `Issues` tab when GitHub
  reports `hasIssuesEnabled: false`, unified `#` Quick Search across cached PRs and
  issues offline, in-app `/issues` and `/issue/<n>` links across `Overview`, `Pulse`
  (`L`), `Activity` (`Y`), and `Contributors` (`C`), SQLite-backed exact
  `issue_velocity` and `IssuesUpdateSource`, full `github.com/<o>/<r>/issues` and
  `/issues/<n>` URL reduction, `metab` CLI parity, and lockstep macOS app contract
  updates.

## Goals

- Give GitHub repositories with Issues enabled a first-class, offline-capable `Issues`
  (`I`) sidebar tab, `/issues` wide-row page, and `/issue/<n>` page built on the exact
  object model, WAL storage, blob cache, and visual vocabulary used by Pull Requests.
- Close the concrete visual and functional gaps between Metabrowser’s Pull Request
  surfaces and GitHub.com’s live Pull Request list, detail, and Commits pages by
  building shared primitives that serve both PRs and Issues.
- Establish one consistent, test-enforced visual vocabulary for commits, short SHAs,
  `#N` entity mentions, branch refs, and cross-references across Pull Requests, Issues,
  Pulse, Activity, Contributors, and Guided Review.
- Keep `GET` routes strictly offline with zero filesystem side effects across all four
  WAL on-disk states, keep `gh` spending bounded by `gh_budget.py` and shared
  conditional `If-None-Match` probes, and add zero eager startup JavaScript bytes on
  plain folders.
- Maintain complete CLI and functional UI parity (`metab show`, `metab api`,
  `metab open`, `devtools/check_parity.py`, `tests/test_github_drawn_from_disk.py`, and
  browserless Node DOM sessions) and lockstep macOS app contract alignment.

## Non-Goals

- **Mutating GitHub actions.** Metabrowser stays read-only: creating or editing issues
  and pull requests, posting comments or reviews, toggling reactions, changing labels,
  assignees, or milestones, merging, closing, and sign-in or Copilot CTAs remain on
  GitHub.com via `View on GitHub`.
- **GitHub Projects board views or Discussions.** Project board memberships can appear
  as read-only pills in the metadata rail when present on an issue or pull request, but
  browsing full Projects tables, Milestones management pages, or Discussions belongs to
  separate plans.
- **Replacing the Pulls sidebar virtualization or PR diff/checks pipelines.** The
  Changes, Docs, Checks, Guided Review, and Stack pages keep their existing comparison
  and readiness pipelines; PR parity upgrades focus on the list surfaces (`/pulls` and
  the Pulls tab), the shared header, metadata rail, and Conversation surface, and the
  new PR Commits tab.
- **Speculative compatibility layers.** Internal `/api/plugin/github/*` envelopes,
  `window.metabrowser`, and built-in manifests ship as one artifact and update together
  in one commit.

## Background

### Baseline on `stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch`

Commit `3fe4ae44c` (Layers 1–12 of Formal Stack #1147) puts all foundational pieces in
place:

- **Unified WAL catalog and hybrid blob store (`pull_catalog.py`,
  `cache/local_sqlite.py`, `cache/provider_blobs.py`):**
  `sources/<slug>/pulls/catalog.sqlite3` runs at `CATALOG_SCHEMA = 8`
  (`CHECKPOINT_SCHEMA = 2`, `CATALOG_PROJECTION = 2`) with zero `flock`, zero
  `PROCESS_HANDLES`, `BEGIN IMMEDIATE` short transactions, a four-case read-only
  zero-side-effect `GET` matrix, `pulls_fts` (trigger-free external-content FTS5),
  `pull_ops`, `repo_ops`, `blob_meta`, `repo_metadata`, `commit_attributions`,
  `contributor_profiles`, a warm `(epoch, revision)` RAM overlay, and post-backfill
  `VACUUM`. Large detail payloads live in Model 3 `ProviderBlobStore` under
  `sources/<slug>/pulls/blobs/<h[:2]>/<h>.json`.
- **Object Data Model Phase 1 (`objects/common.py`, `static/plugin-sdk-views.js`,
  `static/view-header.js`, `static/object-list.js`, `github/pulls-page.js`):**
  `GITHUB_OBJECT_TYPES` already reserves `"issue"`, `mb.objects` provides
  repository-scoped typed storage, monotonic atomic facet lanes, collections, and
  ref-counted projections, `mb.mountViewHeaderFrame` renders the shared `.view-header`
  frame, and `mb.objects.mountList` provides variable-height virtualized lists with
  keyed DOM reuse, collapsible sections, and roving keyboard navigation.
- **Pulse P3.7.1 and P3.7.2 performance and flicker discipline (`gh.py`, `activity.py`,
  `releases.py`, `pulls-panel.js`, `repo-pulse-panel.js`):** `gh_account` coalesces
  concurrent account checks and caches verified logins via `reuse_verified_account()`,
  `RefreshCoordinator` isolates lightweight tab refreshes in `pulse_slot()` and
  `selected_pulse_slot()`, hot GitHub `GET` routes memoize pre-encoded JSON bytes behind
  double-checked SQLite cache tokens, and hidden Pulls panel startup defers until
  `metabrowser:overview-primary-settled` (bounded by `HIDDEN_PREFETCH_CEILING_MS`) so
  Overview paints without contention or placeholder flicker.
- **Unified status outcomes and compatibility (`pull_record.py`,
  `plugin-sdk-views.js`):** `REFRESH_OUTCOMES`, `REFRESH_OUTCOME_POLICIES`, and
  `mb.mountOperationalStatus` own all offline, auth, rate-limit, and `newer_cache`
  (`Reset saved data`) messaging with mandatory event-log `Details` disclosures.
- **Repository Pulse surfaces (`builtin_plugins/folder/`, `src/metabrowser/updates/`):**
  `Overview` (`Pulse Overview` and `Recent Activity`), `Pulse` (`L`), `Activity` (`Y`),
  and `Contributors` (`C`) already define `issue` KPIs, `issue_velocity`, and
  `CANONICAL_UPDATE_KINDS` (`issue-opened`, `issue-closed`, `issue-comment`), currently
  linking externally to github.com and relying on bounded `/events`.
- **Settled keymap decision (`OD-8`):**
  [Object Data Model, Views, and View State](../active/plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)
  settled `I` as the global shell key for `Issues` and `D` (Details) as the reassigned
  view key for `sqlite` and `fsqlite` `Info` (freeing `i` without colliding with
  `pull-request` `Docs` `d`, which lives on a different kind).

### Live GitHub.com Parity Audit (`jlevy/metabrowser`)

Read-only inspection of `https://github.com/jlevy/metabrowser` on 2026-12-24 across
`issues`, `issues/1008`, `issues/420`, `issues/1187`, `pulls`, `pull/1189`, `pull/1179`,
`pull/1179/commits`, `pull/1189/commits`, and
`pull/1179/commits/b26cfdf99e4251a4990db1303a9293a3a301281e` establishes the exact
parity target. GitHub’s modern Issues and Pull Requests list pages share one unified
visual grammar, detail pages share a two-column Conversation plus right-hand metadata
rail layout, and PR commits use consistent inline and tabbed representations linking to
`/pull/<n>/commits/<sha>`.

#### List Pages (`github.com/jlevy/metabrowser/issues` and `/pulls`)

| GitHub.com element | Current Metabrowser PRs | Issues and PR Parity Plan |
| --- | --- | --- |
| Repository nav tab with count (`Issues 3`, `Pull requests 35`), hidden if Issues disabled | `Pulls` (`P`) sidebar tab; no `Issues` tab; `repo_metadata` lacks `hasIssuesEnabled` | Add `hasIssuesEnabled` to `repo_metadata`; add parallel `Issues` (`I`) tab hidden when disabled; keep visible with empty state when enabled with 0 issues |
| State tabs with counts (`Open`, `Closed`; Metabrowser also offers `All`) | Present on Pulls sidebar and `/pulls`; no Draft/Merged or Completed/Not planned sub-filter | Keep `Open`, `Closed`, and `All` tabs with tabular counts on both; add state sub-filters (`Draft`, `Ready`, `Merged`, `Unmerged` on PRs; `Completed`, `Not planned` on Issues) |
| In-list search box (`Search issues` / `Search pull requests`) with clear `(×)` | Absent on Pulls sidebar and `/pulls` (only Quick Search `T` searches PR titles, capped at 12) | Add shared debounced search input backed by SQLite FTS5 (`pulls_fts`, `issues_fts`) and `#N` lookup, plus URL `?q=` sync |
| Faceted filter menus (`Author`, `Labels`, `Milestones`, `Assignees`, plus `Types` on Issues and `Reviews` on PRs) | Absent | Add shared `mb.filterControls.menuHtml` dropdown menus powered by cached catalog facets and SQLite query filters |
| Sort and order controls (`Created on`, `Last updated`, `Total comments`, `Reactions` on Issues; `Newest` / `Oldest`) | Hardcoded `updated_at DESC` | Add shared `Sort` menu with `Created on`, `Last updated`, `Total comments`, and `Reactions` plus `Newest` / `Oldest` order backed by SQLite indexes |
| Display density toggle (Comfortable / Compact) | `/pulls` supports `density` parameter internally, no UI toggle | Expose 2-button Comfortable / Compact segmented toggle on `/pulls` and `/issues` via `mb.filterControls` |
| Row line 1: state glyph, bold title, colored labels, issue type badge | State glyph, `#N`, medium-weight clipped title (no tooltip), clipped labels (no `+N`) | Fix `.github-pull-wide-title-text` to `--weight-bold` with `tipWhenCut`; add `+N` label overflow chip; color labels directly from catalog; add Issue Type badge (`Task`/`Bug`/`Feature`) on Issue rows |
| Row line 2: `#N`, author (`Owner`/`Bot` cue), state-appropriate relative age (`opened` / `merged` / `closed`), milestone, stack `<pos>/<total>`, CI checks `<passed>/<total>`, review decision, sub-issues / linked PRs | Author, `head → base`, `updated_at`, `+X −Y` diff lines, combined readiness glyph | Preserve Metabrowser’s `+X −Y` and `head → base` strengths; add state-appropriate age, milestone pill, stack position badge, separate review-decision and CI check cues on PRs, and sub-issues (`2/5`) and linked-PR cues on Issues; support optional stack grouping on `/pulls` |
| Row right column: stacked assignee avatars, speech-bubble comment count (hidden when 0) | Absent | Add stacked assignee avatars (up to 3) and comment count glyph and number (omitted when 0) in reserved trailing slots with zero layout shift |
| Empty states (`No open issues`, `No results matched your search`, `Issues are disabled`) | `/pulls` hardcodes `"No pull requests match this filter."` even on empty repos | Differentiate zero-item repository, zero-match active filter (with Clear filters action), disabled Issues, and offline/unauthenticated states |

#### Detail Pages (`github.com/jlevy/metabrowser/issues/<n>` and `/pull/<n>`)

| GitHub.com element | Current Metabrowser `/pull/<n>` | Issues and PR Parity Plan |
| --- | --- | --- |
| Header: title, muted `#N`, state badge (`Open`/`Draft`/`Merged`/`Closed` or `Open`/`Completed`/`Not planned`), author summary line, copy-link / `View on GitHub` | Strong PR header (state badge, readiness, stack chip, `head → base`, Browse code, Change Size, Diff Summary, `View on GitHub`); header labels clip horizontally | Reuse shared `.view-header` chrome for `/issue/<n>` with issue state badge (`Open`, `Completed`, `Not planned`) and comment count; move full wrapped labels into the metadata rail while keeping concise summary cues in the header |
| Sticky condensed header on scroll | Absent | Add subtle sticky header bar on scroll for both `/pull/<n>` and `/issue/<n>` showing state pill, truncated title, `#N`, and key context |
| PR tab bar with counts (`Conversation`, `Commits N`, `Checks`, `Files changed`) | `Guided Review`, `Conversation`, `Docs`, `Changes`, `Checks` with no counts and no `Commits` tab (`urls.py` drops `/commits` onto the front page) | Keep Metabrowser’s tab set and add **`Commits` (`M`)** between `Conversation` and `Docs`/`Changes`, with live tabular counts (`Conversation`, `Commits`, `Changes`, `Checks`); Issues open directly on single Conversation view with no tab bar |
| Two-column layout: Conversation (~70%) and right-hand metadata rail (~30%) | Single-column `.page-reading-column` only; missing Reviewers, Assignees, Milestone, Projects, Relationships, Development, Participants, Lock | Add shared 15 rem right-hand metadata rail on wide panes (`@container`, collapsing cleanly on narrow panes): PR rail (`Reviewers`, `Assignees`, `Labels`, `Projects`, `Milestone`, `Development` linked issues, `Participants`, `Lock`); Issue rail (`Assignees`, `Labels`, `Type`, `Projects`, `Milestone`, `Relationships` parent/sub-issues, `Development` linked PRs, `Participants` omitted when 0 human participants, `Lock`) |
| Description and comment cards: avatar, login, `Bot` pill, `Owner`/`Member`/`Contributor`/`Author` association badges, `edited` indicator, permalink timestamp (`#issuecomment-<id>`), reactions bar, minimized-comment disclosure | Avatar, login, timestamp, inert KPress Markdown, Mermaid diagrams, Guided Review card; missing association/bot badges, edited cue, permalinks, reactions, minimized disclosures | Build all card features once in shared `conversation-view.js`: association and `Bot` badges, `edited` indicator, clickable permalink anchors with fragment scroll, reactions bar (`👍 👎 😄 🎉 😕 ❤️ 🚀 👀`), and collapsible minimized-comment disclosures |
| Inline review comments and thread resolution (PR-only) | Dumped in one `"Review comments"` block at bottom of Conversation; no resolved/unresolved status or suggested-change rendering | Thread inline review comments chronologically under their parent `Review` card with resolved/unresolved state badges, collapse toggle for resolved threads, and `suggestion` diff rendering |
| Chronological timeline events | Only 3 types (`commit`, `comment`, `review`), capped at 200 items | Expand shared timeline model and rail to render lifecycle (`closed` with `state_reason`, `reopened`, `merged` with commit link, `draft`/`ready`, `auto-merge`), metadata (`labeled`/`unlabeled`, `assigned`, `milestoned`, `renamed`, `base changed`, `force-pushed`, `branch deleted`, `locked`/`pinned`), review requests (`requested`/`removed`/`dismissed`), and cross-references (`referenced` commits, `cross-referenced` PRs and issues linking in-app) |
| GFM prose: code-block copy button, `<details>` disclosure, `[!NOTE]` callouts, `#N` cross-references, hover link previews | Inert KPress, Mermaid, and relative repo path links; no `#N` autolinking; `/issues/<n>` stays external; hover previews lack issues and show only title/state for PRs | Add `#N` / `owner/repo#N` / `GH-N` autolinking resolving via local SQLite `pulls` and `issues` catalogs to `/pull/<n>` or `/issue/<n>`; localize `issues`, `stack`, `pull/<n>/commits`, and `#issuecomment-<id>` links in `repository-links.js`; add Issue hover previews and enrich PR and commit hover previews |

#### Pull Request Commits Tab and Single-Commit View (`github.com/jlevy/metabrowser/pull/1179/commits` and `/pull/1189/commits`)

| GitHub.com element | Current Metabrowser PRs | PR Commits Tab and Vocabulary Plan |
| --- | --- | --- |
| `/pull/<n>/commits` tab with day-grouped commit list (`Commits on Dec 24, 2026` on a left vertical rail with commit-node icon) | Absent (`PULL_ROUTE_TABS` omits `"commits"`; `counterpart.py` notes no Commits tab exists) | Add `/pull/<n>/commits` (`Commits` tab, key `M`) with day-grouped cards along the timeline rail, sourced from the local store (`comparison.base..comparison.head`) with conditional-ETag REST `pulls/<n>/commits` fallback |
| Commit row: bold title link to `/pull/<n>/commits/<sha>`, inline `...` body toggle (expanding between title and author), author avatar and login, `committed <age>`, inline CI checks (`✓ 3 / 10`, `● 8 / 23`), right-aligned 7-char monospace SHA, copy-full-SHA button, and `<>` browse-repository-at-commit button | Conversation commit rows render ungrouped plain lines linking externally to GitHub with a GitHub mark, showing no author avatar, no expandable body, no check icon, no copy button, and no diff stats | Render full commit rows on `/pull/<n>/commits` using Metabrowser’s `.git-commit-sha` (`SHORT_COMMIT_CHARS`), `mb.titleNodes`, normalized `mb.actorIdentity`, expandable KPress/preformatted commit body and muted `.git-commit-trailers`, per-commit `+add −del` when local store is ready, inline check status, delegated `data-mb-copy` SHA button, and `Browse code` (`<>`) pin-switch button |
| Single-commit PR view (`/pull/<n>/commits/<sha>`): commit summary card, `Prev` and `Next` commit navigation, file tree, and single-commit diff | `repository-links.js` maps `/pull/<n>/commits/<sha>` to `/commit/<sha>`, which loses PR navigation and fails on checkouts for fork commits absent from the working checkout’s `.git` | Add `/pull/<n>/commits/<sha>` served from the PR’s repository store (`GET pull-commit-comparison`) so mirrors and checkouts (including fork PRs) render the commit’s full diff, rendered Markdown diffs, `renderCommitSummary` header, `Prev` and `Next` controls, and `View all changes` link |
| Conversation inline commit grouping (`added N commits` with commit-node mark, avatar, title, `...` body, compact check icon, and 7-char SHA linking to `/pull/<n>/commits/<sha>`) plus `force-pushed` (`[branch]` from `<sha>` to `<sha>`) and `merged commit <sha> into [main]` events | Single flat commit rows linking externally to GitHub; no force-push, merge-commit, or deleted-branch timeline rows | Group consecutive Conversation commits under `added N commits` linking in-app to `/pull/<n>/commits/<sha>`, and render `force-pushed`, `merged commit`, and `deleted branch` events using `mb.refChip` and `.git-commit-sha` |

## Design

### Approach

Extend Metabrowser’s existing four-layer pipeline (`address → kind → model → view`) and
three object-model primitives (`Object`, `Collection`, `Projection`) symmetrically
across Issues and Pull Requests, extracting shared modules rather than cloning Pull
Request code:

```text
GitHub REST & GraphQL (via gh.py, gh_budget.py, gh_lanes.py, reuse_verified_account)
  │
  ▼
Unified WAL catalog.sqlite3 (CATALOG_SCHEMA = 9)  +  Model 3 ProviderBlobStore
  ├─ pulls + pulls_fts + pull_status + pull_ops      ├─ pull_record / pull_timeline / pull_commits
  ├─ issues + issues_fts + issue_ops                 ├─ issue_record / issue_timeline
  ├─ repo_metadata (+hasIssuesEnabled, types,        └─ repo_labels / repo_stacks / …
  │  milestones) + repo_ops (issue_checkpoint, …)
  │
  ▼  Strictly offline, zero-side-effect GET routes  |  Same-origin single-flight POST jobs
  ├─ GET/POST /api/plugin/github/pulls{,-refresh}       (upgraded filters, sorts, facets, summary)
  ├─ GET/POST /api/plugin/github/issues{,-refresh}      (parallel catalog & filter engine)
  ├─ GET/POST /api/plugin/github/issue{,-refresh}       (full record + closed-issue vouching)
  ├─ GET      /api/plugin/github/issue-markdown         (shared pull_text_render.py worker)
  ├─ POST     /api/plugin/github/issue-timeline         (shared timeline event projection)
  ├─ GET/POST /api/plugin/github/issues-prefetch        (visible-first background warming)
  ├─ GET/POST /api/plugin/github/pull-commits{,-refresh} (local store + REST fallback)
  └─ GET      /api/plugin/github/pull-commit-comparison  (in-PR single-commit diff)
  │
  ▼  Shared browser modules (zero eager startup bytes on plain folders)
  ├─ mb.objects types ("pull-request", "issue") + collections ("pulls", "issues")
  ├─ github-list-chrome.js  ──► pulls-page.js (/pulls)   & issues-page.js (/issues)
  │                         ──► pulls-panel.js (Pulls P) & issues-panel.js (Issues I)
  ├─ github-ui.js + conversation-view.js + metadata-rail.js + pull-commits-view.js
  │                         ──► pull-page.js (/pull/<n>) & issue-page.js (/issue/<n>)
  └─ Shell & Pulse: main-tabs.js, search-controller.js, repository-links.js,
                    link-previews.js, Overview, Pulse (L), Activity (Y), Contributors (C)
```

### Object Model and Value Primitives

Defined with closed Pydantic v2 models (`extra="forbid"`, `frozen=True`) in
`src/metabrowser/objects/common.py` and `src/metabrowser/builtin_plugins/github/`:

- **Shared value sub-objects (`src/metabrowser/objects/common.py`):**
  - `IssueState`: `Literal["open", "closed"]`
  - `IssueStateReason`: `Literal["completed", "not_planned", "reopened", "duplicate"]`
  - `ReviewDecision`: `Literal["approved", "changes_requested", "review_required"]`
  - `AuthorAssociation`:
    `Literal["owner", "member", "collaborator", "contributor", "first_timer", "first_time_contributor", "mannequin", "none"]`
  - `MilestoneSummary`:
    `{number: int, title: str, state: Literal["open", "closed"], due_on: UtcTimestamp | None, open_issues: int | None, closed_issues: int | None}`
  - `IssueTypeSummary`: `{name: str, color: str | None, description: str | None}` (Note:
    live GraphQL inspection on 2026-12-24 confirmed GitHub `issueType.color` is an enum
    token such as `"YELLOW"`, `"RED"`, `"BLUE"`, `"GRAY"`, `"GREEN"`, `"PURPLE"`,
    `"PINK"`, `"ORANGE"`, not a 6-digit hex string; normalize to lowercase enum tokens
    and map to OKLCH badge tokens in CSS.)
  - `SubIssuesSummary`: `{total: int, completed: int, percent_completed: int}`
  - `ReactionGroup`: `{content: ReactionContent, count: int}` (GitHub’s eight standard
    reactions: `+1`, `-1`, `laugh`, `hooray`, `confused`, `heart`, `rocket`, `eyes`;
    omitted when `count == 0`)
  - `LinkedEntityRef`:
    `{type: Literal["pull-request", "issue"], number: int, title: str, state: str, state_reason: IssueStateReason | None, href: str, repository: str | None}`
- **`IssueListRow` and `IssueSummary(ObjectHeader)` (`github/issue_list.py`):**
  - Header: `type: "issue"`, `id: str(number)`, `href: f"/issue/{number}"`, `title`,
    `updated_at`, `actor` (`Actor` with `contributor_id: f"gh:{login}"`, `is_bot` set
    from GraphQL `author.__typename == "Bot"` or trailing `[bot]`—live GraphQL check on
    `#1187` confirmed GraphQL returns `login: "github-actions"` with `__typename: "Bot"`
    and no `[bot]` suffix).
  - Summary fields: `number`, `state`, `state_reason`, `created_at`, `closed_at`,
    `labels: tuple[Label, ...]` (carrying `color` and `description` directly from
    GraphQL), `assignees: tuple[Actor, ...]`, `milestone: MilestoneSummary | None`,
    `issue_type: IssueTypeSummary | None`, `comments_count: int`,
    `reactions_count: int`, `sub_issues: SubIssuesSummary | None`, `locked: bool`,
    `pinned: bool`, `author_association: AuthorAssociation | None`.
- **Upgraded `PullListRow` and `PullRequestSummary(ObjectHeader)`
  (`github/pull_list.py`):**
  - Keeps every Phase 1 field and adds the symmetric parity fields: `comments_count`,
    `reactions_count`, `assignees: tuple[Actor, ...]`,
    `milestone: MilestoneSummary | None`, `review_decision: ReviewDecision | None`,
    `author_association: AuthorAssociation | None`, `author_is_bot: bool`, and full
    `Label{name, color, description}` directly from the GraphQL catalog read (keeping
    backward reading of bare string label entries via `bare_labels` for rows cached
    under projection 2 until refreshed).
- **`mb.objects` browser store registration (`github/issues-page.js`,
  `github/pulls-page.js`):**
  - `objects.registerType("issue", { scope: "repository", normalize: normalizeIssueObject })`
  - `objects.registerCollection("issues", ...)` sharing the active Issues sidebar
    controller (or standalone session on cold `/issues` load)
  - `objects.registerView("issue", "wide-row", { describe: describeIssueWideRow, paint: paintIssueWideRow })`
  - Facets on `issue`: `description`, `conversation`, `metadata`, `relationships`,
    `timeline` (parallel to `pull-request`’s `changes`, `readiness`, `stack`, `checks`).

### Storage, Exact SQL DDL, and Caching (`CATALOG_SCHEMA = 9`, `CATALOG_PROJECTION = 3`)

All Issue and upgraded PR catalog state lives inside the existing per-source WAL
database `sources/<slug>/pulls/catalog.sqlite3` via `cache/local_sqlite.py` (never a
second SQLite file, never `source_alias_lock`, never `.refresh.json` sidecar files).

#### Exact DDL Additions for `CATALOG_SCHEMA = 9`

```sql
-- 1. Issues relational catalog table (decoupled from PR checkpoint.revision)
CREATE TABLE issues(
  number INTEGER PRIMARY KEY,
  state TEXT NOT NULL,
  state_reason TEXT,
  updated_at TEXT NOT NULL,
  created_at TEXT NOT NULL,
  closed_at TEXT,
  comments_count INTEGER NOT NULL DEFAULT 0,
  reactions_count INTEGER NOT NULL DEFAULT 0,
  author TEXT NOT NULL DEFAULT '',
  milestone TEXT NOT NULL DEFAULT '',
  issue_type TEXT NOT NULL DEFAULT '',
  labels_text TEXT NOT NULL DEFAULT '',
  assignees_text TEXT NOT NULL DEFAULT '',
  locked INTEGER NOT NULL DEFAULT 0,
  pinned INTEGER NOT NULL DEFAULT 0,
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL
);
CREATE INDEX issues_updated_number ON issues(updated_at DESC, number DESC);
CREATE INDEX issues_state_updated_number ON issues(state, updated_at DESC, number DESC);
CREATE INDEX issues_created_number ON issues(created_at DESC, number DESC);
CREATE INDEX issues_state_created_number ON issues(state, created_at DESC, number DESC);
CREATE INDEX issues_comments_number ON issues(comments_count DESC, number DESC);
CREATE INDEX issues_reactions_number ON issues(reactions_count DESC, number DESC);
CREATE INDEX issues_author_number ON issues(author COLLATE NOCASE, number DESC);

-- 2. Trigger-free external-content FTS5 index (safe under DEFENSIVE + trusted_schema=OFF)
CREATE VIRTUAL TABLE issues_fts USING fts5(
  title, author, labels_text, milestone, issue_type,
  content='issues', content_rowid='number', tokenize='unicode61'
);

-- 3. Per-issue tiny operational state (record_refresh, record_timing, timeline_refresh)
CREATE TABLE issue_ops(
  kind TEXT NOT NULL,
  number INTEGER NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL,
  body TEXT NOT NULL,
  PRIMARY KEY(kind, number)
);

-- 4. Symmetric scalar columns and indexes added to pulls (in-place ALTER TABLE from v8)
ALTER TABLE pulls ADD COLUMN created_at TEXT NOT NULL DEFAULT '';
ALTER TABLE pulls ADD COLUMN comments_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN reactions_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pulls ADD COLUMN milestone TEXT NOT NULL DEFAULT '';
ALTER TABLE pulls ADD COLUMN review_decision TEXT NOT NULL DEFAULT '';
ALTER TABLE pulls ADD COLUMN labels_text TEXT NOT NULL DEFAULT '';
ALTER TABLE pulls ADD COLUMN assignees_text TEXT NOT NULL DEFAULT '';
CREATE INDEX pulls_created_number ON pulls(created_at DESC, number DESC);
CREATE INDEX pulls_state_created_number ON pulls(state, created_at DESC, number DESC);
CREATE INDEX pulls_comments_number ON pulls(comments_count DESC, number DESC);
CREATE INDEX pulls_reactions_number ON pulls(reactions_count DESC, number DESC);
```

- **Decoupled `issue_checkpoint`:** Stored in `repo_ops` under key `"issue_checkpoint"`
  (holding `IssueCatalogState`: `schema_version`, `projection_version`, `source`,
  `reader`, `repository_id`, `epoch`, `revision`, `totals`, `cached`, `cursors`,
  `covered`, `done`, `backfill_cursor`, `backfill_capped`, `watermark`, `delta_*`).
  Committing an issue page never touches `checkpoint` or bumps PR `checkpoint.revision`,
  leaving PR warm overlays and Pulls windows untouched.
- **In-place upgrade (`_UPGRADES`):** Every prior schema (`1, 3, 4, 5, 6, 7, 8`)
  upgrades in place inside one `BEGIN IMMEDIATE` transaction, backfilling the new
  `pulls` scalar columns (`created_at`, `labels_text`, etc.)
  from `pulls.body`, creating `issues`, `issues_fts`, and `issue_ops`, and advancing
  `PRAGMA user_version = 9`. `pulls_fts` keeps its existing `(title, author, head_ref)`
  columns so in-place upgrade from v6–v8 requires zero virtual-table drop/recreate;
  multi-label and milestone filters use exact SQL predicates over `labels_text` /
  `milestone` / `assignees_text` (delimited with `\n` sentinels:
  `'\n' || lower(name) || '\n'`) so label `"bug"` never false-matches `"debug"`.
- **Model 3 Tier 2 `ProviderBlobStore` kinds:**
  - `issue_record` (`entity_key = "<n>"`): validated `IssueRecord` JSON blob written via
    3-step Write-Ahead Blob and Pointer-Last `BEGIN IMMEDIATE` CAS commit, bounded by
    measured text budgets matching `pull_record.py`.
  - `issue_timeline` (`entity_key = "<n>"`): validated timeline projection keyed by
    `_issue_discussion_revision`, mirroring `pull_timeline`.
  - `pull_commits` (`entity_key = "<n>"`): cached REST `pulls/<n>/commits` fallback list
    for checkouts without an attached Git store.
  - All new `*_SCHEMA` constants are allowlisted in
    `tests/test_versioned_store_compatibility.py`, and all new in-process warm overlays,
    unwritten stamps, and route memos register in `_clear_process_caches`
    (`pull_record.py`) so `POST /api/plugin/github/cache-clear` removes every trace.

#### Measured GraphQL Queries and Point Budgets (2026-12-24 on `jlevy/metabrowser`)

Live probes against `github.com/jlevy/metabrowser` on 2026-12-24 established exact
GraphQL costs:

- **`REPO_PULSE_META_QUERY` (`repo_metadata.py`)**: adding `hasIssuesEnabled`,
  `issueTypes(first: 20) { nodes { name color description } }`, and
  `milestones(first: 20, states: OPEN) { totalCount nodes { number title state dueOn openIssues: issues(states: OPEN) { totalCount } closedIssues: issues(states: CLOSED) { totalCount } } }`
  keeps **`rateLimit.cost = 1`** (zero extra points).
- **`PullsCatalog` (`pull_list_refresh.py`)**: 100 rows per page (`85.3 KB` measured on
  `jlevy/metabrowser`, well under `GH_API_MAX_BYTES`). Adding `authorAssociation`,
  `reviewDecision`, `author.__typename`, `labels { name color description }`,
  `milestone`, and `totalCommentsCount` stays **`rateLimit.cost = 1`**; adding
  `assignees(first: 10)` and `reactions { totalCount }` brings a 100-row page to
  **`rateLimit.cost = 2`** (0.02 points per row, identical per-row cost to 50-row
  1-point pages while halving round trips).
- **`IssuesCatalog` (`issue_list_refresh.py`)**: 100 rows per page with
  `hasIssuesEnabled`, `stateReason`, `locked`, `authorAssociation`,
  `author { login __typename avatarUrl(size: 40) }`,
  `labels(first: 100) { nodes { name color description } pageInfo { hasNextPage } }`,
  `assignees(first: 10) { nodes { login avatarUrl(size: 40) } }`, `milestone`,
  `issueType { name color description }`,
  `subIssuesSummary { total completed percentCompleted }`, `comments { totalCount }`,
  and `reactions { totalCount }` costs **`rateLimit.cost = 2`** per 100-row page (or
  **`cost = 1`** for 50 rows).
- **Zero-duplication ETag probing:** `pull_list_probe.py` already probes
  `repos/<o>/<r>/issues?state=all&sort=updated&direction=desc&per_page=1` with
  `If-None-Match` (free `304`), covering updates to both issues and pull requests.
  `issue_list_refresh.py` shares that probe so having both Pulls and Issues open never
  doubles probe calls.
  Single-issue probing reuses `repos/<o>/<r>/issues/<n>` under `MAX_PROBES_IN_FLIGHT`.
- **Closed-issue catalog vouching (`issue_freshness.py`) and bounded backfill:** A
  cached closed `IssueRecord` whose `updated_at` matches a current `issues` catalog row
  is vouched `current` offline.
  `issue_list_refresh.py` syncs all open issues plus a bounded newest-first window of
  closed issues (`MAX_BACKFILL_ISSUES = 2000`, tuned at the Phase 1 measurement gate;
  older closed issues open on demand via `/issue/<n>`).
- **Account coalescing and route memoization:** Both Issues and Pulls refresh paths
  adopt Pulse P3.7.1’s `reuse_verified_account()` (`gh.py`) and pre-encoded JSON route
  memoization behind double-checked SQLite cache tokens (`activity.py` / `releases.py`
  pattern), obeying `gh_budget.py`, `gh_lanes.py`, and `Unwritten` fallbacks on
  read-only caches.

### API Changes and Wire Contracts

All routes live under `/api/plugin/github/` in `builtin_plugins/github/manifest.toml`,
enforce offline-only `GET` and same-origin async `POST`, use
`http_caching.build_scoped_etag`, and are registered in
`tests/test_github_route_table.py` and `tests/test_github_drawn_from_disk.py`.

#### Shared Filter, Sort, and Keyset Pagination Grammar (`github/catalog_query.py`)

Both `GET /api/plugin/github/issues` and `GET /api/plugin/github/pulls` share one strict
query-parameter validator and deterministic SQLite keyset pagination module:

| Parameter | Values | Applies to |
| --- | --- | --- |
| `state` | `open` (default), `closed`, `all` | Both |
| `substate` | PRs: `draft`, `ready`, `merged`, `unmerged`; Issues: `completed`, `not_planned` | Both |
| `q` | Free-text FTS5 + `#N` search string (max 256 bytes); when combined with `mode=quick` or existing Quick Search calls, answers fast top-12 completions | Both |
| `author` | GitHub login (case-insensitive exact match on `author`) | Both |
| `label` | Repeatable (up to 8 labels; AND intersection over sentinel-delimited `labels_text`) | Both |
| `assignee` | GitHub login or `none` (unassigned) | Both |
| `milestone` | Milestone title or `none` | Both |
| `type` | Issue type name or `none` | Issues |
| `review` | `approved`, `changes_requested`, `review_required` | PRs |
| `sort` | `updated` (default on Pulls), `created` (default on Issues, matching GitHub), `comments`, `reactions` | Both |
| `order` | `desc` (default), `asc` | Both |
| `limit` | Integer `0..MAX_WINDOW` (`1000`) | Both |
| `after` | Opaque keyset cursor `v1:<generation>:<sort>:<order>:<primary>:<number>` (or legacy numeric PR cursor while migrating callers in one commit) | Both |

Both responses return the canonical five-key collection envelope (`rows`, `next_after`,
`complete`, `truncated`, `generation`) plus
`{state, reason, source, reader, totals, cached, matched, facets, freshness, last_refresh, has_issues_enabled}`
where `facets` provides bounded cached distinct
`{authors, labels, assignees, milestones, types?}` for filter dropdown menus without
extra requests.

#### New GitHub Issues Routes (Phases 1 and 2)

| Route | Method | Storage | Behavior |
| --- | --- | --- | --- |
| `issues` | `GET` | `catalog.sqlite3` (`issues`, `issues_fts`, `repo_ops`, `repo_metadata`) | Offline filtered/sorted collection window and Quick Search returning canonical `IssueSummary` rows plus `totals`, `cached`, `facets`, `freshness`, `last_refresh`, and `has_issues_enabled`. Never calls `gh`. |
| `issues-refresh` | `POST` | `catalog.sqlite3` (`issues`, `issues_fts`, `repo_ops`) | Starts or joins single-flight resumable catalog scan and bounded backfill behind `RefreshCoordinator`, `gh_budget`, and shared `/issues?per_page=1` ETag probe. Returns `202` (`started`/`joined`) or `200` (`not_due`). |
| `issue` | `GET` | `ProviderBlobStore` (`issue_record`), `catalog.sqlite3` (`issue_ops`, `issues`, `repo_labels`) | Offline single-issue envelope carrying `record` (`IssueRecord`), `freshness`, `record_revision`, `repository_labels`, `labels_pending`, `last_refresh`, and `has_issues_enabled`. Supports `warm=1`. Never calls `gh`. |
| `issue-refresh` | `POST` | `ProviderBlobStore` (`issue_record`), `catalog.sqlite3` (`issue_ops`) | Single-flight conditional REST + 1-point GraphQL enrichment refresh of one issue’s metadata, comments, reactions, relationships, linked PRs, and participants. Accepts `{number, retry?, held?}`. Preserves last-known-good blob on failure. Returns `202` or `200`. |
| `issue-markdown` | `GET` | `ProviderBlobStore` (`issue_record`) | Renders `part=body` or `part=issue_comment/<id>` as inert HTML through shared `pull_text_render.render_inert_markdown` in `markdown_projection_worker`, with `#N` cross-reference markers and content-keyed caching. Never calls `gh`. |
| `issue-timeline` | `POST` | `ProviderBlobStore` (`issue_timeline`), `catalog.sqlite3` (`issue_ops`) | Bounded GraphQL `issue.timelineItems` projection keyed by `_issue_discussion_revision` (supports `cached_only: true`). Shares timeline event models with `pull-timeline`. |
| `issues-prefetch` | `GET`, `POST` | In-memory lane and `ProviderBlobStore` | Reports or replaces the visible-first Issue prefetch lane behind `gh_budget` (`speculative`), mirroring `pulls-prefetch`. |

#### Upgraded Pull Request Routes and New PR Commits Routes (Phases 1–3)

- **`GET /api/plugin/github/pulls`:** Adopts `catalog_query.py` and upgraded
  `PullRequestSummary` rows plus cached `facets`.
- **`GET /api/plugin/github/pull` and `POST /api/plugin/github/pull-refresh`:** Upgrade
  to `PULL_RECORD_SCHEMA = 3` / `PULL_RECORD_PROJECTION = 3` carrying `assignees`,
  `requested_reviewers`, `requested_teams`, `milestone`, `participants`, comment
  `reactions`, `author_association`, `author_is_bot`, `locked`, `active_lock_reason`,
  and comment permalinks from the existing conditional REST reads at **zero extra REST
  calls**, while GraphQL `PullCore` (`reactionGroups`) and `MetabrowserPullTimeline`
  carry PR description `reactions` (`description_reactions`), `closing_issues`,
  `review_threads` resolution state (`is_resolved`, `is_outdated`, `resolved_by`),
  `description_edited_at`, and per-comment `last_edited_at`/`is_minimized`/
  `minimized_reason` inside the existing 1-point GraphQL timeline query (preserving
  `request_count = 6` and `POINTS_PER_RECORD = 4`).
- **`POST /api/plugin/github/pull-timeline`:** Expands `itemTypes` to include
  `PULL_REQUEST_COMMIT`, `ISSUE_COMMENT`, `PULL_REQUEST_REVIEW`, `CLOSED_EVENT`,
  `REOPENED_EVENT`, `MERGED_EVENT`, `CONVERT_TO_DRAFT_EVENT`, `READY_FOR_REVIEW_EVENT`,
  `LABELED_EVENT`, `UNLABELED_EVENT`, `ASSIGNED_EVENT`, `UNASSIGNED_EVENT`,
  `MILESTONED_EVENT`, `DEMILESTONED_EVENT`, `RENAMED_TITLE_EVENT`,
  `BASE_REF_CHANGED_EVENT`, `HEAD_REF_FORCE_PUSHED_EVENT`, `HEAD_REF_DELETED_EVENT`,
  `REVIEW_REQUESTED_EVENT`, `REVIEW_REQUEST_REMOVED_EVENT`, `REVIEW_DISMISSED_EVENT`,
  `CROSS_REFERENCED_EVENT`, `REFERENCED_EVENT`, `CONNECTED_EVENT`, `DISCONNECTED_EVENT`,
  `LOCKED_EVENT`, `UNLOCKED_EVENT`, `AUTO_MERGE_ENABLED_EVENT`, and
  `AUTO_MERGE_DISABLED_EVENT`.

| Route | Method | Storage | Behavior |
| --- | --- | --- | --- |
| `pull-commits` | `GET` | Local repository store (`comparison.base..comparison.head`) or `ProviderBlobStore` (`pull_commits`) and `pull_ops('commits_refresh')` | Offline-only commit list for PR `#n`: reads ordered commits (subject, body, trailers, author/committer, timestamps, parent OIDs, and exact per-commit `+add −del` and file counts) directly from the attached mirror or checkout store when available, falling back to cached GitHub REST `pulls/<n>/commits` blobs when no store is attached, enriched with cached check-rollup status. Never calls `gh` or fetches Git. |
| `pull-commits-refresh` | `POST` | `ProviderBlobStore` (`pull_commits`), `pull_ops('commits_refresh')` | Single-flight conditional-ETag refresh of `repos/<o>/<r>/pulls/<n>/commits` (up to GitHub’s 250-commit cap) when the local store cannot list the PR’s commits, behind `RefreshCoordinator`, `gh_budget`, `gh_lanes`, and `reuse_verified_account()`. Returns `202` (`started`/`joined`) or `200` (`not_due`). |
| `pull-commit-comparison` | `GET` | Local repository store (`host.pulls.git_dir`) | Admits any commit OID in PR `#n`’s cached comparison (`comparison.base..comparison.head`) and serves its first-parent File Diff Format comparison via `diff/sidekick.py:comparison_at` (with `pull-rendered-diff` and `pull-image` support), working identically on mirrors and checkout overlay stores (including fork commits absent from a working checkout’s `.git`). Never fetches or acquires a store on `GET`. |

### Unified Visual Vocabulary for Commits, Mentions, and Cross-References

Pull requests, issues, Pulse, Activity, Contributors, Commits, and Guided Review all
mention commits, pull requests, issues, stacks, and refs.
Auditing the current codebase against
[Short Commit IDs](../../architecture/arch-interface-git-history.md#short-commit-ids),
[Branch Chips](../../architecture/arch-interface-git-history.md#branch-chips),
[Titles](../../architecture/arch-plugin-github-interface.md#titles), and
[Pull Request Numbers](../../architecture/arch-plugin-github-interface.md#pull-request-numbers)
reveals concrete visual drift resolved systematically through shared primitives rather
than per-surface CSS:

| Vocabulary element | Canonical rule | Drift observed today | Unified fix |
| --- | --- | --- | --- |
| **Short commit ID (`.git-commit-sha`)** | Always 7 characters (`SHORT_COMMIT_CHARS` / `mb.shortCommit`), `--font-mono`, `--muted`, `font-size-adjust: var(--font-sans-ex-height)`, inheriting line size, hover underline keeping muted gray, never a shaded pill; full 40-char ID via delegated `data-mb-copy` or link | `pull-page.js` Conversation commits link **externally to GitHub** with a GitHub mark (`mb.decorateExternalLink`); `pulse-digest-rows.js` places SHA *after* title in `Overview` `Recent Activity` vs. *before* title in `Activity` clumped rows, `Contributors`, and `guided-review.js`; only `renderCommitSummary` has a copy-SHA button | Introduce one shared `commitRef` / `commitRow` helper (`github-ui.js` and on-demand `sdk-views` bundle, zero eager bytes): commits inside a PR link in-app to `/pull/<n>/commits/<sha>` and commits outside a PR link in-app to `/commit/<sha>` (with no external GitHub mark when locally reachable); align digest-row slot order to leading `.git-commit-sha`, `mb.titleNodes` title, normalized `mb.actorIdentity`, and right-aligned `mb.ageLabel` (`Ages End the Row`), and place right-aligned `.git-commit-sha`, delegated `data-mb-copy`, and `<>` browse button on full PR Commits tab cards |
| **Commit, PR, and Issue titles** | Bold (`--weight-bold`) in `--text`, always passed through `mb.titleNodes` so conventional-commit prefixes (`feat(scope):`) stay regular (`.title-prefix`) | `pulls-page.js` inherits `.mb-object-slot-title` `--weight-medium` without `tipWhenCut`; `pulse-digest-rows.js` (`paintRecentActivityList`, `buildActivityMemberList`, `renderDigestLinkRow`) assigns plain `.textContent`, dropping `.title-prefix` across Overview, Activity, and Contributors | Route every commit, PR, and issue title across `/pulls`, `/issues`, PR Commits, Conversation, Overview, Activity, and Contributors through `mb.titleNodes` with `--weight-bold` and `tipWhenCut` where ellipsized |
| **Entity numbers (`#N`) and cross-reference mentions** | Bold (`--pull-number-weight`) in `--text` with tabular numerals wherever `#N` identifies a PR or Issue; structured cross-references use one scannable order | `pulse-tab.css` (`.folder-pulse-ref-pull-number`) styles `#N` in `color: var(--muted)` at regular weight; `#N` in prose is not autolinked; `github.com/.../issues/<n>` and `github.com/.../stack/<n>` stay external in `repository-links.js` | Apply `--pull-number-weight` and `--text` across all PR and Issue identifier surfaces (including `.folder-pulse-ref-pull-number`, `/issues`, `/issue/<n>`, Quick Search, metadata rail, and timeline cross-references). Introduce one shared `entityMention` primitive for timeline cross-references, metadata-rail `Development`/`Relationships`, and hover cards: `[state glyph] [bold title via mb.titleNodes] [#N bold] [muted repo if cross-repo · age]` |
| **Branch and tag refs in timelines** | Always `mb.refChip` / `mb.mergeRefs` (`.git-ref`, fixed `--git-ref-font-size`, `--compact-chip-height`, `--radius-tag`) | Timeline currently lacks branch-deleted, base-changed, and force-push events | Every branch or tag in PR and Issue timelines (`force-pushed [branch] from <sha> to <sha>`, `merged commit <sha> into [main]`, `deleted the [branch] branch`, `changed base`) uses `mb.refChip(..., { kind: "remote", menu: false })` and `.git-commit-sha` |
| **Actors, avatars, and role badges** | `mb.actorIdentity` (preserved avatar `<img>` or `circle-user-round` fallback glyph, bold `.actor-name`) unified via `commit_attributions` and `contributor_profiles` across every user-facing surface; compact rows (Pulls/Issues sidebar, PR Conversation inline commits) still show the user’s avatar icon with accessible login/tooltip | Commits sidebar rows (`static/git-panel.js` `.git-graph-meta`) and commit hover cards (`renderCommitSummary` compact) render text-only names with no avatar icon; `/commit/<sha>` flashes the person glyph on first paint even when an avatar is cached; PR Conversation commit rows omit author avatars; stack menu members drop the avatar box when missing; cards lack `Owner`/`Member`/`Contributor`/`Author`/`Bot` role badges | Use `mb.actorIdentity` consistently wherever a user appears: add normalized avatar icons (with in-place live upgrade when contributor profiles settle and `circle-user-round` fallback) to Commits sidebar rows, commit hover cards, commit detail first paint, PR Conversation inline commit rows (`[commit-node] [avatar] [title] ...`), PR Commits tab rows, Issues sidebar rows, and stack menu members; standardize `.file-header-badge` role pills across PR and Issue cards and rows; pin the rule in `docs/design-system.md` ("Actor Identity") and `tests/test_design_vocabulary.py` |
| **Three coordinated commit densities** | One visual grammar across timeline, tab list, and detail page | Only standalone `/commit/<sha>` and flat external PR timeline lines exist | (1) **Conversation timeline:** consecutive commits group into `added N commits` runs on the 2 px vertical rail with commit-node mark, avatar, `mb.titleNodes` subject, optional `...` body toggle, compact check icon, and 7-char `.git-commit-sha` linking to `/pull/<n>/commits/<sha>`; (2) **PR Commits tab (`/pull/<n>/commits`):** day-grouped `.page-card` lists with author, relative age, expandable body and `.git-commit-trailers`, per-commit `+add −del`, inline check counts (`✓ 3/10`), 7-char `.git-commit-sha`, delegated copy-SHA button, and `<>` browse button; (3) **PR Single-Commit view (`/pull/<n>/commits/<sha>`):** shared `renderCommitSummary` header, `Prev` and `Next` bar, and diff plugin file cards |

### Shared Frontend Architecture, Tokens, and Loading Tiers

Zero new code enters the eager startup script path
(`devtools/check_startup_scripts.py`). All new GitHub modules live under
`src/metabrowser/builtin_plugins/github/` and load on demand, while
`static/issues-nav.js` joins the deferred `shell-tools` bundle gated on GitHub roots and
`static/issue-route.js` loads eagerly only on `/issues` and `/issue/` addresses.

1. **`builtin_plugins/github/issue-state.js`** (parallel to `pull-state.js`):
   - Three semantic states using Lucide v1.17.0 SVGs (registered in
     `docs/design-system-icons.md`):
     - `open`: `circle-dot`, `--github-issue-open` (OKLCH hue 148, matching
       `--github-pull-open`)
     - `completed` (`state: "closed"`, `state_reason: "completed"` or `null`):
       `circle-check`, `--github-issue-completed` (OKLCH hue 296, matching
       `--github-pull-merged`)
     - `not_planned` (`state: "closed"`, `state_reason: "not_planned"` or
       `"duplicate"`): `circle-slash`, `--github-issue-not-planned` (OKLCH hue 252,
       matching `--github-pull-draft`)
   - Exported from `builtin_plugins/github/index.js` alongside `pullStateIcon`.
2. **`builtin_plugins/github/github-ui.js`**:
   - Shared DOM/age/formatting helpers, label coloring (`labelColorProperties`,
     `labelChip`, shared lazy `GET /api/plugin/github/labels` cache), shared
     `.view-header` helpers, `commitRef`, `entityMention`, `authorAssociationBadge`,
     `botBadge`, `reactionsBar`, `minimizedDisclosure`, and `stickyHeaderBar`.
3. **`builtin_plugins/github/github-list-chrome.js`**:
   - Shared search bar, Open/Closed/All `.tab-btn` tabs with counts,
     `mb.filterControls.menuHtml` faceted menus (`Author`, `Labels`, `Assignees`,
     `Milestones`, `Types`/`Reviews`, `Sort` and `Order`), 2-button `Comfortable` /
     `Compact` density toggle, `Clear filters` control, full URL query sync, shared
     `mb.mountOperationalStatus`, persistent `Load more` footer, and truthful empty
     states—used by `/pulls`, `/issues`, `Pulls` sidebar, and `Issues` sidebar.
4. **`builtin_plugins/github/conversation-view.js`**:
   - Parameterized over `{ kind: "pull" | "issue", markdownRoute, ... }`. Owns the inert
     KPress Markdown queue and bounded LRU cache keyed by
     `(source, kind, number, part, text)`, `FIRST_SCREEN_AHEAD` / `DESCRIPTION_HOLD_MS`
     first-paint hold, sandboxed Mermaid diagram host, `repository-links.js` enhancement
     and `mb.previewLink`, avatar-preserving in-place card reconciliation, comment
     permalink anchors (`#issuecomment-<id>`, `#pullrequestreview-<id>`,
     `#discussion_r<id>`) with fragment landing, and the unified 2 px vertical timeline
     rail. Accepts optional PR-only slots from `pull-page.js` (grouped `added N commits`
     runs, `Review` cards with chronologically nested inline review threads,
     resolved/unresolved toggle, `suggestion` diff preview, and Guided Review / Stack
     Guide cards).
5. **`builtin_plugins/github/metadata-rail.js`**:
   - Responsive 15 rem wide-pane right rail (`@container` width `>= 68rem`, collapsing
     to a compact top metadata disclosure strip on narrow panes) in GitHub’s exact
     section order for PRs (`Reviewers`, `Assignees`, full wrapped `Labels`, `Projects`,
     `Milestone`, `Development`, `Participants`, `Lock`) and Issues (`Assignees`, full
     wrapped `Labels`, `Type`, `Projects`, `Milestone`, `Relationships`, `Development`,
     `Participants` omitted when 0 human participants, `Lock`).
6. **`builtin_plugins/github/pull-commits-view.js`**:
   - Day-grouped `/pull/<n>/commits` list view and `/pull/<n>/commits/<sha>`
     single-commit diff view (`← All commits`, `Commit k of N`, `Prev` / `Next`,
     `View all changes`, `renderCommitSummary` vocabulary, diff plugin + rendered
     Markdown diffs).

### Shell, Navigation, Keymap, Cross-Linking, and Ecosystem Integration

- **Main Tabs and Keymap (`OD-8`):** Reserve `"i"` globally in `keymap.py` for
  `Issues tab`; move `sqlite` and `fsqlite` `Info` view key from `i` to `d`. Add
  `issues` panel (`Files` `F` · `Pulls` `P` · `Issues` `I` · `Commits` `H`) in
  `main-tabs.js` and `server.py`. Omit at SSR when cached `has_issues_enabled === false`
  or remove dynamically via `removeNavPanel("issues")` on cold confirmation; defer
  hidden `Issues` startup until `metabrowser:overview-primary-settled`.
- **Quick Search (`search-controller.js`, `search-palette.js`):** Add `"issue"` to
  `RESULT_KINDS`, register `createIssueProvider`, make leading `#` search both cached
  PRs and cached Issues offline with `pullStateIcon` / `issueStateIcon`, and pre-warm on
  hover/selection (`pickIssue`).
- **Bidirectional `#N` Cross-Linking and Hover Previews:** Mark bare `#N`,
  `owner/repo#N`, and `GH-N` outside code spans in `pull_text_render.py`; resolve
  same-repo `#N` via local `pulls` and `issues` catalogs in `repository-links.js`
  alongside `issues`, `stack`, `pull/<n>/commits`, `pull/<n>/commits/<sha>`, and comment
  anchors. Add `"issue"` / `"issues"` hover previews and enrich PR and commit hover
  cards.
- **Overview, Pulse (`L`), Activity (`Y`), and Contributors (`C`):** Open Issues KPIs
  link in-app to `/issues` (hidden when disabled); `activity.py` computes exact
  SQLite-backed `issue_velocity` and registers `IssuesUpdateSource` emitting
  `href="/issue/<n>"`; `contributors.py` and `contributors-view.js` add
  `issues_by_login` and `recent_issues`.
- **Routing, Counterpart, CLI, and macOS App Contract:** Add `/issues`, `/issue/<n>`,
  `/pull/<n>/commits`, and `/pull/<n>/commits/<sha>` in `view_routes.py`, `urls.py`,
  `counterpart.py`, `cli/show_cli.py`, `cli/present.py` (`PresentKind`), `cache/urls.py`
  (`SelectionKind`), `cli/selection_href.py`, `cli/selection.py`,
  `cli/commands/fetch_cmd.py`, and update `apps/macos/metab-contract.toml`,
  `PresentPlan.swift`, and `tests/golden/app-contract.txt` in one lockstep commit in
  Phase 2.

### Settled Design Decisions (2026-12-24)

All four design decisions are settled as Option A:

1. **ID-1 (Settled: A):** Sidebar main-tab order is `Files` (`F`) · `Pulls` (`P`) ·
   `Issues` (`I`) · `Commits` (`H`), preserving existing positions and matching prior
   plans.
2. **ID-2 (Settled: A):** Sync all open issues plus a measured newest-first closed
   window (`MAX_BACKFILL_ISSUES`, with on-demand `/issue/<n>` and `#N` fetch for older
   closed issues).
3. **ID-3 (Settled: A):** Advance cleanly to `CATALOG_SCHEMA = 9` on top of
   `stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch` (Schema 8), leaving pre-release
   consolidation to `mb-s7nt`.
4. **ID-4 (Settled: A):** PR `Commits` tab shortcut key is `M` (Co**m**mits), verified
   collision-free with all shell keys, PR tab keys, and diff-toolbar keys (`L`, `N`,
   `Y`) in `tests/test_keymap.py`.

## Implementation Plan and PR Stack Boundaries

Work ships as **three independent formal GitHub stacks** (`gh stack init --base ...`),
each 3–5 reviewable PR layers (well within the 8-PR stack guideline), never one PR per
bead. Implementation beads are finer-grained tasks under the three Phase feature beads
(`mb-07ky`, `mb-vwkd`, `mb-iny2`).

### Phase 1 Stack (`mb-07ky`, Base: `stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch`)

| PR Layer | Branch | Bead | Reviewable acceptance boundary |
| --- | --- | --- | --- |
| **P1 Layer 1** | `stack/issues-p1-1-spec-and-catalog-schema` | `mb-kqxe` | Approved plan spec, `CATALOG_SCHEMA = 9` (`issues`, `issues_fts`, `issue_ops`, upgraded `pulls` scalar columns and indexes, in-place upgrades from v1–v8, pinned schema tests, RO 4-case matrix), and `repo_metadata` zero-cost additions (`hasIssuesEnabled`, `issueTypes`, `milestones`). |
| **P1 Layer 2** | `stack/issues-p1-2-catalog-refresh-and-routes` | `mb-cn8p` | Shared `objects/common.py` entity models, `issue_list.py` (`IssueSummary`), upgraded `pull_list.py` (`PullRequestSummary`), `issue_catalog.py`, `issue_list_refresh.py` (shared `/issues?per_page=1` ETag probe, `reuse_verified_account()`), shared SQLite filter/sort/facet engine (`catalog_query.py`), `GET/POST issues{,-refresh}`, upgraded `GET pulls`, `test_github_drawn_from_disk.py`, and `--api` goldens. |
| **P1 Layer 3** | `stack/issues-p1-3-keymap-shell-and-routing` | `mb-4fiw` | `OD-8` keymap (`I` for `Issues`, `D` for `sqlite`/`fsqlite` `Info`), `/issues` in `view_routes.py`, `counterpart.py`, `server.py`, `show_cli.py`, `devtools/check_parity.py`, `main-tabs.js`, `refresh-plan.js`, `issues-nav.js` (dynamic `has_issues_enabled === false` removal), `issue-route.js`, `issue-state.js` (OKLCH + Lucide catalog), and zero eager startup bytes check. |
| **P1 Layer 4** | `stack/issues-p1-4-shared-list-ui-and-pulls-parity` | `mb-p7rc` | Shared `github-list-chrome.js` (search, faceted menus, sort, order, density, URL sync, empty states), `issues-panel.js` (deferred hidden start), `issues-page.js` (`/issues` on `mb.objects.mountList`), upgraded `pulls-page.js` and `pulls-panel.js` (bold titles, `tipWhenCut`, `+N` labels, comment counts, assignees, milestone, stack badge, review/CI cues, optional stack grouping), DOM sessions, and Chrome checks. |
| **P1 Layer 5** | `stack/issues-p1-5-search-pulse-and-updates` | `mb-lh1r` | Quick Search unified `#` PR and Issue lookup (`search-controller.js`, `search-palette.js`), `Overview` and `Pulse` (`L`) in-app `/issues` KPIs, SQLite-backed exact `issue_velocity`, `IssuesUpdateSource` in `/api/updates`, architecture doc reconciliation, and `changelog.d/` fragment. |

### Phase 2 Stack (`mb-vwkd`)

| PR Layer | Branch | Bead | Reviewable acceptance boundary |
| --- | --- | --- | --- |
| **P2 Layer 1** | `stack/issues-p2-1-records-and-timelines` | `mb-2ki5` | `issue_record.py`, `issues.py`, `issue_freshness.py`, `issue_route.py`, `issue_markdown.py`, `issue_timeline.py`, `issue_prefetch.py`; upgraded `PullRecord` (`PULL_RECORD_SCHEMA = 4`) and expanded shared `pull_timeline.py` / `issue_timeline.py` event set; routes, drawn-from-disk, and `--api` goldens. |
| **P2 Layer 2** | `stack/issues-p2-2-shared-conversation-and-rail` | `mb-m1xe` | Extract `github-ui.js`, `conversation-view.js`, and `metadata-rail.js` from `pull-page.js` with zero duplication and verified zero regression on PR Conversation tests and Chrome timing pairs. |
| **P2 Layer 3** | `stack/issues-p2-3-issue-page-and-pr-detail-parity` | `mb-y813` | `/issue/<n>` (`issue-page.js`) and upgraded `/pull/<n>` (`pull-page.js`): 15 rem right-hand metadata rail, sticky scroll header, tab counts, association/bot badges, `edited`, comment permalinks and fragment scroll, reactions, minimized disclosures, full timeline events, and chronologically nested PR review threads with resolved/unresolved toggle and `suggestion` diff preview. |
| **P2 Layer 4** | `stack/issues-p2-4-cross-links-previews-and-contributors` | `mb-ibua` | `#N` / `owner/repo#N` / `GH-N` autolinking in `pull_text_render.py` and `repository-links.js` (`issues`, `stack`, comment anchors), `"issue"`/`"issues"` hover link previews and enriched PR hover cards, `Activity` `/issue/<n>` links, and `Contributors` `issues_by_login` / `recent_issues`. |
| **P2 Layer 5** | `stack/issues-p2-5-url-reduction-cli-and-macos-contract` | `mb-if04` | `urls.py` (`/issues`, `/issues/<n>[#issuecomment-<id>]`, `/pulls`), `SelectionKind`, `PresentKind`, `show_cli`, `present`, `fetch_cmd`, `counterpart.py`, lockstep `apps/macos/metab-contract.toml`, `PresentPlan.swift`, `tests/golden/app-contract.txt`, docs, and Chrome parity suite. |

### Phase 3 Stack (`mb-iny2`)

| PR Layer | Branch | Bead | Reviewable acceptance boundary |
| --- | --- | --- | --- |
| **P3 Layer 1** | `stack/issues-p3-1-pr-commits-backend-and-routing` | `mb-lduk` | Dual-source `pull_commits.py` / `pull_commits_refresh.py` / `pull_commits_route.py` (`GET pull-commits`, `POST pull-commits-refresh`, `GET pull-commit-comparison`), `PULL_ROUTE_TABS` `"commits"`, `/pull/<n>/commits/<sha>`, `urls.py`, `counterpart.py`, `show_cli.py`, `repository-links.js`, `PULL_TABS` key `M`, and `tests/test_keymap.py`. |
| **P3 Layer 2** | `stack/issues-p3-2-pr-commits-tab-ui` | `mb-rjz8` | `pull-commits-view.js` day-grouped `/pull/<n>/commits` list view and `/pull/<n>/commits/<sha>` single-commit diff view (`Prev`/`Next`, `renderCommitSummary`, diff plugin and rendered Markdown diffs, mirror and checkout overlay fork commits), DOM sessions, and Chrome tests. |
| **P3 Layer 3** | `stack/issues-p3-3-conversation-commits-and-vocabulary` | `mb-2xut` | Grouped in-app Conversation `added N commits` runs with user avatar icons, `force-pushed`/`merged commit`/`deleted branch` via `mb.refChip` and `.git-commit-sha`, consistent user avatars (`mb.actorIdentity`) across Commits sidebar rows (`git-panel.js`), commit hover cards, commit detail first paint, and stack menu members, unified `commitRef` and `entityMention`, `pulse-digest-rows.js` `mb.titleNodes` and leading `.git-commit-sha`, `.folder-pulse-ref-pull-number` weight/ink fix, `tests/test_design_vocabulary.py` guardrails, and design-system docs. |

## Testing Strategy

- **Python unit, schema, and cache tests:**
  - WAL `CATALOG_SCHEMA = 9` in-place upgrades from every prior schema
    (`1, 3, 4, 5, 6, 7, 8`), fail-closed `NewerCatalogError` / `UnknownCatalogError`,
    four-case read-only zero-side-effect `GET` matrix (including `chmod 500` cache
    roots), post-backfill `VACUUM`, trigger-free `issues_fts` maintenance,
    `ProviderBlobStore` atomic write and CAS commit, closed-issue catalog vouching,
    `clear_pulls` completeness, and
    `test_local_browsing_in_process_never_calls_the_application_cache`.
  - Filter, sort, keyset pagination, and facet correctness across both `pulls` and
    `issues` (cursor cut at every row equals unpaged order; multi-label AND
    intersection; `has_issues_enabled = False` behavior; `#N` autolink escaping outside
    code spans; dual-source `pull-commits` local store vs.
    REST fallback).
  - Strictly offline enforcement via `tests/test_github_drawn_from_disk.py` (`ELEMENTS`
    and `JOBS`) and `tests/test_github_route_table.py`.
- **CLI parity, app contract, and golden transcripts:**
  - `metab show /issues`, `metab show /issue/<n>`, `metab show /pull/<n>/commits`, and
    `metab api` goldens over synthetic fixtures (`tests/github_pull_fixture.py`, zero
    private data).
  - `devtools/check_parity.py`, `tests/test_views_models_routes.py`,
    `tests/test_keymap.py`, `tests/test_counterpart.py`,
    `tests/test_docs_discipline.py`, `tests/test_versioned_store_compatibility.py`,
    `devtools/check_app_contract.py`, and `tests/test_app_contract_golden.py`.
- **Browserless DOM interaction sessions (`tests/dom/`):**
  - Pure `describe` and state-machine sessions for `issue-state`, `github-list-chrome`,
    `issues-nav` (including `has_issues_enabled: false` removal), `issues-page`,
    upgraded `pulls-page`, shared `conversation-view`, `metadata-rail`, `issue-page`,
    `pull-commits-view`, Quick Search unified `#` lookup, and `#N` link resolution.
- **Headless Chrome paint, layout, accessibility, and performance gates:**
  - Light and dark OKLCH contrast (`tests/test_design_vocabulary.py`),
    `test_icon_catalog.py`, `test_chip_affordance_chrome.py`, 0 px CLS across wide-pane
    metadata rail and async facet arrival, preserved avatar `<img>` nodes across live
    refreshes, Mermaid diagrams in issue comments under `--untrusted`, sticky scroll
    header, PR↔Issue and PR-Commit in-place handoff, `devtools/check_startup_scripts.py`
    (**0 new eager bytes**), and `tests/test_github_browsing_benchmark.py` verifying
    zero duplicate probes and bounded rate-limit spend.

## Rollout Plan

Each phase ships as one formal PR stack on top of
`stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch` (retargeted to `main` via
`gh stack sync` once Formal Stack #1147 lands) through `make verify` and full CI shards,
accompanied by user-visible `changelog.d/` fragments and macOS contract qualification
when `PresentKind` expands in Phase 2. Plain folders and non-GitHub Git repositories
observe zero behavior or startup-cost change, and GitHub repositories with Issues
disabled hide the `Issues` tab automatically while still gaining all Phase 1, Phase 2,
and Phase 3 Pull Request parity upgrades.

## Open Questions

- **Measurement gate constants:** Exact production caps for `MAX_BACKFILL_ISSUES`,
  `ISSUE_TIMELINE_MAX_PAGES`, `MAX_ISSUE_RECORD_BYTES`, `ISSUES_SEARCH_SCAN_ROWS`, and
  `MAX_PULL_COMMITS_LISTED` will be verified against public repositories (including
  `jlevy/metabrowser` and a 50k-issue repository) as their layers land and recorded
  beside each constant in code.
- **GitHub Projects v2 status pills (`Backlog` on `#1008` / `#1187`):** Reading
  `projectItems` in GraphQL requires `read:project` scope, which standard `gh` tokens
  with `repo` scope may lack.
  Phase 2 will omit Projects gracefully without failing the issue record when
  `read:project` is absent and document whether an optional scope hint is worthwhile.

## References

- [Object Data Model, Views, and View State](../active/plan-2026-11-14-object-data-model-and-views.md)
  (settled `OD-8`, `mb-g5d8`)
- [Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](plan-2026-12-14-repository-pulse-and-overview.md)
  (baseline `stack/pulse-p3-7-2-flicker-kill-and-idle-prefetch`, `mb-6xlj`, `mb-07ky`,
  `mb-vwkd`, `mb-iny2`, `mb-s7nt`)
- [Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
- [Pull Request Merge Readiness](../active/plan-2026-11-26-pull-request-merge-readiness.md)
- [GitHub Pulls Tab for Mirrors and Local Checkouts](plan-2026-10-01-github-pulls-tab.md)
- [Object Data Model Architecture](../../architecture/arch-object-model.md)
- [Storage, Caching, Schemas, and Data Flow](../../architecture/arch-storage-and-data-flow.md)
- [Git History Interface](../../architecture/arch-interface-git-history.md)
- [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md)
- [GitHub Plugin Interface](../../architecture/arch-plugin-github-interface.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [App Contract](../../architecture/arch-app-contract.md)
- [Design System](../../../design-system.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
