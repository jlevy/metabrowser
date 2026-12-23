# Feature: Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews

**Date:** 2026-12-14 (revised 2026-12-23)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** In progress (epic `mb-6xlj`). Object Model Phase 1 (`mb-ihv9`), Repository
Pulse Phase 1 (`mb-8e71`, pull requests
[#1134](https://github.com/jlevy/metabrowser/pull/1134)–[#1136](https://github.com/jlevy/metabrowser/pull/1136),
[#1138](https://github.com/jlevy/metabrowser/pull/1138)), and Repository Pulse Phase 2
(`mb-is25`, pull requests
[#1139](https://github.com/jlevy/metabrowser/pull/1139)–[#1141](https://github.com/jlevy/metabrowser/pull/1141))
are merged on `main` (`59c153841`, `CATALOG_SCHEMA = 8`). Repository Pulse Phase 3
(`mb-e54t`, advancing to `CATALOG_SCHEMA = 9`) is in progress, followed by Phase 3.5
(`mb-8rd0`: design-system polish, Overview and tab widget consolidation, ref and release
redesign, systematic identity normalization, and measured stacked commit timelines) and
Phases 4–5 (`mb-07ky`, `mb-vwkd`: read-only GitHub Issues).
All platform decisions (`OD-1`–`OD-8`) are settled in
[Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)
(epic `mb-g5d8`, pull request [#1125](https://github.com/jlevy/metabrowser/pull/1125)),
and all Pulse feature decisions (`RP-1`–`RP-5`) are settled under
[Settled Decisions (2026-12-19)](#settled-decisions-2026-12-19).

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
  `Contributors`, Contributor Profiles, and `Issues`—builds natively on the settled
  `Object` / `Collection` / `Projection` data model in
  [Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)
  (`mb.objects`, `mb.objects.projection`, `mb.objects.mountList`) and the shipped
  flock-free WAL + hybrid blob storage layer
  ([Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)):
  extending `sources/<slug>/pulls/catalog.sqlite3` from Phase 0’s `CATALOG_SCHEMA = 6`
  through `CATALOG_SCHEMA = 8` on `main` (Phases 1–2) to `CATALOG_SCHEMA = 9+` via
  `cache/local_sqlite.py` paired with Model 3 `ProviderBlobStore`
  (`cache/provider_blobs.py`) for `>= 4–16 KiB` detail payloads.
  Every `GET` draws from cache first with zero side effects on quiescent or read-only
  caches, and every background `POST` refresh performs an idempotent atomic update that
  re-renders mounted surfaces in place without layout shift or blanking images.

## Goals

- Surface every high-value fact a reader expects from a GitHub repository’s main page
  and core tabs—including stars, forks, watchers, license, topics, latest release, total
  commits, history span, commit tempo, contributors with profiles, and recent activity
  across commits, pull requests, branches, tags, and releases—presented at least as
  clearly as on github.com.
- Treat `Overview` (`O`) as a concise, collapsible projection of the peer detail tabs:
  every section above the `README` (`Repository Pulse` and `File Overview`) is a briefer
  selection of items from `Activity`, `Contributors`, `Commits`, `Pulls`, `Issues`, and
  `Treemap` using the exact same shared visual components, design tokens, and tallies so
  key facts sit cleanly above the fold and the `README` begins immediately below.
- Present both `Repository Pulse` and `File Overview` cleanly above `README` (both
  expanded by default and collapsible by the reader, uniform with subfolders under
  [RP-1](#rp-1-overview-layout-and-readme-visibility)) without burying codebase
  composition below long READMEs.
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
- **Unbounded full-history line-churn charts (GitHub Code Frequency).** Running
  per-commit tree diffs across thousands of lifetime commits exceeds request-path
  budgets; unbounded lifetime line-churn stays out of scope.
  Bounded, measurement-gated per-commit stacked add/delete/merge bars with PR and
  PR-stack grouping (`mb-62nb`) are in scope in Phase 3.5 once benchmarked across small,
  medium, and large repositories.
- **Replacing the `Files`, `Pulls`, or `Commits` main navigation tabs.** Phase 4 adds
  `Issues` (`I`, per
  [OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view))
  beside `Pulls` on GitHub repositories without disturbing `Files`, `Pulls`, or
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
| **Pull requests** (`.../pulls`) | What PRs are open, ready to merge, stacked, or recently merged? | `Pulls` (`P`) main tab, `/pulls`, `/pull/<n>`, `/stack/<n>`, merge readiness (`pull_status`), guided reviews, flock-free WAL SQLite catalog (live on `main` at `CATALOG_SCHEMA = 8` with `pulls_fts`, indexed columns, `pull_ops`/`repo_ops`, `repo_metadata`, `commit_attributions`, `contributor_profiles`, warm RAM overlay, and `ProviderBlobStore`) | Open/ready/merged summary counts on `Overview` and PR velocity and PR events in `Activity`, all drilling directly into **existing `Pulls` (`P`) / `/pull/<n>` / `/stack/<n>`**; read from cached `catalog.sqlite3` at zero extra API cost |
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
2. **An indexed local WAL catalog with hybrid blob storage.** `catalog.sqlite3` (live on
   `main` at `CATALOG_SCHEMA = 8` via `cache/local_sqlite.py` and `pull_catalog.py`)
   indexes pull requests by `(updated_at DESC, number DESC)`,
   `(state, updated_at DESC, number DESC)`, `head_repository`, `author`, and
   `pulls_fts`, holds operational readiness in `pull_status` and consolidated sidecars
   in `pull_ops`/`repo_ops`, stores Phase 1–2 Pulse tables (`repo_metadata`,
   `commit_attributions`, `contributor_profiles`), serves hot queries through a warm RAM
   overlay, and pairs with lock-free Model 3 `ProviderBlobStore`
   (`cache/provider_blobs.py`) for `>= 4–16 KiB` detail blobs.
   PR pulse counts, recent PR events, per-contributor PR counts, Phase 3+ Pulse tables,
   and Phase 4–5 Issues all share one fast per-source WAL database
   (`CATALOG_SCHEMA = 9+`) with zero extra GitHub API calls.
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

Codebase inspection against `main` (`59c153841`; initially measured against `9be96cd39`)
establishes six hard constraints that shape the design:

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
  `Recent` main tab; `i` is reserved globally for `Issues` in Phase 4 while `sqlite` and
  `fsqlite` `Info` move to `D` and the planned folder `Files` view takes `L` per
  [OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)).
  **`C`** (`Contributors`) and **`Y`** (`Activity`) are free with zero collisions.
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

## Design

All shared data primitives (`Object`, `Collection`, `Projection`), canonical type
contracts (`repository`, `contributor`, `ref`, `release`, `issue`, `update`, `event`),
unified `GET /api/updates` clumping rules, `mb.objects` / `mb.objects.projection` /
`mb.objects.mountList` browser primitives, four-tier immutability taxonomy, and
cross-cutting platform decisions (`OD-1`–`OD-8`) are owned canonically by
[Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md).
This specification focuses on the Repository Pulse, Contributors, Activity, and phased
GitHub Issues user experience, routes, storage tables, and delivery phases built on top
of those settled platform primitives and the shipped SQLite WAL + `ProviderBlobStore`
cache
([Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)).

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

To answer all five cleanly without multiplying tabs, the design uses three clean levels:

```text
/view/ (repository root)
├── View Header (always visible across root tabs)
│   └── owner/repo · [Public | Archived | Fork] · ★ Stars · ⑂ Forks · Watchers
│       · License · Latest release · Default-branch CI · Size/Files · [View on GitHub]
│
├── Tab Bar (root only: 4 peer views; subfolders keep Overview + Treemap)
│   ├── Overview (O)  [default — concise collapsible projections of peer tabs]
│   │   ├── Repository Pulse (collapsible, reusing Activity and Contributors widgets)
│   │   │   ├── About rail (description, homepage, topics, community links in 15 rem rail)
│   │   │   ├── Shared KPI tally strip (commits, contributors, PRs, issues, branches, tags, releases)
│   │   │   ├── Shared labeled commit timeline (explicit timeframe, bucket unit, and X-axis ticks)
│   │   │   └── 2-column digest: Top 5 Contributors (→ C)  |  5 Recent Changes (→ Y)
│   │   ├── File Overview (collapsible projection of Files/Treemap; → M)
│   │   └── README (KPress rendered document immediately below, with TOC and Print)
│   │
│   ├── Activity (Y)  [offered at Git/GitHub repo root, before Treemap]
│   │   ├── Window and Scope toolbar (24h | 7d | 30d | 90d | 1y | All · Default | All branches)
│   │   ├── Pulse Summary Band (KPI strip, PR/Issue velocity bars, labeled cadence/stacked commit and weekday charts)
│   │   ├── Releases (standalone collapsible section with tally and full cached release list)
│   │   ├── Branches and Tags (collapsible 2-column ref-chooser layout: Branches | Tags with inline ref menus)
│   │   └── Full News Feed (filter by kind and contributor, day headings, clumped updates and standalone events)
│   │
│   ├── Contributors (C)  [offered at Git/GitHub repo root, before Treemap]
│   │   ├── Controls toolbar (All | 1y | 90d | 30d · Default | All branches · Sort · Search · Bots/Co-authors)
│   │   ├── Aggregate Commit Timeline (shared X-axis across the repo’s life or selected window)
│   │   └── Ranked Contributor Directory (shared-axis sparklines) + In-App Contributor Profile Panel
│   │
│   └── Treemap (M)  [existing]
│
└── Main Nav Tabs (always beside the pane)
    ├── Files (F)   — directory tree + ref switcher (W)
    ├── Pulls (P)   — PR list, stacks, merge readiness, guided reviews
    ├── Issues (I)  — GitHub issues catalog, list, and shared Conversation view (Phases 4–5; OD-8)
    └── Commits (H) — full commit DAG graph + commit diff pages
```

Why this organization works from first principles:

- **Overview is a concise, collapsible selection of peer tabs.** Just as `File Overview`
  condenses `Files` and `Treemap` using the same treemap and file-type primitives,
  `Repository Pulse` condenses `Activity`, `Contributors`, `Commits`, and `Pulls` using
  the exact same shared KPI tally strip, labeled timeline chart, and contributor/feed
  row components (`mb-76qa`). Nothing on `Overview` invents a separate visual grammar or
  strips away timeframe clarity, and every summary panel above the `README` collapses
  uniformly via borderless `.section-heading` controls.
- **Container-responsive horizontal spread across every tab on wide panes, clean
  stacking on narrow panes.** Mirroring `File Overview`’s wide-pane horizontal placement
  of the file-type legend beside its bars and treemap, **every** tab (`Overview`,
  `Activity`, `Contributors`, `Pulls`, `Issues`, and future views) uses `@container`
  breakpoints judiciously so complementary panels, legends, charts, lists, and detail
  panes spread horizontally when the pane is wide and stack cleanly when narrow:
  - On `Overview`, secondary About metadata docks in the aligned 15 rem right rail
    beside `Repository Pulse` (aligning vertically with `File Overview`’s legend rail
    and KPress’s `README` TOC), and Top Contributors sits beside Recent Activity in two
    columns.
  - On `Activity`, the KPI strip spreads across one row, the commit-cadence timeline and
    weekday chart sit side by side on wide panes, and `Branches` sits beside `Tags` in
    two columns (`width >= 52rem`), each stacking cleanly on narrow panes.
  - On `Contributors`, the ranked directory and Contributor Profile panel sit side by
    side across a calm vertical hairline on wide panes and stack cleanly when narrow,
    while timeline X-axis tick density scales with container width (`3` narrow, `4–5`
    medium, `6–8` wide).
- **Zero redundant tabs.** There is no duplicate “Commits” or “Pull Requests” folder
  tab: commit counts and the sparkline drill into `Commits` (`H`), and PR counts/events
  drill into `Pulls` (`P`). Only the two perspectives that have no home today—repo-wide
  **Pulse and Activity** (`Activity`, `Y`) and **Contributors and Profiles**
  (`Contributors`, `C`)—get peer folder tabs, matching `File Overview` ↔ `Treemap`
  (`M`).
- **Uniform, collapsible Overview summaries above `README`.** Under
  [RP-1](#rp-1-overview-layout-and-readme-visibility), both `Repository Pulse` (~210–250
  px) and full `File Overview` start expanded above `README`—matching subfolder behavior
  with zero special-case root rules in `arch-interface-files.md`—and each remains
  individually collapsible by the reader.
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
2. **Shared KPI Tally Strip and Labeled Cadence Timeline (`pulse-kpi-strip.js`,
   `pulse-timeline-chart.js`):**
   - **Shared KPI tallies:** reuses the same calm, borderless/hairline KPI tally boxes
     used in `Activity` Band 1 (Commits on default branch and all branches with full
     time frame → `Commits` `H`, normalized Contributors → `Contributors` `C`, Open pull
     requests with readiness tally → `Pulls` `P`, Open issues → `Issues` `I` or GitHub,
     and Branches, Tags, and Releases counts → `Activity` `Y`), eliminating ad-hoc mixed
     buttons and chips. Shallow clones append an explicit semantic badge
     (`Shallow since YYYY-MM-DD`).
   - **Shared commit timeline with explicit timeframe and X-axis increments:** reuses
     `pulse-timeline-chart.js` in compact height (~48 px, zero Chart.js) with an
     explicit timeframe and unit caption (for example, `Commits per week · Last 1y` or
     `Commits per month · All time`), legible responsive X-axis tick labels, and
     compliant hover (`--viz-data-mark-hover-filter`, never scaling the vertical value
     axis). Clicking opens `Activity` (`Y`). Once `mb-62nb` lands, bounded windows
     upgrade automatically to stacked per-commit add/delete/merge bars in one shared
     component.
3. **Two-column Digest (`pulse-digest-rows.js`)** (50/50 CSS grid at `--doc-measure`,
   stacking cleanly below narrow breakpoint, using borderless `.section-heading`
   titles):
   - **Top Contributors** (header with `.heading-tally` normalized contributor count and
     `All contributors` text-action link opening `Contributors` `C`): top
     `OVERVIEW_TOP_CONTRIBUTORS` rows (5), reusing `Contributors`’ row grammar with 20
     px preserved avatars (`mb.actorIdentity`), normalized display name / `@login`,
     commit count, share bar, and right-aligned age with exact-timestamp tooltip.
     Clicking a row opens `Contributors` (`C`) focused on that person’s profile.
   - **Recent Activity** (header with `Full activity` text-action link opening
     `Activity` `Y`): top `OVERVIEW_RECENT_ITEMS` rows (5) from `GET /api/updates`,
     reusing `Activity`’s feed row grammar with semantic kind icons, `.git-ref` and
     `.git-commit-sha` pills, normalized actors (`mb.actorIdentity`), and right-aligned
     age (`mb.ageLabel`). Each row is a real `<a href>` link opening in place via
     `mb.navigation.openRoute`.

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
  - **Commit Cadence Histogram, Stacked Commit Bars, and Day-of-Week Breakdown:**
    full-width semantic HTML/CSS chart (`pulse-timeline-chart.js`, zero Chart.js) over
    the selected window with an explicit timeframe and bucket-unit caption
    (`Commits per hour · Last 24h (UTC)`, `per day`, `per week`, `per month`, or
    `per 2 months` / `per quarter` via `bucket_step`), responsive intermediate X-axis
    increment ticks (3 narrow, 4–5 medium, 6–8 wide), compliant hover
    (`--viz-data-mark-hover-filter`, never `scaleY` on value bars), and click-a-bar to
    narrow the News Feed below to that period.
    In Phase 3.5 (`mb-62nb`), bounded commit windows upgrade from flat bars to **stacked
    per-commit bars** displaying green line additions (`--status-success`), red line
    deletions (`--status-error`), and distinct design-system purple merge bars
    (`--chart-series-merge`, matching `--github-pull-merged` hue `296`), grouped
    hierarchically under quiet **pull request (`#N`)** and **pull-request stack
    (`Stack #S`)** brackets when cached in `catalog.sqlite3` and `repo_stacks`,
    degrading smoothly to bucketed totals over cap or on large/shallow histories.
    Beside or below it, a 7-bar day-of-week distribution (Mon–Sun, UTC).
- **Band 2 — Releases (Standalone Collapsible Section, `mb-5dwb`):**
  - Own borderless collapsible `<section data-section="activity-releases">` using
    standard small-caps `<h2 class="section-heading">`, reset
    `.section-disclosure-trigger` (with `aria-controls`), and `.heading-tally` (never
    bundled inside one box with Branches, and never impersonated by plain Git tags).
  - Backed by cached paginated GitHub releases
    (`GET/POST /api/plugin/github/releases{-refresh}` extending past `RepoPulseMeta`’s
    top-10 preview) with inline “Show all” / “Load more” controls so the full release
    history is browsable in-app.
  - Each row renders a notched `mb.refChip(tag, { kind: "tag", menu: "inline" })`,
    release title, semantic `Latest` / `Pre-release` / `Draft` `--badge-*` chip,
    normalized `mb.actorIdentity`, right-aligned `mb.ageLabel` (with exact-timestamp
    tooltip), collapsible KPress-sanitized release notes
    (`GET /api/plugin/github/release-markdown`), and a quiet GitHub link.
    Clicking Latest Release in `.view-header` or Overview opens `Activity` (`Y`) in
    place and expands `Releases`.
- **Band 3 — Branches and Tags (Dedicated Two-Column Ref Section, `mb-eas5`):**
  - Own borderless collapsible `<section data-section="activity-branches">` using
    standard `<h2 class="section-heading">` and `.heading-tally`, laid out cleanly in
    **two columns** (`Branches` | `Tags`, 50/50 at `width >= 52rem`, stacked narrow)
    populated for both local Git and GitHub repositories.
  - Reuses Metabrowser’s existing ref-chooser visual grammar
    (`mb.refChip(..., { menu: "inline" })` standalone on non-clickable rows—delegated
    automatically by `plugin-sdk-views.js`, never paired with `mb.mountRefMenus`—or
    non-button overlay chips `menu: true` paired with `mb.mountRefMenus(primary, host)`
    and its unmount cleanup only when nested inside a clickable row; `.git-ref-local`,
    `.git-ref-remote`, `.git-ref-tag`, `--git-ref-font-size`, `--compact-chip-height`,
    `.source-ref-selector-badge`, right-aligned `.git-commit-sha` and `mb.ageLabel`, and
    `source-ref-selector.js`’s second-line linked-PR anatomy).
    All branch and tag actions (`Copy`, `View This Branch` / `View This Tag`,
    `Open on GitHub`) live uniformly in the ref dropdown menu—no ad-hoc “View branch” or
    “View tag” buttons.
- **Band 4 — Full News Feed:**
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
  - Sort control: **`FilterControls` single-select chip menu**
    (`mb.filterControls.menuGroupHtml` with `select: "one"`, `menuitemradio`, and
    standard chevron; never a raw native `<select>`): `Commits` (default) ·
    `Recent activity` · `Pull requests` (GitHub) · `Name`.
  - Search input: sized to `--ui-small-font-size` and `--chip-height` matching the
    filter bar; filters by name, `@login`, or email.
  - `Include bots` checkbox (classifies `[bot]` logins and known automation accounts
    with a semantic `--badge-*` `Bot` chip) and `Include co-authors` toggle (attributes
    `Co-authored-by:` commit trailers distinctly as co-authored counts rather than
    silently dropping or conflating them).
  - Quiet freshness age cue; explicit refreshes flow through the shell’s single
    navigation **Refresh** (`static/refresh-plan.js`, key `1`), with inline `Fetch` or
    `Retry` only beside an absence or failure notice.
- **Band 1 — Aggregate Activity Timeline (`pulse-timeline-chart.js`):**
  - Full-width commit-activity histogram across the chosen time window with explicit
    timeframe and bucket-unit caption plus responsive X-axis increment ticks,
    establishing the **shared horizontal time axis** (`axis.start` to `axis.end`) and
    subtle vertical alignment guides used by every contributor sparkline below.
  - Concise summary strip: normalized total contributors, active contributors in the
    past 30 days, total commits in scope, full history time frame, and a
    `Shallow history` notice when `git/shallow.py` reports a shallow boundary.
- **Band 2 — Ranked Contributor Directory and Contributor Profile Detail Panel:**
  - **Directory list** (left/main area; responsive split pane separated by a calm
    hairline `border-inline-start: 1px solid var(--border)` on `--bg` rather than a
    shaded card box, single pane scroll owner):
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

- **Sidebar placement and open-mode rules:** **`Issues`** (`I`) sits directly beside
  `Pulls` in `MAIN_TABS` (`Files` · `Pulls` · `Issues` · `Commits`, key settled in
  [OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)).
  The server draws the tab only when the served root is a GitHub mirror or GitHub
  checkout (the exact condition `Pulls` uses in `static/pulls-nav.js`), adding zero
  startup cost on plain folders or non-GitHub Git repositories.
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
| Prerequisite storage foundation (Phase 0 — Shipped) | `src/metabrowser/cache/local_sqlite.py`, `src/metabrowser/cache/provider_blobs.py`, `src/metabrowser/home.py`, `src/metabrowser/builtin_plugins/github/pull_catalog.py` (`CATALOG_SCHEMA = 6`), `pull_record.py` | Live on `main` (pull requests #1126, #1127, and #1129): flock-free local SQLite WAL pool (`BEGIN IMMEDIATE`, `busy_timeout = 5000`, jittered retry, four-case RO/zero-side-effect `GET` matrix, FD-free `PrivateDirectory.verify_entry`, `pulls_fts`, warm RAM overlay, post-backfill `VACUUM`), Model 3 `ProviderBlobStore` (`blob_meta`), consolidated `pull_ops`/`repo_ops`, and zero GitHub `source_alias_lock` or `PROCESS_HANDLES` ([Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md), `mb-vzw0` closed) |
| Core Git analytics and configuration | `src/metabrowser/git/pulse.py` (new), `src/metabrowser/git/routes.py`, `src/metabrowser/git/wire.py`, `src/metabrowser/git/history.py`, `src/metabrowser/git/detail.py`, `src/metabrowser/config_file.py` | Bounded single-flight background history indexer (`PulseIndexService`), single-pass `git log` header aggregation, net window `git diff --shortstat`, measured bounded `--numstat` stacked commit bars (`mb-62nb`), contributor ranking and shared-axis sparklines, bounded per-contributor recent commits and touched directories, opaque `contributor_id` on history/detail rows for `Commits` normalization, validated `contributor_aliases` (`config.yml`, hashed in memory), `ref_state` memoization, and `/api/git/{pulse,contributors,contributor}` routes |
| Core activity composer | `src/metabrowser/updates/` (new: `clump.py`, `composer.py`, `sources.py`, `routes.py`) | Pure deterministic UTC-span clumping function, squash-merge pairing, core `commits` and `refs` sources, plugin source registration seam (forward-compatible with `[[collection_source]]`), and `GET /api/updates` plus `GET /api/updates/item` |
| GitHub plugin snapshots (Phases 1–3.5) | `src/metabrowser/builtin_plugins/github/repo_metadata.py`, `contributors.py`, `activity.py` (new), `avatars.py`, `sidekick.py`, `pull_catalog.py`, `pull_list.py`, `manifest.toml`, `urls.py`, `src/metabrowser/cache/paths.py` | Offline-read / async-refresh tables inside unified WAL `sources/<slug>/pulls/catalog.sqlite3` (`CATALOG_SCHEMA = 7–9`: `repo_metadata`, append-only `commit_attributions`, `contributor_profiles`, `repo_activity`; optional `CATALOG_SCHEMA = 10` for `PullListRow.merge_commit_sha` in `mb-62nb`) plus `ProviderBlobStore` for release notes and paginated releases, over `cache/local_sqlite.py` and `gh_budget.py`: `RepoPulseMeta` 1-point GraphQL snapshot, batched commit→user GraphQL contributor resolver and `pulls` join, conditional-ETag `/activity` and bounded `/events` snapshot, offline `release-markdown` rendering, paginated `releases` refresh (`mb-5dwb`), avatar size support (`40` and `80`), `cache-clear` (`clear_pulls`) wiring, and GitHub URL routing for `/pulse`, `/activity`, and `/graphs/contributors` |
| GitHub plugin Issues and shared Conversation (Phases 4–5) | `src/metabrowser/builtin_plugins/github/issue_catalog.py`, `issue_record.py`, `issue_list_refresh.py`, `issue_route.py`, `issue_markdown.py`, `conversation-view.js`, `issue-page.js`, `issues-panel.js` (new), `pull-page.js`, `urls.py`, `manifest.toml`; `src/metabrowser/static/issues-nav.js`, `issue-route.js`, `main-tabs.js`, `refresh-plan.js`; `src/metabrowser/view_routes.py`, `keymap.py`, `counterpart.py` | `issue_checkpoint`, `issues`, `issues_fts`, and `issue_refresh_stamps` tables inside unified WAL `sources/<slug>/pulls/catalog.sqlite3` (via `cache/local_sqlite.py`), per-issue `ProviderBlobStore` records (`issue-<n>.json` reusing `pull_record.py` models and `pull_text_render.py` with zero per-issue `.refresh.json` sidecars), extracted shared `conversation-view.js` used by both PRs and Issues, `Issues` (`I`) main tab beside `Pulls`, `/issues` and `/issue/<n>` address space, Quick Search provider, `updates` `issues` source, and bi-directional `#N` link resolution |
| Folder and repo UI | `src/metabrowser/builtin_plugins/folder/` (`repo-pulse-panel.js`, `activity-view.js`, `activity-model.js`, `activity.css`, `contributors-view.js`, `contributors-model.js`, `contributors.css`, `pulse-timeline-chart.js`, `pulse-kpi-strip.js`, `pulse-digest-rows.js`, `pulse.css`), `src/metabrowser/static/view-header.js`, `src/metabrowser/static/git-panel.js`, `src/metabrowser/static/refresh-plan.js`, `src/metabrowser/counterpart.py` | Root header standing line, native consumption of `mb.objects`, `mb.objects.projection`, and `mb.objects.mountList` (Track Order A — zero duplicate fetches or transitional store), `repo.pulse` Overview panel above expanded `File Overview` (RP-1), shared Phase 3.5 timeline, KPI-strip, and digest-row components reused across `Overview`, `Activity`, and `Contributors`, lazy-loaded `Activity` (`Y`) and `Contributors` (`C`) folder views, normalized author display in `Commits` (`git-panel.js`), single navigation Refresh integration, pure DOM-free `*-model.js` modules, and counterpart URLs |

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
| `release-markdown` (Phase 3) | `GET` | `catalog.sqlite3` (`repo_metadata`) and `ProviderBlobStore` (`release-<id>.json`) | Renders cached release notes as inert HTML through shared `pull_text_render.render_inert_markdown` in the `markdown_projection_worker` child. Never calls `gh`. |
| `releases` (Phase 3.5, `mb-5dwb`) | `GET` | `catalog.sqlite3` (`repo_metadata`) and `ProviderBlobStore` (`releases-*.json`) | Returns cached paginated GitHub releases extending past `RepoPulseMeta`’s 10-release preview in `{rows, next_after, complete, total_count, generation}` without impersonating plain Git tags. Never calls `gh`. |
| `releases-refresh` (Phase 3.5, `mb-5dwb`) | `POST` | `catalog.sqlite3` (`repo_metadata`) and `ProviderBlobStore` (`releases-*.json`) | Single-flight async paginated GraphQL/REST release fetch behind `RefreshCoordinator` and `gh_budget`, publishing via Model 3 `ProviderBlobStore` and short `BEGIN IMMEDIATE` metadata commits (keeping `CATALOG_SCHEMA = 9`). Returns `202` immediately. |
| `issues` (Phase 4) | `GET` | `catalog.sqlite3` (`issue_checkpoint`, `issues`, `issues_fts`) | Offline catalog window and Quick Search (`?state=`, `label=`, `assignee=`, `author=`, `milestone=`, `sort=`, `q=`, `after=`, `limit=`) returning canonical `issue` summaries in `{rows, next_after, complete, truncated, generation}`. Never calls `gh`. |
| `issues-refresh` (Phase 4) | `POST` | `catalog.sqlite3` (`issue_checkpoint`, `issues`, `issues_fts`, `issue_refresh_stamps`) | Single-flight incremental async catalog refresh (GraphQL `repository.issues` or REST `repos/{o}/{r}/issues?since=` filtering out PRs) behind `RefreshCoordinator`, `gh_budget`, and shared `rate_hold`, committing via WAL `BEGIN IMMEDIATE` (with post-backfill `VACUUM` above threshold). Returns `202` immediately. |
| `issue` (Phase 5) | `GET` | `ProviderBlobStore` (`issue-<n>.json`) and `catalog.sqlite3` (`issue_refresh_stamps`, `issues`) | Returns cached `issue` object with `description` and `conversation` facets (comments, reactions, timeline events, `linked_pulls`), freshness verdict (closed issues vouched fresh by `issues` when `updated_at` matches), and content-derived `record_revision`. Never calls `gh`. |
| `issue-refresh` (Phase 5) | `POST` | `ProviderBlobStore` (`issue-<n>.json`) and `catalog.sqlite3` (`issue_refresh_stamps`) | Single-flight conditional `If-None-Match` refresh of issue details, comments, and timeline events under `gh_budget`, published via Model 3 `ProviderBlobStore` (lock-free atomic blob write and short `BEGIN IMMEDIATE` pointer/CAS stamp commit). Preserves last-known-good record on failure; returns `202` immediately. |
| `issue-markdown` (Phase 5) | `GET` | `ProviderBlobStore` (`issue-<n>.json`) | Renders `body` or `issue_comment/<id>` as inert HTML through `pull_text_render.render_text` in the shared `markdown_projection_worker` child (content-keyed cache, never calling `gh`). |

All GitHub provider state lives inside the unified per-source WAL database
(`sources/<slug>/pulls/catalog.sqlite3`, live on `main` at `CATALOG_SCHEMA = 8` after
Phases 0–2 and extended at **`CATALOG_SCHEMA = 9+`** via `cache/local_sqlite.py` with
zero `flock`, zero `PROCESS_HANDLES`, `BEGIN IMMEDIATE`, `busy_timeout = 5000`, jittered
retry, FD-free `PrivateDirectory.verify_entry`, and the four-case RO/zero-side-effect
`GET` reader matrix) paired with Model 3 `ProviderBlobStore` (`cache/provider_blobs.py`)
under `sources/<slug>/pulls/` for `>= 4–16 KiB` detail payloads (`<n>.json`,
`issue-<n>.json`, paginated release payloads, and oversized release notes).
Every table and blob is scoped to `reader = "gh:<login>"`, bounded by measured caps, and
deleted automatically by `POST /api/plugin/github/cache-clear` (`clear_pulls`),
preserving `layout.yml` (`f04`) and fail-closed `user_version` cross-release safety.

### Identity Merging and Privacy Rules

Contributors often commit under multiple email addresses (personal, work, GitHub
`users.noreply.github.com`), and repositories can contain automation or test identities.
The merge pipeline is deterministic and transparent:

1. **Local Git baseline:** Group commits by lowercased `author_email` (falling back to
   lowercased `author_name` when email is empty), picking the most recent non-empty
   `author_name` as display name and recording one origin-reachable `sample_commit_oid`.
   (Store reads keep `GIT_DISABLE_MAILMAP_ARGS` per `git/process.py`.)
2. **Verified GitHub identity resolution and user/repo alias overrides (`mb-1flp`):**
   - Each `sample_commit_oid` resolved via GraphQL `Commit.author.user` maps its
     `email_hash` to a canonical GitHub `login`.
   - For historic or unverified commit emails where GitHub returns `null` (and for
     co-author emails), `ApplicationConfig` (`config.yml`, bounded within
     `CONFIG_MAX_BYTES`) accepts an optional validated `contributor_aliases` block with
     `global` (`email -> login`) and per-repository `repos["owner/repo"]` overrides
     (precedence:
     `repo alias > global alias > verified commit_attributions > local Git`).
   - All configured emails are hashed immediately in memory via `git:<sha256[:12]>` so
     raw personal emails never appear in HTTP responses, SQLite tables, or logs.
   - All local emails mapping to the same `login` merge into one `contributor` object
     (`id = "gh:<login>"`), summing commits, taking `min(first_commit_at)` and
     `max(last_commit_at)`, summing bucketed sparklines element-wise, attaching PR
     statistics, and propagating normalized display names, `@login`, and avatars
     systematically across `Overview` (Top Contributors, latest commit, fallback recent
     activity), `Activity` (KPI contributor totals, feed rows, and expanded clumped
     commit rows), `Contributors`, `/api/updates`, and `Commits` (`git-panel.js`,
     joining opaque `contributor_id` on `git/history.py` and `git/detail.py` against
     cached GitHub attributions while keeping core `git/` provider-agnostic).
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

### Platform Store, Caching, and Measured Bounds

The four-tier immutability taxonomy, three-tier storage placement, and universal
cache-first idempotent async re-render loop (`GET` strictly offline and
zero-side-effect, single-flight `POST` refresh behind `RefreshCoordinator`,
`gh_budget.py`, and `static/refresh-plan.js`, automatic in-place patching with
`preserveScrollAnchor` / `anchoredScrollTop` per
[Automatic Live Updates](../../../design-system.md#automatic-live-updates), preserved
avatar `<img>` nodes, and `SourcePinGuard` pin scoping) are defined canonically in
[Caching, Immutability, and Async Re-Rendering](plan-2026-11-14-object-data-model-and-views.md#caching-immutability-and-async-re-rendering)
and
[Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md).

The table below maps every Repository Pulse and Issues surface onto those shared
primitives and `CATALOG_SCHEMA = 7+` tables:

| Surface | Shared `mb.objects` handles | Backing storage and durability tier |
| --- | --- | --- |
| Root `.view-header` | `{type: "repository", id: "root"}` + `folder` totals | Tier C: `catalog.sqlite3` (`repo_metadata`) + `ProviderBlobStore` for oversized release notes (TTL/ETag, content-derived `revision`) |
| `Overview` (`O`) — `Repository Pulse` | `mb.objects.projection("git-pulse", {window: "all", scope: "default"})`, `{type: "repository", id: "root"}`, compact `wide-row` slices (`density: "compact"`) of `contributors` and `updates` | Tier B: in-memory `PulseIndexService` / `git/route_memo.py` under `(scope, ref_state)` with fast-forward `old_tip..new_tip` incremental updates (plus optional `repos/<store key>/pulse-cache/` on bare mirrors, preserving local-folder cache isolation) |
| `Activity` (`Y`) | `mb.objects.projection("git-pulse", {window, scope})`, `collection("updates", …)`, `collection("releases")`, `collection("refs")` | Tier B Git pulse + Tier C `catalog.sqlite3` (`repo_activity`, `pulls`, `repo_metadata`, `issues`) with conditional `If-None-Match` (`304` spends 0 points) |
| `Contributors` (`C`) and Profile panel | `collection("contributors", {window, scope, sort, q, …})`, single `contributor` detail with `profile`, `pulls`, `areas`, `identities` facets | Tier A: append-only `commit_attributions(oid PK, login, email_hash)` in `catalog.sqlite3` (fetched once per OID); Tier B: Git contributor tallies/sparklines; Tier C: `contributor_profiles(login PK, …)` in `catalog.sqlite3` cached with TTL/ETag and refreshed asynchronously via `POST contributors-refresh` + `refresh-plan.js` |
| `Issues` (`I`), `/issues`, and `/issue/<n>` (Phases 4–5) | `collection("issues", …)` on `mb.objects.mountList`, single `issue` object with `description` and `conversation` facets | Tier A: content-keyed `pull_text_render.py` inert HTML renders; Tier C: `issue_checkpoint`, `issues`, `issues_fts`, and `issue_refresh_stamps` in `catalog.sqlite3` + Tier 2 `ProviderBlobStore` (`issue-<n>.json`); closed issues vouched fresh by `issues.updated_at` |

#### Measured Bounds, Zero Chart.js Overhead, and Rate-Limit Discipline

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
| [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md) | Consistent: all new GitHub routes follow offline `GET` / async `POST`, `cache/local_sqlite.py` WAL (`CATALOG_SCHEMA = 8` on `main` -> `9+`), `ProviderBlobStore`, `gh_budget.py`, `clear_pulls`, `tests/test_github_route_table.py`, and `tests/test_github_drawn_from_disk.py`. Phases 1–3 add the `repo_metadata`, `commit_attributions`, `contributor_profiles`, and `repo_activity` tables plus seven routes (`repo-metadata`, `repo-metadata-refresh`, `contributors`, `contributors-refresh`, `activity`, `activity-refresh`, and `release-markdown`); Phase 3.5 adds `releases` and `releases-refresh` (`mb-5dwb`, stored via `ProviderBlobStore` without bumping `CATALOG_SCHEMA` past `9`) and optionally extends `pulls` with `merge_commit_sha` (`mb-62nb`, `CATALOG_SCHEMA = 10` if persisted in SQLite); Phases 4–5 add `issue_checkpoint`, `issues`, `issues_fts`, `issue_refresh_stamps`, `ProviderBlobStore` `issue-<n>.json` blobs, the five Issues routes, and the shared Conversation architecture. |
| [Git Reading and History](../../architecture/arch-git.md) | Consistent: all Git commands run via `git/process.py` (`_STORE_READ_COMMANDS`, `GIT_DISABLE_MAILMAP_ARGS`); `PulseIndexService` mirrors `FileAgesService` and `git/route_memo.py`. Phases 1–2 add `/api/git/{pulse,contributors,contributor}` to `GIT_ROUTES` and its table (`tests/test_git_arch_doc.py`). |
| [Live Delivery](../../architecture/arch-live-delivery.md) and [Server and Content](../../architecture/arch-server-and-content.md) | Consistent: provisional states remain explicitly typed (never zero-filled); every HTTP validator uses `http_caching.build_scoped_etag`; untrusted Markdown rules apply to rendered release notes (`inert_html.py`). |
| [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md) and [Open Modes](../../architecture/arch-open-modes.md) | Consistent: respects exact-root gate, `SourcePinGuard` (`409 pin_changed`), and read-only checkout rules across local folders, checkout revisions, and mirrors. |
| [Files and Folder Views Interface](../../architecture/arch-interface-files.md) | Consistent: panel stack alignment (`--file-tab-padding-x`), single scroll owner, single Overview control row, and `File Overview` remaining expanded by default on every folder including repository roots (settled [RP-1](#rp-1-overview-layout-and-readme-visibility) Option B, requiring zero root-special-case amendment). |
| [Views, Models, and Routes](../../architecture/arch-views-models-routes.md), [Browser Shell](../../architecture/arch-browser-shell.md), [Parity Registry](../../architecture/arch-parity-registry.md), and [Design System](../../../design-system.md) | Consistent: avoids existing `GET /api/activity` and `GET /api/recent`; wires into single navigation Refresh (`static/refresh-plan.js`), single `View on GitHub` (`counterpart.py`), reserved line-unit boxes, image-preserving repaints, and zero eager startup scripts. Phases 1–3 update the route/view tables, parity registry, keyboard shortcuts reference, and design system; Phases 4–5 register `/issues`, `/issue/<n>`, `issue-list`, `issue`, and the `Issues` (`I`) main tab key ([OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)). |

## Settled Decisions (2026-12-19)

Cross-cutting platform decisions live canonically in
[Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md#settled-decisions-2026-12-19)
(all settled as Option A): unified activity route at `GET /api/updates`
([OD-3](plan-2026-11-14-object-data-model-and-views.md#od-3-unified-activity-feed-route-name)),
Track Order A shipping Object Model Phase 1 ahead of Repository Pulse Phases 1–3
([OD-7](plan-2026-11-14-object-data-model-and-views.md#od-7-first-implementation-slice-and-alignment-with-repository-pulse)),
and global keymap reserving `I` for `Issues`, `D` for `sqlite`/`fsqlite` `Info`, and `L`
for the planned folder `Files` view
([OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)).
The five Repository Pulse feature decisions below are settled as recorded.

### RP-1: Overview Layout and README Visibility

**Settled: B** — Keep both `Repository Pulse` and full `File Overview` expanded above
`README` at repository roots, uniform with subfolders (both remain collapsible by the
reader, and `arch-interface-files.md` needs no root-only exception).

- **A. (Not chosen)** Compact one-line collapsed `File Overview` strip at repository
  roots.
- **B. (Settled)** Keep both `Repository Pulse` and full `File Overview` expanded above
  `README`. Simplest and uniform with subfolders; both panels remain collapsible.
- **C. (Not chosen)** Move `File Overview` below `README` (`supplemental`).

### RP-2: Number, Names, and Keys of Additional Root Tabs

**Settled: A** — Add two peer root folder tabs: **`Activity` (`Y`)** and
**`Contributors` (`C`)**.

- **A. (Settled)** Two peer folder tabs beside `Overview` (`O`) and `Treemap` (`M`):
  `Activity` (`Y`) (Pulse KPIs, commit cadence, Releases, Active Branches, and full News
  Feed) and `Contributors` (`C`) (aggregate timeline, uncapped directory, and in-app
  profiles). Existing `Commits` (`H`) and `Pulls` (`P`) remain the commit and PR detail
  views.
- **B. (Not chosen)** Name the first tab `Pulse` (`L`).
- **C. (Not chosen)** Split into three new tabs (`Pulse`, `Activity`, `Contributors`).

### RP-3: Prominence of Stars, Forks, and Watchers

**Settled: A** — Surface repository standing directly in the **root `.view-header`**,
making stars, forks, watchers, visibility, license, latest release, and default-branch
CI immediately visible at the top of `/view/` across every root tab.

- **A. (Settled)** Dedicated compact standing line in root `.view-header` visible across
  `Overview`, `Activity`, `Contributors`, and `Treemap`, with extended About details
  (description, homepage, topics, community links) at the top of `Overview` and its
  wide-band right rail.
- **B. (Not chosen)** Show standing metrics only inside `Repository Pulse` on
  `Overview`.

### RP-4: Contributor Identity Merging, Caching, and Refresh Strategy

**Settled: A** — Unify local Git normalized-email baselines with GitHub contributor
identities via 1-point batched GraphQL `Commit.author.user`, caching immutable
attributions once and refreshing mutable profiles asynchronously.

- **A. (Settled)** Local Git normalized-email baseline (uncapped, offline-capable)
  enriched by batched GraphQL `Commit.author.user` resolution: inherently immutable
  `commit_attributions(oid PK, login, email_hash)` rows are stored once in WAL
  `catalog.sqlite3` without redundant re-queries, while mutable
  `contributor_profiles(login PK, …)` rows are cached with TTL/ETag and refreshed
  asynchronously via `POST /api/plugin/github/contributors-refresh` and
  `static/refresh-plan.js` under `gh_budget.py`.
- **B. (Not chosen)** GitHub REST `/repos/{owner}/{repo}/contributors` and
  `/users/{login}` (capped, N per-user calls, misses non-default branches and PR-only
  contributors).

### RP-5: URL Addressing for Root Tabs and Selected Contributor Profiles

**Settled: A** — Keep canonical `/view/` with programmatic `{ viewId }` switching in
Phases 1–2 and adopt `_mb_view=activity` / `_mb_view=contributors` (`#contributor=<id>`)
once `_mb_` query keys land.

- **A. (Settled)** Canonical `/view/` + `_mb_view` query keys (plus `urls.py` routing
  for `github.com/<o>/<r>/pulse`, `/activity`, and `/graphs/contributors`), preserving
  the browser URL grammar invariant.
- **B. (Not chosen)** Standalone top-level `/activity` and `/contributors` routes.

## Implementation Plan

Work begins with **Phase 0 (Prerequisite Foundation)** to put flock-free local SQLite
WAL and hybrid blob storage in place first, followed by **six independently shippable
feature phases**: **Phases 1–3** deliver core Repository Pulse, Contributors, and
Activity Feed incrementally, **Phase 3.5** consolidates design-system alignment, shared
Overview and peer-tab widgets, ref and release views, systematic identity normalization,
and measured stacked commit timelines, and **Phases 4–5** layer on full read-only GitHub
Issue tracking (superseding deferred bead `mb-9rrc`) by reusing Pull Request viewing,
unified WAL caching, and Conversation infrastructure.
Each phase is bounded to one reviewable stack (at most eight pull requests) and ends
with full CLI parity, goldens, documentation updates, and measured performance gates.

### Phase 0 (Prerequisite Foundation — Completed): Flock-Free Local SQLite WAL and Hybrid Blob Cache

Tracked in full in
[Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
(epic `mb-vzw0`, closed) and now merged on `main` (`CATALOG_SCHEMA = 6`), so Phases 1–5
build directly on the live flock-free SQLite WAL and hybrid blob foundation (extending
`catalog.sqlite3` at `CATALOG_SCHEMA = 7+`):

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

### Phase 1 (Completed): Repository Header, Git Pulse, and Overview Summary (`mb-8e71`)

Merged on `main` in pull requests
[#1134](https://github.com/jlevy/metabrowser/pull/1134)–[#1136](https://github.com/jlevy/metabrowser/pull/1136)
and hotfix [#1138](https://github.com/jlevy/metabrowser/pull/1138) (`mb-5w6l`,
`CATALOG_SCHEMA = 7`).

- [x] **Measurement gate:** benchmarked single-pass `git log` header walks and net
  `git diff --shortstat` across small, medium (`jlevy/metabrowser`), and large fixtures;
  recorded bounds beside constants in `settings.py`.
- [x] **Core Git pulse backend:** shipped `src/metabrowser/git/pulse.py`
  (`PulseIndexService`, fast-forward incremental splicing, `ref_state` memoization,
  `build_scoped_etag`, shallow detection, default vs all-branch tallies, cadence
  buckets, top-N preview) and mounted `GET /api/git/pulse` with `sync=1` and `--api`
  goldens.
- [x] **GitHub repository metadata snapshot:** shipped `repo_metadata.py`
  (`repo_metadata` table in WAL `catalog.sqlite3` and `ProviderBlobStore` release notes,
  1-point `RepoPulseMeta` GraphQL refresh, `GET`/`POST repo-metadata{-refresh}`,
  `clear_pulls`, `test_github_drawn_from_disk.py`).
- [x] **Root View Header, `mb.objects.projection`, and Overview `repo.pulse`:** shipped
  standing line in `static/view-header.js`, shared projections on `mb.objects`, single
  navigation Refresh wiring, and `repo.pulse` above expanded `File Overview` (`RP-1`).
- [x] **Parity, tests, and docs:** browserless sessions, headless Chrome tests in both
  themes, architecture map, parity registry, and changelog fragment.

### Phase 2 (Completed): Contributors Tab and In-App Contributor Profiles (`mb-is25`)

Merged on `main` (`59c153841`) in pull requests
[#1139](https://github.com/jlevy/metabrowser/pull/1139)–[#1141](https://github.com/jlevy/metabrowser/pull/1141)
(`CATALOG_SCHEMA = 8`).

- [x] **Core Git contributors backend (`mb-hcve`, `mb-rioo`):** shipped packed SHA-1 and
  SHA-256 `first_parent_oids` and `first_parent_timestamps`, single-pass
  `Co-authored-by:` extraction, `GET /api/git/contributors`, and
  `GET /api/git/contributor` with bounded streaming `spawn_git_at`, `asyncio.TaskGroup`
  cancellation, `LC_ALL=C` non-ASCII safety, opt-in `include_identities=1`, and `--api`
  goldens.
- [x] **GitHub contributor enrichment and profiles (`mb-dkn0`):** shipped
  `builtin_plugins/github/contributors.py` (`commit_attributions`,
  `contributor_profiles` with TTL negative-cache tombstones, `CATALOG_SCHEMA = 8`,
  `avatars.py` 40/80 sizing, bounded reverse-PK `pulls` join, cross-key active
  `rate_hold`, `SafeHttpUrl`, `GET`/`POST contributors{-refresh}`).
- [x] **`Contributors` (`C`) folder tab and Overview drill-down (`mb-dih0`):** shipped
  `offers_git_repo_root` `directory_offer`, lazy `contributors-view.js` and
  `contributors-model.js`, Contributor Profile panel, Overview Top Contributors
  drill-down, `/graphs/contributors` counterpart routing, browserless and Chrome suites,
  and 0 eager startup bytes added.

### Phase 3 (In Progress): Activity Tab (Pulse and Full News Feed) and Object-Model Convergence (`mb-e54t`)

Delivers the baseline repository Pulse dashboard, unified `GET /api/updates` composer
(`OD-3`), `CATALOG_SCHEMA = 9` `repo_activity` WAL table, `Activity` (`Y`) root tab,
Overview Recent Activity feed upgrade, and `/pulse`, `/activity`, and
`/graphs/contributors` GitHub URL routing.

- [ ] **Unified Activity composer and `GET /api/updates` (`mb-zrtx`):**
  `src/metabrowser/updates/` (`clump.py` pure UTC-span clumping, two-tier squash-merge
  pairing, core `commits` and `refs` sources, lazy `cache.providers.update_sources_for`
  plugin seam, `sources` coverage reporting, kind and contributor filtering, keyset
  cursor paging, `GET /api/updates` and `GET /api/updates/item`) with property tests and
  `--api` goldens.
- [ ] **GitHub activity snapshot and offline release Markdown (`mb-mlx3`):**
  `CATALOG_SCHEMA = 9` (`repo_activity`), `builtin_plugins/github/activity.py`
  (`GET`/`POST activity{-refresh}` conditional-ETag `/activity` and bounded `/events`,
  indexed `pulls` velocity, `?branches=` PR chips via `ref_pulls`, offline
  `release-markdown` via shared `render_inert_markdown`, and lazy `pull-requests` and
  `github-activity` `/api/updates` sources).
- [ ] **`Activity` (`Y`) folder tab, Overview feed upgrade, and URL counterparts
  (`mb-qmvs`):** lazy `activity-view.js` and `activity-model.js`, shared `"updates"` and
  `"github-activity"` projections, Overview Recent Activity upgrade, `Contributors` →
  `Activity` filter handoff, incoming `/pulse`, `/activity`, and `/graphs/contributors`
  URL reduction, browserless and Chrome tests, and zero eager startup bytes.

### Phase 3.5: Design-System Alignment, Overview/Tab Consolidation, Identity Normalization, and Rich Commit Timelines (`mb-8rd0`)

Follow-up polish and architecture consolidation track driven by live desktop browser
review of Phases 1–3, executed in strict dependency order ahead of Phases 4–5:

- [ ] **Design-system foundation audit and correct-by-construction gating (`mb-wwi8`):**
  add `<button>` UA reset to `button.section-disclosure-trigger` (`static/styles.css`);
  replace bordered `--viz-surface-raised` heading/section cards and bespoke subheadings
  across `Pulse`, `Activity`, and `Contributors` with borderless small-caps
  `<h2 class="section-heading">` and calm hairline grounds on `--bg`; replace the raw
  native `<select>` (`Commits` sort dropdown in `contributors-view.js`) with
  `FilterControls` `menuGroupHtml` (`select: "one"`) and align search field sizing;
  remove forbidden `scaleY(1.08)` vertical-bar hover and standardize on
  `--viz-data-mark-hover-filter` and `--viz-hover-grow-*`; fix light-mode
  `.file-header-badge` contrast (`--badge-*`), merged-PR purple (exposing a host
  merged-state token in `static/styles.css` matching `--github-pull-merged` hue `296`
  and shared with `mb-62nb`’s `--chart-series-merge`, or loading the `github` stylesheet
  on demand alongside `pullStateIcon` so `builtin_plugins/folder/` never depends on an
  unloaded plugin token), `.git-commit-sha` ink (`--muted`), unstyled `.chip.active`,
  right-aligned ages with exact-timestamp tooltips, `aria-controls`, duplicate DOM
  `id="activity-releases"`, and `.view-header` latest-release click handling; extend
  `tests/test_design_vocabulary.py` to enforce these rules across all
  `builtin_plugins/folder/*.{js,css}`.
- [ ] **Clear X-axis increment labels and bucket-unit cues on all timelines
  (`mb-ezjn`):** extract shared `pulse-timeline-chart.js` with responsive
  `pickAxisTicks` (narrow/medium/wide tick counts), explicit timeframe and unit captions
  (`Commits per hour`, `per day`, `per week`, `per month`, `per 2 months` /
  `per quarter`), backend `bucket_step` reporting in `git/pulse.py`, fixes for `24h`
  missing hours and `30d` duplicate month labels, and aligned vertical guide ticks on
  `Contributors` per-row sparklines.
- [ ] **Standalone `Releases` section with tally and full cached list (`mb-5dwb`):**
  separate `Releases` from Branches and Tags into its own borderless collapsible section
  in `Activity` (`data-section="activity-releases"`, `.section-heading` and
  `.heading-tally`), add cached paginated
  `GET/POST /api/plugin/github/releases{-refresh}` extending past `releases(first: 10)`
  (persisted via `ProviderBlobStore` and existing `repo_metadata`/`repo_ops` without
  bumping `CATALOG_SCHEMA` past `9`) with inline “Show all” / “Load more” controls, stop
  plain Git tags from impersonating releases, and route all Releases links
  (`.view-header`, Overview KPI, Overview rail) cleanly to `Activity`’s `Releases`
  section.
- [ ] **Two-column `Branches and Tags` redesign with ref-chooser grammar and inline ref
  menus (`mb-eas5`):** replace the oversized custom tag/branch markup and ad-hoc “View
  branch” / “View tag” buttons with a dedicated collapsible two-column `Branches | Tags`
  section using standalone `mb.refChip(..., { menu: "inline" })` on non-clickable rows
  (delegated automatically by `plugin-sdk-views.js`, without `mb.mountRefMenus`,
  reserving overlay `menu: true` and `mb.mountRefMenus` strictly for clickable rows),
  `.git-ref-local` / `.git-ref-remote` / `.git-ref-tag`, `--git-ref-font-size`,
  `.source-ref-selector-badge`, and `source-ref-selector.js`’s second-line linked-PR
  anatomy; apply `.git-ref` and `.git-commit-sha` consistently in Activity News Feed and
  Overview rows.
- [ ] **Systematic GitHub user normalization and `config.yml` alias overrides
  (`mb-1flp`, `mb-x9h9`):** add validated `contributor_aliases` (`global` and per-repo
  `repos`) to `ApplicationConfig` (`config.yml`), hashed immediately in memory to
  `git:<sha256[:12]>` with zero raw email wire/SQLite/log leakage; propagate normalized
  identities and avatars uniformly across `Overview` (including latest commit and
  fallback activity), `Activity` (merged KPI contributor totals and expanded clumped
  commit rows), `Contributors`, `/api/updates`, and `Commits` (`git-panel.js` joining
  opaque `contributor_id` on `git/history.py` and `git/detail.py`); fold `mb-x9h9`
  task-identity guard in `contributors.py` `_on_done`.
- [ ] **Overview visual-system consolidation onto shared peer-tab widgets (`mb-76qa`):**
  extract `pulse-kpi-strip.js` and `pulse-digest-rows.js` beside
  `pulse-timeline-chart.js` and refactor `repo-pulse-panel.js` so `Overview`’s
  `Repository Pulse` reuses the exact same clean KPI tally boxes, labeled cadence
  timeline, and normalized Top Contributors / Recent Activity row components in compact
  above-the-fold form immediately above `File Overview` and `README`.
- [ ] **Measurement-gated rich per-commit stacked bars with PR and PR-stack grouping
  (`mb-62nb`):** benchmark `git log --no-renames --numstat` across small, medium
  (`jlevy/metabrowser`), and 50k-commit fixtures to record
  `PULSE_COMMIT_BARS_MAX_COMMITS` in `settings.py`; persist `merge_commit_sha` on
  `PullListRow` (`pull_catalog.py` / `pull_list.py` at zero extra API calls, bumping
  `CATALOG_SCHEMA = 10` if persisted as a SQLite column on `pulls`) and reuse cached
  `ProviderBlobStore` `repo_stacks`; upgrade `pulse-timeline-chart.js` with per-commit
  stacked green additions (`--status-success`), red deletions (`--status-error`), purple
  merge bars (`--chart-series-merge` matching `--github-pull-merged` hue `296`),
  hierarchical PR (`#N`) and PR-stack (`Stack #S`) grouping brackets, and graceful
  degradation to bucketed totals over cap, on shallow histories, or on local-only
  repositories.

### Phase 4: Issues Catalog, `Issues` Main Tab, and `/issues` List Page (`mb-07ky`)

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
- [ ] **`Issues` main navigation tab and `/issues` list view:** add `Issues` (`I`)
  beside `Pulls` in `static/main-tabs.js` (applying settled
  [OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)
  in `keymap.py`, `sqlite`/`fsqlite` `Info` → `D`, and `tests/test_keymap.py`), add
  `static/issues-nav.js` and `static/issue-route.js` (mirroring `pulls-nav.js` and
  `pull-route.js`, zero eager cost on plain folders), add `issues` to
  `static/refresh-plan.js`, add `/issues` (`issue-list` kind) in `view_routes.py`,
  `urls.py`, and `counterpart.py`, and mount sidebar `nav-row` and main-pane `/issues`
  `wide-row` lists on `mb.objects.mountList`.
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

### Phase 5: Shared Conversation View, `/issue/<n>` Page, and Full Cross-Linking (`mb-vwkd`)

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
    `Issues` (`I`) main-tab key
    ([OD-8](plan-2026-11-14-object-data-model-and-views.md#od-8-shortcut-keys-for-issues-and-the-folder-files-view)).
- **Browserless interaction sessions (Node):**
  - Pure `describe` and state-machine sessions in `tests/dom/` for `repo-pulse-panel`,
    `mb.objects.projection` integration (ref-counting, pin-change scoping, idempotent
    unchanged-revision no-op, in-place facet patching), `refresh-plan` ordering,
    `contributors-model` / selection / filtering, `activity-model` / windowing /
    kind-filter / clumped-update disclosure, and (Phases 4–5) `issues-nav`, `issue`
    `describe`, and shared `conversation-view`.
- **Headless Chrome paint and layout verification:**
  - Verify `Repository Pulse` + `File Overview` + `README` stack alignment and
    collapsible toggle behavior (RP-1 Option B), zero layout shift between initial paint
    and GitHub snapshot arrival, preserved avatar `<img>` nodes across async re-renders
    (`A Repaint Keeps Its Images`), wide-band 15 rem right-rail alignment beside
    `Repository Pulse` and `README` TOC, shared X-axis alignment across contributor
    sparklines, light/dark OKLCH contrast, reduced-motion behavior, clean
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

- [Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
  and [fsqlite#12](https://github.com/jlevy/fsqlite/pull/12)
  (`docs/research/research-2026-12-15-flock-free-local-sqlite-and-hybrid-blobs.md`)
- [Object Data Model, Views, and View State](plan-2026-11-14-object-data-model-and-views.md)
  (epic `mb-g5d8`, pull request [#1125](https://github.com/jlevy/metabrowser/pull/1125),
  superseding pull request [#570](https://github.com/jlevy/metabrowser/pull/570))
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
