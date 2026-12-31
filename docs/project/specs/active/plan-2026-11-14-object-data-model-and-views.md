# Feature: Object Data Model, Views, and View State

**Date:** 2026-11-14 (revised 2026-12-19; last updated 2026-12-27)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** In progress (governing epic `mb-g5d8`; 2026-12-19 plan-revision task
`mb-aumr` closed). Phase 1 (`mb-ihv9`) is merged on `main`, establishing `mb.objects`,
`mb.objects.projection`, `mb.objects.mountList`, `src/metabrowser/objects/common.py`,
`builtin_plugins/github/pulls-page.js`, and
[Object Data Model Architecture](../../architecture/arch-object-model.md).
Downstream Repository Pulse and GitHub Issues work has also merged on `main`, shipping
the unified `/api/updates` composer (`#1144`), GitHub activity and releases sources
(`#1145`, `#1162`), Pulse and Activity tabs (`#1185`, `#1186`), and GitHub Issues
(`#1200`–`#1204`, `#1212`–`#1216`, `#1218`–`#1220`), advancing `catalog.sqlite3` to
`CATALOG_SCHEMA = 9` (`4c996132e`, `mb-kqxe`). Phases 2–4 (`mb-w4wu` core
`file`/`folder`/`commit`/`ref` adapters, `/status`, and the folder `Files` view;
`mb-zdeq`; `mb-i2xz`) remain open under `mb-g5d8`. This specification replaced the
seven-document draft in pull request
[#570](https://github.com/jlevy/metabrowser/pull/570) with one self-contained plan,
decoupling Host Mode (`mb-ycjx`), and aligning natively with
[Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](../done/plan-2026-12-14-repository-pulse-and-overview.md).
All eight decisions under
[Settled Decisions (2026-12-19)](#settled-decisions-2026-12-19) (`OD-1`–`OD-8`) are
settled as Option A (with `OD-8` assigning `I` globally to `Issues`, `D` to
`sqlite`/`fsqlite` `Info`, and `L` to folder `Files`), and **Track Order A** is
confirmed. The prerequisite SQLite WAL and Hybrid Blob provider cache
(`cache/local_sqlite.py`, `cache/provider_blobs.py`) landed at `CATALOG_SCHEMA = 6`
(pull requests #1126, #1127, and #1129; `mb-vzw0` closed, optional Phase 4 tracked as
`mb-9jfz`), before Pulse and Issues advanced `catalog.sqlite3` to `CATALOG_SCHEMA = 9`.

## Overview

Metabrowser draws the same repository entities across many surfaces: files, folders,
commits, refs, contributors, repositories, working-tree changes, pull requests, stacks,
issues, and releases.
Today each surface shapes its own wire rows, browser store, and row builders, and
nothing lets an agent ask what a running tab is showing or ask it to open a specific
object.

This plan introduces **three data primitives** alongside Metabrowser’s existing
address-to-kind-to-view selection pipeline:

1. **Object:** one addressable entity (`{type, id}`) carrying a small shared header, a
   required **summary** sufficient to draw any row or header with no extra round trip,
   and optional whole **facets** loaded and replaced atomically by revision or
   generation.
2. **Collection:** an ordered, cursor-paged list of objects using one wire envelope
   (`{rows, next_after, complete, truncated, generation}`), including server-composed
   mixed collections (`update` and `event` items) drawn by one shared list host in
   whichever view shape a surface needs.
3. **Projection:** a shared, read-only aggregate snapshot (windowed KPI totals, cadence
   time-series, distributions, and top-N object references) held by one ref-counted
   client store handle so summary-to-detail pairs (`File Overview` and `Treemap`,
   `Repository Pulse` and `Activity`, `Top Contributors` and `Contributors`, `Agents`
   and `Sessions`) reuse one cached read with zero duplicate fetches.

Five surfaces motivate this architecture:

- **The pull requests page** at `/pulls`: wide rows reusing the Pulls tab’s collection
  instead of a placeholder.
- **Repository Pulse, `Contributors` (`C`), and `Activity` (`Y`):** repository standing
  in the root header, bounded compact slices on `Overview`, an uncapped contributor
  directory with in-app profiles, and a unified chronological activity feed.
- **A folder `Files` (`L`) view:** subfolders and files as wide rows under `/view/`
  (freeing `I` for the `Issues` main tab under
  [OD-8](#od-8-shortcut-keys-for-issues-and-the-folder-files-view)).
- **GitHub `Issues` beside `Pulls` (phased after core Repository Pulse):** a first-class
  `issue` object, an `Issues` main navigation tab, `/issues` wide rows on `mountList`,
  and `/issue/<n>` reusing a shared Conversation view and cache infrastructure.
- **Working-tree changes and a future `Recent` (`R`) tab:** uncommitted changes as one
  addressable object at `/status`, and one server-side activity composer shared by
  `Overview`, `Activity`, and `Recent`.
- **Agent View State and `present` Intent:** a lean, CLI-complete contract over
  `{type, id}` and `{name, params}` references so an agent can inspect what a viewer
  shows and ask it to present an object or address.

Process supervision and multi-host mechanics (live-server discovery, boot IDs, sticky
ports, owner-only control sockets, per-launch credentials, `--live`, and VS Code hosts)
are deliberately decoupled into the separate Host Mode epic (`mb-ycjx`) rather than
tangled into the data model.

## Goals

- Give every top-level entity one canonical type, identity, summary, and optional
  whole-facet model, eliminating surface-specific field renaming and hand-written merge
  helpers.
- Separate pure named `describe` functions (pinned by browserless DOM sessions) from
  host-framed `paint` across a closed set of view shapes (`nav-row`, `wide-row`, `card`,
  `page`) plus bounded compact slices inside `Folder Overview` panels.
- Provide one browser store interface (`mb.objects`) backing individual objects,
  collections, and shared aggregate projections, and one windowed, keyboard-accessible
  list host (`mb.objects.mountList`).
- Compose mixed activity streams (`update` and `event` items with deterministic UTC-span
  clumping and squash-merge pairing) once on the server so `Overview`, `Activity`, and
  `Recent` are projections of one composer.
- Let built-in and installed plugins declare object types, views, collections, and
  collection sources cleanly within `PLUGIN_SDK_VERSION`, with every route reachable via
  `metab --api` and checked by `devtools/check_parity.py`.
- Give agents one self-describing CLI interface (`metab` taught by the skill) for
  reading objects, reading `ViewState`, and sending `present` intents, without requiring
  MCP or Host Mode.

## Non-Goals

- **Host Mode and process supervision.** Server registries, boot IDs, sticky ports,
  find-or-start locks, idle exit, owner-only control sockets, auth tokens, `--live`,
  `--present` confirmation round trips, and alternative desktop/IDE hosts belong to epic
  `mb-ycjx`.
- **An MCP server or secondary agent vocabulary.** The `metab` CLI, taught by
  `skills/metabrowser/SKILL.md`, is the complete agent surface.
  Any future MCP wrapper is optional and external to this design.
- **Rewriting tuned navigation surfaces as a prerequisite.** The Files tree, Git commit
  graph, Pulls panel rows, and pull-request page converge only individually, behind
  back-to-back timing pairs.
- **Replacing resource kinds or file content envelopes.** File classification
  (`[[kind]]`), `/api/file` content windows, File Diff Format v1, File Rollup Format,
  and repository cache records stay intact.
- **Publishing `/api/*` as an external stable API.** Internal wire contracts ship as one
  artifact with the server, browser shell, and built-in plugins
  ([Compatibility and Legacy Code](../../../dev-workflow.md#compatibility-and-legacy-code)).
- **Plugin-registered routers, address spaces, or navigation panels.** Plugins continue
  to register kinds, views, data hooks, table sources, and now object declarations
  ([Registration Surfaces Not Built](../../architecture/arch-plugin-system.md#registration-surfaces-not-built)).

## Background

Paths below are under `src/metabrowser/` unless they start with `docs/`, `tests/`,
`devtools/`, `apps/`, or `skills/`; `github/` abbreviates `builtin_plugins/github/`,
`folder/` abbreviates `builtin_plugins/folder/`, and `static/` is the browser shell.

### What Landed on Main

Current `main` (`5f6b81064`, CLI `0.18.0`) already ships infrastructure that simplifies
this design compared to earlier drafts:

- **Flock-free SQLite WAL catalog, hybrid blob store, and operational readiness.**
  `github/pull_catalog.py` now runs on `main` at **`CATALOG_SCHEMA = 6`** over
  `cache/local_sqlite.py` (hardened WAL) and `cache/provider_blobs.py` (Model 3
  `ProviderBlobStore`), shipped in pull requests #1126, #1127, and #1129 (`mb-vzw0`
  closed; optional Phase 4 tracked as `mb-9jfz`). It carries the `pulls_updated_number`
  index on `(updated_at DESC, number DESC)`, the `pull_status` table, all 11 tiny
  operational sidecars consolidated into `pull_ops` and `repo_ops`, `pulls_fts`, a warm
  RAM overlay, post-backfill `VACUUM`, and zero GitHub `source_alias_lock` or
  `PROCESS_HANDLES`. New Repository Pulse and Issues tables extend `catalog.sqlite3`
  starting at **`CATALOG_SCHEMA = 7+`**. `pull_status.py` (`PullStatus`, `PullChecks`),
  `pull_readiness.py` (`Readiness`), and `pull_statuses_route.py`
  (`GET /api/plugin/github/pull-statuses`) separate operational merge readiness from the
  pull-request core record.
- **Shared repository snapshots and rate-limit governor.**
  `github/repository_snapshot.py` (`SnapshotCache`, `Unwritten`, `rate_hold`,
  `publish_revision`) and `github/gh_budget.py` (`BACKGROUND_FLOOR`,
  `AUTOMATIC_CORE_PER_HOUR`, `SPECULATIVE_CORE_PER_HOUR`, `readers_own`) standardize
  offline-only `GET` and budgeted async `POST` snapshots.
- **Conditional folder views and Overview panel composition.** Manifests support
  `[[view]]` `offer`, `directory_offer`, and `before` positioning
  (`plugin_loader/manifest.py`, `_offered_folder_views` in `server.py`), already
  exercised by `agents` (`Agents`, `Sessions`) and `softschema` (`Table`).
  `folder/overview-registry.js` and `folder/overview.js` compose `Folder Overview`
  panels with `placement` and `presentation` bands, while `folder/rollup-projection.js`
  (`createFolderRollupProjectionPool`) shares cached rollups between `File Overview` and
  `Treemap`.
- **Plugin dependencies and shared table infrastructure.** `[plugin] requires` and
  `mb.plugins.load` (`plugin_loader/discovery.py`, `static/plugin-sdk.js`) handle
  on-demand inter-plugin loading.
  `table_source.py` and `builtin_plugins/table/` demonstrate one shared collection-like
  envelope and browser view across `delimited`, `structured`, `sqlite`, `fsqlite`, and
  `softschema`.
- **Native stacks, Guided Reviews, and structured diagnostics.** Native stacks live at
  `/stack/<n>` (`pull-stack` kind, `github/pull_stacks.py`). Guided reviews use
  SoftSchema `metabrowser.collection:Collection/v1`
  ([Collection Format](../../architecture/arch-collection-format.md)). `counterpart.py`
  (`GET /api/counterpart`), the structured event log (`/api/event-log*`), and the
  `agents` catalog worker (`builtin_plugins/agents/catalog.py`, with `sync=1` for
  deterministic `--api` goldens) establish clean patterns for background indexing and
  CLI parity.
- **Shared presentation primitives.** `static/view-header.js` (`view-header` on-demand
  bundle), `actorIdentity` / `actorIdentityHtml` (`static/plugin-sdk-views.js`),
  `changeLine` / `changeLineNodes` (`static/formatters.js`), and `ChangeSums`
  (`github/pull_change_sums.py`) already unify key UI fragments.
- **Existing live-write route at `/api/activity`.** `api_activity` in `server.py`
  already serves the snapshot of files currently being written (`activity_snapshot`,
  pinned by `cli-api-nav.tryscript.md` and `devtools/browser_bench.py`), and
  `/api/recent` serves the Files tab’s `Modified within` filter.
  Any new repository activity feed route must avoid colliding with either.

### Surface-Shaped Models and Spelling Drift

Despite those shared building blocks, top-level entities are still reshaped per surface:

| Entity | Separate shapes today | Key spelling drift |
| --- | --- | --- |
| **File and folder** | `FileNode` and `DirNode` (`wire_models.py`), `FsEntry` (`fs_record.py`), `/api/recent` rows (`recent.py`), compact `/api/catalog` rows (`events_route.py`), `/api/file` dict literals (`server.py`), pinned `GitPath` rows (`git/content_routes.py`), `RollupDirNode` (`wire_models.py`), Quick Search results (`static/search-controller.js`), `directory-totals-store.js` | `mtime` (seconds) vs. `mtime_ns` vs. `mtime_hash` vs. `newest_mtime_ns`; `type` means `file`/`dir` in tree rows and `text`/`folder`/`image` in envelopes; `kind` means view kind, Git ref kind, or Git object kind |
| **Commit and ref** | `GitCommit` and `GitCommitDetail` (`git/wire.py`), timeline commit items (`github/pull_timeline.py`), `diff/comparison` pages (`cli/show_cli.py`), `GitRef` (`git/wire.py`) vs. `SourceRef` (`source_routes.py`) | Commit ID spelled `id`, `oid`, `revision`, `head_revision`, and `sha`; timestamps as epoch seconds in Git wires vs. UTC ISO strings in GitHub models; two separate ref models |
| **Pull request** | `PullListRow` (`github/pull_list.py`), `PullRequest` inside `PullRecord` (`github/pull_record.py`), `PullCorePreview` (`github/served_pull.py`), search rows (`github/pull_catalog.py`), `PullStatus` / `Readiness` (`github/pull_status.py`, `pull_readiness.py`), `PullRow` (`github/pulls-panel.js`), page header (`github/pull-page.js`) | Four-valued state (`open`, `draft`, `merged`, `closed`) derived separately across `github/pull-state.js`, `pull_catalog.py`, `pulls.py`, and `cli/show_cli.py`, and hand-patched across list and page via `withListedState`; `base_ref`/`head_ref` flat on rows vs. nested `base`/`head` on records; labels as names vs. objects |
| **Change totals** | `GitCommitStats` (`git/wire.py`), diff `Totals` (`diff/format.py`), `ChangeSums` (`github/pull_change_sums.py`), per-file `GitFileChange` and `PullFileRow` | Three incompatible totals structs and differing file-status words |
| **Lists and rows** | Separate row builders in `static/app.js`, `static/git-panel.js`, `static/search-palette.js`, `github/pulls-panel.js`, and `github/pull-page.js`; three separate windowing implementations (`static/git-history-window.js`, `github/pulls-window.js`, `github/pull-files-view.js`); four keyboard implementations held together by source-text checks (`tests/test_design_vocabulary.py`) | `github/pulls-panel.js` stores painted `describeRow` text rather than pull-request objects, discarding fields wider views need, and ties list polling to the panel mount |
| **Repository standing and contributors** | Root header reads only folder totals; commit count and history span live only in `/api/git/summary` (`git/routes.py`); no contributor model, release model, or unified activity feed exists | `actor` is an identity-less name/avatar bundle with no way to link authors across commits, pull requests, and profiles |

Two existing patterns serve as direct precedents: `describeRow` / `buildRow` in
`github/pulls-panel.js` separates pure data description from DOM painting for
browserless testing, and `renderCommitSummary` in `static/git-panel.js` draws one
component at two densities (header and compact hover card).

### Architectural Rules

Every part of this design obeys existing repository invariants:

- **CLI and functional UI parity:** data semantics (membership, ordering, clumping,
  bounds, errors) belong to routes reached by `metab --api` and pinned by goldens;
  browser interaction logic runs browserlessly against production JavaScript
  ([AGENTS.md](../../../../AGENTS.md#cli-and-functional-ui-parity)).
- **Rows and stable boxes:** every row is one `<a href>` activation target on shared
  tokens; boxes are decided at first paint so late facets fill reserved slots without
  layout shift ([Rows and Disclosures](../../../design-system.md#rows-and-disclosures),
  [Regions Keep Their Boxes](../../../design-system.md#regions-keep-their-boxes)).
- **Measured bounds and loading tiers:** limits record real-browser measurements beside
  their constants ([Rendering Large Content](../../../arch-large-content-rendering.md));
  no new code enters the eager startup script path bounded by
  `devtools/check_startup_scripts.py`
  ([Asset Loading Tiers](../../architecture/arch-browser-shell.md#asset-loading-tiers)).
- **One artifact:** internal wire shapes change with all built-in readers in one commit,
  without speculative compatibility layers
  ([Compatibility and Legacy Code](../../../dev-workflow.md#compatibility-and-legacy-code)).

## Design

### Approach: Three Data Primitives

Metabrowser’s four selection layers (`address -> kind -> model -> view`) stay unchanged
for single-resource page rendering.
Beside them sits one uniform data layer built on three primitives:

```text
feeds (routes, snapshots, SSE)
  ├──► Object       {type, id} header + required summary + optional keyed whole facets
  │       └─ drawn by registered views: nav-row · wide-row (full or compact) · card · page
  ├──► Collection   {name, params, parent?} ordered, cursor-paged object references
  │       └─ one wire envelope {rows, next_after, complete, truncated, generation}
  │       └─ drawn by one list host: mb.objects.mountList (windowed or compact slice)
  └──► Projection   {name, params} read-only aggregate snapshot (KPIs, series, top-N refs)
          └─ ref-counted handle: mb.objects.projection (shared across Overview and tabs)
```

| Term | Meaning |
| --- | --- |
| **Object** | An addressable entity Metabrowser shows (`file`, `folder`, `commit`, `ref`, `contributor`, `repository`, `working-tree-changes`, `update`, `event`, `pull-request`, `pull-stack`, `issue`, `release`) |
| **Type** | A registered object schema. Distinct from a resource **kind**: one `file` type has many kinds (`markdown`, `structured`, `sqlite`, `agent-log`) |
| **Summary** | Required fields every instance of a type carries, sufficient for any row, compact slice, or header without a second request |
| **Facet** | A named, optional group of detail fields (`changes`, `readiness`, `profile`, `areas`, `refs`, `standing`), present whole or absent |
| **Reference** | `{type, id}` (with optional `parent` reference for nested items): enough to address, cache, or link to an object without copying it |
| **Collection** | An ordered, cursor-paged list of objects (homogeneous or mixed) with an opaque `generation` and freshness state |
| **Projection** | A non-paged, read-only aggregate snapshot (totals, histograms, cadence buckets, progress, and top-N object references) shared across summary and detail surfaces |
| **Shape** | A host-owned drawing contract: `nav-row`, `wide-row`, `card`, or `page` |
| **View** | A pure `describe` plus host-framed `paint` rendering one type in one shape |

Five rules govern the layer:

1. **A view receives an object and context, never a route or store.** Extending the page
   view rule to every row and card lets one view render from any collection or slice.
2. **Every row and compact slice paints from the summary.** Facets enrich reserved slots
   asynchronously without blocking first paint or shifting layout.
3. **Contracts describe objects, not compact bulk feeds.** High-volume feeds
   (`/api/tree`, `/api/catalog`, `/api/events`) keep their measured compact wire
   encodings and project into objects through one adapter each.
4. **The host owns list mechanics; the type owns row content.** Windowing, roving focus,
   disclosure, section headings, paging, and arrival offers are written once.
5. **Summary and detail surfaces share projections and collections.** Switching between
   `Overview` and `Treemap`, `Activity`, `Contributors`, or `/pulls` paints immediately
   from held store state.

### Type Vocabulary

#### Identity and Shared Header

Every object carries six header fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `type` | `string` | Canonical lowercase hyphenated type token (`pull-request`, not `pull_request`) |
| `id` | `string` | Unique identifier within `type` and the active scope |
| `href` | `string` | Canonical browser URL derived from `(type, id)` via the existing route encoders (`view_routes.py`, `static/navigation.js`, `static/pull-route.js`), or parent address plus fragment for items without their own page |
| `title` | `string` | Primary label a row or fallback view leads with (file name, commit subject, pull-request title, contributor display name, ref name) |
| `updated_at` | `string \| null` | Fixed-width UTC timestamp at second precision (`YYYY-MM-DDTHH:MM:SSZ`), or `null` when unknown (sorting older than any known time) |
| `actor` | `Actor \| null` | Optional responsible person or bot (`{name, login?, avatar_url?, contributor_id?}`) |

`type` and `id` form the store key.
Each type is scoped to its data source: the served root or revision pin for `file`,
`folder`, `commit`, `ref`, `contributor`, `repository`, and `working-tree-changes`; the
repository and signed-in `gh` reader for `pull-request`, `pull-stack`, `issue`, and
`release`. When a scope changes, the store drops that scope’s records.

Fixed-width UTC-second strings (`YYYY-MM-DDTHH:MM:SSZ`) are used across all object
wires: they sort lexicographically, cannot be confused with milliseconds or nanoseconds,
fit JSON safe ranges, and match existing GitHub models (`github/pull_record.py`). An
empty finalized folder keeps an explicit `empty: true` flag rather than overloading a
zero timestamp beside a pending `null`.

#### Shared Sub-Objects

Reusable value objects are defined once in `objects/common.py` and shared across core
and plugin types:

- **`Reference`:** `{type, id, parent?}` (`parent` is a `Reference` for nested items
  such as a `changed-file` inside `working-tree-changes` or `pull-request`).
- **`CollectionRef`:** `{name, params?, parent?}`, where `params` is a string-to-string
  mapping of filter/scope parameters excluding pagination cursors (`after`).
- **`Actor`:** `{name, login?, avatar_url?, is_bot?, contributor_id?}`. Carrying an
  optional `contributor_id` reference (`"gh:<login>"` or `"git:<short-hash>"`) lets any
  commit, pull request, release, or activity row drill straight into that person’s
  in-app Contributor Profile without duplicating profile data.
- **`ChangeTotals`:** `{files, additions, deletions, exact, statuses?, short?}` with
  nullable counts for shallow-boundary commits and unknown binary line counts,
  projecting losslessly from `ChangeSums` (`github/pull_change_sums.py`),
  `GitCommitStats` (`git/wire.py`), and File Diff Format `Totals` (`diff/format.py`),
  and feeding `mb.changeLine` directly.
- **`BranchSide`:** `{ref, sha?, repository?}` (summary carries what the list source
  holds; detail facets complete `base.sha` and `base.repository`).
- **`FolderTotals`:** `{files, bytes, unignored_files, unignored_bytes, complete}`.
- **`Label`:** `{name, color?, description?}` (summary always uses `{name}` objects so
  list rows and full records never disagree on type; full color/description arrive from
  the label snapshot or record).

#### Summary and Facets

Each type declares a required **summary** and optional, all-or-nothing **facets**. A
facet carries the revision or generation that produced it so the store replaces facets
atomically and never merges partial fields.

**Core Types (owned by `objects/` and `git/`):**

| Type | `id` and `href` | Summary (beyond header) | Optional facets |
| --- | --- | --- | --- |
| `file` | Canonical inventory path or `GitPath` wire; `/view/<id>` | `ext`, `logical_ext`, `size`, `kind?`, `gitignored`, `compressed`, `compression?`, `symlink`, and on a pin `display_path`, `mode`, `oid` | None (content stays in `/api/file`) |
| `folder` | Same path space (`""` is root); `/view/<id>` | `totals` (`FolderTotals`), `gitignored`, `empty` | `readme{path}`, `types` (leading rollup families) |
| `commit` | Full commit OID; `/commit/<id>` | `short_id`, `authored_at`, `parent_ids` | `refs`, `message{body}`, `changes` (`ChangeTotals`) |
| `ref` | Full ref name (`refs/heads/...`, `refs/tags/...`); `/view/` (pinned) or ref action target | `short_name`, `ref_kind` (`branch`, `tag`, `remote-branch`), `oid`, `is_default`, `is_head`, `linked_pulls` (optional `Reference` list from `ref_pulls.py`) | `ahead_behind{ahead, behind, base_ref}` |
| `contributor` | `"gh:<login>"` when verified via GitHub, else `"git:<short-hash>"`; `/view/?_mb_view=contributors#contributor=<id>` (canonical `/view/` until `_mb_view` lands) | `commits`, `coauthored_commits`, `share`, `first_commit_at`, `last_commit_at`, `is_bot`, `emails_count`, `sample_commit_oid`, `sparkline` (shared-axis bucket counts) | `profile{bio, company, location, website_url, html_url, followers, public_repos, created_at}`, `pulls{open, merged, closed, reviews, recent}`, `areas` (bounded top directories), `identities` (explicit merged Git author disclosures) |
| `repository` | Singleton `"root"` for the served repository; `/view/` | `default_branch`, `served_ref`, `shallow`, `shallow_since?`, `commits_default`, `commits_all`, `first_commit_at`, `last_commit_at`, `latest_commit` (`Reference`), `branches_count`, `tags_count`, `contributors_count` | `standing` (provider-supplied metadata: `name_with_owner`, `description`, `homepage_url`, `visibility`, `archived`, `fork`, `template`, `parent`, `stars`, `forks`, `watchers`, `license`, `topics`, `open_issues`, `open_pull_requests`, `default_branch_ci`, `latest_release`, `releases_count`) |
| `working-tree-changes` | Singleton `"working-tree"`; `/status` | `head{ref, sha}`, `generation`, `clean`, `truncated`, `counts{paths, staged, unstaged, untracked, conflicts}` | `changes` (`ChangeTotals`), keyed by `(head.sha, generation)` |
| `update` | `<subject.type>/<subject.id>@<since>`; subject’s `href` (with `?since=&until=` for `/status`) | `subject` (`Reference`), `since`, `until`, `open`, `counts`, `members` (bounded `Reference` list, newest first), `members_truncated` | `changes` (`ChangeTotals`) |
| `event` | `<subject.type>/<subject.id>/<kind>@<updated_at>`; subject’s `href` | `kind` (source-declared token), `subject` (`Reference`), `detail` (small kind-specific payload, such as moved ref `from`/`to` or paired `merge_commit` reference) | `changes` (`ChangeTotals`) |

**Why `repository` is a singleton companion object rather than a facet on `folder`:**
`/view/` continues to select `{type: "folder", id: ""}` as the browsed directory, so
there is no second root address space.
Keeping repository standing and Git pulse facts on `{type: "repository", id: "root"}`
(paralleling `{type: "working-tree-changes", id: "working-tree"}`) keeps `folder`
strictly about directory contents, avoids attaching repository-only optional fields to
every subfolder, lets core own Git summary facts while the GitHub plugin supplies the
`standing` facet cleanly, gives repository-wide collections (`contributors`, `refs`,
`releases`, `pulls`, `updates`) a clear `parent`, and prepares `repository` for future
repository-library listings.
[OD-2](#od-2-modeling-repository-standing-and-pulse) settles this design over the
root-folder facet alternative.

**Why `ref` unifies `GitRef` and `SourceRef`:** Today `git/wire.py` (`GitRef`) and
`source_routes.py` (`SourceRef`) model branches and tags twice.
One `ref` object serves commit ref chips, the branch/tag chooser, Active Branches in
`Activity`, and ref-move events in the activity feed.

**GitHub Plugin Types (owned by `builtin_plugins/github/`):**

| Type | `id` and `href` | Summary (beyond header) | Optional facets |
| --- | --- | --- | --- |
| `pull-request` | Number as string (`"42"`); `/pull/<id>` | `number`, `state` (normalized four-valued: `open`, `draft`, `merged`, `closed`), `created_at`, `closed_at`, `merged_at`, `base` (`BranchSide`), `head` (`BranchSide`), `labels` | `readiness` (verdict and status from `pull_status.py` and `pull_readiness.py`, keyed by `(head.sha, base.ref)`), `changes` (`ChangeTotals`), `stack{number, position, total}`, `checks`, `description{body, truncated}`, `merge{merged_by, merge_commit_sha, commits, base}` |
| `pull-stack` | Stack number as string; `/stack/<id>` | `number`, `members` (ordered `pull-request` `Reference` list), `open_count`, `base_ref`, `top_head_sha` | `changes` (`ChangeTotals` from `stack-change`), `guide{available, stale}` |
| `issue` | Issue number as string (`"42"`); `/issue/<id>` (list page at `/issues` with `?state=` as `open`, `closed`, or `all` and filter parameters) | `number`, `state` (`open` or `closed`), `state_reason` (`completed`, `not_planned`, `reopened`, or `null`), `created_at`, `closed_at`, `labels` (`Label[]`), `assignees` (`Actor[]`), `milestone` (`{number, title, due_on?}` or `null`), `comments_count`, `locked` | `description{body, truncated}`, `conversation{participants, reactions, linked_pulls (Reference[]), truncated}` (comments and timeline rendered lazily through `issue-markdown` reusing `pull_text_render.py` and `diff/markdown_projection_worker.py`) |
| `release` | Tag name (or GitHub release ID when draft); `/view/?_mb_view=activity#release=<id>` (with counterpart URL to github.com release) | `tag`, `name`, `published_at`, `prerelease`, `draft`, `latest`, `commit_oid?`, `html_url` | `notes{body, truncated}` |

**GitHub Issues surface and shared infrastructure reuse:** Full GitHub issue browsing is
phased after core Repository Pulse (Phases 4 and 5 in
[Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](../done/plan-2026-12-14-repository-pulse-and-overview.md)),
while its `issue` type (`metabrowser.github:Issue/v1`), collection, and shared UI
primitives fit natively into this data model with zero rework:

- **Main navigation tab beside `Pulls`:** On GitHub mirrors and GitHub checkouts, the
  sidebar tab order is `Files` (`F`), `Pulls` (`P`), **`Issues`**, `Commits` (`H`) (and
  future `Recent` `R`), wired through the same shell seam as `static/pulls-nav.js`
  (`static/issues-nav.js`, `static/issue-route.js`, and an `issues` part in
  `static/refresh-plan.js`).
  [OD-8](#od-8-shortcut-keys-for-issues-and-the-folder-files-view) reserves `I` globally
  for `Issues`, assigns `D` (Details) to `sqlite`/`fsqlite` `Info`, and assigns `L`
  (List) to the planned folder `Files` view.
- **Shared list and Conversation rendering:** `/issues` (`wide-row`) and the `Issues`
  sidebar panel (`nav-row`) mount directly on `mb.objects.mountList`, reusing the
  `Pulls` filter, search, and windowing patterns without readiness columns.
  Single issue pages (`/issue/<n>`, route-backed `issue` kind) reuse an extracted
  `conversation-view.js` component, `render_text` in `pull_text_render.py` (inert KPress
  Markdown via `diff/markdown_projection_worker.py`), `PullLabel`, `IssueComment`, and
  `PullRefreshStamp` from `pull_record.py`, and bidirectional `Reference` links
  (`linked_pulls` and referenced `issue` entries via `static/repository-links.js`).
- **Offline Quick Search and CLI parity:** Quick Search (`T` or `/`) searches cached
  issues alongside cached pull requests offline, and `metab --present` / `ViewState`
  intents accept `{type: "issue", id: "<n>"}` and `/issue/<n>` or `/issues` (for
  example, `metab github.com/example-org/example-repo/issues/42 --present` opens
  `/issue/42`).

**Extension Path:**

| Candidate | Owner | Promoted to top-level type when |
| --- | --- | --- |
| `changed-file` | Core / `diff` plugin | Referenced as a nested member of `working-tree-changes`, `commit`, or `pull-request` (`parent` required) |
| `comment`, `review` | `github` plugin | Individual comments or reviews are listed outside a pull request’s or issue’s Conversation tab |
| `check-run` | `github` plugin | Check runs appear in a cross-PR list outside `/pull/<n>/checks` |
| `agent-session` | `agents` plugin | `agents/sessions` adopts the collection envelope and `mountList` |

### Unified Activity Composition

Three surfaces answer “what changed recently?”: the compact **Recent Activity** digest
on `Overview`, the full period-selectable **`Activity` (`Y`)** folder tab, and the
future **`Recent` (`R`)** main navigation tab.
Rather than building competing feeds, **one server-side composer** (`updates/`) serves
all three.

#### Changes, Clumping, and Squash-Merge Pairing

Each registered source yields time-ordered **changes** `{subject, at, kind}` and
declares each `kind` as **standalone** (becomes an `event`) or **clumping** (grouped
into an `update`). Clumping runs as one pure, clock-free function on the server:

1. Standalone changes emit one `event` each.
2. Clumping changes group by `subject`: two consecutive changes join the same `update`
   when they are at most the source’s **gap** apart and lie inside the same fixed
   UTC-aligned **span** (`UPDATE_SPAN_S`).
3. An `update` takes `since` (oldest change), `until` (newest change),
   `updated_at = until`, and `id = "<subject.type>/<subject.id>@<since>"`.
4. **Squash-merge pairing:** when a pull-request `merged` event (`merge_commit_sha` or a
   matching `after` OID from GitHub `/activity`) corresponds to a commit on the default
   branch, the composer pairs them into one primary `merged` event carrying the paired
   `commit` reference in `detail.merge_commit` rather than emitting two redundant
   consecutive rows.
5. All rows sort by `(updated_at, type, id)` descending, a strict total order so cursor
   paging neither skips nor duplicates settled rows.

Three testable invariants follow from UTC-aligned spans: clumping is **local** (a cursor
resumes at the top of its span and needs no server session), **append-only** (a live
burst keeps its `since` and therefore its `id`, so `open` rows patch in place without
shifting), and **capped** (no update spans more than `UPDATE_SPAN_S`).

#### Sources and Coverage

| Source | Owner | Applicable roots | Changes supplied |
| --- | --- | --- | --- |
| `files` | Core | Plain folder (and repository working tree until `working-tree` replaces non-uncommitted files) | Clumping `file-modified` from inventory mtimes (later optionally backed by a bounded edit-history recorder) |
| `working-tree` | Core | Repository folder working tree (once Git Status ships) | Clumping uncommitted path edits under `{type: "working-tree-changes", id: "working-tree"}` |
| `commits` | Core | Any Git repository or mirror (`default` or `all` branch scope) | Standalone `commit` events (or clumped branch-push updates where paired with ref pushes) |
| `refs` | Core | Local Git repository | Standalone `ref-moved`, `branch-created`, `branch-deleted`, `tag-created` from local ref reads / reflog |
| `pull-requests` | `github` plugin (`[[collection_source]]`) | GitHub checkout or mirror | Standalone `opened`, `closed`, `merged` from `catalog.sqlite3` via the shipped `pulls_updated_number` index (zero extra API calls); `approved`/`changes-requested` and clumping pushes/comments from cached records |
| `github-activity` | `github` plugin (`[[collection_source]]`) | GitHub checkout or mirror | Conditional-ETag `repos/{o}/{r}/activity` (pushes, force-pushes, branch creations/deletions, and PR merges, directly solving mirror ref moves without a local reflog), cached `releases`, and bounded `repos/{o}/{r}/events` stored in `catalog.sqlite3` (`repo_activity`, covering tag creations and issue events until the `issues` tables ship) |
| `issues` | `github` plugin (`[[collection_source]]`) | GitHub checkout or mirror (once the Issues tables ship) | Standalone `opened`, `closed`, and `reopened` events and clumping comment updates from the `issues` tables in `catalog.sqlite3` (`CATALOG_SCHEMA = 7+`), replacing bounded `/events` for issue activity |

Every response reports `sources: [{id, state, covers_since?, reason?}]` (`ready`,
`pending`, `stale`, `failed`, `unsupported`) and `counts_by_kind`, so every surface is
explicit about partial coverage (for example, local-Git-only offline mode or GitHub’s
bounded `/events` window).

Synthetic `GET /api/updates?limit=2` answer illustrating a clumped `update` and a
squash-merge-paired `merged` `event` with `actor.contributor_id`:

```json
{
  "generation": "opaque-token",
  "complete": false,
  "truncated": false,
  "next_after": "opaque-cursor",
  "sources": [
    {"id": "commits", "state": "ready"},
    {"id": "pull-requests", "state": "ready"},
    {"id": "github-activity", "state": "ready", "covers_since": "2026-09-15T00:00:00Z"}
  ],
  "counts_by_kind": {"commit": 12, "merged": 3, "opened": 2, "release": 1},
  "rows": [
    {
      "type": "update",
      "id": "working-tree-changes/working-tree@2026-12-14T17:05:10Z",
      "href": "/status?since=2026-12-14T17:05:10Z&until=2026-12-14T17:31:42Z",
      "title": "Working tree",
      "updated_at": "2026-12-14T17:31:42Z",
      "subject": {"type": "working-tree-changes", "id": "working-tree"},
      "since": "2026-12-14T17:05:10Z",
      "until": "2026-12-14T17:31:42Z",
      "open": true,
      "counts": {"files": 4},
      "members": [
        {"type": "changed-file", "id": "src/example.py", "parent": {"type": "working-tree-changes", "id": "working-tree"}}
      ],
      "members_truncated": true
    },
    {
      "type": "event",
      "id": "pull-request/42/merged@2026-12-14T16:12:00Z",
      "href": "/pull/42",
      "title": "Add repository pulse summary",
      "updated_at": "2026-12-14T16:12:00Z",
      "actor": {"name": "Example Maintainer", "login": "example-user", "contributor_id": "gh:example-user"},
      "kind": "merged",
      "subject": {"type": "pull-request", "id": "42"},
      "detail": {
        "merge_commit": {"type": "commit", "id": "0123456789abcdef0123456789abcdef01234567"}
      }
    }
  ]
}
```

#### Route Naming and Collision Avoidance

Current `main` already mounts **`GET /api/activity`** (`api_activity` in `server.py`,
returning files actively being written) and **`GET /api/recent`** (`recent.py`, backing
the Files tab’s `Modified within` filter).
To avoid breaking either route or their goldens, this plan mounts the unified composer
at **`GET /api/updates`** (taking `window`, `scope`, `kinds`, `actor`, `sources`,
`after`, `limit`, and `sync=1` for deterministic CLI/golden reads) plus
**`GET /api/updates/item?type=&id=`** to resolve a single `update` or `event` reference.
[OD-3](#od-3-unified-activity-feed-route-name) settles this over renaming `/api/recent`.

### Contracts

#### Tiered Contract Architecture

Not every model in Metabrowser has the same durability or trust boundary.
Earlier drafts proposed SoftSchema (`pure-yaml` profile) for internal wire objects while
noting four mismatches: wire objects are ephemeral (produced and consumed by one build
in one HTTP request), travel as JSON with no YAML artifact stage, are already closed
Pydantic models, and get no maturity ladder from `plugin_loader/artifact_contracts.py`
(which accepts only `enforced`). SoftSchema’s own guide advises skipping SoftSchema when
there is no YAML artifact stage and closed validators already cover the boundary.

This plan therefore uses a **two-tier contract split**
([OD-1](#od-1-contract-form-for-wire-objects-versus-durable-artifacts)):

| Tier | Applies to | Authority | Runtime validation |
| --- | --- | --- | --- |
| **Wire object contracts** | Core and plugin object types (`file`, `folder`, `commit`, `ref`, `contributor`, `repository`, `working-tree-changes`, `update`, `event`, `pull-request`, `pull-stack`, `issue`, `release`) | Closed Pydantic v2 models (`extra="forbid"`) compiled to deterministic Draft 2020-12 JSON Schema with a SHA-256 digest and a JSON conformance corpus (matching [File Diff Format v1](../../architecture/file-diff-format/file-diff-format.md)) | **None on server responses.** Validated in unit tests, corpus checks, `metab --doctor`, `--api` goldens (before normalization), and strict browser normalizers |
| **Durable and cross-process artifact contracts** | Repository cache records (`cache/*`), Guided Reviews (`metabrowser.collection:Collection/v1`), and agent UI contracts (`metabrowser.ui:ViewState/v1`, `metabrowser.ui:Intent/v1`) | SoftSchema (`pure-yaml`) in `plugin_loader/artifact_contracts.py`, with `softschema:` headers for YAML files authored or persisted across tools and releases | Validated at every trust boundary: disk reads/writes, `POST /api/ui/viewers` and `POST /api/ui/intents` (using Pydantic on the server so no schema library loads on startup), and `--api --format yaml` / `--data` in the CLI |

Each wire object type still carries a versioned contract identifier (such as
`metabrowser.objects:Contributor/v1` or `metabrowser.github:PullRequest/v1`), packaged
schema file, digest, and positive/negative conformance corpus, so `metab --doctor`,
`--api` validation, and plugin inspection work uniformly without forcing YAML envelope
ceremony onto internal JSON rows.

#### Collection Envelope Convention

Transport envelopes around objects remain internal conventions checked by tests rather
than versioned artifact contracts:

```json
{
  "rows": [],
  "next_after": null,
  "complete": true,
  "truncated": false,
  "generation": "opaque-token"
}
```

- `rows` holds object summaries (plus any eager facets the route includes).
- `next_after` is an opaque cursor passed back as `?after=`, or `null` at the end.
- `complete` reports whether the underlying source finished scanning its universe;
  `truncated` reports whether a hard bound cut the result short.
- `generation` is an opaque string or integer compared **for equality only**, never for
  ordering.
- Routes keep any route-specific metadata beside these five keys (for example, `sources`
  and `counts_by_kind` on `/api/updates`, or `axis` and `totals` on
  `/api/git/contributors`).
- `GET /api/git/log` aligns by renaming `commits` and `cursor` to `rows` and
  `next_after` (and `?cursor=` to `?after=`) in one commit with its readers and goldens.

#### Versioning Rules

A contract identifier’s version increments on a **break**: a field removed, renamed, or
retyped. An added optional field is not a break.
Changes that widen an entry or reference to an additional shape or relax a required
field to optional within v1 are recorded explicitly for reviewer confirmation (as
applied in [Collection Format](../../architecture/arch-collection-format.md)). Because
internal contracts have one reader and one writer shipped in the same artifact, a
version is an identity and never a negotiation
([Standing Compatibility Answers](../../../dev-workflow.md#standing-compatibility-answers)).
A break in the shared header, shared sub-objects, or a core type that plugins read bumps
`PLUGIN_SDK_VERSION` alongside every built-in manifest in the same commit.

#### Validation Matrix

| Boundary | Mechanism |
| --- | --- |
| Schema drift | Test suite, `metab --doctor`, and wheel check verify each compiled JSON Schema matches its Pydantic model and digest |
| Conformance corpus | Positive cases (summary-only and each facet) and negative cases (missing summary field, unknown field, partial facet, wrong `type`) checked in `make lint-check` and `metab --doctor` |
| Producers and goldens | Producer tests exercise every projection branch; `metab --api` validates `rows` of every declared collection route **before** golden normalization, so every `--api` golden is contract evidence |
| Browser boundary | Every registered type supplies a strict `normalize` function run in `mb.objects.put` and tested browserlessly against the exact same positive and negative corpus cases |
| Server request path | Zero JSON Schema validation on outgoing HTTP responses; startup imports load neither `softschema` nor `jsonschema` (`tests/test_plugin_public_api.py`) |

### Views, Shapes, and Overview Slices

#### Closed Host-Owned Shapes

| Shape | Surface | Host frame | Draws from |
| --- | --- | --- | --- |
| `nav-row` | Navigation panels (`Files`, `Pulls`, `Issues`, `Commits`, future `Recent`) | One link; shared row height, hover, and current marks; at most two lines; optional disclosure child group | Summary |
| `wide-row` | Main-pane lists (`/pulls`, `/issues`, `Contributors`, `Activity`, folder `Files`) and compact Overview slices | One link in a responsive grid: `lead`, `title`, `meta`, `trail` slots | Summary; named facets in reserved slots |
| `card` | Timeline pages or hover previews (frame built only at its first real use) | Bordered `.page-card`: `title`, `byline`, bounded `body` | Summary; named facets in reserved slots |
| `page` | Main preview pane | Existing `[[view]]` tabs and SDK view-header frame (`static/view-header.js`) | Kind’s page views and model |

The shape set stays closed so every mixed list knows its row height, slots, and
activation contract.

#### Bounded Compact Slices in Folder Overview Panels

`Repository Pulse` on `Overview` needs bounded compact previews (**Top Contributors**
and **Recent Activity**, sized by measured constants in code) that drill directly into
`Contributors` (`C`) and `Activity` (`Y`). Rather than writing duplicate row templates
or inventing a fifth shape, `mb.objects.mountList` supports a **compact slice mode**
(`density: "compact"`, `limit`, `windowed: false`) over `wide-row` views
([OD-4](#od-4-bounded-compact-slices-in-folder-overview)):

- `describe(object, context)` receives `context.density` (`"default"` or `"compact"`),
  letting a single `wide-row` view omit wide-only columns (such as full sparklines or
  secondary branch chips) inside Overview while preserving the same link target, actor
  identity, badges, and age formatting.
- With `windowed: false`, the slice mounts its bounded rows directly inside the panel
  body without creating a second scroll owner, honoring
  [Folder Overview Is a Panel Stack](../../architecture/arch-interface-files.md#folder-overview-is-a-panel-stack).

#### Pure `describe`, Framed `paint`, and Header Fallback

```javascript
function describeContributorWideRow(contributor, context) {
  return {
    title: contributor.title,
    actor: contributor.actor,
    commits: contributor.commits,
    share: contributor.share,
    sparkline: context.density === "compact" ? null : contributor.sparkline,
    updatedAt: contributor.updated_at,
  };
}

function paintContributorWideRow(frame, description) {
  const apply = (d) => { /* fill frame.slots.{lead,title,meta,trail} */ };
  apply(description);
  return { update: apply, dispose() {} };
}

mb.objects.registerView("contributor", "wide-row", {
  describe: describeContributorWideRow,
  paint: paintContributorWideRow,
});
```

- **`describe` is pure and named.** A shared browserless runner
  (`tests/dom/object-views-session.js`) feeds every valid corpus object through
  `normalize` and `describe` and pins the output as a golden; `devtools/check_parity.py`
  credits the named function.
- **`paint` owns only the inside of `frame.slots`.** The host creates the `<a href>`,
  ARIA roles, roving tab stop, current mark, and row tokens once.
- **Header fallback.** Any type without a registered view for a shape still renders
  cleanly from `{type, title, actor, updated_at}`, and any `describe` or `paint`
  exception falls back to the header for that row with one console error per pair.
- **Collection context stays outside the object.** Position-dependent details such as
  commit graph lanes or rank indices arrive via `context.position`.

#### The Shared List Host

`mb.objects.mountList(container, options)` renders any collection in `nav-row`,
`wide-row`, or `card`:

- **Windowing:** variable-height virtualization over a spacer (generalizing
  `github/pulls-window.js`) keeping focused and current rows mounted, with short lists
  and compact Overview slices drawn unwindowed.
  Measured row estimates and overscan live beside each surface’s constants.
- **Keyboard contracts:** one Tab stop and roving focus, configured per surface:
  - **Pane lists (`activation: "enter"`):** Arrows and `J`/`K` move focus; `Enter` or
    click opens and pushes history.
  - **Navigation panels (`activation: "move"`):** matches
    [Navigational Row Collections](../../../design-system.md#navigational-row-collections),
    with `Right`/`Left` controlling disclosure rows (folders, clumped updates, changed
    files).
- **Sections, loading, and live arrival:** pure `sectionOf(object)` grouping (local day
  headings in `Activity` and `Recent`, stack groups in `/pulls`); row-shaped skeletons
  only after `--loading-state-delay`; late arrivals offered (“Show N new”) rather than
  shifting rows under the reader, except `open` updates that patch counts in place.

### Browser Data Model

One SDK namespace, `mb.objects`, in the on-demand `sdk-views` bundle
(`static/plugin-sdk-views.js`) provides read, write, projection, and list primitives:

```javascript
// Read objects, collections, and aggregate projections
mb.objects.get(ref);                             // cached object or undefined
mb.objects.subscribe(ref, listener);             // unsubscribe function
mb.objects.ensure(ref, { facets, signal });      // load missing facets; joins in-flight reads
mb.objects.collection(collectionRef);            // { ref, rows(), freshness(), more(), subscribe() }
mb.objects.projection(projectionRef);            // { ref, get(), freshness(), refresh(), subscribe(), release() }

// Register and write (owner plugin or shell)
mb.objects.registerType(type, { normalize, load });
mb.objects.registerCollection(name, openHandle);
mb.objects.registerProjection(name, openHandle);
mb.objects.put(object, { feed, generation });

// Render
mb.objects.registerView(type, shape, { describe, paint });
mb.objects.mountList(container, { collection, shape, density, limit, windowed, activation, history, sectionOf, state });
```

Key store mechanics:

- **Zero-copy adapters for files and folders.** The shell registers private adapters
  over `fileStore`, `directory-totals-store.js`, `resource-context.js`, `/api/tree`, and
  pinned revision rows, constructing `file` and `folder` objects on demand with zero
  per-file memory allocation on large trees.
- **Bounded tables and atomic facet lanes.** Commits, refs, contributors, repositories,
  pull requests, stacks, issues, releases, updates, and events use bounded per-type
  tables keyed by `id`. Merging replaces a summary on a newer `generation` of the same
  feed or a strictly later `updated_at` across feeds (generalizing `withListedState`).
  Each facet stores its own revision or generation key and replaces whole, supporting
  separate refresh cadences such as pull-request `readiness` (`pull-statuses`) and
  `changes` (`pull-files-summary`) without invalidating the core summary.
- **Unified `projection` handles.** `mb.objects.projection({ name, params })`
  generalizes `folder/rollup-projection.js` (`createFolderRollupProjectionPool`) and
  client caching over `github/repository_snapshot.py` into one ref-counted store
  ([OD-5](#od-5-formalizing-projections-in-mbobjects)):
  - Multiple surfaces (`Overview`, root `.view-header`, `Treemap`, `Activity`,
    `Contributors`, `Agents`) acquire the same projection key, share in-flight fetches,
    receive one consistent freshness vocabulary (`absent`, `pending`, `current`,
    `stale`, `refreshing`, `error`), and release on disposal.
  - When a projection response embeds top-N objects (such as `top_contributors`,
    `latest_commit`, or `latest_release` inside `/api/git/pulse` or `repo-metadata`),
    its adapter calls `mb.objects.put(...)` for each so subsequent tab switches or
    profile drill-downs paint immediately from the object store.
- **Shared Pulls collection.** `createPullsController` in `github/pulls-panel.js` shifts
  from holding painted row descriptions to holding `pull-request` objects, registers its
  collection source via `registerCollection`, moves `createRowLines` into the controller
  beside `row-readiness.js`, and stays live whenever either the Pulls panel or `/pulls`
  is mounted, gated by a back-to-back performance measurement on the Pulls tab.

### Caching, Immutability, and Async Re-Rendering

Every new surface (overviews, repository standing, contributors, releases, refs,
updates, events, and aggregate projections) reads through the unified `mb.objects`
object, collection, and projection model rather than ad-hoc per-panel caches, and
persists exclusively through Metabrowser’s standard cache infrastructure.

#### Standard Cache Infrastructure Rules

- **Local folder invariant:** browsing a local folder never initializes or touches the
  application cache
  ([Repository Cache](../../architecture/arch-repository-stores.md#cache-and-configuration-directories),
  enforced by
  `tests/test_cache_layout.py::test_local_browsing_in_process_never_calls_the_application_cache`).
  Derived Git caches for local checkouts stay strictly in memory (`git/route_memo.py`
  and bounded service LRUs, matching `git/change_size.py`).
- **Store-side derived Git caches (`repos/<store key>/`):** persisted only beside
  published bare stores (mirrors or already-attached checkout overlays), alongside
  `change-sizes/` and `github-pull-manifests/`. Entries are keyed by immutable commit
  OID or `(scope, ref_state)` and an explicit reading version so they survive
  application upgrades until the reading version bumps, discard cleanly on mismatch, and
  write atomically via `write_private_file_atomic`.
- **GitHub provider storage under `sources/<slug>/pulls/` (three-tier placement):** all
  GitHub provider caches live under `sources/<slug>/pulls/` (spelled in
  `cache/paths.py`, never loose directly under `sources/<slug>/`), leaving
  `cache/projection.py` and `cache/layout.py` untouched, scoped to
  `reader = "gh:<login>"`, governed by `gh_budget.py`, `rate_hold`, and `Unwritten`, and
  wiped automatically by `POST /api/plugin/github/cache-clear` (`clear_pulls` in
  `pull_record.py`). Rather than adding flat JSON snapshots, a separate issues SQLite
  database, or thousands of tiny `<n>.refresh.json` sidecar files, provider persistence
  follows the three-tier placement rules from
  [Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
  (Phases 1–3 already live on `main` at `5f6b81064` in pull requests #1126, #1127, and
  #1129; `mb-vzw0` closed, optional Phase 4 tracked as `mb-9jfz`):
  - **Tier 0 — Flat atomic JSON (`<= 512 KiB` to `1 MiB`, `<= ~1,000` rows):** small
    bounded configs and isolated whole-set records written atomically (`tmp`, `fsync`,
    `os.replace`).
  - **Tier 1 — Unified local SQLite WAL store (`cache/local_sqlite.py` and one
    per-source `sources/<slug>/pulls/catalog.sqlite3`, already live on `main` at
    `CATALOG_SCHEMA = 6` and extended at `CATALOG_SCHEMA = 7+`):** hardened WAL profile
    (`journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`,
    `temp_store=MEMORY`, `cache_size=-4096`, `wal_autocheckpoint=1000` gated on
    `library_version() >= (3, 51, 3)`, `isolation_level=None` with `BEGIN IMMEDIATE` and
    jittered `SQLITE_BUSY` retry, warm RAM overlay, and post-backfill `VACUUM` above
    5,000 rows to reclaim descending-insert B-tree split bloat).
    On `main`, `catalog.sqlite3` (`CATALOG_SCHEMA = 6`) already holds pull requests
    (`checkpoint`, `pulls`, `pulls_fts`, `pull_status`) and **all 11 tiny `< 2–4 KiB`
    operational sidecars consolidated into `pull_ops` and `repo_ops`** (refresh stamps,
    timings, probes, scan stamps, and snapshot pointers, eliminating APFS block waste
    while staying decoupled from `checkpoint.revision`). Starting at
    **`CATALOG_SCHEMA = 7+`**, the same WAL database extends cleanly with Repository
    Pulse tables (`repo_metadata`, append-only
    `commit_attributions(oid PK, login, email_hash)`,
    `contributor_profiles(login PK, ...)`, `repo_activity`) and phased Issues
    (`issue_checkpoint`, `issues`, `issues_fts`, `issue_refresh_stamps`), enabling
    unified `#N` and FTS5 Quick Search and direct SQL joins across contributors, pull
    requests, and issues with zero duplicated catalog code.
    All SQLite reads, writes, and provider metadata updates use **zero `flock`
    (`source_alias_lock`) and zero `PROCESS_HANDLES`**, relying instead on a
    per-`(home, slug)` long-lived connection pool with FD-free per-call `home.py`
    privacy verification (`os.stat(..., dir_fd=..., follow_symlinks=False)` and macOS
    `acl_get_link_np`), which eliminates both the Unix `fcntl` close-drops-lock hazard
    and reader-blocks-writer `database is locked` contention across concurrent servers,
    windows, and CLI processes.
  - **Tier 2 — Plain per-entity blob files (`>= 4–16 KiB`) via `ProviderBlobStore`
    (`cache/provider_blobs.py`, Model 3 write-ahead blob, pointer-last, live on
    `main`):** large payloads (`<n>.json`, `<n>.files.json`, `<n>.checks.json`,
    `<n>.core.json`, `<n>.timeline.json`, `issue-<n>.json`, `stacks.json`,
    `labels.json`, and heavy release notes) stay plain files on disk for faster blob
    reads, lower write amplification, and zero migration across mixed `v2` and `v3`
    records. Writers publish lock-free to unique or revision-named atomic files and
    commit the pointer via CAS inside a SQLite `BEGIN IMMEDIATE` transaction (having
    superseded `source_alias_lock` in `repository_snapshot.py` and `pull_record.py`).
- **Honest `flock` boundary and network-mount relocation:** core Git-cache locks
  (`store_fetch_lock`, `staging_entry_lock`, `use.lock` under `f04`, and core hierarchy
  locks) **keep kernel `flock`** because `git fetch` and `git clone` child processes
  inherit lock file descriptors and `use.lock` requires `O_RDONLY` with `LOCK_SH` on
  read-only cache roots.
  Cloud-agent NFS `$HOME` fragility is solved orthogonally via fast OS mount-locality
  detection (`statfs` `MNT_LOCAL` on macOS and `/proc/self/mountinfo` on Linux) that
  auto-relocates disposable caches onto local `0700` temp or runtime storage, paired
  with `DirLock` on `~/.config/metabrowser/`.
- **HTTP validators:** every route builds entity tags exclusively through
  `http_caching.build_scoped_etag`
  ([Validators and Caching](../../architecture/arch-server-and-content.md#validators-and-caching),
  enforced by `tests/test_http_caching.py::test_no_module_builds_its_own_validator`),
  sending `etag_headers` (`Cache-Control: no-cache`) for mutable endpoints and
  `immutable_headers` only for OID- or content-immutable addresses.

#### Four-Tier Immutability and Mutability Taxonomy

Each object, facet, collection, and projection sits in one of four caching tiers,
matching the `repos/` versus `sources/` split in
[Repository Cache](../../architecture/arch-repository-stores.md#layout) and the
`change-sizes/` and `file_ages` precedents in
[Git](../../architecture/arch-git.md#answers-kept-under-the-refs-state):

| Tier | Entities and facets | Backing and invalidation |
| --- | --- | --- |
| **Tier A: Inherently immutable** (content- or OID-addressed) | Git `commit` headers and diffs, `change-sizes/`, pinned-revision trees and `file_ages`, prepared comparison manifests, per-commit header facts, verified `commit_oid -> gh_login` attribution entries, and content-keyed inert Markdown renders (`pull_text_render.py`) and unchanged comment bodies | Computed or fetched once and cached indefinitely under their content or OID key (`repos/<store key>/` for bare stores, append-only `commit_attributions` inside `catalog.sqlite3` for GitHub sources, memory for local checkouts; `immutable_headers` on OID-pinned routes) |
| **Tier B: Incrementally immutable historical aggregates** (keyed by `(scope, ref_state)`) | `repository` Git pulse totals, cadence histograms, `contributor` commit tallies and shared-axis sparklines, and bounded window churn | Strictly deterministic for a given `ref_state`; fast-forward ref moves update additively over `old_tip..new_tip` (falling back to a full walk on non-ancestor moves), memoized in `git/route_memo.py` and optionally persisted under `repos/<store key>/pulse-cache/` for bare stores |
| **Tier C: Periodically mutable provider snapshots** | `repository` `standing` (`repo_metadata`), `contributor` `profile` (`contributor_profiles`), `release`, `pull-request` records, catalog, and `readiness`, `pull-stack`, `issue` records (`issue-<n>.json`) and `issues` catalog tables, `labels`, and GitHub `/activity` and `/events` (`repo_activity`) | Stored under `sources/<slug>/pulls/` in unified flock-free WAL `catalog.sqlite3` (already live on `main` at `CATALOG_SCHEMA = 6` via `cache/local_sqlite.py` with `pull_ops`, `repo_ops`, and `pulls_fts`; extended at `CATALOG_SCHEMA = 7+` for Repository Pulse and Issues) for indexed rows and `< 2–4 KiB` operational metadata, paired with `ProviderBlobStore` (`cache/provider_blobs.py`) plain per-entity files (`<n>.json`, `issue-<n>.json`, `stacks.json`, `labels.json`, heavy release notes) committed pointer-last via `BEGIN IMMEDIATE` CAS; content-derived `revision` (SHA-256 of canonical payload excluding `fetched_at` and upstream ETags, matching `record_revision` in `pull_record.py`), TTLs, `rate_hold`, and conditional `If-None-Match` (`304` spends zero rate-limit points and leaves `revision` unchanged); unchanged closed issues are vouched fresh by `catalog.sqlite3` `issues` tables (matching `pull_freshness.record_freshness`) |
| **Tier D: Live working-tree state** | `file`, `folder`, directory totals, folder rollups, and `working-tree-changes` | Driven by `InventoryProvider` version, `/api/events` SSE deltas, and retained single-flight bodies (`_ROLLUP_BODY_CACHE`) |

#### Universal Cache-First, Idempotent-Update, Seamless Async Re-Render Loop

Every object, collection, and projection follows one three-step read-and-refresh loop
that extends `Drawn From Disk` (`tests/test_github_drawn_from_disk.py`) across the
entire model:

1. **Offline, lock-free, zero-side-effect `GET`:** every `GET` route reads only disk
   caches, local Git stores, or memory and never blocks on `gh`, `flock`, or unbounded
   walks. SQLite reads follow the four-case zero-side-effect `GET` WAL matrix (preserving
   `tests/golden/cli-cache-readonly-miss.txt` and never mutating disk on `GET`): reuse
   the active server connection if open; open `?mode=ro&immutable=1` with pre- and
   post-read `stat` verification when quiescent (no `-wal` frames); open `?mode=ro` when
   live `-wal` and `-shm` exist; or fall back to a bounded private `$TMPDIR` copy if a
   crashed `-wal` lacks `-shm` on a read-only directory.
   Missing or warming state returns explicit typed readiness (`absent`, `pending`,
   `indexing`), never zero-filled placeholders
   ([Placeholders Are Not Measurements](../../architecture/arch-live-delivery.md#placeholders-are-not-measurements)).
2. **Single-flight, idempotent `POST` refresh:** refreshes join one `RefreshCoordinator`
   job, execute network and long-running Git work outside core hierarchy locks
   (`require_no_hierarchy_locks`), write large blobs lock-free to unique or
   revision-named atomic files, and publish metadata and blob pointers atomically inside
   a flock-free SQLite `BEGIN IMMEDIATE` CAS transaction (`publish_revision` and
   `ProviderBlobStore`, with zero GitHub `source_alias_lock` or `PROCESS_HANDLES`).
   Repeating a refresh when upstream data has not changed preserves the identical
   content-derived `revision` and `generation`, returning `304` and triggering zero
   client repaints. Failures preserve the last-known-good snapshot via `record_failure`
   and `Unwritten`.
3. **Seamless in-place async re-render:** `mb.objects` paints first from cached store
   state, scopes revision-dependent entries to the active pin generation
   (`SourcePinGuard` and `409 pin_changed`,
   [Switching the Pin and the Pin Guard](../../architecture/arch-source-sessions-and-pins.md#switching-the-pin-and-the-pin-guard))
   while keeping `(source_slug, reader)` provider snapshots across pin switches, and
   registers refreshable projections and collections with the shell’s single navigation
   Refresh (`static/refresh-plan.js`, with no duplicate per-page Refresh buttons per
   [Refresh, Retry, and Reload Page](../../../design-system.md#refresh-retry-and-reload-page)).
   When a newer `generation` or facet arrives, mounted views patch in place via
   `update(next)`, preserving scroll position, focus, open disclosures, reserved box
   heights in line units and struts
   ([Regions Keep Their Boxes](../../../design-system.md#regions-keep-their-boxes)), and
   unchanged avatar `<img>` nodes
   ([A Repaint Keeps Its Images](../../../design-system.md#a-repaint-keeps-its-images)).
   Clock-triggered background refreshes stay quiet
   ([Refreshing Content](../../../design-system.md#refreshing-content), never claiming
   cached data “may be out of date”) and use `mb.createLoadingProgress` only past the
   quiet period.

### Plugin Authoring Surface

Plugins keep a clean three-part separation: **structure in `manifest.toml`**, **data and
compiled schemas in Python**, and **pure functions (`normalize`, `describe`, `paint`) in
JavaScript**. Nothing is declared twice.

```toml
[[object_type]]
id = "release"
contract = "metabrowser.github:Release/v1"
schema = "release-v1.schema.json"
corpus = "release-conformance.json"
model = "metabrowser.builtin_plugins.github.objects:ReleaseObject"
route = "release"            # optional: GET data_hook for ?id=&facets=
batch_route = "releases"     # optional: GET data_hook for ?ids=&facets=
facets = ["notes"]

[[object_view]]
type = "release"
shape = "wide-row"
facets = []

[[collection]]
name = "releases"
members = ["release"]
route = "releases"
params = ["prerelease"]
parent = "repository"

[[collection_source]]
collection = "updates"
type = "pull-request"
route = "activity-source"
kinds = { opened = "standalone", closed = "standalone", merged = "standalone", comment = "clumping", push = "clumping" }
```

- **Default loaders and collections.** When a manifest declares `route` (and optional
  `batch_route`) on `[[object_type]]` or `route` on `[[collection]]`, the browser store
  reads it automatically using the collection envelope convention.
  A plugin writes `registerCollection` or custom `load` only when it owns custom
  caching/polling logic (as the Pulls panel does).
- **Operator-directory plugins** (JavaScript-only) may declare `[[object_view]]` (to
  render existing core or plugin types) and `[[view.part]]`, while route-backed blocks
  (`[[object_type]]`, `[[collection]]`, `[[collection_source]]`) remain restricted to
  built-in and installed Python plugins.
- **Type-indexed lazy loading.** Today the shell indexes plugin assets by resource kind,
  and plugins declare static dependencies via `[plugin] requires` and `mb.plugins.load`.
  Because a mixed list (like `Activity` or `Recent`) cannot hardcode every member
  plugin’s name, the server also indexes plugin assets by declared `object_type` and
  `object_view` types so `mountList` loads the plugins needed for a collection’s
  `members` before first paint.
- **File-backed plugin types.** When a plugin object is also a file (such as
  `agent-session`), `/view/<path>` stays `{type: "file", id: "<path>"}` with
  `pane.kind: "agent-log"` so address parsing never changes with installed plugins;
  `page_kind` links the type to its kind in `/api/object-types`.
- **Diagnostics and SDK gate.** Load-time validation checks identifiers, duplicate
  owners, declared routes, and declared facets without importing schema libraries.
  `metab --doctor` verifies compiled schemas, digests, corpus cases, and model drift.
  `tests/test_plugin_e2e_render.py` verifies every manifest `[[object_type]]` and
  `[[object_view]]` has a matching JS registration.
  Adding these manifest blocks and `mb.objects` methods is additive and does not bump
  `PLUGIN_SDK_VERSION` under current exact-match rules (or takes a patch entry if caret
  versioning from [Plugin Sources](plan-2026-11-12-plugin-sources.md) lands first).

### View State and Agent Control

View State models **what a running tab shows**, built directly on the object model’s
`Reference`, `CollectionRef`, `Shape`, `generation`, and collection envelope.
Because Host Mode is decoupled, the contract stays small and self-contained.

#### The `ViewState` and `Intent` Contracts

Two SoftSchema contracts form the `metabrowser.ui` family (`ui/`, schemas under
`data/ui-format/`): `metabrowser.ui:ViewState/v1` (envelope `view_state`) and
`metabrowser.ui:Intent/v1` (envelope `intent`).

```yaml
softschema:
  contract: metabrowser.ui:ViewState/v1
  envelope: view_state
  status: enforced
view_state:
  viewer: t-4f2a
  generation: 42
  attention: focused                    # focused | visible | hidden (does not move generation)
  served: {revision: working-tree, ref: null}
  address: /pull/42/files/src/example.py
  object: {type: pull-request, id: "42"}
  nav: {tab: pulls, current: {type: pull-request, id: "42"}}
  pane: {kind: pull-request, view: pull-request, views: [pull-request], status: ready}
```

An `Intent` posted to `POST /api/ui/intents`:

```yaml
softschema:
  contract: metabrowser.ui:Intent/v1
  envelope: intent
  status: enforced
intent:
  viewer: t-4f2a
  present: {object: {type: pull-request, id: "43"}}
  if_generation: 42
```

- **Summary (always published, small and bounded):** `viewer` (per-tab ID in
  `sessionStorage`, surviving full reloads; server reassigns duplicates), `generation`
  (server-assigned opaque token, compared for equality only), `attention`, `served`,
  `address`, `object` (null on list addresses like `/pulls`), `nav{tab, current}`, and
  `pane{kind, view, views, status}` (`loading`, `ready`, `idle`, `not_found`, `failed`,
  distinguishing HTTP 404 from other failures and accepting status from external pane
  owners such as commits and pull requests).
- **Optional surface facets (added incrementally, requested via `?facets=`):**
  `nav.list` and `pane.list` (published automatically by `mountList`:
  `{collection, shape, focused, expanded, closed_sections, window, truncated}`),
  `pane.inner` (nested reference such as a selected changed file), `pane.parts`
  (declared via `[[view.part]]` and `mb.ui`), `overlay`, `display`, and `commands`.
- **No content, pixels, or typed text.** A view state holds references only; agents read
  object data through the object’s own route in-process via `metab ROOT --api`.
- **Page is authority; server holds latest in memory.** Deferred `static/ui-state.js`
  computes fields via pure `describe` functions and publishes debounced snapshots to
  `POST /api/ui/viewers` (one request in flight, newest wins).
  No server-side persistence is added; a host shell that restores sessions reads
  `/api/ui/viewers`.

#### Routes and the `present` Intent

| Route | Behavior |
| --- | --- |
| `GET /api/ui/viewers` | Collection envelope of connected viewers, most recently attended first (`rows[0]` is default) |
| `POST /api/ui/viewers` | Page publishes its latest `ViewState` (validated by Pydantic, bounded by measured `MAX_VIEW_STATE_BYTES` and `MAX_VIEWERS`; returns assigned `generation`; refuses `invalid`, `too_large`, `control_off`) |
| `GET /api/ui/viewer` | Single `ViewState` record for `rows[0]` or `?viewer=<id>` (`no_viewer` when none); optional bounded `since=<gen>&wait=<secs>` long-poll for following a reader |
| `POST /api/ui/intents` | Posts an `Intent` carrying one verb, `present` with either `object` or `address` (later slices add `pane.view`, `nav.tab`, list params, and `pane.parts`), optional `viewer`, and optional `if_generation` (which **must** name `viewer` or is refused as `invalid`) |

The server relays intents to the target tab over its existing SSE connection,
`/api/events?viewer=<id>` (served with `ui` events alone on pinned revisions where the
filesystem watcher is absent, avoiding a second connection per tab).
The page applies an intent through the same navigation openers a reader click uses,
pushes one history entry so Back undoes it, announces a subtle notice, and publishes the
settled `ViewState` naming the intent ID.

Intent outcome envelope (internal):
`{intent, status, code?, status_route?, view_state}`, where `status` is `applied`,
`offered`, `cancelled` (reader input always wins), `pending` (bounded wait expired;
caller checks `status_route`), or `refused` (server codes: `invalid`, `control_off`,
`not_an_address`, `unsupported_field`, `unknown_viewer`, `no_viewer`; page codes: `busy`
when a modal is open, `stale` when `if_generation` does not match or an unpublished
local change occurred).

#### CLI-Complete Agent Surface, Self-Description, and Trust

- **One agent surface:** `metab` taught by `skills/metabrowser/SKILL.md` is the complete
  agent interface. Adding `--server URL` (loopback origins only, zero redirects) to
  `metab --api` lets an agent reach a running server it started (or whose URL it knows)
  without inventing new CLI verbs.
  `--format yaml` prints single SoftSchema contract records with their `softschema:`
  header, and `--data FILE` validates a YAML artifact before posting JSON.
- **Self-describing without external docs:** `metab --help` includes a concise agent
  task summary; `GET /api/routes` annotates routes that accept or return a contract with
  its contract ID; `GET /api/contracts` and `GET /api/contract?id=` serve registered
  schemas and digests without importing validators; and `GET /api/object-types` lists
  every type’s object route and supported shapes.
- **Trust and consent:**
  - `POST /api/ui/intents` requires `Content-Type: application/json` and same-origin
    proof, blocking sandboxed previews, forms, and images.
  - One `control` setting (`--ui-control apply|offer|off`, held outside `Capabilities`)
    governs writes. When unset, its default is computed per request from whether the
    server binds loopback outside a remote session and the peer is loopback with no
    proxy, **never** coupled to `--untrusted`, which governs browsed content rather than
    caller locality.
  - Intents accept only registered object references or parsed addresses of the served
    root (never external URLs, `/raw`, or `/api`).
  - An applied intent opens HTML files on `Source`, never `Preview`, so a steered agent
    cannot trigger file-owned scripts; an offered intent opens the default view once the
    reader explicitly accepts.
  - Skill sandbox guidance remains narrow (per-route commands, never broad
    `metab --api`).
- **Clean seam for Host Mode (`mb-ycjx`):** When Host Mode later ships live-server
  discovery (`--live`), sticky ports, owner-only control sockets, per-launch auth
  tokens, and confirmed `metab --present`, it transports these exact `ViewState` and
  `Intent` records over its socket with zero changes to their schemas or semantics.

### Routes, CLI Parity, and Performance

#### Routes Owned by Each Layer

No generic `/api/objects/<type>/<id>` dispatcher is added; each owning layer serves its
objects through its own routes, discoverable via `GET /api/object-types`:

| Route | Owner | Role |
| --- | --- | --- |
| `GET /api/object-types`, `GET /api/contracts`, `GET /api/contract` | Core | Type registry (contracts, digests, routes, views, collections) and packaged schema reads without loading validators |
| `GET /api/tree`, `GET /api/recent`, `GET /api/file` | Core | Keep compact encodings; adapted into `file` and `folder` objects in the browser |
| `GET /api/git/log`, `GET /api/git/commit/<rev>`, `GET /api/git/refs`, `GET /api/source/refs` | Core | Conform `log` to `{rows, next_after}` and UTC timestamps; unify `ref` objects |
| `GET /api/git/pulse`, `GET /api/git/contributors`, `GET /api/git/contributor` | Core | Repository Git pulse projection and `contributor` collection/detail (Repository Pulse) |
| `GET /api/git/working-tree` | Core | Singleton `working-tree-changes` object (paired with Git Status `/api/git/status`) |
| `GET /api/updates`, `GET /api/updates/item` | Core | Unified server-composed mixed `update` and `event` collection and single-item lookup |
| `GET /api/plugin/github/pulls`, `POST pulls-refresh`, `GET pull`, `GET pull-statuses`, `GET stack`, `GET repo-metadata`, `GET contributors`, `GET activity`, and later `GET issues`, `POST issues-refresh`, `GET issue`, `POST issue-refresh`, `GET issue-markdown` | `github` plugin | Conform `pulls` rows to `pull-request` summaries; expose `readiness`, `standing`, `release`, `pull-stack`, GitHub activity source, and phased offline-`GET` / async-`POST` `issue` routes (all classified in `tests/test_github_route_table.py` and `tests/test_github_drawn_from_disk.py`) |
| `GET`/`POST /api/ui/viewers`, `GET /api/ui/viewer`, `POST /api/ui/intents` | Core (`ui/`) | View state registry and `present` intent relay |

#### CLI and Parity Enforcement

- `metab --show ADDRESS` adds `object: <type> <id>` and `shapes: <list>` lines (and
  splits `#` fragments cleanly so line anchors join agreement tests).
- `metab --api` validates `rows` against the declared schema for every registered
  collection route before golden normalization.
- `devtools/check_parity.py` checks that every top-level type with a page appears in a
  `--show` golden (or a validated `--api` collection golden for parent-addressed types),
  every registered `[[object_view]]` runs its named `describe` function in a browserless
  session, and every modeled View State surface runs its `describe` function.

#### Performance and Loading Tiers

| Asset | Tier | Rationale |
| --- | --- | --- |
| `static/object-store.js` (`mb.objects` store, adapters, `projection` handles) | On demand, inside `sdk-views` (`static/plugin-sdk-views.js`) | Zero eager bytes; already loaded before any view or plugin code runs |
| `static/object-list.js` (`mb.objects.mountList` host) | On demand, prefetched via `mb.whenIdle` once a list-owning surface mounts | Paid only on pages that mount a list; instant from memory on `/pulls`, `Activity`, `Contributors` |
| `static/ui-state.js` (View State publisher and `present` applier) | Deferred with `shell-tools` | Never blocks first paint or clicks; one in-flight debounced publish per settled change |
| `objects/` and `ui/` Python modules | Lazy schema imports | Importing `metabrowser` or serving HTTP loads neither `softschema` nor `jsonschema` |

### Architecture and Design Documentation Alignment

This specification is verified against
[Metabrowser Concepts](../../../metabrowser-concepts.md),
[Metabrowser System Design](../../../metabrowser-system-design.md),
[Metabrowser Technical Architecture](../../../metabrowser-architecture.md),
[Design System](../../../design-system.md), and the subsystem documents under
`docs/project/architecture/`. In keeping with
[Architecture Documents](../../../dev-workflow.md#architecture-documents), `arch-*.md`
documents continue to describe only what is implemented on `main` and are never edited
ahead of implementation.
Each phase updates its exact documentation set in the pull request that ships the
behavior:

| Phase | Architecture and design documents updated when shipped |
| --- | --- |
| **Phase 1** (Primitives, `mb.objects`, `mountList`, `/pulls`) | New `docs/project/architecture/arch-object-model.md`, `arch-views-models-routes.md`, `arch-parity-registry.md`, `arch-browser-shell.md`, `arch-plugin-github.md`, `arch-server-and-content.md`, `arch-source-sessions-and-pins.md`, and `docs/design-system.md` (pane-list keyboard contract, object view frames, and single `refresh-plan.js` registration) |
| **Phase 2** (Core types, `updates/`, Repository Pulse convergence) | `arch-object-model.md`, `arch-git.md` (pulse/contributor caches and `git/log` envelope), `arch-repository-stores.md` (`repos/<store key>/pulse-cache/`, unified flock-free WAL `sources/<slug>/pulls/catalog.sqlite3`, `ProviderBlobStore`, and the core-`flock` versus flock-free provider boundary), `arch-plugin-github.md`, `arch-live-delivery.md` (`recent.change` / readiness semantics), `arch-interface-files.md` (`Overview` compact slices and `Files` tab), `arch-views-models-routes.md`, `arch-parity-registry.md`, `docs/metabrowser-concepts.md`, and `docs/metabrowser-architecture.md` |
| **Phase 3** (Manifest declarations and registry) | `arch-object-model.md` (contract and declaration tables with checks), `arch-plugin-system.md`, `arch-views-models-routes.md`, `arch-parity-registry.md`, and `docs/plugin-sdk-reference.md` |
| **Phase 4** (View State and Agent Control) | New `docs/project/architecture/arch-view-model.md` (checked contract table), `arch-live-delivery.md` (`?viewer=` on `/api/events`), `arch-views-models-routes.md`, `arch-parity-registry.md`, `docs/design-system.md` (applied-intent reveal and notice), `docs/guide-working-with-agents.md`, and `skills/metabrowser/SKILL.md` |

## Key Decisions

### Settled Foundations (From 2026-11-18 Walkthrough)

These core decisions were reviewed and settled by the maintainer on 2026-11-18 and are
preserved unchanged in this redesign:

| Area | Settled rule |
| --- | --- |
| **Standing of contracts** | Internal and versioned with the artifact; no external wire stability promise until an external plugin consumes them |
| **Collection envelope** | Internal convention `{rows, next_after, complete, truncated, generation}` with opaque `?after=` cursor and equality-only `generation` |
| **Types versus kinds** | Two registries: `type` owns object data and summary shapes; `kind` owns file classification and `page` views |
| **Identity and header** | `{type, id}` with derived `href`; literal shared header (`type`, `id`, `href`, `title`, `updated_at`, `actor?`); canonical lowercase hyphenated type tokens (`pull-request`) |
| **Summary and whole facets** | One model per type with required summary and optional all-or-nothing keyed facets |
| **Timestamps** | Fixed-width UTC strings at second precision (`YYYY-MM-DDTHH:MM:SSZ`) |
| **Ownership and normalization** | Core owns files, folders, commits, refs, working-tree, and activity items; `github` plugin owns pull requests, stacks, issues, and releases; contracts carry normalized Metabrowser semantics (one four-valued PR `state`) |
| **Views and store** | Closed host shape set (`card` frame built at first real use); host frame, pure named `describe`, `paint`, SDK view-header frame, and header fallback; one `mb.objects` interface backed by adapters for files and folders and tables for other types; owning layers keep their routes; zero server-response runtime validation |
| **List keyboard and convergence** | Pane lists use Arrows/`J`/`K` to focus and `Enter` to open (pushing history); existing tuned surfaces converge only individually behind measured timing pairs |
| **Activity clumping** | Server-side composition of `update` and `event` items using pure UTC-aligned spans and per-source gaps |
| **Plugin structure** | Manifest declares structure (`[[object_type]]`, `[[object_view]]`, `[[collection]]`, `[[collection_source]]`); default route-backed loaders; type-indexed lazy plugin loading; packaged schema is the single validation authority |
| **View State and Agent Control** | Page publishes latest state in memory on server (no persistence); per-tab `viewer` in `sessionStorage`; one verb `present` over existing `/api/events?viewer=`; `if_generation` requires `viewer`; `control` defaults from caller locality (not `--untrusted`); the CLI and skill are the complete agent surface (MCP out of scope) |

### Settled Decisions (2026-12-19)

All eight decisions introduced by this redesign are settled as **Option A** (with `OD-7`
confirming **Track Order A** and `OD-8` assigning `I` globally to `Issues`, `D` to
`sqlite`/`fsqlite` `Info`, and `L` to folder `Files`).

#### OD-1: Contract Form for Wire Objects Versus Durable Artifacts

**Settled: A.**

- **A. (Chosen) Tiered contracts:** Pydantic v2 models, compiled Draft 2020-12 JSON
  Schema, conformance corpus, and strict JS normalizers for ephemeral JSON wire objects
  (matching File Diff Format v1); SoftSchema (`pure-yaml`) reserved for durable and
  cross-process YAML artifacts (`cache/*`, `Collection/v1`, `ViewState/v1`,
  `Intent/v1`). Removes all four SoftSchema mismatches on internal JSON rows while
  preserving SoftSchema where YAML artifacts actually cross boundaries.
- **B. (Not chosen) SoftSchema everywhere** (including every ephemeral wire object, as
  pull request `#570` chose on 2026-11-18). Keeps one `artifact_contracts.py` registry
  at the cost of `pure-yaml` envelope ceremony on JSON-only wire rows.

#### OD-2: Modeling Repository Standing and Pulse

**Settled: A.**

- **A. (Chosen) Singleton `{type: "repository", id: "root"}` companion object** with
  core Git pulse summary and a provider-supplied `standing` facet (stars, forks,
  watchers, visibility, license, topics, latest release, default-branch CI). Keeps
  `folder` strictly about directory entries, keeps `/view/` selecting
  `{type: "folder", id: ""}`, provides a clean `parent` for repository-wide collections,
  and scales to multi-repository library listings.
- **B. (Not chosen) Optional `repository` facet on the root `folder` (`id: ""`).** One
  fewer type, but couples repository and provider metadata onto every directory model.

#### OD-3: Unified Activity Feed Route Name

`main` already serves live file-write snapshots at `GET /api/activity` (`api_activity`
in `server.py`) and the Files `Modified within` filter at `GET /api/recent`.

**Settled: A.**

- **A. (Chosen) Mount the unified composer at `GET /api/updates`** (and
  `GET /api/updates/item`). Zero collision with `/api/activity`, zero breaking rename of
  `/api/recent` and its goldens, and a neutral route name serving `Overview`, `Activity`
  (`Y`), and future `Recent` (`R`).
- **B. (Not chosen) Rename `/api/recent` to `/api/recent-files` now and mount the
  composer at `GET /api/recent`** (pull request `#570`’s `RT-6 A`). Ties the route name
  to the `Recent` tab before it ships and forces immediate golden churn.

#### OD-4: Bounded Compact Slices in Folder Overview

**Settled: A.**

- **A. (Chosen) Keep the closed four-shape set and add `density: "compact"` plus
  `windowed: false` to `mountList` on `wide-row`.** Top Contributors and Recent Activity
  in `Repository Pulse` reuse the exact `wide-row` views of `Contributors` and
  `Activity` with zero extra view registrations.
- **B. (Not chosen) Add a fifth `summary-row` shape** to the host shape contract.
  Separates compact slots explicitly, but forces every Overview-eligible type to
  register another view.

#### OD-5: Formalizing Projections in `mb.objects`

**Settled: A.**

- **A. (Chosen) Add `mb.objects.projection(ref)` as a first-class ref-counted handle**
  beside `collection(ref)`, generalizing `folder/rollup-projection.js` and client
  caching over `github/repository_snapshot.py`, and automatically seeding embedded top-N
  objects into the object store.
- **B. (Not chosen) Keep projections plugin-local** (`folder/rollup-projection.js`,
  `folder/pulse-store.js`, `agents` home cache) and restrict `mb.objects` to single
  objects and paged lists.
  Smaller SDK surface, at the cost of each summary-to-detail pair rebuilding
  ref-counting, freshness states, and scope invalidation.

#### OD-6: Target-Token Alignment in `--present` and the macOS App

**Settled: A.**

- **A. (Chosen) Align `PresentKind` (`cli/present.py`) and `SelectionKind`
  (`cache/urls.py`) to `pull-request`, `folder`, `file`, `commit`, and (when Issues
  ships) `issue` in Phase 1** (with a dedicated field distinguishing a repository root
  from a named tree, and the macOS app contract updated in the same commit with a CLI
  minor release floor).
  `ViewState` and `present` intents cover `{type: "issue", id: "<n>"}` and `/issue/<n>`
  or `/issues` through the same vocabulary.
- **B. (Not chosen) Defer the `--present` and app rename** until `ViewState` (Phase 4)
  or Host Mode needs the tokens to match across boundaries, avoiding an early desktop
  floor bump.

#### OD-7: First Implementation Slice and Alignment With Repository Pulse

**Settled: A (Track Order A).**

- **A. (Chosen — Track Order A) Ship the shared primitives, `mb.objects` store and
  projection handle, `mountList`, and `/pulls` wide rows first (Object Model Phase 1),
  ahead of Repository Pulse Phases 1–3.** Repository Pulse and phased Issues therefore
  build natively on `mb.objects`, `mb.objects.projection`, and `mb.objects.mountList`
  from day one with zero transitional `pulse-store.js`. Keep manifest blocks and schema
  registries in Phase 3 once multiple core and GitHub types prove the header (carrying
  forward Decision 22 D), while allowing Repository Pulse and View State (Phase 4) to
  proceed in parallel without blocking on one another.
- **B. (Not chosen) Ship `working-tree-changes` (`/status`) ahead of `/pulls`** (pull
  request `#570`’s Ordering 2). Proves the model on a brand-new core type first, but
  delays the shared store and list host behind the Git Status measurement gate
  (`mb-r5gn`).

#### OD-8: Shortcut Keys for `Issues` and the Folder `Files` View

In current `main`, `sqlite` (`Info`, `key = "i"`) and `fsqlite` (`Info`, `key = "i"`)
claim `I`, and earlier object-model drafts tentatively assigned `I` to the planned
folder `Files` view.
Because main-tab keys join `RESERVED_SHELL_KEYS` globally
([Main Tabs](../../../design-system.md#main-tabs)), `Issues` and those views cannot both
hold `I`.

**Settled: A (`I` for `Issues`, `D` for `sqlite`/`fsqlite` `Info`, `L` for folder
`Files`).**

- **A. (Chosen) Reserve `I` globally for the `Issues` main tab**, move `sqlite` and
  `fsqlite` `Info` to **`D` (Details)** (globally free across `keymap.py` and all
  built-in manifests), and assign **`L` (List)** (free on `folder`) to the planned
  folder `Files` view.
  Keeps the obvious mnemonic for the primary `Issues` tab while resolving both
  collisions cleanly.
- **B. (Not chosen) Leave `I` on `sqlite`, `fsqlite`, and the folder `Files` view, and
  assign `N` (globally free) to the `Issues` main tab**, mirroring how `Commits` took
  `H` to avoid colliding with `C`. Avoids changing existing `sqlite` and `fsqlite` view
  keys at the cost of a less direct mnemonic for `Issues`.

## Implementation Plan

Work is organized into **four clean phases**, each bounded to at most seven reviewable
pull requests. No phase carries speculative compatibility layers.

**Prerequisite storage foundation (live on `main`):**
[Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
Phases 1–3 already shipped on `main` (`5f6b81064`; pull requests #1126, #1127, and
#1129; `mb-vzw0` closed, optional Phase 4 tracked as `mb-9jfz`).
`cache/local_sqlite.py`, `cache/provider_blobs.py` (`ProviderBlobStore`), and flock-free
WAL `catalog.sqlite3` at **`CATALOG_SCHEMA = 6`** (all 11 tiny sidecars consolidated
into `pull_ops` and `repo_ops`, `pulls_fts`, warm RAM overlay, post-backfill `VACUUM`,
and zero GitHub `source_alias_lock` or `PROCESS_HANDLES`) are already live.
New Repository Pulse and Issues tables extend `catalog.sqlite3` starting at
**`CATALOG_SCHEMA = 7+`**.

**Confirmed delivery order (Track Order A):** Under
[OD-7](#od-7-first-implementation-slice-and-alignment-with-repository-pulse), **Track
Order A** is confirmed: Phase 1 of this plan (`objects/`, `mb.objects`,
`mb.objects.projection`, `mb.objects.mountList`, and `/pulls`) lands first so
[Repository Pulse](../done/plan-2026-12-14-repository-pulse-and-overview.md) (Phases
1–3) and phased Issues build natively on `mb.objects`, `mb.objects.projection`, and
`mb.objects.mountList` from day one with zero transitional `pulse-store.js`.

### Phase 1: Shared Primitives, Browser Store, and Pull Requests Page

1. **Shared Python primitives (`objects/`):** Pydantic models for `ObjectHeader`,
   `Reference`, `CollectionRef`, `Actor` (with optional `contributor_id`),
   `ChangeTotals` (projecting `ChangeSums`, `GitCommitStats`, and diff `Totals`),
   `BranchSide`, `FolderTotals`, `Label`, and UTC-second timestamps; single four-valued
   pull-request state derivation; `--show` `object:` line and canonical type vocabulary
   (including settled `OD-6` token alignment).
2. **SDK view-header frame (`mb-7t5s`):** expose a reusable header frame in the
   on-demand `view-header` bundle so `/pulls`, `/status`, commits, and pull requests
   share one header contract.
3. **Browser object store and projection handles (`static/object-store.js`):** implement
   `mb.objects` (`get`, `subscribe`, `ensure`, `collection`, `projection`,
   `registerType`, `registerCollection`, `registerProjection`, `registerView`, `put`) in
   the `sdk-views` bundle, with strict normalizer boundary, atomic keyed facets,
   `SourcePinGuard` revision scoping alongside persistent `(source_slug, reader)`
   provider snapshots, `static/refresh-plan.js` registration, and browserless store
   sessions.
4. **Shared list host (`static/object-list.js`):** on-demand bundle (idle-prefetched)
   implementing `mountList` with variable-height windowing, unwindowed compact Overview
   slices (`density: "compact"`), both keyboard contracts (`enter` and `move`),
   disclosure, section headings, in-place `update(next)` preserving scroll, focus, and
   unchanged avatar `<img>` nodes, skeletons, and arrival offers; registered in
   `tests/test_design_vocabulary.py`.
5. **Pull-request object projection and shared controller:** project `PullListRow` to
   `pull-request` summaries on `GET /api/plugin/github/pulls` and `pulls-refresh` (with
   `readiness` via `pull-statuses` and `changes` via `pull-files-summary` as keyed facet
   lanes, scoped ETags via `http_caching.build_scoped_etag`); update
   `createPullsController` in `github/pulls-panel.js` to hold objects and stay live for
   any mounted list, behind a measured Pulls-tab timing pair.
6. **The `/pulls` wide-row page:** replace the `/pulls` placeholder with a `wide-row`
   view on `mountList` sharing the Pulls tab’s filter and collection, with browserless
   `describe` goldens, headless Chrome paint verification, and `arch-object-model.md`.

### Phase 2: Core Types, Unified Activity Composer, and Repository Pulse Convergence

1. **Core file, folder, commit, and ref types:** adapters over `fileStore`,
   `directory-totals-store.js`, `resource-context.js`, `/api/tree`, and pinned feeds;
   `GET /api/git/log` aligned to `{rows, next_after}` and UTC timestamps; `ref` unifying
   `GitRef` and `SourceRef`.
2. **Repository, contributor, release, and stack models:** wire `repository` singleton
   (`standing` facet backed by `repo_metadata` in unified WAL `catalog.sqlite3` at
   `CATALOG_SCHEMA = 7+`), `contributor` (`profile`, `pulls`, `areas`, `identities`
   facets backed by `commit_attributions` and `contributor_profiles` in
   `catalog.sqlite3`, with Tier B `ref_state` memoization in `git/route_memo.py` and
   optional bare-store persistence under `repos/<store key>/pulse-cache/`),
   `pull-stack`, and `release` models (with heavy release notes in `ProviderBlobStore`
   via `cache/provider_blobs.py`) into `mb.objects` and `mb.objects.projection`
   (migrating `folder/rollup-projection.js` onto the shared handle; under Track Order A,
   Repository Pulse builds natively on `mb.objects.projection` with no transitional
   `pulse-store.js`).
3. **Working-tree changes object (paired with Git Status):** `working-tree-changes`
   singleton at `GET /api/git/working-tree`, whole-tree File Diff Format manifest, and
   `/status` and `/status/<path>` pages under the shared header frame.
4. **Unified server-side activity composer (`updates/`):** pure UTC-span clumping,
   squash-merge pairing, `update` and `event` models, core `files`, `working-tree`,
   `commits`, and `refs` sources, plugin source seam, and `GET /api/updates` and
   `GET /api/updates/item` with property tests and `--api` goldens.
5. **GitHub activity sources and Overview/tab slices:** plug `pull-requests` (via
   `pulls_updated_number`), conditional-ETag `/repos/{o}/{r}/activity`, `releases`, and
   bounded `/events` into the composer; mount `Overview` compact slices, `Activity`
   (`Y`), and `Contributors` (`C`) rows on `mountList`.
6. **Folder `Files` (`L`) view:** `wide-row` views of `file` and `folder` mounted as a
   `folder` tab (`key = "l"`, per settled `OD-8`) over `/api/tree`, with lazy mounting
   and keymap tests.

### Phase 3: Plugin Manifest Declarations and Object Registry

1. **Compiled schemas and conformance corpus:** compile JSON Schemas for every core and
   GitHub object type with SHA-256 digests and synthetic positive/negative corpora
   (built via `tests/github_pull_fixture.py`, never copied from real caches); wire drift
   and corpus checks into `make lint-check` and wheel verification.
2. **Manifest blocks and load validation:** add `[[object_type]]`, `[[object_view]]`,
   `[[collection]]`, and `[[collection_source]]` to `plugin_loader/manifest.py`, with
   load-time checks, `metab --doctor` schema/corpus diagnostics, and
   `metab --plugin NAME --json` output.
3. **Default loaders and type-indexed lazy loading:** wire manifest-backed default
   `route`/`batch_route` loaders and collections in `static/object-store.js`, plus
   type-indexed plugin asset loading in `mountList`.
4. **Registry routes and CLI validation:** mount `GET /api/object-types`,
   `GET /api/contracts`, and `GET /api/contract`; add `--api` pre-normalization row
   validation and `--show` `shapes:` output.
5. **Parity rules and documentation:** add `devtools/check_parity.py` checks for object
   types and view `describe` coverage, shared `tests/dom/object-views-session.js`
   runner, binding checks in `tests/test_plugin_e2e_render.py`, complete
   `docs/project/architecture/arch-object-model.md`, and update
   [Plugin SDK Reference](../../../plugin-sdk-reference.md).

### Phase 4: View State and Agent Control

Independent of Phases 1 through 3 once Phase 1’s shared `Reference` / `CollectionRef`
models and `--show`’s `object:` line exist; may ship before or beside them.

1. **Measurement gate:** benchmark debounced view-state publishes and a pinned page’s
   `ui`-only SSE stream in Chrome and `WKWebView` (verifying `sessionStorage` survival
   and background tab throttling), setting `MAX_VIEWERS`, `MAX_VIEW_STATE_BYTES`, and
   publish debounce.
2. **`metabrowser.ui` SoftSchema contracts:** `ViewState/v1` and `Intent/v1` models,
   compiled schemas, and corpus in `ui/` and `data/ui-format/`; generalize
   `devtools/check_artifact_contracts.py` to check a list of `(registry, doc)` pairs and
   add `docs/project/architecture/arch-view-model.md`.
3. **Viewer registry and `/api/ui/*` routes:** in-memory viewer store,
   `GET`/`POST /api/ui/viewers`, `GET /api/ui/viewer`, `POST /api/ui/intents`,
   per-request `control` setting (`--ui-control`), and `/api/events?viewer=<id>` relay
   (including `ui`-only streams on pinned pages).
4. **Shell publisher and `present` applier (`static/ui-state.js`):** deferred module
   with pure `describe` functions, debounced publishing, `pane.status` updates (404 vs.
   error and external pane owners), `openAddress`, `if_generation` enforcement,
   HTML-to-Source safety guard, and applied-intent notice.
5. **CLI client and artifact I/O:** `--api --server URL` (loopback-only, no redirects),
   SoftSchema YAML formatting/parsing for `--format yaml` and `--data`, `--show` `#`
   fragment splitting, and `--show`-versus-page agreement test.
6. **Self-description and agent skill:** agent task summary in `metab --help`, contract
   IDs in `GET /api/routes`, updated recipes and narrow sandbox rules in
   `skills/metabrowser/SKILL.md` and
   [Working With Agents](../../../guide-working-with-agents.md), and a pinned sessions
   golden verified by `tests/test_skill_commands.py`.

### Later Additive Follow-Ups (Each Independently Optional)

- **First-class GitHub `Issues` (phased after core Repository Pulse):** add the
  `issue_checkpoint`, `issues`, `issues_fts`, and `issue_refresh_stamps` tables inside
  unified WAL `sources/<slug>/pulls/catalog.sqlite3` (`CATALOG_SCHEMA = 7+`) and
  `issue-<n>.json` plain blobs via `ProviderBlobStore` (`cache/provider_blobs.py`),
  mount `/api/plugin/github/{issues,issues-refresh,issue,issue-refresh,issue-markdown}`,
  extract shared `conversation-view.js` over `pull_text_render.py`, wire the `Issues`
  main tab beside `Pulls` (`static/issues-nav.js`, `static/issue-route.js`,
  `static/refresh-plan.js`) with `/issues` (`wide-row`) and `/issue/<n>` (`issue` kind),
  add unified `#N` and FTS5 offline Quick Search issue results and SQL joins across
  contributors, pull requests, and issues, and register the `issues`
  `[[collection_source]]` in `GET /api/updates` to supersede bounded `/events`.
- **`Recent` (`R`) main navigation tab:** thin `nav-row` panel over the Phase 2
  `GET /api/updates` composer, with live `recent.change` SSE notifications, reveal-rule
  refinement, and optional bounded edit-history recorder.
- **View State facets and following:** `?since=&wait=` long-poll on `/api/ui/viewer`,
  `pane.list` and `nav.list` facets from `mountList`, and `[[view.part]]` and `mb.ui`
  for page-owned tabs and toggles.
- **`card` shape frame:** built at its first real surface (such as a `/recent` timeline
  page or link-preview hover cards).
- **Measured surface convergence:** individually migrating the pull-request page header,
  Pulls panel `nav-row`s, Quick Search providers, Git commit rows, and Files tree rows
  onto `mb.objects`, each accepted only on a back-to-back timing pair showing no
  regression.

## Testing Strategy

- **Schemas and corpora:** schema drift checks, positive/negative corpus validation, and
  installed-wheel checks run in `make verify` and `metab --doctor`;
  `tests/test_plugin_public_api.py` confirms startup imports load no schema libraries.
- **Pure logic and composers:** table and property tests verify UTC-span clumping
  (`local`, `append-only`, `capped`, strict total order, page-cut invariance),
  squash-merge pairing, contributor identity merging, and four-valued PR state
  derivation.
- **CLI goldens:** `metab --api` validates rows before normalization across
  plain-folder, local-Git, and synthetic drawn-from-disk GitHub fixtures
  (`tests/github_pull_fixture.py`); `--show` and View State sessions verify
  `--show`-versus-page agreement and all intent refusal codes.
- **Caching, immutability, and idempotent refreshes:** unit and integration tests verify
  all four immutability tiers and three data-placement tiers (OID-immutable caching,
  fast-forward additive vs.
  non-ancestor fallback updates on `ref_state`, content-derived `revision` stability so
  repeated unchanged `POST` refreshes return identical `generation` and `304` with zero
  client repaint, and last-known-good snapshot retention on failure via `record_failure`
  and `Unwritten`), flock-free SQLite WAL concurrency (zero `source_alias_lock` and zero
  `PROCESS_HANDLES` on provider reads, writes, and metadata, concurrent multi-process
  reader and writer stress with `BEGIN IMMEDIATE` jittered `SQLITE_BUSY` retry, and
  post-backfill `VACUUM`), all four cases of the zero-side-effect `GET` WAL matrix
  (preserving `tests/golden/cli-cache-readonly-miss.txt`), Model 3 write-ahead blob and
  pointer-last CAS publication under crash recovery, retention of kernel `flock` on core
  Git-cache locks paired with OS mount-locality cache relocation off network mounts,
  strict offline `GET` discipline across every GitHub table and blob
  (`tests/test_github_drawn_from_disk.py` and `tests/test_github_route_table.py`,
  covering Repository Pulse tables and phased `issues` tables plus `issue-<n>.json` with
  closed-issue freshness vouching), local-folder cache isolation
  (`test_local_browsing_in_process_never_calls_the_application_cache`), single-module
  ETag construction (`test_no_module_builds_its_own_validator`), and `clear_pulls`
  cleanup under `sources/<slug>/pulls/`.
- **Browserless DOM sessions:** `tests/dom/object-views-session.js` validates every
  type’s JS `normalize` against the corpus and pins every `describe` output; dedicated
  sessions cover `object-store.js` (merging, `SourcePinGuard` pin isolation, provider
  snapshot retention across pins, `refresh-plan.js` ordering), `projection`
  ref-counting, `object-list.js` (windowing, compact slices, both keyboard contracts,
  in-place `update(next)` preserving scroll, focus, disclosures, and avatar `<img>`
  nodes, and offers), shared `conversation-view.js`, and `ui-state.js`.
- **Headless Chrome and performance gates:** focused Chrome tests verify grid alignment,
  reserved facet slots in line units and struts with zero layout shift during async
  re-renders, avatar `<img>` node stability across updates, compact Overview slices, and
  intent notices; `devtools/check_startup_scripts.py` confirms zero eager bytes;
  back-to-back timing pairs gate every change to an existing surface.

## Rollout Plan

Each phase lands as one small, reviewable stack through `make verify` and CI, with
user-visible changelog fragments in `changelog.d/`. New routes, `/pulls` wide rows,
Overview slices, folder tabs, and `/api/ui/*` routes are additive, and internal row
shape updates (`pulls`, `git/log`) change producer and built-in readers in one commit,
so no feature flags or compatibility shims are needed.
View State agent control ships with `--ui-control` so operators can set `offer` or `off`
at any time.

## What Changed From Pull Request #570

Pull request [#570](https://github.com/jlevy/metabrowser/pull/570) established sound
architectural foundations during the 2026-11-18 walkthrough, but expanded into seven
separate plan documents touching eighteen files, accumulated stale line-number citations
and merge conflicts, and predated major v0.17.0 and v0.18.0 features on `main`. This
approved redesign simplifies and updates it as follows:

| Category | Changes from pull request `#570` |
| --- | --- |
| **Preserved** | Shared `{type, id}` identity and header; required summary plus atomic keyed facets; `{rows, next_after, complete, truncated, generation}` collection envelope; UTC-second timestamps; normalized four-valued PR `state`; closed host shapes with pure named `describe` and host-framed `paint`; single `mb.objects` store and `mountList` host; server-side UTC-span `update`/`event` clumping; manifest-declared plugin structure; page-authoritative `ViewState` and single `present` verb; CLI-complete agent surface without MCP |
| **Simplified** | Collapsed seven companion plans and eighteen modified files into **one cohesive specification** (touching only this spec and `docs/project/README.md`); removed all brittle line-number citations in favor of module and symbol names; replaced the sprawling multi-letter dependency graph with **four bounded phases**; adopted **tiered contracts** (Pydantic and compiled JSON Schema for ephemeral JSON wire objects, keeping SoftSchema for durable and cross-process YAML artifacts) instead of forcing `pure-yaml` SoftSchema ceremony onto internal JSON rows |
| **Added for Repository Pulse, Issues, and `main` through v0.18.0** | Added **Projection** (`mb.objects.projection`) as the third data primitive generalizing `folder/rollup-projection.js` and `repository_snapshot.py`; promoted **`contributor`** (with `Actor.contributor_id`), **`ref`** (unifying `GitRef` and `SourceRef`), singleton **`repository`** (core Git summary and plugin `standing` facet), **`pull-stack`**, **`issue`** (phased `Issues` main tab beside `Pulls` reusing `mountList`, shared `conversation-view.js`, and unified `sources/<slug>/pulls/` caching), and **`release`** to first-class types; mapped the four-tier immutability taxonomy and three-tier cache placement over the shipped flock-free WAL `catalog.sqlite3` (`CATALOG_SCHEMA = 6` via `cache/local_sqlite.py`, with `pull_ops`, `repo_ops`, `pulls_fts`, warm RAM overlay, and post-backfill `VACUUM`) and `ProviderBlobStore` (`cache/provider_blobs.py`) plain blobs, keeping `flock` strictly for core Git-cache locks (aligned with [Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md), Phases 1–3 live on `main` in pull requests #1126, #1127, and #1129); added the pull-request **`readiness`** facet over `pull_status` and `pulls_updated_number`, with Repository Pulse and Issues extending `catalog.sqlite3` at `CATALOG_SCHEMA = 7+`; extended the unified activity composer with GitHub `/activity`, releases, events, `issues`, and squash-merge pairing; added **compact Overview slices** (`density: "compact"`); avoided the existing `GET /api/activity` and `GET /api/recent` collisions via `GET /api/updates` |
| **Decoupled or deferred** | Decoupled **Host Mode** (`mb-ycjx`: server registry, boot IDs, sticky ports, control sockets, auth tokens, `--live`, `--present` round trip, VS Code host) completely out of this specification; kept the `Recent` (`R`) main tab and existing-surface migrations as clean additive follow-ups over the same composer and store rather than blocking initial delivery |

## Open Questions

- **Symlink representation:** keep `symlink: true` on `file` (simplest for rows and
  collections) or model symlinks as a separate type matching `fs_record.py`?
- **Generated TypeScript declarations:** generate `static/types.d.ts` interfaces from
  compiled JSON Schemas or verify hand-written declarations against schema properties in
  a test?
- **Plugin type scope declaration:** should `[[object_type]]` declare its invalidation
  scope (`root`, `revision`, or `repository`) in `manifest.toml` so the store drops
  stale plugin objects automatically on pin or account switches?
- **Embedded view parts:** when `pane.parts` lands, does a host page (like
  `pull-request` embedding `diff`) declare the embedded view’s parts or inherit them?
- **Container children as collections:** once `[[collection]]` lands, should existing
  `container.children` hooks (`diff`, `sqlite`, `fsqlite`) optionally project as
  parent-scoped collections?

## References

- [Metabrowser Concepts](../../../metabrowser-concepts.md),
  [Metabrowser System Design](../../../metabrowser-system-design.md), and
  [Metabrowser Technical Architecture](../../../metabrowser-architecture.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md),
  [Plugin System](../../architecture/arch-plugin-system.md),
  [Browser Shell](../../architecture/arch-browser-shell.md),
  [Repository Cache](../../architecture/arch-repository-stores.md),
  [Live Delivery](../../architecture/arch-live-delivery.md),
  [Server and Content](../../architecture/arch-server-and-content.md),
  [Source Sessions and Pins](../../architecture/arch-source-sessions-and-pins.md),
  [Files and Folder Views Interface](../../architecture/arch-interface-files.md),
  [GitHub Plugin Architecture](../../architecture/arch-plugin-github.md),
  [Git](../../architecture/arch-git.md),
  [Collection Format](../../architecture/arch-collection-format.md), and
  [Parity Registry](../../architecture/arch-parity-registry.md)
- [Design System](../../../design-system.md),
  [Plugin SDK Reference](../../../plugin-sdk-reference.md),
  [Rendering Large Content](../../../arch-large-content-rendering.md),
  [Web Performance](../../../arch-web-performance.md), and
  [Development Workflow](../../../dev-workflow.md)
- Related active plans:
  [Pull Request Merge Readiness](plan-2026-11-26-pull-request-merge-readiness.md),
  [Git Status and Working-Tree Diffs](plan-2026-08-26-git-status-and-working-tree-diffs.md),
  [Plugin Sources and Isolation](plan-2026-11-12-plugin-sources.md),
  [Operational Views of Claude Code and Codex](plan-2026-11-19-agent-operations-views.md),
  and [Native macOS App](plan-2026-11-10-native-macos-app.md)
- Completed companion plans:
  [Repository Pulse, Contributors, Activity Feed, and Comprehensive Overviews](../done/plan-2026-12-14-repository-pulse-and-overview.md),
  [GitHub Issues Browsing and Pull Request Parity](../done/plan-2026-12-24-github-issues-and-pr-parity.md),
  and
  [Local SQLite WAL and Hybrid Blob Provider Cache](../done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md)
  (Phases 1–3 live on `main` in pull requests #1126, #1127, and #1129)
- Earlier draft superseded by this revision: pull request
  [#570](https://github.com/jlevy/metabrowser/pull/570)
- [SoftSchema](https://github.com/jlevy/softschema)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
