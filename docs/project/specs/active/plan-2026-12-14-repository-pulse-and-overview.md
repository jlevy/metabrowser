# Feature: Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews

**Date:** 2026-12-14

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Draft, for the maintainer’s review (epic `mb-6xlj`). Every item under
[Key Decisions](#key-decisions) is open, and nothing here is built.
Written against `main` at `e40bb64ee` (CLI `0.17.0`, macOS app `0.1.0`), building on the
prerequisite storage cleanup in
[Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
(epic `mb-vzw0`, informed by [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)),
aligned natively with the redesigned Object Data Model plan
([Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md),
epic `mb-g5d8`, superseding pull request
[#570](https://github.com/jlevy/metabrowser/pull/570)), and audited against
Metabrowser’s existing architecture and design documentation.

## Overview

Opening a repository in Metabrowser today answers what files exist (`File Overview`,
`Treemap`, and the `Files` tree), what the project says about itself (`README`), what
pull requests are open (`Pulls`), and what the commit graph looks like (`Commits`). It
does not give a reader an immediate, comprehensive sense of the repository’s **pulse**
and standing. Stars, forks, watchers, visibility, license, topics, description, latest
release, total commits, commit time frame, development tempo, who the contributors are,
and what has been happening across commits, pull requests, branches, tags, and releases
are either absent or hidden behind separate tabs.

This plan makes Metabrowser’s repository root at least as informative as GitHub’s own
pages, while staying faster, offline-capable, and calm enough that the `README` remains
immediately visible:

- **Repository identity and standing in the root header:** visibility and status badges
  (archived, template, fork origin), prominent **stars, forks, and watchers** counters,
  license, latest release, default-branch check status, and description with topics, all
  immediately visible at the top of `/view/`.
- **A concise `Repository Pulse` summary on `Overview` (`O`):** one flat, collapsible
  summary section above the `README` showing total commits (default/served branch and
  all branches), full commit time frame, a compact commit-cadence sparkline,
  branch/tag/PR/issue counts, top contributors with avatars, and a curated digest of
  recent changes across all kinds.
  Each item drills directly into its full surface: `Commits` (`H`), `Pulls` (`P`), or
  one of two new peer detail tabs.
- **Two focused detail tabs on the repository root, mirroring `File Overview` and
  `Treemap` (`M`):**
  - **`Activity` (`Y`):** a period-selectable Pulse dashboard (`24h`, `7d`, `30d`,
    `90d`, `1y`, `All`) with KPIs, PR and issue velocity, full commit-cadence and
    weekday charts, recent releases and active branches, followed by a complete,
    filterable **News Feed** of recent commits, pull request lifecycle events, branch
    and tag changes, releases, and issue events.
  - **`Contributors` (`C`):** a lifetime or windowed aggregate commit timeline, a
    searchable, sortable contributor directory with shared-axis sparklines (without
    GitHub’s 100-contributor cap or `/stats/*` timeouts), and an in-app **Contributor
    Profile** detail panel showing GitHub bio/company/location/website, merged
    identities, PR and commit stats, touched areas, and clickable recent commits and
    pull requests.
- **Progressive across all open modes:** plain folders stay untouched; local Git
  repositories without GitHub get the full local Git pulse, contributor directory,
  commit history, branches, tags, and commit feed offline with zero network calls;
  GitHub checkouts and mirrors layer on budgeted, ETag/GraphQL-cached GitHub metadata,
  releases, PR/issue metrics, verified contributor profiles, and ref-level repository
  activity.
- **Phased GitHub Issue tracking reusing Pull Request viewing (Phases 4–5):** after core
  Repository Pulse, Contributors, and Activity land in Phases 1–3, later phases promote
  `issue` (`metabrowser.github:Issue/v1`) to a first-class GitHub plugin object, add an
  **`Issues`** main navigation tab beside `Pulls` (`Files` · `Pulls` · `Issues` ·
  `Commits`) with `/issues` list and `/issue/<n>` detail pages, extract a shared
  Conversation view (`conversation-view.js` and `pull_text_render.py`) reused verbatim
  by both pull requests and issues, and automatically upgrade `Overview`, `Activity`,
  `Contributors`, Quick Search, and `#N` cross-links to open issues in-app.
- **Consistent object model, flock-free SQLite WAL storage, and cache-first async
  refresh:** every new surface—root standing, `Overview` `Repository Pulse`, `Activity`,
  `Contributors`, Contributor Profiles, and `Issues`—consumes the unified `Object` /
  `Collection` / `Projection` data model (`repository`, `contributor`, `ref`, `release`,
  `commit`, `pull-request`, `issue`, `update`, `event`). Data is explicitly separated
  into inherently immutable facts (commit OIDs, commit→GitHub-user attribution,
  incremental `old..new` Git aggregates, content-keyed inert Markdown renders) and
  mutable provider snapshots, persisted on the prerequisite flock-free local SQLite WAL
  and hybrid blob cache
  ([Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)):
  one per-source WAL `sources/<slug>/pulls/catalog.sqlite3` (`CATALOG_SCHEMA = 4+` via
  `cache/local_sqlite.py`) for catalogs, indexes, and compact operational/pulse tables,
  paired with `ProviderBlobStore` (Model 3 write-ahead atomic blobs plus short
  `BEGIN IMMEDIATE` pointer commits) for `>= 4–16 KiB` detail payloads, while core
  Git-store `flock` stays honestly scoped to `repos/<store key>/`. Every `GET` draws
  from cache first with zero side effects on quiescent or read-only caches, and every
  background `POST` refresh performs an idempotent atomic update that seamlessly
  re-renders mounted surfaces in place without layout shift or blanking images.
- **Aligned with—not blocked on—the Object Data Model rollout:** every new route and
  view adopts the unified object model’s settled wire conventions from day one
  (`{rows, next_after, complete, truncated, generation}`, UTC-second timestamps, `actor`
  with `contributor_id`, `changes` sub-objects, deterministic `update`/`event` clumping
  on `GET /api/updates`, shared ref-counted projections, and pure `describe`/`paint`
  splits), so Repository Pulse and the Object Data Model can ship in either order with
  zero throwaway code.

## Goals

- Surface every high-value fact a reader expects from a GitHub repository’s main page
  and core tabs—including stars, forks, watchers, license, topics, latest release, total
  commits, history span, commit tempo, contributors with profiles, and recent activity
  across commits, pull requests, branches, tags, and releases—presented at least as
  clearly as on github.com.
- Keep the `README` effortlessly visible near the top of `Overview` on a standard laptop
  viewport without burying codebase composition (`File Overview`) below long READMEs.
- Reuse Metabrowser’s existing strengths rather than duplicating them: commit history
  drills into the existing `Commits` (`H`) tab, pull requests drill into `Pulls` (`P`),
  and hierarchy drills into `Treemap` (`M`).
- Compute commit counts, time frames, cadence histograms, branches, tags, and base
  contributor rankings from local Git (working tree or bare mirror) so they are exact,
  offline-capable, uncapped, and work on non-GitHub Git repositories.
- Keep GitHub API spending strictly bounded under `gh_budget.py`, cache-only on `GET`
  routes, async on same-origin `POST` refreshes, and resilient when `gh` is missing,
  signed out, offline, or rate-limited.
- Preserve first-paint and startup budgets: no heavy charting library on the eager or
  Overview path, no synchronous unbounded `git log` or per-commit `--shortstat` walks on
  HTTP request paths, and stable reserved boxes so arriving data never shifts the
  `README`.
- Support read-only GitHub Issue tracking in later phases (Phases 4–5) by reusing Pull
  Request infrastructure end to end—the unified WAL
  `sources/<slug>/pulls/catalog.sqlite3` catalog and `ProviderBlobStore` blob layer,
  budget rules, `mb.objects.mountList`, and an extracted shared Conversation view
  (`conversation-view.js` and `pull_text_render.py`)—behind an **`Issues`** main
  navigation tab beside `Pulls`.
- Enforce full CLI and functional UI parity (`metab --api`, goldens, browserless DOM
  sessions, architecture map, and parity registry rows) for every new route and model.

## Non-Goals

- **Mutating GitHub issues or pull requests.** Creating, editing, commenting on,
  closing, labeling, or assigning GitHub issues stays out of scope, matching
  Metabrowser’s read-only pull request review model; readers jump to github.com via
  `View on GitHub` to post or mutate.
- **GitHub Actions workflow log viewing.** Only the default branch’s latest commit check
  rollup state is surfaced (at zero extra API cost inside the repository metadata
  GraphQL query); PR checks remain on `/pull/<n>/checks` and full Actions runs stay on
  GitHub.
- **Admin-only or hosted-graph GitHub tabs.** Traffic (requires push access), Dependency
  Graph, Security Advisories, Insights Network/Forks graphs, Discussions, Projects, and
  Wiki are out of scope; readers reach them through `View on GitHub`.
- **Subfolder-scoped pulse, contributors, or activity tabs.** Repository Pulse,
  `Activity`, and `Contributors` apply to the served repository root (`/view/`), not to
  arbitrary subfolders (`/view/src/`), which keep `File Overview` and their own
  `README`.
- **Unbounded full-history line-churn charts (GitHub Code Frequency).** Per-commit tree
  diffs across thousands of commits exceed request-path budgets; Pulse reports net
  window churn from a single tree diff on bounded windows, and lifetime line-churn
  charts wait for a dedicated measurement gate.
- **Rebasing or implementing the Object Data Model plan as a prerequisite.** This spec
  sits on current `main` and builds on shipped `main` infrastructure while adopting the
  Object Data Model’s exact wire and projection contracts so either plan can land first
  with zero rework.
- **Replacing the `Files`, `Pulls`, or `Commits` main navigation tabs.** Phase 4 adds
  `Issues` beside `Pulls` on GitHub repositories without disturbing `Files`, `Pulls`, or
  `Commits`; the sidebar `Recent` tab (`R`) remains an additive follow-up in the Object
  Data Model plan and shares this plan’s `GET /api/updates` server composer.

## Background

### Systematic Walkthrough of a Typical GitHub Repository

A typical GitHub repository spreads recent and historical context across its main `Code`
page and several top-level and `Insights` sub-tabs.
The table below audits every core surface on github.com, what question it answers, what
Metabrowser already builds, and where each piece belongs in this design.

#### Main Page (`Code` Tab)

| GitHub surface | What github.com shows | Metabrowser today | Proposed home and source |
| --- | --- | --- | --- |
| **Repo header** | `owner/name`, visibility (`Public`/`Private`), `Archived`/`Template`/`Forked from` notice, **Stars**, **Forks**, **Watchers** | Root icon, folder/repo name, file size, file count, age, `View on GitHub` (`static/view-header.js`) | Root `.view-header`: add visibility/status badge, prominent **Stars · Forks · Watchers** (exact count in tooltip), license, latest release, and default-branch CI badge; from cached 1-point GraphQL `RepoPulseMeta` snapshot |
| **About sidebar** | Description, homepage URL, topics, license, community links, Releases (latest + count), Contributors (count + avatars), Languages bar | Only file/language breakdown via `File Overview` (`builtin_plugins/folder/file-overview-panel.js`), which already improves on GitHub’s bar with Files/Bytes, Ignored, categories, and Compact Treemap | Description, homepage, topics, license, and community-file links (`LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`) sit at the top of `Overview` (docked in the existing 15 rem wide-band right rail when `width >= 70rem`, inline compact strip when narrower); Releases and Contributors summarize inside `Repository Pulse` |
| **Branch/tag/commit strip** | Branch selector, branch count, tag count, latest commit banner, **total commits** on branch | Branch/tag dropdown (`#nav-source-ref`, `GET /api/source/refs`); commit count and “begun X ago” live only in the `Commits` tab header (`GET /api/git/summary`) | `Repository Pulse` on `Overview` surfaces total commits (served/default branch and all branches), full time frame (first to latest commit), latest commit, branch count, and tag count; clicking total commits opens `Commits` (`H`) |
| **File tree and README** | Directory table above the rendered `README` | Permanent `Files` (`F`) nav tree beside `Overview` (`File Overview` + KPress `README` with TOC and Print) | Kept; permanent `Files` sidebar is a structural advantage over github.com because no file table pushes the `README` down |

#### Core Repository Tabs and `Insights` Sub-Tabs

| GitHub tab / sub-tab | Question answered | Metabrowser today | Proposed home and source |
| --- | --- | --- | --- |
| **Code → Commits** (`.../commits`) | What landed, in what DAG order, by whom, and what changed? | `Commits` (`H`) main tab with swimlane DAG, ref chips, `/commit/<sha>` diff page, and commit sizes ([Git History Interface](../../architecture/arch-interface-git-history.md)) | **Summary on `Overview`** (total commits, time frame, cadence sparkline) drilling into **existing `Commits` (`H`)** tab; 100% local Git |
| **Code → Branches** (`.../branches`) | Which branches exist, which are active, and which have PRs? | Ref chooser (`GET /api/source/refs`) with cached PR badges (`ref_pulls.py`), sorted newest first | Branch count in `Overview`, **Active Branches** strip in `Activity`, and branch creation/deletion events in the Activity News Feed; local `for-each-ref` + `ref_pulls.py` + GitHub `/activity` |
| **Code → Releases and Tags** (`.../releases`, `.../tags`) | What is the latest release, what is the release cadence, and what shipped? | Local Git tags in ref chooser only; no GitHub Releases (`arch-plugin-github.md`) | Latest release and total count in root header / About; **Recent Releases** strip (with expandable KPress release notes) and `Releases` filter in `Activity` tab; GraphQL `releases` snapshot with local `refs/tags/*` fallback |
| **Code → Activity** (`.../activity`) | What ref-level mutations occurred recently: pushes, force-pushes, PR merges, branch creations/deletions? | None | Authoritative GitHub source (`GET repos/{o}/{r}/activity`) feeding the **`Activity` (`Y`)** News Feed and `Overview`’s Recent Activity digest |
| **Pull requests** (`.../pulls`) | What PRs are open, ready to merge, stacked, or recently merged? | `Pulls` (`P`) main tab, `/pulls`, `/pull/<n>`, `/stack/<n>`, merge readiness (`pull_status`), guided reviews, SQLite catalog (`CATALOG_SCHEMA = 3` with `updated_at` indexes, upgraded in Phase 0 to flock-free WAL `CATALOG_SCHEMA = 4`) | Open/ready/merged summary counts on `Overview` and PR velocity + PR events in `Activity`, all drilling directly into **existing `Pulls` (`P`) / `/pull/<n>` / `/stack/<n>`**; read from cached `catalog.sqlite3` at zero extra API cost |
| **Issues** (`.../issues`) | How large is the issue backlog, what issues are open, and what is the discussion? | None (`mb-9rrc` deferred prior provider-store plan) | **Phases 1–3:** exact non-PR open-issue count from GraphQL `issues(states: OPEN)` (fixing REST’s misleading `open_issues_count`, which mixes PRs and issues) in `Overview` and `Activity` Pulse, plus bounded `/events` issue events linking to GitHub. **Phases 4–5:** full read-only **`Issues`** main tab next to `Pulls`, `/issues` list, `/issue/<n>` page reusing PR’s Conversation view, `issues` and `issues_fts` tables inside unified WAL `catalog.sqlite3` paired with `ProviderBlobStore` `issue-<n>.json` blobs, Quick Search, and bi-directional PR↔Issue links |
| **Actions** (`.../actions`) | Is the default branch green? | PR head checks and readiness only | Default-branch latest commit `statusCheckRollup.state` badge in root header / `Overview` (included free in the 1-point `RepoPulseMeta` GraphQL query); full runs stay on GitHub |
| **Insights → Pulse** (`.../pulse`) | What happened in the last 24h / 7d / 30d: PRs merged vs opened, issues closed vs opened, commits pushed, active authors, net files/lines changed? | None | **Pulse Header Band** at the top of the **`Activity` (`Y`)** tab (with flexible `24h` / `7d` / `30d` / `90d` / `1y` / `All` windows) + compact KPIs on `Overview`; local Git + cached `catalog.sqlite3` + GitHub snapshots |
| **Insights → Contributors** (`.../graphs/contributors`) | Who built this repo, who is active now vs historically, and who are these people? | None | **Top Contributors** digest on `Overview` → full **`Contributors` (`C`)** tab with lifetime/windowed aggregate timeline, uncapped ranked directory with shared-axis sparklines, and an in-app **Contributor Profile** panel (GitHub bio, company, location, website, merged identities, PR/commit stats, touched areas, clickable commits and PRs) |
| **Insights → Commits** (`.../graphs/commit-activity`) | How has commit velocity changed over the repo’s life and across weekdays? | None | Compact cadence sparkline on `Overview`; full windowed/lifetime commit-activity histogram and day-of-week distribution in **`Activity` (`Y`)**; 100% local Git |
| **Insights → Code Frequency** (`.../graphs/code-frequency`) | Weekly additions and deletions over history | None | Bounded net window churn (`git diff --shortstat <window_base> <head>`) in `Activity` Pulse; lifetime per-week line-churn deferred behind measurement |
| **Traffic, Community, Dependency Graph, Network, Forks, Discussions, Projects, Wiki, Security** | Admin metrics, governance checklists, server-side graphs, auxiliary hosted apps | Community files (`LICENSE`, `CONTRIBUTING.md`, etc.) are regular files in `Files`; `View on GitHub` links out | Non-Goals for dedicated tabs; surface free cues (license, community-file shortcuts if present) and link via `View on GitHub` |

### Why Metabrowser Can Present This Better Than GitHub

Three architectural facts already on `main` let Metabrowser improve on github.com rather
than merely imitate it:

1. **Complete local Git stores.** Every Metabrowser mirror clones all branches and all
   tags (`MIRROR_REFSPECS` in `src/metabrowser/cache/origin.py`) with full objects, not
   partial clones
   ([Mirror Acquisition and Refresh](../../architecture/arch-mirror-acquisition-and-refresh.md)).
   GitHub’s `/stats/contributors` and `/stats/commit_activity` endpoints cap at 100
   contributors, frequently return `202 Accepted` while computing, and fail outright on
   large histories. Metabrowser can compute exact commit counts, time frames, cadence
   histograms, and uncapped contributor rankings locally from Git, offline, for every
   Git repository.
2. **An indexed local WAL catalog with hybrid blob storage.** `catalog.sqlite3`
   (`CATALOG_SCHEMA = 3` in `src/metabrowser/builtin_plugins/github/pull_catalog.py`,
   upgraded in prerequisite Phase 0 to flock-free WAL `CATALOG_SCHEMA = 4` via
   `cache/local_sqlite.py`) indexes pull requests by `(updated_at DESC, number DESC)`
   and `(state, updated_at DESC, number DESC)`, holds operational readiness in
   `pull_status`, folds tiny `< 4 KiB` operational metadata out of block-wasting JSON
   sidecars, and pairs with lock-free `ProviderBlobStore` files for `>= 4–16 KiB` detail
   blobs. PR pulse counts, recent PR events, per-contributor PR counts, Pulse tables, and
   Phase 4–5 Issues all share one fast per-source WAL database with zero extra GitHub
   API calls.
3. **One-point GraphQL enrichment.** Verified on 2026-12-14 against `api.github.com`
   (`jlevy/metabrowser`):
   - One GraphQL query (`RepoPulseMeta`, reported `rateLimit.cost = 1`) fetches
     description, homepage, visibility, archived/fork/template/parent, stars, forks,
     watchers, license, topics, exact `openIssues` vs `openPullRequests`, default-branch
     commit and `statusCheckRollup.state`, `latestRelease`, and the 10 newest `releases`
     with `totalCount`.
   - One batched GraphQL query (`ContributorProfiles`, reported `rateLimit.cost = 1`)
     resolves representative commit OIDs via
     `repository { c0: object(oid: $sha) { ... on Commit { author { email user { login name avatarUrl(size: 80) bio company location websiteUrl url followers { totalCount } repositories(privacy: PUBLIC) { totalCount } createdAt } } } } }`
     to verified GitHub logins and full user profiles.
     That merges multi-email local Git authors onto one canonical GitHub identity
     without expanding `gh.py`’s REST path allowlist (`_API_PATH`) and without N
     per-user REST requests.

### Constraints From Current `main`

Codebase inspection against `main` (`9be96cd39`) establishes six hard constraints that
shape the design:

- **Git process and mailmap policy.** Every Git subprocess must go through
  `src/metabrowser/git/process.py` (`tests/test_git_arch_doc.py`). Store targets allow
  only `_STORE_READ_COMMANDS` (`log`, `rev-list`, `for-each-ref`, `diff`, `show`,
  etc.—not `shortlog`) and pass `GIT_DISABLE_MAILMAP_ARGS` so store reads never trigger
  lazy fetches or read operator mailmaps ([Git](../../architecture/arch-git.md)).
- **Measured Git walk cost.** Timing on `jlevy/metabrowser` (7,199 commits on `HEAD`,
  13,854 across all refs, 2026-12-14) showed that a full-history `git log` header walk
  takes seconds, whereas per-commit `git log --shortstat` over 30 days (~2,500 commits)
  took ~30 s (twice `GIT_SUBPROCESS_TIMEOUT_S`). Therefore:
  - Overview’s first paint must **never** wait synchronously on a full-history walk.
  - History aggregation runs in a bounded, single-flight background indexer per
    `(location.identity, ref_state, scope)` (the exact pattern of
    `git/file_ages_service.py` and `builtin_plugins/agents/catalog.py`), answering HTTP
    `GET` immediately with progress and offering `sync=1` for `metab --api`, tests, and
    goldens.
  - Windowed Pulse churn uses **one** net tree comparison
    (`git diff --shortstat <window_base> <head>`), computed off the Overview critical
    path, never per-commit `--shortstat`.
- **Branch-scope noise.** Repositories with sync or metadata branches (such as
  `tbd-sync` or `gh-pages`) can have far more commits across `--all` than on the default
  branch (`13,854` vs `7,199` on this repository).
  Every commit tally and chart must distinguish **served/default branch** from **all
  branches** explicitly rather than silently mixing them.
- **Strict offline `GET`, flock-free WAL provider writes, and budgeted `POST` for
  GitHub.** Every GitHub plugin `GET` route reads only private disk caches, memory, or
  local Git stores, never invokes `gh` (`tests/test_github_drawn_from_disk.py`), and
  creates zero `-wal`/`-shm` side effects on quiescent or `chmod 500` read-only caches
  through `cache/local_sqlite.py`’s four-case WAL reader matrix.
  Fetches start via same-origin `POST` routes behind `RefreshCoordinator`,
  `gh_budget.py` (`BACKGROUND_FLOOR`, `AUTOMATIC_CORE_PER_HOUR`,
  `SPECULATIVE_CORE_PER_HOUR`), short WAL `BEGIN IMMEDIATE` transactions, and Model 3
  `ProviderBlobStore` atomic commits—eliminating GitHub `source_alias_lock` and
  `sqlite_access.PROCESS_HANDLES` while keeping core Git-cache `flock` strictly on
  `repos/<store key>/` (`store_fetch_lock`, `staging_entry_lock`, and `use.lock`).
  Signed-out users receive `not_logged_in` from `gh api` (no anonymous REST/GraphQL
  fallback), so every surface must degrade gracefully to local Git data.
- **Folder view composition and keymap rules.** Folder Overview panels register via
  `mb.folderOverview.registerPanel` with
  `placement: "summary" | "content" | "supplemental"` and
  `presentation: "surface" | "document"`
  (`builtin_plugins/folder/overview-registry.js`). Conditional folder views use `offer`
  / `directory_offer` and `before` in `manifest.toml` (`server.py`,
  `_views_for_directory`). `tests/test_keymap.py` enforces unique single-letter keys
  across all declared `folder` views (`o`, `m`, `a`, `s` are taken; `f`, `p`, `h`, `t`,
  `j`, `k`, `u`, `w` are globally reserved; `r` is reserved for the Object Data Model’s
  `Recent` main tab; `i` is currently declared by `sqlite` and `fsqlite` `Info` views,
  making the `Issues` main-tab letter an explicit keymap choice in
  [RP-7](#rp-7-keyboard-shortcut-for-the-issues-main-navigation-tab)). **`C`**
  (`Contributors`) and **`Y`** (`Activity`) are free with zero collisions.
- **Design-system and refresh invariants.** Square corners (`--radius-chrome: 0`), OKLCH
  tokens only, `--status-*-text` for colored text, `--font-sans` with
  `--tabular-numerals` for chrome, no native `title` tooltips (`mb.tooltip` only), no
  visible `"Loading…"` sentences (`mb.createLoadingProgress` and `.mb-delayed-loading`
  skeletons only), heights reserved in line units or struts rather than engine-specific
  pixels
  ([Regions Keep Their Boxes](../../../design-system.md#regions-keep-their-boxes)),
  **one Refresh for the whole page** via `static/refresh-plan.js` (no duplicate
  per-toolbar Refresh buttons; `Fetch`/`Retry` only beside absence or failure notices
  per
  [Refresh, Retry, and Reload Page](../../../design-system.md#refresh-retry-and-reload-page)),
  **one `View on GitHub` per page** in the header corner
  ([View on GitHub](../../../design-system.md#view-on-github)), quiet background checks
  without “may be out of date” copy
  ([Refreshing Content](../../../design-system.md#refreshing-content)), preserved avatar
  `<img>` nodes across repaints
  ([A Repaint Keeps Its Images](../../../design-system.md#a-repaint-keeps-its-images)),
  hover highlighting the target without dimming neighbors, and Overview’s wide-band 15
  rem right rail shared cleanly with KPress’s `README` table of contents
  (`builtin_plugins/folder/overview.css`).
- **Existing route and cache boundaries.** `main` already serves live file-write
  snapshots at `GET /api/activity` (`api_activity` in `server.py`) and the Files tab’s
  `Modified within` filter at `GET /api/recent`, so the unified repository activity
  composer mounts at `GET /api/updates` without colliding with either.
  Browsing a local folder never initializes or touches the application cache
  (`test_local_browsing_in_process_never_calls_the_application_cache`), GitHub plugin
  provider files belong under `sources/<slug>/pulls/` (covered by `cache-clear` and
  untouched by cache enumeration), and every HTTP validator is built exclusively through
  `http_caching.build_scoped_etag`
  (`tests/test_http_caching.py::test_no_module_builds_its_own_validator`).

## Relationship to the Object Data Model

The Object Data Model effort (epic `mb-g5d8`, task `mb-aumr`, originally drafted across
seven specs in pull request [#570](https://github.com/jlevy/metabrowser/pull/570) and
redesigned fresh on current `main` in
[Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md))
defines three primitives beside Metabrowser’s existing
`address -> kind -> model -> view` selection pipeline: **Object** (`{type, id}` header,
required summary, optional atomic keyed facets), **Collection**
(`{rows, next_after, complete, truncated, generation}`), and **Projection** (ref-counted
read-only aggregate snapshot shared across summary and detail surfaces).

### Branch and Sequencing Recommendation: Do Not Stack on Pull Request #570’s Branch

1. **Keep this spec on `main`, not on `claude/object-model-plan-revision`.** Pull
   request #570 is a docs-only design branch last updated on 2026-11-23 (`e21631586`)
   against `main` at `ec2b5422f`. It is 2,006 commits behind `main` (`9be96cd39`) and
   has six merge conflicts across refactored documentation paths and
   `arch-parity-registry.md`. Stacking this spec on #570 would pin it to pre-refactor
   doc paths and stale assumptions (for example, #570’s `Recent` plan assumed
   `catalog.sqlite3` lacked an `updated_at` index, whereas `CATALOG_SCHEMA = 2` and `3`
   have since shipped on `main`).
2. **Compose cleanly with both the prerequisite SQLite WAL storage cleanup and the
   redesigned Object Data Model.** Prerequisite Phase 0
   ([Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md))
   establishes `cache/local_sqlite.py`, WAL `catalog.sqlite3` (`CATALOG_SCHEMA = 4`),
   and `ProviderBlobStore` first so Repository Pulse, Issues, and the Object Data Model
   all build on the same clean, flock-free provider storage layer.
   Once Phase 0 lands, Repository Pulse can ship immediately on shipped `main`
   primitives (`mb.folderOverview`, `[[view]]` `offer`/`before`, `git/routes.py`,
   `cache/local_sqlite.py`, `ProviderBlobStore`, `gh_budget.py`, WAL `catalog.sqlite3`),
   or directly on top of Phase 1 of the redesigned Object Data Model (`mb.objects`,
   `mb.objects.projection`, `mb.objects.mountList`). To guarantee zero throwaway work
   either way, every route and view in this plan adopts the unified data model’s
   contracts from day one:
   - **Collection envelope:** `{rows, next_after, complete, truncated, generation}` with
     opaque cursor `?after=` and opaque equality-only `generation`.
   - **Shared object header:** `{type, id, href, title, updated_at, actor?}` using
     canonical lowercase hyphenated type tokens (`repository`, `contributor`, `ref`,
     `release`, `commit`, `pull-request`, `pull-stack`, `issue`, `update`, `event`).
   - **UTC-second timestamps:** fixed-width `YYYY-MM-DDTHH:MM:SSZ` strings on all new
     pulse, contributor, release, and update wires.
   - **Summary and whole facets:** every row and header draws from its summary without
     extra round trips; optional facets (`standing`, `profile`, `pulls`, `areas`,
     `identities`, `changes`, `readiness`) arrive whole with their revision or
     generation key and fill reserved slots.
   - **Shared projections:** summary-to-detail pairs (`Overview` ↔ `Activity`,
     `Overview` ↔ `Contributors`, root header ↔ `Overview`) read through one ref-counted
     projection handle (`pulse-store.js` converging onto `mb.objects.projection`),
     seeding embedded top-N objects into the object store.
   - **Pure `describe` and `paint`:** every panel, row, and chart model separates a
     named pure `describe(object, context)` function (with `context.density` for compact
     Overview slices, pinned by browserless DOM sessions) from host-framed DOM painting.
   - **Unified `update`/`event` clumping:** the Activity News Feed uses the exact same
     server-side UTC-aligned span and gap clumping model (`GET /api/updates`) shared by
     `Overview`, `Activity` (`Y`), and the future `Recent` (`R`) main tab.

### Seven Enhancements Folded Into the Redesigned Object Data Model

Designing Repository Pulse and phased Issue Tracking end to end revealed seven real gaps
in pull request #570’s original model, all of which are now incorporated into the fresh
Object Data Model redesign (`plan-2026-11-14-object-data-model-and-views.md`):

1. **Promote `contributor` to a first-class object type
   (`metabrowser.objects:Contributor/v1`).** In #570, `actor` was an identity-less
   sub-object (`{name, login?, avatar_url?}`). Contributors need stable identity
   (`"gh:<login>"` or `"git:<short-hash>"`), summary metrics (`commits`,
   `coauthored_commits`, `share`, `first_commit_at`, `last_commit_at`, `sparkline`,
   `is_bot`), and optional facets (`profile`, `pulls`, `areas`, `identities`). Carrying
   optional `Actor.contributor_id` enables click-any-author-anywhere drill-down from any
   commit, pull request, release, or activity row straight to that person’s Contributor
   Profile.
2. **Add `ref` (`branch`/`tag`) and `release` to the registered type vocabulary.** #570
   left `branch`/`tag` in its Extension Path (noting `GitRef` vs `SourceRef`
   duplication) and omitted `release`. Promoting `metabrowser.objects:Ref/v1` (core,
   unifying `GitRef` and `SourceRef`) and `metabrowser.github:Release/v1` (GitHub
   plugin) gives branches, tags, and releases first-class identities across Overview,
   the ref selector, the Activity feed, and the future `Recent` tab.
3. **Add a singleton `{type: "repository", id: "root"}` companion object beside
   `folder`.** `/view/` continues to select `{type: "folder", id: ""}` so there is no
   second root address space, while `{type: "repository", id: "root"}` holds core Git
   summary facts and a GitHub-supplied `standing` facet (stars, forks, watchers,
   visibility, archived/fork, license, topics, description, default branch, CI state,
   latest release, open issue and PR counts).
   That keeps `folder` strictly about directory contents and gives repository-wide
   collections a clear `parent`.
4. **Extend the unified activity composer (`GET /api/updates`) with GitHub Activity,
   Releases, Issues, and squash-merge pairing.** #570’s `Recent` plan left two Open
   Questions: *“Where do ref moves come from on a mirror?”* (mirrors have no reflog) and
   *“A squash merge yields a merged event and a commit event for one act.”* Adding
   conditional-ETag `GET repos/{o}/{r}/activity` (pushes, force-pushes, branch
   creations/deletions, PR merges), cached `releases`, bounded `repos/{o}/{r}/events`,
   and squash-merge pairing into one shared `updates/` composer directly solves both
   while avoiding collision with `main`’s existing `GET /api/activity` and
   `GET /api/recent`.
5. **Formalize `Projection` (`mb.objects.projection`) as the third data primitive.**
   Overview-to-detail pairs (`File Overview` ↔ `Treemap`, `Repository Pulse` ↔
   `Activity`, `Top Contributors` ↔ `Contributors`, `Agents` ↔ `Sessions`) share
   read-only aggregate projections—windowed KPI totals, cadence series, and top-N object
   references—held by one ref-counted handle (generalizing `folder/rollup-projection.js`
   and client caching over the unified WAL operational snapshot tables and
   `ProviderBlobStore`) with zero duplicate fetches.
6. **Support bounded compact slices of a collection inside Overview panels
   (`density: "compact"`, `windowed: false` on `mountList`).** Keeping the closed
   four-shape host contract (`nav-row`, `wide-row`, `card`, `page`) while giving
   `wide-row` a compact slice mode lets `Repository Pulse` embed Top Contributors and
   Recent Activity directly inside `Overview` without creating a second scroll owner or
   duplicating row renderers.
7. **Promote `issue` (`metabrowser.github:Issue/v1`) beside `pull-request` for phased
   Issue Tracking (Phases 4–5).** Modeling `issue` as a first-class GitHub plugin type
   (`id` = issue number, `href` = `/issue/<n>`, summary with `state`, `state_reason`,
   `labels`, `assignees`, `milestone`, `comments_count`, `locked`, and optional
   `description` and `conversation` facets with `linked_pulls` references) lets the
   `Issues` sidebar panel and `/issues` page mount directly on `mb.objects.mountList`,
   lets `GET /api/updates` plug in an `issues` `[[collection_source]]` reading from the
   unified WAL `catalog.sqlite3` (`issues` table), and lets `ViewState` / `present`
   intents address `{type: "issue", id: "<n>"}` seamlessly.

## Design

### First-Principles Information Architecture

A reader opening a repository root wants five questions answered in order:

1. **Identity and standing:** What is this repo, how popular/active is it (stars, forks,
   watchers), what license and latest release does it carry, and is its default branch
   passing?
2. **History and tempo:** How many commits exist, over what time span, and what does
   activity look like over time?
3. **People:** Who built it and who is active now?
4. **Momentum:** What changed recently across commits, pull requests, branches, tags,
   and releases?
5. **Narrative and codebase:** What does the `README` say, and how are the files
   structured?

To answer all five without burying the `README` or multiplying tabs, the design uses
three clean levels:

```text
/view/ (repository root)
├── View Header (always visible across root tabs)
│   └── owner/repo · [Public | Archived | Fork] · ★ Stars · ⑂ Forks · Watchers
│       · License · Latest release · Default-branch CI · Size/Files · [View on GitHub]
│
├── Tab Bar (root only: 4 peer views; subfolders keep Overview + Treemap)
│   ├── Overview (O)  [default]
│   │   ├── Repository Pulse (compact summary, ~210–250 px, collapsible)
│   │   │   ├── About line (description, homepage, topics; docked in 15 rem rail on wide panes)
│   │   │   ├── History & Tempo band: commits (branch + all), time frame, branches/tags/PRs/issues + sparkline
│   │   │   └── 2-column digest: Top 5 Contributors (→ C)  |  5 Recent Changes (→ Y)
│   │   ├── File Overview (compact 1-line totals + stacked type bar at root, expandable in place; → M)
│   │   └── README (KPress rendered document, immediately visible above the fold)
│   │
│   ├── Activity (Y)  [offered at Git/GitHub repo root, before Treemap]
│   │   ├── Window & Scope toolbar (24h | 7d | 30d | 90d | 1y | All · Default | All branches)
│   │   ├── Pulse Summary Band (KPIs, PR/Issue velocity bars, full commit-cadence & weekday charts)
│   │   ├── Recent Releases & Active Branches strip (collapsible)
│   │   └── Full News Feed (filter by kind & contributor, day headings, clumped updates + standalone events)
│   │
│   ├── Contributors (C)  [offered at Git/GitHub repo root, before Treemap]
│   │   ├── Controls toolbar (All | 1y | 90d | 30d · Default | All branches · Sort · Search · Bots/Co-authors)
│   │   ├── Aggregate Commit Timeline (shared X-axis across the repo’s life or selected window)
│   │   └── Ranked Contributor Directory (shared-axis sparklines) + In-App Contributor Profile Panel
│   │
│   └── Treemap (M)  [existing]
│
└── Main Nav Tabs (always beside the pane)
    ├── Files (F)    — directory tree + ref switcher (W)
    ├── Pulls (P)    — PR list, stacks, merge readiness, guided reviews
    ├── Issues (I*)  — GitHub issues catalog, list, and shared Conversation view (Phases 4–5; *see RP-7)
    └── Commits (H)  — full commit DAG graph + commit diff pages
```

Why this organization works from first principles:

- **Zero redundant tabs.** There is no duplicate “Commits” or “Pull Requests” folder
  tab: commit counts and the sparkline drill into `Commits` (`H`), and PR counts/events
  drill into `Pulls` (`P`). Only the two perspectives that have no home today—repo-wide
  **Pulse and Activity** (`Activity`, `Y`) and **Contributors and Profiles**
  (`Contributors`, `C`)—get peer folder tabs, matching `File Overview` ↔ `Treemap`
  (`M`).
- **The `README` stays above the fold.** By keeping `Repository Pulse` to one tightly
  composed ~210–250 px surface and rendering `File Overview` as a compact one-line
  expandable summary strip at repository roots (Decision
  [RP-1](#rp-1-overview-layout-and-readme-visibility)), total summary height above the
  `README` stays under ~300 px—showing all five pillars AND the opening of the `README`
  on first paint of a standard laptop screen.
- **No collision with KPress’s TOC rail.** In `overview.css` at
  `@container kpress-doc (width >= 70rem)`, the 15 rem right rail beside `README`
  belongs to KPress’s table of contents, and the rail beside `File Overview` holds the
  file-type legend. `Repository Pulse` uses that same 15 rem rail beside *itself* for
  secondary About details (homepage URL, topics, community-file links like `LICENSE` and
  `CONTRIBUTING.md`, latest release summary), so both rails align vertically and never
  collide with the `README` TOC.

### Surface Specifications

#### 1. Repository Root View Header

When serving `/view/` at a Git or GitHub repository root, `.view-header`
(`static/view-header.js`) surfaces repository standing immediately below the title
without adding visual clutter:

- **Title line:** root kind icon, repository name (`owner/repo` on GitHub
  mirrors/remotes or folder name on local-only Git repos), optional status badge
  (`Public`/`Private` muted chip; `Archived` warning badge; `Template` chip;
  `Forked from <parent>` link), and the existing `View on GitHub` split button in
  `.view-header-end`.
- **Standing and metrics line** (`.view-header-line`, tabular numerals, bold counts via
  `mb.countPartsNodes`, muted punctuation):
  - **GitHub standing (when cached/available):** `★` **Stars**, `⑂` **Forks**, and
    **Watchers** (with exact integer tooltips when abbreviated for large numbers like
    `12.4k`), **License** (linking to in-repo `LICENSE` when detected), **Latest
    release** (tag + age, linking to Releases in `Activity` or GitHub release), and
    optional default-branch CI state badge (`--status-success-text` /
    `--status-error-text` / `--status-warning-text`).
  - **Local size line:** existing file count, size, and freshness age remain visible and
    live-updated via `mb.folderContext`.
- **Stable box reservation:** when `repository_context` names a GitHub repository, the
  standing line reserves one fixed line-unit slot (`--page-header-row-height`, never a
  hard-coded pixel height from one browser engine) from first paint, with a quiet
  `mb.createLoadingProgress("missing", …)` placeholder only if cold past
  `--loading-state-delay`, so GitHub metadata arriving asynchronously never shifts the
  tabs or `README`. Missing or indexing counters render as explicit pending states
  rather than fabricated zeros
  ([Placeholders Are Not Measurements](../../architecture/arch-live-delivery.md#placeholders-are-not-measurements)).
- **Single `View on GitHub` counterpart:** the corner `View on GitHub` split button
  remains the one counterpart link for the current page (`counterpart.py` tracks
  `Overview` → `github.com/<o>/<r>`, `Activity` → `github.com/<o>/<r>/pulse`, and
  `Contributors` → `github.com/<o>/<r>/graphs/contributors`); no panel duplicates a
  counterpart link in its metadata
  ([View on GitHub](../../../design-system.md#view-on-github)).

#### 2. `Overview` (`O`) — The `Repository Pulse` Panel

Registered as `repo.pulse` in `mb.folderOverview` (`placement: "summary"`,
`presentation: "surface"`, `collapsible: true`, `defaultExpanded: true`,
`printable: false`). Its `resolve(context)` returns `null` for any non-root path
(`context.path !== ""`) or any plain folder where `/api/git/repo` reports
`is_repo: false`.

Inside `.repo-pulse-body` (aligned to `--folder-overview-card-width` with text starting
`--file-tab-padding-x` in from the card edge per
`tests/test_folder_overview_alignment.py`, zero outer card border, hairline dividers,
and no control row of its own so `folder.file-overview` remains the one Overview control
row):

1. **About strip:** one-line repository description (clamped cleanly with full text in
   tooltip if unusually long), homepage link (`http`/`https` only), topic chips, and
   quick in-repo links to detected community files (`LICENSE`, `CONTRIBUTING.md`,
   `SECURITY.md`, `CODE_OF_CONDUCT.md`). At `@container kpress-doc (width >= 70rem)`,
   secondary About items (homepage, topics, community links, latest release detail) dock
   into the aligned 15 rem right rail beside `Repository Pulse`, keeping the main column
   even tighter.
2. **History and Tempo band:**
   - **Commit summary:** **`N` commits** on `<default/served branch>` (plus `M` across
     all branches when they differ), **time frame**
     (`<First Month Year> – <Latest Month Year>` · `<duration>`), latest commit subject
     and age; clicking the commit count switches to `Commits` (`H`). Shallow clones
     append an explicit muted badge (`Shallow since YYYY-MM-DD`).
   - **Repository counts:** branches count (`→` opens ref chooser `W` or `Activity`),
     tags and releases count (`→` opens `Activity`), open pull requests with
     ready/failing breakdown from `pull_status` (`→` opens `Pulls` `P`), and exact open
     issues count (`→` opens GitHub Issues).
   - **Compact commit-cadence sparkline:** lightweight semantic HTML/CSS bar chart (52
     weekly buckets or adaptive lifetime buckets, ~36 px tall, colored with
     `--chart-series-info`, non-data-axis hover lift/shimmer per
     [Charts](../../../design-system.md#charts), custom `mb.tooltip` showing exact date
     span and commit count).
     Zero Chart.js bundle on Overview.
     Clicking opens `Activity` (`Y`).
3. **Two-column Digest** (50/50 CSS grid at `--doc-measure`, stacking cleanly below
   narrow breakpoint):
   - **Top Contributors** (header with `.heading-tally` total contributor count +
     `All contributors` text-action button opening `Contributors` `C`): top
     `OVERVIEW_TOP_CONTRIBUTORS` rows (default target: 5, finalized by layout check),
     each one compact row with 20 px avatar (`mb.actorIdentity`), name / `@login`,
     commit count, thin share bar, and last-active age.
     Clicking a row opens `Contributors` (`C`) focused on that person’s profile.
   - **Recent Activity** (header with `Full activity` text-action button opening
     `Activity` `Y`): top `OVERVIEW_RECENT_ITEMS` rows (default target: 5) from the
     unified Activity feed, showing semantic kind icon, concise title/update summary,
     actor, and right-aligned age (`mb.ageLabelHtml`). Each row is a real `<a href>`
     link opening in place via `mb.navigation.openRoute` (`/commit/<sha>`, `/pull/<n>`,
     `/stack/<n>`, or `Activity` / GitHub for releases and issues).

#### 3. `Activity` (`Y`) Tab — Pulse Dashboard and Full News Feed

A `[[view]]` on `kind = "folder"` (`id = "activity"`, `label = "Activity"`, `key = "y"`,
`before = "treemap"`, full work width, lazy-loaded ES module stub as in
`builtin_plugins/agents/index.js`). Offered only when the served path is the root of a
Git repository or mirror.

- **Toolbar:**
  - Time window chip group: `24h` · `7d` · `30d` (default) · `90d` · `1y` · `All`.
  - Branch scope chip group: `Default branch (<name>)` (default) · `All branches`.
  - Active contributor filter chip (appears when navigated from a contributor profile,
    with clear `×`).
  - Quiet freshness age cue (for example, `Updated 3 min ago`, never “may be out of
    date”); manual re-checks flow through the shell’s single navigation **Refresh**
    (`static/refresh-plan.js`, key `1`), with an inline `Fetch` or `Retry` action shown
    only beside an explicit cold or failure notice
    ([Refresh, Retry, and Reload Page](../../../design-system.md#refresh-retry-and-reload-page)).
- **Band 1 — Pulse Summary:**
  - **KPI strip:** Commits in window (total and non-merge; click → `Commits`), Active
    contributors in window (of total; click → `Contributors`), Pull requests merged,
    opened, and closed in window plus currently open with readiness tally (click →
    `Pulls`), Issues open and opened/closed in window (GitHub only), Active branches
    touched and releases published in window, and net default-branch code churn (`F`
    files, `+A −D` via `changeLine`, for bounded windows ≤ `90d` or marked bounded when
    past cap).
  - **PR and Issue Velocity bars:** GitHub-Pulse-style proportional horizontal bars
    (merged vs opened PRs; closed vs opened issues) using Metabrowser’s existing
    PR/status color tokens with bold counts beside them.
  - **Commit Cadence Histogram and Day-of-Week Breakdown:** full-width semantic HTML/CSS
    bar chart over the selected window (hourly for `24h`, daily for `7d`/`30d`/`90d`,
    weekly for `1y`, adaptive weekly/monthly for `All`), hoverable via `mb.tooltip` with
    bucket range, commit count, and active author count, plus click-a-bar to narrow the
    News Feed below to that period.
    Beside or below it, a 7-bar day-of-week distribution (Mon–Sun).
- **Band 2 — Releases and Active Branches (collapsible):**
  - **Recent Releases:** latest releases with tag chip, title, `Latest` / `Pre-release`
    badge, author (`actorIdentity`), age, collapsible KPress-sanitized release-notes
    excerpt, pin-to-tag button (`POST /api/source/pin`), and GitHub release link.
    Falls back cleanly to recent Git tags (`refs/tags/*`) when offline or non-GitHub.
  - **Active Branches:** most recently updated branches (excluding default if listed
    separately), showing branch chip, last commit age, linked open/merged PR chip from
    `ref_pulls.py`, and pin-to-branch action.
- **Band 3 — Full News Feed:**
  - **Kind filter chips** (with exact counts): `All`, `Commits`, `Pull Requests`,
    `Branches and Tags`, `Releases`, `Issues` (GitHub only), and `Working tree` (once
    Git Status and `working-tree-changes` land).
  - **Source coverage bar:** compact muted line reporting each active source’s state
    (`ready`, `pending`, `stale`, `failed`, `unavailable`) and `covers_since` bound (for
    example, noting GitHub’s 300-event / 90-day `/events` boundary or
    `Local Git only — sign in with gh for PR and GitHub activity`).
  - **Chronological day-grouped feed:** local-day section headings (`Today`,
    `Yesterday`, `Dec 9, 2026`), combining:
    - **Standalone events:** PR opened, PR merged, PR closed, review verdict (`approved`
      / `changes-requested` when cached), release published, branch created, branch
      deleted, force-push, tag created, issue opened/closed, standalone commit on
      default branch.
    - **Clumped updates:** related burst changes within one UTC-aligned span and gap,
      such as `6 commits pushed to feature/example-branch` (expandable inline disclosure
      listing each commit linking to `/commit/<sha>`) or
      `3 commits, 2 comments on pull request #41` (linking to `/pull/41`).
    - **Squash-merge deduplication:** when a GitHub PR merge event (`merge_commit_sha`
      or matching `after` OID in `/activity`) corresponds to a commit on the default
      branch, the composer pairs them into one primary `merged` row carrying the commit
      link rather than emitting two redundant consecutive rows.
  - **Paging and keyboard contract:** server-paginated (`after`, `limit`), keyboard
    navigable under the Object Data Model’s pane-list contract (Arrows and `J`/`K` move
    focus, `Enter` opens and pushes history, `Right` expands a clumped update’s member
    list), and ready to mount on `mb.objects.mountList` once Phase 1 of the Object Data
    Model lands.

#### 4. `Contributors` (`C`) Tab — Directory, Timelines, and In-App Profiles

A `[[view]]` on `kind = "folder"` (`id = "contributors"`, `label = "Contributors"`,
`key = "c"`, `before = "treemap"`, full work width, lazy-loaded ES module stub).
Offered only at a Git or GitHub repository root.

- **Toolbar:**
  - Time window chip group: `All time` (default) · `1y` · `90d` · `30d`.
  - Branch scope chip group: `Default branch` (default, matching GitHub’s Contributors
    graph) · `All branches`.
  - Sort dropdown: `Commits` (default) · `Recent activity` · `Pull requests` (GitHub) ·
    `Name`.
  - Search input: filters by name, `@login`, or email.
  - `Include bots` checkbox (classifies `[bot]` logins and known automation accounts
    with a subtle `Bot` badge) and `Include co-authors` toggle (attributes
    `Co-authored-by:` commit trailers distinctly as co-authored counts rather than
    silently dropping or conflating them).
  - Quiet freshness age cue; explicit refreshes flow through the shell’s single
    navigation **Refresh** (`static/refresh-plan.js`, key `1`), with inline `Fetch` or
    `Retry` only beside an absence or failure notice.
- **Band 1 — Aggregate Activity Timeline:**
  - Full-width commit-activity histogram across the chosen time window, establishing the
    **shared horizontal time axis** (`axis.start` to `axis.end`) used by every
    contributor sparkline below.
  - Concise summary strip: total contributors, active contributors in the past 30 days,
    total commits in scope, full history time frame, and a `Shallow history` notice when
    `git/shallow.py` reports a shallow boundary.
- **Band 2 — Ranked Contributor Directory and Contributor Profile Detail Panel:**
  - **Directory list** (left/main area; responsive split pane at wide widths, or
    master-detail with inline/docked panel on narrower panes, single pane scroll owner):
    - Rank (`#1`, `#2`, …), avatar (`actorIdentity` with normalized GitHub avatar or
      placeholder glyph), bold display name, muted `@login` (or `Bot` / `Unlinked`
      badge), **commits** and percentage share, **PRs** (`opened` / `merged` from
      `catalog.sqlite3`), active span (`Jul 2026 – Dec 2026` and last-active age), and a
      **per-contributor sparkline** aligned to the aggregate chart’s exact X-axis so
      visual vertical scanning immediately distinguishes founders, past maintainers, and
      current active contributors.
    - Server-paginated (`after`, `limit`) with no 100-contributor cap.
  - **Contributor Profile Detail Panel** (populated when a contributor is selected, or
    preselected when drilling in from Overview):
    - **Identity header:** 48 px avatar (fetched at `?s=80` for crisp 2x rendering),
      display name, `@login`, `Bot` badge if applicable, and `View profile on GitHub`
      link (`data-web-view="open"`).
    - **GitHub profile facts (when resolved):** bio, company, location, website URL
      (validated `http`/`https` only), GitHub member since, public repositories count,
      and followers count.
    - **Identity transparency:** collapsible line showing merged Git author identities
      (for example, `2 Git author identities merged via GitHub` or the canonical email
      when unlinked), avoiding mystery around merged counts while keeping personal
      emails compact.
    - **Contribution summary in this repository:** commits (served/default branch and
      all branches), co-authored commits (if any), share of repo commits, first and
      latest commit dates, pull requests authored (open / merged / closed) and reviews
      given (from cached PR records), and **Top Touched Areas** (bounded on-demand
      top-level directory distribution for this contributor so a reader sees what
      subsystems they maintain).
    - **Recent Commits** (top 10, linking straight to `/commit/<sha>`) and **Recent Pull
      Requests** (top 10 from `catalog.sqlite3` with state and merge-readiness glyph,
      linking straight to `/pull/<n>`), plus **Recent Issues** once Phase 4’s `issues`
      table in `catalog.sqlite3` lands, and a **`View all in Activity`** button that
      switches to `Activity` (`Y`) pre-filtered to this contributor.

#### 5. `Issues` Main Tab, `/issues` List, and `/issue/<n>` Page (Phases 4–5)

Delivered cleanly in Phases 4 and 5 after core Repository Pulse (Phases 1–3) is shipped,
GitHub Issue tracking mirrors Pull Request viewing end to end so readers get fast
offline browsing, searching, and reading without rebuilding any presentation or cache
machinery:

- **Sidebar placement and open-mode rules:** **`Issues`** sits directly beside `Pulls`
  in `MAIN_TABS` (`Files` · `Pulls` · `Issues` · `Commits`, key settled in
  [RP-7](#rp-7-keyboard-shortcut-for-the-issues-main-navigation-tab)). The server draws
  the tab only when the served root is a GitHub mirror or GitHub checkout (the exact
  condition `Pulls` uses in `static/pulls-nav.js`), adding zero startup cost on plain
  folders or non-GitHub Git repositories.
- **Address space, URL routing, and Quick Search:**
  - `/issues`
    (`?state=open|closed|all&label=&assignee=&author=&milestone=&sort=updated|created|comments`)
    selects the route-backed `issue-list` kind and mounts wide rows on
    `mb.objects.mountList` sharing the `Issues` sidebar panel’s filter state and
    collection.
  - `/issue/<n>` selects the route-backed `issue` kind and mounts the single-issue page
    in the main pane while highlighting `#n` in the `Issues` sidebar panel.
  - `builtin_plugins/github/urls.py` reduces `github.com/<o>/<r>/issues` and
    `github.com/<o>/<r>/issues/<n>` into those canonical addresses (so
    `metab <issue-url> --present` opens `/issue/<n>` directly), and `counterpart.py`
    maps them back for the header corner’s `View on GitHub` button.
  - Quick Search (`T` or `/`) searches cached issues in `catalog.sqlite3` (`issues` and
    `issues_fts`) alongside cached pull requests (queries starting with `#` match both
    PRs and issues offline, distinguished by their state glyph; zero GitHub calls while
    typing).
- **Shared Conversation View extracted from Pull Requests (zero duplication):**
  - Pull Request viewing already implements bounded comment storage, inert KPress
    Markdown rendering, Mermaid diagram frames, repository link enhancement, label
    chips, actor badges, and image-preserving repaints.
    Rather than cloning `pull-page.js`, Phase 5 extracts a shared
    **`builtin_plugins/github/conversation-view.js`** module and reuses
    **`pull_text_render.py`** (`render_text` in the shared `markdown_projection_worker`
    child under `INERT_RENDER_DEADLINE_MS`) and `pull_record.py` value types
    (`PullActor`, `PullLabel`, `IssueComment`, `PullRefreshStamp`, `record_revision`)
    across both PRs and Issues:
    - **Header:** shared `.view-header` frame showing issue state icon (`open` green,
      `closed` completed purple check, `closed` not-planned muted slash), title, `#n`,
      author (`actorIdentity` with `contributor_id` drilling into `Contributors`),
      created/updated/closed age, comment count, and corner `View on GitHub`.
    - **Body and comment stream:** description plus paginated/bounded comments rendered
      as inert HTML through `pull_text_render.render_text` (content-keyed so unchanged
      comments never re-render), with author association badges (`OWNER`, `MEMBER`,
      `CONTRIBUTOR`), reactions, collapsed hidden comments, Mermaid diagrams, and
      in-place link rewriting (`repository-links.js` resolving `#N` to `/pull/<n>` or
      `/issue/<n>` and commit SHAs / repo paths in place).
    - **Chronological timeline events:** closed/reopened (`state_reason`), labeled,
      assigned, milestoned, and **cross-referenced by pull request `#N` or commit
      `<sha>`** (clickable in-app links straight to `/pull/<n>` or `/commit/<sha>`).
    - **Metadata strip / wide rail:** Assignees, Labels (reusing cached `labels.json`
      colors), Milestone, **Linked Pull Requests** (`linked_pulls` references opening
      `/pull/<n>`), and Participants.
    - **What stays PR-only:** `Guided Review`, `Docs`, `Changes`, `Checks`, merge
      readiness, branch comparisons, and line-anchored review threads remain exclusive
      to `pull-request`; an `issue` opens directly on its single Conversation view.
- **Automatic upgrade of Pulse, Activity, and Contributors:** once Phases 4–5 ship,
  `Overview`’s Open Issues count opens `/issues` in-app, `Activity`’s Pulse Issue
  Velocity bars switch from bounded `/events` to exact unlimited-window counts from
  `catalog.sqlite3`’s `issues` table, `GET /api/updates` adds the `issues`
  `[[collection_source]]` (`opened`, `closed`, `reopened`, `comment` clumping) linking
  every `{type: "issue", id: "<n>"}` to `/issue/<n>`, Contributor Profiles add issue
  metrics and recent issues, and `pull-request` pages link referenced issues directly to
  `/issue/<n>`.

### Components and Module Layout

| Layer | New / updated modules | Responsibility |
| --- | --- | --- |
| Prerequisite storage foundation (Phase 0) | `src/metabrowser/cache/local_sqlite.py`, `src/metabrowser/cache/provider_blobs.py` (new), `src/metabrowser/home.py`, `src/metabrowser/builtin_plugins/github/pull_catalog.py` (`CATALOG_SCHEMA = 4`), `pull_record.py` | Flock-free local SQLite WAL connection manager (`BEGIN IMMEDIATE`, `busy_timeout = 5000`, jittered `SQLITE_BUSY` retry, four-case RO and zero-side-effect `GET` matrix, FD-free `PrivateDirectory.verify_entry`, `pulls_fts`, warm RAM overlay, post-backfill `VACUUM`), Model 3 `ProviderBlobStore` (lock-free atomic blob write + short `BEGIN IMMEDIATE` pointer/CAS commit in `blob_meta`), and retirement of `sqlite_access.PROCESS_HANDLES`, GitHub `source_alias_lock` writes, and all 11 tiny `< 4 KiB` JSON sidecars ([Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md), epic `mb-vzw0`) |
| Core Git analytics | `src/metabrowser/git/pulse.py` (new), `src/metabrowser/git/routes.py`, `src/metabrowser/git/wire.py` | Bounded single-flight background history indexer (`PulseIndexService`), single-pass `git log` header aggregation, net window `git diff --shortstat`, contributor ranking and shared-axis sparklines, bounded per-contributor recent commits and touched directories, `ref_state` memoization, and `/api/git/{pulse,contributors,contributor}` routes |
| Core activity composer | `src/metabrowser/updates/` (new: `clump.py`, `composer.py`, `sources.py`, `routes.py`) | Pure deterministic UTC-span clumping function, squash-merge pairing, core `commits` and `refs` sources, plugin source registration seam (forward-compatible with `[[collection_source]]`), and `GET /api/updates` plus `GET /api/updates/item` |
| GitHub plugin snapshots (Phases 1–3) | `src/metabrowser/builtin_plugins/github/repo_metadata.py`, `contributors.py`, `activity.py` (new), `avatars.py`, `sidekick.py`, `manifest.toml`, `urls.py`, `src/metabrowser/cache/paths.py` | Offline-read / async-refresh tables inside unified WAL `sources/<slug>/pulls/catalog.sqlite3` (`repo_metadata`, append-only `commit_attributions`, `contributor_profiles`, `repo_activity`) plus `ProviderBlobStore` for large release notes, over `cache/local_sqlite.py` and `gh_budget.py`: `RepoPulseMeta` 1-point GraphQL snapshot, batched commit→user GraphQL contributor resolver + `pulls` join, conditional-ETag `/activity` + bounded `/events` snapshot, avatar size support (`40` and `80`), `cache-clear` (`clear_pulls`) wiring, and optional GitHub URL routing for `/pulse`, `/activity`, `/graphs/contributors` |
| GitHub plugin Issues and shared Conversation (Phases 4–5) | `src/metabrowser/builtin_plugins/github/issue_catalog.py`, `issue_record.py`, `issue_list_refresh.py`, `issue_route.py`, `issue_markdown.py`, `conversation-view.js`, `issue-page.js`, `issues-panel.js` (new), `pull-page.js`, `urls.py`, `manifest.toml`; `src/metabrowser/static/issues-nav.js`, `issue-route.js`, `main-tabs.js`, `refresh-plan.js`; `src/metabrowser/view_routes.py`, `keymap.py`, `counterpart.py` | `issue_checkpoint`, `issues`, `issues_fts`, and `issue_refresh_stamps` tables inside unified WAL `sources/<slug>/pulls/catalog.sqlite3` (via `cache/local_sqlite.py`), per-issue `ProviderBlobStore` records (`issue-<n>.json` reusing `pull_record.py` models and `pull_text_render.py` with zero per-issue `.refresh.json` sidecars), extracted shared `conversation-view.js` used by both PRs and Issues, `Issues` main tab beside `Pulls`, `/issues` and `/issue/<n>` address space, Quick Search provider, `updates` `issues` source, and bi-directional `#N` link resolution |
| Folder and repo UI | `src/metabrowser/builtin_plugins/folder/` (`repo-pulse-panel.js`, `activity-view.js`, `activity-model.js`, `contributors-view.js`, `contributors-model.js`, `pulse-store.js`, `pulse.css`), `src/metabrowser/static/view-header.js`, `src/metabrowser/static/refresh-plan.js`, `src/metabrowser/counterpart.py` | Root header standing line, shared client `pulse-store` (converging onto `mb.objects` / `mb.objects.projection` so header, `Overview`, `Activity`, and `Contributors` share cached objects and projections with zero duplicate fetches), `repo.pulse` Overview panel, compact repo-root `File Overview` strip, lazy-loaded `Activity` (`Y`) and `Contributors` (`C`) folder views, single navigation Refresh integration, pure DOM-free `*-model.js` modules, and counterpart URLs |

### API Changes and Wire Contracts

Every new route adheres to Metabrowser’s core/plugin boundary, uses UTC-second ISO-8601
timestamps (`YYYY-MM-DDTHH:MM:SSZ`), carries an opaque `generation`, and is directly
inspectable via `metab --api`.

#### Core Routes (Provider-Agnostic, Always Available on Any Git Repo or Mirror)

| Route | Parameters | Response shape |
| --- | --- | --- |
| `GET /api/git/pulse` | `window=24h\|7d\|30d\|90d\|1y\|all`, `scope=default\|all`, `include_churn=0\|1`, `sync=0\|1` | `{is_repo, generation, scope, default_branch, served_ref, shallow, shallow_since, progress: {state, commits_scanned, truncated, covers_since}, totals: {commits_default, commits_all, commits_window, non_merge_window, branches, tags, contributors_total, contributors_window}, timeframe: {first_commit_at, last_commit_at}, latest_commit, cadence: {unit, buckets: [{start, end, commits, authors}]}, by_weekday: [7 ints], active_branches: [...], top_contributors: [...], churn: {state, files, additions, deletions, exact, reason?}}` |
| `GET /api/git/contributors` | `window=all\|1y\|90d\|30d`, `scope=default\|all`, `sort=commits\|recent\|name`, `q=`, `include_bots=0\|1`, `include_coauthors=0\|1`, `after=`, `limit=`, `sync=0\|1` | Collection envelope `{rows, next_after, complete, truncated, generation}` plus `{is_repo, progress, totals, axis: {start, end, unit, bucket_count}}`. Each row is a `contributor` summary `{type: "contributor", id, href, title, updated_at, actor, commits, coauthored_commits, share, first_commit_at, last_commit_at, is_bot, emails_count, sample_commit_oid, sparkline: [ints]}` |
| `GET /api/git/contributor` | `id=<contributor_key>`, `scope=default\|all`, `commits_limit=`, `sync=0\|1` | Single `contributor` object with `recent_commits` (`commit` summaries) and bounded `areas` (`[{path, commits, share}]`, `areas_truncated`) |
| `GET /api/updates` | `window=24h\|7d\|30d\|90d\|1y\|all`, `kinds=`, `actor=`, `scope=default\|all`, `sources=`, `after=`, `limit=`, `sync=0\|1` | Collection envelope `{rows, next_after, complete, truncated, generation}` plus `{sources: [{id, state, covers_since?, reason?}], counts_by_kind}`. Each row is an `event` or `update` object following the unified `Event/v1` and `Update/v1` object contracts |
| `GET /api/updates/item` | `type=update\|event`, `id=<item_id>` | Single resolved `update` or `event` object reference (supporting drill-down and agent `ViewState` lookup) |

#### GitHub Plugin Routes (Offline-Only `GET`, Same-Origin Async `POST`)

All mounted under `/api/plugin/github/` in `builtin_plugins/github/manifest.toml` and
registered in `tests/test_github_route_table.py` and
`tests/test_github_drawn_from_disk.py`:

| Route | Method | Storage under `sources/<slug>/pulls/` | Behavior |
| --- | --- | --- | --- |
| `repo-metadata` | `GET` | `catalog.sqlite3` (`repo_metadata`) + `ProviderBlobStore` (`release-<id>.json` for large release notes) | Returns cached `{state, freshness, revision, last_refresh, repository: {…}}` carrying the `repository.standing` facet (stars, forks, watchers, visibility, archived/fork/template/parent, description, homepage, license, topics, exact open issues and PR counts, default-branch CI state, latest release, release count) and `release` summaries. Never calls `gh`. |
| `repo-metadata-refresh` | `POST` | `catalog.sqlite3` (`repo_metadata`) + `ProviderBlobStore` | Starts or joins a single-flight `RepoPulseMeta` 1-point GraphQL refresh behind `gh_budget`, committing via `BEGIN IMMEDIATE` (and Model 3 write-ahead blob commit for oversized release notes). Returns `202` immediately. |
| `contributors` | `GET` | `catalog.sqlite3` (`commit_attributions`, `contributor_profiles`, `pulls`) | Returns cached immutable `commit_oid -> gh_login` mappings, cached mutable user `profile` facets (`login -> {name, avatar_url, bio, company, location, website_url, html_url, followers, public_repos, created_at}`), and PR counts/recent PRs aggregated from `pulls`. Never calls `gh`. |
| `contributors-refresh` | `POST` | `catalog.sqlite3` (`commit_attributions`, `contributor_profiles`) | Accepts optional `{logins?: [...], sample_oids?: [...]}` (explicit click uses `readers_own()`; initial top-batch uses automatic/speculative budget). Batches only unresolved commit OIDs and stale user profiles at 1 GraphQL point per batch, writing via short `BEGIN IMMEDIATE` upserts. |
| `activity` | `GET` | `catalog.sqlite3` (`repo_activity`, `pulls`, `repo_metadata`) | Returns cached GitHub ref activity (`/activity`), bounded repo events (`/events`), release events, and indexed PR lifecycle events from `pulls`. Serves both direct `--api` inspection and the core `/api/updates` composer’s GitHub source. |
| `activity-refresh` | `POST` | `catalog.sqlite3` (`repo_activity`) | Conditional-ETag (`If-None-Match`) refresh of `GET repos/{o}/{r}/activity` and bounded `GET repos/{o}/{r}/events` under `gh_budget`. `304` answers spend 0 rate-limit points and preserve the existing `revision`. |
| `issues` (Phase 4) | `GET` | `catalog.sqlite3` (`issue_checkpoint`, `issues`, `issues_fts`) | Offline catalog window and Quick Search (`?state=`, `label=`, `assignee=`, `author=`, `milestone=`, `sort=`, `q=`, `after=`, `limit=`) returning canonical `issue` summaries in `{rows, next_after, complete, truncated, generation}`. Never calls `gh`. |
| `issues-refresh` (Phase 4) | `POST` | `catalog.sqlite3` (`issue_checkpoint`, `issues`, `issues_fts`, `issue_refresh_stamps`) | Single-flight incremental async catalog refresh (GraphQL `repository.issues` or REST `repos/{o}/{r}/issues?since=` filtering out PRs) behind `RefreshCoordinator`, `gh_budget`, and shared `rate_hold`, committing via WAL `BEGIN IMMEDIATE` (with post-backfill `VACUUM` above threshold). Returns `202` immediately. |
| `issue` (Phase 5) | `GET` | `ProviderBlobStore` (`issue-<n>.json`) + `catalog.sqlite3` (`issue_refresh_stamps`, `issues`) | Returns cached `issue` object with `description` and `conversation` facets (comments, reactions, timeline events, `linked_pulls`), freshness verdict (closed issues vouched fresh by `issues` when `updated_at` matches), and content-derived `record_revision`. Never calls `gh`. |
| `issue-refresh` (Phase 5) | `POST` | `ProviderBlobStore` (`issue-<n>.json`) + `catalog.sqlite3` (`issue_refresh_stamps`) | Single-flight conditional `If-None-Match` refresh of issue details, comments, and timeline events under `gh_budget`, published via Model 3 `ProviderBlobStore` (lock-free atomic blob write + short `BEGIN IMMEDIATE` pointer/CAS stamp commit). Preserves last-known-good record on failure; returns `202` immediately. |
| `issue-markdown` (Phase 5) | `GET` | `ProviderBlobStore` (`issue-<n>.json`) | Renders `body` or `issue_comment/<id>` as inert HTML through `pull_text_render.render_text` in the shared `markdown_projection_worker` child (content-keyed cache, never calling `gh`). |

All GitHub provider state lives inside one unified per-source WAL database
(`sources/<slug>/pulls/catalog.sqlite3`, `CATALOG_SCHEMA = 4+` managed by
`cache/local_sqlite.py` with zero `flock`, zero `sqlite_access.PROCESS_HANDLES`,
`BEGIN IMMEDIATE`, `busy_timeout = 5000`, jittered `SQLITE_BUSY` retry, FD-free
`fstatat`/`acl_get_link_np` privacy checks, and the four-case RO/zero-side-effect `GET`
reader matrix) paired with Model 3 `ProviderBlobStore` atomic files under
`sources/<slug>/pulls/` (spelled in `cache/paths.py`) for `>= 4–16 KiB` detail payloads
(`<n>.json`, `issue-<n>.json`, and oversized release notes).
Every table and blob is scoped to `reader = "gh:<login>"`, bounded by measured caps, and
deleted automatically by `POST /api/plugin/github/cache-clear` (`clear_pulls`). Because
already-shipped `pull_catalog.py:_admit` inspects `header[60:64]` (`user_version`)
before rejecting WAL headers, bumping `CATALOG_SCHEMA` from `3` to `4` gives free
cross-release safety without changing `layout.yml` (`f04`).

### Identity Merging and Privacy Rules

Contributors often commit under multiple email addresses (personal, work, GitHub
`users.noreply.github.com`), and repositories can contain automation or test identities.
The merge pipeline is deterministic and transparent:

1. **Local Git baseline:** Group commits by lowercased `author_email` (falling back to
   lowercased `author_name` when email is empty), picking the most recent non-empty
   `author_name` as display name and recording one origin-reachable `sample_commit_oid`.
   (Store reads keep `GIT_DISABLE_MAILMAP_ARGS` per `git/process.py`.)
2. **Verified GitHub identity resolution (when GitHub snapshot is present):** Each
   `sample_commit_oid` resolved via GraphQL `Commit.author.user` maps its email to a
   canonical GitHub `login`. All local emails mapping to the same `login` merge into one
   `contributor` object (`id = "gh:<login>"`), summing commits, taking
   `min(first_commit_at)` and `max(last_commit_at)`, summing bucketed sparklines
   element-wise, and attaching the contributor’s `catalog.sqlite3` PR statistics.
3. **Unresolved local authors:** Emails that do not resolve to a GitHub user (or when
   offline / non-GitHub) stay distinct contributors keyed by a stable deterministic
   digest of their normalized email (`id = "git:<short-hash>"`), labelled with their
   commit author name. Raw commit emails are shown only inside the explicit
   merged-identities disclosure when a reader inspects that contributor, never leaked
   into public URLs or logs.
4. **Bots and co-authors:** Accounts ending in `[bot]` or matching GitHub’s `Bot`
   actor/app avatar path (`/in/<id>`) are flagged `is_bot: true`. `Co-authored-by:`
   trailers are parsed into `coauthored_commits` when `include_coauthors=1` rather than
   double-counting primary commit totals by default.

### Consistent Object Model, Immutability, and Cache-First Async Refresh

Every new surface in this plan—repository standing, `Overview` `Repository Pulse`,
`Activity`, `Contributors`, and Contributor Profiles—is built on one unified data and
caching contract rather than ad-hoc per-panel fetches or bespoke cache files.

#### 1. Canonical Object, Collection, and Projection Consumption

All surfaces read canonical objects, collections, and projections from one shared client
store (`pulse-store.js`, converging onto `mb.objects` in `static/object-store.js`):

| Surface | Reads from shared store | Canonical objects / facets / projections |
| --- | --- | --- |
| Root `.view-header` | `{type: "repository", id: "root"}` + `folder` totals | `repository.standing` (stars, forks, watchers, visibility, license, CI, latest release) and `release` reference |
| `Overview` (`O`) — `Repository Pulse` | `projection("git-pulse", {window: "all", scope: "default"})`, `{type: "repository", id: "root"}`, compact `wide-row` slices of `contributors` and `updates` | `repository`, `contributor` summaries, `update` and `event` summaries, `commit` reference (`latest_commit`), `release` reference |
| `Activity` (`Y`) | `projection("git-pulse", {window, scope})`, `collection("updates", …)`, `collection("releases")`, `collection("refs")` | `repository`, `update`, `event`, `release` (plus `notes` facet on expand), `ref` (with linked `pull-request` references), `commit`, `pull-request` |
| `Contributors` (`C`) and Profile panel | `collection("contributors", {window, scope, sort, q, …})`, single `contributor` detail with facets | `contributor` summaries + atomic `profile`, `pulls`, `areas`, and `identities` facets; linked `commit`, `pull-request`, and (Phase 4+) `issue` references |
| `Issues` main tab, `/issues`, and `/issue/<n>` (Phases 4–5) | `collection("issues", {state, label, assignee, author, milestone, sort, q})`, single `issue` object with facets | `issue` summaries (in `nav-row` and `wide-row` on `mb.objects.mountList`) + atomic `description` and `conversation` facets; linked `pull-request` and `commit` references |

When a projection response carries embedded top-N objects (`top_contributors`,
`latest_commit`, `latest_release`), the store adapter seeds them into the object tables
immediately so switching from `Overview` to `Activity`, `Contributors`, or a Contributor
Profile paints on the first frame from held state.

#### 2. Immutability Versus Mutability Taxonomy and Three-Tier Storage Placement

Metabrowser’s cache architecture already separates **repo-derived Git facts**
(`repos/<store key>/`, derived purely from Git objects) from **provider observations**
(`sources/<slug>/pulls/`, what GitHub said to a specific signed-in reader; see
[Repository Cache](../../architecture/arch-repository-cache.md#layout)). Prerequisite
Phase 0
([Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md),
synthesized from [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12) and local cache
benchmarks) adds an explicit **three-tier physical placement rule** inside
`sources/<slug>/pulls/`: **Tier 0** small bounded atomic JSON (`<= 512 KiB–1 MiB` /
`<= 1,000` rows), **Tier 1** compact WAL SQLite tables inside `catalog.sqlite3` for
unbounded catalogs (`> 1,000` rows, multi-filter pagination, FTS5) and tiny `< 4 KiB`
operational metadata (eliminating 40x APFS block waste from thousands of tiny sidecar
files), and **Tier 2** plain atomic per-entity `ProviderBlobStore` files for
`>= 4–16 KiB` detail blobs (`<n>.json`, `issue-<n>.json`, heavy release notes) where
direct file reads outperform SQLite blobs and avoid overflow-page bloat.
Every data item in Repository Pulse and Issues falls into one of four durability tiers:

| Tier | What belongs here | Standard cache location and physical tier | Refresh and invalidation rule |
| --- | --- | --- | --- |
| **A. Inherently immutable** (content- and OID-addressed) | Git commit headers, commit diffs, `change-sizes/`, pinned-revision `file_ages`, prepared comparison manifests, per-commit header records, verified `commit_oid -> gh_login` attribution entries, and content-keyed inert Markdown renders (`sha256(part + link_base + body)` in `pull_text_render.py`) | Git-derived items live in memory on local folders and under `repos/<store key>/` on bare stores (keyed by OID and reading version, surviving app upgrades); `commit_oid -> gh_login` entries live in the append-only Tier 1 table `commit_attributions(oid PK, login, email_hash)` inside reader-scoped `sources/<slug>/pulls/catalog.sqlite3`; inert Markdown renders memoize by content hash | Compute or fetch **once** and reuse indefinitely under its key; never re-query resolved commit OIDs until explicit `cache-clear`, and never re-render unchanged PR or issue comment bodies. OID-addressed routes may carry `http_caching.immutable_headers`. |
| **B. Incrementally immutable historical aggregates** (keyed by `(scope, ref_state)`) | `PulseIndexService` commit totals, history timeframe, cadence histograms, weekday counts, contributor commit tallies and sparklines, and bounded net window churn | In-memory LRU and `git/route_memo.py` under `ref_state` for every repository (preserving `test_local_browsing_in_process_never_calls_the_application_cache` so local folders never touch the cache root); optional store-side `repos/<store key>/pulse-cache/` only for already-published bare stores | Strictly deterministic for one `ref_state`. On a fast-forward branch move (`git merge-base --is-ancestor old_tip new_tip`), walk only `old_tip..new_tip` and merge additively into the cached `old_tip` aggregate; on a non-ancestor move (force-push or rewind), recompute cleanly. Conditional HTTP `ETag` via `http_caching.build_scoped_etag` (`304` on match). |
| **C. Periodically mutable provider snapshots and records** (reader-scoped, TTL and ETag) | Tier 1 rows in `catalog.sqlite3`: `repo_metadata`, `contributor_profiles`, `repo_activity`, `pulls`/`pulls_fts`/`pull_status`, operational refresh/probe stamps, and (Phases 4–5) `issue_checkpoint`/`issues`/`issues_fts`/`issue_refresh_stamps`; Tier 2 blobs in `ProviderBlobStore`: `<n>.json`, `issue-<n>.json`, and oversized release notes; Tier 0 bounded snapshots (`labels.json`, `stacks.json` or folded operational rows) | Unified per-source WAL `sources/<slug>/pulls/catalog.sqlite3` (`CATALOG_SCHEMA = 4+` via `cache/local_sqlite.py`) + Model 3 `ProviderBlobStore` under `sources/<slug>/pulls/` (spelled in `cache/paths.py`, scoped to `reader = "gh:<login>"`, cleared by `POST cache-clear`, zero GitHub `source_alias_lock` or `PROCESS_HANDLES`) | Budgeted async `POST` under `gh_budget.py` and `rate_hold`, using `If-None-Match` (`304` spends 0 points). Each snapshot or record computes a **content-derived `revision`** (SHA-256 of canonical payload excluding `fetched_at` and upstream ETags, matching `record_revision` in `pull_record.py`); unchanged closed issues are vouched fresh by `catalog.sqlite3`’s `issues` table without per-issue refetches. |
| **D. Live working-tree state** | `file`, `folder`, directory totals, folder rollups, and future `working-tree-changes` (`/status`) | Process memory (`InventoryProvider`, `_ROLLUP_BODY_CACHE`) | Driven by `/api/events` SSE (`fs.change`, `file.changed`) and `http_caching.build_scoped_etag`. |

**Critical storage invariants upheld by construction:**

- **Local folders never touch the application cache.** Serving a plain folder or local
  Git checkout without a GitHub refresh never resolves or creates the cache directory
  (`arch-repository-cache.md`, `arch-git.md#change-sizes`). Even on a GitHub checkout,
  `GET` routes create nothing; only an async GitHub `POST` refresh publishes an
  unattached source and writes into `sources/<slug>/pulls/`.
- **Zero `f04` layout migration and clean cross-release safety.** Keeping all unified
  WAL tables inside `sources/<slug>/pulls/catalog.sqlite3` and all Tier 2 blobs inside
  `sources/<slug>/pulls/` preserves `layout.yml` (`f04`) and automatic `clear_pulls`
  cleanup. Bumping `CATALOG_SCHEMA` from `3` to `4` lets already-shipped releases inspect
  `user_version` first in `pull_catalog.py:_admit` and cleanly report `newer_cache`
  without touching the WAL database.
- **Honest `flock` boundary.** GitHub provider writes eliminate `source_alias_lock` and
  `sqlite_access.PROCESS_HANDLES` in favor of WAL `BEGIN IMMEDIATE` and Model 3
  `ProviderBlobStore`, while core Git-cache locks (`store_fetch_lock`,
  `staging_entry_lock`, and `use.lock`) keep `flock` where FD inheritance into `git`
  child processes and `O_RDONLY` shared reads are required.

#### 3. Idempotent Cache Updates and Seamless Cache-First Async Re-Render Loop

Every Repository Pulse and Issues surface extends Metabrowser’s existing
[Drawn From Disk](../../architecture/arch-plugin-github.md#drawn-from-disk) invariant
(`tests/test_github_drawn_from_disk.py`) into one uniform read-refresh-reconcile cycle:

1. **Render from cache first (`GET` is strictly offline, lock-free, and
   zero-side-effect).** Every `GET` route answers immediately from disk cache, local Git
   store, or memory without acquiring `flock` or starting network work.
   SQLite reads go through `cache/local_sqlite.py`’s four-case WAL reader matrix (reuse
   active in-process pooled connection; quiescent DB via `?mode=ro&immutable=1` with
   pre/post `stat` verification so zero `-wal`/`-shm` files are created and `chmod 500`
   read-only cache roots keep passing; live `-wal`+`-shm` via `?mode=ro`; or bounded
   private `$TMPDIR` copy for a crashed `-wal` on a read-only directory), while Tier 2
   detail records read directly from atomic `ProviderBlobStore` files.
   Cold or in-progress items return explicit readiness states (`absent`, `pending`,
   `indexing`), never fabricated zeros
   ([Placeholders Are Not Measurements](../../architecture/arch-live-delivery.md#placeholders-are-not-measurements)).
2. **Idempotent, single-flight async refresh (`POST`).** Background and reader-asked
   refreshes coalesce in `RefreshCoordinator`, run all network and Git work outside any
   SQLite transaction or hierarchy lock (`require_no_hierarchy_locks`), check
   `gh_budget` and `rate_hold`, and publish via short WAL `BEGIN IMMEDIATE` transactions
   (with `busy_timeout = 5000` and jittered `SQLITE_BUSY` retry) or Model 3
   `ProviderBlobStore` (lock-free atomic blob write followed by a short
   `BEGIN IMMEDIATE` pointer/CAS revision commit that rejects superseded writers).
   - **Idempotency:** re-running a refresh when upstream data has not changed (via `304`
     or identical payload) updates only `last_refresh` and preserves the exact same
     content-derived `revision` / `generation`.
   - **Last-known-good preservation:** a failed, offline, or rate-limited refresh
     records failure state in the operational stamp table (or in `Unwritten` if the
     cache is read-only), keeping the previously cached snapshot and blob intact so
     rendered data never disappears on transient errors.
3. **Seamless in-place re-render from cache.** When a refresh completes or `ref_state`
   moves, the browser re-reads the cache `GET` route with `If-None-Match` (receiving a
   cheap `304` when `revision` did not move).
   When `revision` or `generation` advances, `pulse-store.js` / `mb.objects` updates
   canonical objects and facets atomically and notifies mounted views to patch in place
   via `update(next)`:
   - Preserves scroll position (using `preserveScrollAnchor` / `anchoredScrollTop` per
     [Automatic Live Updates](../../../design-system.md#automatic-live-updates) so ready
     updates apply automatically in place without withholding behind “new rows”
     buttons), keyboard focus, expanded disclosures, reserved line-unit box heights
     (`Regions Keep Their Boxes`), and unchanged avatar `<img>` nodes
     (`A Repaint Keeps Its Images`, using `loading="eager"` for windowed rows on
     WebKit/`WKWebView`).
   - Clock-triggered background refreshes run quietly without spinner noise or “may be
     out of date” copy (`Refreshing Content`); reader-initiated refreshes flow through
     the shell’s single navigation **Refresh** (`static/refresh-plan.js`).
   - Revision-dependent Git projections scope to the active pin/subject generation
     (`SourcePinGuard` / `409 pin_changed` in
     [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md)),
     while repository-level GitHub snapshots scope to `(source_slug, reader)` and
     survive pin switches without re-fetching.

#### 4. Measured Bounds, Zero Chart.js Overhead, and Rate-Limit Discipline

- **Measure before bounding.** Every cap (`PULSE_MAX_COMMITS`, `PULSE_PREFIX_COMMITS`,
  `PULSE_CHURN_MAX_COMMITS`, `CONTRIBUTOR_PROFILE_BATCH_SIZE`,
  `CONTRIBUTOR_AREAS_MAX_COMMITS`, `OVERVIEW_TOP_CONTRIBUTORS`, `OVERVIEW_RECENT_ITEMS`,
  snapshot TTLs, and max cache file bytes) is set by a committed measurement record
  across small, medium (`jlevy/metabrowser`), and large repositories (50k+ commits)
  before shipping, with the measurement recorded beside the constant in code
  ([AGENTS.md](../../../../AGENTS.md#browser-and-plugin-boundary)).
- **Background single-flight indexing.** `PulseIndexService` limits concurrent Git
  history scans (mirroring `GIT_AGES_MAX_CONCURRENT_READS` in
  `git/file_ages_service.py`) and cancels superseded work when `ref_state` moves.
- **Zero Chart.js overhead on Overview and default tabs.** All sparklines, cadence
  histograms, weekday bars, and PR/issue velocity bars render as accessible semantic
  HTML/CSS (following `builtin_plugins/agents/home.js` and
  `builtin_plugins/folder/file-totals-panel.js`). `mb.ensureAsset("chart")` stays
  strictly on demand.
- **GitHub API budget.** Opening a GitHub repository spends at most **1 GraphQL point**
  for `repo-metadata`, **1 GraphQL point** for unresolved top contributor commits and
  stale profiles, and **0–2 REST points** (0 on `304` ETag match) for `activity` and
  `events`—less than 1% of `AUTOMATIC_CORE_PER_HOUR`, respecting `BACKGROUND_FLOOR` and
  `SPECULATIVE_CORE_PER_HOUR` so PR browsing and readiness scans are never starved.

### Architecture and Design Documentation Alignment

Per [Architecture Documents](../../../dev-workflow.md#architecture-documents), existing
`arch-*.md` files describe implemented `main` and carry automated table checks, so no
architecture document is rewritten prematurely before code ships.
The audit below confirms zero unresolved contradictions and records the exact
documentation updates each implementation phase makes when it lands:

| Document | Alignment check and phase update |
| --- | --- |
| [Metabrowser Concepts](../../../metabrowser-concepts.md) and [System Design](../../../metabrowser-system-design.md) | Consistent: reinforces separate lifetimes for immutable Git revisions vs. separately refreshed GitHub data, shortening the path from overview to evidence, and preserving the reader’s place during async updates. |
| [Repository Cache](../../architecture/arch-repository-cache.md) and [Mirror Acquisition and Refresh](../../architecture/arch-mirror-acquisition-and-refresh.md) | Consistent: local folders never touch the cache; GitHub provider tables and blobs stay inside `sources/<slug>/pulls/`; store-derived caches stay under `repos/<store key>/`; Phase 0 moves GitHub provider writes off `source_alias_lock` and `PROCESS_HANDLES` onto `cache/local_sqlite.py` WAL + `ProviderBlobStore` while keeping core Git-cache `flock` (`store_fetch_lock`, `staging_entry_lock`, `use.lock`) and `LockOrder` intact. Phase 0 updates `arch-repository-cache.md`; Phase 1/2 updates it if `repos/<store key>/pulse-cache/` is enabled. |
| [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md) | Consistent: all new GitHub routes follow offline `GET` / async `POST`, `cache/local_sqlite.py` WAL (`CATALOG_SCHEMA = 4+`), `ProviderBlobStore`, `gh_budget.py`, `clear_pulls`, `tests/test_github_route_table.py`, and `tests/test_github_drawn_from_disk.py`. Phase 0 upgrades `catalog.sqlite3` to WAL and folds tiny sidecars; Phases 1–3 add the `repo_metadata`, `commit_attributions`, `contributor_profiles`, and `repo_activity` tables plus six routes; Phases 4–5 add `issue_checkpoint`, `issues`, `issues_fts`, `issue_refresh_stamps`, `ProviderBlobStore` `issue-<n>.json` blobs, the five Issues routes, and the shared Conversation architecture. |
| [Git Reading and History](../../architecture/arch-git.md) | Consistent: all Git commands run via `git/process.py` (`_STORE_READ_COMMANDS`, `GIT_DISABLE_MAILMAP_ARGS`); `PulseIndexService` mirrors `FileAgesService` and `git/route_memo.py`. Phases 1–2 add `/api/git/{pulse,contributors,contributor}` to `GIT_ROUTES` and its table (`tests/test_git_arch_doc.py`). |
| [Live Delivery](../../architecture/arch-live-delivery.md) and [Server and Content](../../architecture/arch-server-and-content.md) | Consistent: provisional states remain explicitly typed (never zero-filled); every HTTP validator uses `http_caching.build_scoped_etag`; untrusted Markdown rules apply to rendered release notes (`inert_html.py`). |
| [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md) and [Open Modes](../../architecture/arch-open-modes.md) | Consistent: respects exact-root gate, `SourcePinGuard` (`409 pin_changed`), and read-only checkout rules across local folders, checkout revisions, and mirrors. |
| [Files and Folder Views Interface](../../architecture/arch-interface-files.md) | Consistent on panel stack alignment (`--file-tab-padding-x`), single scroll owner, and single Overview control row; **Phase 1 explicitly amends** its rule that `File Overview` starts expanded on every folder when Decision RP-1’s compact root mode lands. |
| [Views, Models, and Routes](../../architecture/arch-views-models-routes.md), [Browser Shell](../../architecture/arch-browser-shell.md), [Parity Registry](../../architecture/arch-parity-registry.md), and [Design System](../../../design-system.md) | Consistent: avoids existing `GET /api/activity` and `GET /api/recent`; wires into single navigation Refresh (`static/refresh-plan.js`), single `View on GitHub` (`counterpart.py`), reserved line-unit boxes, image-preserving repaints, and zero eager startup scripts. Phases 1–3 update the route/view tables, parity registry, keyboard shortcuts reference, and design system; Phases 4–5 register `/issues`, `/issue/<n>`, `issue-list`, `issue`, and the `Issues` main tab key (RP-7). |

## Key Decisions

Each decision states the options weighed and a recommendation for the maintainer’s
review.

### RP-1: Overview Layout and README Visibility

**Question:** On a repository root, both `Repository Pulse` and `File Overview` belong
in the summary band above `README`. If both render at full height (including
`File Overview`’s compact treemap), `README` is pushed roughly 600–700 px down, below
the fold on laptops.
How should the two coexist?

- **A. (Recommended) Keep both above `README`, with `File Overview` in a compact
  one-line summary mode at repository roots.** `Repository Pulse` renders expanded
  (~210–250 px), followed by `File Overview` starting collapsed with a compact inline
  summary strip (tracked/ignored file and byte totals + proportional colored type bar +
  `Treemap` link, ~50 px) that expands in place to the full breakdown and compact
  treemap on click. Subfolders without `Repository Pulse` keep `File Overview` expanded
  as today. Total height above `README` stays under ~300 px so all five repository
  pillars AND the opening of the `README` appear above the fold.
- **B. Keep both `Repository Pulse` and full `File Overview` expanded above `README`.**
  Simplest and uniform with subfolders, but pushes `README` off-screen on laptop
  viewports.
- **C. Place `Repository Pulse` above `README` and move `File Overview` below `README`
  (`supplemental`) at repository roots.** Maximizes `README` prominence, but hides
  `File Overview` below long READMEs.

### RP-2: Number, Names, and Keys of Additional Root Tabs

**Question:** How many detail tabs should the repository root add beside `Overview`
(`O`) and `Treemap` (`M`), and what should they be called?

- **A. (Recommended) Two peer folder tabs: `Activity` (`Y`) and `Contributors` (`C`).**
  `Overview` (`O`) · `Activity` (`Y`) · `Contributors` (`C`) · `Treemap` (`M`).
  `Activity` unites GitHub’s `Pulse`, `Commits` cadence, `Releases`, `Branches`, and
  `Activity` News Feed under one plain-English name (with the top band titled `Pulse`);
  `Contributors` owns contributor rankings, timelines, and in-app profiles.
  Existing `Commits` (`H`) and `Pulls` (`P`) main tabs remain the detail views for
  commits and pull requests.
  Both keys (`Y` and `C`) are free across all declared `folder` views and keep `R` free
  for the Object Data Model’s `Recent` main tab and `I` free for its `Files` folder
  view.
- **B. Name the first tab `Pulse` (`L`) instead of `Activity` (`Y`).** Mirrors GitHub’s
  “Pulse” vocabulary directly, but is less self-evident as the home of the full
  chronological News Feed.
- **C. Split into three new tabs: `Pulse`, `Activity`, and `Contributors`.** Expands the
  root tab bar to five tabs (`Overview`, `Pulse`, `Activity`, `Contributors`, `Treemap`)
  and separates the windowed summary metrics from the events that produced them.

### RP-3: Prominence of Stars, Forks, and Watchers

**Question:** Where should GitHub standing metrics (`Stars`, `Forks`, `Watchers`,
visibility, license, latest release) live?

- **A. (Recommended) Directly in the repository root View Header** (a dedicated compact
  standing line under the repository title, visible across `Overview`, `Activity`,
  `Contributors`, and `Treemap`), with extended About details (description, homepage,
  topics, community-file links) at the top of `Overview` / wide-band right rail.
  Matches github.com’s immediate top-of-page visibility and never disappears when
  switching tabs or collapsing `Repository Pulse`.
- **B. Only inside the `Repository Pulse` panel on `Overview`.** Keeps `.view-header`
  unchanged, but hides stars/forks whenever `Repository Pulse` is collapsed or the
  reader is on `Activity`, `Contributors`, or `Treemap`.

### RP-4: Activity Feed Route Name and Alignment With the Object Data Model

**Question:** Current `main` already serves live file-write snapshots at
`GET /api/activity` (`api_activity` in `server.py`, pinned by `cli-api-nav.tryscript.md`
and `devtools/browser_bench.py`) and the Files tab’s `Modified within` list at
`GET /api/recent`. Pull request #570’s earlier `Recent` plan proposed renaming
`/api/recent` to `/api/recent-files` so the mixed feed could take `/api/recent`. What
route should host the unified activity composer?

- **A. (Recommended) Mount the unified composer at `GET /api/updates` (and
  `GET /api/updates/item`).** Zero collision with existing `GET /api/activity`, zero
  premature breaking rename of `/api/recent` and its existing goldens, and one neutral
  route name serving `Overview`, `Activity` (`Y`), and the future `Recent` (`R`) main
  tab (matching `OD-3` in
  [Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)).
- **B. Rename `/api/recent` to `/api/recent-files` immediately in Phase 3 and mount the
  composer at `GET /api/recent`.** Ties the route name to the `Recent` sidebar tab
  before it ships and forces immediate Files-tab golden churn.

### RP-5: Contributor Identity Merging Strategy

**Question:** How should multi-email Git authors be resolved and merged?

- **A. (Recommended) Local Git normalized-email baseline enriched by batched GitHub
  GraphQL `Commit.author.user` resolution.** Gives verified GitHub identity merging
  (automatically unifying personal, work, and `noreply` addresses), full GitHub
  profiles, and zero cap on contributor count in 1 GraphQL point per batch, while
  degrading cleanly offline or on non-GitHub repositories.
- **B. Call GitHub’s REST `/repos/{owner}/{repo}/contributors` and `/users/{login}`.**
  Simpler, but drops or fragments non-default-branch authors, requires expanding
  `gh.py`’s `_API_PATH` allowlist to `users/`, spends N REST calls for N profiles, and
  misses PR-only contributors.

### RP-6: URL Addressing for Root Tabs and Selected Contributor Profiles

**Question:** How should deep links to `Activity`, `Contributors`, or a specific
contributor profile work before general `_mb_view` URL keys land?

- **A. (Recommended) Keep canonical `/view/` with programmatic `{ viewId }` switching in
  Phases 1–2, and adopt `_mb_view=activity` / `_mb_view=contributors` (plus fragment
  `#contributor=<id>`) once `_mb_` query keys are wired** (or wire `_mb_view` for folder
  views in Phase 2/3 alongside `urls.py` routing for `github.com/<o>/<r>/pulse`,
  `/activity`, and `/graphs/contributors`). Preserves the URL grammar invariant in
  [Views, Models, and Routes](../../architecture/arch-views-models-routes.md#browser-url-grammar)
  without inventing a one-off address space.
- **B. Add dedicated top-level routes `/activity` and `/contributors`.** Gives
  standalone URLs immediately, but breaks the symmetry with `Treemap` (`M`), which is a
  peer folder view tab under `/view/`, and introduces two new address spaces to maintain
  in `view_routes.py`, `navigation.js`, and `counterpart.py`.

### RP-7: Keyboard Shortcut for the `Issues` Main Navigation Tab

**Question:** Main navigation tab letters belong to `RESERVED_SHELL_KEYS` in
`src/metabrowser/keymap.py` and are reserved globally across every kind
([Main Tabs](../../../design-system.md#main-tabs)). Today `F` (`Files`), `P` (`Pulls`),
and `H` (`Commits`) are reserved, `R` is planned for `Recent`, and **`I`** is currently
declared as the `Info` view key in `sqlite/manifest.toml` and `fsqlite/manifest.toml`
(and was tentatively suggested for the Object Data Model’s planned folder `Files` tab).
Which letter should open the `Issues` main tab in Phase 4?

- **A. (Recommended) Reserve `I` globally for the `Issues` main tab.** Matches the
  first-letter rule of `Files` (`F`) and `Pulls` (`P`) and GitHub’s own `g i` mnemonic
  for a primary sidebar tab.
  In the same commit, reassign `sqlite` and `fsqlite` `Info` to `D` (Details/Info,
  globally free) or `N`, and give the Object Data Model’s planned folder `Files` tab the
  free folder key `L` (List).
- **B. Leave `I` on `sqlite` and `fsqlite` `Info` and assign `Issues` a globally free
  letter (`N`).** Follows the zero-rename precedent of `Commits` taking `H` to leave `C`
  on `Conversation` and `Charts`, at the cost of a less obvious letter for `Issues`.

## Implementation Plan

Work begins with **Phase 0 (Prerequisite Foundation)** to put flock-free local SQLite
WAL and hybrid blob storage in place first, followed by **five independently shippable
feature phases**: **Phases 1–3** deliver core Repository Pulse, Contributors, and
Activity Feed incrementally, and **Phases 4–5** layer on full read-only GitHub Issue
tracking (superseding deferred bead `mb-9rrc`) by reusing Pull Request viewing, unified
WAL caching, and Conversation infrastructure.
Each phase is bounded to one reviewable stack (at most eight pull requests) and ends
with full CLI parity, goldens, documentation updates, and measured performance gates.

### Phase 0 (Prerequisite Foundation — Completed): Flock-Free Local SQLite WAL and Hybrid Blob Cache

Tracked in full in
[Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
(epic `mb-vzw0`, closed) and now merged on `main` (`CATALOG_SCHEMA = 6`), so Phases 1–5
build directly on the live flock-free SQLite WAL and hybrid blob foundation:

- [x] **Local SQLite WAL engine, FD-free privacy check, and `CATALOG_SCHEMA = 4` (pull
  request [#1126](https://github.com/jlevy/metabrowser/pull/1126), `mb-8bfc`):** shipped
  `PrivateDirectory.verify_entry` (`home.py`), `cache/local_sqlite.py`
  (`LocalSqlitePool`, hardened WAL PRAGMA profile, version-gated `wal_autocheckpoint`,
  `BEGIN IMMEDIATE` + jittered retry, four-case RO and zero-side-effect `GET` reader
  matrix), upgraded `pull_catalog.py` to WAL `CATALOG_SCHEMA = 4` (retiring
  `sqlite_access.PROCESS_HANDLES`, catalog `source_alias_lock`, and
  `_confirm_missing_checkpoint`, while keeping zero-bump cross-release `newer_cache`
  safety via `_admit`), and migrated `softschema/indexer.py`.
- [x] **`ProviderBlobStore` and consolidation of all 11 tiny sidecar families (pull
  request [#1127](https://github.com/jlevy/metabrowser/pull/1127), `mb-k3sd`):** shipped
  `cache/provider_blobs.py` (Model 3 write-ahead sharded blobs + `BEGIN IMMEDIATE` CAS
  in `blob_meta`), folded all 11 `< 4 KiB` operational sidecar families into `pull_ops`
  and `repo_ops` (`CATALOG_SCHEMA = 5`, decoupled from `checkpoint.revision`), migrated
  Tier 2 GitHub blobs (`<n>.json`, etc.)
  and `repository_snapshot.publish_revision`, and removed all remaining GitHub
  `source_alias_lock` writes (keeping core Git-cache `flock` strictly on
  `repos/<store key>/`).
- [x] **Indexed columns, FTS5 search, warm RAM overlay, and post-backfill `VACUUM` (pull
  request [#1129](https://github.com/jlevy/metabrowser/pull/1129), `mb-jkfb`):**
  populated indexed scalar columns and `pulls_fts` (`CATALOG_SCHEMA = 6`), rewrote
  `catalog_heads` and `catalog_search` off `json_extract`/UDF scans, added the
  `(epoch, revision)` warm RAM overlay, and added one-shot post-backfill `VACUUM` above
  5,000 rows (with optional orthogonal Phase 4 tracked as `mb-9jfz`).

### Phase 1: Repository Header, Git Pulse, and Overview Summary

Delivers immediate repository standing (stars, forks, watchers, license, latest release,
CI status) and the concise `Repository Pulse` summary above the `README`.

- [ ] **Measurement gate:** benchmark single-pass `git log` header walks and net
  `git diff --shortstat` across small, medium (`jlevy/metabrowser`), and large (50k+
  commit) fixtures; commit the protocol and record bounds beside constants.
- [ ] **Core Git pulse backend:** implement `src/metabrowser/git/pulse.py`
  (`PulseIndexService` single-flight background indexer with fast-forward
  `old_tip..new_tip` incremental updates and force-push fallback, `ref_state`
  memoization via `git/route_memo.py` and `http_caching.build_scoped_etag`, in-memory
  storage on local folders with optional `repos/<store key>/pulse-cache/` on bare
  stores, shallow detection, default vs all-branch tallies, cadence buckets, top-N
  contributor preview) and mount `GET /api/git/pulse` in `git/routes.py` with `sync=1`
  support and `--api` goldens.
- [ ] **GitHub repository metadata snapshot:** implement `repo_metadata.py` persisting
  to the `repo_metadata` table in unified WAL `sources/<slug>/pulls/catalog.sqlite3`
  (plus `ProviderBlobStore` for oversized release notes) via `cache/local_sqlite.py`
  (with content-derived `revision`, idempotent `BEGIN IMMEDIATE` refresh, and
  last-known-good failure preservation) and `gh_budget.py` using the 1-point
  `RepoPulseMeta` GraphQL query; mount `GET /api/plugin/github/repo-metadata` and
  `POST /api/plugin/github/repo-metadata-refresh`; wire `cache/paths.py`, `cache-clear`
  (`clear_pulls`), `tests/test_github_route_table.py`, and
  `tests/test_github_drawn_from_disk.py`.
- [ ] **Root View Header, `pulse-store.js`, and single Refresh wiring:** add the
  repository standing line (badges, stars, forks, watchers, license, latest release, CI
  state) with reserved line-unit height in `static/view-header.js`, add the shared
  client projection store (converging onto `mb.objects.projection` and seeding canonical
  objects), wire into `static/refresh-plan.js`, and update `counterpart.py`.
- [ ] **`Repository Pulse` Overview panel and compact root `File Overview`:** register
  `repo.pulse` in `mb.folderOverview` (About strip and wide-band right rail, commit
  count, time frame, and CSS cadence sparkline, counts linking to `Commits`/`Pulls`,
  initial Top 5 Contributors and Recent Commits/PRs previews, zero Overview control row)
  and implement Decision RP-1’s compact root-level `File Overview` summary bar.
- [ ] **Parity, tests, and docs:** browserless DOM session for `repo.pulse` and root
  header `describe` functions, headless Chrome
  layout/height/no-shift/wide-rail/avatar-preservation tests in both themes, and updates
  to `arch-views-models-routes.md`, `arch-parity-registry.md`, `arch-git.md`,
  `arch-plugin-github.md`, `arch-interface-files.md` (amending root `File Overview`
  default expansion for RP-1), and `changelog.d/`.

### Phase 2: Contributors Tab and In-App Contributor Profiles

Delivers full contributor analytics, verified GitHub identity merging, and in-app
contributor profiles without leaving the repository.

- [ ] **Core Git contributors backend:** add `GET /api/git/contributors` (windowed,
  sortable, searchable, bot/co-author aware, shared-axis sparklines, unified collection
  envelope) and `GET /api/git/contributor` (recent commits and bounded top touched
  directories) in `src/metabrowser/git/pulse.py` and `git/routes.py`, with `--api`
  goldens.
- [ ] **GitHub contributor enrichment and profiles:** implement
  `builtin_plugins/github/contributors.py` (`GET /api/plugin/github/contributors` and
  `POST /api/plugin/github/contributors-refresh`, persisted in the append-only
  `commit_attributions(oid PK, login, email_hash)` and
  `contributor_profiles(login PK, …)` tables of unified WAL
  `sources/<slug>/pulls/catalog.sqlite3`) with batched 1-point GraphQL commit→user and
  profile queries, direct SQL join against `pulls` for PR stats, on-demand
  single-profile fetch, `avatars.py` support for `40` and `80` sizes,
  `test_github_drawn_from_disk.py` coverage, and `cache-clear` cleanup.
- [ ] **`Contributors` (`C`) folder tab:** declare `[[view]]` `contributors`
  (`key = "c"`, `before = "treemap"`, root-repo `offer`), lazy-loaded
  `contributors-view.js` and pure `contributors-model.js`: aggregate timeline, ranked
  contributor directory with aligned CSS sparklines, and the Contributor Profile detail
  panel (bio, company, location, website, merged identities, PR/commit metrics, top
  areas, clickable recent commits and PRs).
- [ ] **Overview drill-down integration:** upgrade `Overview`’s Top Contributors digest
  to consume the merged contributor projection so clicking any contributor opens
  `Contributors` (`C`) at that person’s profile.
- [ ] **Parity, tests, and docs:** keymap tests (`C` on `folder`), browserless DOM
  sessions, headless Chrome tests (alignment of sparkline axis, profile panel, offline
  local-Git degradation), and registry/doc updates.

### Phase 3: Activity Tab (Pulse and Full News Feed) and Object-Model Convergence

Delivers the complete repository Pulse dashboard, Releases and Active Branches strips,
full filterable News Feed, and shared server-side activity composition on
`GET /api/updates`.

- [ ] **GitHub activity snapshot:** implement `builtin_plugins/github/activity.py`
  (`GET /api/plugin/github/activity` and `POST /api/plugin/github/activity-refresh`,
  persisted in the `repo_activity` table of unified WAL
  `sources/<slug>/pulls/catalog.sqlite3`) reading conditional-ETag
  `repos/{o}/{r}/activity` and bounded `repos/{o}/{r}/events`, combined with
  `catalog.sqlite3` PR lifecycle events (`pulls`) and `repo_metadata` releases, with
  `test_github_drawn_from_disk.py` coverage.
- [ ] **Unified Activity composer and `GET /api/updates`:** implement
  `src/metabrowser/updates/` (`clump.py` pure UTC-span clumping, squash-merge pairing,
  core `commits` and `refs` sources, plugin source seam, `sources` coverage reporting,
  kind and contributor filtering, cursor paging, `GET /api/updates` and
  `GET /api/updates/item`) with property tests and `--api` goldens across plain-Git and
  GitHub fixtures.
- [ ] **`Activity` (`Y`) folder tab:** declare `[[view]]` `activity` (`key = "y"`,
  `before = "treemap"`, root-repo `offer`), lazy-loaded `activity-view.js` and pure
  `activity-model.js`: window/scope toolbar (integrated with `static/refresh-plan.js`),
  Pulse KPI strip, PR/issue velocity bars, full commit-cadence and weekday charts,
  collapsible Releases (with inert KPress release notes) and Active Branches strips, and
  the filterable, day-grouped News Feed with inline expandable clumped updates.
- [ ] **Overview feed upgrade and GitHub URL counterparts:** upgrade `Overview`’s Recent
  Activity digest to read the top items from `GET /api/updates`; wire `Contributors` →
  `Activity` contributor filtering; update `counterpart.py` and optionally
  `github/urls.py` so `github.com/<o>/<r>/pulse`, `/activity`, and
  `/graphs/contributors` open directly on the matching tab.
- [ ] **Parity, tests, and Object-Model handoff:** browserless DOM sessions, headless
  Chrome verification, updates to `arch-views-models-routes.md`,
  `arch-parity-registry.md`, `arch-plugin-github.md`, and
  `docs/reference-keyboard-shortcuts.md`, and convergence onto `mb.objects.projection`
  and `mb.objects.mountList` once Phase 1 of
  [Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)
  lands.

### Phase 4: Issues Catalog, `Issues` Main Tab, and `/issues` List Page (`mb-9rrc`)

Delivers fast, offline-cached GitHub Issue listing, filtering, search, and navigation
beside `Pulls` by reusing the unified WAL catalog, hybrid blob cache, and list-host
architecture.

- [ ] **Issues tables inside unified WAL `catalog.sqlite3` and incremental refresh:**
  implement `builtin_plugins/github/issue_catalog.py` and `issue_list_refresh.py` adding
  `issue_checkpoint`, `issues`, `issues_fts`, and `issue_refresh_stamps` inside
  `sources/<slug>/pulls/catalog.sqlite3` via `cache/local_sqlite.py` (WAL
  `BEGIN IMMEDIATE`, zero separate `issues.sqlite3`, zero `PROCESS_HANDLES`, zero
  `source_alias_lock`, zero `issue-list-*.refresh.json` sidecars, post-backfill `VACUUM`
  above threshold, `gh_budget.py`, shared `rate_hold`, and `clear_pulls` cleanup); mount
  `GET /api/plugin/github/issues` (canonical `issue` summaries in
  `{rows, next_after, complete, truncated, generation}`) and
  `POST /api/plugin/github/issues-refresh` (`202` single-flight); register in
  `tests/test_github_route_table.py` and `tests/test_github_drawn_from_disk.py`.
- [ ] **`Issues` main navigation tab and `/issues` list view:** add `Issues` beside
  `Pulls` in `static/main-tabs.js` (settling `RP-7` in `keymap.py` and
  `tests/test_keymap.py`), add `static/issues-nav.js` and `static/issue-route.js`
  (mirroring `pulls-nav.js` and `pull-route.js`, zero eager cost on plain folders), add
  `issues` to `static/refresh-plan.js`, add `/issues` (`issue-list` kind) in
  `view_routes.py`, `urls.py`, and `counterpart.py`, and mount sidebar `nav-row` and
  main-pane `/issues` `wide-row` lists on `mb.objects.mountList`.
- [ ] **Quick Search and `GET /api/updates` `issues` source:** add an offline cached
  Issues provider to Quick Search (`T` / `/`, unified `#` lookup with PRs backed by
  `issues` and `issues_fts`) and register the `catalog.sqlite3`-backed `issues` source
  in `src/metabrowser/updates/` so `Activity` (`Y`)’s News Feed and Pulse Issue Velocity
  bars gain exact unlimited-window issue metrics.
- [ ] **Parity, tests, and docs:** `--api` and `--show` goldens for `/issues` and
  `github/issues`, WAL catalog checkpoint/idempotency/RO-reader tests, browserless DOM
  session for `issues-nav` and `issue` `describe`, and updates to
  `arch-views-models-routes.md`, `arch-plugin-github.md`, `arch-parity-registry.md`,
  `reference-keyboard-shortcuts.md`, and `changelog.d/`.

### Phase 5: Shared Conversation View, `/issue/<n>` Page, and Full Cross-Linking (`mb-9rrc`)

Delivers complete in-app issue reading by extracting Pull Request Conversation into a
shared renderer, with zero duplicated Markdown or comment code.

- [ ] **Shared Conversation extraction:** extract
  `builtin_plugins/github/conversation-view.js` from `pull-page.js` (header/metadata
  strip, inert KPress Markdown bodies, comment and timeline stream, reactions, author
  badges, `repository-links.js` enhancement, and avatar-preserving in-place repaints),
  verify zero regression on existing pull-request Conversation tests and Chrome timing
  pairs.
- [ ] **Per-issue `ProviderBlobStore` cache and routes:** implement `issue_record.py`
  (reusing `PullActor`, `PullLabel`, `IssueComment`, `PullRefreshStamp`, and
  `record_revision`, storing `issue-<n>.json` through Model 3 `ProviderBlobStore` with
  refresh stamps in `catalog.sqlite3`’s `issue_refresh_stamps` table—zero per-issue
  `.refresh.json` sidecar files or `source_alias_lock`—with closed-issue catalog
  freshness vouching, conditional `If-None-Match`, and last-known-good preservation on
  failure), `issue_route.py`, and `issue_markdown.py` (reusing
  `pull_text_render.render_text` in the shared Markdown worker); mount `GET issue`,
  `POST issue-refresh`, and `GET issue-markdown` with full
  `test_github_drawn_from_disk.py` coverage.
- [ ] **`/issue/<n>` page (`issue` kind) and bi-directional links:** add `/issue/<n>` in
  `view_routes.py`, `urls.py` (`github.com/<o>/<r>/issues/<n>` and `--present`),
  `counterpart.py`, and `issue-page.js` (mounting `conversation-view.js` plus Assignees,
  Labels, Milestone, Linked Pull Requests, and Participants); upgrade
  `repository-links.js` so `#N` resolves to `/pull/<n>` or `/issue/<n>` from local
  catalogs; upgrade `Overview`’s Open Issues link, `Activity` issue rows, and
  `Contributors` Profile panel (Recent Issues and issue counts) to navigate in-app.
- [ ] **Parity, tests, and docs:** `--api` and `--show` goldens for `/issue/<n>`,
  `github/issue`, and `github/issue-markdown`, browserless `conversation-view` session,
  headless Chrome tests (both themes, Mermaid in issue comments, PR↔Issue link handoff,
  image preservation on async refresh), and updates to `arch-views-models-routes.md`,
  `arch-plugin-github.md`, `arch-plugin-github-interface.md`, `arch-parity-registry.md`,
  `docs/reference-plugin-github.md`, and `changelog.d/`.

## Testing Strategy

- **Unit and property tests (Python):**
  - Pure clumping invariants (`local`, `append-only`, `capped`, deterministic total
    order `(updated_at, type, id)` descending, page cuts at every row matching unpaged
    answers, squash-merge pairing).
  - Contributor identity merging (multi-email GitHub login merge, unlinked fallback, bot
    classification, `Co-authored-by:` parsing, shallow-boundary honesty, no email leak
    in public URLs/logs).
  - Immutability and incremental derivation (fast-forward `old_tip..new_tip` pulse
    update equals a cold full walk; non-ancestor force-push falls back cleanly;
    already-resolved `commit_oid -> gh_login` entries are reused without re-querying
    GitHub; content-keyed `pull_text_render.py` reuses inert Markdown renders across
    unchanged PR and issue comments; closed issues with unchanged catalog `updated_at`
    avoid redundant refetches).
  - Standard cache, WAL concurrency, and idempotent refresh discipline (unified WAL
    `sources/<slug>/pulls/catalog.sqlite3` via `cache/local_sqlite.py` with
    `BEGIN IMMEDIATE`, `busy_timeout = 5000`, jittered `SQLITE_BUSY` retry, FD-free
    `fstatat`/`acl_get_link_np` privacy checks, four-case zero-side-effect `GET` reader
    matrix on quiescent and `chmod 500` read-only cache roots, Model 3
    `ProviderBlobStore` atomic publish + CAS revision check, `issues` and `issues_fts`
    tables inside `catalog.sqlite3`, `reader` isolation, `rate_hold` inheritance, `304`
    zero-cost probes, identical content-derived `revision`/`generation` on unchanged
    re-refresh, last-known-good snapshot preservation on failure via operational stamp
    tables / `Unwritten`, `cache-clear` deletion, local-folder cache isolation via
    `test_local_browsing_in_process_never_calls_the_application_cache`, `http_caching`
    validator rule via `test_no_module_builds_its_own_validator`, and strict `GET`
    offline guarantee via `tests/test_github_drawn_from_disk.py`).
- **CLI parity and golden transcripts:**
  - `metab --api` and `metab --show` goldens with pinned fixture clocks over synthetic
    local-Git and drawn-from-disk GitHub fixture repositories
    (`tests/github_pull_fixture.py` synthetic accounts—never real private data) for
    `/api/git/pulse`, `/api/git/contributors`, `/api/git/contributor`, `/api/updates`,
    `/api/updates/item`, the three GitHub pulse snapshot routes, and (Phases 4–5)
    `/issues`, `/issue/<n>`, and the five GitHub Issues routes.
  - `devtools/check_parity.py`, `tests/test_views_models_routes.py`,
    `tests/test_git_arch_doc.py`, and `tests/test_github_route_table.py` green with zero
    gaps; `tests/test_keymap.py` verifying `Y` and `C` on `folder` and the settled
    `Issues` main-tab key (RP-7).
- **Browserless interaction sessions (Node):**
  - Pure `describe` and state-machine sessions in `tests/dom/` for `repo-pulse-panel`,
    `pulse-store` (ref-counting, pin-change scoping, idempotent unchanged-revision
    no-op, in-place facet patching), `refresh-plan` ordering, `contributors-model` /
    selection / filtering, `activity-model` / windowing / kind-filter / clumped-update
    disclosure, and (Phases 4–5) `issues-nav`, `issue` `describe`, and shared
    `conversation-view`.
- **Headless Chrome paint and layout verification:**
  - Verify `README` above-the-fold visibility on a standard viewport, zero layout shift
    between initial paint and GitHub snapshot arrival, preserved avatar `<img>` nodes
    across async re-renders (`A Repaint Keeps Its Images`), wide-band 15 rem right-rail
    alignment beside `Repository Pulse` and `README` TOC, shared X-axis alignment across
    contributor sparklines, light/dark OKLCH contrast, reduced-motion behavior, clean
    offline/local-Git degradation, and (Phases 4–5) PR and Issue visual parity on shared
    `conversation-view.js`.
- **Performance gates:**
  - Verify `devtools/check_startup_scripts.py` adds **zero** eager bytes (`Activity` and
    `Contributors` are lazy ES modules; sparklines and cadence histograms use zero
    Chart.js; `Issues` nav/route code loads only on GitHub repositories).
  - Back-to-back timing pairs verifying folder Overview and Pull Request Conversation
    first paint do not regress.

## Rollout Plan

Each phase ships as one focused PR stack through standard CI (`make verify` and Chrome
shards), with user-visible changelog fragments in `changelog.d/`. Because every new
feature is additive (root-only Overview panel and offered root tabs) and degrades
cleanly to local Git when `gh` is absent or signed out, no feature flag or compatibility
layer is required. Because every route, object, collection, and projection follows the
redesigned
[Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)
contract from day one, both plans converge seamlessly in either shipping order.

## Open Questions

- **Measured commit cap for very large repositories:** What `PULSE_MAX_COMMITS` ceiling
  keeps background indexing fast on 100k–1M commit repositories (such as `cpython` or
  `linux`) while keeping `jlevy/metabrowser` and typical repositories 100% exact?
  Settled by Phase 1’s measurement gate.
- **Store-side persistence threshold for bare-mirror Git pulse indexes:** On bare
  mirrors, at what commit count does persisting `repos/<store key>/pulse-cache/` pay off
  over in-memory `git/route_memo.py` warmup (local folders always stay in memory to
  preserve `test_local_browsing_in_process_never_calls_the_application_cache`)? Measure
  cold reopen latency on a 50k-commit mirror in Phase 1’s measurement gate.
- **Default handling of sync/bot branches in `All branches` mode:** Should known
  tool-owned orphan/sync branches (such as `tbd-sync`) remain included in `All branches`
  as raw Git reports them, or be visually flagged in the branch breakdown?
  Defaulting `Overview` and `Contributors` to `Default branch` already prevents them
  from distorting headline commit counts.
- **Issue catalog backfill ceiling on huge repositories:** Very large repositories can
  carry 50,000+ closed issues.
  Should Phase 4’s `issues` table inside unified WAL `catalog.sqlite3` default to
  syncing all open issues plus a bounded newest-first window of closed issues (matching
  `pulls`’s checkpointed backfill and Phase 0’s post-backfill `VACUUM` threshold) and
  load older closed issues on demand by number (`/issue/<n>`), or backfill all closed
  issues in background?
  Set by Phase 4’s measurement gate alongside `gh_budget.py`.
- **Co-authored commits by AI agents and pair programmers:** Should `Overview`’s Top 5
  Contributors default to primary commit authors only, or show a compact co-author cue
  when a repository heavily uses `Co-authored-by:` trailers?

## References

- [Local SQLite WAL and Hybrid Blob Provider Cache](plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
  and [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)
  (`docs/research/research-2026-12-15-flock-free-local-sqlite-and-hybrid-blobs.md`)
- [Object Data Model and Views](plan-2026-11-14-object-data-model-and-views.md) and pull
  request [#570](https://github.com/jlevy/metabrowser/pull/570) (`mb-aumr`,
  `claude/object-model-plan-revision`, including
  `plan-2026-11-18-recent-tab-updates-and-events.md`,
  `plan-2026-11-18-plugin-authoring-objects-views.md`, and
  `plan-2026-11-18-object-model-implementation-map.md`)
- [Pull Request Merge Readiness](plan-2026-11-26-pull-request-merge-readiness.md) and
  [Pull Request Update Cadence](../done/plan-2026-11-22-pull-request-update-cadence.md)
- [Operational Views of Claude Code and Codex](plan-2026-11-19-agent-operations-views.md)
- [Git Status and Working-Tree Diffs](plan-2026-08-26-git-status-and-working-tree-diffs.md)
- [Files and Folder Views Interface](../../architecture/arch-interface-files.md),
  [Git History Interface](../../architecture/arch-interface-git-history.md),
  [Git](../../architecture/arch-git.md),
  [Repository Cache](../../architecture/arch-repository-cache.md),
  [Live Delivery](../../architecture/arch-live-delivery.md),
  [Server and Content](../../architecture/arch-server-and-content.md),
  [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md),
  [Open Modes](../../architecture/arch-open-modes.md),
  [Mirror Acquisition and Refresh](../../architecture/arch-mirror-acquisition-and-refresh.md),
  [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md),
  [GitHub Plugin Interface](../../architecture/arch-plugin-github-interface.md),
  [Views, Models, and Routes](../../architecture/arch-views-models-routes.md), and
  [Parity Registry](../../architecture/arch-parity-registry.md)
- [Metabrowser Concepts](../../../metabrowser-concepts.md),
  [Metabrowser System Design](../../../metabrowser-system-design.md),
  [Metabrowser Technical Architecture](../../../metabrowser-architecture.md), and
  [Design System](../../../design-system.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
