# Changelog

All notable changes to Metabrowser are documented here.
Release sections are written at release time from Git history and project beads; see
[Release Notes](docs/dev-publishing.md#release-notes).

## 0.22.0

### Features

- **Bundled Agent Skill and `metab skill` self-installer:** Bundled
  `skills/metabrowser/SKILL.md` inside the `metabrowser` wheel and added
  `metab skill install` (`--global`, `--project`, `--claude`), `status`, `show`, and
  `uninstall` so coding agents keep their installed skill aligned with the active CLI
  release.
- **Release update checker (`metab updates`):** Added `metab updates` (including
  `--json`) to check available CLI and macOS app releases and power the native app’s
  Check for Updates UI.
- **TTY-aware `metab open` and explicit `--detach` opt-in:** Updated `metab open` and
  `metab logs open` to hand off to `Metabrowser.app` when installed, run a foreground
  browser server on interactive terminals without the app, report what it is doing and
  why, and require explicit `--detach` (returning exit status 4 in non-interactive runs
  without `--detach`) before spawning a detached background server.
- **Cloud Status host diagnostics and connectivity hardening:** Surfaced per-host
  reachability diagnostics, recent recovery history, retry countdown timers, manual
  Check-now and Refresh controls inside the Cloud Status popover, correlated network
  probes in the Errors tab, and automatic canary recovery while preventing false offline
  flashes and double-counted failures.
- **Typography, reading width, and nav header refinements:** Calibrated the default
  reading width to 98 characters with unified boxed-prose measure and compact card
  insets, unified tab and chooser tally styling via `.control-tally` while keeping the
  Pulls and Issues `Open`/`Closed`/`All` chooser joined at default widths, aligned
  header activity meter bars with the cloud baseline, and moved Refresh into the Cloud
  Status popover.
- **Built-in Code Analysis plugin paused by default:** Disabled the experimental
  `code-analysis` (`fdu`) built-in plugin by default while it stabilizes in progress.

### Fixes

- **Issues tab redirect loop on `/issue/<pr>` links:** Replaced history
  (`history.replaceState`) and restored the prior Issues tab destination when `#N`
  autolinks or `/issue/<pr>` URLs redirect to `/pull/<pr>`, preventing the Issues nav
  tab from reverting to Pulls and fixing Back-button traps and silent `openRoute`
  fallbacks.
- **Wrapped PR/Issue titles and menu URL wrapping:** Allowed multi-line Pull Request and
  Issue titles to flow full width beneath the upper-right `#number`, and wrapped long
  URLs cleanly at delimiters across all dropdown menus and popovers.
- **Root record-table arrays in Structured view:** Rendered root JSON and YAML
  record-list arrays as compact subtables and forwarded **Open as table** directly to
  the Table view.

### Performance

- **Guarded C-first YAML acceleration:** Added guarded PyYAML `CSafeLoader` fast paths
  with automatic fallback and pure-emitter parity verification for faster structured
  YAML browsing.

### Guidelines and Content

- **Agent Skill updates:** Updated
  [skills/metabrowser/SKILL.md](skills/metabrowser/SKILL.md) to document `metab skill`
  self-installation and status checks, bidirectional CLI/app discovery, and TTY-aware
  `metab open` / `metab open --detach` guidance.

### Documentation

- **Self-hosted website manuals, Markdown mirrors, and updated demos:** Added
  agent-friendly `.md` twins and `llms.txt` across
  [metabrowser.dev](https://metabrowser.dev), self-hosted the Agent Skill
  (`/docs/skill.html`, `/docs/skill.md`) and bounded checked-in repository mirrors
  (`/repo/*`, `/raw/*`), rewrote System Design and aligned installation and
  uninstallation guides, added optional cookieless analytics support, highlighted
  full-tree usage stats and native GitHub PR stacks, and regenerated all website and
  README demo videos and posters.

## 0.21.0

### Features

- **Network-mount NFS safety, `metab doctor` Cache filesystem check, and config
  locking:** Added OS mount-locality detection to guard SQLite WAL access on NFS and
  other network filesystems, a `Cache filesystem` health check in `metab doctor`, and an
  atomic `DirLock` around `~/.config` writes (`config.yml` and recent targets).
- **SoftSchema SQLite v4 cache and bounded Table paging:** Added normalized SQLite v4
  persistence for SoftSchema collections with cold-scan progress reporting, bounded
  windowed paging and viewport preservation across live refreshes in Table views, and
  hard size, depth, and symlink boundaries on externalized Markdown reads.
- **Responsive layout gutters, hover-expanding scrollbars, and updated header
  controls:** Replaced stepped viewport breakpoints with continuously responsive
  pane-width gutters, unified narrow scrollbars with smooth hover expansion and a wider
  approach zone, tuned the Cloud Status activity meter to 8 bars / 10 s buckets (4 m
  popover window), and placed Cloud Status beside the root name with right-aligned info,
  refresh, and settings controls.
- **Simplified built-in SQLite support:** Removed the specialized `fsqlite` built-in
  plugin while keeping read-only SQLite database browsing via the `sqlite` built-in
  plugin.

### Fixes

- **Typography, inline code, and Markdown table wrapping:** Fixed WebKit’s `Public` sans
  `1ex` inflation by excluding override `unicode-range` codepoints from primary
  `@font-face` rules, unified inline monospace and 0.90x dense tables and doc code
  blocks, removed pill boxes around inline code in headings and tables, added systematic
  Markdown table text wrapping with server-side `<wbr>` hints, kept custom scrollbar
  gutters stable in WebKit across overflow transitions, aligned embedded KPress TOC
  accent and surface states with the host nav column, aligned Pulls/Issues search inputs
  to toolbar chip scale, and unbound SSE and health listeners cleanly on monitor stop.
- **Third-party notices:** Added Cole Bemis’s Feather Icons MIT notice alongside
  Lucide’s ISC notice in `NOTICE.md` and `src/metabrowser/static/plugin-sdk-views.js`.

### Guidelines and Content

- **Agent Skill updates:** Updated
  [skills/metabrowser/SKILL.md](skills/metabrowser/SKILL.md) to lead with default
  `metab open <target>` before explicit `--open-in app` or `--open-in browser`
  overrides.

### Documentation

- Launched [metabrowser.dev](https://metabrowser.dev) (built directly from the same
  Markdown manuals shipped in `metab docs`) and aligned onboarding instructions across
  `README.md`, `docs/guide-installation.md`, and `docs/guide-working-with-agents.md`,
  including Agent Skill capabilities, Guided Reviews, platform support (macOS, Linux,
  Windows, and WSL for cached GitHub URLs), and prominent security warnings against
  hosting Metabrowser on the public internet.

## 0.20.0

### Features

- **Plugin SDK 0.10 (breaking for third-party plugins):** Bumped `PLUGIN_SDK_VERSION`
  from `0.9` to `0.10` (the host rejects SDK `0.9` manifests; keep SDK `0.9` plugins on
  CLI `0.19.0` until updated).
  `window.metabrowser.renderIndexProgress` now takes a typed descriptor as its second
  argument; see the
  [SDK migration guide](docs/plugin-sdk-reference.md#moving-from-sdk-09-to-010).
- **Configurable font themes and `metab font` CLI:** Added curated built-in fontsets
  (`Public` default, `KPress`, `Hanken`, `Hyperlegible`, `Noto`, `Plex`, and `System`)
  with Settings Fontset switching, a content-addressed local `.woff2` cache, same-origin
  font serving (`/api/fonts/fontsets`, `/api/fonts/fontsets/<id>.css`,
  `/api/fonts/fontsets/<id>/pull`, `/api/fonts/blobs/<sha256>.woff2`), `metab font`
  subcommands (`list`, `show`, `pull` including `--builtins-only`, `validate`, `remove`,
  `export`), `metab cache clean --fonts`, `metab doctor` font cache health checks,
  `METABROWSER_OFFLINE` enforcement, and reusable `compile_fontset_base_css()` /
  `FontCacheStorage` / `metabrowser:fontset-change` contracts.
- **Built-in Code Analysis plugin and declarative plugin availability:** Added the
  **Code** folder tab backed by `fdu >= 0.8.0` (`/api/plugin/code-analysis/status`,
  `/api/plugin/code-analysis/report`, `/api/plugin/code-analysis/graph`) with measured
  code/comment/blank line breakdowns, language and folder tables, **Show ignored**
  filtering, and interactive Complexity Terrain, Bow-Tie Dependency Well, and Karyotype
  visualizations. Plugins can now declare `[plugin] availability` checks so plugins with
  missing external tools self-disable cleanly and report status and install instructions
  in `metab plugins list --json` and `metab doctor`
  ([FDU setup](docs/guide-installation.md#code-analysis-setup-fdu)).
- **Standalone `.jsonl`/`.ndjson` and envelope-wrapped tables:** Added
  `.jsonl`/`.ndjson` **Table** (`A`) browsing via `unknown-jsonl` (preserving precedence
  for `agent-log` and `event-log`), envelope-wrapped YAML/JSON record-list tables
  (`?table=<json-pointer>`) with inline sub-table previews, `.psv` pipe-delimited
  tables, multi-type quick search, composable multi-filter predicates, TSV/CSV/JSON
  export, Prev/Next inspector navigation, and hardened YAML/structured parsing.
- **SoftSchema collection overhaul:** Rebuilt the built-in `softschema` plugin on top of
  shared Table and Structured primitives with bounded folder discovery, folder **Table**
  shortcut `V`, `$defs`/`$ref` resolution, multi-key O(1) cross-table references,
  `GET /api/plugin/softschema/describe`, single-table auto-open with `#table` URLs,
  Collection Overview, and layered Markdown/structured Record and Schema views.
- **Unified Activity events model and infinite-scrolling Activity tab:** Upgraded
  `/api/updates` and `/api/updates/item` with verb-first event classification,
  deterministic subsumption of release tags, merge commits, branch plumbing, and PR
  stacks into `Associated events` disclosures, snapshot-anchored multi-span pagination,
  and a virtualized `Activity` (`Y`) feed and upgraded Overview `Recent Activity` panel.
- **Symmetric Pulls/Issues overviews, Commits compact merges, and scroll-driven
  pagination:** Made `Pulls` and `Issues` symmetrically overview-first with synchronized
  `Open`/`Closed`/`All` filters, shared `.view-header-eyebrow` breadcrumbs (`↑`/`U`),
  unified five-tier PR/Issue/Stack headers, **Show merges** compact graph rows with
  monotone Hermite lane curves and compact ref chips in Commits, automatic scroll-driven
  pagination across lists and feeds, and LaTeX `\(...\)`, `\[...\]`, and fenced `math`
  delimiters via updated `kpress` `0.4.0` and `markdown-it-py` `4.3.0`.
- **Symmetric CLI/macOS app contract:** Added `MINIMUM_MACOS_APP_VERSION` checks in
  `metab open` and `metab doctor`, `metab doctor --json` `info` status rows, and macOS
  app contract declarations for `metab font pull --all --builtins-only` and
  `METABROWSER_OFFLINE`.

### Performance

- **Surface retention and tiered warm-up:** Retained recently viewed File, Folder,
  Commits, Diff, Pull Request, Stack, and Issue surfaces in `MetabrowserSurfaceStore`
  under bounded memory and DOM budgets (including large GitHub discussions) for instant
  tab, file, and history revisits, paired with a unified tiered warm-up coordinator
  (`T1`–`T3` idle draining with `T4` preemption) and `/api/counterpart` LRU caches.
- **Large-page rendering and scrolling:** Moved large Source and Diff syntax
  highlighting off the main thread, batch-hydrated held diff files inside an 8 ms frame
  budget, retained overlapping windowed Table rows across scroll frames, added Markdown
  render caching and missing `ETag`/`304` validators, and added CSS layout containment
  across Files and Diff views.

### Fixes

- **Optical alignment, monospace scaling, scrollbars, and narrow layouts:** Unified
  face-independent optical monospace scaling (`font-size-adjust`), slimmed WebKit and
  Chromium scrollbars across all surfaces, kept neutral borders and constant weight on
  selection chips, stabilized root tab bars when repository metadata arrives without a
  description, gave windows narrower than 560 px full preview width, fenced Git comment
  blocks in commit bodies, fixed diff line-number gutter spacing and single-commit diff
  styling, and stopped WebKit Commits sidebar scroll resets.
- **Live logs, navigation restoration, and Activity paging:** Kept live logs active when
  writes pause, scoped **Load more** failures to the requesting file, preserved table
  search/sort/record state in URLs and last-clicked view destinations while loading,
  preserved commits with equal or out-of-order timestamps across Activity pages, and
  discarded stale Code Analysis scans on cache clear or refresh.

### Guidelines and Content

- **Agent Skill updates:** Updated
  [skills/metabrowser/SKILL.md](skills/metabrowser/SKILL.md) to reference explicit
  `metab` subcommands (`0.19.0+`), note `metab font pull --help` for post-`0.19.0`
  builds, and point to the upgrade and rollback guide.

### Documentation

- Added upgrade and rollback procedures (including offline cache checks and CLI `0.19.0`
  recovery) in
  [docs/guide-installation.md](docs/guide-installation.md#upgrade-and-roll-back), FDU
  setup documentation, typeface histories and fontset rationales under
  `docs/font-notes/`, and SQLite architecture documentation.

## 0.19.0

- **CLI-first Cloud Status and Event Log rows:** Remote-scoped live views
  (`filter=network` and remote-only `traffic=` queries) now promote actual `gh` and
  upstream `git` CLI invocations directly to top-level rows with plain domain semantics
  instead of hiding them under internal Python job wrappers like `pull_cores._prepare`,
  while revealing full caller provenance (job label, Python job name, parent request,
  and slot wait) inside each row’s expanded details
  ([CLI-First Event Log Rows](docs/design-system.md#cli-first-event-log-rows)).

- **Full untruncated CLI arguments with secret-only redaction:** Event log recording for
  `gh` and `git` subprocesses now preserves non-secret fields, headers, `--jq` filters,
  and full GraphQL queries (raising `MAX_LINE_BYTES` to fit the largest batched GraphQL
  queries without `…` truncation) while continuing to redact tokens, URL credentials,
  and sensitive headers or fields such as `Authorization`, `Cookie`, `X-Api-Key`,
  `token`, `password`, and `secret` (`mb-0zg8`).

- Cloud Status & Activity polish (`mb-d924`): eliminate activity meter aliasing on both
  the compact header ticker (pure contiguous `2 px` stacked slices with `0 px` slice
  gaps, device-pixel-snapped glide, tighter `2 px` bar-to-cloud spacing, and remote-only
  `Git Sync` + `API` + `Errors` focus skipping `Local`) and the full-size popover chart
  (`3 px` uniform bricks, `2 px` white-space gaps, integer vertical header line-heights,
  integer-pixel-snapped horizontal glide, zero thin `1 px` overflow slivers, and a
  monotonic high-water-mark max stack size starting at `12` slices that steps up
  consistently in `4`-slice increments up to `24` slices when larger bursts arrive so
  stacks are never cut off); tighten the popover header by hiding the redundant
  `"Connected and up to date."` line while healthy, placing the `Idle`/`active` badge in
  the upper right alongside the status badge and **Work offline** toggle, and placing
  the unified interactive `API`, `Git Sync`, and `Local` category choosers directly
  above the chart (`Local` off by default) so toggling any category instantly updates
  the chart, rolling counts, and every Event Log tab together; order upload (`↑`) before
  download (`↓`) consistently across rolling byte totals, live transfer speeds, and bar
  tooltips; stack slices in chronological arrival order inside the popover’s current
  live bar and canonicalize into grouped bottom-to-top order
  (`Git Sync → API → Errors → Local`, anchoring heavier/darker remote and error slices
  at the bottom with lighter gray Local slices on top) as each bar slides left into
  history; re-palette activity meter bars and badges to three distinct in-gamut cool
  non-error hues far from error red (lighter cool gray Local well separated from the
  green Cloud icon, cobalt blue API, royal purple Git Sync, and red Errors) across both
  light and dark themes; add a shared OKLCH latency color spectrum (`< 50 ms` lighter
  green through `>= 1 s` bold darker golden yellow via `metabrowser.latencyClass()`)
  across Event Log and Cloud Status latencies; style active running rows (unfinished
  spans and open browser reports) with the standard neutral gray progress spinner and
  matching muted gray non-bold text (with warm orange-ish yellow `--status-running` for
  unfinished timeline bars); add vertical padding in Cloud Status popover event rows so
  dividers never touch event-type chips while preserving `--ui-row-height` in the
  full-page Event Log; and align the navigation header source mark, Info (`i`), and
  Settings gear icons on one centerline.

- Reordered the navigation column header to group `[Repo name] [i] [gear]` on the left
  and right-align `[refresh] [cloud status]` on the right, keeping header controls
  non-overlapping down to the 180 px minimum sidebar width and floating the Metabrowser
  menu on the document body anchored under the gear button so it never clips at narrow
  sidebars or detaches at wide sidebars.

- Unified the frameless chrome hover treatment (`--chrome-rest-border` and
  `--chrome-hover-*` tokens: transparent resting border raising a hairline hover border,
  hover surface, and matching corner radius with zero layout shift, with distinct
  `Canvas` / `Highlight` borders in `forced-colors: active` mode) across the navigation
  Home link (`.header-path`), header icon buttons and their open-menu states, eyebrow
  folder crumbs, object-list disclosures, GitHub list search-clear icon button, and
  table header/chip chrome controls.

- Standardized all data-series, chart, and legend color swatches across Overview, Pulse,
  Treemap, and the Cloud Status activity meter to square swatches through shared
  `--swatch-radius` and `--swatch-size` tokens
  ([Color Swatches](docs/design-system.md#color-swatches)), keeping `--radius-circle`
  strictly for avatars, commit-graph vertices, spinners, and circular controls.

- Unified `/pulls` and `/issues` list-page chrome through
  `builtin_plugins/github/github-list-chrome.js` (`createListPageShell`,
  `renderListPageEmpty`, `renderListHeaderLine`, `renderListNavTotalLine`, and a two-row
  `mountListToolbar`) so both pages share identical `.mb-object-empty` alignment
  (respecting `--reading-inset`), omit redundant unfiltered totals from
  `.view-header-line` in favor of the canonical `Open / Closed / All` tab counts while
  keeping bold filtered matching counts, and maintain a fixed toolbar height across
  filter states and facet arrival
  ([Cross-Tab Visual Stability and Shared List Pages](docs/design-system.md#cross-tab-visual-stability-and-shared-list-pages)).

- Eliminated blank frames, redundant `/issues` refetches, transient `"Refreshing…"`
  flashes, and header/toolbar layout shifts when switching between Pulls, Issues, Files,
  and Commits by staging list-page mounts in `.preview-file-stage` until `ready`,
  retaining outgoing list DOM via `cancelPending()`, sharing the live Issues sidebar
  controller with `/issues`, and gating transient refresh copy with
  `.mb-delayed-loading`.

- Unified Cloud Status activity bars, legend swatches, live popover filters, and
  event-log row badges around one provider-agnostic traffic taxonomy (`classify_traffic`
  in `event_log.py`) separating traffic category (`API`, `Git Sync`, `Local`, and
  `Link`) from outcome (`Errors`). MenuMeters bars stack Local (teal), Git Sync (blue),
  API (purple), and Errors (red) as additive fixed-height `2px` request bricks separated
  by `1px` surface gaps (`ACTIVITY_METER_CONFIG.barSliceMode = "fixed"`, with exact
  integer `--meter-bar-width` columns across all 24 popover bars); saturated bursts keep
  every brick subdivided across all present categories with a top overflow hairline
  (`data-overflow="true"`) rather than collapsing into solid slabs, and
  `/api/event-log/view/*` and `/api/plugin/event-log/*` emit semantic `traffic` and
  `provider` fields with multi-category `traffic=` filtering.

- Streamlined and layout-stabilized the compact Cloud Status popover across all five
  tabs (`Timeline`, `Errors`, `By kind`, `Latency`, and `GitHub API`): replaced raw
  engineering filters with one row of color-coded multi-select category chips (`API`,
  `Git Sync`, `Local`, defaulting to `API` + `Git Sync`), added semantic traffic row
  badges without noisy `"ok"` labels on healthy rows, made static status displays
  (`.network-status-inflight`, `.network-status-badge`) square (`--radius-chrome`) per
  the design system, locked `.network-status-badge` to a fixed `.file-header-badge-slot`
  width with concise state labels (`Online`, `Degraded`, `Offline`, `No server`,
  `Reconnecting`) so clicking **Work offline** never shifts neighboring controls, locked
  fixed 4-column grids on the summary and GitHub API stat strips (`mb-6mh1`), reserved
  `scrollbar-gutter: stable`, non-wrapping tabular meter/bandwidth readouts, fixed
  narrow-row duration/outcome columns, and `table-layout: fixed` numeric columns on
  `By kind` and `GitHub API` tables so live updates and tab switches never shift layout,
  while full-page event logs retain engineering filters with human-readable `Status`
  labels ([Design System](docs/design-system.md#operational-status)).

- Fixed pull request merge readiness and `GET /api/plugin/github/pull-statuses`
  reporting `Checks failing` when a superseded cancelled GitHub Actions workflow run
  (including unexpanded `${{ matrix.* }}` placeholder jobs) sits beside a newer passing
  run on the same commit: both `PullStatuses` and `PullStatus` now read GitHub’s
  authoritative bare `statusCheckRollup { state }` alias, reconcile rollup counts
  against it, and drop check runs belonging to superseded cancelled workflow runs in
  `latest_of_each` while preserving genuinely cancelled latest runs and other failing or
  cancelled workflows.

- When the server fails while it reads a pull request’s guide, Guided Review now says
  that the guide could not be loaded.
  It used to say that the pull request had updated.

- When an issue’s events, such as its labels and its closing, cannot be read from
  GitHub, its page keeps those it shows and asks for them again.

- When an issue cannot be read, because the server has stopped, answers with an error,
  or never answers, its page says so and offers Retry, and checks again by itself at a
  widening interval.

- A filtered `/issues` page no longer says “0 matching issues” or that no issue matches
  while the issues of that state are not all saved, as when the closed ones are still
  being fetched. It counts what has matched so far as a lower bound,
  `3+ matching issues`, says that none fetched so far match, or that none are saved yet,
  and says that none match only once every issue GitHub counts is saved.

- When a refresh of the Issues list fails, `/issues` and the Issues tab try again by
  themselves, once a minute until the list is current.
  A rate limit is waited out, and a failure that trying again would not mend, such as
  being signed out of GitHub CLI, waits for the reader’s Refresh.

- The Activity feed no longer says “No matching activity for the current filters.”
  or “No activity in this time window.”
  while one of its sources, such as GitHub’s Issues list, has not loaded.
  The feed and its coverage bar name each source not loaded yet and each that could not
  be loaded.

- When the Issues list cannot be read, because the server has stopped, answers with an
  error, or never answers, `/issues` and the Issues tab say so and offer Retry.
  `Load more` that fails says so as well, keeps the rows, and can be tried again.

- Fixed two reads of one repository’s saved GitHub data disturbing each other when a
  server that had not written that data since it started made them at the same time,
  beside another Metabrowser process that had the same data open.
  One read’s look at the catalog’s files dropped the file locks of the other, so the
  other process could move pages under it: a pull-request list could show the rows of a
  later refresh with the counts of an earlier one until it was next read, and in a
  stress test the reading process crashed when the other process was killed and
  replaced. Such reads now take turns within a process.
  A list of pull requests or issues that cannot be read within a few seconds says it
  could not be loaded and is read again: it is not shown as a repository with nothing
  saved, and GitHub is not asked for it.
  A refresh that waited for saved data in use by an earlier version or by another read
  says to retry in a moment, and does not name the command that clears the cache
  (`mb-4esl`).

- Fixed **Reset saved data** damaging a repository’s saved GitHub data while a second
  Metabrowser was using the same cache.
  While a reset waited to close the server’s connections to the saved data, pages that
  read it meanwhile opened and closed its files beside those connections, which dropped
  the file locks SQLite relies on, and a reset that could not finish could leave the
  data without its write-ahead log.
  Saved rows could then go missing without a word, or the data be damaged so that no
  refresh could write it until it was reset again.
  Only data fetched from GitHub is kept there, and it is fetched again.
  A server now lets nothing else open the saved data’s files until its connections to
  them are closed, and a reset removes the database before anything else.
  Saved data that could not be read is replaced the same way, so another Metabrowser
  that opens it just then no longer damages the empty data that takes its place.
  If another program makes a file in its place just then, the refresh says so and names
  the command that clears the cache.

- **Reset saved data** no longer waits without end for a page of the same server that is
  still reading the saved data.
  It gives up in time to say that the data could not be reset, removes nothing, and can
  be pressed again; `POST /api/plugin/github/cache-clear` answers `409 cache_busy`. A
  refresh that waited for the same reason says to retry in a moment, and does not name
  the command that clears the cache.
  A reset that another Metabrowser keeps from the saved data’s lock all that time
  answers `409 cache_busy` too, where it answered `409 cache_unwritable`.

- When one of the Issues list’s checks on a running refresh fails, the list checks
  again, at a widening interval, and shows what the refresh brought.

- An issue’s page left open after its refresh failed tries again by itself, once a
  minute until it succeeds.
  A rate limit is waited out, and a failure that trying again would not mend, such as
  being signed out of GitHub CLI, waits for the reader’s Refresh.

- A refresh of an issue that could not be started offers Retry beside its message.

- The pull requests an earlier version saved hold no milestone, assignee, review
  decision, or comment and reaction count.
  After an upgrade, a filter or sort on one of those through
  `GET /api/plugin/github/pulls` or `metab api` is answered as not known
  (`"matched": null`, with the parameters named in `unknown`) until the next refresh has
  read the list again, and no longer as if no pull request had one.
  The rest of the saved list is answered meanwhile.

- When the list of a pull request’s commits cannot be read, or GitHub cannot be asked
  for it, the pull request’s `Commits` tab says so and offers Retry, within a minute
  even if the server never answers.
  The tab goes on checking, at a widening interval, and shows the list once the server
  can answer. A fetch that takes minutes is waited for until it ends.

- In **Work offline**, the Issues list and issue pages start no refresh, so they say
  what is saved, or that nothing is yet, and not that GitHub could not be reached.

- A filtered or sorted Pull requests page no longer says “0 matching pull requests”
  while the list is loading or being read again after an upgrade.
  It reads its rows again whenever the list changes, counts what has matched so far as a
  lower bound, `34+ matching pull requests`, and says that none match only once the
  whole list has been read.
  When Metabrowser’s server does not answer for a filter, the page says so, with
  **Retry**, also while the list shows a failure of its own.

- Pulse writes the pull requests and issues opened, merged, or closed in its window as a
  lower bound, `200+ opened`, while only part of the list has been fetched.
  Quick Search then says that none of those fetched match, and not that there are none.

- Fixed the application cache failing to open in a process that already had more than
  about a thousand files open.
  The check of a cache directory’s file locks waited for its second process with
  `select`, which raised `ValueError: filedescriptor out of range in select()` there,
  and every later use of the cache in that process failed the same way.
  It now waits with `poll`, which has no such ceiling.

- Fixed SQLite database views failing in a server that already had more than about a
  thousand files open.
  The wait for the process that reads a database raised the same `ValueError` on every
  read, and it waits with `poll` now too.

- Add a header **Cloud Status** control (`#nav-network-btn`, beside **Refresh**) with a
  WCAG-verified connectivity indicator (online, degraded, offline, and server
  disconnected), a live MenuMeters-style network activity meter fed by memory-only
  ETag-validated `GET /api/health` and `ActivityMeter`, and a scrollable popover
  (`#network-status-panel`) offering **Work offline**, subsystem health summaries,
  GitHub API telemetry, and an embedded live JSONL event-log minibrowser over
  `GET /api/event-log/view/{timeline,slowest,kinds,errors}` with a published
  `event-log-record-v1.schema.yaml` schema and **Open full logs** overlay
  ([Operational Status](docs/design-system.md#operational-status),
  [Real-Time Debugging](docs/dev-realtime-debugging.md#browsing-the-log)).

- Unify inline error presentation around a two-tier grammar (`mb.renderInlineNotice` and
  `mb.objects.registerHealthProvider`): retire fragmented inline **Details** and
  late-wait injections in favor of the Cloud Status popover, suppress noisy inline
  GitHub degradation banners over healthy local Git and cached views in Overview, Pulse,
  Activity, Contributors, Pulls, and pull request pages, and preserve honest inline
  recovery notices when views have no saved content or saved GitHub data requires
  **Reset saved data**
  ([Reader Messages](docs/design-system-messages.md#where-the-detail-goes)).

- Split GitHub API self-ceilings and prefetch reserves cleanly between REST (`core`) and
  GraphQL (`graphql`), refund zero-point and `304 Not Modified` prefetch runs, schedule
  `NetworkSlots` by lane priority with separate Git transfer and interactive API pools,
  warm pull-request status/checks, visible stack members, and repository labels online
  for offline reading, remove redundant per-page account checks during pull-request file
  pagination, and skip redundant `state.yml` rewrites and noisy startup fetches while
  offline.

- Add trust-profile-safe conditional `ETag` / `304 Not Modified` validation across
  pinned Git revision content routes, `GET /api/kpress/render`, and rendered GitHub
  pull-request assets; split pull-request conversation timelines into cache-only
  `GET /api/plugin/github/pull-timeline` and coordinator-managed
  `POST /api/plugin/github/pull-timeline-refresh` with incremental partial-page
  persistence; unify client keeps (`view=types`, `pull-size`, stack comparisons, and
  hover prefetch ETags); and fall back gracefully offline for external avatars, broken
  inert images, print preview, link cards, and guided reviews.

- **App contract:** `GET /api/cache/sources` now accepts repeatable bounded `url` query
  parameters (up to `MAX_URL_FILTERS`, rejecting excess or invalid values with HTTP
  `400`) for O(1) repository cache lookups without scanning the cache directory, the
  macOS app now posts reachability and wake hints to `POST /api/source/connectivity`,
  and Check Setup treats `network_error` doctor status as neutral informational state.

- Serving a GitHub pull-request URL on an already-cached mirror (`metab serve` /
  `metab open`) no longer blocks CLI startup waiting on a network pull-request fetch:
  cached pull requests open immediately and uncached pull requests bind on the cached
  mirror so the browser loads or reports offline status asynchronously.

- In the Cloud Status popover, **Open full logs** delegates to the native macOS Event
  Log window when hosted inside the macOS app’s WebKit bridge, while keeping the
  in-browser overlay modal unchanged in standalone browsers.

- **App contract:** `POST /api/source/link` now includes `"outcome"` on its responses
  and returns HTTP `502` with `code: "selection_fetch_failed"` when the refresh a
  pending link waited for could not reach the origin, instead of misreporting offline
  failures as `404`. Mirror link resolution also compares against the canonical origin
  URL for `file://` mirrors under the home directory, cross-process refresh followers
  enter the failure hold after another process’s failed refresh, and missing-commit
  lookups report companion pull-request fetch failures honestly.

- **Offline mode and connectivity recovery:** Added `--offline` (and the
  `METABROWSER_OFFLINE` environment variable) to `metab serve`, `metab open`,
  `metab show`, `metab api`, `metab doctor`, and `metab check` for guaranteed zero
  outbound network access against local folders and cached mirrors (while rejecting
  `metab fetch --offline` and `metab remote --offline`). Added
  `POST /api/source/connectivity` to report browser/native online, offline, constrained,
  or manual-offline hints, backed by an app-scoped connectivity coordinator with bounded
  pre-connect reachability probes, sleep/wake recovery, shared cross-surface rate-limit
  holds, SSE heartbeat watchdogs, and automatic browser projection recovery.

- Harmonize right-hand companion rails across Markdown documents (`TOC`), Folder
  `Overview` (`Repo Summary` About rail, `Files Summary` legend, `README` `TOC`), and
  GitHub Pull Request and Issue pages under one shared `Companion Rails` design-system
  contract (`--companion-rail-*` tokens, `@container kpress-doc (width >= 70rem)`,
  uppercase `.companion-rail-heading` labels, zero inter-section horizontal rules,
  omitted empty read-only sections, no wide-band `TOC` fade-in animation, in-flow
  `Files Summary` legend track, wide `--doc-max-chars` overflow cap, `--reading-unit`
  centering, and borderless top narrow-pane disclosure), fix short PR/Issue vertical row
  stretching, and tighten vertical margins and heading proximity around tables and block
  elements in prose (`mb-wkd4`).

- Make horizontal padding in [The Tab Bar](docs/design-system.md#the-tab-bar) adapt
  contextually to the host pane’s width via a shared `tab-host` container query
  (`--tab-compact-padding-x` up to `--file-tab-padding-x`), keeping left-navigation tabs
  compact in default and narrow sidebars while preserving full padding in wide panes and
  main views (`mb-2fw9`).

- When a refresh of the repository header, Activity, Releases, or a contributor’s GitHub
  profile starts and the page then sees it fail, the page asks again by itself each time
  the wait that failure left ends, until GitHub answers.
  It used to keep the failure until Retry was pressed or the page was reloaded.
  Either, or a lost connection that comes back, is still needed after a failure to reach
  GitHub at all, which leaves no such wait, and after one the page did not see before
  that wait ended, because the reader was on another page or had this one in the
  background meanwhile, or the refresh ran on after the page stopped following it.

- When the server never answers a request for the repository header, Activity, Releases,
  or Contributors, the page now stops waiting after half a minute and takes the refresh
  as failed: a view with nothing else to show says so, with Retry, and **Cloud Status**
  says it for the others.
  It used to show the refresh as running until the page was reloaded, and a **Reset
  saved data** that met such a request kept every Reset button disabled.

- **Contributors:** refreshing the Contributors tab now has it ask GitHub again about a
  contributor further down a long list than one request can name, so one whose commit
  was pushed since the tab last asked gets their account.
  Such a row used to stay without one until the tab was left and opened again.
  GitHub’s answer that it has no such commit is kept for a minute, so a refresh sooner
  than that leaves the row as it was.

- A contributor whose newest commit is not on GitHub yet no longer costs a GitHub
  request each time a page looks, or makes the other contributors on the Contributors
  tab wait behind it. GitHub’s answer that it has no such commit is remembered for a
  short time, so a commit pushed since is still found soon after.

- The Contributors tab and Overview ask for contributors’ GitHub accounts as the page a
  reader is looking at while they are the tab in view, and from the background share
  only while kept behind another tab.
  A tab opened after the background share ran out no longer stays without accounts.
  Each return to the tab asks again for what its rows lack, so a commit pushed in the
  meantime gets its account without a reload.

- `POST /api/plugin/github/contributors-refresh` takes `selected` to say a reader chose
  one contributor, as opening a contributor’s profile does.
  A request that names one login and nothing else is no longer taken for that choice:
  without `selected` it is an ordinary batch, which waits for every hold an automatic
  request waits for.

- **Plugin SDK:** a projection handle’s `refreshRun(options)` refreshes as
  `refresh(options)` does and answers how that run ended: `applied` with the answer the
  projection took, `failed` with the error, `superseded` when another refresh overtook
  it, or `aborted` when its request was aborted with nothing in its place or the handle
  had been released
  ([Browser Object Store](docs/project/architecture/arch-object-model.md#browser-object-store-mbobjects)).
  It never rejects, and it tells a failed request from an overtaken one, which
  `refresh()` does not.
  The method is additive, so `PLUGIN_SDK_VERSION` is unchanged.

- After a failed request for contributors’ GitHub accounts, the Contributors tab and
  Overview’s Top Contributors ask again once GitHub may be asked again.
  They used to stay without accounts until the page was reloaded.

- A request for contributors’ GitHub accounts that arrives while another page’s request
  is running is no longer dropped: it is sent again when that request finishes.

- The Contributors tab no longer calls a contributor “Unlinked” before GitHub has
  answered. A row reads Unlinked only when GitHub has the contributor’s commit and links
  its author to no account, and the contributor’s profile says “unlinked” of their Git
  author identities only then.
  Until GitHub answers, the row says nothing, and one small mark at the end of the
  heading’s line shows while GitHub is being asked.

- While the Contributors tab waits on GitHub with no account to show, it says why and
  offers Retry, as Pulse and Activity do: after a failed request, and while background
  GitHub updates are paused.

- **Pull Request `Commits` tab and single-commit view:** Added the `Commits` (`M`) tab
  at `/pull/<n>/commits` with day-grouped commit rows, inline message and trailer
  disclosure, head check status, and 7-character copyable commit hashes, plus
  `/pull/<n>/commits/<sha>` single-commit diff views with `Prev` / `Next` navigation
  served from local mirror or checkout overlay stores (`GET pull-commits`,
  `POST pull-commits-refresh`, `GET pull-commit-comparison`).

- **Unified commit vocabulary and user avatar icons:** PR Conversation commit rows now
  link in-app to `/pull/<n>/commits/<sha>` with commit author avatars, and user avatar
  icons (`actorIdentity` with cached GitHub contributor avatars and `circle-user-round`
  fallback) now appear consistently across Commits sidebar rows, commit hover cards,
  commit detail first paint, PR Conversation commits, PR Commits, stack menus, and Pulse
  activity rows, alongside unified inline-code title rendering (`titleNodes`), leading
  7-character commit hashes, and bold `#N` entity numbers.

- Added read-only `/issue/<n>` detail pages with shared Conversation rendering,
  right-hand metadata rail, sticky scroll header, comment permalinks, reactions,
  minimized disclosures, full issue and pull-request timelines, chronologically nested
  pull-request review threads with suggestion previews, `#N` / `GH-N` / `owner/repo#N`
  autolinking, issue hover previews, in-app `Activity` issue links, and `Contributors`
  issue metrics and recent issues.

- **App contract:** Added `"issue"` to `PresentKind`
  (`metab open <url> --dry-run --json`) and `SelectionKind`, and reduced GitHub
  `/issues`, `/issues/<n>[#issuecomment-<id>]`, and `/pulls` URLs to `/issues`,
  `/issue/<n>[#issuecomment-<id>]`, and `/pulls`.

- Added GitHub Issues catalog browsing for GitHub repositories and checkouts: a new
  `Issues` (`I`) navigation tab beside `Pulls`, the `/issues` wide-row collection page,
  offline WAL-cached SQLite storage (`CATALOG_SCHEMA = 9` with `issues`, `issues_fts`,
  and bounded newest-first closed-issue backfill), unified Quick Search (`#`) lookup
  across pull requests and issues, in-app `/issues` KPI links on Overview and Pulse,
  SQLite-backed `issue_velocity`, and an `issues` source in `GET /api/updates`.

- Upgraded `/pulls` and `/issues` with shared faceted filtering (`Author`, `Labels`,
  `Assignees`, `Milestones`, `Type` or `Reviews`, and `Sort`), debounced search,
  Comfortable and Compact density toggle, URL query synchronization, bold titles and
  `#N` identifiers, `+N` label overflow, stacked assignee avatars, milestone pills,
  comment counts, and review-decision badges; reassigned SQLite’s `Info` view shortcut
  key from `i` to `d` to reserve `I` globally for `Issues`.

- Each version of Metabrowser now keeps a repository’s GitHub data (the pull-request
  list and records, changed files, statuses, repository metadata, contributors,
  activity, and releases) in a provider store of its own,
  `sources/<slug>/provider/<format-id>/`, where every version used to share the source’s
  `pulls/` directory. The format id names every shape the build saves, so versions that
  save different shapes never open the same files: a build no longer answers
  `newer_cache` because a newer build used the same cache, two builds no longer replace
  each other’s catalogs, and **Reset saved data** and `cache-clear` clear only what the
  running version saved.
  What earlier versions saved in `pulls/` is left exactly as it is (`mb-9oao`).

- A version that opens a repository for the first time begins with what the version
  before it saved: the first read copies that version’s pull-request list, statuses,
  repository metadata, contributors, activity, and releases into its own store, with no
  request to GitHub, so they are shown at once and offline, at the age they were
  fetched, and the next refresh asks GitHub only for what changed since.
  The pull requests opened most recently come with their records, changed files, and
  timelines; in a repository where some hundreds were opened, the older ones are fetched
  again when they are next opened, and are not available offline until then.
  The earlier version’s files are only read.
  A list saved before the last **Reset saved data** is not brought back, by this version
  or a later one. A **Reset saved data** in one version does not clear what another
  version has already copied into its own store: each version clears its own.
  While the copy cannot be made, in a cache directory that cannot be written or on a
  disk with no room, the earlier version’s list of pull requests is shown from where
  that version keeps it, but not the pull-request pages it saved: a pull request’s own
  page and its changed files read as not cached until the copy can be made, where the
  earlier version went on showing them.
  A refresh of the list in that time ends `cache_unwritable` without asking GitHub for
  the list. Until old stores are collected, each version that opened a repository keeps
  its own copy of that repository’s GitHub data.

- A pull-request catalog that is well formed but is not the shape its version names is
  no longer replaced with an empty one: it is kept, the refresh ends `unknown_cache`,
  and **Reset saved data** clears it.
  Only a file SQLite cannot read as a database is replaced and fetched again.

- `metab doctor` and `metab cache list` check the pull-request catalog of the running
  version’s own store, as it stands, and no longer report one another version keeps.
  The remedy `metab doctor` gives for a catalog it cannot read is **Reset saved data**
  or the `cache-clear` command, which clear that store alone, in place of
  `metab cache clean --source`, which removes the whole source.

- The root header’s repository standing and the Pulse panel no longer show a loading
  placeholder forever while GitHub holds background updates (a rate limit, the
  background budget floor, the hourly ceiling, or a wait after a failure).
  The header shows nothing, and the panel says why, with when the next attempt is due
  and Retry; once that time passes, the page asks again by itself.
  The repository metadata, activity, releases, and contributors routes name the hold
  their page’s own background update would meet in a new `hold` field, which replaces
  the releases route’s `rate_limit_reset_at`
  ([Refresh Holds](docs/project/architecture/arch-plugin-github.md#refresh-holds)).

- Activity no longer says “Showing local Git activity while GitHub activity refreshes.”
  when GitHub activity is held rather than refreshing: it says why instead, and
  `/api/updates` reports the held `github-activity` source as `held` with the hold’s
  reason, not `pending`.

- A contributor’s Git author identities list shows its loading placeholder only while
  the identities are on their way, and says they are unavailable when the request fails
  or the history cannot be read, instead of keeping the placeholder beside the error.

- GitHub notices that say when the next attempt is due give the time as your clock reads
  it, a time of day when it is today and a short date and time otherwise.
  The Pulse panel, Pulse, Activity, and Contributors printed an ISO timestamp, and the
  Pulls list and a pull request’s changed files the full date and time.
  For plugins, `metabrowser.rateLimitText` now takes the envelope’s ISO stamp and
  formats it itself, and the new `metabrowser.refreshHoldText` says what an envelope’s
  `hold` means, with the same time
  ([Refresh Holds](docs/project/architecture/arch-plugin-github.md#refresh-holds)).

- Align the `/pulls` operational status bar and advisory banner with the main pane
  content gutter (`--content-padding-x` plus `--reading-inset`) instead of sidebar
  padding, stop rendering breathing loading skeletons or an empty-filter message when
  saved GitHub data fails with `newer_cache` or another refresh failure, and expose the
  **Reset saved data** recovery action on Overview, Pulse, Activity, and Contributors
  notices. One press of **Reset saved data** now recovers every view: Overview, Pulse,
  Activity, Contributors, the Pulls tab, `/pulls`, the pull request page, and the stack
  page all fetch again, where before only the view pressed did (`mb-qh1j`).

- Change the **View on GitHub** split button to a compact icon-only muted GitHub mark
  next to the dropdown chevron (`[logo | v]`), keeping `aria-label`, tooltip, Copy Link,
  and Open in Browser unchanged, and place it directly to the right of the repository,
  folder, file, commit, or stack title (or beside the `#number` on pull request pages)
  with its menu kept inside the main view, clear of the navigation pane, at every width.

- Stop a page’s header moving 1px as its View on GitHub button arrives.

- Style only the duration in relative ages (`45m ago`, `in 2h`) with freshness color,
  recent bold weight, and tabular numerals, leaving repeated affixes (` ago`, `in `)
  muted and regular everywhere to match compact ages (`45m`).

- Use the shared `.content-body` outer gutter consistently across Pulse, Activity,
  Contributors, and Treemap (with `--content-wide-max-width` on wide dashboards), flush
  Overview section headers, and tighter leading padding on notched tag chips.

- Use a compact branch/tag chip inside the Files-tab chooser trigger and replace the
  duplicated current-ref row at the top of the opened chooser menu with a single muted
  mode heading (`Local mode`, `Local mode · read-only revision`, `Cloud mirror mode`, or
  `Local mirror mode`).

- Replace generated `U+2009` thin-space pseudo-elements on inline link destination icons
  with CSS inline padding (`--link-icon-gap`) so serif webfonts never render
  missing-glyph boxes between link icons and text.

- Rename Overview headings to `Repo Summary` and `Files Summary`, unify Overview preview
  lists (`Top Contributors`, `Recent Branches`, `Releases`, and `Recent Activity`) on
  `OVERVIEW_PREVIEW_LIMIT` with `Total` qualifiers on sliced heading tallies, remove
  interior horizontal rules around sub-sections inside `Repo Summary`, promote
  `Releases` to the sub-section heading register, and drop duplicate latest-release and
  CI status items from the root standing line.

- Align leading icons and disclosure toggles on multiline Activity and `mountList` rows
  to the first line.

- Lower Markdown automatic table-of-contents thresholds (`TOC_MIN_HEADINGS` and
  `TOC_MIN_WORDS`) so repository READMEs and medium-length guides display a table of
  contents while short notes remain uncluttered.

- Sharpened the left notch angle on tag chips (`--git-ref-tag-notch: 6px` compact, `8px`
  standard) so tags separate clearly from branches at a glance.

- Expanded the branch chooser dropdown to fill available viewport height while clamping
  it strictly inside the viewport and re-measuring on window resize.

- Aligned upstream Activity, Pulse, and Contributors surfaces with the badge and icon
  system: replaced the Activity contributor filter chip’s Unicode `×` with the shared
  Lucide `x` SVG (`ACTIVITY_REMOVE_GLYPH`), updated `.folder-activity-feed-pill` to the
  compact square tag tokens, and converted raw `file-header-badge` spans in Activity,
  Pulse Releases, and Contributors profile headers to `mb.statusBadge(...)`.

- Softened light-theme branch chip colors (`--git-ref-local` to `oklch(0.5 0.065 205)`,
  `--git-ref-remote` to `oklch(0.5 0.08 259.52)`), preserving WCAG AA contrast against
  `--git-ref-bg`.

- Unified box header and tab bar heights onto a 3-step vertical rhythm using the new
  `--section-bar-height: 30px` token across tab bars, plain and Markdown diff file
  headers, pull request card headers, and guided review outline headers.

- Switched clickable button-like badges (`Checks failing`, the pull request stack
  trigger, clickable table references, and image fallback chips) to full pills
  (`--radius-pill`), while keeping static badges square (`--radius-chrome`) and branch
  chips softly rounded (`--radius-tag`).

- Separated compact (`16px`, `11.05px`, `0 4px` padding) and standard (`20px`, `13px`,
  `0 6px` padding) branch chip tiers, retired `--tag-height`, and kept branch chips
  compact inside the branch chooser menu while leaving the top-level Files-tab trigger
  at standard size.

- Tokenized the remaining literal-pixel SVG sizes (`--menu-seg-icon-size`,
  `--toggle-chevron-size`), removed the literal-pixel SVG allowlist, aligned the section
  disclosure chevron stroke weight to `2.5` to match other compact disclosures, padded
  the GitHub Octicon viewBox so its visual ink coverage matches Lucide glyphs, and added
  automated stroke-weight, ink-bounds, and Chrome ink-height checks.

- Replaced the page-shaped PR “Status unavailable” badge glyph with Lucide
  `circle-question-mark`, moved `layers` and `print` out of the eager startup icon
  registry into on-demand modules, switched `serif`/`sans` reading-font icons to vector
  paths matching KPress, added missing linecaps on the issue link glyph, and replaced
  ad-hoc `☰` and `×` control characters with Lucide `list` and `x` SVGs.

- Made clickable internal badges (such as the pull-request Checks readiness link) and
  the pull-request stack trigger use rounded corners (`--radius-tag`), while static
  badges, PR labels, `Required`, topics, and chooser tags stay square
  (`--radius-chrome`). Branch/ref chips keep `--radius-tag` as an explicit exception.

- Switched branch and tag chips (`.git-ref`) to use the solid-inverse fill everywhere
  instead of only on trunk, keeping `.git-ref-head` as an additive outer outline ring.

- Split the branch action menu header onto two lines with the muted ref kind above the
  primary-ink branch or tag name.

- Sized pull-request state (`Open`) and readiness (`Checks failing`) badges naturally to
  their label and glyph by removing invisible sizer elements.

- Added explicit compact (`16px`) and standard (`18px` branch/tag, `20px` status/PR
  badge, `24px` filter pill) CSS size tokens and shared `mb.statusBadge` SDK helper.

- Unified `.file-header-badge` (`22px` → `20px`, plus `.file-header-badge-compact`
  `16px`), `.counterpart-group` (`22px` → `24px`), and `.table-live-pill` (`26px` →
  `24px` pill).

- Added `{ size: "standard" }` (`18px` `.git-ref-standard`) for prominent branch chips
  including the Files-tab top-level branch chooser, pull-request and stack headers,
  `/pulls` wide rows, and commit page headers while keeping compact `16px` chips in
  history rows, dropdown lists, and dense tables.

- Right-sized the pull-request stack trigger chip to match status badges (`20px`) with a
  `12px` layers icon and centered optical alignment.

- Aligned pull-request Checks rows into a CSS subgrid so status badges share one column
  width and check details start on one edge with safe wrapping.

- Restored inline-block optical centering on diff file-status letters
  (`.diff-file-kind`) and scoped card-header badge spacing so leading Guided Review
  badges stay flush.

- Fixed an Activity tab mount race where preloaded GitHub activity settled during
  Overview could leave the Activity feed showing local-Git-only items until manual
  refresh, and ensured clicking **Load more** recovers cleanly after a background feed
  generation shift (`409 updates_stale`).

- The file API accepts a source-qualified checkout address.
  A read can follow a branch or pull head, open a fixed revision, or read the working
  tree while other requests keep using their own source.

- Code addresses name the working tree, branch, tag, revision, or pull request head.
  Open a copied address or revisit it with Back or Forward to return to that source.
  Browsing one source leaves other windows on theirs.

- Browser tab titles use the current page’s name.

- **App contract:** the optional navigation history bridge shares direction
  availability, shortcut requests, Shift hints, and page labels with the native app.

- **Faster repository Pulse, Activity, and Contributors loading with zero loading
  flicker:** Eliminate breathing-box recreation strobes and stylesheet height jumps on
  `Pulse` (`L`), `Activity` (`Y`), `Contributors` (`C`), and Overview panels; decouple
  Overview’s `Recent Activity` feed from `git-pulse` indexing and eliminate duplicate
  `/api/updates` refreshes; defer hidden sidebar Pulls prefetching until Overview
  settles; add conditional `304 Not Modified` polling for GitHub activity and releases;
  and pre-warm sibling repository tabs and assets during idle time on Git and GitHub
  repository roots while keeping plain folders and subfolders quiet.

- **Dedicated `Pulse` (`L`) and streamlined `Activity` (`Y`) root tabs:** Split
  repository telemetry and the chronological feed into two focused Git-root folder tabs
  in the order **Overview (`O`) · Pulse (`L`) · Activity (`Y`) · Contributors (`C`) ·
  Treemap (`M`)**
  ([Pulse Tab](docs/project/architecture/arch-interface-files.md#pulse-tab),
  [Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).
  `Pulse` (`L`) owns the period-selectable KPI strip, pull-request and issue velocity
  bars, stacked per-commit or bucketed commit timeline, Mon–Sun weekday chart,
  standalone GitHub **Releases** (`#pulse-releases`), and two-column **Branches and
  Tags** (`#pulse-refs`); `Activity` (`Y`) opens directly on the day-grouped
  chronological feed with zero telemetry bands above it; and **View on GitHub** maps
  `Pulse` to `/pulse` and `Activity` to `/activity`.

- **Overview two-section split (`Pulse Overview` and `Recent Activity`):** Replaced the
  single Repository Pulse block above **File Overview** and **README** with two
  independently collapsible, persisted sibling summary sections sharing `mb.objects`
  projections with zero duplicate fetches: **Pulse Overview**
  (`data-section="pulse-overview"`, **Full pulse** → `#pulse`) projecting `Pulse` (`L`)
  with the About strip and 15 rem wide-pane rail (homepage, topics, the last several
  releases with relative ages, and community files), shared KPI strip, compact commit
  timeline, and concise Top Contributors (with aligned share bars) and Branches cues,
  and **Recent Activity** (`data-section="recent-activity"`, **All activity** →
  `#activity`) projecting `Activity` (`Y`)’s top recent changes with zero README layout
  shift
  ([Folder Overview Is a Panel Stack](docs/project/architecture/arch-interface-files.md#folder-overview-is-a-panel-stack)).

- **Repository Pulse shared visual polish, paginated GitHub releases, unified
  identities, and per-commit stacked bars:** Aligned `Overview`, `Pulse`, `Activity`,
  and `Contributors` onto shared borderless `.section-heading` titles, calm hairline KPI
  boxes, explicit timeframe/unit timeline captions with responsive X-axis ticks
  (`pulse-timeline-chart.js`), host merged-purple tokens (`--status-merged` and
  `--chart-series-merge`), and design-system hover rules
  (`--viz-data-mark-hover-filter`, never scaling vertical bars); added cached paginated
  GitHub **Releases** routes (`GET/POST /api/plugin/github/releases{-refresh}`) backing
  Pulse’s GitHub-only **Releases** band alongside the two-column **Branches and Tags**
  band; added `contributor_aliases` in `config.yml` with opaque in-memory hashing and
  unified GitHub contributor identity normalization across `Overview`, `Pulse`,
  `Activity`, `Contributors`, `/api/updates`, and `Commits`; and added measurement-gated
  per-commit stacked green addition, red deletion, and purple merge bars
  (`GET /api/git/pulse/commits`, `PULSE_COMMIT_BARS_MAX_COMMITS`) with hierarchical
  pull-request and stack grouping brackets (`commit_groups` on
  `GET /api/plugin/github/activity`) that degrade cleanly to bucketed cadence bars over
  cap or on shallow histories.

- Added the unified `/api/updates` and `/api/updates/item` activity composer and the
  **Activity** (`Y`) chronological news feed on Git repository roots, with kind filter
  chips, honest source coverage, inline clumped-update disclosure, contributor filtering
  (`View all in Activity`), and keyset `Load more` pagination
  ([Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).

- Added cached GitHub repository activity, event, and offline KPress-sanitized release
  notes routes (`GET/POST /api/plugin/github/activity{-refresh}`,
  `GET /api/plugin/github/release-markdown`) alongside incoming and outgoing GitHub
  `/pulse`, `/activity`, and `/graphs/contributors` counterpart routing.

- Fixed vertical alignment of inline badge icons, category icons, narrow pull-request
  readiness icons, and bordered card/bar header text (`.github-pull-card-head`,
  `.github-pull-guide-card-head`, `.diff-file-bar`) across Clean and System fonts.

- Fixed immediate badge and chip defects: `.github-pull-required` and
  `.repo-pulse-topic` sizing, `overflow: clip` baseline preservation on stack tallies
  and wide-row labels, `.file-header-badge` explicit sans font and line-height,
  `.event-log-kind` content width, contributor `Bot`/`Unlinked` badge spacing, visible
  fills on five `--viz-surface` badges, `.badge-live` AA contrast and reduced-motion
  stop, `.compression-badge` box height, `.table-stored-mark` and `.table-chip-remove`
  centering, `/pulls` remote branch chip styling, and `.tree-container-badge` width for
  two-character SQLite badges.

- Added systematic `--format text|json|yaml` output handling (with `--json` and `--yaml`
  shorthands) across every structured `metab` command, backed by a shared serializer in
  `cli/core/output.py` that lazy-imports PyYAML only when YAML is requested, rejects
  conflicting format flags with exit `2`, and disables ANSI color for structured output.
  See [Command Line](docs/reference-cli.md#the-shape-of-a-command).

- Redesigned `metab plugins list` to display a right-aligned `HOOKS` count instead of a
  wide comma-separated route list so the table fits cleanly within 88 columns with no
  trailing whitespace, added `-v`/`--verbose` for wrapped hook route names, and applied
  semantic ANSI colorization (TTY / `--color always` only) via a shared, sanitized table
  renderer across CLI text outputs.

- Added a `VersionedStore` compatibility registry covering `config.yml`,
  `recent-targets.yml`, `layout.yml`, and each source’s pull-request catalog.
  `metab doctor` now detects newer `recent-targets.yml` files and newer or unknown
  pull-request catalogs with their remedies without modifying them, and
  `metab cache list` reports per-source catalog compatibility diagnostics without
  blocking `cache clean --source <slug> --apply`.

- **App contract:** the macOS app now reads `code`, `found`, `supported`, and `error`
  from `cache-sources` (`metab api '/api/cache/sources?...' --root <folder> --json`) so
  HTTP 409 `future_format` responses report the newer cache format and advise upgrading
  `metab` via `Help > Check Setup…` instead of prompting to clone.

- **App contract:** Redesigned the `metab` CLI around explicit subcommands (`open`,
  `serve`, `remote`, `fetch`, `show`, `api`, `walk`, `diff`, `check`, `config`, `cache`,
  `recent`, `plugins`, `logs`, `doctor`, `docs`, and `help`) with lazy command loading,
  standardized `--json` and `--color` global options (plus `--format yaml` on `api` and
  `walk`), and an updated macOS app CLI contract (`apps/macos/metab-contract.toml`,
  version probe `metab --color never --version`). Removed legacy flat-flag modes and
  bare `metab TARGET` invocation.

- **App contract:** `metab --doctor --json` adds `policy` and `scope` / `not recorded`
  detail rows to the `event_log` check so callers can distinguish environment policy
  from live server recording without claiming a running server is active.

- Report truthful event-log writer health (`event_log.HealthSnapshot`) in
  `/api/event-log`, `/api/event-log/failures`, and `METABROWSER_SETTINGS.EVENT_REPORTS`,
  separating process role, effective policy and source, live writer state (`recording`,
  `paused`, `unavailable`, `not_started`), current segment, and interruption errors.
  Have Details fetch live health on open instead of freezing at bootstrap settings, and
  update `metab --doctor` to report environment policy and saved storage without
  claiming a live server is recording.

- Replace the non-functional Retry action on `newer_cache` and `unknown_cache` GitHub
  refresh failures with a **Reset saved data** action across the Pulls panel, `/pulls`
  page, and pull-request page, calling `POST /api/plugin/github/cache-clear` for the
  current repository and starting a fresh fetch on success.

- Unify GitHub refresh failure copy and background watch pausing behind a single
  `REFRESH_OUTCOME_POLICIES` table on `window.metabrowser`, covering all canonical
  `PullRefreshStamp.outcome` codes including `newer_cache`, `unknown_cache`, and
  `cache_unwritable`.

- Unify `GhServerError` refresh stamps to `github_unavailable` across Pulls, files,
  status, core, snapshot, and checkout paths, and stop Repo Pulse and Contributors from
  showing raw server `last_refresh.message` strings in reader notices.

- **Breaking (`PLUGIN_SDK_VERSION` `0.9`):** Tighten `OperationalStatus`,
  `OperationalAction` (`kind: "activate" | "link"`), `OperationalDetails`,
  `MetabrowserEventDetailsQuery`, `MetabrowserEventDetails`, and GitHub refresh-failure
  models to remove optional fields, and build expandable event-log `Details` directly
  into `window.metabrowser.mountOperationalStatus`.

- Render operational status (including `Details` and `Retry`) and content advisories on
  the `/pulls` wide-row page, add `Details` and shared cache-compatibility copy on
  `/stack/<n>`, add ARIA `role` on pull-files notices, track `scan.outcome` in
  `row-readiness.js`, and surface shared outcome copy for `status_unavailable` on pull
  request checks.

- Added the **Contributors** (`C`) folder tab on Git repository roots, pairing an
  aggregate commit timeline with a ranked contributor directory, shared-axis
  per-contributor sparklines, server-side pagination, and an in-app Contributor Profile
  panel showing GitHub facts, collapsible merged Git identities, top touched areas,
  recent commits, and recent pull requests
  ([Contributors Tab](docs/project/architecture/arch-interface-files.md#contributors-tab)).

- Upgraded Overview’s **Repository Pulse** Top Contributors section to merge multi-email
  Git authors onto canonical GitHub identities, link each row directly to that
  contributor’s profile in the **Contributors** tab, add an **All contributors** link,
  and point the header’s **View on GitHub** counterpart link to `/graphs/contributors`
  while **Contributors** is active.

- **Repository Pulse Overview and root standing line:** GitHub repository roots now
  display a reserved-height standing line in `.view-header` (visibility, archived,
  template, and fork badges; compact stars, forks, and watchers counters with exact
  tooltips; license link; latest release; and default-branch CI status) backed by a
  shared `mb.objects` `"repo-metadata"` projection with quiet background refresh and
  zero layout shift. Git roots also show a collapsible **Repository Pulse** panel above
  **File Overview** and **README** with commit cadence, repository counts, an aligned
  wide-band About rail (homepage, topics, release, community files), Top Contributors,
  and Recent Activity, powered by shared `"git-pulse"` and `"repo-metadata"` projections
  while plain folders remain untouched with zero Git or GitHub requests.

- Add the browser object store (`window.metabrowser.objects`), shared view-header frame
  helper (`window.metabrowser.mountViewHeaderFrame`), and on-demand virtualized object
  list host (`static/object-list.js`) with typed objects, monotonic facet lanes,
  collections, and ref-counted projections.

- **App contract:** Align `--present` target kinds and `SelectionKind` to canonical
  object-model type tokens (`folder`, `file`, `commit`, `pull-request`) with an explicit
  `is_root` boolean distinguishing served roots and bare repository URLs from subfolders
  and named trees, raising the macOS app’s minimum `metab` floor to `0.19.0`.

- Add shared object-model primitives in `metabrowser.objects` (`ObjectHeader`,
  `Reference`, `CollectionRef`, `Actor`, `ChangeTotals`, `BranchSide`, `FolderTotals`,
  `Label`, UTC-second timestamps, and four-valued pull-request state derivation) and
  report canonical `object: <type> <id>` identity in `metab --show`.

- Project GitHub pull-request catalog rows and stack leaders to canonical `pull-request`
  object summaries, share live `changes` and `readiness` facets through `mb.objects`,
  and replace the `/pulls` placeholder with a full wide-row pull-request list page
  featuring live Open / Closed / All filter tabs, branch merge badges, labels, diff
  stats, and readiness badges.

- Speed up GitHub pull-request Quick Search, ref-chooser branch lookups, and repeated
  catalog reads while reclaiming backfill disk bloat by upgrading `catalog.sqlite3` in
  place to `CATALOG_SCHEMA = 6` (`pull_catalog.py`): extracted scalar columns (`title`,
  `author`, `head_repository`, `head_ref`, `draft`, `merged_at`), secondary indexes
  (`pulls_head_repo_number`, `pulls_author_number`), and an external-content `pulls_fts`
  FTS5 index replace `json_extract` and Python UDF scans in `catalog_heads` and
  `catalog_search` (with escaped FTS5 token-prefix matching and a bounded scalar
  `pulls.title` fallback for mid-word or Unicode casefold substrings); a bounded
  process-local `(epoch, revision)` warm RAM overlay serves repeated `catalog_window`,
  `catalog_heads`, and `catalog_search` `GET` reads with zero filesystem side effects;
  and a one-shot post-backfill `VACUUM` with `TRUNCATE` checkpoint runs under the
  source’s maintenance `DirLock` once bulk backfill completes above
  `POST_BACKFILL_VACUUM_MIN_ROWS`, reclaiming ~41% of descending-insert B-tree bloat.

## 0.18.0

### Features

- Live and refreshed views now update automatically in place across the pull request
  changed-files tree, Stack Overview comparisons, the Commits tab, and Live Data Tables,
  preserving scroll position, selection, and focus instead of withholding ready updates
  behind manual offer buttons (such as “Show N more files” or “N new rows”). Added
  additive `window.metabrowser` SDK helpers (`resolveLiveComparison`,
  `preserveScrollAnchor`, and `anchoredScrollTop`), hardened multi-page replay, mount
  claim, stack auto-follow, and pause lifecycles, and documented the policy in
  [Automatic Live Updates](docs/design-system.md#automatic-live-updates).
- Aligned rendered YAML and JSON diffs with the shared Values grid used by the main
  structured file view and Markdown diff frontmatter, unwrapping an expanded single root
  container under `Field | Value` or `Index | Value` headers while sharing branch
  disclosure toggles, paging controls, scalar formatting, and change gutters and
  preserving incremental subtree redraws and row budgets.
- Eliminated multi-server SQLite and GitHub cache lock contention by running
  Metabrowser-owned SQLite caches (the GitHub pull-request catalog and SoftSchema
  collection index) in WAL mode through a shared connection pool with explicit
  `BEGIN IMMEDIATE` write retries, FD-free per-call privacy checks, and zero-side-effect
  read-only `GET` access, and by storing GitHub operational sidecars in WAL and Tier 2
  JSON blobs in a content-addressed write-ahead blob store with grace-period orphan
  cleanup. Existing pull-request catalogs upgrade in place without refetching from
  GitHub.

### Fixes

- Fixed expanded disclosure chevrons in structured YAML/JSON Tree and diff views
  pointing left (180°) instead of down (90°) so every disclosure chevron rotates solely
  via the shared core rule (0° right when collapsed, 90° down when expanded).
- Fixed clicking **Rendered** | **Source** on a diff file bar collapsing or expanding
  the file card instead of only switching views across Changes, Docs, Guided Review, and
  Stack views, whether the card is open or collapsed.
- Cache cleanup accepts ordinary Finder `.DS_Store` files at the cache root and in
  `sources/` and `repos/`, preserving complete inventory, alias checks, and unversioned
  legacy admission. Their bytes count toward cache totals; links, foreign ownership,
  unsafe modes, nested placements, and shared ACLs remain refused.

## 0.17.0

### Features

- **App contract:** `metab --plugins --json` lists Markdown as a dependency of the
  built-in Diff plugin so rendered comparisons can load the shared Mermaid renderer.
- The configurable file inventory limit now defaults to 1,000,000 files per root.
- Render Mermaid diagrams in pull request and stack Markdown comparisons, including Docs
  and Changes. Changed diagrams render whole on each side through the shared isolated
  renderer; Source remains available for the exact textual diff.
- Show embedded raster images from each side of rendered pull request and stack diffs,
  including removed images and images in renamed or deleted Markdown documents.
  Each image stays bound to its comparison revision while Source remains available.
- Use `metab --settings` to inspect global settings and set or reset
  `inventory_max_files`. The setting applies to new folder inventories, walks, and Git
  revision sources. Restart running servers after changing it.
- The Files warning shows the effective indexing limit and the command to change it.
- Read manuals for the installed build with `metab --help-topic index` and
  `metab --help-topic TOPIC`. Piped output is Markdown.
- Doctor explains which capabilities a setup issue affects, how to restore them, and how
  to rerun the same check from the selected CLI.
- **App contract:** The macOS app uses the existing installed-plugin paths in
  `metab --plugins --json` for its built-in plugin folder action.
- Pull request lists, headers, discussions, and checks briefly highlight changed content
  after a refresh, using the same treatment as live Files updates.

### Fixes

- Fix state chips such as Merged sitting below the text beside them.
  Pull request and stack headers and guided review step labels share a text baseline
  while keeping their chip sizes and row spacing.
- Keep a green leading rail on added files throughout diff views, including Rendered,
  Source, collapsed, loading, and unavailable states.
  Rendered table headers and alternating rows now let the change tint show through;
  standalone tables keep their existing appearance.
- The browser shell reuses installed plugin asset stamps to avoid repeated stylesheet
  checks on disk.
- Stack navigation recovers promptly when the pull request list changes during a read.
  The selected row takes keyboard focus if focus was already in the list.
- Diff notices distinguish a Full source excerpt from omitted changes.
  Open the updated file or copy a Git command to inspect a comparison beyond the inline
  limits.
- Stack Overview explains why a comparison can omit member changes after branches
  advance independently.
- Guided reviews warm rendered descriptions before opening, and navigating to a Quick
  Search result keeps nearby pull requests in the changed-files queue.
- Open the Files revision menu by clicking the current source or its chevron.
  The menu shows the active branch, tag, or working tree with the available actions.
- Origin-backed revision lists refresh branches and tags in the background.
  The chooser keeps cached results visible, shows progress and Retry in the shared
  status area, and displays the age of the last successful fetch.
- Long branch and tag names stay inside the Files navigation pane.
  Menu actions still use the full name.
- File icons use consistent colors and alignment across navigation, inline links, and
  File Overview. Details indents file types beneath their categories, and a stationary
  pointer keeps its tooltip when a refresh leaves the legend unchanged.
  Inventory responses expose a new file-type registry revision and fingerprint for the
  Markdown palette change.
  The file rows and counts are unchanged.
- Offline Mermaid diagrams use DOMPurify 3.5.0 and host-controlled sanitizer options.
  This includes the fixes for
  [GHSA-qm7q-q8h9-jg8q](https://github.com/advisories/GHSA-qm7q-q8h9-jg8q) and
  [GHSA-hrxw-jjj6-2g2j](https://github.com/advisories/GHSA-hrxw-jjj6-2g2j).
- Plugin data hooks send `X-Content-Type-Options: nosniff`. Hooks that serve JavaScript
  or CSS must send the matching media type.
  See [Python Data Hooks](docs/plugin-sdk-reference.md#http-headers).
- Quick Search shows newly indexed file matches while pull requests are still loading.
- Use shared breathing placeholders and quiet progress marks across GitHub, file views,
  collection scans, and diagnostics.
  Keep existing results, scan counts, and actionable notices visible as updates arrive.

### Performance

- **Startup stylesheet delivery:** Prepare the installed KPress token stylesheet before
  serving, so its first request does not repeat a file read or wait for compression
  alongside the inventory.

- Reduce scheduling overhead for file inventory progress and directory reads.

- Size the first Treemap draw after laying out its legend.
  Preserve the map and hover state when resize notifications leave the drawing area
  unchanged.

- Keep the current Bytes preview when a pane resize leaves its line breaks and line
  height unchanged. Reflow loaded bytes when the available layout changes.

- Avoid importing `softschema` on the server startup path when `inventory_max_files` is
  configured in `config.yml`, decoding standard portable YAML configs through PyYAML’s
  event parser and falling back to `softschema` only for edge cases.

### Guidelines and Content

- The Metabrowser agent skill points to the installed manuals for workflows such as
  presenting files, reading logs, and preparing guided reviews.
- The README, CLI help, and agent manuals explain how to verify a CLI install with
  Doctor, when GitHub CLI is needed, and how to check repository access after sign-in.

### Documentation

- The README shows the recorded Metabrowser demo with a reduced-motion still and a link
  to the MP4. The demo targets use the pinned `vidtk-cli` npm package.
- The [documentation index](docs/README.md) separates installation and everyday
  workflows from CLI references, plugin authoring, and development guides.

[Full commit history](https://github.com/jlevy/metabrowser/compare/v0.16.0...v0.17.0)

## 0.16.0

- Guided review authoring checks flag mixed outlines in pull request and stack guides.
  Published mixed guides keep their order and remain readable.

- Skip the unused Source Sans font preload when the saved font set is System.

- Keep estimated line counts compact in the Stack Overview row and explain why a
  comparison omits member pull requests.
  If Git cannot verify a member’s commits, report that separately from a confirmed
  omission.

- GitHub catalogs, file lists, stack metadata, and readiness reads recover from stalled
  requests without blocking later work.
  Retry repeats the failed operation, drawn files stay visible, and closing a view
  releases its metadata waits without interrupting shared comparison downloads or work
  already admitted by the server.

- A pull-request page offers Retry when its record read stalls.
  It keeps the displayed record and checks the server again if a refresh acknowledgement
  is lost.

- A stalled scan-progress or source-status request releases the next poll.
  A page that misses the acknowledgement of a source refresh checks its status before
  asking again.

- Inline code backgrounds sit closer to the center of the surrounding text.

- Markdown’s inline code reads slightly smaller beside the regular text in headings,
  prose, and tables.

- Show Pulls refresh failures and Retry in the shared navigation footer while keeping
  the last list available.
  Record typed refresh outcomes in Metabrowser’s event log.

- Opening a GitHub stack’s changed files fetches missing pull requests as capacity
  becomes available and offers Retry if the list cannot be loaded.
  Retry immediately repeats a failed comparison read, including after a late refresh
  reply.

- Pull request and stack change summaries stop waiting when a metadata request times
  out, allowing other summaries to load while retaining the normal retry delay.

- A stalled request can no longer keep a stack’s changed files loading indefinitely.
  Slow comparison downloads retain their normal lifetime.

- The event log shows how many pull requests a GitHub stack is waiting for and whether
  each requested refresh started work.

- Show a readable destination URL when hovering over an external link, including the
  domain and the part of the URL that identifies the page.

- File link tooltips always show the full path within the served root.
  They show a document title from front matter and use the file header’s size and age
  styling.

- Resolved file links use the navigation row’s file icon and color.
  In prose, a thin space separates destination icons from their labels as links wrap.

- Open matching GitHub links such as `//github.com/owner/repo/blob/main/README.md` in
  Metabrowser even when their Markdown source omits the URL scheme.

- Explain how to upgrade `metab` when an existing cache or configuration uses a newer
  format. Report newer cache formats from `metab --doctor`.

- Inspect repository cache size and recorded age with `metab --cache-list`. Preview or
  apply selected cleanup with `metab --cache-clean`, while preserving configuration and
  Open Recent.

- Opening a pull request’s Changes from its page no longer flashes a loading spinner.
  The page now loads the diff’s remaining modules along with its comparison, and the
  spinner waits longer when everything Changes needs is already read, since what is left
  is drawing.

- Switching to Pulls, or opening a pull request that moves the list, now shows each
  row’s and each stack’s change line with the row, instead of a placeholder for each
  while the lines are read: the tab reads them ahead while it is hidden, and reads a
  newly drawn row’s line at once rather than after the page’s own reads.

- A pull request selected in Quick Search now opens with its guide and changes already
  drawn: the selection warms its page before Enter.

- Quick Search on a pull request far down the Pulls list now also reads ahead the change
  lines of the rows around it, and of their stacks, so the list that moves to the pull
  request on Enter paints them with its rows instead of a placeholder for each.

- The first pull request opened after the server starts no longer shows its guide
  loading: listing a GitHub repository’s pull requests now readies what a pull request’s
  page needs (the code that reads guides and the Markdown renderer) in the background.

- Switching to Pulls now opens its top pull request with its diff summary already drawn:
  the hidden tab warms the pull request it lands on, and one picked in Quick Search,
  from the cache, with no GitHub request.

- On macOS, quitting Metabrowser or closing its CLI input now stops Git and GitHub CLI
  helpers that start during shutdown and releases the fetch locks they hold.

- A tree or catalog the inventory could not read at one version, because the files kept
  changing through every bounded attempt, now answers HTTP 503 with a `Retry-After`
  header and the body `{"error", "code": "inventory_version_moved", "retry_after_s"}`,
  instead of an internal server error.
  Any other inventory error a route meets, such as a request still running when the
  server shuts the inventory down, answers 503 with the code `inventory_unavailable` and
  no retry hint; a folder’s file view answers the same instead of a degraded preview.
  `metab --walk` stops with an error naming the code, `metab --show` of a folder stops
  with the code and its sentence and exits 1, instead of showing an error envelope and
  exiting 0, and `metab --api` prints the 503 body and exits non-zero.

- The event stream no longer fails when its first snapshot cannot be read, and no longer
  pauses for up to 30 seconds after a change it could not read again.
  Either way it asks the browser to resynchronize, with the outcome’s code as the
  reason, and the browser reconnects after its own backoff.

- Quick Search no longer flashes “Searching…” for an instant when you type `#`, or shows
  it while you are still typing a pull request’s number.
  It now says it is searching only when the search is actually slow.

- Switching to Pulls before its list has loaded now opens the top pull request as soon
  as the list arrives, instead of staying on the empty pane that asks you to choose one.

- Inline Markdown code uses a slightly smaller optical size derived from the surrounding
  text. The same sizing applies in documents and pull request comparisons.

- Switching to the Pulls tab for the first time opens the top pull request in the main
  pane, as Commits opens the newest commit, instead of an empty pane that asked you to
  choose one.

- A file or page you open now starts at its top.
  It used to open at the scroll position the previous page was read to, so a long README
  read halfway down left the next file showing its middle.

- A pull request with a guide opens on its guide at once from the Pulls tab: the tab
  reads the guide’s first step ahead, with the comparison, for the pull requests you are
  likely to open next.

- The Pulls tab draws a merged or closed pull request’s change line from the local
  checkout, as it does an open one’s, instead of waiting for GitHub to list its files.

- The Pulls tab asks for its first rows’ changed files while it is read ahead in the
  background, so opening it finds their change lines already drawn.

- A Pulls row no longer breathes while the background prefetch reads its pull request
  ahead of you; titles breathe only for the rows in view that are being refreshed.

- The rows a Pulls tab opens on, or that opening a pull request by number scrolls to,
  have their change lines asked for at once rather than after a half-second pause, and a
  Pulls tab read ahead in the background groups its rows by stack before it asks.

- The Pulls tab draws its rows’ change lines sooner: the server lists the pull requests
  its store can compare four at a time, and checks which heads it already has in one
  step instead of one per row.

- Quick Search no longer shows its spinner over results already shown while it is still
  checking pull requests; the pull requests that match join the list when they arrive.

- A pull request’s Docs tab is read ahead with the rest of the page: once the page knows
  the pull request changes a document, its Docs comparison is read while the reader is
  on another tab and kept for the document, so Docs opens without reading it again, and
  a second visit draws it with no request.

- A pull request page says “Refreshing…” only when the refresh is news: GitHub changed
  the pull request since it was cached, or you asked for the refresh.
  A routine check of a pull request nothing says changed, such as one merged a day
  earlier, runs quietly.

- A pull request’s Docs and Changes tabs open on their first screen of rendered
  documents without reading them again: the page reads them ahead, in the view each tab
  opens a document in, and keeps them for the document, so neither tab shows its spinner
  for them.

- Show stack status and failures in consistent notice boxes, link omitted pull requests
  to their changes, and show an accessible progress bar while stack members load.

- The Markdown table of contents docks at 70 rem of preview width.
  Wide tables use the space beside the rail and scroll within their own area when
  needed. The docked rail fades in, and the drawer uses the app’s disclosure motion.
  Widening the pane closes an open drawer so it stays closed if the pane narrows again.

- Inline code matches the apparent size of surrounding text in rendered Markdown,
  including pull request descriptions, headings, and table cells.

- Folder plugins can discover related files through the same bounded content API in a
  working tree and a cached Git revision.
  SoftSchema collections now open their Table view at a selected revision and keep row
  links on that revision.

## 0.15.0

- Skip work on closed Folder Overview Details during indexing.
  When opened, Details shows the latest file-type totals and continues updating with the
  scan.

- Frontmatter Tree and Source fit short excerpts to their content and scroll longer
  excerpts within the pane.
  Tree opens at the document’s top-level fields, and Source supports horizontal
  scrolling for long lines.

- Size inline code to match its surrounding Markdown text in headings, prose, tables,
  and rendered comparisons.

- Display valid YAML dates and timestamps in Values and Tree and preserve their exact
  tokens in Source.

- Speed up Quick Search for filenames in large repositories by rejecting impossible
  matches before ranking and removing timer delays between scan chunks.

- Use regular text for YAML and JSON keys in Source and syntax-highlighted diffs,
  matching Values and Tree.
  Rendered YAML code fences use regular text for plain keys.

- Markdown Frontmatter and structured code fences use keyboard-accessible Values, Tree,
  and Source tabs.

- Markdown Frontmatter opens in Values and keeps the first draw short.
  Choose More to reveal additional fields.
  Values, Tree, and Source share the same vertical spacing.

- Values copy controls stay at the top of each field when long keys and values wrap.

- Markdown Diagnostics uses the same Field and Value table styling as Frontmatter.

- Rendered Markdown and other links that use the shared GitHub destination icons now
  place the icon before the link label.

- Use the shared Frontmatter disclosure and Field/Value table in rendered Markdown
  diffs, keeping additions and removals visible in Diff.

- Fix native macOS folder windows refusing fullscreen from the green window button and
  View > Enter Full Screen.

- Fit initial structured expansion to a row budget, with shorter previews in Markdown
  frontmatter Values and structured fences.
  Reusable renderers accept an `initialExpansion` row budget and depth limit.

- Give Pull, Commit, and Stack overview metadata one consistent vertical rhythm,
  including labels, change tallies, and wrapped commit references.

- Show the abbreviated value only while a YAML or JSON Values branch is collapsed.
  Use the regular text color for keys in Values and Tree, and remove duplicate Values
  row tooltips.

- Share expand and collapse motion across structured values, Markdown disclosures, file
  details, logs, and diffs.
  Respect reduced motion and keep large branches responsive.

- Use regular-weight keys and bold scalar values in structured Tree and Values views.

- Give nested rows in the YAML and JSON Values view consistent indentation and align
  continuation controls with the rows they extend.

- Click a YAML or JSON Values preview, count, or chevron to expand it in place.
  Small branches show all their rows.
  Larger branches start with up to 16 rows.
  More keeps those rows and adds up to their current number on each press.
  Collapsed previews use the source format and share the Tree’s syntax colors.

- Place source and loading actions beside their notices.

- The macOS app now requires `metab` 0.14.0 or later.
  Its PDF preview can open files in their default Mac app with this runtime.

## 0.14.0

- Keep the compact Folder Overview treemap responsive while the folder is indexing and
  when the map draws.

- Defer repository acquisition setup until a local checkout has a usable origin.

- Prepare the browser palette and main stylesheet before serving and read the checkout’s
  shell metadata together.

- Set `WATCHFILES_FORCE_POLLING=1` when starting `metab` to receive live updates on
  folders where native filesystem notifications stall.
  Polling periodically scans the served directory tree.
  Watcher status shows when the environment selected polling.

- Refreshing the pull-request list avoids an extra GitHub request when a concurrent
  status update briefly locks the cached catalog.

- Stop an isolated Markdown renderer that exceeds its memory budget and keep other
  documents available.

- The YAML Tree and record grid now share a bounded reader.
  Files whose aliases or nested values exceed the reader’s limits remain available in
  Source.

- Oversized block YAML mappings open in Values with a bounded preview.
  Completed entries retain exact copy, and the preview offers Source for the full file.

- Added a shared **Load more** action to Values for large YAML files, with a bounded
  default preview, a larger preview on request, and a direct **Open Source** action.

- Reworded the warning shown when a pull request has changed since its guided review was
  written.

- YAML and JSON use the Values tab.
  Structured Markdown excerpts number Source from line one, wrap long lines, and use
  consistent spacing above the chooser.

- Nested values show compact previews on their expand buttons.
  A structured-view failure explains the reason and offers a Source action.

- Made YAML and JSON leaf keys and values independently copyable from inline hover
  controls in Values. Complete nested values can still be copied as a block.

- Collection tables explain which scan limits or unreadable paths left the index
  incomplete.

- Made hour-based relative ages bold while preserving their existing color.

- Remove the standalone pull request link from the navigation footer.
  Use Back to return to a previously visited pull request.

- Keep the Table grid available for existing JSON5 record lists and YAML record lists
  with bounded aliases when exact row source ranges are unavailable.

- Show paths checked in the standard scan status while a SoftSchema collection index
  builds.

- Collection Tables use the same scan status as Files and the same linked table catalog
  as SQLite. Collection records have copyable links and working source-file links, with
  return controls in the shared table toolbar.

- Folder Table appears before Treemap when the folder offers both views.

- Markdown frontmatter uses the shared Values, Tree, and Source views.
  Source numbers the excerpt from line one and preserves its original whitespace when
  copied.

- Markdown’s top-level YAML and JSON code fences can open the same three views.

- Offer a Table view for folders of SoftSchema records, with contract counts, linked
  records, source files, and validation details.

- **App contract:** `metab --plugins --json` lists the built-in SoftSchema plugin and
  its Structured and Table dependencies.
  The macOS app displays discovered plugins from this list.

- Standalone JSON and YAML files open in Values with nested data, paging, and document
  selection. Tree and Source are available on the same tab bar, and lists of records keep
  the shared grid.

- Values previews nested JSON, YAML, and Markdown frontmatter and expands branches in
  place. The copy controls are available on hover or keyboard focus.

- **A pull request’s status speaks one visual vocabulary.** Merge conflicts are orange,
  a tone of their own (Primer’s severe), so they never read as failing checks, which
  stay red, and they take a glyph of their own, a conflicted branch, in place of the
  warning triangle. The pull request page’s status chips now lead with the glyph the
  Pulls tab, the stack menu, and the stack page draw alone for the same meaning: the
  header’s readiness chip, each Merge status row, and each check in the Checks tab,
  whose marks are all circles, as GitHub draws a check run’s. Ready to merge is a double
  check, a rule’s block a shield, and leaving the merge queue a list with a cross.
  `metab` reports each Merge status requirement’s tone beside its status.
  See
  [Pull Request Status Vocabulary](docs/design-system.md#pull-request-status-vocabulary),
  which sets each mark beside the one GitHub draws.

- **The freshest file age is amber.** “Just now”, “<1m”, and the Live badge move from a
  bright orange to a warm amber a step before the minute tier’s yellow, so they still
  stand out but no longer compete with a merge conflict’s orange
  ([File Age](docs/design-system.md#file-age)).

- Show the last pull request or catalog refresh in the navigation’s Refresh tooltip,
  with the provider, duration, request count, and response size when measured.

- **A link’s own title moves into its link card.** A link in a Markdown file or a
  folder’s README that carries a title its author wrote, as
  `[setup](setup.md "How to set it up")` does, now shows that title in its link card, in
  quotation marks as the author’s, rather than as the browser’s own tooltip beside the
  card, so the reader sees one tooltip; so does a link to another site.
  An image’s title inside such a link moves into the card the same way, and an image the
  page does not load, inside it, has its address in the card in place of a tooltip of
  its own. The tooltip a link to the branch being browsed was given, “Open the
  corresponding path in the currently served working tree”, which never showed in
  rendered text, is gone: the link’s card says it opens in the served working tree.

- **Plugin SDK:** the runtime `metabrowser.loadRepositoryLinks()` answers registers each
  link its `enhance` reads through the page SDK it is given, whose `previewLink` and
  `forgetPreview` give the link its link card and take it away, with the element it was
  given as the link’s root, for a target the resolver opens here, a rendered diff’s link
  to a file of its head (`view-head`), or a page on another site
  (`{kind: "external", url}`); its unreleased `WORKING_TREE_TITLE` is gone
  ([Data and Navigation](docs/plugin-sdk-reference.md#data-and-navigation)). The runtime
  has not been released, so `PLUGIN_SDK_VERSION` is unchanged.

- **A screen reader still reads a link’s title.** A title that moves into the link card
  stays with assistive technology, as the link’s description, or as its name where
  nothing else names it, as for a badge whose image says nothing, and the link is as its
  author wrote it again once its card goes.
  A plugin hands a link’s titles to its card with
  `metabrowser.takeAuthorTitles(anchor, authorTitle)`
  ([Data and Navigation](docs/plugin-sdk-reference.md#data-and-navigation)).

- **Link cards on every page.** A Markdown document’s links to files and folders, and
  its links to other sites, now have their link cards in a folder with no GitHub
  identity too, and so do a commit message’s links in a repository without one.
  The card’s code loads when the pointer first rests on a link, so a page no longer
  waits for it to show its links, and that first card still comes up on time.

- **An outside link’s card names where the browser goes.** Its address is read against
  the page’s own, as the browser follows the link, so an address that opens a file
  beside the document, as `http:example.com` does on the local server, has no card and
  keeps its author’s title, as does an address too long to read.

- **For plugin authors:**
  `metabrowser.previewLink(root, anchor, target, { authorTitle })` gives a link in
  authored text its link card on any page, and `forgetPreview` and `disposePreviews`
  take cards away
  ([Data and Navigation](docs/plugin-sdk-reference.md#data-and-navigation)).

- **A link to the served folder’s root names it as its view header does.** Its link card
  names the folder by its own name, on a plain folder too and on a checkout cloned under
  a folder name of its own, as a worktree is, rather than by the repository’s.

- Moving the pointer straight from one link onto the next no longer leaves the first
  link’s card up beside the second for as long as the pointer rests there.
  The second link’s card now comes up at its own place.
  The same goes for any element with a short tooltip, such as moving from one onto a
  word inside the next one.

- A link card whose title the page reads in time now comes up on the tooltip’s own delay
  with the title in it.
  It used to start the delay over, so a title read quickly delayed the card by more than
  half a second ([A Tooltip Holds Still](docs/design-system.md#a-tooltip-holds-still)).

- **The link card.** A link in rendered text that opens a page in Metabrowser has one
  tooltip, the link card: what kind of object it opens and which, “Pull request #12 ·
  Changes · src/app.py”, its title where the app knows it, and that it opens here, or,
  for a link to a branch, in the served working tree, or at the served revision on a
  pinned revision or a mirror.
  A link to another site has a card of one line saying where it goes, “Opens example.com
  in a new tab”, since no status bar shows its address in the macOS app.
  It appears when the pointer rests on the link and never on focus or a touch, and a
  rest also starts loading what the link opens.
  A card never repeats the link’s own words, and shows a pull request’s state only where
  its data says it. Tooltips on links follow one rule everywhere
  ([Tooltips on Links](docs/design-system.md#tooltips-on-links)).

- **Links to commits, the pull request list, and other pull requests open in place.** A
  plain click on a link in a Markdown file, a folder’s README, a pull request’s or a
  stack’s text, a commit’s message, or a rendered diff that names a commit’s page, the
  list of pull requests, or another pull request now opens that page in the app, with
  its tab in front and its row revealed, instead of loading the page again and losing
  the app’s state. A modified or middle click still opens the link as the browser does.

- **Plugin SDK:** `metabrowser.navigation.openRoute(href)` opens an in-app page other
  than a file’s in place by the address a link to it carries, `/pull/…`, `/stack/…`,
  `/pulls`, or `/commit/…`, and answers whether it did, so a plugin leaves the click to
  the browser when it answers `false`
  ([Data and Navigation](docs/plugin-sdk-reference.md#data-and-navigation)). The method
  is additive, so `PLUGIN_SDK_VERSION` is unchanged.

- **A rendered document in Changes and Docs opens a GitHub link to the branch in
  place.** In a pull request’s Changes or Docs, a link in a Markdown file to a file or
  folder on the branch or commit being browsed, such as
  `github.com/<owner>/<repo>/blob/<branch>/docs/setup.md`, opens it here while the page
  shows the pull request’s head, as it does when you open the Markdown file itself.
  Away from the head, beside a checkout, or once another tab serves something else, it
  stays the GitHub link the document wrote, so a link never opens another commit’s files
  ([Links in a Pull Request’s Text](docs/reference-plugin-github.md#links-in-a-pull-requests-text)).
  A relative link to another file of the head, such as `[setup](setup.md)`, now opens in
  place on a plain click at the head too, where it loaded the page again and lost the
  app’s state.

- The Refresh tooltip shows the last source fetch.
  The navigation footer appears for refresh progress, source issues, and revision
  actions.

- Prepare the first Commits page in the background when the server opens a repository.

- Show a selected pull request’s Conversation while the checkout’s Git store is still
  being acquired.

- Keep the previous preview visible while an image opens, then show the image when it is
  ready to paint.

- A selected pull request’s Conversation can take the next free provider slot during
  initial Git acquisition.
  Existing requests keep running and background work continues after a bounded number of
  selected reads.

- Each `gh` call’s record in the event log now says which lane its work served: a page
  on screen or a reader’s own action (`visible`), what the session reads for that page
  without showing it, the attended pull request and the list behind a pull request page
  (`attended`), the prefetch (`prefetch`), or the catalog’s scan when it is due by age,
  its backfill, the scan of every open pull request’s status, and the cores walk
  (`background`). `GET /api/plugin/github/gh-requests` adds up the calls for each lane
  as well, and no longer lists the lane among what the log does not hold
  ([The Request Report](docs/project/architecture/arch-plugin-github.md#the-request-report)).

- `POST /api/plugin/github/pulls-refresh` takes an optional `"lane"`, `"visible"` (the
  Pulls tab’s ask, and the default) or `"attended"` (a pull request page’s ask for the
  list behind it), which the probe, the catalog’s pages, and the scan it starts record.

- `GET /api/plugin/github/gh-requests` now says how long each `gh` call waited for a
  network slot just before it started, where it said how long the spans the calls ran in
  waited (`queued` counts `waits`, not `spans`); `order`, how many of a less urgent
  lane’s calls started while a more urgent call asked before them waited for a slot or
  ran; `repeats`, each read that repeated an identical one, as `gh api user`; and, in
  `in_flight`, the most spans with a call in flight at once and the most of them holding
  a network slot. Each `gh` call’s record says how long its span had waited for slots as
  it started (`parent_queued_ms`)
  ([The Request Report](docs/project/architecture/arch-plugin-github.md#the-request-report)).

- A scripted session of browsing pull requests,
  `explorations/performance-loop/github_browsing.py`, runs against the in-process
  stand-in in `tests/test_github_browsing_benchmark.py`, which holds its request report
  to the merge readiness plan’s invariants, and against a running server with
  `github_browsing.py live --url …`; a live run against this repository is recorded in
  [GitHub Requests While Browsing](explorations/performance-loop/github-requests/README.md).

- **Chips show whether they are clickable.** A chip you can click, a pull request’s
  readiness badge, a branch or tag chip, a table’s reference, or the chip that stands
  for an image a document does not load, shows the pointer and takes a darker ground
  under it, or a lighter one in the dark theme, and is never underlined: the readiness
  badge and an image’s chip underlined on hover, and a table reference’s ground matched
  its row’s. A static chip, a state, a check, a label, or a tag, shows nothing under the
  pointer, and a front-matter error’s badge no longer shows the help cursor
  ([Clickable and Static Chips](docs/design-system.md#clickable-and-static-chips)).

- Branches and Remotes open at the top with primary and default branches above other
  branches. Both groups are sorted by the date of their latest commit.

- A one-shot `metab --api` request now finishes every job its work starts before it
  exits, where it used to stop any that started while it was waiting: a
  `POST /api/plugin/github/pulls-refresh` whose look at the mirror found a base branch
  moved now completes the status scan that look starts, so the next
  `GET /api/plugin/github/pull-statuses` reports it instead of the scan before.
  The command still waits at most one Git deadline in all.

- A pull request’s refresh now reads what the requests that started or joined it asked
  for, whichever of them started it.
  A refresh of the source that found only the attended pull request’s checks due no
  longer reads its whole record from GitHub when a rate-limit hold was noted while it
  waited, and a retried commit fetch, a commit the mirror lacks, or a link into the pull
  request reads the record, and so brings its newer head, even when a visible page’s own
  ask joined the same refresh or was refused as one too many just before.

- The event log no longer counts a conditional read GitHub answered unchanged as a
  failure: `gh` exits 1 on an HTTP `304`, so every cache check that found nothing new
  ended its `gh` span failed and filled `/api/event-log/failures` with “gh: HTTP 304”.
  It now ends answered; a refusal GitHub answered (`4xx`, `5xx`) still ends failed.

- `GET /api/plugin/github/gh-requests` reports what the servers sharing the event log
  asked of GitHub over a window, an hour by default: the `gh` calls for every call, for
  each budget they were charged to (a reader’s own action, automatic, speculative, and
  the cores walk), and for each job they ran in, with the HTTP statuses GitHub answered,
  the `core` calls and GraphQL points spent, the share answered `304`, `gh`’s median and
  95th percentile time, the calls that repeated an identical one, how many ran at once
  over time, and how long their jobs waited for a network slot; and what the log does
  not hold, such as when a page first showed GitHub’s answer.
  `metab <folder> --api '/api/plugin/github/gh-requests?since=...&pid=...'` prints it
  ([GitHub Requests](docs/dev-realtime-debugging.md#github-requests)).

- Each `gh` call’s record in the event log now says the HTTP status GitHub answered and
  what the answer cost, the budget the call was charged to, and a fingerprint that is
  the same for two calls that ask GitHub the same thing, and its duration is `gh`’s
  alone, without reading the answer.
  A job’s `queued_ms` now counts every wait for a network slot, including those of a
  scan that takes a slot for each page
  ([The Request Report](docs/project/architecture/arch-plugin-github.md#the-request-report)).

- The Pulls heading shows the repository’s total pull requests and the open or closed
  tally.

- The Stack Overview name appears in the Pulls navigation, stack menu, and stack page
  title.

- While the Pulls tab is open, Metabrowser reads the operational status of the
  repository’s open pull requests updated last, in the tab’s order, a page of them per
  GraphQL query: whether each conflicts, GitHub’s merge verdict, its review decision,
  its checks rolled up, auto-merge, and the merge queue.
  The tab’s own refresh ask starts it when the list changed, when a fetch moved a base
  branch they target since the last scan, and otherwise periodically, and reads answers
  GitHub had not finished computing once more a little later.
  `GET /api/plugin/github/pull-statuses?numbers=<n>,...` answers each named pull
  request’s status and verdict from the cache, or why it has none, and how the last scan
  ended; `metab <repository> --api '/api/plugin/github/pull-statuses?numbers=...'`
  prints it
  ([Operational Status](docs/project/architecture/arch-plugin-github.md#operational-status)).
  A pull request the last scan did not read, one past the last updated it reads or no
  longer open, has no verdict from an older scan: it is answered `not_scanned`; one
  whose status was observed against another base than its row’s, before a retarget was
  read, is answered `other_base`.

- A pull request page shows its checks only beside the status that counts them: after
  the Pulls tab’s scan sees a new head, a new base, or checks that moved, the page reads
  its own status and checks at once, and meanwhile shows the scan’s verdict with no list
  of another head’s checks.

- The Checks tab now classifies each check as GitHub does, from the pull request’s
  status read: a cancelled check is muted, and a stale one or one that failed to start
  is pending, as `gh pr checks` marks them.
  Its checks are listed failing first, then pending, then the rest, under GitHub’s
  summary of them, such as “Some checks are still pending”, and its last line says in
  GitHub’s words whether the pull request conflicts with its base.

- A check that finishes no longer re-renders a pull request’s conversation: the record
  no longer holds its check runs, commit statuses, or mergeability, which are its
  operational status, kept beside it.
  A change a probe finds in them reads the status alone, with one GraphQL query and no
  REST read of the record, and a full refresh asks GitHub two fewer REST requests.
  A page whose record has no status of its head, as a prefetched one has, reads one.
  Records and cores an older Metabrowser cached are read again once.
  The pull envelope’s `record` drops `pull.mergeable`, `check_runs`, `status`, and their
  `truncated` and `unavailable` parts, and `metab <pull request> --show /pull/<n>`
  prints `checks=pass:2,pending:1` by GitHub’s buckets in place of `check_runs=` and
  `statuses=`
  ([Operational Status](docs/project/architecture/arch-plugin-github.md#operational-status)).

- **Each open pull request’s readiness in the Pulls tab and on stacks.** A Pulls row’s
  last line has a column between its lines and its age with the verdict’s icon in its
  color, green when nothing blocks the pull request, yellow while it waits, red when its
  author must change something, and, where the tab is wide enough, the verdict’s words
  after it, such as “Merge conflicts”; a screen reader hears them after the row’s state.
  A stack’s member, in the stack menu and on the stack’s page, ends its line with the
  same icon. A closed or merged pull request shows none, and so does an open one GitHub
  has not yet been asked about for its head.
  The tab reads every row’s verdict from the cache in one request, and again when the
  scan of every open pull request’s status starts or ends, however it started, when a
  pull request page beside it reads that pull request’s status, or when a row’s head or
  state moves, which draws no verdict until GitHub’s is read for the new one; every
  surface that shows a pull request holds one answer of it, so a Pulls tab mounted again
  or a stack menu draws the icon at once, and none of them reads it in turn; the column
  takes a little of the narrowest tab’s room, where a row’s lines may give way to an
  ellipsis ([The Pulls Tab](docs/reference-plugin-github.md#the-pulls-tab),
  [A Pull Request’s Readiness](docs/design-system.md#in-the-pulls-tab-and-on-stacks)).

- A pull request’s refresh now also reads its operational status from GitHub with one
  GraphQL query: whether it conflicts, GitHub’s merge verdict, its review decision, its
  checks with whether each is required, auto-merge, and the merge queue.
  The status is kept beside the record, never in it, so a check that finishes changes no
  record, catalog row, or core.
  The pull envelope (`/api/plugin/github/pull`) answers it as `status`, the head’s
  checks as `checks`, and the verdict on them as `readiness`, such as Ready to merge,
  Merge conflicts, Checks failing, or Checks pending, with one requirement for each row
  of GitHub’s merge box; a closed or merged pull request has no verdict.
  `metab <pull request> --show /pull/<n>/checks` prints the verdict and each
  requirement’s status.
  The checks are listed and counted as `gh pr checks` lists them, the latest run of each
  check by its name, workflow, and event, and the verdict’s checks sentence counts that
  list, naming the required ones beside the failing and the cancelled.
  A block GitHub reports while every required check passes is shown as Blocked, never as
  checks pending or failing.
  A status observed before GitHub retargeted the pull request, as it does when the layer
  below in a stack merges, is not shown as current: the verdict is Checking until the
  status is read again.
  A renamed repository’s status is read under its new name.
  A status read that fails leaves the record and the status read before it, and the
  envelope names why as `status_unavailable`, unless a read that began later succeeded
  ([Operational Status](docs/project/architecture/arch-plugin-github.md#operational-status)).

- The repository’s pull-request catalog gains a table for those statuses, which the
  first write after an upgrade adds to a catalog an older Metabrowser wrote, keeping its
  list, and an older Metabrowser sharing the cache leaves a newer catalog as it is and
  says to upgrade.

- An open pull request’s page says whether it can merge, in GitHub’s words: a badge
  after its state, such as **Merge conflicts**, **Checks pending**, or **Ready to
  merge**, green, yellow, or red as GitHub’s CLI colors it, whose tooltip lists what
  stands in the way and which opens **Checks**. The badge keeps one width whatever it
  says, so nothing in its row moves as checks finish, and in a narrow pane it is the
  verdict’s icon alone, so the dates beside it keep their room
  ([A Pull Request’s Readiness](docs/design-system.md#a-pull-requests-readiness)). A
  verdict is shown only beside the state it was judged in: where the Pulls tab learned
  of a merge or a draft before the page’s own copy did, the page shows the new state and
  no verdict until it reads one.

- The **Checks** tab opens with **Merge status**: the verdict, then a row for each thing
  GitHub weighs, conflicts, checks, reviews, being up to date, the base branch’s rules,
  and the merge queue, each met, waiting, unmet, or unknown and linked to where to act
  on it, and a row while auto-merge is on.
  It replaces the conflicts sentence that ended the tab
  ([Reviewing Pull Requests](docs/reference-plugin-github.md#tabs)).

- A check a rule on the base branch requires is marked **Required**, and pending checks
  are the same yellow as everything else that waits.
  Before the page has read a pull request’s list of checks itself, as after the Pulls
  tab counted them, **Checks** shows GitHub’s summary and says the list is being read.

- The Pulls Refresh tooltip shows the last refresh time and duration on their own.

- Rendered Markdown diffs build each side faster: the projection now asks KPress 0.3.11
  to sanitize without the diagnostics no diff shows, which were most of the sanitizer’s
  time.

- Show the Pulls list’s last successful refresh and its duration in the navigation
  Refresh tooltip. The button gives immediate spinner feedback, and the Metabrowser event
  log records refresh timings.

- Keep the folder treemap visible while Refresh reads new data, and preserve the
  selected cell when the new map arrives.

- The Files and Commits source tooltip shows the full checkout path for disk views and
  the last successful sync for mirror views.
  The working tree follows changes to the checked-out branch or detached commit.

- Sort the Pulls navigation column by latest activity in Open, Closed, and All.
  A stack uses its most recently updated member and appears among standalone pull
  requests.

- Open exactly the rows counted by each back-reference and show readable record names in
  SQLite and fSQLite record headings and relationship filters.

- A stack page’s rendered diff reads the stack once per file, not twice, and the time a
  request spends deciding whether its snapshot is still served is recorded as the
  `admit` Server-Timing phase.

- Add a `yaml-accelerator` extra for faster SoftSchema validation on supported CPython
  builds, and report the active parser in `metab --doctor`.

- **App contract:** The Check Setup report includes the SoftSchema YAML parser mode.

- **Links in rendered text open in Metabrowser.** A pull request’s description,
  comments, reviews, and Guided Review notes, a commit’s message, a Markdown file, and a
  folder’s README now open a `github.com` link into the repository you are browsing in
  Metabrowser whenever it has the same page: the repository’s root, a pull request and
  its Changes and Checks, a commit, the list of pull requests, and a file or folder on
  the branch or commit being browsed.
  A path such as `docs/plan.md` in a pull request’s text, which GitHub resolves to a
  page that does not exist, opens that file at the pull request’s head: in place when
  the head is served, in Changes when the pull request changes the file, and on GitHub
  otherwise. A link in a rendered document in Changes or Docs to another file of the head
  opens it on GitHub when Metabrowser serves another revision, where it was plain text.
  A link to another branch, a tag, an issue, or a comment stays a GitHub link
  ([Links in a Pull Request’s Text](docs/reference-plugin-github.md#links-in-a-pull-requests-text)).

- On a mirrored repository, a `github.com` link into the branch being browsed opens in
  the same tab, as a relative link does, rather than in a new one.

- **A Markdown file too large to show rendered no longer holds up the files after it.**
  In a pull request’s Changes, a document whose two sides are over the rendered view’s
  size limit is now refused from the sizes alone, before either side is read.
  Reading a 566 KB document’s sides first took 260 to 380 ms on a loaded machine, and
  the next file’s rendered view waited behind it.

- **The request log says where a rendered diff’s time went.** A pull request’s
  rendered-diff request now records the time it waited for the projection slot
  (`queue`), for the Markdown process to start (`start`), for the comparison (`read`),
  and for the projection (`render`), in `Server-Timing` and the event log.
  The Markdown process’s start is its own event-log job.

- **A diff no longer moves under the reader when a rendered document arrives late.** On
  a pull request’s Changes and Docs, and in any diff with Markdown, YAML, or JSON files,
  a file near the first screen whose rendered view was slow showed its Source first and
  then swapped it for the rendering, which moved every file below it, sometimes under a
  press already aimed.
  Such a file now shows its bar and its progress mark until its rendered view comes, and
  the files after it show only then, in the places they keep.
  A file whose rendered view is still not there a short while after the diff opened
  shows Source and keeps it, with Rendered to choose.

- **A press in a menu that brings no click no longer keeps the menu open** against focus
  that arrives outside it afterwards, as from an assistive technology or a native menu
  command. Such a press, on a disabled row say, is over a moment after the button comes
  up, and at once when the browser takes it for a scroll or a context menu
  ([Every Menu Closes Alike](docs/design-system.md#every-menu-closes-alike)).

- **Plugin SDK:** `filterControls.bind` answers for every dropdown inside the element it
  is given, so bind each control’s own element and not a region that holds another bound
  control ([Menus](docs/plugin-sdk-reference.md#menus)).

- **A file folded in a guided review stays folded.** A file’s card you fold in a step is
  still folded when you come back to the step, with Next and Back or from another tab,
  and when the page refreshes the step.
  New commits on the pull request open every file again, since its files may have
  changed.

- **A guided review’s file cards are built from the bar Changes draws.** In a pull
  request’s or a stack’s Guided Review, each file’s card now takes its bar and chevron
  from the one builder a file in Changes uses, so the two look and act alike: the bar
  shows the pointer a file’s bar does, and a card’s one-line notice keeps its inset when
  the card is open ([Diff File Bar](docs/design-system.md#diff-file-bar)).

- **Plugin authors:** the diff plugin’s `guidePatchDrawer().disclose(section, folded)`
  makes the bar and chevron that fold a file’s card in Changes and returns them, for a
  page that draws its own card; it no longer takes a bar and a trigger the page built
  ([Declared Dependencies](docs/plugin-sdk-reference.md#declared-dependencies)).

- Use **Diff**, **Excerpt**, and **Full** across comparisons and guided review file
  blocks. Rendered files keep a per-file **Rendered** | **Source** choice.
  Set the default source layout in the Metabrowser menu and switch it in the comparison
  toolbar.

- **A diff’s File type menu filters again in the macOS app and Safari.** Choosing
  Documentation, or any group, family, or extension, in the File type menu of a pull
  request’s or a stack’s Changes did nothing there: the menu closed and the diff kept
  every file. WebKit gives focus to the preview pane on a press on a button, and since
  menus began closing alike, that focus arriving outside the menu closed it under the
  press, before its click.
  Focus that a press in a menu moves is now that press’s own
  ([Every Menu Closes Alike](docs/design-system.md#every-menu-closes-alike)).

- **The File type menu stays open after a choice** in every browser, so several types
  can be chosen in turn.
  A diff with Markdown files closed it as each choice mounted.

- **The Whole stack row’s chevron sits right after its line counts.** In the Pulls tab,
  the chevron that opens the stack’s files follows the stack’s line counts directly, as
  a pull request’s row’s does, and the two never wrap; where the row is narrow, the
  counts shorten to an ellipsis and the chevron stays.

- **The stack page’s list of pull requests has no border.** The list the stack page’s
  pull request count opens sits on the page like the Diff summary’s files; the bordered
  look is the stack menu’s.

- **A stack’s pull requests sit beside its Whole stack row again, one level in.** Under
  a stack’s row in the Pulls tab the Whole stack row comes first and each pull request
  follows it at the same level; none is nested under Whole stack, and nothing on that
  row hides them. The stack’s row keeps its size and age, “Stack #286 · 4 pulls”
  ([Stack Groups in the Pulls Tab](docs/design-system.md#stack-groups-in-the-pulls-tab)).

- **Whole stack expands the whole stack’s changed files.** The row reads “Whole stack ·
  +1,234 −567” with a chevron after the lines, as a pull request’s row ends, and no
  chevron before it. A press on the lines or the chevron lists every file the stack
  changes under the row, the files the stack’s page shows in its Diff summary, and a
  press anywhere else still opens the stack’s page.
  Space, Right, and Left on the row open and close the files as they do a pull
  request’s; Enter opens the page.
  The files are read when first opened.

- **A branch or tag chip is one size everywhere.** A chip’s name was a little larger on
  a commit’s page and in a pull request’s header than in the navigation’s Commits list,
  in a box of the same height, so it sat low in the box there.
  A chip now has the navigation’s size in every place it is drawn, with its name
  centered the same way ([Branch Chips](docs/design-system.md#branch-chips)).

- The Commits graph’s lanes are a third narrower, so a history with many concurrent
  branches and merges takes less of the navigation pane’s width.
  Dots still clear every neighbouring lane’s line.

- **Lean is a known language.** `.lean` and `.hlean` files are the Lean family, in
  GitHub’s Lean blue, across the Files filter, Overview, the Treemap, and file icons.
  Their Source views and diffs highlight Lean 4 through a port of the official Lean 4
  grammar from `leanprover/vscode-lean4`, with `sorry` and `admit` marked as warnings,
  and Markdown fences tagged `lean4` highlight as before.
  [Adding a Language](docs/plugin-adding-a-language.md) is the recipe for the next one.

- A stack’s page in a narrow pane now tells its state badges apart by their words: a
  tally of all four states leaves out each badge’s “Pulls”, “12 Merged”, where every
  badge was cut to “12 Pull…”, and a badge or an author’s name cut short says itself in
  its tooltip ([The Stack Page](docs/design-system.md#the-stack-page)).

- A stack whose comparison was kept without a size, by an earlier version or after a
  measurement ran out of time, now gets its size on the next read, instead of only after
  a member moves.

- **A stack’s row in the Pulls tab says how big and how fresh the stack is.** It reads
  “Stack #286 · 4 pulls”, the number bold, with the age of the stack’s most recent
  change at the row’s end, whether the stack is open or closed.
  The age is the newest update among the stack’s pull requests in the list.
  The lines the stack changes moved to its Whole stack row
  ([Stack Groups in the Pulls Tab](docs/design-system.md#stack-groups-in-the-pulls-tab)).

- **Whole stack holds the stack’s pull requests.** The row under an open stack reads
  “Whole stack · +1,234 −567” and has a chevron that hides and shows the stack’s pull
  requests, which sit a level further in and are shown by default.
  A press on the chevron toggles them; a press anywhere else on the row still opens the
  stack’s page. Right and Left walk the levels as in a tree: Right on Whole stack shows
  the pull requests or goes to the first, Left hides them or goes to the stack’s row,
  Left on a pull request goes to Whole stack, and Space on Whole stack now shows or
  hides the pull requests instead of opening the stack’s page, which Enter opens.
  Opening a pull request that is hidden reveals it.

- The Metabrowser skill’s stack guide recipe now says to wait until the stack’s
  `.lacking` is empty before citing its files, to split the layers step of a stack with
  more layers than a step’s reference limit, and that a stack guide’s pins are always
  the whole stack’s pair.

- The branch and tag chooser of a local checkout has four tabs, **Working tree**,
  **Branches**, **Remotes**, and **Tags**, and opens on the one that holds what the page
  shows. The Working tree tab has one entry, which names the branch your files are on;
  choosing it, or clicking the tab from a branch’s or tag’s page, shows the files on
  disk, and never checks anything out.
  Arrow keys along the tabs only show each tab’s list.

- The row under the Files and Commits tabs is one shape on every page: “Working tree ·
  main” for the files on disk, and the branch, tag, or commit alone for anything else.
  The word “Revision” and the “← Working tree” button are gone.

- A checkout’s row follows its branch: when you, or an agent, check out another branch
  or detach `HEAD` in a terminal, the row and the Working tree tab name it within about
  a second, without a reload.

- **Refresh** on a checkout’s working tree reads your files and history again and then
  fetches the origin in the background, so Remotes and Tags are current; it used to
  fetch nothing there.
  An open chooser list is read again in place
  ([The Ref Selector](docs/design-system.md#the-ref-selector)).

- **A stack’s page has a pull request’s header for the whole stack.** Under the title, a
  badge for each state its pull requests are in, such as **2 Pulls Open**, then when one
  was last opened and last updated; their authors and the commits they want to merge,
  with when the stalest was fetched; the branches; every pull request’s labels, each
  once; and the commits, files, and size of the stack’s change.
  The pull requests themselves now sit under a **2 Pulls** toggle just above the Diff
  summary, closed at first as the Diff summary is
  ([The Stack Page](docs/design-system.md#the-stack-page)).
  `GET /api/plugin/github/stack` answers `states`, `opened_at`, `updated_at`, `authors`,
  `mergers`, `fetched_at`, `labels`, `commits`, and `size` for them, the size its
  combined comparison’s own; `GET /api/plugin/github/stacks` answers each member’s
  `labels`, from which the page decides its labels row at first paint.

- In the Pulls tab a stack’s row no longer has a stack icon: its label starts where its
  pull requests’ icons do, and its **Whole stack** row, in the Pulls tab and the stack
  menu, carries the icon in the text’s ink ([Stacks](docs/design-system.md#stacks)).

- Refresh is now one circular-arrow icon at the top of the navigation pane, just before
  the Metabrowser menu’s gear, on every page and under every tab, where the Pulls
  toolbar’s text button was.
  One press refreshes everything the page shows, what is on screen first: the open pull
  request page or file and the tab in front, then the other tabs, so a tab you turn to
  next is already fresh.
  For a repository opened by its URL, or a branch or tag of a checkout whose origin
  Metabrowser keeps a store of, it fetches from the origin first; on a checkout’s
  working tree it reads the files and history again without a fetch.
  It dims while what is on screen refreshes, and its key is `1` under every tab, so the
  Files filters and the Pulls state chips now start at `2`.

- The “Fetched 3 min ago” line at the foot of the navigation pane is no longer a button:
  Refresh at the top is the one way to fetch again
  ([Refresh, Retry, and Reload Page](docs/design-system.md#refresh-retry-and-reload-page)).

- **Guided Review shows each step whole, and nothing in it moves.** A step appears in
  one change, once its text, its excerpts, its documents’ rendered layers, and on the
  overview the description are drawn, so the step list no longer drops in above the
  description, a step’s card no longer empties and grows back, and a document no longer
  shows its source before its rendering.
  The step a reader leaves stays on screen until the next one replaces it.

- **Guided Review reads ahead of the reader.** A pull request’s page reads its guide’s
  first step while the reader is on another tab, a stack’s page while Docs or Changes
  shows, and the guide reads the steps next to the one shown, so opening the tab or
  moving one step shows the step at once.
  What a guide has read is kept while the page is open, so leaving the tab and coming
  back reads nothing again ([Guided Review](docs/design-system.md#guided-review)).

- **The Commits tab has the branch chooser, and shares it with Files.** A repository
  opened by its URL, or a folder that is a repository’s root, shows one revision row
  under the Files and Commits tabs, and the Commits graph is the history of the branch,
  tag, or commit chosen there, as Files shows its files; on a folder’s working tree it
  is `HEAD`, its upstream, and the trunks, as before.
  A revision chosen on the Commits tab reloads the page on Commits at its newest commit,
  and a page left on a revision no longer served offers to reload on either tab
  ([Browsing History](docs/reference-git-history.md#the-commits-tab)).

- A stack’s page no longer says “This stack has changed since its comparison was drawn”
  a few seconds after it opens, with a Show the new comparison that seemed to do
  nothing. Until you scroll, click, press a key, or open a tab or a file, the page draws
  each newer comparison itself, since a stack whose pull requests’ records arrive one by
  one is catching up, not changing; and a new comparison with the same two commits and
  the same files changes nothing on the page.
  After that, one that would look different is offered with what changed, such as “#845
  has 2 new commits, #843 was merged, and #848 joined the stack.”, and Show the new
  comparison draws it and clears the notice
  ([A New Comparison](docs/design-system.md#a-new-comparison)).

- `GET /api/plugin/github/stack` takes `since`, the key of a comparison it answered
  before, keeps that comparison while a page asks, and answers `moved`: for each member
  whose head moved since, the commits its new head adds that the comparison did not
  show, or `null` when its branch was rewritten
  ([The Stack Page](docs/project/architecture/arch-plugin-github.md#the-stack-page)).

- **A stack’s Whole stack row comes first in the Pulls tab, as in the stack menu.** Each
  open stack lists its Whole stack row directly under the stack’s row, above its pull
  requests, so `J` or Right from the stack’s row reaches it first and opens the stack’s
  page; Left from it goes back to the stack’s row.
  A key that moves on to a pull request takes the current-row mark from it at once
  ([Stack Groups in the Pulls Tab](docs/design-system.md#stack-groups-in-the-pulls-tab)).

- The agent skill covers a whole stack’s guided review end to end: it finds a stack and
  its top layer from the repository’s URL, refreshes the list of stacks when a new one
  is missing, says which layers change each file so a step cites the right one, picks
  and tests ranges from the comparison’s own lines without a checkout, and hands the
  user the stack’s page, which `--present` cannot name.
  It and [Working With Agents](docs/guide-working-with-agents.md) list the `/stack/<s>`
  addresses.

- **Every age draws in its freshness ink again.** A Pulls row’s age had turned gray; it
  takes its yellow shade and weight again, as do the ages of the agents views’ session
  rows, session list, and a session’s Active time, which were gray and spelled their own
  way, “2 min ago” where every other age reads “2m ago”.
  One builder now draws every age, and no stylesheet but its freshness rule colors one
  ([Age](docs/design-system.md#age)).

- **Plugin SDK:** `metabrowser.ageLabel(epochSeconds, options)` and
  `metabrowser.ageLabelHtml(epochSeconds, options)` draw an age a view shows, its label
  in its freshness class after your own `className`, which only places it, with `tip`
  for its exact time; `metabrowser.retellAge(element, epochSeconds, options)` tells a
  drawn age again as time passes.
  `formatAge` and the builders take `{now}` to tell an age as of a given time, and
  `ageLabelHtml` takes these options too ([Plugin SDK](docs/plugin-sdk-reference.md)).

- A guide’s row for another pull request reads as a stack’s member does wherever it
  appears: its title, its place in a stack, its number, and its author, such as “Fix the
  reader 1/3 · #455 · jlevy”.
  The place is bare in the guide’s own stack and names any other stack, “⧉300 2/2”, and
  its tooltip and its name for a screen reader say the stack in words; a pull request in
  no stack has no place ([Stacks](docs/design-system.md#stacks)).

- A guide’s row for a commit the checkout you are browsing lacks says so after its
  subject, so when it was committed still ends the row
  ([Ages End the Row](docs/design-system.md#ages-end-the-row)).

- **A pull request’s fields read in one order.** Its title, its place in its stack, its
  number, and its author follow one another in that order on a Pulls row, in the stack
  menu, on a stack’s page, in the ref selector, and in Quick Search.
  A ref selector row’s pull request line now reads its title before its number, and
  Quick Search says a pull request’s title before its number to a screen reader.
  A Pulls row, the stack menu, and a stack’s page draw the fields with one builder
  ([One Order for a Pull Request’s Fields](docs/design-system.md#one-order-for-a-pull-requests-fields)).

- **A native stack’s page is a pull request’s page for the whole stack.** Its header has
  a pull request’s parts in a pull request’s order: the Layers glyph, “Stack”, and the
  number; View on GitHub in the corner; the members, top first, each as the stack menu
  lists it, its place, number, and author at the line’s end; the top member’s head
  branch → the stack’s base; the status line; the files changed; and the Diff summary,
  closed until you open it.
  Its tabs are a pull request’s Guided Review, when the stack has a guide, Docs, and
  Changes, which is the front page without a guide
  ([The Stack Page](docs/design-system.md#the-stack-page)).

- **The Pulls tab lists a stack’s page with its members.** Each open stack’s first row,
  **Whole stack**, with the stack’s Layers glyph, opens the stack’s page, as the stack
  menu’s first row does, and is the current row while that page is open.
  J and K stop on it and open the page, Enter and Space open it, and Left goes to the
  stack’s row
  ([Stack Groups in the Pulls Tab](docs/design-system.md#stack-groups-in-the-pulls-tab)).

- **View on GitHub on a stack’s page opens the stack.** The page, each of its tabs, and
  each file of its Changes open GitHub’s page of the whole stack, `stack/<n>`, through
  the shared View on GitHub button, where a link in the page’s summary line opened the
  top member’s pull request
  ([Where It Appears](docs/design-system.md#where-it-appears)).

- **A stack’s page no longer moves while it loads.** Every row of its header is decided
  at first paint, so the stack’s answer lands moving nothing under the title, and Docs
  and Changes show their first screen in one step, as a pull request’s do.
  On a pull request’s page and a stack’s, the loading block under a diff that is still
  being laid out stays where it first shows instead of dropping as the diff grows.

- **A stack’s page is spaced as a pull request’s page is.** Guided Review on a stack’s
  page keeps to the reading column, as on a pull request’s page, where it had run across
  the whole pane; Docs and Changes still use the full pane.
  The members’ card is a page card whose rows start at the same inset as every other
  card’s content, so a member’s icon lines up with Guided Review below it.
  Docs or Changes that could not load say so in an error notice with Retry, as on a pull
  request’s page
  ([The Stack Page’s Spacing](docs/design-system.md#the-stack-pages-spacing)).

- **A rendered Markdown diff draws each run of changes as one band.** Consecutive added
  blocks, in a pull request’s Changes and Docs, a stack’s page, and a guided review,
  read as one unbroken green band, and consecutive removed blocks as one red band, with
  no white gap between two blocks; in Current, the new wording of a run of edits is one
  band too. Every block sits exactly where it sits without the band
  ([Rendered Diff Spacing](docs/design-system.md#rendered-diff-spacing)).

- In a pull request’s stack menu, **Whole stack** now lines up with the members’ titles
  under it, after the stack’s Layers icon in the members’ icon column
  ([Stacks](docs/design-system.md#stacks)).

- A pull request’s stack menu shows each member’s author after its number, with their
  avatar, such as “Fix the reader 1/6 · #455 · jlevy”, the order a Pulls row has; a
  member whose pull request Metabrowser has not listed yet shows no author
  ([Stacks](docs/design-system.md#stacks)).

- The agent skill’s **Write a Guided Review** pins a guide to the comparison the route
  checks: when an agent opens a pull request with its guide, `git merge-base` against
  the fetched base branch and the pushed head, confirmed against Metabrowser’s record of
  it once it opens; for a pull request that exists, or has merged or closed, the
  record’s `.record.comparison.base` and `.head`, since `git merge-base` answers the
  head itself once the base branch holds it.
  It reads one file’s hunks with `&file=<path>` on a pull request’s or a stack’s
  comparison route, since a comparison answers the hunks of its first few files only and
  marks the rest `deferred`, and says the order a guide is checked in: pin, test each
  range, publish, then read every step through the route and fix what it reports.
  It reads a guide’s outline from the route’s first answer, and each step’s title, note,
  and ranges; narrows a stack’s Documentation files to those a reviewer reads; covers a
  stack whose layers have all merged; and reads a layer’s description from its cached
  record, or from GitHub when the record cut it short.

- A Guided Review’s step list no longer indents a row that is in no group.
  The overview’s title, and a step outside any group, start on the edge the group
  headings start on, so the overview no longer sits out alone at the titles’ column
  under no heading, in a guide with groups or without.
  A group’s steps keep their numbered column under its heading
  ([Guided Review](docs/design-system.md#guided-review)).

- The Pulls tab reads the lines changed of every row it draws in one request again.
  When the browser was idle between drawing the first rows and drawing them again at
  their measured heights, the rows that second drawing added waited in their placeholder
  for a second request until the first had answered.

- **A guided review’s step can cite past its pull request.** Besides a file the pull
  request changes, a reference can be another pull request, `{pull: 811}`, a file as
  another pull request changes it, `{pull: 811, path: docs/plan.md}`, or a commit,
  `{commit: "<full commit ID>"}`, so a layer of a stack can point at its neighbors.
  A pull request shows as a row with its state, title, and place in its stack, and opens
  it; another pull request’s file is drawn as a file of this one is, from that pull
  request’s own changes, and its **Open full diff** opens it there; a commit shows as a
  row of its subject, when it was made, and its short ID, linked when the checkout being
  browsed has it. Each is read from what is already cached, and none makes a guide out of
  date, except a file of the guide’s own pull request cited with its number, which is a
  file of the guide ([Guided Review](docs/reference-plugin-github.md#guided-review)).

- **Plugin routes:** each reference in a `GET /api/plugin/github/guided-review` answer
  names its `kind`, `file`, `pull_file`, `pull`, or `commit`, and carries `pull`,
  `commit`, `comparison`, and `target` beside its other fields, null where its kind has
  none: a `pull_file`’s `comparison` is its pull request’s pins and routes, and a
  `pull`’s or a `commit`’s `target` is what its row names, with a null `href` for a
  commit the served checkout lacks.
  The `Collection/v1` schema accepts the three new kinds, reads a null field as an
  absent one, and refuses a range in another pull request’s file and a commit cited
  beside anything else
  ([Collection Format](docs/project/architecture/arch-collection-format.md#the-record)).

- **A guided review’s notes render as Markdown.** A step’s note and a group’s note
  render as the pull request’s description does, inert, in every guide, the ones already
  published included: code spans, emphasis, links, and lists render, raw HTML is cut to
  the same safe subset, and a single line break joins two lines into one paragraph.
  Titles stay plain text.
  A note whose render takes too long or fails shows as typed, with the line a
  description’s refusal says under it, and one the renderer was too busy for renders
  when the step is read again
  ([Guided Review](docs/reference-plugin-github.md#guided-review)). The format stays
  `Collection/v1`.

- The `guided-review` route answers each step’s rendered note as `note_html` beside
  `note`, and the rendered note of the group a step opens as `group_note_html`, each
  null when its render is refused, with the refusal’s code as `note_refusal` and
  `group_note_refusal`
  ([Collection Format](docs/project/architecture/arch-collection-format.md)).

- The agent skill’s **Write a Guided Review** asks for shorter guides: a description
  that opens with three to five lines on the end state, about eight steps or fewer, one
  for each area, notes of one to three sentences, and a stacked layer’s place in one
  line. A guide cites what a reviewer must read rather than every changed file, and a
  refresh no longer adds a step for each file a push added.

- **A native stack can have a guide of its own.** A `stack-review` block in a layer’s
  description, usually the top layer’s, is one guided review of the whole stack, read
  against the stack’s comparison.
  The stack’s page then leads with a **Guided Review** tab and opens on it, starting at
  its first step; the layer’s Conversation leaves the block out and shows a card that
  opens the stack’s page.
  The guide is read at the comparison the page shows, as its other tabs are.
  It stays on screen while a layer is fetched, and is read again, out of date where a
  layer moved past its pins, when you take the stack’s new comparison; until then, a
  step re-pinned for the new comparison says the stack has moved.
  The agent skill’s **Write a Stack Guide** says what each step says and how to publish,
  confirm, and refresh one
  ([A Stack’s Guide](docs/reference-plugin-github.md#a-stacks-guide)).

- **Plugin routes:** `GET /api/plugin/github/guided-review?stack=<n>&step=<k>` answers a
  stack’s guide in the envelope a pull request’s guide has, naming its `stack`, its
  `carrier`, the member whose description holds the block, and that member’s page as
  `carrier_url`; it answers `stack_unavailable`, with the stack’s `reason`, for a stack
  this copy cannot pair, and `not_cached` while a member is unread.
  `left`, `right`, and `key` read it at a comparison the `stack` route gave, current or
  kept, as `stack-comparison` takes them; one it never gave is `stack_moved`, as is a
  kept one the guide’s pins are past.
  Naming both `number` and `stack` is a 400. `GET /api/plugin/github/stack` names that
  member in `guide`, its `number` and record `revision`, or null.

- **Command line:** `--show /stack/<n>` reports the stack’s guide as `guide=#<member>`
  and the tab its front page shows, and `/stack/<n>/guided` is a stack page address.

- **A native stack has a page of its own.** `/stack/<n>` shows GitHub stack `<n>` as one
  comparison, from its bottom pull request’s merge base to its top one’s head, holding
  only the files some pull request in the stack changes, so a change the base branch
  merged in is left out.
  Its header lists the stack’s pull requests from top to base, and its **Docs** and
  **Changes** tabs draw that comparison as a pull request’s do.
  A pull request the top does not contain is named instead, and adds no file.
  The page follows the stack as a pull request’s page follows its head, and offers a new
  comparison rather than swapping it in while you read; the one you are reading stays
  while a pull request is fetched, and keeps loading after the stack moves.
  A pull request it could not fetch is named, with a **Retry**; Retry and **Show the new
  comparison** take number keys, as a pull request’s status line’s controls do.
  Each stack menu opens it from a first row, **Whole stack**
  ([The Stack Page](docs/project/architecture/arch-plugin-github.md#the-stack-page)).

- **Plugin routes:** `GET /api/plugin/github/stack` answers a stack’s members, each with
  its `author` and `avatar`, the members its top lacks, its top member’s head branch
  (`head_ref`), its comparison’s address, and each file’s layers, and
  `GET /api/plugin/github/stack-comparison` that comparison as a diff document.
  `pull-rendered-diff` and `pull-image` take `stack=<n>` in place of `number` and admit
  the stack’s current pair and its last earlier pairs, which are kept in
  `sources/<slug>/pulls/stack-<n>.snapshots.json`. Each pending member of the `stack`
  answer says whether its fetch was running before its record was read (`fetching`).
  `GET /api/plugin/github/stacks` names a member the repository’s cached list lacks,
  such as a merged one, by its cached record, so its `titles`, `authors`, and `avatars`
  name it as the stack’s page does.

- A pull request’s stack menu shows each member’s number, such as “#455”, after its
  place; a long title is cut short before it ([Stacks](docs/design-system.md#stacks)).

- A pull request’s page no longer has a Refresh of its own: the navigation’s Refresh
  refreshes it, with the rest of what the page shows.
  Where the page has not fetched the pull request, or its last fetch or refresh failed,
  its status line offers Fetch or Retry, which work while the navigation pane is hidden
  ([Refresh, Retry, and Reload Page](docs/design-system.md#refresh-retry-and-reload-page)).

- On a pull request’s page, the stack button now ends the row of its state and ages, at
  the content’s right edge, which in a wide pane is under the end of the pull request’s
  number ([Stacks](docs/design-system.md#stacks)).

- Wherever a diff summary opens a list of changed files, its chevron now comes after the
  summary, “2 A, 3 D, 30 M · +1,234 −3,423 ›”: on a pull request’s page, on a commit’s
  page, and in a patch’s toolbar.
  A folder’s and a stack’s toggle keep their chevrons first
  ([Diff Summary](docs/design-system.md#diff-summary)).

- In the Mac app, a Pulls row’s state icon no longer sits under the start of its title:
  the title starts one gap after the icon, as in a browser
  ([The Pulls Tab](docs/design-system.md#the-pulls-tab)).

- A Pulls row now reads as one run that wraps, each line starting under the title: the
  title, a stack member’s place, the number, and the author, such as “Fix the reader ·
  1/6 · #455 · jlevy”, and on the line below, the lines the pull request adds and
  deletes with the chevron after them, such as “+1,234 −567 ›”, and the age at the row’s
  right end, as before.
  The title is never cut short, so at the tab’s default width most rows take four lines,
  and in a wider tab most take three.
  Only the lines and the chevron open and close the row’s files; a click anywhere else
  opens the pull request ([The Pulls Tab](docs/design-system.md#the-pulls-tab)).

- Returning to the Pulls tab keeps the pull request you opened in view when its stack
  was read while you were on another tab, wherever its rows are taller or shorter than
  the list first placed them.

- **A diff’s `@@` separators open to the lines between its hunks.** In a pull request’s
  Changes and Docs, and on a commit’s page, each hunk’s separator in a code file is the
  diff’s fold bar, the one a long run of changed lines folds behind, with the separator
  kept beside its label: it opens to the unchanged lines above the hunk, back to the
  hunk before or the file’s start, and a bar after the last hunk opens to the rest of
  the file. A long run opens a part at a time, nearest the hunk first; the lines are
  highlighted as the hunks are, stay open across Split, Unified, and Current, and
  opening one above what you are reading leaves it where it is.
  A file whose lines cannot be read, such as a binary file or one Git converts for its
  diff, keeps its plain separators and says so
  ([Fold Expanders](docs/design-system.md#fold-expanders)).

- **Route:** `GET /api/plugin/diff/comparison`, and a pull request’s
  `/api/plugin/github/pull-comparison`, answer `view=lines&file=PATH&start=N&count=M`,
  or `end=N` for the lines before line N: up to `DIFF_GAP_LINES` lines of that change’s
  new side from its snapshot, fewer where its lines are long, with the side’s
  `line_count` and `ends_with_newline`, or a `409` whose `code` is `no_side`,
  `not_text`, `textconv`, `blob_too_large`, or `no_content`
  ([Context Between Hunks](docs/project/architecture/arch-diff-pipeline.md#context-between-hunks)).

- The macOS app passes a `METABROWSER_CONFIG_DIR` it was launched with on to every
  `metab` it runs, so `open --env METABROWSER_CONFIG_DIR=DIR -a Metabrowser` keeps that
  launch’s recent targets and `config.yml` in `DIR`, apart from your own.
  The [macOS app hand checks](docs/project/qa/qa-macos-app-hand-checks.md) launch the
  development build this way, so they no longer record their scratch folders in, or
  clear, your own recent list.
  Launched from Finder or the Dock, the app uses the default configuration directory as
  before, unless launchd’s own environment sets one (`launchctl setenv`).

- **App contract:** `ChildEnvironment` passes `METABROWSER_CONFIG_DIR` through, so
  `metab --doctor` keeps it out of `STORAGE_OVERRIDES` and lists it in
  `LAUNCH_STORAGE_OVERRIDES`. Run from the app’s Check Setup…, the doctor takes a
  `METABROWSER_CONFIG_DIR` it sees as the one the app’s servers use and no longer warns
  of it; run in a terminal, which cannot tell what the app was launched with, it still
  warns, since a terminal’s `export` does not reach the app.
  With a `metab` from before this change, an app launched with `METABROWSER_CONFIG_DIR`
  still shows that warning in Check Setup…, wrongly, since its servers do get the
  directory; an app launched without one sees no warning.

- In a repository folder, the row under the Files tab now says which view you are on.
  On the working tree it reads “Working tree · main”, naming the branch the files on
  disk are on, or the commit when `HEAD` is detached.
  Opening the list picks up a branch you switched to in a terminal since the page
  loaded. A branch, tag, or remote branch chosen from the list reads “Revision · feature”
  and ends with a **Working tree** button that takes you back in one click.
  Before, the row named only the branch, so the working tree and the checked-out
  branch’s last commit looked the same, and choosing **Working tree** seemed to do
  nothing. The list also marks the one you are on with the highlight a Pulls row uses
  ([browsing history](docs/reference-git-history.md#branches-and-tags-of-a-local-checkout)).

- **Every menu closes alike.** Group by, Modified within, File type, the branch chooser,
  the gear, the root details, a branch or tag name’s menu, View on GitHub, the pull
  request stack menu, and a table’s column menus now each close on a press or a tap
  outside them, on a second press of their button, on Escape, which gives focus back to
  the button, on a press in a preview’s frame, and when focus moves elsewhere, and
  opening one closes any other.
  The Files dropdowns used to stay open on a press on the filter bar beside them, on the
  drawer’s chevron, or on Show ignored, and no menu closed on a press in a preview.
  The press that closes a menu still acts on what it lands on
  ([Every Menu Closes Alike](docs/design-system.md#every-menu-closes-alike)).

- **Plugin SDK:** `metabrowser.menus.dismissible(menu)` gives a plugin’s own menu the
  same closing; feature-detect it with `mb.menus?.dismissible`
  ([Menus](docs/plugin-sdk-reference.md#menus)). `PLUGIN_SDK_VERSION` is unchanged.

- Folded lines and blocks, in a diff and in a review comment’s earlier lines, show the
  expand and contract icons from a rendered document’s table of contents instead of the
  turning chevron, which now marks only a row’s disclosure
  ([Fold Expanders](docs/design-system.md#fold-expanders)).

- With forced colors on, as Windows High Contrast sets them, the chevron after a section
  heading or a rendered document’s summary and the icon before an image that did not
  load are drawn in the mode’s text color, as a fold’s expand and contract icons are,
  instead of vanishing into its background
  ([Where Icons Come From](docs/design-system-icons.md#where-icons-come-from)).

- The recent folders the macOS app shows, and `metab --recent`, now hold only what you
  opened. The app records each folder or repository once, as it opens it, and a `metab`
  serve records only when you run it at a terminal.
  A `metab` that an agent, a test, a script, or a tool runs has no terminal, so its
  folders no longer push yours out of the 16 the menus show.
  Choosing an open folder in the folder chooser or Switch Folder… now moves it to the
  top as well, and an open is listed even when its server then fails.
  `METABROWSER_RECORD_RECENT=0` still turns recording off, and `--recent-add` still
  records unless it is `0`. A script that should record what it serves sets the variable
  to `1` ([Recent Targets](docs/reference-cli.md#recent-targets)).

- **App contract:** the macOS app starts every server with `METABROWSER_RECORD_RECENT=0`
  and records each open itself with `metab ROOT --recent-add`, a folder named by a path
  that ends in a slash.
  A serve whose stdin is not a terminal, as every server the app starts is, no longer
  records unless told to with `1`, so an older app with this `metab` lists only the
  folders it opens while they are already open, until the app is updated with it.

- **Every folder opens in a window of its own in the macOS app.** File > Open Folder…,
  Open URL…, Open Recent, the Dock, Finder, `metab --present`, and the folder chooser
  each give a newly opened folder its own window, and Command-click opens a new window
  of the same folder. A window never becomes a tab: Settings > General no longer has Open
  folders in, Window > Merge All Windows and the tab bar are gone, and System Settings’
  “Prefer tabs when opening documents” no longer applies.
  A repository’s mirror opens in its own window too, rather than as a tab of an open
  checkout’s window. A window that an earlier version saved with several folder tabs
  comes back at the next launch as a window per folder
  ([Windows](docs/guide-macos-app.md#windows)).

- **App contract:** the macOS app no longer reads `repository` from `/api/identity`,
  which it used only to put a mirror’s window in a tab beside an open checkout.
  The route still answers it, so the app’s `MetabRequirement.minimumRelease` is
  unchanged.

- **A guided review can group its steps.** An entry of a guide’s `items` may be a group,
  a title, an optional note, and its own steps, one level deep, mixed in any order with
  steps outside a group.
  The step list names each group above its steps, which keep their numbers through the
  groups, a step’s card names its group before its place, as “Decisions · Step 2 of 12”,
  and a group’s note shows above its first step.
  A guide without groups reads as before, and the format stays `Collection/v1`
  ([Guided Review](docs/reference-plugin-github.md#guided-review)). An earlier `metab`
  refuses a guide with groups, so a reviewer reading one needs this release or later.

- The `guided-review` route answers each step with the guide’s `outline`, its groups and
  steps in reading order, and the step’s `group`; `MAX_ITEMS` now counts a guide’s
  groups with its steps, and a guide past it is refused in words that say so
  ([Collection Format](docs/project/architecture/arch-collection-format.md)).

- The agent skill’s **Write a Guided Review** recommends the groups Decisions,
  Documents, Changes, Open questions, Testing, and Future work for a guide of more than
  about six steps, and one concise rationale step for the key decisions: each one’s
  alternative and the fact that decided it.

- **A guided-review step shows a document it cites whole rendered.** A step reference
  that names a Markdown file by its path alone now draws that file as the pull request’s
  Docs tab draws it, and a YAML or JSON file as Changes draws it: rendered, with its
  Rendered and Source choice and Diff and Current, instead of its source diff.
  Such a file no longer counts against the step’s budget for whole files, so a large
  document shows in its step.
  A line range, and a whole file of any other format, still shows the diff’s rows
  ([Guided Review](docs/reference-plugin-github.md#guided-review)).

- **Guided-review route:** each reference answers `rendered`, the format the page draws
  a whole file in (`markdown`, `yaml`, or `json`), or null; a reference with a format
  carries no hunks.

- **Plugin SDK:** the diff plugin exports `mountRenderedFile`, which draws one file of a
  comparison as the diff view does, rendered layer included
  ([Declared Dependencies](docs/plugin-sdk-reference.md#declared-dependencies)).

- **A changed Markdown file chooses Full, Concise, or Source.** On a pull request’s
  Changes and Docs, the file’s chooser offers **Full**, every block, and **Concise**,
  each change with a few unchanged blocks beside it and the runs between folded, in
  place of Rendered. Changes opens on Concise, and Docs on Full, or on Concise for a long
  document. Where a file can only show Source, both rendered views stay in place,
  unavailable, and say why.
  YAML and JSON keep **Rendered** | **Source**
  ([Rendered Markdown in Changes](docs/reference-plugin-github.md#rendered-markdown-in-changes)).

- **A Markdown fold is the diff’s fold bar.** A run of unchanged blocks folds behind the
  same blue bar a code file’s long run of changed lines does, and opens and closes as it
  does ([Fold Expanders](docs/design-system.md#fold-expanders)). A long fold’s blocks
  are fetched when it opens, or when a link goes to a heading inside it, so a long
  document with a few edits loads in the size of its edits.
  While its blocks load, the file shows its progress mark; if they do not load, the fold
  closes again and its bar says so, and a press asks again.

- **Docs and Changes open without drawing hidden Source.** A changed file with a
  rendered view draws its Source lines only when Source shows and you reach it, so a
  long document behind its rendered view no longer slows the page as it opens.

- **A very long Markdown diff draws as you scroll.** A rendered Markdown file longer
  than Docs opens in Full draws its blocks a part at a time near the viewport, keeping
  its place in the scroll bar; a link into a part not drawn yet draws it first, and
  printing draws all of it.
  Switching between Full and Concise keeps the block at the top of the pane where it
  was, deep in a long document or inside an open fold.
  In such a file, find in page and Select All reach only the parts drawn.
  Reaching a 3,408-block book, its worst main-thread task fell from 351 ms to 64 ms.

- **Route:** `github/pull-rendered-diff` takes `view=full`, `view=concise`, or
  `view=prefer-full`, and `blocks=I-J` for a range of a Markdown projection’s blocks.
  Its Markdown answer says its `view` and lists its `folds`, each fold’s `at`, `count`,
  and source `lines`, and a withheld fold’s `withheld` and the `ids` of the headings it
  holds; an invalid parameter is answered `400` with the code `invalid_rendered_diff`.

- **A lines summary leaves out a line total of zero.** A change that only adds lines
  reads “+1,234” rather than “+1,234 −0”, one that only deletes them reads “−567”, and
  one that changes no lines reads a gray “0 lines”; one that adds and deletes still
  shows both. This holds wherever Metabrowser says a change’s lines: a pull request’s row
  and a stack’s heading in the Pulls tab, a pull request’s page, the Diff summary and
  its file and folder rows, a diff’s file bars, the changed files’ summary and its rows,
  a commit’s hover card, totals line, and file list, and `metab --diff`’s text, and for
  plugins through `metabrowser.changeLine`
  ([Brief Change Line](docs/design-system.md#brief-change-line)).

- **Pulls titles are never cut short.** A Pulls row’s title wraps onto as many lines as
  it needs, each starting under the title rather than under the state icon, and a row is
  as tall as its title and the parts after it
  ([The Pulls Tab](docs/design-system.md#the-pulls-tab)).

- **A Pulls row shows the lines its pull request changes.** A row shows “+1,234 −567 ›”
  and no longer counts files added, deleted, and modified; a stack’s heading drops its
  file counts too. A click on the lines or the chevron after them opens or closes the
  pull request’s changed files; a click anywhere else on the row opens its page
  ([The Pulls Tab](docs/design-system.md#the-pulls-tab)).

- **A stack member’s place shows in its Pulls row.** A pull request in a stack shows its
  place in bold after its title and a small gray dot, before its number, as in “Fix the
  reader · 14/15 · #455”, instead of on the line under the title.
  A pull request in no stack shows no place ([Stacks](docs/design-system.md#stacks)).

- **The macOS app’s buttons say what they do.** In Settings > Runtime, Find Again is now
  Refresh and Reveal Logs is now Reveal Logs Folder, which is the Help menu’s name for
  it. In Settings > Check Setup, Check Again is now Refresh.
  When a folder’s server fails, the window offers Reveal Server Log, the File menu’s
  name for it, in place of Reveal Logs ([Settings](docs/guide-macos-app.md#settings)).

- On a pull request’s page, each pull request in the stack button’s menu is now one
  line: its state icon and its title, cut short with the whole title in its tooltip,
  then at the line’s end its place in the stack in bold and its number, such as “14/15 ·
  #455”. The menu no longer checks the current pull request, which keeps its highlight
  ([Stacks](docs/design-system.md#stacks)).

- On a pull request’s page, the stack button now ends the line of state and dates, such
  as “Draft · Opened 3h ago · updated 18m ago”, instead of the author’s line below it.
  It still arrives without moving anything on the page, and where the line has no room
  left the dates give way first
  ([The Pull Request Page](docs/design-system.md#the-pull-request-page)).

- **A pinned Markdown file’s front matter is the file’s own.** On a served mirror, a
  GitHub address, or a checkout opened with `--ref`, the Document view of a Markdown
  file whose YAML front matter is valid no longer says its frontmatter could not be
  read: the server parses front matter from the file’s own bytes, as it does in a served
  folder, whatever text the page sends to render in the file’s place, and the wiki
  preprocessing copies front matter as written instead of reading its last key as a
  heading.

- **A front matter error is shown once.** When a file’s front matter does not parse, the
  document shows one Frontmatter error notice, and the Diagnostics disclosure no longer
  lists the same error as a raw entry.
  Under the untrusted profile the page draws the notice, where before only its words ran
  into the top of the document.
  `/api/kpress/render` keeps the error in `diagnostics` and the reason in
  `frontmatter_error_detail`; its inert `html` no longer holds KPress’s notice.

- **Every button and disclosure shows the one focus ring.** A diff file bar’s name
  showed the browser’s own focus outline, in the system accent color outside the
  control, and a rendered diff’s run of unchanged blocks showed the document renderer’s
  wider ring; both now show the app’s ring, as every other control does
  ([Focus Ring](docs/design-system.md#focus-ring)).

- **One word for each way of asking again.** Asking again for what a view shows, in
  place, is Refresh: the Pulls tab’s Reload is now the navigation’s Refresh, and the
  Commits tab’s Reload history is now Refresh.
  Retry is the bare word after the sentence that says what failed, so a page of history
  that did not load reads “Could not load these commits.”
  and Retry, and the Changes body offers Retry and Fetch.
  An offer to reload because the server now serves another revision says Reload page,
  and every message that sends you to the browser says “Reload the page to try again.”
  ([Refresh, Retry, and Reload Page](docs/design-system.md#refresh-retry-and-reload-page)).

- **The macOS app’s plugin list opens with a click on its name.** It sat behind a
  disclosure under Settings > Information, where a click on the word Plugins did
  nothing, since a disclosure on macOS opens only from its arrow.
  It is Settings > Plugins now: each plugin’s name, ID, version, source, and the plugins
  it requires, then any discovery errors, read when the tab first shows and again on
  Refresh ([Settings](docs/guide-macos-app.md#settings)).

- **The macOS app’s Settings has tabs.** General holds whether the last session reopens;
  Runtime holds the selected `metab`, Refresh, Choose metab…, and the places discovery
  looked; Plugins lists the runtime’s plugins; and Check Setup shows the setup report.
  Help > Check Setup… opens Settings at Check Setup, which runs the report each time it
  comes on screen, in place of a window of its own
  ([Settings](docs/guide-macos-app.md#settings)).

- **The macOS app’s setup report is plain text that copies in part.** Check Setup drew
  each check’s details in a grid, where a value that wrapped ran over the next check.
  It shows the report as one block of monospaced text now, each check as
  `metab --doctor` prints one, which wraps under its own indent and scrolls; any part of
  it can be selected and copied, a selection stays on its text when Refresh runs the
  report again, and Copy Report still copies all of it
  ([Checking the Setup](docs/guide-macos-app.md#checking-the-setup)).

- **JSON and YAML record lists use the shared grid in Values.** Other structures open in
  the nested Values view.

- **Plugins:** a text file kind’s `[[view]]` may now set `offer`, a predicate given the
  file’s leading bytes and its extension, to serve the view only on the files it suits,
  as a folder view’s `offer` already could
  ([Views](docs/plugin-sdk-reference.md#views)).

- Make every notice, empty state, and error the app shows say what happened in one
  statement, with at most one remedy.
  Commit IDs, internal paths, exception text, HTTP statuses, and internal mechanics no
  longer appear in them, in the shell, the built-in plugins, or the server answers the
  pages show; the detail stays in each route’s JSON, as `detail` and `code`, for
  `metab --api`, and in the browser console.
  [Reader Messages](docs/design-system-messages.md) sets the rules, and
  `tests/test_reader_messages.py` checks the browser scripts and the server’s answers
  against them.

- Stop showing a commit ID in the source freshness offer to switch to a branch that has
  moved, and in the moved and gone lines of its tooltip; the route still reports the
  commit.

- Drop the detail block under a Markdown document that could not be rendered; the notice
  says what happened and points to the Source tab.

- Answer a capability the opened folder lacks, and a Git too old for a checkout’s
  branches and tags, with a reader sentence as `error`; what was missing, and the Git
  release needed, move to `detail`.

- **A longer conventional-commit scope is set apart too.** A commit’s or pull request’s
  title such as `feat(view-on-github): …` now draws its prefix at regular weight and the
  rest bold, as a short prefix does: a prefix counts up to 32 characters, where it
  counted up to 16. A parenthetical sentence before a colon is still part of the title
  ([Titles](docs/design-system.md#titles)).

- **A diff’s PDF card goes to the PDF.** The first-page card below a changed PDF in a
  pull request’s Changes or a commit’s diff carries its file bar’s View on branch or
  View file, so the PDF’s own page, with its viewer, Open, and Download, is one press
  from the card.

- **The macOS app’s About panel credits its author.** “By Joshua Levy” now sits above
  the link to the repository, and the name links to the author’s page on X.

- **A PDF in a Markdown document stays in Metabrowser.** A link to a `.pdf` opens the
  PDF’s own page, and an embedded one, `![](report.pdf)`, `<img src="report.pdf">`, or
  `![[report.pdf]]`, shows a card with its first page, its name, and its page count, and
  a View link to its page, instead of a broken image or a link that replaced the page
  with the bare PDF. A document never starts the PDF’s viewer itself.
  A PDF named without `.pdf` embeds as any other file does.

- **Plugin SDK:** the markdown plugin now requires `pdf`, whose `mountPdfCard` draws a
  document’s embedded PDF.

- **App contract:** `metab --plugins --json` lists `pdf` among the markdown plugin’s
  `requires`, since a document draws an embedded PDF’s card with the pdf plugin.
  The macOS app reads the list as it is and needs no change.

- **The eyebrow’s served root is a link.** Above a file or folder, the served root’s
  whole address, such as `~/wrk/project`, is now one link that opens the root, where it
  was dimmed text with a separate `/` after it as the only link.
  Each folder under the root is its own link, as before, every link is followed by a `/`
  that is plain text, and the address ends in a slash: `~/wrk/project / docs /`. The
  directories above the served root are not links, because nothing above the root is
  open, and a long root is still cut from its start
  ([View Headers](docs/design-system.md#view-headers)).

- **A PDF’s first page in a diff.** A diff that adds, changes, or deletes a `.pdf` shows
  a card with the PDF’s first page, its name, and its page count below the binary file’s
  line, without starting a PDF viewer.
  A PDF’s own page shows the same first page behind the browser’s viewer while the
  viewer loads.

- **Previews of untrusted PDFs are drawn only in a sandbox.** Metabrowser draws the
  first page itself, with PDFium in a separate process under a deadline and resource
  limits. For an `--untrusted` folder, a GitHub repository, or a pull request, that
  process runs only inside macOS’s sandbox, which lets it open no connection, write no
  file, and read nothing of yours; on a system without one, such a PDF’s card has no
  image and says why.

- **Plugin SDK:** the `pdf` plugin exports `mountPdfCard`, for a plugin that shows a PDF
  where a viewer does not belong, and serves `/api/plugin/pdf/preview` and
  `/api/plugin/pdf/preview-image`. The diff plugin now requires `pdf`.

- **App contract:** `metab --plugins --json` lists `pdf` among the diff plugin’s
  `requires`, since a diff draws a PDF’s card with the pdf plugin.
  The macOS app reads the list as it is and needs no change.

- **PDFs show inline on every source.** A PDF in a pinned revision, a GitHub repository
  or pull request, or a folder served `--untrusted` now opens in the browser’s own
  viewer on its file page, as a trusted folder’s does, instead of a note.
  The untrusted page admits a frame and an object from `/raw` alone, whose every answer
  keeps its sandbox; nothing else in the page can be framed or embedded
  ([the threat model](docs/project/architecture/arch-threat-model.md)).

- **App contract:** the golden line that pins `/raw`’s media type for the app now reads
  `viewer` where it read `note`, since a pinned revision’s PDF draws the browser’s
  viewer on its file page.
  What the app reads, `/raw`’s `Content-Type`, is unchanged, so the app and its
  `MetabRequirement.minimumRelease` are unchanged.

- **Open in the macOS app names a copy by its type.** For a pinned revision or a GitHub
  repository, Open’s copy of a file whose name has no extension, or another type’s,
  takes the extension of the type the server sends, so a PDF named `untitled` opens in
  Preview as `untitled.pdf` instead of being refused.
  A type Metabrowser does not open, such as a page or a script, never renames a copy.

- **Open saves to Downloads where no app opens the file.** When no app on the Mac is
  assigned to a file’s type, Open saves a copy in Downloads, under a new name if one is
  taken, and says so with Show in Finder, instead of an Open failed alert.
  The first such save asks once for access to Downloads.

- **App contract:** the macOS app names an Open link’s downloaded copy by the
  `Content-Type` that `/raw` answers, which for a name that gives no type is the type
  the file’s leading bytes give.
  An older `metab` answers such a file as `application/octet-stream`, whose copy keeps
  its name and is refused as before, so the app’s `MetabRequirement.minimumRelease` is
  unchanged
  ([Open Links and the Host Descriptor](docs/project/architecture/arch-macos-app.md#open-links-and-the-host-descriptor)).

- **Security documentation:** a
  [threat model](docs/project/architecture/arch-threat-model.md) names what Metabrowser
  protects, from whom, and for each threat the policy that answers it, the test that
  holds it, and the risk that remains; [SECURITY.md](SECURITY.md) now says what
  Metabrowser defends against and which risks it accepts.

- **A text file named `.pdf` opens as text.** The `pdf` plugin claims a `.pdf` only when
  its bytes start with `%PDF-`, so a misnamed text file shows its source instead of a
  viewer that cannot open it.
  An all-ASCII PDF is still a PDF.

- **Plugin manifests:** a `magic` rule with `ext` or `exts` beside it now also claims a
  file with one of those extensions that reads as text, when its leading bytes hold the
  magic ([Plugins](docs/plugin-sdk-reference.md)).

- **PDFs open in the browser’s own viewer.** A new built-in `pdf` plugin claims any file
  that starts with `%PDF-`, whatever its name, and any `.pdf`, which until now opened in
  the Bytes view. Its PDF view shows the file in the browser’s viewer, under the same
  sandbox as every raw file.
  Above it, Download saves a copy, and Open in new tab shows it at full size; in the
  macOS app, Open opens it in the app the Mac uses for PDFs, Preview unless you chose
  another. A pinned revision, a GitHub repository, or a folder served `--untrusted` shows
  a note and the same actions in place of the inline viewer, which its content policy
  blocks
  ([the PDF plan](docs/project/specs/done/plan-2026-11-24-pdf-plugin-and-open-in-default-app.md)).

- **Raw files without an extension:** `/raw` answers a file whose name gives no type by
  its leading bytes where they name one, so a PDF without a `.pdf` extension opens in
  the browser’s viewer instead of downloading.

- **Plugin SDK:** `metabrowser.capabilities()` reports the trust profile the page was
  served under, and `metabrowser.host.supports(action)` reports what the page’s host
  does beyond a browser, by action name.
  The macOS app supports `open-file`, which opens an `<a data-metabrowser-open-file>`
  link’s file in its default app ([Plugins](docs/plugin-sdk-reference.md)).

- **App contract:** the macOS app takes a plain click on an
  `a[data-metabrowser-open-file]` link to `/raw?path=…`, whose value is `filesystem` or
  `git_revision`, and opens the file in its default app: the file itself in a folder, a
  read-only, quarantined copy of the served bytes for a pinned revision or a repository.
  It defines `window.metabrowserHost` with the action `open-file` in its pages.
  A `metab` without the `pdf` plugin draws no such link, so the app’s
  `MetabRequirement.minimumRelease` is unchanged
  ([Open Links and the Host Descriptor](docs/project/architecture/arch-macos-app.md#open-links-and-the-host-descriptor)).

- **Plugin manifests:** a new optional `[plugin] python_requires` lists the third-party
  Python distributions a plugin’s own code imports, by distribution name.
  It installs nothing; it records which of Metabrowser’s dependencies only a plugin
  needs. `metab --plugins --json` and `metab --plugin NAME` show it, and every built-in
  plugin declares its list
  ([Python Dependencies](docs/plugin-sdk-reference.md#python-dependencies)).

- **Dependencies:** `psutil` is no longer installed with Metabrowser; only development
  tools use it.

- An out-of-date guided review stays readable after a push, a rebase, or a force push:
  its steps show the diff at the pull request’s current head, under one warning that
  steps marked changed may not match it, and that its author can update the guide.
  A step that cites a file changed since is marked “changed” in the step list and on the
  step. When none of the files it cites changed, as after merging the base branch in, a
  quiet line says so instead, and the `guided-review` route keeps the commits, pins, and
  paths for agents ([Guided Review](docs/reference-plugin-github.md#guided-review)).

- The `metabrowser` agent skill now has an agent add or refresh a guided review whenever
  it opens or updates a pull request, with steps ordered by review concern
  ([the skill](skills/metabrowser/SKILL.md#write-a-guided-review)).

- Center text vertically inside GitHub label chips.

- A pull request’s **Docs** tab no longer offers the **Split** | **Unified** layout
  choice or its `L` key, which a rendered document has no use for: a document’s text
  diff there is always Unified.
  **Changes** keeps the choice
  ([Reviewing Pull Requests](docs/reference-plugin-github.md)).

- A Markdown file in a diff with raw HTML, a task list, footnotes, or a private-use
  character such as U+E000 renders in Rendered, where it showed only Source before.
  Raw HTML, such as a centered logo, a `<details>`, or a `<br>`, renders as the Document
  view renders it, and an HTML edit it does not show, such as a class or a style, is a
  change that **Source** shows.
  A `<details>` in a changed block shows open, so the words marked inside it show.
  A footnote’s reference shows its number in place, and its note shows where its
  definition is written, numbered as the Document view numbers it, except where a
  reference written inside math, which Rendered shows as source text, comes first.

- A diff’s toolbar now offers **Diff** | **Current** beside **Split** | **Unified**:
  **Diff** is the diff as before, and **Current** shows the new version alone, with its
  changes marked and nothing removed.
  In **Source**, Current draws the new file’s lines in one column, added lines marked,
  whatever the layout; in **Rendered**, a Markdown file’s added blocks and front matter
  keys stay marked and its removed ones are left out, and a YAML or JSON tree is drawn
  without its removed entries.
  A deleted file, and a file the change left empty, say so.
  It is one choice for the whole diff, on a pull request’s Changes and Docs, a commit’s
  page, and a patch. Changes, a commit’s page, and a patch open on **Diff** and remember
  the choice as the `diff.show` preference; a pull request’s Docs tab, which has a
  toolbar again to hold it, opens on **Current** and remembers its own choice as
  `github.docs.show`, so neither moves the other.
  `N` switches between the two
  ([Comparison view](docs/reference-plugin-github.md#comparison-view)), and the line or
  block you are reading stays where it was on the screen.
  While Current is shown, the layout control stays in place with its choices
  unavailable. In a narrow pane the two choosers move to the toolbar’s next line
  together, still at its right.

- A task list in Rendered, and in the Document view of an untrusted document, draws its
  boxes, each ticked as the document ticks it, where it drew none before, so ticking or
  unticking a box is a change that **Rendered** shows.
  A checkbox written in raw HTML, such as one in a table cell, draws and changes the
  same way, and a tick beside a word edit in the same item still marks the words.

- Raw HTML that writes an attribute twice, or writes words where the render reads no
  value, such as in a checkbox’s `checked` or a link’s `target`, is a change only
  **Source** shows, so its block is never folded away and the rendered diff reports it
  `source_only`.

- A Markdown file in a diff with bytes that are not UTF-8, a NUL, or lines that end at a
  carriage return alone renders in Rendered as the Document view renders it, where it
  showed only Source before.

- A JSON file in a diff with a key twice in one object renders in Rendered as the file
  view’s tree draws it, the key once with its last value, where it showed only Source
  before; a change to a value the repeated key hides, or an added or deleted file that
  hides one, is a change **Source** shows.
  YAML with a key twice in one mapping still opens in Source, as the file view shows it
  without a tree.

- Guided Review is a new tab, shown first, on a pull request whose description carries a
  `guided-review` block: the description as its overview, then the author’s ordered
  review steps, each showing the diff it cites as Changes draws it: a line range as one
  hunk, or a whole file with its long runs folded behind bars you expand.
  A list of the steps leads the guide, with the description as step 0, and arrows page
  through them; every part names a step the same way, “Step 3: title”.
  A pull request with a guide opens on it at `/pull/<n>`, Conversation moves to
  `/pull/<n>/conversation`, and there the block is a card that opens the guide.
  The block is the first use of the new external format
  `metabrowser.collection:Collection/v1`, a general ordered list of annotated items not
  tied to pull requests, versioned by its contract ID, and a guide goes out of date when
  the pull request’s head or merge base changes
  ([Guided Review](docs/reference-plugin-github.md#guided-review)). First contributed in
  #599.

- **App contract:** `metab --plugins --json` lists `diff` among the github plugin’s
  `requires`, since Guided Review draws its excerpts with the diff plugin’s renderer.
  The macOS app reads the list as it is and needs no change.

- Keep the current Files branch or tag menu focused on copying and its GitHub link.

- Give the sidebar’s source mark and Info glyph a shared visual centerline beside the
  heading.

- Order the checkout revision chooser as Branches, Remotes, Tags.

- Close the sidebar Info menu on a second activation and on outside clicks, including in
  the macOS app.

- Let wide tables in rendered Markdown files use the space beyond the prose column.
  Medium and narrow panes keep their existing table layout.

- Make the sidebar Info icon easier to recognize and name the folder details on hover.

- Use a right arrow for menu actions that open a branch, tag, or pull request head in
  Metabrowser.

- Align the height of branch, tag, GitHub label, and other compact reference chips.
  Table filter chips now match navigation filters.

- The Files sidebar shows the selected branch or tag above its filters.
  The chip opens its actions, and the adjacent chevron chooses another branch or tag.

- Open the sidebar folder details from the Info button beside the folder name.

- Press `#` in a GitHub repository to open Quick Search with the pull request prefix
  entered, ready for a number or title.

- Opening a repository whose branches or tags differ only in letter case, on a
  case-insensitive filesystem such as macOS’s default, again refuses it with
  `ref_case_collision`, naming the refs, with Git 2.56.1. That Git refuses the second
  ref of such a pair and exits with an error, which Metabrowser reported as “the fetch
  into staging failed”; Git 2.50.1 keeps one ref under both names and succeeds, which
  was already refused.

- On a wide pane, File Overview’s type legend now lines up with a README’s table of
  contents below it: each dot sits on the line of the contents’ entry marks, each type’s
  name starts where a top-level entry’s text does at any font size, and each share ends
  where the entries do.

- Pointing at a tally segment, on File Overview or the Treemap, now shows the family’s
  category, such as Documentation, over its name in the labels’ grey capitals, and the
  name leads with the family’s icon, the one the Treemap shows for its files.

- A Treemap file’s name sits under its icon, and a file shows both whenever they fit,
  its name cut short with an ellipsis if it must be.
  A cell shows its size only when the whole of it fits, and leaves it out otherwise.

- A rendered Markdown diff, in a pull request’s Changes and Docs, now spaces its
  headings, paragraphs, lists, quotes, and code blocks as the file’s Document view does.
  Before, an h2 sat 20 px further below a paragraph than in the document, and two
  paragraphs were 20 px further apart, because each block’s row padded it and kept its
  margins. A changed block’s fill and change gutter are now drawn around its text without
  moving it, so two changed blocks next to each other show two bands rather than one
  ([Rendered Diff Spacing](docs/design-system.md#rendered-diff-spacing)).

- Rendered Markdown in a pull request’s Changes and Docs reads in the serif reading font
  again when Metabrowser runs with an editable or development KPress.
  Such a KPress’s version has a local segment, as in `0.3.10.dev10+5c60a81`, and the
  diff left out every KPress stylesheet whose address held its `+`, so a document read
  in sans until another part of the page loaded KPress’s styles.
  The diff now keeps any same-origin KPress stylesheet, whatever its version, and warns
  in the browser console when it leaves one out or one does not load
  ([Serif Is for Documents](docs/design-system.md#serif-is-for-documents)).

- A first clone from GitHub is refused only when it would not fit on the cache’s volume
  with `METABROWSER_CACHE_RESERVE_MB`, 1 GB by default, still free, in place of a fixed
  1,350,000 KB size limit; `METABROWSER_MAX_FIRST_CLONE_KB` is gone.
  Every first clone that does not borrow from a checkout, whatever its origin, is
  refused while the volume has less than the reserve free.
  The refusal names the volume’s free space, the reserve, and the repository’s size
  where GitHub reports one, and `metab --doctor` warns when the volume has less free
  than the reserve. See
  [large repositories](docs/reference-plugin-github.md#large-repositories).

- The Treemap’s tooltip names a cell as the navigation does: its icon, its path, then
  its size, file count, and age in the navigation’s formatting and colors.
  A file’s tooltip no longer says “1 file”.

- `/api/rollup` takes three new parameters.
  `nodes` names the node budget, up to `ROLLUP_MAX_NODES`, or `max` for the bound; a
  request that names none keeps the default budget.
  `ignored=exclude` leaves gitignored entries out of `children` and `rest`, and they
  spend none of the budget, while every total, tally, and breakdown still counts them.
  `encoding=compact` writes each expanded folder’s files as positional `files` entries
  without their paths, 39% of the JSON’s bytes for a whole 38,000-entry tree; a pinned
  Git revision answers the default encoding.
  A folder now spends a share of the node budget left in proportion to what it holds, so
  one flat folder no longer takes the budget: at the default budget, that repository’s
  map left 19% of its area in unexpanded folders, where it left 52%, and a response
  whose budget binds emits a different set of nodes than before
  ([Plugin SDK](docs/plugin-sdk-reference.md)).

- **Plugin SDK:** `fetchRollup` and `watchRollup` pass `nodes` (a positive integer or
  `"max"`), `ignored` (`"include"` or `"exclude"`), and `encoding` (`"json"` or
  `"compact"`) through to `/api/rollup`, and return a compact body undecoded
  ([Plugin SDK](docs/plugin-sdk-reference.md)).

- The Treemap view draws much more of a large folder: it asks for the route’s largest
  node budget in the compact encoding, so on a repository of 38,000 entries the area
  left in unexpanded folders falls from about half the map to under 1%. With Show
  ignored off it asks without the gitignored entries, and turning Show ignored on or off
  asks again; the map keeps its drawing until the new tree arrives.
  The Overview’s compact map keeps the default budget.

- Treemap cells of equal size are now in a fixed order, so the same folder draws the
  same way whichever order its rollup lists it in.

- Treemap labels shrink further before they give up, so smaller cells keep their names.

- Treemap cells along the top and left of a folder’s contents now draw their border
  against the folder’s header and frame.

- `/api/rollup` spends its node budget on the heaviest folders first rather than level
  by level, so large folders under a wide one, such as a `node_modules`, are no longer
  left unexpanded, and it accepts a deeper `depth` (`ROLLUP_MAX_DEPTH` in
  `settings.py`).

- The Treemap’s edges between cells are a deeper tone, visible on every fill, and a
  hover no longer changes them: a hovered folder lifts its header and frame and leaves
  the edges between its files as they were.
  The lift now fades in and out on the hover timing the bars use.
  See [Folder Treemap](docs/design-system.md#folder-treemap).

- A long file name or path with nowhere to break wraps inside its tooltip instead of
  running past the edge.

- Within a Treemap folder, files of the same size sit together by color family, then by
  extension and name, so cells of one color sit side by side instead of in a scatter.
  Size still orders the cells, so no cell changes size.

- On a wide pane, File Overview’s type legend moves beside the bars and the compact
  treemap, one entry to a line, where a README’s table of contents sits.
  Narrower panes keep it under the bars.

- The [Folder Treemap](docs/design-system.md#folder-treemap) goes as deep as it has room
  for, instead of stopping at two levels: a folder too small for its label nests inside
  a thin frame, every cell names itself in its tooltip, and the cell budget spreads
  across the map by area.
  It draws up to twice as many cells, from a rollup of up to 4,000 nodes instead of
  1,200, so it reaches several levels further into a large repository.
  Every cell now lies inside its folder and the map’s border: cells on the right and
  bottom edges are no longer clipped, and small cells are no longer drawn larger than
  their share, over their neighbours.

- Plugins: `fetchRollup` and `watchRollup` accept `depth: "max"` and `top: "max"` for
  the deepest and widest tree `/api/rollup` serves, as the Treemap now asks for.

- The Treemap names far more of its cells: each cell’s icon is sized to the cell, so a
  cell too small for its name shows a smaller icon rather than none, down to a 4 px
  glyph, and an icon beside a name follows the name’s size, at most 12 px.
  On this repository at 1400 by 900 the view now names 98% of its cells by Files, from
  2%, and half by Bytes, from 6%. See
  [Folder Treemap](docs/design-system.md#folder-treemap).

- `/api/rollup` selects the largest children of each folder it expands instead of
  sorting all of them, so a rollup that reaches a folder holding many thousands of files
  answers faster, with the same response.

- A Treemap file too small for its name shows its file-type icon instead, and only the
  smallest cells show nothing.

- The [Folder Treemap](docs/design-system.md#folder-treemap) and the Overview’s compact
  map paint their cells on a canvas rather than drawing an element for each, so they
  draw every file and folder the rollup holds down to a device pixel: a folder of
  hundreds of small files shows each one.
  Frames thin with depth, so deep folders keep their area for cells.
  Every cell still names itself in its tooltip and opens on a click, and the keyboard
  reaches every folder and file through one focusable control that the arrow keys move.

- A folder’s name and value in the Treemap and the Overview’s compact map stop growing
  at the navigation’s own type sizes, so a large folder no longer heads its files in
  display type.

- The Treemap and the Overview’s compact map size each folder for its header and frame
  as well as its contents, so a file’s area matches its share of the folder at any
  depth. Before, each level of nesting took its header and frame out of the files inside
  it, and files a few folders deep drew at half their size or less.

- A nested folder’s header and frame in the Treemap are now drawn in a neutral color
  rather than its most common file type’s, since a folder usually holds many types.
  Hovering a legend entry no longer marks nested folders.

- The Overview shows a compact treemap under File Overview’s type breakdown, following
  its measure, Show ignored, and legend hover.
  Its outer box is the folder itself: clicking it opens the Treemap view at the folder,
  and clicking a cell inside opens the Treemap view at that folder, or at the folder
  holding a file.

- The Treemap view draws the same outer box for the folder, labelled with its name, so
  the two maps of a folder match.

- Treemap cells of one size draw alike: a file’s name always comes with its icon, and a
  cell without room for both shows the icon alone.
  Before, a file just wide enough for its name showed no icon beside smaller neighbours
  that showed one.

- Treemap icons are painted on the map’s canvas, so a folder of thousands of small files
  stays fast.

- After GitHub’s rate limit lifted, a Pulls tab whose descriptions of rows not on screen
  were still held, by the background’s share of the hour or by the catalog’s first fill,
  asked its server again every second for as long as the hold lasted, rather than
  backing off as it does for any other hold.
  It now backs off, and waits for a rate limit’s reset only while the reset is still
  ahead. Each of those asks was answered locally and cost GitHub nothing.

- A repository’s first visit fills its pull-request catalog first, as fast as GitHub
  answers within the background’s share of the hour, so Quick Search across every state
  and the ref chooser’s pull requests by branch are complete once it is read.
  The descriptions of rows not on screen follow, taking what the background prefetch
  leaves, which keeps a scan’s records while a Pulls tab is open; the rows on screen are
  described at once, as before.
  On a repository with many thousands of pull requests, whose first fill outlasts the
  background’s share of the hour, the fill comes first: until it is done, the background
  prefetch and the first read of label colors get only what it leaves.

- Opening a pull request whose prefetch was waiting behind another pull request’s
  prefetch now stops that other prefetch, on a mirror and in a repository folder alike:
  the opened pull request’s refresh waited for the other one to finish, not to unwind.

- A remote whose userinfo holds a raw `@`, as in `http://a@b@host/x.git`, now has its
  userinfo removed whole, not only up to the first `@`, in the list of remotes a refused
  `--checkout` prints and in the [event log](docs/dev-realtime-debugging.md#event-log).

- `METABROWSER_ORIGIN_STORE=0` keeps a repository folder, served or opened with `--api`,
  `--show`, or `--ref`, from keeping a store of its origin, so the folder lists its own
  remote-tracking branches and nothing is fetched for it unless a reader asks for a pull
  request’s comparison, which still makes the store
  ([environment variables](docs/reference-cli.md#environment-variables)).

- In a repository folder, the comparison a Conversation page starts for its pull request
  is no longer ended by a request for another pull request once the reader has opened
  the first one’s Changes or asked for its refresh: the request was answered as joining
  that work, which then ended, and the pull request was not refreshed or compared until
  its page next asked.

- **A followed head’s line and your choice outlast a reload after you move between
  changed files.** A key’s walk through a pull request’s files in the Pulls tab, or a
  click on one, left the page’s address with no memory of what Changes showed, and
  **Back** to an earlier address left it with what Changes showed there before.
  So the reload a push makes on a repository URL dropped the line, and replaced an
  earlier diff you had gone back to with the newest one.
  See [Staying Current](docs/reference-plugin-github.md#staying-current).

- **Docs keeps a followed head’s line and your choice through a reload, as Changes
  does.** Docs follows new pushes with the same line over the new diff, but a reload,
  which a push makes on a repository URL, dropped that line there, and the next push
  replaced an earlier diff you had gone back to with the newer one.
  The line now outlasts the reload, and so does your choice, with **Show the newer
  changes** offered. See
  [Staying Current](docs/reference-plugin-github.md#staying-current).

- The macOS title menu brings a folder’s existing window forward or opens a separate
  window for it. A background folder keeps its page and server.

- A folder whose origin cannot be reached no longer tries it twice in a row when a
  visible page’s own try ends just as the timer’s falls due.

- A pull request’s **Docs** tab, and its `D` key, are hidden when the pull request
  changes no document, as its File type counts say; an address on Docs still opens it
  ([Reviewing Pull Requests](docs/reference-plugin-github.md)).

- In a repository folder, a branch or tag chosen in the Files chooser now follows it:
  when you commit on the branch shown, or your own `git fetch` moves `origin/main`, the
  page goes to the new commit by itself within a few seconds, on the same file or folder
  when the new commit has it, or at the root.
  Metabrowser reads the checkout’s refs to see the move, fetches nothing into your
  checkout, and writes nothing in it; where it keeps a store of the origin, such a page
  also keeps that store fetched, quietly, about once a freshness window.
  A branch you delete while it is shown keeps its last commit on the page, and the row
  at the foot of the navigation pane says the branch no longer exists.
  A commit opened by its ID stays that commit, even while it is the tip of the branch
  you came from, and **Working tree** is always the files on disk
  ([browsing history](docs/reference-git-history.md#branches-and-tags-of-a-local-checkout)).
  `GET /api/source/status` reports such a revision with `follows` true, `latest`, and
  `probe_every_s`, and `POST /api/source/refresh` with `{"for": "page"}` answers
  `probed` on a folder that shows one, where a folder with no store of its origin
  answered `409`.

- Checking which GitHub account `gh` is signed in to no longer spends the account’s rate
  limit. Every refresh checks it, twice for a pull request, and each check was a
  `gh auth status` that cost one call; it is now a conditional `gh api user`, which
  GitHub answers without counting it while the account is the same.
  See
  [The Provider Boundary](docs/project/architecture/arch-plugin-github.md#the-provider-boundary).

- An open pull request page’s change checks no longer spend rate limit when something
  else in the repository changes.
  They read the pull request’s issue, whose answer changes only when the pull request
  does, where the pull request’s own answer changed with every push to any branch and
  every issue opened or closed.
  While GitHub is still working out whether a pull request can merge, the page also
  checks the pull request itself for a short while, so “Merge status unknown” still
  resolves within seconds.
  Once GitHub has answered, a later change of that answer with nothing else changed, as
  when the base branch moves, shows at the next full read, within a minute or two.
  See
  [Serving Pull Requests](docs/project/architecture/arch-plugin-github.md#serving-pull-requests).

- **A pull request’s page follows new pushes.** Code served on a pull request’s head now
  moves to the new head when commits are pushed, as a page on a branch does, so **Switch
  to the head** is gone.
  A commit opened by its ID still stays put, and when it was the head, the foot of the
  navigation pane offers the newer one with **Switch**. The same holds for a branch’s
  tip: View file’s way back to it by ID no longer follows the branch, and when the
  branch moves on, its **Switch** offer is back.
  **Changes** shows the new head’s diff by itself, with a line naming the head it showed
  and the head it shows, and **Show the earlier changes** to go back.
  It keeps your file, and your place in it, where the new diff still has the file.
  See [Staying Current](docs/reference-plugin-github.md#staying-current).

- A page of a mirror on a branch now shows a push within seconds.
  While the page is visible, the server asks the origin every few seconds
  (`STORE_PROBE_S`) where that branch is, with one `git ls-remote` of the branch, and
  fetches at once when it moved; before, a push waited for the freshness window and the
  page’s next poll. The whole mirror is fetched once a freshness window while a page on a
  branch is visible, and a hidden page asks for nothing.
  That fetch, like the one a server runs while no page is visible, is quiet: the
  freshness row says and announces nothing for it.
  `/api/source/status` gains `probe_every_s` and `refresh_quiet`, and
  `POST /api/source/refresh` takes `{"for": "page"}`, the page’s own ask
  ([Refresh Cadence](docs/project/architecture/arch-mirror-acquisition-and-refresh.md#refresh-cadence)).

- A folder that is a repository’s root now lists its origin’s branches and tags as
  Metabrowser last fetched them, from a store of its own beside the checkout that
  borrows the checkout’s objects, and fetches that store in the background while the
  folder is served. The **Remotes** and **Tags** lists say when it was fetched, or why
  the origin is not fetched, and mark the origin’s default branch; choosing an origin
  branch shows it at the origin’s commit and follows it, and so does
  `metab <folder> --ref origin/<branch>` once the store exists.
  Every page of such a folder, its working tree’s too, has the freshness row, which says
  when the origin was fetched and refreshes the store.
  The checkout is never fetched into or written
  ([browsing history](docs/reference-git-history.md)). `GET /api/source/refs` answers
  the store’s state as `origin`, and `POST /api/source/refresh` on such a folder fetches
  the store, and `POST /api/source/pin` says in `read_from` whether a revision was read
  from that store or the checkout.

- In a repository folder, the **Remotes** list now marks an origin branch where your
  checkout’s own `origin/<branch>` is not where the origin is as Metabrowser last
  fetched it: “yours differs” for a branch you have not fetched since it moved, or have
  pushed since, and “not in checkout” for one you have never fetched, with your commit
  in the row’s tooltip
  ([browsing history](docs/reference-git-history.md#branches-and-tags-of-a-local-checkout)).
  `GET /api/source/refs?kind=remote` carries it as `checkout` on such a row: the commit
  and commit date of the checkout’s own ref, or nulls when it has none.

- Opening a pull request whose prefetch was just being stopped to let other work go no
  longer leaves it unrefreshed, on a mirror and in a repository folder alike: the
  request was answered as joining that work, which then ended without fetching, and now
  the pull request’s refresh starts again as the reader’s own.
  In a folder the same holds for the optional comparison a Conversation page starts,
  when a request for another pull request has just ended it.

- An open pull request page’s change checks no longer send the whole pull request back
  every few seconds. The page names the record it shows, and the server’s answer leaves
  that record out when nothing replaced it, which for a long conversation was a third of
  a megabyte each time.
  `POST /api/plugin/github/pull-refresh` accepts `"held"`, a `record_revision`, and then
  answers `record_held` in place of `record` for that record.
  See
  [Serving Pull Requests](docs/project/architecture/arch-plugin-github.md#serving-pull-requests).

- A server left running with no page visible now fetches its mirror every few minutes
  (`STORE_IDLE_REFRESH_S`), so a page opened later is at most that far behind and its
  first ask catches up.
  The fetch is background work: it gives way to anything a reader is waiting for, and
  one that fails is tried again an interval later
  ([Refresh Cadence](docs/project/architecture/arch-mirror-acquisition-and-refresh.md#refresh-cadence)).

- All of Metabrowser’s automatic GitHub work now stops while the account has a quarter
  or less of its hourly rate limit left, where only the catalog’s backfill and the
  prefetch did: the preparation of descriptions for rows not on screen, native stacks,
  the label set, the Conversation timeline, and the periodic reads of the list and of
  changed files wait too.
  A change found on the page or list on screen is still read, as are the descriptions of
  the rows on screen, and a reader’s own Refresh, Reload, or Retry is never held by it.
  A Conversation timeline the budget held is asked for again every minute while its page
  stays open, and appears once the budget allows.

- Each Metabrowser server now keeps its own automatic GitHub work under 300 calls an
  hour, counted from what it spends itself, so several servers on one account leave room
  for the reader’s other tools.
  Past that, until the hour rolls, it checks for changes every minute and a half, reads
  in full every five minutes, and prepares nothing in the background; a reader’s own
  Refresh, Reload, or Fetch is never counted or held.
  Work nobody is looking at, the prefetch of records and changed-files lists, the
  catalog’s backfill, descriptions for rows not on screen, and the label set, may spend
  only a third of those calls, so what is on screen keeps the rest: the prefetch now
  reads at most 12 records and 20 files lists from GitHub an hour, where it read 40 and
  100\. Inside that third the catalog’s backfill, which Quick Search and the ref
  chooser’s pull requests by branch wait on, and the prefetch go first: the descriptions
  for rows not on screen wait for the backfill, leave the prefetch what its caps can
  still spend while it has something to read and a scan’s records while a page keeps
  asking, and take the rest; and a changed-files list the local store gives, which costs
  GitHub nothing, is never held.
  `GET /api/plugin/github/pulls-prefetch` reports the ceiling, that share, what the
  descriptions leave the prefetch, and the hour’s use of each under `governor.ceiling`.
  See
  [The Provider Boundary](docs/project/architecture/arch-plugin-github.md#the-provider-boundary).

- Native stacks are read again a minute and a half after they were last read while a
  view shows them, where they waited five minutes, so a stack made or changed on GitHub
  shows sooner. An unchanged read is one conditional request.

- A change to any pull request now reaches a visible Pulls tab within seconds, where it
  waited for the next scan, up to a minute.
  While the tab or a pull request page is visible, the server asks GitHub what was
  updated last with a conditional request, which GitHub answers without counting it
  against the rate limit when nothing changed, and scans the list only when something
  did, and every minute or two regardless.
  The list’s envelope gains `probe_every_s` and `checked_at`. See
  [The Catalog](docs/project/architecture/arch-plugin-github.md#the-catalog).

- When the account’s GitHub rate limit runs low, an open pull request page stops
  re-reading the whole pull request every minute or two and keeps only its change
  checks, which cost nothing while nothing changed.
  A change those checks find still shows within seconds, and Refresh still reads at
  once. Prefetching already stopped there.
  See
  [Serving Pull Requests](docs/project/architecture/arch-plugin-github.md#serving-pull-requests).

- A pull request open in a visible tab now shows a change on GitHub within seconds,
  where it took up to a minute and a half.
  While the page is visible it asks every few seconds, and the server checks the pull
  request with a conditional request, which GitHub answers without counting it against
  the rate limit when nothing changed; it reads the whole pull request again only when
  something did, and every minute or two regardless.
  Pending checks are checked the same way.
  The page’s envelope gains `probe_every_s`, and `verified_by` can be `probe`. See
  [Serving Pull Requests](docs/project/architecture/arch-plugin-github.md#serving-pull-requests).

- A diff of more than one file has the Files tab’s **File type** menu in its toolbar,
  beside Split and Unified, on a commit’s page, a pull request’s Changes, and any other
  comparison. Choosing types narrows the diff to the changed files of those types (a
  renamed file counts under its old type and its new one), the toolbar says how many of
  the comparison’s files it keeps, with **Clear**, and the Diff summary still describes
  the whole change set.
  The menu lists the Groups, families, and extensions with the number of changed files
  of each, and `Y` opens it
  ([Keyboard Shortcuts](docs/reference-keyboard-shortcuts.md)). `metab` answers both: a
  comparison route’s `types=` narrows it, and `view=types` counts its files by type.

- A pull request’s page has a **Docs** tab (`D`), between Conversation and Changes, that
  shows only the documents the pull request changes, each rendered with its changes
  marked, a short document whole and a long one with its unchanged runs folded, so its
  docs can be read on their own
  ([Reviewing Pull Requests](docs/reference-plugin-github.md)).
  `/api/plugin/diff/comparison` and the pull request comparison take `group=type:<id>`
  to keep one File type group’s changed files.

- A pull request’s Changes keeps its **File type** choice while you visit Conversation
  or Checks, and a jump to a changed file the choice hides, from the Diff summary or a
  list of the pull request’s files, shows every type again and goes to the file.

- A changed Markdown, YAML, or JSON file in a diff always has its Rendered | Source
  chooser. A file whose rendered diff the server refused, for its size, a task list, raw
  HTML, or footnotes, lost the chooser and showed only Source with nothing to say why.
  Large documents now render, bounded by the rendering process’s deadline instead of a
  size cutoff, and a file that still cannot render keeps Rendered in place, unavailable,
  with the reason as its tooltip.

- A diff’s file bar reads in one order: the file’s name, then Copy path, shown while the
  pointer is on the bar or the keyboard’s focus is in it, then the change counts and any
  note, then **View file** or **View on branch**, and last a file’s **Rendered** |
  **Source** chooser, alone at the bar’s end.
  A long path is cut short with Copy path and the counts still beside it.
  A bar too narrow for its parts moves View file, and then the chooser, to the next line
  rather than cutting a control off, and a bar with the chooser does so before it cuts
  the name at all. See [Diff File Bar](docs/design-system.md#diff-file-bar).

- In the macOS app, a folder opened again just after its last window closed writes the
  folder’s own log, `<folder>-<hash>.log`, again.
  It could instead write `<folder>-<hash>.app-<pid>.log` when the app was starting
  another process at the moment the earlier session let the log go, because the claim on
  the log outlived the session until that process had started.

- An untrusted Markdown document is no longer refused as “The document renderer could
  not start” when the renderer is only slow to start on a heavily loaded machine.
  A render waited 5 seconds for the renderer’s process, the render deadline’s default,
  and a cold start takes 2.7 to 6.8 seconds at a load average near 360. The wait is now
  its own measured bound (`_START_WAIT_S` in
  `src/metabrowser/diff/markdown_projection_worker.py`), and
  `METABROWSER_INERT_RENDER_DEADLINE_MS` still bounds only the render itself.

## 0.13.0

- Preserve the HTTP server’s low-latency TCP settings on Linux when the CLI reserves its
  port before startup.

- Keep the navigation steady when its font arrives after the first paint.
  On a slow load, the sidebar keeps the system font for that page so the tabs, filter
  bar, and folder menu stay in place.

- Center rendered Markdown, YAML, and JSON inside the diff box, with change markers
  along the left edge.
  Source follows the selected split or unified layout.

- Pull request size rows use the Commit page’s line height, including while loading.

- The pull request header shows the state and dates directly below the title, followed
  by the author and branches.

- The pull request header gives the size line more room above and below and tightens the
  gap after the Diff summary.

- New macOS folder windows open at 92% of the screen’s usable height.

- Pull requests remain available while browsing a pinned revision of a local GitHub
  checkout.

- The checkout’s folder details open the shared branch menu from its current branch
  chip.

- The checkout’s folder details show a monospace commit ID and can copy the full ID.

- Branch and tag chip chevrons fade in over a translucent backdrop.

- Clicking an open branch or tag chip again closes its menu.

- The macOS Open URL dialog shows progress until the repository window opens and keeps
  URL check and setup errors in the dialog so you can retry.

- Opening a GitHub repository through macOS Open URL or by choosing a recent repository
  skips the extra clone confirmation.
  Incoming links from Terminal and other apps keep the confirmation for an uncached
  repository.

- The macOS title-bar folder chooser and Open Recent menu show up to 16 recent targets.

- The main page’s side margins and top padding grow in steps on wider windows, so the
  page is less cramped against the navigation pane and the window’s edge on a large
  display. Narrow windows keep the tight margins they had, and hiding or showing the
  navigation pane never changes them.
  See [Main View Gutter](docs/design-system.md#main-view-gutter).

- Hiding the navigation pane centers a rendered document, with its table of contents,
  and a folder’s Overview in the wider page, instead of leaving them at the left edge
  with the window’s spare width beside them.
  The title, the Up button, and the tabs move with the text, and what is at the right,
  such as View on GitHub, stays there; the text glides to its place as the page slides.
  Source files, tables, diffs, and logs keep the page’s full width, and a page too
  narrow to dock a table of contents is unchanged.
  For plugin authors, a view whose body is a reading column can opt in by setting
  `--reading-unit` on the main view’s children.
  See [Hiding the Navigation Pane](docs/design-system.md#hiding-the-navigation-pane).

- The folder icon and name in the navigation link to Home.
  The adjacent details menu closes when you click its chevron again or click outside the
  menu.

- The Agents overview uses muted text for session indexing progress.

- The Pulls navigation shows file status counts and line totals.
  Compressed and raw diff sizes appear on the pull request overview.

- View on GitHub opens the repository home from the default branch and uses readable
  branch links for published files and folders.
  Commit pages still link to the exact commit.

- An idle server no longer spends CPU in proportion to the files under `.logs` and
  `.state`. Every 5 seconds the activity tracker reread the catalog and probed each of
  those files, which kept a server on a folder of 30,000 of them at 11–17% of a core.
  It now rereads the catalog only when the inventory changes and probes the files it
  shows as active, the files the inventory just saw change, and a bounded part of the
  rest in rotation. A write the file watcher reports shows its badge as soon as it did
  before; where no watcher reports it and a folder has more such files than one poll
  covers, the badge can take a few minutes to appear.
  The `pid_alive` label is now set only on a file shown as active.

- `metab --host` now serves on an IPv6 address.
  `--host ::` and `--host ::1` used to exit with “No available port”, because the port
  search tried each port on an IPv4 socket whatever the host.
  An IPv6 host is now printed in the brackets a URL needs, `http://[::1]:8411/view/`,
  and admitted by the Host check in that form.
  `--host ::` accepts IPv4 connections as well as IPv6 and still prints `127.0.0.1`. A
  host this machine has no address for is refused as that, “Cannot listen on host”,
  where it used to be reported as a range of busy ports.

- A view tab chosen while its file is still coming up is no longer lost.
  A click on a tab, or a link that names a view, that arrived while a folder or file
  held its first paint did nothing, and the first view came to the front; now the chosen
  view opens. A tab picked on the page you are reading while another file loads behind it
  no longer leaves that file with an empty view under the wrong tab.

- Fixed Load more in a Source view for files with CRLF or lone CR line endings.
  The text it appended kept the file’s own line endings while the first part had them
  normalized, so the appended part of a file with lone CRs showed as one line with no
  line numbers, a copy of the view had mixed line endings, and a CRLF that fell across
  the boundary between two loaded parts showed as an extra empty line.
  The first render and every appended part now go through one normalization.

- Table search progress and the clear-filters link stay visible when live updates
  connect.

- Compressed and raw diff sizes on pull request and commit summaries now use the same
  blue style as file sizes in the Files navigation.

- Two servers started at the same moment on one port no longer both announce it.
  Each `metab` now holds its port from the moment it chooses it, so the second takes the
  next port, where before one exited with “address already in use” after printing a
  `Serving` line whose address the other server then answered with its own folder.
  A connection made while a server is still starting now waits for its answer instead of
  being refused.

- The macOS Open URL panel accepts bare GitHub repository shortcuts like
  `jlevy/metabrowser` and shows all three accepted repository address forms.

- Opening the repository cache retries if another process removes the same staging lock
  during startup cleanup.

- Click a branch or tag chip for its context, name-copy action, and available
  Metabrowser and GitHub destinations.
  The menu chevron overlays the chip on hover and keyboard focus.

- The folder details menu shows a labeled local path and a short source description.
  It keeps the file count and size and drops the raw timestamp.
  Both link menus show the exact address above their actions, and their down chevrons
  stay still when open.

- Live directory updates now keep each folder’s modification time in sync with its
  newest file, including when that file is removed.

- Copy Link and Open in Browser use the same icons in the root repository menu and the
  View on GitHub menu beside a page title.

- A chevron beside the root name opens checkout details, file totals, and repository
  link actions when a remote URL is available.

- Cloud mirrors use a folder with a cloud overlay in the browser and native Mac menus.

- Agents Overview now uses the file-crawl spinner while it indexes session details, with
  a count of sessions checked.
  It reports unreadable sessions when indexing finishes.

- The built-in Agents plugin appears as Agent Session Browser.
  Its manifest and provider adapters own coding-agent formats, and its plugin ID remains
  `agents`.

- macOS Settings lists the selected runtime’s plugins and any discovery problems.
  About Metabrowser includes the full GitHub repository link.
  Runtime setup and diagnostics direct users to the README for installation and
  troubleshooting.

- **App contract:** macOS Settings reads the existing `metab --plugins --json` inventory
  and discovery errors.

- An [fsqlite](https://github.com/jlevy/fsqlite) store opens as one: its `fsqlite.json`
  marker is the `sqlite-store` kind, and the tree badges the store’s folder.
  A store is a container whose tables are those of the snapshot its `current` pointer
  names, each at `<marker>/<table>` as a SQLite database’s are, with the format’s
  `applied_tx` and `fsqlite_meta` grouped as internal tables.
  Its Table view is the store’s overview, or at a table’s address the table itself,
  sorted, filtered, and paged as any SQLite table; its Schema view shows the snapshot’s
  DDL; and its Info view shows the store’s format and identity, the version `current`
  names, the transaction envelopes waiting for the next reconcile, and that snapshot as
  a SQLite database’s Info view shows one, or the state of a store it cannot show
  (invalid, unsupported, or corrupt).
  Metabrowser reads a store as a guest: the snapshot with `immutable=1` in a reader
  process with no writes, locks, or leases.
  It checks the snapshot’s identity and required metadata before showing its contents.
  It refuses SQLite WAL files, shared-memory files, and live rollback journals next to a
  published snapshot. If garbage collection removes the snapshot during the initial read,
  Metabrowser follows the pointer again.
  If a later table operation needs the collected file, it returns `snapshot_moved` so
  the reader can refresh.
  `metab --api` reaches the same models at `/api/plugin/fsqlite/info`,
  `/api/plugin/fsqlite/schema`, and `/api/plugin/fsqlite/children`, and the tables
  through `/api/plugin/table/*` at the marker’s path
  ([Views, Models, and Routes](docs/project/architecture/arch-views-models-routes.md)).

- The SQLite plugin exports its Info view’s `infoModel` and `drawInfo`, and its Table
  and Schema views’ `mountTableView` and `mountSchema`, to a plugin that requires it.

- `.csv` and `.tsv` files are now the `delimited` kind, each one table that
  `metab --api` reads through the new table routes,
  `/api/plugin/table/{tables,schema,rows,record,card}?path=`: typed columns inferred
  from the file, pages sorted in either direction, filtered (`f.<field>=<op>:<value>`),
  and searched, with cursors that name a sort position, and one record or hover card by
  its row’s position (`@<n>`). A cell keeps what plain JSON would lose: an integer past
  2⁵³, an infinite real, a long value’s length, invalid UTF-8, a value whose type
  differs from its column’s, and a short row’s missing cells.
  Table is the default view, and Source is available
  ([Table Sources](docs/project/architecture/arch-plugin-system.md#table-sources)).

- **Plugin SDK:** a plugin can serve its own kind as tables through the built-in `table`
  plugin’s routes by declaring `[[table_source]]` with a Python adapter and
  `requires = ["table"]`; `metabrowser.plugin_api` exports the protocol, its cell and
  token helpers, and its bounds
  ([Table Sources](docs/plugin-sdk-reference.md#table-sources)). `metab --plugin NAME`
  lists a plugin’s table sources, and `metab --doctor` reports one whose adapter does
  not import.

- **Breaking (Plugin SDK):** `PLUGIN_SDK_VERSION` is now `0.8`. A plugin shares helpers
  by exporting them from its `index.js` module, and a plugin that uses another’s names
  it in its manifest, `[plugin] requires = ["markdown"]`, and gets its exports with
  `await metabrowser.plugins.load("markdown")`, which loads the provider on demand
  ([Declared Dependencies](docs/plugin-sdk-reference.md#declared-dependencies)).
  `metabrowser.builtins` and the render-time-only rule for reading it are gone: the
  Markdown plugin’s `mountRendered`, `renderSource`, and `drawDiagrams`, the structured
  plugin’s `renderInlineTree` and tree helpers, and the GitHub plugin’s `pullStateIcon`
  are their modules’ exports, and the agents plugin’s agent-log renderers are what its
  exported `loadLogRenderers` answers.
  To upgrade from SDK 0.7, replace `metabrowser.builtins` calls with declared provider
  dependencies and use their module exports.
  Set `sdk_version = "0.8"` after updating the plugin.
  The manifest must match the runtime’s SDK version.
  See [plugin diagnostics](docs/reference-cli.md#diagnostics-and-plugins).

- Discovery refuses a plugin that requires one that was not discovered or was refused,
  and every plugin on a cycle of requirements, naming the cause.
  An operator plugin that replaces another by name and is refused for its requirements
  leaves the plugin it would have replaced in place, as an invalid manifest does.
  `metab --doctor` lists each refusal and reports the plugin dependency graph, and
  `metab --plugins` and `--plugin NAME` show each plugin’s `requires`.

- An agent log’s opened event payload is always drawn as the structured tree, which
  loads with the first payload opened; before, it was a flat JSON block unless a JSON or
  YAML file had been opened first.

- A SQLite database now lists its tables: it expands in the navigation tree like a
  folder, its Table view is an overview of its tables, views, and virtual tables with an
  estimate of each one’s rows, and each table opens at `<database>/<table>` in the table
  view, sorted, filtered, searched, and paged in both directions without reading the
  whole table. Every value is shown as stored: null apart from the empty string, an
  integer past what a browser number holds with its digits, infinite reals, text that is
  not valid UTF-8, JSON, blobs as hex, a value in a column of another type marked, and a
  long value previewed with its size.
  Declared foreign keys are references with hover cards, a value naming a missing row is
  marked missing, and a record counts the rows that reference it.
  A count past its cap is a lower bound, and on a large table only indexed fields sort.
  A new Schema view shows each object’s DDL, indexes, triggers, and foreign keys.
  Reading never changes the database or the files beside it.

- `metab --api` reaches every table at `/api/plugin/table/*?path=<database>/<table>`,
  and the new `/api/plugin/sqlite/schema` and `/api/plugin/sqlite/children` routes.

- Plugin authors: a `<file>/<table>` address reaches a table source with the inner path
  as its table, `blob_cell` joins the cell helpers, `resolve_content_container` takes
  `suffixes=None` for a kind matched by its bytes, and a text read only in part may be
  `{text, bytes}` and a reference to a missing record `{ref: {…, missing: true}}`.

- **SQLite databases open as SQLite, whatever their name.** A file that starts with
  SQLite’s 16-byte header opens in an Info view instead of Bytes: how Metabrowser read
  it and why, its page size and count, encoding, journal or write-ahead log, schema
  objects, `application_id` (an fsqlite snapshot is named), and the SQLite library
  against the reader’s minimum.
  A database named `History`, or with an extension no rule lists, is recognized too; a
  `.db` file that is not SQLite stays binary, and so does a compressed database.
  The file-type registry counts `.db`, `.sqlite3`, `.db3`, and `.s3db` as SQLite
  (revision 4). See [Reading Files](docs/reference-files.md#reading-files).

- **Another application’s database is read without changing it.** Every connection runs
  in a separate reader process, never in the server, and opens the database by what it
  finds beside it: a rollback-journal database and an idle write-ahead-log one with no
  lock, validated against a commit; a log an application has open through its index; a
  log with no index, one no application has open (an owner that crashed, a copied
  folder), or a file with a second name, through a private copy.
  Metabrowser never writes to the database, its log, or an index no application holds,
  never creates or removes a file beside it, never rolls back another process’s journal,
  and never takes a lock that could refuse the owner’s commit; while the owner is
  writing, the view says so.
  See
  [Reading SQLite Databases](docs/project/architecture/arch-plugin-system.md#reading-sqlite-databases).

- **Plugins can claim a binary format by its magic number.** A `[[kind]]` match may name
  `magic = { offset, hex }`, checked on every file that would otherwise be `binary`,
  whatever its name; `ext` or `exts` beside it decide only the tree’s chevron.
  See [Kind Rules](docs/plugin-sdk-reference.md#kind-rules).

- **The pull request catalog no longer drops its own locks.** A read of the catalog in
  one thread of the server could release the lock another thread’s write held, so a
  second Metabrowser process sharing the cache could read a half-written catalog; every
  handle on the catalog now closes after the last connection to it.

- JSON and YAML files gain a **Table** view (`A`), beside Tree, still the default, and
  Source. A file whose top level is a list of mappings, such as an export of records or a
  YAML list of entries, opens there as a table: one row a mapping, one column a key, in
  the order each first appears, typed from its values.
  It sorts, filters, searches, and opens a row’s record as a CSV file’s table does, and
  a nested mapping or list is its JSON in the table and a collapsible tree in the
  record. Any other document says in the tab that it is not a list of records, and why.
  Table and Tree share one parse in either order, and a file opened first in Table
  parses without writing the copy as YAML that Tree offers, which was most of a large
  file’s first open; Tree writes it from that parse when first shown.
  A nested value is read only as far as a cell, a record, or a filter shows it, so YAML
  aliases cannot make a query cost far more than the file.

- **Plugin SDK:** `mountTable(container, {path, renderJson})` takes a function that
  draws a JSON value into an element and returns a handle with `dispose()`; the record
  draws each nested value with it, and the structured plugin passes its inline tree.
  A table whose source refuses the file (`source_unreadable`) shows the source’s words
  in place of the table, with no way back to a whole table it does not have.

- `.csv` and `.tsv` files now open in a **Table** view, the kind’s default (`V`), with
  their text one key away in **Source** (`S`). Sort a column either way from its header,
  filter it from its header’s menu or by pressing a `true` or `false` value, search the
  text, choose columns, and open a row’s record in place of the table, by pointer or by
  the keyboard (one Tab stop, `J` and `K` or the arrows, Enter, and Up from the first
  row to the header’s buttons).
  `null`, an empty value, and a short row’s missing value are drawn apart; numbers are
  right-aligned; a value too long for its column is cut with its whole text in the
  tooltip. The sort, filters, search, columns, and open record are in the page’s address,
  so a link reproduces the view and Back returns to it, at the row and scroll the reader
  left, as a reload does.
  A table past a few hundred rows draws only the rows near the view; there Search stands
  in for find in page, Shift with Up, Down, Home, or End selects rows that copy as
  tab-separated values, and printing prints the rows read, up to a bound, saying on the
  paper which rows it printed ([Data Tables](docs/design-system.md#data-tables)). A
  table says what it could not do in the time a request may take: a sort it refused
  names the column and offers the table’s own order or to try again, and a search it
  stopped shows the matches among the rows it read.
  A file larger than the table reads says whether every row or only the leading rows
  were read.

- **Plugin SDK:** the `table` plugin exports `mountTable(container, {path})`, the table
  view, so a plugin that serves its kind as tables gives the kind a Table view with
  `mb.plugins.load("table")`
  ([Table Sources](docs/plugin-sdk-reference.md#table-sources)). Its handle’s
  `refresh()` asks the table again and redraws it in place, keeping the reader’s row,
  scroll, and selection.
  `navigation.open(target, {replace: true})`, which replaces the history entry rather
  than pushing one, is now documented.
  `fetchPluginData` sends an array value as its parameter repeated, one value each, as
  the table rows route takes `cols`; it used to send the array joined with commas.

- The folder’s Distribution and totals tables take the new Data Tables component’s
  number and heading rules, and the unused `.data-table` and `.table-container`
  stylesheet rules are gone.

- An open table follows its file: when a CSV or TSV file changes, even an ignored one or
  one deep in the folder, the table reads its rows again with the same sort, filters,
  and search, flashes the rows that changed or arrived, offers rows that would land
  above where you are reading instead of pushing the page down, and keeps your scroll
  position, focused row, open menus, and unsent filter text.
  A **Live** button pauses it and counts the changes held back, also from an open
  record, and a read that fails keeps the rows last read and says so
  ([Live Updates](docs/reference-files.md#live-updates)). A table in a hidden tab reads
  nothing until it is shown, and a file that is slow to read is read less often.

- A container in the tree, such as a patch file, reads its entries again when its file
  changes, at most once in a short window and without redrawing entries that are the
  same.

- Plugins can watch a file with
  `metabrowser.watchFile(path, {generation, onChange, onState})`, which registers it on
  the page’s one event stream rather than opening another; `fs.snapshot` now names its
  connection, and `POST /api/events/watch` registers a path on it, answers the
  generation a watch compares, and reports changes as `file.changed`
  ([File Watches](docs/project/architecture/arch-live-delivery.md#file-watches),
  [Plugin Authoring](docs/plugin-sdk-reference.md)).

- In the macOS app’s folder chooser, the check mark on the window’s own folder now
  stands on the line of the folder’s name, beside its mark, rather than centered between
  the name and the location below it.
  VoiceOver still reads the row as checked.

- The root’s name at the top of the navigation leads with a mark for what is open: a
  cloud for a cloud mirror, a folder with Git’s branch for a local Git checkout, and a
  folder with a dot for a local folder.
  The main page’s header for the root leads with the same mark, and a folder inside it
  with the plain folder outline.
  Hover the mark for its kind, such as “Cloud mirror of owner/repo”, “Local Git checkout
  (GitHub: owner/repo)”, or “Local folder”.
  None of them is the plain folder outline of an ordinary folder, and the macOS app
  draws the same three marks, glyph for glyph, in the title’s folder chooser and path
  menu, the Switch Folder panel, File > Open Recent, and the Dock menu; the path menu
  keeps the plain outline for the folders above the root.
  [Source Kinds](docs/design-system-icons.md#source-kinds) lists each mark.

- `GET /api/identity` says a root’s kind as `folder`, `git`, or `mirror`, with
  `kind_label` “Local folder”, “Local Git checkout”, or “Cloud mirror” (a mirror was
  “Cached mirror”), and a new `kind_tip`, the sentence the mark carries as its tooltip.
  A folder is `git` when it holds a `.git` entry, and it stays `git` while it shows one
  of its revisions.

- `metab --recent --json` lists `git` for each target, true for a folder that was a
  checkout when it was opened, so the macOS app can draw its mark without looking at the
  folder. A recent folder opened before this release lists it as false until it is opened
  again.

- **App contract:** the macOS app reads a third value of `kind` from
  `GET /api/identity`, `git`, beside `folder` and `mirror`, and `git` for each target of
  `metab --recent --json`, which it draws each root’s mark from.
  The app and `metab` change together, and `MetabRequirement.minimumRelease` stays
  0.13.0, the release that first has `--recent`.

- A link no rule colors is now the design’s link color everywhere, not the browser’s
  default blue and visited purple: the shell sets a zero-specificity base anchor color
  ([Links Have a Base Color](docs/design-system.md#links-have-a-base-color)), which
  plugin authors’ bare links inherit and any context’s own rule still overrides.

- The agents views follow the design system.
  Session links are `--link` with an underline on hover and the focus ring, the home’s
  agent line uses the design’s separator in place of a stray “.”, Running now and Recent
  sessions are two-line rows whose age stays at the end of the first line however long
  the project path is, section titles and the page title use the shell’s headings, and
  the session list’s table scrolls in a keyboard-reachable wrap
  ([The Agents Views](docs/design-system.md#the-agents-views)).

- **Rendered documents print in KPress’s print model.** A Markdown document, or a
  folder’s README, prints as KPress’s own PDF export draws it, in the browser and in the
  macOS app alike: the print button waits for the document’s images, KPress’s print
  faces, and its diagrams before it prints; the page prints on light paper whatever the
  app’s theme; a README’s centred logo stays centred; and the Overview prints the README
  alone, without its label.
  In the app, whose WebKit printed lazily loaded images as nothing, left headings alone
  at a page’s foot, and printed edge to edge, pages now have KPress’s margin, headings
  stay with what follows them, and every image prints.
  See [Print](docs/design-system.md#print).

- **App contract:** The View on GitHub button’s links carry the macOS app’s marker,
  which names no site: `data-web-view="open"` and `data-web-view="external"`; the
  button’s root is `data-view-on-github`. A page or plugin can mark any link
  `data-web-view="open"`, and the app shows a plain click on it in its web pane when the
  page is on a site the app knows, GitHub so far.
  See [View on GitHub](docs/design-system.md#view-on-github).

- In the macOS app, every site its web pane shows, such as github.com in View on
  GitHub’s popover, shares one store, as a browser profile does, and Metabrowser > Clear
  Website Data… clears one site or all of them, reloading only a pane whose site’s data
  it cleared.

- The branch chooser’s list keeps the place it was scrolled to when the Files toolbar is
  redrawn in the moment after a scroll, as a tally arriving does while a folder’s index
  warms up: it came back at its top, because the page put back the position the last
  scroll event had named ([The Ref Selector](docs/design-system.md#the-ref-selector)).

- Coding-agent log support is now the built-in `agents` plugin, in place of `agent-log`:
  its JSONL adapters (Claude Code, Codex, Pi, Gemini) and the Log, Charts, and Raw JSON
  views live there. The charts hook moves from `/api/plugin/agent-log/charts` to
  `/api/plugin/agents/charts`; kind and view ids are unchanged.
  A JSONL file no adapter recognizes now reports the adapter `unknown`, where it
  reported `claude`. The agent adapters register when plugins are discovered, so a
  script that calls `detect_adapter` without starting the server gets `unknown` for
  them.

- Plugin authors: a manifest’s optional `[plugin] register = "dotted.module"` names a
  Python module that discovery imports once for registrations such as
  `register_log_adapter`. It applies to built-in and installed entry-point plugins; an
  operator-directory plugin is JavaScript-only, so the field is ignored there with a
  warning and reported by `metab --doctor`.

- Plugin authors: Metabrowser’s own JSONL adapters now register through
  `register_log_adapter` like a plugin’s, so no adapter name is reserved and
  `registered_log_adapters()` lists them all in detection order.
  `register_log_adapter` takes an optional `line_detector` for a stream that opens with
  plain text. Detection asks Metabrowser’s detectors before a plugin’s.

- Plugin authors: a `[[view]]` of the `folder` kind can declare
  `offer = "module:function"`, a predicate that decides which folders show the view; an
  offered default view becomes that folder’s default.

- Plugin authors: a `[[kind]]` with `binary = true` claims a binary file by its path, so
  a format Metabrowser cannot read as text reaches the plugin’s views.

- Plugin authors: `metabrowser.plugin_api` adds `plugin_cache_directory`,
  `PluginCacheUnavailableError`, `jsonl_parse_max_bytes`, `extract_agent_charts_bytes`,
  `lookup_agent_charts`, `remember_agent_charts`, and `registered_log_adapters`.

- The built-in `agents` plugin keeps a catalog of the Claude Code and Codex sessions
  under a served folder that is, or holds, a `~/.claude` or `~/.codex` home, and answers
  five routes from it: `/api/plugin/agents/catalog`, `sessions`, `session`, `records`,
  and `live`. A background worker lists every session and then summarizes them, newest
  first, into a private cache directory, so a request returns what is ready with its
  progress and never waits for a full read of your history; `sync=1` waits for it, which
  is what `metab --api` and a script want
  ([Agent Catalog](docs/project/architecture/arch-views-models-routes.md#agent-catalog)).

- Serving a Claude Code or Codex home, `~/.claude`, `~/.codex`, or a folder holding
  them, now opens on an **Agents** page: every session’s count, size, and place in time,
  the sessions running now, a histogram of session sizes, the most recent sessions, and
  a progress line while a large history is summarized.
  A **Sessions** list beside it filters by agent, origin, status, project, model, and
  start, sorts by any column, pages, and hides automatic reviews until asked
  ([Browsing Agent History](docs/guide-working-with-agents.md#browsing-agent-history)).

- A Claude Code transcript or a Codex rollout now opens on a **Session** view, a header
  with the session’s agent, status, origin, project, models, times, and its parent and
  children, above its events.
  Rollouts Codex has compressed with zstd, which did not open before, open on their own
  Session and Log views, read from Codex’s history store.
  A log that is in no agent home keeps showing the Log it had.

- Event kinds and tool families have one color each, in light and dark, wherever they
  appear: the Log’s badges, the Charts view’s series, and the Session view.
  A plugin that styled its own views with the agent log’s `--agent-log-kind-*` tokens
  now uses `--agent-kind-<kind>-*` and `--agent-tool-<family>-*`
  ([Color and Theming](docs/design-system.md#color-and-theming)).

- The `sessions` route of the `agents` plugin lists a `model` facet, and the `live`
  route names each running session’s source files.

- A session opened while its home is still being listed for the first time shows the
  catalog’s progress and appears when listing finishes, instead of falling back to the
  plain Log or saying the file is in no agent home.
  A session with more events than one request can scan says so, rather than offering
  “Load more events” forever, and the agents plugin’s Log, Charts, and Raw JSON code and
  styles load only when one of those views is shown, not with every folder page.

- A Git revision now offers **By age** and **Modified within**, and its Recent list,
  where Git can date its files (`git last-modified`, Git 2.53 or newer): a file is in a
  window or a band by the time of its last commit, and a file whose last commit is not
  known yet, or at all in a shallow clone, is in a last group, **Undated**, that says
  what it is older than when it can.
  A revision’s page opens at once and draws again when the ages arrive, the open file’s
  age included, and says, in the line that counts the files a filter keeps and in the
  name of the Undated group, that the ages are being read, why a read failed, or how
  many files could not be dated.
  A folder in a group or window is dated by the files that put it there, and a Recent
  list counts the files it could not date in any window.
  With an older Git a revision offers neither, as before.
  Adds `recency` to a revision’s capabilities where Git can date it, folder names to
  `/api/recent` rows, `mtime` to `/api/file` envelopes of a revision (`?ages=1` makes
  `--api` wait for the answer), and `recency_tallies` to a grouped `/api/tree`.

- The branch chooser in the Files toolbar now shows the pull request a branch is the
  head of, on a second line of its row: its state’s icon, its number, and its title.
  A branch with several shows the open one first and counts the others, and a fork’s
  branch of the same name is not the repository’s branch, so it shows none.
  The filter box then finds a branch by its pull request as well as by its name, by `#`
  and the start of a number or by the words of a title.
  The pull requests are only what the cache already holds, so the list opens as fast as
  before and fills in while the cache does; a list of tags has none
  ([The Ref Selector](docs/design-system.md#the-ref-selector)). A row lists up to six of
  a branch’s pull requests and says how many there are, a list that is open keeps its
  place and its focus as pull requests arrive for the rows above, and a filter says when
  the cache holds only some of them.
  `GET /api/source/refs` carries them as `pulls` and `pulls_total` on a row and
  `pull_requests` on the envelope, and `PLUGIN_SDK_VERSION` is unchanged: the GitHub
  plugin exports `pullStateIcon` for the chooser.

- A Git revision’s files and folders now show their age, the time of the last commit
  that changed them, as a hosting site’s file list does, on a mirror, a pull request’s
  head, and a branch or tag of a checkout alike.
  Git reads it (`git last-modified`, Git 2.53 or newer) in the background, so a page
  opens at once and shows the times on its next load, and the answer is kept per commit,
  so coming back to a branch is free and a branch whose ancestor is known, with no merge
  since, reads only the commits since it.
  A shallow clone says a file is older than its oldest commit and never dates it by that
  commit. With an older Git a revision shows no ages, as before, and `metab --doctor`
  reports the Git it found and the release it needs, and in the app’s Check Setup…. Adds
  the `file_ages` block of a pin’s `/api/capabilities`, an `ages` state on its
  `/api/tree` and `/api/index/progress`, and an `mtime` on tree nodes.

- **App contract:** the `git` check of `metab --doctor --json` gains a third detail,
  `file ages`, and is a warning when the Git is older than the release that reads file
  ages on a Git revision, in the shape it had before.
  The app lists a check’s details as it receives them, so Check Setup… shows the line
  and the warning with no change to the app, and no release floor moves.

- Images from the web now show in a repository you opened from its URL, in a pull
  request’s text, and in a folder served with `--untrusted`, as they do on github.com:
  README badges and screenshots over `https` load, fetched with no referrer sent, where
  they were links to their images.
  An image over `http` is still not loaded.
  A badge that is a link, `[![alt](image)](destination)`, keeps its destination whether
  or not its image loads: the page no longer draws an empty link and a second, visible
  one that went to the image.
  An image that is not loaded is its alt text in a small chip with an image mark, inside
  its link, and its address in the chip’s tooltip.
  **Block remote images**, in the Metabrowser menu and off unless you tick it, turns
  them all into those chips, and the page’s policy then refuses an image from the web,
  so no request for one leaves the page
  ([The Untrusted Page Policy](docs/project/architecture/arch-server-and-content.md#the-untrusted-page-policy)).
  A trusted folder’s own Markdown is unchanged; a pull request’s text, a commit’s, and a
  Markdown diff follow the setting in any folder.

- A link that holds only an image, such as a badge, no longer has a GitHub mark after
  it, in a trusted folder or an untrusted one, so the mark no longer wraps onto a line
  of its own under a row of badges
  ([External GitHub Links](docs/design-system.md#external-github-links)).

- A repository’s mirror is kept in a directory named for the repository, such as
  `~/.cache/metabrowser/repos/github-com-jlevy-markform-1bo2sp3ey2l`, where it was named
  by all 64 hexadecimal digits of an identity, in `repository-stores/`. The name is the
  repository’s readable name, its words joined by single dashes, and the first 11
  characters of the mirror’s identity digest written in base 36 (`0-9a-z`): 56.9 bits,
  which the arithmetic beside `NAME_SUFFIX_CHARS` sizes so that two mirrors on one
  machine are under one chance in a billion of taking the same first name, even at
  10,000 mirrors, the most the cache lists, and with every repository name taken to be
  the same. Chance is not what keeps two mirrors apart: the identity each mirror’s
  `store.yml` records is read before a name is claimed or a mirror is opened, and a name
  another mirror holds is never shared, so that mirror takes a longer one.
  The directory of a repository’s source, which holds what its provider said about it,
  is named the same way, such as `sources/github-com-jlevy-markform-jqlzm24hgct` where
  it was `sources/github-com--jlevy--markform--8c5e18ed6f7f`, and `source.yml` records
  it. The main heading’s note reads `mirror in ~/.cache/metabrowser/repos/<name>`,
  without the `/repository.git` every mirror ends in; its tooltip and
  `/api/source/status` still give the whole location, where
  `git -C <location> log --all` works.
  `/api/cache/stores` says each store’s `key`, is paged by it (`after` and `next_after`
  are keys, where they were identities), and reports `id` as `null` for a store whose
  record cannot be read; `/api/cache/sources` and `/api/cache/source/<slug>` name a
  source by its new slug.
  See [Store Keys](docs/project/architecture/arch-repository-stores.md#store-keys) and
  [Slugs](docs/project/architecture/arch-repository-stores.md#slugs).

- Upgrading to the `f03` cache layout, which names mirrors and sources as above: the
  first `metab` that opens a repository in an older cache renames each source and mirror
  where it stands and moves each mirror into `repos/`, so nothing is cloned again, and
  removes `repository-stores/` once it is empty.
  A source’s `source.yml` is rewritten as `RepositorySource/v2`, the contract that holds
  the new slug. A mirror no source names keeps the words its old name had, or, when it
  had none, is kept as `unattached-<11 characters>`, and an entry the rename cannot read
  or move is named in a warning and left as it is: a source under its old name in
  `sources/`, and any other entry under its old name in `repos/`. A pull request’s list
  of changed files is worked out again the first time the pull request is opened
  afterwards, since the saved list names its mirror by path.
  That first open writes to the cache, so the cache must be writable once; a read-only
  copy is not migrated.
  Until then `/api/cache/*` answers `migration_pending`. If another app sends a link to
  a repository already in the old cache, Metabrowser asks its clone question once.
  Opening the repository migrates the cache.
  A `metab` of an earlier release refuses a migrated cache and asks for an upgrade.
  Stop running `metab` servers before the first new `metab` opens a repository (the
  macOS app restarts its own).
  The upgrade refuses, and changes nothing, while a `metab` of an earlier release is
  fetching into a mirror: stop it and open the repository again.
  A server of an earlier release that is still running fails to read its mirrors until
  it is restarted, and a clone it starts afterwards is published in a new
  `repository-stores/` that this release does not read and no command lists.
  The next open of that repository clones it again; delete that directory.

- File Overview’s legend names up to nine file-type families, up from five, each at
  least 1% of the folder, then Other for the rest.
  A family at exactly 1% is named, and Details, which folds rows below that share into
  “N more”, now shows its row too.
  The rollup’s `file_type_legend` carries the new `limit`.

- File Overview’s bars start further left, at one place in every row of the Files,
  Ignored, and Total bars and of Details, with Files or Bytes and with Details open or
  closed: a label column as wide as the longest label there, the Documentation heading
  and the No extension and Markdown rows, where it had been a quarter of the table, so
  the bars start 54 px further left in the default pane.
  A longer label wraps inside the column and moves no bar, and in a pane too narrow for
  the column the bars start where they did.
  See [Aggregate Distributions](docs/design-system.md#aggregate-distributions).

- The text in a pull request’s description, comments, and reviews, and in a commit’s
  message, now has more room between it and its box’s left and right borders, so a
  heading that opens a description no longer sits against the border.
  Every bordered box that holds prose takes one design token,
  `--boxed-prose-padding-inline`, which `--github-pull-text-inset` and the commit
  message’s box read; a card’s head, a commit’s row, and a review comment’s hunk lines
  move in with the text, so an avatar and the text under it still start at one x
  ([Boxed Prose](docs/design-system.md#boxed-prose)).

- **App contract:** the macOS app asks
  `metab FOLDER --api '/api/event-log?limit=1' --format json` where Metabrowser’s own
  event log is, for Help > Open Event Log, which opens the newest segment in a window on
  the log’s own folder, even when a folder that holds it is open, and keeps that folder
  out of Open Recent. The route is unchanged, so no `metab` release the app already
  requires needs a change.
  `metab --event-log` opens the same log from a terminal: it names the directory the
  event log is written to as `ROOT`, so serving selects the newest segment, and `--api`,
  `--show`, `--walk`, and `--check-api` read it as a folder.
  A pull request page’s Details names the menu item for a server the app started, from
  `METABROWSER_SETTINGS.EVENT_REPORTS.open_menu`, and the command otherwise, from
  `open_command`. See
  [Browsing the Log](docs/dev-realtime-debugging.md#browsing-the-log).

- Metabrowser’s own event log opens in Metabrowser.
  A file named `events-*.jsonl`, such as a segment of the log a served `metab` writes to
  its state directory, is an event log, and opens as Timeline (spans nested under the
  spans that started them: a request, the job it started, the `git` and `gh` processes
  the job ran), Latency (the slowest spans and the distribution of every span’s time),
  By kind (each kind and name counted, timed, and ended), and Errors (failures by cause
  as `/api/event-log/failures` groups them, the page’s reports apart, and the work that
  had not ended when the log did), beside Raw JSON, with keys `V`, `L`, `B`, `E`, and
  `S`. Chips choose the kind and the outcome and a menu the least time.
  Each view is a route, `metab DIR --api '/api/plugin/event-log/timeline?path=<file>'`
  and its `slowest`, `kinds`, and `errors`, so a terminal reads what the page shows.
  A server whose folder holds the log, such as `metab ~`, writes its log as usual and
  leaves out the requests for the log itself; one whose folder is the log’s own writes
  none, and says so in its Details and in `metab --doctor`, which now checks the event
  log too. See [Browsing the Log](docs/dev-realtime-debugging.md#browsing-the-log).

- **App contract:** `metab --doctor --json` lists one more check, `event_log`, in
  `checks` (whether a server writes the event log, where, and what it leaves out), which
  Help > Check Setup… shows as a row of its own, since the app draws every entry of
  `checks` it receives.
  No release the app already requires needs a change: an older `metab` lacks the row,
  and the app does not look for it.

- On a Git revision, the navigation pane’s freshness line (“Fetched 1 min ago”) now sits
  above the keyboard shortcut strip, which stays the pane’s last row.

- **A size line above every Diff summary.** A commit’s page, its hover card, and a pull
  request’s page say a change set’s scale on its own line, “77 commits · 83 files
  changed · 2.3 MB compressed (14.0 MB raw diff)”. A tooltip explains the two sizes.
  The Diff summary below shows the statuses and line totals, “› 15 A, 20 D, 70 M ·
  +1,234 −6,344”. Plugins reach it as `metabrowser.changeSizeLine` and
  `metabrowser.changeSizeLineNodes`. See
  [Change Size Line](docs/design-system.md#change-size-line).

- **A commit’s and a pull request’s size, as Git pushes it.**
  `GET /api/git/commit-size/<rev>` answers a commit’s size against its first parent, and
  `GET /api/plugin/github/pull-size` a pull request’s head against its merge base: the
  thin pack `git push` sends (`pushed_bytes`), the uncompressed patch (`diff_bytes`),
  and the commits the change holds.
  Every option that could move either is pinned, so a size is measured once and kept,
  beside a mirror’s store too; the Pulls rows’ `pull-files-summary` answer carries it
  once kept, and the pull envelope names the page’s `size_route`. See
  [Change Sizes](docs/project/architecture/arch-git.md#change-sizes).

- Current Claude Code session transcripts open as agent logs with the Log and Charts
  views. Since about Claude Code 2.1.247 a transcript’s first `assistant` record comes
  after line 20, so these logs opened as plain JSONL. Queue operations, attachments, and
  session metadata records each show as one compact line.

- Codex rollout files (`~/.codex/sessions/**/rollout-*.jsonl`) open as agent logs
  through a new `codex-rollout` adapter.
  The Log shows the conversation, the commands, file changes, and MCP calls run inside
  Codex’s `exec` tool, per-response token usage, and each turn’s duration.
  The `codex exec --json` stream, which the `codex` adapter already parsed, now opens as
  an agent log too. Compressed rollouts (`.jsonl.zst`) and rollouts older than the typed
  envelope do not open yet.

- The macOS app keeps one mirror per GitHub repository.
  A pull request, branch, commit, folder, or file link, whether sent to the app or
  entered in File > Open URL…, opens the repository on its default branch and goes to
  the link’s page. A second link into the same repository opens in that window and its
  running server instead of starting the server again on the new link: the mirror
  refreshes, a pull request or a commit opens at its page, and a link to another branch
  switches the window to it.
  See [GitHub Links](docs/project/architecture/arch-macos-app.md#github-links).

- `POST /api/source/link` with `{"link": "<URL>"}` opens a link into the repository a
  mirror serves: it starts a refresh, switches the pin where the link names another
  revision, and answers the page to go to.
  `metab URL --api /api/source/link --data FILE` asks it from a terminal.

- **App contract:** The macOS app posts every link into a repository to
  `POST /api/source/link` on the repository’s server, reading `href` and `code`, and
  reads `refreshing` from `/api/source/status` while a link the mirror lacks waits for
  its refresh, where it read `ref_name` and `selection_state`. A repository’s server is
  started on the repository’s address, never on a link.
  `metab` 0.13.0 is the first release with the route.

- A repository opened by its URL now shows a branch as the mirror last fetched it, the
  way github.com does.
  When a fetch moves the branch or tag you are reading, the page follows it to the new
  commit by itself, on the same file when the new commit has it, in place of the old
  “main is now at … **Switch**” offer at the foot of the navigation pane.
  A commit opened by its ID stays put, and a pull request’s new head is still offered
  with **Switch**. `GET /api/source/status` gains `follows`, which says whether the
  served pin moves with its ref.
  See
  [Following a Branch](docs/project/architecture/arch-mirror-acquisition-and-refresh.md#following-a-branch).

- Mermaid diagrams in a pull request’s description and comments are now drawn beside a
  checkout too, not only on a repository URL’s page.
  They are laid out in a hidden frame that can load nothing, so a diagram that names an
  image cannot fetch it; one drawn around an image, Mermaid’s image shape, shows its
  source with a message that its image is not loaded
  ([Trust](docs/reference-plugin-github.md#trust)).

- Plugin SDK: `metabrowser.moduleUrl(name)` returns an on-demand module bundle’s
  absolute URL, for a frame that imports it in its own realm, and the Markdown plugin’s
  `drawDiagrams(root, {isolated: true})` lays untrusted diagrams out in that frame
  ([Browser SDK](docs/plugin-sdk-reference.md#browser-sdk)).

- A pull request’s Diff summary that has not arrived at the late threshold now says so
  in place of its placeholder, and a failed refresh’s line ends the same way, each with
  **Details**: what the server is still running, the failures in the window by cause
  with the message, the addresses that failed, and the latest calls, the last probe of
  GitHub, and the page’s own slow or unfinished work, with links to the records.
  The page reports to the event log what only it saw: a request slower than the
  slow-request threshold or still pending at it, a frame that froze it, and a wait still
  running at the late threshold, and how that wait ended, `never_completed` when the
  reader left first. A wait counts only the time its tab was shown.
  Every request a page sends to its server’s `/api/` carries the page’s client ID in the
  `x-metabrowser-client` header, which the server’s records of the request and of the
  jobs and processes it starts carry as `client`, so
  `metab . --api '/api/event-log?client=<page>'` reads everything one page asked for and
  saw. `POST /api/event-log/client` is new.
  `/api/event-log/failures` lists the page’s reports under `page_reports`, apart from
  the causes it ranks.
  See [What the Page Reports](docs/dev-realtime-debugging.md#what-the-page-reports).

- For plugin authors: `mb.eventReports`, present once the shell has loaded the
  `event-reports` bundle (`mb.ensureAsset("event-reports")`), names a wait the event log
  hears of if it runs late (`wait(name, {startedAt, detail, onLate})`, ended with
  `end(outcome)`) and paints the Details for a query (`showDetails(panel, query)`).

- In the macOS app’s folder chooser, under a window’s title, each row’s folder or cloud
  mark now stands on the line of the folder’s name, with its location or “In another
  window” on the line below the name, rather than centered between the two lines.
  A location too long for one line is cut in the middle, as the Switch Folder panel cuts
  it, and the row’s tooltip shows all of it.
  The Switch Folder panel’s rows match.

- Markdown lays itself out with the HTML attributes github.com keeps, as github.com
  does: `align` on a paragraph, `div`, heading, image, or table cell or row, and `width`
  and `height` on an image or a table cell.
  Metabrowser’s own README, a 192-pixel logo in a `<p align="center">` over a centered
  title, drew its logo at the file’s 512 pixels against the left edge with active
  content off (a repository URL, a served mirror, or `--untrusted`), whose allowlist
  dropped both attributes.
  In every render an image sized by its `height` alone now takes that height, an image
  floated by `align` keeps github.com’s room beside it and stays inside the document, an
  image sized or aligned by these attributes has no margin, so a badge sits on its line
  of text, and a table cell’s or row’s `align` sets the cell’s text.
  An `<img>` with both a `width` and a `height` now draws at exactly that size, as on
  github.com, even where a narrow pane caps its width and its height stays; before, it
  kept its file’s proportions.
  A wiki embed sized as `![[image.png|640x480]]` keeps its file’s proportions, as
  before. See [Markdown](docs/reference-files.md#markdown).

- An open branch and tag list keeps its place when the Files toolbar is drawn again, as
  it is when files in the folder change and while the index warms up.
  The list jumped back to its top, with no rows drawn there, and the row the reader had
  reached went out of view.

- **Controls, badges, and messages follow one design system throughout**: every
  focusable control draws the same inset focus ring; status text (added and deleted line
  counts, failures, badges) reads at full contrast in both themes; run and agent badges
  have dark-theme colors; failures and partial results in folder Overview, the Treemap,
  diffs, and embedded notes are notice boxes with a severity; Retry buttons, the
  structured view’s copy button, and the text fields in the menu and ref selector use
  the shared primitives; counts follow your locale everywhere; and the GitHub plugin
  says a rate limit, a failed load, or a refused refresh in one wording, without HTTP
  status codes. See [Design System](docs/design-system.md).

- **Plugin authors**: new shared tokens `--focus-ring-width`, `--focus-ring-color`,
  `--focus-ring-offset`, `--status-*-text`, `--badge-*-bg` and `--badge-*-text`, and
  `--diff-add-row-bg` / `--diff-del-row-bg`, and a `.field` primitive for text fields
  ([Design System](docs/design-system.md)).

- A failed GitHub refresh now says what actually went wrong, such as “GitHub could not
  be reached because the connection to api.github.com at 20.172.24.160 timed out; other
  sites are reachable” or “GitHub answered HTTP 503”, in place of “gh could not reach
  api.github.com”. When `gh` gives up with no answer, Metabrowser checks the network
  itself, resolving `api.github.com` and connecting to each address (through the proxy
  `gh` would use), to tell an unreachable GitHub from a slow one; on macOS, when GitHub
  cannot be reached and no proxy is set, it also opens one connection to
  `captive.apple.com`, the host macOS checks for a working network, to say whether other
  sites are reachable.
  `METABROWSER_NETWORK_PROBE_CONTROL=0` turns that connection off, and
  `METABROWSER_NETWORK_PROBE=0` the whole check.
  A repeated failure says how many calls to GitHub failed in the last hour, and
  `metab . --api /api/event-log/failures` lists recent failures by cause; see
  [GitHub Failures](docs/dev-realtime-debugging.md#github-failures).

- A served Metabrowser writes a structured event log, one JSON line for every request,
  for the background jobs that refresh and prepare what a page shows (pull request and
  file list refreshes, comparison listings, the pull request prefetch, a checkout’s idle
  comparison, GitHub status checks, and repository rediscovery), and for every `git` or
  `gh` process that runs to completion, with how long it took, how it ended, and what
  started it. A streaming `git` session, such as a history or tree reader, is not
  recorded on its own; the request that reads it is.
  Work that never finishes, such as a pull request refresh whose `gh` stops answering,
  is on record within seconds, and a `gh` timeout says where it stalled.
  The log lives under `~/.local/state/metabrowser/events/` (or `METABROWSER_STATE_DIR`),
  bounded in size, and `metab . --api '/api/event-log?outcome=timeout,failed'` reads it;
  see [Event Log](docs/dev-realtime-debugging.md#event-log).

- **App contract:** The macOS app passes `METABROWSER_STATE_DIR`, `XDG_STATE_HOME`, and
  `METABROWSER_EVENT_LOG` from its own environment to the servers it starts, so their
  event log goes where, and only when, those say.
  An older `metab` ignores them.

- A pull request opened after the Pulls tab’s catalog last read the repository, opened
  by a link while the list shows the other filter, is now selected in the list once the
  catalog reads it
  ([Navigation Reveals the Item](docs/design-system.md#navigation-reveals-the-item)).
  Before, the list kept saying “#N is not in this list.”

- The note that a pull request is further down than the Pulls list draws no longer
  disappears and comes back at each page you scroll in.

- The branch and tag chooser lists every branch, tag, and remote branch.
  It showed the first 100 and said “filter to narrow” for the rest.
  Each list is now newest first, by the date of each one’s last commit, which its row
  shows as an age: branches listed by name before, and tags by when they were tagged.
  A mirror’s default branch, or the branch a checkout has checked out, still lists
  first. The list draws only the rows near its view, so scrolling and the arrow keys cost
  the same over ten thousand branches as over a thousand.
  Asking again for a list whose refs have not moved runs no Git, except for a list of
  more than about 9,000 refs, or from a repository with too many unpacked refs to check
  cheaply: those run Git each time.
  For API callers, `GET /api/source/refs` takes no `limit` and answers no `limit`,
  `total`, or `truncated`.

- Markdown documents now draw fenced `mermaid` blocks as diagrams, as GitHub does, with
  the same Mermaid release GitHub uses, in the page’s light or dark theme.
  Hovering a diagram shows buttons to copy its source, show the source in its place, and
  open it in a dialog that zooms and pans with buttons, keys, the wheel, a pinch, or a
  drag. A diagram Mermaid cannot parse shows the parse error above its source.
  Mermaid loads only for a document that has a diagram, and its `click` callbacks never
  run. With active content off, diagrams are drawn as pictures, and a label keeps its
  bold and line breaks but drops any image or link.
  `.mmd` and `.mermaid` files open as one diagram, with a Diagram view and a Source
  view. See [Browsing Files](docs/reference-files.md#markdown).

- A pull request’s description and comments draw their `mermaid` blocks as pictures too,
  as GitHub draws them there, when Metabrowser serves a repository or pull-request URL.
  Beside a checkout, whose page may run without the untrusted page’s protections, they
  still show the block’s source.

- A fenced `svg` block in Markdown now shows as code, as GitHub shows it, where it was
  drawn as an image.

- For plugin authors: `metabrowser.ensureModule(name)` imports a published ES module
  bundle once and resolves to its namespace, beside `ensureAsset` for script bundles.
  The inert render now keeps `lang="mermaid"` on a `pre`, and no other `lang` value.
  The Markdown plugin’s `drawDiagrams(root, {inert})` draws the diagrams of a KPress
  render another plugin placed, as images unless `inert: false`.

- A repository opened by its URL is headed by its name alone in the navigation column,
  and a branch or tag of a local checkout by the folder’s name alone: the branch and the
  short commit no longer follow the name there.
  The branch and tag selector under the heading names the branch, and the heading’s
  tooltip names the full commit.

- A short commit ID is the size of the text around it wherever it appears, in a commit’s
  page and hover card, the branch and tag selector, the freshness row, and a pull
  request’s timeline. Its monospace face is scaled to the x-height of the interface sans
  in each font set, where it read larger than the text beside it in some places and
  smaller in others ([Short Commit IDs](docs/design-system.md#short-commit-ids)).

- Opening a pull request that the Pulls tab’s Open or Closed filter leaves out, by a
  link, Quick Search, Back, a stack key, or its address, now moves the list to All, or
  to the pull request’s own filter when it is too far down All, and selects it there,
  instead of saying “#N is not listed under Closed.”
  Under All, one too far down All moves the list to its own filter the same way, instead
  of saying “#N is not among the pull requests loaded.”
  A filter you pick while a pull request is shown stays as you picked it, with no note
  about the pull request it leaves out
  ([Navigation Reveals the Item](docs/design-system.md#navigation-reveals-the-item)).

- The macOS app’s File > Open URL… now opens a GitHub URL typed without its scheme
  instead of asking for the full URL: `github.com/owner/repo` and
  `//github.com/owner/repo` get `https://`, and `http://github.com/…` becomes
  `https://`. The field shows the full URL it checks.
  The app accepts `owner/repo` and refuses other sites’ addresses, local paths, and SSH
  addresses. On the command line, `metab github.com/owner/repo` opens
  `https://github.com/owner/repo` when nothing on disk has that name; a folder that does
  is still served, so write the `https://` to open the repository whatever is on disk.
  `owner/repo` alone is still a path.
  See [the app’s guide](docs/guide-macos-app.md#opening-github-links) and
  [What ROOT Names](docs/reference-cli.md#what-root-names).

- The main page’s blue focus ring is no longer covered at its top by a pull request’s
  tabs, or by any page drawn over the pane with a background of its own.

- The navigation column’s path row is shorter, so the space around the folder’s name
  matches the space around the Files, Pulls, and Commits tabs below it.

- The address above a file’s or a folder’s name is the twin of the navigation’s path row
  beside it: the same height and text size, its rule on the same line across the window,
  and its text on the same baseline as the folder’s name.
  See [View Headers](docs/design-system.md#view-headers).

- The Up arrow before a file’s or a folder’s address is a plain arrow, framed only while
  it is hovered or focused, as the chevron that hides the navigation pane is.
  It is a larger target, at the size of the smallest a pointer should have to hit.

- The View on GitHub button sits at the end of the title’s first line, its label on the
  title’s baseline, on a file’s, a folder’s, a pull request’s, and a commit’s page
  alike. In a main view too narrow to hold a name of ordinary length beside it, a file’s
  or a folder’s moves up to the address row, so the name is not broken mid-word.
  See [View on GitHub](docs/design-system.md#view-on-github).

- The space between a page’s title and the details under it is one moderate gap on a
  file’s, a folder’s, a pull request’s, and a commit’s page.
  A pull request’s title or a commit’s subject on one line no longer holds an empty
  second line above its details.
  A pull request opened from the Pulls tab shows its own title while its record loads,
  and one whose record is slow to arrive keeps the loading title’s height, so the page
  does not move when the record lands.
  See [Page Headers](docs/design-system.md#page-headers).

- A short commit ID is seven characters everywhere, as GitHub shows them, and on the
  page always in the commit-ID face and the same gray: the branch chooser’s button and
  rows, the page heading, the Commits tab, the freshness offer, and the pull request
  page, its timeline’s commit links included.
  The CLI’s messages, `metab --version`, and the macOS app’s About box cut an ID to the
  same seven. See [Short Commit IDs](docs/design-system.md#short-commit-ids).
  The JSON routes still carry full IDs, and the history routes’ `short_id` is still
  Git’s own abbreviation.

- The plugin SDK has `metabrowser.shortCommit(commit)`, which cuts a commit ID to the
  length the page shows.

- The macOS app records the full commit it was built from (`MetabrowserSourceCommit`),
  and a release check compares it whole with the tag’s commit rather than as a prefix.

- **App contract:** The macOS app copies `SHORT_COMMIT_CHARS` from
  `src/metabrowser/commit_ids.py` as `AppIdentity.shortCommitChars`, the length its
  About box shows of the build’s commit; `tests/golden/app-contract-copies.txt` records
  it.

- In the macOS app, a GitHub link for a repository you have a checkout of open in a
  window now opens beside it: when the repository’s mirror has no window yet, the mirror
  opens as a new tab of the checkout’s window rather than in a window of its own.
  A checkout is matched by the GitHub repository its `origin` names, not by its folder’s
  name, and of several such windows the one you used most recently takes it
  ([Opening GitHub Links](docs/guide-macos-app.md#opening-github-links)).

- **App contract:** `GET /api/identity` now reports `repository`, the lowercase
  `https://github.com/<owner>/<repo>` a served checkout’s `origin` names or a mirror
  mirrors, or `null` for none on github.com.
  The macOS app reads it to find a checkout of a link’s repository; with a `metab` that
  lacks it, a link’s mirror opens as before.

- In the macOS app, Edit > Find (Command-F) works on every page.
  The find bar used to search through AppKit’s text finder, which found nothing on a
  Metabrowser page; it now runs WebKit’s own find, which searches the whole page as a
  browser’s does, including after you open another file in place.
  Return and Command-G find the next match, Shift-Return and Shift-Command-G the
  previous one, Command-E uses the selection, and Escape closes the bar.

- A commit’s page shows the rest of its message as Markdown, as a pull request’s page
  shows its description, through the same renderer and allowlist: lines wrapped at 72
  columns join into paragraphs, `-` and `*` lines are lists, indented and fenced code
  stays code, and an absolute link opens in a new tab
  ([Browsing History](docs/reference-git-history.md)). Git’s trailers, such as
  `Signed-off-by:` and `Co-Authored-By:`, follow the text as written, one per line.
  `#123` and a bare URL stay text, as in a description, and HTML is reduced to the same
  plain markup. A body longer than a description may be
  (`GIT_COMMIT_BODY_MARKDOWN_MAX_BYTES`), or one the renderer refuses, is shown as
  written, with a notice that says why.
  The new `GET /api/git/commit-markdown/<rev>` answers the body’s rendered `html`, its
  `trailers` as written, the `link_base` its links were resolved against, and KPress’s
  stylesheets, and `422` `body_too_large` past the bound.

- The Files tab’s filter chevron no longer shows a count of the filters set.
  Clear, beside it, already says some are set, and without the count Clear and the
  chevron stay on Group by’s line in a Git checkout instead of wrapping below it.

- Show ignored moves from the Files tab’s filter row into the drawer behind the chevron,
  after Minimum file size, so the row holds the branch and tag chooser where there is
  one, Group by, Clear, and the chevron.
  The chevron’s badge now counts Show ignored while it is off, since the closed drawer
  hides it. See [Grouping the Files Tree](docs/design-system.md#grouping-the-files-tree).

- The chevron that hides the navigation pane has no plate of its own, so the page’s edge
  and the pane’s shadow show through it, and it sits a little closer to that edge.
  Holding Shift now shows its Backslash badge, which the button used to cover.

- **App contract:** What the macOS app reads of `metab` is declared in one file,
  `apps/macos/metab-contract.toml`, and recorded in one golden,
  `tests/golden/app-contract.txt`: every command the app runs and every route it asks,
  with the keys and lines it reads of each answer, and beside it each value of `metab`’s
  that the app copies.
  A change to any of them is a change to that contract, which a changelog entry now
  names with `**App contract:**`, or `**App contract fix:**` for a bug fix, and which
  ships in a minor or major release: `make lint-check` fails a branch that changes the
  contract without such an entry, and a patch release whose section holds one
  ([The App’s Contract with metab](docs/project/architecture/arch-app-contract.md)).
  `python -m devtools.check_app_contract accepts /path/to/metab` asks any `metab`
  whether it takes every command the app runs.

- A folder created while Metabrowser is watching no longer counts twice in the file
  counts and sizes of the folders above it when two refreshes reach it at once, such as
  the watcher’s and an activity refresh, or when a file inside it changes while the
  folder is still being read.
  On a folder watched by polling, a deleted file no longer comes off the totals of the
  folders above it twice.
  A refresh now sets the totals of the folders it touches, and of those above them, from
  the files the index holds.

- In the macOS app, a page’s View on GitHub button opens the item’s page on github.com
  in a native popover below the button, over most of the window.
  Escape, Command-W, or a click outside closes it, and opened again soon after for the
  same item it is as you left it.
  Its header has Back, Forward, the github.com location, Copy Link, and Open in Browser,
  and while it has the keyboard View > Back, Forward, Reload Page, and zoom act on it.
  A Command-click on the button opens your default browser instead, and a GitHub link
  sent to the app still opens Metabrowser’s view of it.
  The macOS app guide’s View on GitHub section has the details.

- In the macOS app, signing in to github.com in the View on GitHub popover holds in
  every window and tab and after a relaunch: every popover shares one persistent store
  of its own, apart from Metabrowser’s pages and your browser.
  Metabrowser > Clear Website Data… signs you out of github.com, or of every site, and
  removes what it stored.

- Every page that github.com has a page for has one **View on GitHub** button in its
  header’s upper right: a file, a folder, the served root, each of a pull request’s
  tabs, and a commit’s page.
  It opens the page on github.com in a new tab, and its chevron’s menu offers **Copy
  Link** and **Open in Browser**; the arrow keys, Home, End, Escape, and Tab work in the
  menu. A file or folder links to the version `origin` has, as of your last fetch: at
  your commit once it is pushed, and before then at the commit your branch last shared
  with its upstream branch, or with `origin`’s default branch.
  A file with local edits links to its pushed version; a file only your unpushed commits
  hold, a staged file in no commit, an untracked or ignored file, and a deleted one have
  no button. The button replaces the View on GitHub link among a pull request’s dates.
  See [View on GitHub](docs/design-system.md#view-on-github).

- `metab --api '/api/counterpart?page=<page>'` answers a page’s github.com counterpart,
  or why it has none, and plugins can draw the same button with `mountCounterpart` and
  `counterpartButton`
  ([Rendering and Formatting](docs/plugin-sdk-reference.md#rendering-and-formatting)).

- The navigation pane can be hidden: a chevron at the start of the main page’s foot, on
  the row of the navigation’s shortcut hints, slides the page over the pane to fill the
  window and turns to point back, and a second click shows the pane again.
  Backslash does the same from anywhere outside a text field, and so does
  Shift-Backslash (`|`). Help lists it, and holding Shift shows it on the chevron.
  While the pane is hidden its keys, such as `0` and `F`, do nothing until it is shown.
  See [Hiding the Navigation Pane](docs/design-system.md#hiding-the-navigation-pane).

- A file’s or a folder’s size and age, and a folder’s file count, now sit just to the
  right of its name in the view header, on the name’s baseline, rather than on a line of
  their own under it, so the header is 26 px shorter.
  A file’s badges, such as Gzip or a run’s status, move with them.
  A name too long for its row now wraps, whole, with the metadata after its last line,
  where it was cut short with the whole name as its tooltip; where the metadata does not
  fit after the name, it wraps to the next line, whole
  ([View Headers](docs/design-system.md#view-headers)).

- The macOS app has **File > Close Folder**, which closes the folder the front window
  shows in every window that shows it.
  Each of those windows shows the folder open in the background that you looked at last,
  or closes if there is none, and the folder’s server stops.
  A folder open in the background is saved with the session and reopens in the
  background, starting its server only when a window shows it.
  Close Folder does nothing while a dialog or panel is open on one of those windows.

- A macOS app window’s title is a folder chooser.
  Click it, marked by a small chevron, for the open folders and the recent ones;
  choosing one shows it in this window, and the folder the window showed stays open in
  the background, so switching back is instant.
  A folder another window shows brings that window forward instead, and a recent GitHub
  repository opens in a window of its own.
  Option opens the choice in a new window, and **Close Background Folders** closes the
  folders no window shows.
  A double-click on the title opens the chooser too, rather than zooming the window; the
  rest of the title bar still zooms.
  View > Switch Folder… (Shift-Command-O) lists the same folders from the keyboard, in a
  panel, the last one shown first, filtered as you type.

- The macOS app’s File > Open Folder… shows hidden folders and files, so a folder such
  as `~/.claude`, where Claude Code keeps its logs, can be chosen without first pressing
  Command-Shift-Period, which still hides them.

- The branch and tag chooser is in the Files tab’s toolbar, before Group by, instead of
  above the tabs, since it chooses what the Files tab shows and nothing else.
  The Commits tab no longer follows it.
  A local checkout’s Commits tab shows the checkout’s history whichever branch or tag
  the Files tab shows, and keeps working when another tab switches the server; a
  commit’s page is read as before.
  A repository URL’s Commits tab shows the default branch’s history whichever branch,
  tag, or commit the Files tab shows, so a `/tree/<branch>` or `/pull/<n>` address no
  longer narrows it to that branch’s or pull request’s commits.
  When another tab switches a checkout’s server, the offer to reload is at the foot of
  the pane, where every tab shows it, as a mirror’s freshness row is.
  Each branch and tag in the chooser’s list shows its commit’s short ID in the commit-ID
  face and that commit’s age, with the exact time as its tooltip, a tag’s being its
  commit’s. A commit’s short ID has one length in the list, on the button, in the
  navigation heading, and in a mirror’s offer of a newer commit, which now shows it in
  the commit-ID face. The working tree row names the folder by its path, with the
  folder’s own name kept whole, in place of “Live local files”.
  `GET /api/source/refs` rows gain `committed_at`, and its `working_tree` gains the
  folder’s `name` and `location`.

- `metab --doctor` reports what GitHub work needs from GitHub CLI: the `gh` it found and
  its version, the account it is signed in to, that account’s token scopes, and one
  state (`ok`, `gh_missing`, `gh_too_old`, `not_logged_in`, `missing_scope`,
  `network_error`, or `gh_failed`) with the command or page that fixes it.
  A token GitHub refuses in `GH_TOKEN` or `GITHUB_TOKEN` names that variable, since `gh`
  will not sign in while it is set.
  `--doctor --json` carries the same report as `github`, and
  `POST /api/plugin/github/status` serves it to any page or tool.
  The report never changes the doctor’s exit status.
  Opening a pull-request URL now checks it first: when `gh` is missing, too old, or not
  signed in and the pull request is not cached, the command stops with exit status 1 and
  that step, without cloning anything, where it used to clone and then serve the default
  branch. A repository that is not found while the token lacks the `repo` scope now says
  so, with the `gh auth refresh` command that adds it.

- A pull request’s Changes now opens a changed YAML or JSON file in **Rendered**, as it
  opens a Markdown file: the tree the file view draws, with added and removed keys and
  items in the change gutter, and a changed value as its old row removed and its new row
  added, wrapped so a long string shows where it changed.
  Mappings and lists that hold a change are open, as far as a first screen of rows
  allows, and unchanged ones closed; a long list draws a page at a time behind a “… N
  more” row that also counts the changes it holds, so a large changed file opens and
  responds at once. Aliases and merge keys read as the values they name.
  **Source** shows the exact diff, and the only view of a change to a comment, quoting,
  or key order, or of a value whose type changed and whose text did not, such as a date
  that became the string that spells it; the tree says so above it.
  A file with a key twice in one mapping, or too large or too deeply nested for the
  rendered view, opens in Source.
  A Markdown file’s front matter now shows in **Rendered** as the Document view’s
  Frontmatter disclosure, open with each changed key marked when it changed; a
  front-matter change no longer shows only in Source, and front matter that does not
  load leaves its lines to Source while the body still renders.
  `GET /api/plugin/github/pull-rendered-diff` answers a YAML or JSON file as
  `structured-diff-v1`, a refusal of such a file included, and a Markdown answer carries
  `frontmatter`. See
  [Reviewing Pull Requests](docs/reference-plugin-github.md#rendered-yaml-and-json-in-changes).

- For plugin authors: the structured plugin’s `materializeRows` and
  `calculateOptimalExpansion` now write a row’s path by position (`$/3/0`) instead of by
  key (`$.a[0]`), and `materializeRows` takes options.
  `renderRowHtml` and `expansion`, the file view’s first-draw expansion options, are
  new. These, a tree row’s fields and the rows’ `data-path` values are internal to
  Metabrowser’s views and may change; `renderInlineTree` remains the stable embedding
  contract.

- The macOS app needs `metab` 0.13.0 or later; 0.12.0 is too old.
  A `metab` change the app depends on ships in a new minor or major release, never a
  patch ([Choosing a Version](docs/dev-publishing.md#choosing-a-version)). A source
  checkout reports the next minor release as its development version, and `make install`
  or any `uv run` rebuilds that version after each new commit or tag.

- `metab --doctor` checks the setup as well as the plugins: `metab` itself (version,
  Python, how it was installed, and whether the macOS app `--present` would open runs
  it), Git against the floors for cloning and for a partial clone, and the configuration
  and cache directories.
  A directory that cannot be created is a problem; low free space for a clone, and a
  directory override the macOS app’s servers do not get, are warnings.
  Each check has a state, details, and the step that fixes it, and `--doctor --json`
  lists them, the plugins and `open_in` first, under `checks`
  ([Diagnostics](docs/reference-cli.md#diagnostics-and-plugins)). A warning never
  changes the exit status; a broken configuration or cache directory exits 1. A
  configuration directory with a problem is listed once, not also under `open_in`.

- Opening a pull request that is not cached needs `gh` 2.81.0 or later, the release that
  added `gh auth status --json`; an older `gh` already stopped there in this release,
  and a public clone or a cached pull request still opens with one.
  `metab --doctor` and the GitHub status route report an older `gh` by its version, with
  `gh_minimum`, and its fix is the upgrade for how `gh` was installed:
  `brew upgrade gh`, `sudo port upgrade gh`, or the install page.
  The status’s new `remedy` gives that fix in the checks’ `{text, command, url}` shape,
  and names a command only for one that runs as written.

- The macOS app has Help > Check Setup…, which runs `metab --doctor --json` as the app’s
  servers run it and shows each check with its fix, Check Again, and Copy Report;
  Settings’ Run Doctor button is now Check Setup… and opens it
  ([Checking the Setup](docs/guide-macos-app.md#checking-the-setup)). The step that
  upgrades an older `metab` uses the tool that installed it: uv, pipx, or
  `git pull && make install` in a source checkout.

- **App contract:** Help > Check Setup… reads `metab --doctor --json`: `ok`, `problems`,
  each entry of `checks` (`id`, `title`, `state`, `summary`, `details[].name` and
  `.value`, and `remedy`’s `text`, `command`, and `url`), and `github`’s `state`,
  `message`, `remedy`, `gh_path`, `gh_version`, `gh_minimum`, and `account`. It sets
  `METABROWSER_DOCTOR_APP` to its own bundle, whose `MetabrowserMinimumMetab` the
  `metab` check compares with.
  The doctor’s configuration and cache checks rely on the app giving its servers none of
  the storage variables (`STORAGE_OVERRIDES` in `cli/doctor.py`).

- A pull request’s description no longer shows as raw Markdown for a second or more when
  the pull request opens before its full record is cached.
  The page opened on the description prepared ahead of selection and asked for no
  Markdown until the full record arrived; now it renders that description at once, and
  the record that follows keeps the render.
  A text whose render is still on its way past the page’s short first-paint hold shows a
  quiet placeholder in its place, never its source; source shows only when the render
  will not come, with the line that says why.
  The same holds for the comments in view when the full record arrives, which are now
  asked for before they first show, and the placeholder stops pulsing under reduced
  motion. `GET /api/plugin/github/pull-markdown` renders a pull request’s description
  from its prepared core when no record is cached, and answers `core_revision` for it.

- In the Pulls list, a pull request’s three lines are one row: they hover, show as
  selected, and take keyboard focus together, as a Files row does.
  Up and Down move between whole pull requests, Enter opens one, Space shows or hides
  its changed files, and Right and Left show and hide them as on a folder.
  Clicking the title or number opens the pull request without showing its files;
  clicking anywhere on the third line, the one with the chevron, shows or hides them,
  and that line shows its own hover on the chevron.
  The third line no longer takes focus of its own, and screen readers no longer meet it
  as a button inside the row: the row says whether its files are open, and is described
  by the third line’s words.
  Moving onto a pull request, or revealing one, scrolls all three of its lines into
  view. Every key acts on the pull request with focus, even after a refresh of the list.

- The rule under the Files totals and under the Pulls count and connection lines now
  runs the navigation pane’s full width, as the rules under the tabs and the toolbars
  do. It stopped 11 px short of the pane’s right edge, where the tree’s scrollbar has its
  space. These lines now stand under their tab’s toolbar rather than at the top of the
  list, so they stay in view while the tree or the list scrolls, as the Commits tally
  does. A line that comes or goes while the list is scrolled, such as the note that a
  recency window may be out of date, now moves the rows by its height.

- `metab ROOT --present` opens the target in a browser when no app takes it, and the new
  `open_in` preference chooses: `auto`, the default, uses the app when an installed
  build takes the target and otherwise a browser; `app` uses the app or nothing, exiting
  4 as before; and `browser` never looks for the app.
  `--open-in WHERE` sets it for one command, `METABROWSER_OPEN_IN` for a shell, and
  `open_in` in `config.yml`, a setting `ApplicationConfig` now declares, for good; a
  value that is not one of the three is an `Error:` line naming where it was read.
  For a browser, `--present` starts `metab ROOT` detached, in a session of its own with
  its output in a log in the temporary folder, waits for its `Serving` line and for that
  address to answer `/api/identity` as a server of the target, and reports
  `delivered_to: browser` with the server’s `url`, `pid`, and `log`; the server opens
  the page once it answers and runs until `kill` stops it.
  Its codes are `server_started` and `server_starting` (status 0) and `server_failed`
  (status 1); under `auto` the report’s `fallback` says why no app took the target.
  `present_browser: false` in `config.yml` turns browser delivery off: `--present` then
  opens a target in the app or nowhere, with `browser_off` and status 4. No option of
  the command overrides it, and `--present` refuses `--config-dir`; the environment
  still chooses the configuration directory (`METABROWSER_CONFIG_DIR`,
  `XDG_CONFIG_HOME`, `HOME`), and one without `config.yml` allows a browser.
  Set it with any sandbox rule for `metab --present`, which otherwise lets an agent
  start a server outside the sandbox for any path.
  Every `--present` report gains `open_in`, `open_in_source`, `url`, `pid`, `log`, and
  `fallback`, and `--present --dry-run` adds a `decision`: where the target would go and
  why, looking the app up but sending nothing and starting nothing; its status still
  says only whether ROOT resolved.
  `--app-bundle-id` is now valid with `--dry-run`, and refused with `--open-in browser`.
  `metab --doctor` reports the preference, where it was read, and the app it finds, as
  an `open_in` line and an `open_in` object in `--doctor --json`; an unreadable
  preference, or `app` with no app to take a target, is a problem.
  Bare `metab ROOT` is unchanged and does not read the preference.
  The agent skill gives the user `.url` for a page opened in a browser, adds
  `--open-in browser` for when the user asks for one, stops the server with `kill` when
  the user is done, adds `--open-in app` to every rerun outside the sandbox, and never
  reruns a delivery to a browser there.
  See
  [choosing the app or a browser](docs/reference-cli.md#choosing-the-app-or-a-browser).

- Each file-type category has one icon, its most important format’s, drawn in the
  heading’s gray: Documentation leads with Markdown’s icon.
  It leads the category’s heading in File Overview’s Details, in the Files tab’s **By
  file type** sections, and in the File type menu’s sections, with the headings’ type
  unchanged. `/api/tree?group_by=type` names it on each group as `icon`, and an age
  group’s is `null`. The design system’s **File-Type Category Icons** lists each choice
  and why.

- Changelog entries for unreleased changes are files under `changelog.d/`, one per
  change, which a release folds into this changelog (`changelog.d/README.md`). A pull
  request that adds an entry to the Unreleased section directly fails `make lint-check`,
  and `python -m devtools.changelog show` prints the Unreleased section with every
  pending entry folded in.

- An agent log event’s chevron and a code block’s copy button draw the app’s one chevron
  and copy icon. The chevron was larger and thinner than every other one, and the copy
  button an older shape than the app’s other copy buttons.
  For plugin authors, `mb.icons` no longer has `chevron`, `step`, `process`, `dep`, or
  `alert`, so each now returns `""`; a disclosure chevron is `mb.icons.toggle`. The type
  registry schema’s `icon` (`file-type-registry.schema.json`) now permits only the
  shapes the recommended registry gives a category or a format, so a registry that gives
  one any of those five, or `folder`, `fileSymlink`, `gear`, `sun`, `moon`, `print`,
  `serif`, `sans`, or `toggle`, fails validation.
  See the [Icon Catalog](docs/design-system-icons.md).

- Choosing a branch or tag in the branch and tag chooser no longer flashes **Reload** on
  the page you are leaving.
  That page went on asking the server for data during the switch, and a refresh of its
  Files totals that fell due then was refused, as a request from a page left behind is,
  which the page took for a switch made in another tab.
  It now holds its requests while the switch is under way.

- The macOS app shows a first clone’s progress in the window of the repository being
  opened: how far the clone has got, how fast, and for how long, as `metab` reports it
  in Terminal, then that it is reading the pull request the link names.
  A repository that could not be cloned because of GitHub says which problem it is: the
  repository was not found or your account cannot read it, which is also how a
  signed-out GitHub CLI shows until the app checks the sign-in itself; it was not found
  and GitHub CLI was not found either; the connection failed; or GitHub is limiting
  requests or answered with an error.
  The window shows `metab`’s message and the `gh` commands that fix the problem, each
  with Copy, a Copy Message button that copies all of it, and Retry.
  The app tries a repository that was not found again when you switch back to it, so a
  sign-in in Terminal clears the failure; other failures wait for Retry.
  See [the app’s guide](docs/guide-macos-app.md#opening-github-links).

- A link to one file of a pull request’s **Changes** on GitHub, such as
  `https://github.com/o/r/pull/7/changes#diff-<hash>R12` or its older `/files` spelling,
  now opens that file, and a `/pull/7/changes` link, which `metab` refused, opens the
  Changes tab as `/pull/7/files` does.
  GitHub names the file in the link only as a hash of its path, so `metab` finds which
  changed file it is in the list of changed files it has cached, or in the pull
  request’s comparison in the repository it has cloned, without fetching, and the page
  opens at `/pull/7/files/<path>`. `metab <URL>` says so with `file:` and, for a link to
  a line, `diff_line:` lines, since the Changes tab opens at the file and not yet at the
  line. Before, the anchor was ignored and the link opened the whole Changes tab, which
  is still what it opens, with the reason, when the file is not one the pull request
  changes, its path has no address on the Changes tab, or the cache cannot yet say.
  `metab <URL> --present --dry-run` reports no page for such a link, since only the
  cache can name the file, and hands the app the link with its anchor.

- With the Files tab grouped by age, each section’s name is drawn in the age color its
  files’ ages show: Past hour in the yellow of a file changed minutes ago, then quieter
  yellow-greens through Past month, Older in the oldest age’s gray, and Live in Live’s
  orange. Only the color changes, in both themes; the headings keep their size and
  weight, and grouping by file type is unchanged.

- A file’s and a folder’s header is now a view header of three rows on the main view’s
  ground: a quiet line with the Up button and the folders that hold the item, then the
  item’s icon and its name at the page title’s size, then its badges, size, file count,
  and age, “4.7 MB · 138 files · 8m ago”, in the navigation rows’ inks.
  The size and age moved from the header’s upper right to the line under the name, and a
  file’s header shows its age too, from a new `mtime` in the `/api/file` envelope.
  A file now has the Up button a folder has, which `U` presses; the item’s own name is
  the title, so the address no longer ends in a crumb that reopens the page.
  The header and its tabs share the content’s white or dark ground with one rule under
  the tabs, where the header was a gray band with a rule of its own above the tabs; a
  pull request’s tabs moved onto that ground too.
  Copy path sits at the end of the quiet line, so the name keeps its row.
  The line holds its height and puts the age last, so a value arriving or an age
  changing width moves nothing; in a narrow pane values leave it from the end, each
  whole. See [View Headers](docs/design-system.md#view-headers).

- In the macOS app, Open Recent, the Dock menu and the title’s path menu show folders
  with the page’s own outline folder glyph, drawn in the menu’s ink like a repository’s
  cloud, instead of Finder’s colored folder.

- In a navigation pane too narrow for the Files toolbar’s controls, the Files tree no
  longer moves down as the page loads.
  The toolbar wraps to a second line when its controls arrive, and the tree, shown under
  the one-line placeholder before them, moved 30 px with it at the narrowest pane.
  The tree now waits for the toolbar, and shows in the frame the toolbar is filled.

- A local checkout has a branch and tag chooser.
  A folder that is a repository’s root shows the button a repository URL’s page has,
  under the navigation header, and opens on **Working tree**: your files on disk.
  Its list has the working tree first, then the checkout’s branches, with the
  checked-out one marked, its tags, and its remote-tracking branches under **Remotes**.
  Choosing a branch or tag shows its last commit, read from the repository’s own Git
  objects: nothing is checked out, fetched, or written, so your working tree, your
  index, and `HEAD` are untouched.
  The checked-out branch, chosen there, shows what is committed, and **Working tree**
  returns to your live files.
  A branch or tag is read-only and runs under the untrusted profile, as a repository
  URL’s page does, and the folder’s own profile returns with the working tree.
  `metab <folder> --ref <name>` opens the folder on a branch, tag, remote-tracking
  branch, or commit ID from the start, when serving and with `--api`, `--show`, and
  `--check-api`. `GET /api/source/refs` and `POST /api/source/pin` answer a checkout
  too, with `kind=remote` and `{"working_tree": true}`. A pinned revision is now never
  served under a trusting profile, whatever the process was started with: the profile is
  the subject’s, so a mirror’s page and a checkout’s revision are untrusted by
  construction and not by a flag.
  A branch or tag of a checkout is read without running anything the checkout’s Git
  configuration names, a diff driver (a submodule’s included) or a signature program,
  and without fetching into a partial clone, where an object the clone lacks is reported
  as unavailable. That last guarantee needs a Git as recent as cloning does, and a newer
  one in a partial clone, so with an older Git the list says which release it needs and
  the working tree is served as before.
  The Commits tab of a folder no longer runs a signature program: where the repository’s
  or your own Git configuration sets `log.showSignature`, Git verified each commit it
  listed, and Metabrowser shows no signature state.
  See
  [Branches and Tags of a Local Checkout](docs/reference-git-history.md#branches-and-tags-of-a-local-checkout).

- Metabrowser now keeps a list of recent targets, the folders and repositories opened
  lately, and the macOS app’s File > Open Recent shows it.
  Every `metab` that serves records what it serves, so the menu lists folders opened in
  either build of the app and folders served from Terminal, most recent first, up to the
  list’s own length. Before, the menu showed macOS’s recent-documents list, which holds
  ten entries unless System Settings says otherwise, only folders that build of the app
  had been asked to open, and none served by `metab`. `metab --recent` lists the
  entries, with `--json` for a script; `--recent-forget` and `--recent-clear` remove
  them, and `--recent-add` records one without serving it.
  An entry is a folder or a repository, with the file opened as its `target` when
  `metab FILE` opened a file’s folder.
  The list is `recent-targets.yml` in the configuration directory, which serving a
  folder now creates. The Dock icon’s menu lists the same items.
  Only an open changes the order: the windows the app restores at launch do not, and
  `METABROWSER_RECORD_RECENT=0` keeps a server, such as a benchmark’s, out of the list.
  The menu starts empty the first time this build of the app runs: what macOS listed
  before is not carried over, and the windows it restores are not opens.
  The app now needs a `metab` with `--recent`, and names the upgrade for one without.
  See [Recent Targets](docs/reference-cli.md#recent-targets).

- A pull request’s page shows its changes’ counts at once, “36 files changed · 2 A, 3 D,
  31 M · +2,076 −224”, from the changed-files list the Pulls tab keeps, while it reads
  the full Diff summary, which then replaces the line in place.
  Opened from a Pulls row, the page asks nothing for it; opened at its address, one
  quick read of the cache.
  A list of an earlier head or base, after new commits were pushed or the pull request
  was retargeted, is not shown.
  The changed-files summary route (`/api/plugin/github/pull-files-summary`) now also
  says what each list was listed against, its `base` commit or GitHub’s `base_ref`.

- A pull request’s page opened at its address, or from a Pulls row whose record is not
  cached yet, shows the Diff summary’s gentle loading box from its first paint, after
  the usual short quiet period, instead of an empty row until GitHub’s first answer
  arrives, which took a second or more.
  Once the server first answers, a pull request that is not GitHub’s, one served from a
  checkout that has no Git store yet, or one whose refresh failed with nothing running
  shows no box. The pull request route (`/api/plugin/github/pull`) says
  `"no_store": true` when its server has no Git store to compare in.

- A page that opens at a file deep in a long folder, one the page could not draw with
  its first rows, now scrolls the file’s row into the Files tab once its folders have
  opened. Before, the row was scrolled while its folder was still opening, within the
  folder rather than the tab, and once the folder was open it lay far below the tab,
  which had stayed at its top: the 906th file of a 1,000-file folder sat 7,433 px down.

- A pull request revealed in the Pulls tab before its stacks are read stays in view
  under its stack when they arrive while the reader is on another tab, or just after the
  tab’s button brings the list back.
  Before, the list came back where the pull request had stood in the flat list, with the
  pull request regrouped far above it.

- Rendering a Markdown document from an untrusted source can no longer hold the server.
  Every document rendered under the untrusted profile, a served mirror’s files, a folder
  served with `--untrusted`, and a pull request’s description and comments, now renders
  in the server’s Markdown child process under a deadline, instead of on a server thread
  that could not be stopped: a crafted document could hold the server for many seconds
  per reload, and reloads stacked.
  A document’s YAML front matter is still read in the server before it renders, by the
  bounded loader in `frontmatter_yaml.py`, and the server’s event loop never walks what
  it read. A render past the deadline stops the child, and the page shows the document’s
  source with one line saying why; a pull request text shows its plain text with the
  same kind of line, and the folder Overview’s README panel shows the line and the
  README’s source instead of a render error.
  The server remembers the refusal for that document for ten minutes, so reloading it is
  refused at once. `/api/kpress/render` answers such a document `422` with
  `"type": "kpress_render_refused"` and the code `render_deadline`, and
  `/api/plugin/github/pull-markdown` answers `422` with the same code; `remembered` says
  whether the answer is a refusal kept from an earlier render.
  One slow document no longer holds every other one: a render whose page went away is
  stopped, a diff projection never waits behind a document’s render, and past a few
  documents at once a render is answered `503` `renderer_busy`, and the page says the
  renderer is busy and to reload.
  Fenced code in these documents renders as plain text, as the page already showed it.
  `METABROWSER_INERT_RENDER_DEADLINE_MS` changes the deadline, and must be at least 1. A
  served mirror and a served `--untrusted` folder start the child as they open, and a
  served pull request’s page as it is first read, so a first document or comment does
  not wait for it; a one-shot `--api` command starts it only when it renders.

- The shortcut strip at the foot of the navigation pane now lists Shift first, as Reveal
  keys, ahead of `?` for Help: holding Shift shows each key on the control it reaches.
  The strip stays one row: in a navigation pane too narrow for all of it, it drops Quick
  Search, then Help, and always shows Shift; their keys still work, and Help and holding
  Shift still list them.
  See [Keyboard Shortcuts](docs/reference-keyboard-shortcuts.md).

- Security: a Markdown file’s front matter can no longer stall the server.
  YAML aliases let a few hundred bytes of front matter stand for millions of values: 310
  bytes of seven alias levels made `/api/file` spend over a second building 39 MB of
  JSON, answering nothing else meanwhile, and each further level multiplied both by
  nine. Merge keys (`<<`), merges nested inline, and a duplicated key did the same inside
  the YAML parser itself, and so did `!!timestamp` on a list, the last two into the
  error message; flow lists nested hundreds deep cost the parser seconds.
  A served GitHub mirror or a folder served with `--untrusted` could carry such a file,
  and so could a downloaded repository served as a trusted folder.
  Front matter is now measured before it is built, and Metabrowser builds it itself,
  leaving the YAML parser only its scalars.
  It is refused when, written out without its aliases, it is larger than
  `FRONTMATTER_MAX_EXPANDED_SIZE` characters (`frontmatter_yaml.py`), when it or its
  value through its aliases nests more than `YAML_MAX_DEPTH` levels, when an alias sits
  inside the value it names, or when it declares a YAML version other than 1.2: the file
  reads as text, and its header badge and rendered document say why, in at most
  `YAML_ERROR_MAX_CHARS` characters, naming a line rather than quoting it.
  The `.yaml` prefix that `yaml_has_key` and `yaml_value_prefix` read goes through the
  same loader. The parse runs off the server’s event loop on every path, and an
  uncompressed file’s front matter is read only from its first `FRONTMATTER_MAX_BYTES`,
  as a compressed file’s and a pinned revision’s already were.
  Tags JSON has no type for (`!!binary`, `!!set`, `.nan`, a sequence or date as a key,
  an integer past Python’s digit limit, a lone surrogate from an escape) now answer as
  JSON values, and every tag or scalar the parser refuses, and nesting too deep to
  parse, answers with its reason; before, some of these showed a served folder’s file as
  an internal error, and a pinned revision answered them with a server error.
  The parser no longer writes a warning to the server’s log for each reused anchor name.

- Plugin authors: `frontmatter_has_key` and `yaml_has_key` now match a key that is not a
  string by its JSON text, the spelling a renderer already received, so `"1"` matches a
  YAML `1:` key and `"true"` a `true:` key.
  Keys are compared by that text, so `1:` and `"1":` in one mapping are a duplicate.
  `yaml_has_key` and `yaml_value_prefix` now read YAML 1.2, as front matter and the
  structured viewer do: `on`, `yes`, `no`, and `12:30:45` are strings rather than
  booleans and numbers, and `0o17` and `1e3` are numbers rather than strings.
  A `.yaml` prefix no longer matches when it is not UTF-8, declares another YAML version
  (`%YAML 1.1`), nests past `YAML_MAX_DEPTH`, or holds aliases that write out past
  `_YAML_PREFIX_MAX_EXPANDED_SIZE`. A key that appears twice in it keeps its last value,
  as it did before. See [Kind Rules](docs/plugin-sdk-reference.md#kind-rules).

- The file and folder headers no longer have a print button.
  A rendered Markdown document has one instead, at the top right of its page: opened as
  a file, and as the README on a folder’s Overview.
  It prints the document, as Command-P does, and is drawn only where the page is wide
  enough for it to sit beside the text without covering any.
  Command-P, or Control-P outside macOS, still prints every view, and in the macOS app
  File > Print does; a source view, which had the header’s button, now prints that way.
  For plugin authors, the Markdown builtin’s `mountRendered` takes
  `printIndicator: true` to draw the button, off unless asked.
  See [Print](docs/design-system.md#print).

- `metab ROOT --present` hands a folder, a file, or a GitHub URL to the macOS app and
  reports what it sent.
  It finds the app through LaunchServices, the release build first and then the
  development build, or the one `--app-bundle-id` or `METABROWSER_APP_BUNDLE_ID` names,
  and sends the target with `/usr/bin/open -b`; it clones, fetches, and serves nothing.
  `--present --dry-run --format json` prints what would be sent: the target’s `kind`,
  its `root` (an absolute folder, or the repository’s canonical GitHub URL with no ref),
  its `page`, null where only the repository’s mirror knows it, the `handoff` that
  `open -b` is given, or a `refusal` with a code and a message.
  A file named alone is handed over alone, for the app to place in the most specific
  folder it has open; a file `--path` names is handed over after ROOT, so the app opens
  the root named. It exits 3 when ROOT cannot be presented, 4 when no app takes it, and 5
  when LaunchServices could not be asked or refused it, as in a sandbox; the report
  names the case in `code`, and says `confirmed: false`, because the app does not answer
  yet. It sends only to the installed app: a bundle at `/Applications/Metabrowser.app` or
  `~/Applications/Metabrowser.app` whose `Info.plist` names it Metabrowser and declares
  `MetabrowserOpensURLs` true, so an older build is never sent a URL it would drop,
  another app is never sent a file, and a build registered where it was built is refused
  unless `METABROWSER_ALLOW_UNINSTALLED_APP=1`.

- The agent skill hands a folder, a file, or a GitHub URL to the macOS app with
  `metab --present TARGET --format json`, and acts on the exit status: it tells you what
  it handed over, and that the app was asked rather than that a window shows it (status
  0), shows a refusal’s reason (3), serves the page and gives you its address when no
  app takes it (4) or when `metab` predates `--present` (2), and asks to rerun the
  command outside its sandbox, or serves instead, when LaunchServices is blocked (5). It
  writes `--present` first, and runs the command alone, so that one sandbox rule for the
  prefix `metab --present` matches it.
  [Working with agents](docs/guide-working-with-agents.md#let-an-agent-reach-the-app-from-a-sandbox)
  gives that rule for Claude Code (`sandbox.excludedCommands`) and Codex (a prefix
  rule), and warns that it runs `metab` with your full access: it is safe only for a
  `metab` the agent cannot write, never a source checkout the agent works in, whose
  editable install runs code the agent can change.
  `metab --present --version` checks a build for the flag without presenting anything.
  `tests/test_skill_commands.py` fails when the skill’s `--present` recipes are not
  commands `tests/golden/cli-present-delivery.txt` runs against a stand-in app, or when
  a status its table restates is not the one the code ends that case with.

- `metab COMMIT_URL` opens at the commit’s page, `/commit/<full id>`, instead of the
  tree at that commit.

- The macOS app opens GitHub links: a repository, a pull request, a commit, or a file or
  folder at a ref, sent with `metab URL --present` or `open -b`. Before, the app took
  such a link and did nothing.
  `metab URL --present --dry-run --format json` resolves each link, one at a time, and
  the app opens the repository’s mirror in its one window, cloning the repository or
  reusing its cache as `metab URL` does; a link `metab` refuses shows `metab`’s message,
  and what a burst of links could not open is said in one alert.
  An incoming link asks before cloning a repository the cache does not hold.
  Cancel is the default, and other links go on opening.
  A link to a repository with an open window navigates that window to the revision it
  names and keeps its server running.
  The app says when GitHub has nothing the link names.
  Servers start on the canonical link `metab` hands back, never on the link as sent, so
  a token in a link reaches no server.
  A first clone is no longer stopped 60 seconds after its server started: the app waits
  as long as the clone reports progress, up to `metab`’s own bound on a clone, and
  folders opened meanwhile start at once.
  The app now requires a `metab` with `--present`, which setup checks, and its
  `Info.plist` declares `MetabrowserOpensURLs`, which `--present` reads before it sends
  anything. A repository’s window does not come back with the last session.
  See [the app’s guide](docs/guide-macos-app.md#opening-github-links).

- The macOS app’s File menu has Open URL… (Command-L), which opens a full GitHub URL you
  paste or type, a repository, a pull request, a commit, or a file or folder, as a link
  sent to the app opens: `metab URL --present --dry-run --format json` checks it, and it
  opens in the repository’s mirror, never a checkout.
  A space or a letter outside ASCII in the path is sent encoded, as a browser sends it.
  The panel stays open while Metabrowser checks its runtime or resolves the URL, and
  shows errors below the field.
  File > Open… is now Open Folder…. See
  [the app’s guide](docs/guide-macos-app.md#opening-github-links).

- The Treemap tab shows File Overview’s file-type legend under its bars.
  Pointing at an entry highlights every cell of that family, its segments in the bars,
  and the entry; pointing at a cell or a segment highlights it and its family’s entry.
  See [Folder Treemap](docs/design-system.md#folder-treemap).

- Each pull request keeps its own comparison manifest beside the store, so a
  repository’s Diff summaries no longer replace each other’s. The bank held sixteen
  direct-mapped slots, where 19 open pull requests kept about 11 manifests, and each of
  the rest was listed by Git again (about 77 ms) whenever it was opened.
  Manifests are now `github-pull-manifests/pull-<n>.json`; their epochs are still
  direct-mapped by comparison, so detecting a corrupt comparison invalidates it for
  every pull request that keeps it.
  The sixteen slot files v0.12 kept are no longer read; each is at most one manifest.

- A pull request’s Diff summary and Changes are read from the manifest kept beside the
  store after an upgrade, and after any edit of the source of an editable install.
  A kept manifest named the build that wrote it, so each of those listed every
  comparison with Git again.
  It now names the diff document’s schema and the listing it was read from
  (`MANIFEST_LISTING` in `diff/adapters/git.py`); manifests kept before this change are
  listed once more.

- A pull request’s page says how fresh it is once, at the end of the author’s line, in
  muted text after a dot: “jlevy wants to merge 1 commit · Fetched just now via GitHub
  CLI”. It no longer says “Checked just now · fetched 3 h ago”: a check that found
  nothing changed does not make what is shown newer, so the page names the fetch alone.
  Where the line has no room for all of it, the note leaves the line rather than cutting
  the author’s name or sentence short.
  A rate limit’s hold, “GitHub rate limit · next check at 2:05 PM”, is said in its
  place, a time of day when the limit lifts today and a short date and time otherwise,
  cut short with its whole text as a tooltip rather than leaving the line.
  Refresh ends the row of ages, after View on GitHub and Browse code, and takes the
  number after theirs.
  While a refresh runs it stays in its place, muted, and keeps its number, so an offer’s
  number after it does not move.
  On a narrow pane the ages are cut short before View on GitHub and Browse code.
  When fetching a pull request’s changes is refused, the reason is said on Changes,
  beside Retry changes, rather than on the header.
  The age ticking and Refresh appearing move nothing.
  The line under the row of ages is there only while it has something to say: a failure,
  a message, or an offer to switch to the pull request’s head.
  See [The Pull Request Page](docs/design-system.md#the-pull-request-page).

- In the Pulls tab, a pull request’s row starts at the list’s left edge, and only the
  rows of a stack are indented, under their stack’s row: each one’s state icon under the
  stack’s icon and its title under the stack’s label.
  A row’s three lines start at one place: the chevron on the third line sits under the
  state icon, just before the change counts it opens, which line up with the title and
  the number above them, and the changed files it opens hang one level under it.
  See [The Pulls Tab](docs/design-system.md#the-pulls-tab).

- The modified status color, the “M” in “2 A, 45 M” wherever a change is summed, reads
  clearly yellow: dark gold in the light theme, where it read olive, and a brighter
  yellow in the dark theme, where it read as tan.

- Two writes of the same cached file at once no longer fail, rarely, with an entry that
  “was replaced while it was being checked”.
  Each write first removes the temporary files a crashed write left beside its target,
  and it could take another write’s new temporary file for one in the moment between
  that write creating it and locking it.
  A pull request’s changed files, refreshed twice at once, could then fail to be cached.
  Now a write creates and locks its temporary file under a shared lock on the folder,
  and the removal runs only while it holds that lock exclusively.
  A write waits for that lock only briefly; if another process keeps it, as a stopped
  one can, the write goes ahead without it and logs a warning.
  See
  [Atomic Writes](docs/project/architecture/arch-repository-stores.md#atomic-writes).

- The agent skill’s commands now produce output an agent can parse, and its recipes stop
  with a nonzero status when `metab` fails.
  Every `--api` recipe asks for `--format json` and writes the answer to a file that
  `jq` reads only when `metab` succeeded, so a repository that cannot be read, a pull
  request with no diff, or a pin that is not the pull request’s head stops the recipe,
  where a pipe into `jq` printed nothing, `null`, or the default branch’s file.
  Whether a pull request was read comes from the record’s `state` and
  `last_refresh.outcome`, not from a line of prose, and a new recipe fetches a pull
  request beside a checkout, where a read never fetches one.
  The skill no longer says `--api` refuses `/api/stream`. It now says that a served pin
  can move, that `--diff-check` can take more than a minute in a large repository, that
  a server’s address answers a moment after its `Serving` line, and that `--remote` is
  for the user’s own terminal, and it lists `/pull/<n>/files/<path>`. It says that it is
  tested against the `metab` of its own commit.
  Using an unreleased feature on `main` can require a source checkout’s `metab`. The
  `tests/test_skill_commands.py` check fails when a flag, route, recipe, or field name
  in it drifts from that `metab`.

- A Pulls row now leads with its title, right after the state icon, on its first line,
  and puts the stack position, number, author, and age on the second; its author’s
  avatar is a little smaller.
  Where a row or a stack heading is too narrow for its file status counts (“2 A, 30 M”),
  they are left out whole, and its line totals stay, rather than being cut short with an
  ellipsis.

- On a folder’s Overview, pointing at a File Overview legend entry, its dot or its
  words, now highlights every bar of its family on screen: its segment in the Files,
  Ignored, and Total bars, and its row in Details while that is open.
  It shows that family’s file count and byte size beside the entry.
  Pointing at a segment highlights that segment, and its tooltip, beside the segment,
  also names the family.
  Either way the family’s legend entry answers too: its dot highlights and its name
  takes the family’s color.
  The hover holds while the folder’s totals update under the pointer.
  See [Aggregate Distributions](docs/design-system.md#aggregate-distributions).

- A hovered bar segment, File Overview’s or the Treemap’s tally bars’, is a step darker
  on the light page and lighter on the dark one, twice the bar’s thickness rather than
  one and a half, and eases in and out rather than springing past its size.
  While it is hovered it shimmers gently, slower and fainter than a loading block’s
  pulse. A hovered Treemap cell lifts by the same stronger step.
  With reduced motion set, the highlight appears at once, without the easing or the
  shimmer. See
  [Hover Styles the Thing Under the Pointer](docs/design-system.md#hover-styles-the-thing-under-the-pointer).

- The Pulls tab’s change lines, each row’s file and line totals, arrive in seconds
  rather than tens of seconds on a cold cache.
  The prefetch now lists the changed files of the open pull requests in view from the
  local store, comparing each head with the mirror’s base branch, before it reads any
  record: the heads the store lacks come in one Git fetch, a served checkout attaches
  its store for this if no page has yet, and the lists cost no GitHub API requests.
  Before, each list waited its turn behind a record read of several seconds, and most
  came from GitHub; on this repository’s own Pulls tab with a fresh cache, the last of
  11 rows’ lines went from 40.6 s to 10.4 s after the tab opened.

- A cached record read at the moment a refresh rewrites it is no longer taken as
  missing. The storage checks refuse a file that is replaced while they check it; a read
  of a record now opens the rewritten one and checks it again, so it reads the old
  record or the new. Before, a pull request’s changed files read at that moment could say
  that no refresh had ended and that the list was current, though the last refresh had
  ended `account_changed` and the list was stale, and the list itself could read as
  unreadable. The answer to a request that starts a refresh of the changed files
  (`/api/plugin/github/pull-files-refresh`) or of the list of pull requests
  (`/api/plugin/github/pulls-refresh`) now shows the list as that refresh found it; it
  could show the refresh’s own outcome when the refresh ended at once, as one with no
  `gh` does.

- On Python 3.12, `metab --api` asking the diff plugin for a Git comparison could,
  rarely, hang without answering when Git failed to list it.
  The check for a textconv driver that runs beside the listing was left running, and
  Python 3.12 could wait forever, on its way out, for that check’s Git.
  Now whichever of the two fails first stops the other, and its Git, before the
  comparison answers, so a failed check no longer leaves the listing’s `git diff`
  running either.

- A folder Overview’s README keeps the table of contents it has opened as a file: the
  rail beside the README in a wide pane, and in a narrower one the toggle that fades in
  as you scroll to the README’s beginning and out above it, where it had none.
  Its entries, and links to the README’s own headings, scroll the Overview and put the
  heading on the folder’s address instead of opening the README as a file.
  For plugin authors, `metabrowser.kpressInitToc(container, config)` hands KPress its
  per-binding configuration, and the Markdown builtin’s `mountRendered` takes a
  `pagePath`. See
  [Embedded Document Navigation](docs/design-system.md#embedded-document-navigation).

- The Files panel’s totals no longer move the tree when the count of ignored files
  arrives. The ignored count is a line of its own under the tracked count, “+ 248,189
  ignored (10.1 GB)”, and the line is drawn from the folder’s own totals in the page’s
  first frame, so a folder with ignored files shows both lines from the start and one
  with none shows one.
  In a pane too narrow for them, the tracked and ignored counts’ sizes are cut short at
  their end instead of wrapping, and each line’s whole figure is its tooltip.
  While a folder is still being scanned, the ignored line is held with a pulsing
  placeholder, after a short quiet period, and the count fills it in place; if the
  folder turns out to have nothing ignored, the line says “No ignored files” instead of
  going away. An early count taken while the scan is still running no longer decides the
  line. The tracked count no longer reads as the combined figure for a moment before the
  ignored count arrives, and no longer steps back to an older figure when a slower count
  arrives after a newer one.
  See [Navigation Metadata Line](docs/design-system.md#navigation-metadata-line).

- KPress moves to 0.3.8. The table of contents now follows the section you are reading
  in webviews without `IntersectionObserver` through KPress’s own fallback, which
  replaces Metabrowser’s, and a reader-pane reload on a URL with a fragment returns to
  the saved position in WebKit.
  That fallback, and the table of contents Metabrowser draws for an untrusted document
  (a served mirror or an `--untrusted` folder), step past a heading inside a closed
  disclosure instead of marking its section as the one you are reading.
  Keyboard input (`kbd`) and sample output (`samp`) are set in the app’s code face at
  KPress’s code size, as other code is, instead of the browser’s default monospace at
  the size of the text around them, and code in a link’s preview popover is set in the
  app’s code face. In a document, inline code, code blocks, blockquotes, and the table of
  contents look the same as before; the styles Metabrowser added for them are now
  KPress’s defaults. The rendered view of a Markdown diff now draws as a document does,
  in the app’s colors instead of KPress’s own: quoted text has the document’s rule
  beside it and its muted color, where it had neither; inline code is square, with the
  document’s padding, where its corners were rounded; inline and block code have the
  document’s edge color; text, links, and table rules take the app’s colors; and in the
  dark theme the rendered diff sits on the page’s background instead of a darker one.
  For plugin authors: `--kpress-code-border` and `--kpress-code-radius` set the edge and
  corners of inline and block code, and KPress’s inline code is square by default.
  Metabrowser now maps KPress’s color and corner tokens on every `.kpress` element in
  the page, not only under `.metabrowser-kpress-host`, so a plugin’s own KPress fragment
  draws in the app’s palette.
  A plugin that wants other values on its own fragment sets them on the `.kpress`
  element, in its own stylesheet, with a selector of at least two classes.

- Each pull request’s row in the Pulls tab has a third line, its brief change line, “21
  A, 7 D, 15 M · +1,234 −567”, in the coloring of the Diff summary’s, with no file
  total, so walking the list shows the size of each change.
  It sums the pull request’s cached list of changed files, the list its tree shows, as a
  stack’s heading sums its pull requests’, so a stack of one shows the same line.
  It never asks GitHub: the lists are the ones the tab already reads for the rows in
  view and for trees you open, read for every row drawn in one request when the browser
  is idle, and read again only when a row’s head moves or its list is listed again.
  A gray placeholder holds the line’s place while it is read, so nothing moves when it
  arrives, and a row whose files have not been listed shows the chevron alone.
  The line carries the chevron for the pull request’s changed files, which start
  collapsed: a click on the row’s title or number opens the pull request and expands
  nothing, and only a click on the chevron or the change line opens or closes them.
  No row expands on its own, so Up, Down, `J`, and `K` walk the pull requests with every
  tree as it was. On the keyboard the change line is the row’s child: Right goes to it,
  where Enter or Space opens or closes the files, Right opens them or goes to the first,
  Left closes them and then goes back to the row, and Up goes back too; Space on the row
  itself no longer toggles the files.
  Screen readers hear the change line as “Changed files: 21 added, 7 deleted, 15
  modified; 1,234 lines added, 567 deleted”.
  A row is 61 px tall, where it was 43 px.
  A new cache-only route, `/api/plugin/github/pull-files-summary`, answers what each
  named pull request’s changed files sum to.
  See [The Pulls Tab](docs/design-system.md#the-pulls-tab).

- Each “Stack #N” heading in the Pulls tab shows what the whole stack changes, in the
  brief change line the Diff summary uses: “Stack #286 · 10 A, 5 D, 4 M · +1,234 −567”.
  A stack is the pull requests it is made of, merged or open, so the numbers are theirs
  accumulated: each pull request’s own changed files, the list its row shows when
  opened, every file counted once, and every pull request’s added and deleted lines
  summed. A file one layer adds and another edits counts once, as added.
  They are read from the local cache with no GitHub request, for the stacks in view,
  when the browser is idle, and read again when one of a stack’s pull requests moves,
  its members change, or one of its pull requests’ changed files arrives or is read
  again, so a heading fills in as its pull requests’ files are fetched; a gray
  placeholder holds the line’s place while it is first read, and a screen reader hears
  that the change is pending.
  The Pulls tab fetches the changed files of a drawn stack’s pull requests that it
  lacks, after the rows you are looking at, so a closed stack’s heading fills in too.
  Line totals that could not be counted exactly, as for a binary file, are followed by a
  muted “(estimated)”, which a screen reader hears too.
  In a narrow Pulls column the line’s file statuses are cut short first, and the whole
  line goes where its totals do not fit, so the heading stays one line.
  Screen readers hear the line in words after the stack’s name.
  A new cache-only route, `/api/plugin/github/stack-change`, answers a stack’s combined
  change. See [Stacks](docs/design-system.md#stack-groups-in-the-pulls-tab).

- A commit’s page and a pull request’s page share one header design.
  Every line under the title is the regular body size, 14 px, the Diff summary’s header
  included, which was 13 px on both pages, and a pull request’s “Opened …” and “Fetched
  … via GitHub CLI” lines, which were 12 px; the Diff summary is 14 px in a patch’s
  toolbar too. On both pages the title is followed by the author, drawn the same way, a
  profile icon and then the bold name.
  A commit’s page then has its revision and refs on their own line, where a pull request
  has its branches, then “Committed 3d ago”, where a pull request has “Opened …”, and
  then the Diff summary, as a pull request’s header ends.
  The profile icon is the author’s GitHub avatar where a pull request has one, and a
  neutral person icon in the same place where there is none, so the name starts where it
  would beside an avatar; a commit’s author shows the person icon.
  A pull request’s author with no avatar on GitHub now shows it too, in the header and
  on the Conversation; a Pulls row still shows no icon for one.
  For plugin authors, `metabrowser.actorIdentity(name, options)` and
  `metabrowser.actorIdentityHtml(name, options)` draw a person as the shell does.
  See [Page Headers](docs/design-system.md#page-headers) and
  [Actor Identity](docs/design-system.md#actor-identity).

- A Files tree row’s tooltip stays under a pointer that has not moved when something
  else on the page repaints.
  The folder view’s totals, drawing again as the folder’s sums arrived, put away the
  row’s tooltip, and so did the filter bar’s rebuild when it put focus back on its own
  control; the tooltip vanished, or never appeared, until the pointer left the row.
  A rebuild that puts focus back where it was no longer counts as focus moving, so it
  leaves the tooltip be.
  For plugin authors, `mb.tooltip.hide(within)` puts the tooltip away when its anchor is
  `within` or inside it, or has left the document, so a view that repaints or is
  disposed clears its own tooltip, even after its markup is gone, and leaves another
  surface’s; `hide()` with no argument hides whatever tooltip there is but one in the
  navigation’s header, as before.
  See
  [A Surface Puts Away Only Its Own Tooltip](docs/design-system.md#a-surface-puts-away-only-its-own-tooltip).

- Secondary metadata, such as ages, update and fetch times, counts, and sizes, is the
  size of the text beside it, where it was a step smaller.
  The navigation column reads at 13 px throughout, its metadata included: a file’s size
  and age in Files, a commit’s author and age in Commits, a pull request’s author and
  age in Pulls, and “Fetched just now” at the column’s foot, all 12 px in 0.12.0, so
  “Updated just now” under the Pulls filters and the ages in the rows under it are one
  size. The main view reads at the body size, 14 px, its metadata included.
  A file’s or a folder’s header, its path, size, count, age, and mirror note, and a diff
  file bar, its path, change letter, line counts, and note, are 14 px, where the path
  was 13 px and the rest 12 px.
  A commit’s files outside the served folder are 14 px, and their line counts, which
  were 10 px, take the row’s size.
  A pull request’s Checks summary and each check, its other quiet notes, a treemap’s
  status line, and a byte view’s note were 12 px; a review comment’s file was 13 px.
  A notice, such as a partly loaded file’s, is 14 px in the main view and 13 px in the
  navigation column, where it was 12 px in both, and so is the Files tab’s “No files
  match the filters.” A tooltip’s detail lines, a file’s size and age, are the tooltip’s
  14 px, where they were 12 px; and Help’s descriptions, Quick Search’s status, and a
  changed-files tree’s line counts are their lists’ 13 px, where they were 12 px.
  In a Commits row too narrow for both, the author’s name ends in an ellipsis and the
  age stays whole; at the narrowest navigation pane the age was cut off at its end.
  Chips, badges, buttons, menus, keycaps, labels, and code keep their sizes.
  For plugin authors, an age from `metabrowser.formatAge` and a `.notice` set no size of
  their own, so they read at their container’s size, where both were 12 px.
  See [Type Scale](docs/design-system.md#type-scale).

- A rendered document no longer shows a Diagnostics disclosure because KPress’s
  sanitizer removed raw HTML from it.
  The disclosure appeared above every document ending in the guideline footer comment,
  above the README for its centered icon block, and above a document whose `<script>`
  was removed, which GitHub also removes silently.
  Faults the author can fix, such as a broken anchor or unparseable front matter, still
  show. For plugin authors and `--api` readers, `/api/kpress/render` now answers what the
  sanitizer removed in `sanitizer_diagnostics`, apart from `diagnostics`.

- KPress moves to 0.3.6. A README’s `<p align="center">` icon block renders centered, as
  on GitHub, and a stripped comment or a non-breaking space no longer counts as
  sanitized HTML.

- A pull request you have opened before shows its Diff summary at once when you open it
  again, and its Changes opens with no wait, whether you first opened it on Conversation
  or on Changes: what a page reads of a comparison is kept for the page’s session, until
  a reload, instead of being read again, once the browser was idle, on every visit.
  A pull request whose head or base moved is read anew.
  What is kept is bounded, and a comparison past the bound, or one too large to keep, is
  read as before, once the browser is idle, from the browser’s cache.
  The Pulls tab also reads ahead, behind you, the comparisons of the pull requests you
  are likely to open next: the open one, the rows the pointer or focus rests on, the
  open pull request’s neighbours in its stacks, and the rows above and below the one
  that takes Tab, from the local repository cache with no GitHub request, and only while
  the tab is shown and you are online.
  See [Diff Summary](docs/design-system.md#diff-summary).

- The folder’s name at the top of the navigation is Home, and `0` and Shift-0 go there
  too: the folder’s home view exactly as a fresh load of it shows it.
  From any tab, Files comes to the front and the folder is drawn at Overview, and every
  tab goes back to its first: Pulls opens its list next, with every stack open, no pull
  request’s changed files open, and `P` focusing its first row, and a pull request
  opened from it opens on Conversation, rather than returning to the tab you left.
  Filters and Group by return to their defaults, the filter drawer closes, and the tree,
  scrolled to the top, closes the folders you opened.
  It happens in the page: the name no longer reloads the page, which from the Commits
  tab with no commit selected came back to Commits.
  What the page has loaded stays, and only the tree and the folder’s own view ask the
  server again, as a change of filter and a return to Files do.
  Back returns to where you were, and a Command-click or middle click still opens the
  folder in a new tab.
  The name now hugs its text and takes a link’s hover and focus treatment, and screen
  readers call it “Home:” and the name.
  Its tooltip shows only details: the full path, counts, and age.
  Help, the Shift reveal, and the keymap list `0`. See
  [Home](docs/design-system.md#home).

- A pull request’s “Fetched … via GitHub CLI” line is one of its header’s metadata
  lines: as tall as the “Opened …” line above it, and 6 px under it, or under the labels
  where the pull request has them.
  Its Refresh or Fetch and Switch to the head are text actions, as Browse code is, in
  place of bordered buttons that made the line 26 px.
  While the comparison its Diff summary is drawn from is on its way and read, the
  summary’s row shows the gray, slowly pulsing block the Commits tally shows while it
  counts, after the same short quiet period, from a pull request’s preview through its
  record, and the summary takes its place without moving anything; a comparison that
  cannot be read leaves the row empty, as it was, until it is read again.
  A reload or a direct link to a pull request no longer shows its empty header and tabs
  first when the record arrives within that quiet period, so the tabs do not jump up as
  a pull request with no labels arrives; after a slower read they still do.
  See [The Pull Request Page](docs/design-system.md#layout) and
  [Diff Summary](docs/design-system.md#diff-summary).

- Every count summary bolds its numbers and keeps its words regular, with its separators
  and commas gray, and each status count, number and letter, bold in its status’s color.
  The numbers are now bold in the Diff summary’s header, “**8** files changed · **8
  M**”, on a commit’s page, in a pull request’s header, and in a patch’s toolbar; in the
  Files totals, as in “**15,458** files (**324.1 MB**)”, and the filter’s “Filtered to”
  line; in the Commits tally; in a pull request’s Checks summary; and in a commit’s
  files outside the served folder.
  The Diff summary is new; the others were regular in 0.12.0, as was the file count of
  the totals line a diff’s toolbar showed in its place, whose line totals were bold
  already. The Pulls count’s number stays bold, as it was in 0.12.0. A size is bold with
  its unit, and what a screen reader hears is unchanged.
  A commit’s hover card in the Commits tab says its changes as the Diff summary’s header
  does, “**32** files changed · **4 A**, **28 M** · +1,921 −160”, in place of its two
  rows, “28 M 4 A files” and “+1921 −160 lines”, whose added and deleted counts were
  green and red; a screen reader hears them in words.
  Plugins can paint a count summary as the shell does with
  `metabrowser.countPartsNodes(parts)`, a status count among its parts as
  `{status, letter, count}`, and a brief change line, “10 A, 5 D, 4 M · +1,234 −567”,
  the one component the Diff summary’s header and the hover card share, with
  `metabrowser.changeLine(change)` and `metabrowser.changeLineNodes(line)`. See
  [Count Summaries Bold Their Numbers](docs/design-system.md#count-summaries-bold-their-numbers)
  and [Plugins](docs/plugin-sdk-reference.md).

- A diff’s toolbar no longer draws a rule under the Split | Unified chooser, on a
  commit’s page, on a pull request’s Changes, and in a patch: the first file’s own
  border is the one line between the chooser and the files.

- A change set’s totals are now a Diff summary, collapsed, in place of the line a diff
  opened with, “41 changed files +6526 −555”: a header such as “**35** files changed ·
  **2 A**, **3 D**, **30 M** · +1,234 −3,423” that opens to the changed files as a tree
  by folder; one file reads “1 file changed”.
  A commit’s page and a pull request’s page each have one, at the top of the page, and a
  patch file of more than one file has it at the top of its diff.
  The header lists only the statuses some file has, in one order (added, deleted,
  modified, renamed, then the rest), each a status count, its number and the letter its
  files carry in the tree, both bold in the same green, red, ochre, or blue, with the
  dots and commas gray.
  Each status’s color keeps a text’s 4.5:1 contrast on the page, the sidebar, a hovered
  header, and a tooltip, in both themes.
  The header writes its numbers in the shell’s format and still says “(estimated)”, in
  gray, when the totals are not exact.
  A screen reader hears the statuses in words, “35 files changed: 2 added, 3 deleted, 30
  modified”. On a commit’s page it sits under the commit’s identity, in place of the `M`,
  `A`, and `D` file counts and the line totals, and it is there for a commit of one file
  too. Until the commit’s diff draws it, and where the diff cannot be drawn, its place
  says the commit’s totals in one line.
  For a commit past the diff’s bound of 2,000 files, its header says the whole commit’s
  totals and how many files its list holds, as “5,000 files changed · +15,000 −3,000
  (2,000 listed)”. On a pull request’s page it is the header’s last row on every tab,
  not in Changes, and a press on a file in it opens Changes at that file from any tab.
  The row is there from the first paint, so the summary arriving moves nothing and the
  tab bar stays where it was; the header is one 24 px row and a 6 px gap taller.
  Where the row cuts the summary short, its tooltip gives the whole of it, and a
  comparison that cannot be read leaves the row empty rather than showing an older
  comparison’s counts.
  The tree is the one the Pulls tab shows under a pull request, row for row: folders
  toggle, a chain of single folders is one row, and each file has its change letter and
  line counts. Every folder now shows the line counts of the files under it, rolled up,
  in the Diff summary and in the Pulls tab alike, and a folder’s tooltip gives only what
  those counts leave out.
  Opened, its tree of files is as tall as its rows, and the page scrolls past it to the
  diff, drawing only the rows in view.
  Its first level starts one indentation step in from the summary’s header, and each
  folder’s rows one step further, as nested rows do in the Files tree and the Pulls tab.
  Pressing a file, or Enter or Space on it, takes the diff to that file, and on a pull
  request’s page the address follows, as it does from the Pulls tab; the arrow keys move
  along the rows without moving the diff.
  A name shows a control or invisible character, such as a right-to-left override, as
  U+FFFD, as the Pulls tab does, and so does each file’s bar in the diff below, whose
  counts now read in the shell’s number format.
  A path a patch lists more than once, as a file that became a symlink, is one row.
  If the tree cannot load, the header is a totals line, “41 files changed · +6,526
  −555”. Plugins can draw a tree of changed files with the shell’s own model,
  `metabrowser.loadChangedFilesTree()`, which the Diff summary and the Pulls tab share.
  See [Diff Summary](docs/design-system.md#diff-summary).

- A Pulls row now reads its state icon and number’s line first, a stack member’s place,
  the number, and the author, as “1/4 · #113 · jlevy”, with the age at the row’s end,
  then the title alone on a line of its own, running to the pane’s edge and cut there
  with an ellipsis, and then its change line, with the chevron (above).
  The title is 208 px wide for a stack member at the default pane.
  The number’s line stays one line, so a row’s link is always two lines: a long name
  ends in an ellipsis and then leaves the line, and a place in two stacks is cut short
  after that, the number always whole.

- The Files tree under Modified within, File type, or Minimum file size answers faster
  on a large folder: by a quarter to a half on a folder of 100,000 files.

- A pull request’s labels are colored as github.com colors them, in both themes: the
  label’s own color as the chip’s ground in the light theme, and a tint of it in the
  dark one, with GitHub’s text and border colors, at the chip’s same size.
  A label’s description, where it has one, is its chip’s tooltip.
  A label GitHub gave no usable color keeps the plain chip.
  Each repository’s whole label set, its names, colors, and descriptions, is cached
  beside its pull requests and across restarts, so labels are colored as the page first
  paints, also on a pull request cached before this release, whose record names its
  labels alone. The set is read when a page shows such a label and the set lacks it, at
  most once in five minutes, and never by a read or with the list of pull requests.
  Such a pull request is also refreshed in full once when it is next opened, even when
  it is closed or merged and has not changed on GitHub.
  `metab --api` answers each label as its name, color, and description rather than its
  name alone in `/api/plugin/github/pull` and `/api/plugin/github/pull-cores-prepare`;
  `/api/plugin/github/labels` reads the cached label set,
  `/api/plugin/github/labels-refresh` asks GitHub for it, and the pull envelope adds
  `repository_labels` and `labels_pending`. See
  [Label Colors](docs/design-system.md#label-colors).

- Going to a file, a pull request, or a commit now shows it in the navigation pane by
  every route: Quick Search, a link, the address, Back and Forward, and the keys that
  open one. Its tab comes to the front, the folders or the stack that hold it open, and
  its row is selected and scrolled into view, while focus stays where you are reading.
  Back and Forward now scroll to the row too, as a tab’s own button still does not.
  Another tab of the pull request shown, or one of its changed files, clicked or walked
  with J and K, leaves the Pulls list on your row.
  Quick Search for the item already shown reveals it again, and a commit’s address
  scrolls the Commits list to its row.
  A file past a long folder’s first 200 rows is drawn with only the 200-row page that
  holds it, as fast in a folder of 10,000 files as in one of 400. The rows before that
  page wait behind a “Show N more” row above it, which draws them in order without
  moving the file’s row.
  A file a filter hides no longer leaves the previous file selected: the tree says
  “src/app.txt is outside this filter.”, and no longer says that of a file that is only
  in a closed folder. A pull request the Pulls list does not hold is named under its
  count, “#8 is not listed under Open.”
  See [Navigation Reveals the Item](docs/design-system.md#navigation-reveals-the-item).

- The Pulls column’s rows show no tooltips: a pull request’s row and its parts no longer
  show one on hover, and a stack’s row has none; the changed files under a row keep the
  tree’s tooltips. Elsewhere a tooltip appears only when it adds something not already
  visible, and one that repeats an element’s own text shows only while that text is cut
  short, as does a top-level changed file’s, which is its name.
  “Load more” no longer repeats its own words in a tooltip, and neither do a “Show
  ignored” check or the treemap’s parent button.
  A crumb’s tooltip is its own name, shown only when the crumb is cut short, rather than
  the path the trail already shows, and a Files tree row’s tooltip leaves out the size
  or count its row shows exactly, keeping the exact date and the exact bytes of a size
  its row rounds.

- In a narrow navigation pane, or in the system font set, the toolbars wrap onto more
  lines instead of cutting off what does not fit.
  The Files filter row moves Show ignored down, then Clear and the chevron, which stay
  together at the line’s end; the Pulls toolbar moves Reload down to the line’s end; the
  Commits tally breaks between “12,345 commits” and “begun 1y ago”; and the Files,
  Pulls, and Commits tabs wrap too.
  A toolbar that fits stays one line, and a wrapped one keeps one spacing between its
  lines and its controls.
  The Pulls tab’s Show choice, when even its own line is too narrow for it, shows its
  three choices as separate pills that wrap, and joins them again when there is room.
  Reload in the Pulls toolbar is now a chip’s height, 2 px shorter.
  See [Navigation Toolbars Wrap](docs/design-system.md#navigation-toolbars-wrap).
  For plugin authors, a row of controls in the navigation’s toolbar slot takes the
  `nav-toolbar-row` class, and `filterControls.bind` keeps a joined group in a
  navigation toolbar fitted to its line; `filterControls.fitJoinedGroups(root)` fits one
  at once, and `filterControls.joinedGroupFits` is the pure rule.

- Walking a pull request’s stack moves from `⇧J` and `⇧K` to Control-N, to the next
  member toward the stack’s top, and Control-P, to the previous one toward its base, on
  macOS and iOS, so `J` and `K` on a focused Pulls row always move the row, and `P`
  alone opens the Pulls tab.
  Help and the Shift strip write them `⌃N` and `⌃P`, and holding one walks once.
  A text field keeps both, since macOS moves its caret with them.
  On Windows and Linux, Ctrl+N and Ctrl+P stay the browser’s, a new window and Print, so
  Help lists neither and the stack menu walks the stack there.
  These are the only shortcuts held with a modifier.
  See [Control Chords](docs/design-system.md#control-chords).

- A second-level heading (h2) in sans Markdown is now upright: in a pull request’s
  description, comments, and reviews, and in any document when you chose the Sans
  reading font. It was italic under either reading font, an accent of the serif that read
  as slanted sans. Serif documents keep the italic, and the heading’s size, weight, and
  spacing are unchanged.
  See [Serif Is for Documents](docs/design-system.md#serif-is-for-documents).

- A pull request’s page header is one size on every tab, and for every pull request with
  labels or every one without, so nothing in it moves when a part arrives late, and the
  tab bar under it moves only between a pull request with labels and one without, and
  when a refresh brings a pull request its first label or takes away its last.
  The title holds two lines and is cut short there, with the whole of it in a tooltip;
  its icon and text start at the header’s left edge, and the pull request’s number ends
  at the right edge, level with the title’s last line.
  The author’s row under it reads “jlevy wants to merge 2 commits”, and the head and
  base branches have the next line to themselves instead of ending that sentence.
  The stack button moves from beside the state badge to the right end of the author’s
  row, under the pull request’s number, and its menu opens from there; arriving after
  the page, it lands in the row’s empty end.
  The state badge (Draft, Open, Merged, Closed) moves from the start of the author’s row
  to lead “Opened 9h ago · updated …”. The labels row is held while a pull request’s
  record is on its way, so a record with labels arrives moving nothing, and one with
  none, which has no labels row, moves the tabs up 26 px as it arrives.
  Each of these rows is one line: in a narrow pane the author’s sentence is cut short,
  its action and then its author, and long branch names are cut short on their line.
  Refresh has its slot on every tab, and only a failure in the status row wraps, to show
  its remedy.

- On a pull request’s Conversation, a commit now reads like the comments around it.
  A commit row was set at 12 px, smaller than a comment’s 14 px header, with its text
  pressed against the event above it.
  It is now set in a comment header’s size and line, with “committed” and the age in the
  header’s type. Every two events are now 20 px apart, comments, reviews, and commits
  alike, and so are review comments: comments were 12 px apart and read as crowded.
  Every heading reads alike, “jlevy commented 4d ago”, “jlevy reviewed 4d ago”: a review
  no longer boxes “Reviewed” like a status, and a box after the age is kept for a state
  the verb does not say, Approved, Changes requested, or Dismissed (“Requested changes”
  is now “Changes requested”, as on GitHub).
  A line now joins the description, comments, reviews, and commits down the avatars’
  column, with a dot at each commit, as on GitHub’s own pull request page.
  The commit hash is one step below the row’s text, as a revision is elsewhere.
  See [Conversation Timeline](docs/design-system.md#conversation-timeline).

- A Pulls row no longer names its branches, so its title has more room; the pull
  request’s page still names them, head → base.

- A pull request’s number is bold wherever it names the pull request: a Pulls row, the
  pull request page’s title, the stack menu, Quick Search, and the ref selector.

- A pull request’s title is bold in normal text ink in the Pulls list and the stack
  menu, as it is in its page’s heading, whatever the row’s state.
  A commit’s or pull request’s title that starts with a conventional-commit prefix, such
  as `feat(ledger):` or `fix:`, sets the prefix at regular weight and the rest of the
  title bold, wherever the title appears: a Pulls row, the pull request page’s title,
  its stack menu, its Conversation’s commits, Quick Search, a Commits tab row, a
  commit’s page, and its tooltip.
  A Commits tab row’s subject, regular until now, is bold, as a title is everywhere
  else, so a long one is cut short a little sooner.
  A prefix counts only when it is 16 characters or fewer, colon included, and its type
  is lowercase; any other title looks as before.
  For plugin authors, `metabrowser.titleNodes(title)` draws a title the same way.
  See [Titles](docs/design-system.md#titles).

- The Files tree’s and the Pulls tab’s chevrons and icons sit in slightly tighter slots,
  one width for a chevron and a file type icon alike, so names start 2px sooner and a
  pull request’s title is 4px wider.

- The Pulls tab groups a native GitHub stack’s pull requests under a “Stack #N” row,
  open by default, with the stack’s pull requests under it top of the stack first, as
  the pull request page’s stack menu lists them, and the pull requests in no stack after
  the stacks. It always groups once the repository’s stacks are known; until then, or
  when they cannot be read, the list stays as it was.
  A stack’s row shows its label alone, since its pull requests are the rows under it,
  and its name for screen readers says how many it has and where any sit under another
  stack. It opens and closes like a folder: J and K stop on it, Enter, Space, and the
  arrow keys open, close, enter, and leave it.
  A member’s place in its stack comes first on its number’s line, in the number’s ink,
  as “1/6 · #455 · jlevy”, where it sat beside the number with a stack icon: the stack’s
  row above it has the icon, and a place that arrives after its row moves nothing.
  A pull request in two stacks appears once, under the first, and its place names the
  other stack by the stack icon and its number before its position, as “3/4 · ⧉300 2/2”,
  where it showed two bare positions, such as “4/4 · 2/2”; on its page each of its stack
  buttons names its stack the same way, “⧉286 4/4” and “⧉300 2/2”, where they differed
  only in their names for screen readers; each button’s tooltip also names its stack and
  place, as in “Stack #286, position 4 of 4”. A stack’s row and the pull request page’s
  stack menu share one label, gray, all caps, and tracked, and the menu’s positions are
  in the row’s ink rather than link blue.
  Every way the stack menu opens, a press, Enter, Space, `↓`, or `↑`, puts focus on the
  current pull request, which the menu marks as the Pulls list marks its current row,
  and Escape gives focus back to the button ([Stacks](docs/design-system.md#stacks)).

- The Files tab has a Group by menu, first on its filter row: No grouping, By age, or By
  file type, each read the same in the menu and on its closed trigger.
  Grouped, the tree splits into sections, each headed like a menu group with the group’s
  file count beside its name and holding a full tree of the group’s files after the
  filters. Age groups are disjoint bands: Live, then Past hour, Past day, Past week, and
  Past month, each holding only what the bands before it do not, then Older.
  File type groups are Documentation, Code, Data, Archives, Media, and Other, which
  takes every file the type registry does not recognize; a group the filters leave empty
  is not shown, and a Git revision offers no By age.
  Show ignored moves out of the drawer to follow it on the row, and Modified within and
  File type move into the drawer behind the chevron beside Minimum file size; the
  chevron’s badge counts the ones of those three that are set.
  Clear resets every filter, Show ignored included, and keeps the grouping.
  Holding Shift numbers Group by first, then the drawer’s filters, whether or not the
  drawer is open; a filter’s number opens the drawer with its menu.
  Grouping keeps symbolic links: By file type puts them in Other, and By age places them
  by their own modification time.
  When files change, the sections refresh in place, keeping the open folders, the scroll
  position, and the focused row.
  A choice shows that it was taken, however long the server takes: the trigger reads it
  at once, and if the groups take longer than the quiet period the tree dims, an ignored
  file staying as legible as it is at rest, while the progress row under it reads
  “Grouping by file type…” or “Grouping by age…”. Choosing again, or No grouping,
  cancels the wait at once, and going to a file while the groups load shows it in its
  section once they come.
  The server reads every group from one pass over the index: on a 100,000-file folder By
  file type takes about 0.1 s, and on a folder of 270,000 files and 110,000 folders
  about 0.4 s. Pressing a row asks for that grouping ahead of the choice, as resting on
  one with the arrow keys does; a row the keys pass over on the way to another asks for
  nothing. On a folder whose files keep changing that answer is kept, and a refresh waits
  until the sections have painted.
  `/api/tree` takes `group_by=type` or `group_by=age` for the groups, with their counts
  and trees, and `group=<by>:<id>` for one group’s tree.

- A heading that counts what it heads sets the count beside its name after a middle dot,
  its numeral bold and its words regular: “Older · 10,004 files” over a Files Group by
  section, and “Review comments · 3” on a pull request’s page, where the count was in
  parentheses. A count at the far end of a line is a row’s total, as a folder’s size
  stays. Where a Files section’s name and count do not fit, the name is cut short, with
  its whole in a tooltip, and the count stays whole.
  A Pulls stack’s row shows no count, since its pull requests are the rows under it.
  See [Heading Tallies](docs/design-system.md#heading-tallies).

- With the Files tab’s Group by menu open, `A` chooses By age, `T` By file type, and `N`
  No grouping, as a click on the row does.
  The letters work only while the menu is open and has focus; anywhere else `T` is still
  Quick Search, and `/` opens Quick Search from the menu too.
  Holding Shift shows each row’s letter on it, and Help lists them in a new Menus group.
  While a menu’s letter takes `T`, the strip Shift reveals offers Quick Search by `/`
  alone, since `T` no longer reaches it.
  See [Keys in a Menu](docs/design-system.md#keys-in-a-menu).
  For plugin authors, `filterControls.menuGroupHtml` options take a `key` and the menu
  an `anyKey`, the letter of each row, and `filterControls.activateMenuRow(row)` runs a
  row’s click path; the shell reads the letters in the Files filter bar only.

- Every way a Files filter menu opens now puts focus in it, as its number already did: a
  click on its trigger, Enter or Space on it, and `↓` or `↑` on it.
  Focus lands on the checked row, or the first, so the arrow keys, Enter, Escape, and
  the menu’s letters work at once.
  Escape, a second click, or a choice that closes the menu gives focus back to its
  trigger, where it used to fall to the page.
  A pick in File type keeps focus on its row while the bar refreshes, and so does any
  refresh of the bar, where focus also used to fall to the page and the next arrow key
  did nothing. An Escape that closes Quick Search or Help no longer also closes a filter
  menu open behind it.
  See [Keys in a Menu](docs/design-system.md#keys-in-a-menu).
  For plugin authors, `filterControls.focusMenu(root, key)` focuses an open dropdown’s
  checked row, and `filterControls.keepFocus(root)`, called before a rebuild, returns
  the function that puts focus back after it.

- Every list of file type groups puts Documentation before Code: the type filter, Group
  by, and File Overview.
  The type registry keeps its own order, which is the File Rollup Format’s; for plugin
  authors, `fileTypes.displayGroups` is the order to list groups in.

- The Files tab’s File type menu shows up to 16 rows before it scrolls, where it showed
  about 8, and never reaches past the window: in a short window it stops 8 px above the
  bottom edge and scrolls inside, and it fits itself again when the window is resized.
  The other filter menus follow the same rule; one with few rows, such as Modified
  within, keeps its size unless the window is too short to hold it.
  Its group headings, such as “Groups” and “Code”, now start on the menu’s left edge,
  over the check marks, instead of indented to the row labels as if they were rows.
  A pull request’s stack menu heads its members the same way, and screen readers now
  read its name once. The gear menu’s “Max text width” label starts on the same edge as
  the menu’s title. For plugin authors, menu groups have one pattern: a `.menu-group`
  with `role="group"` and `aria-labelledby` naming its `.group-heading`, which draws its
  own divider; the `.menu-section-label` class is gone.
  `filterControls.bind` fits a filter dropdown when its trigger opens it, and
  `filterControls.fitOpenMenus(root)` fits one rendered open another way
  ([Groups in a Menu](docs/design-system.md#groups-in-a-menu),
  [Menu Height](docs/design-system.md#menu-height)).

- Code keeps one monospace face for the life of a window, and code in a Markdown
  document matches it.
  Highlighted source, diffs, JSON and YAML, and log payloads changed face once any
  Markdown file had been opened, and Markdown code never matched them: on a Mac with
  Microsoft Office, Chrome and Arc drew source in Consolas and Markdown code in Menlo,
  and the macOS app drew source in Menlo and Markdown code in SF Mono.
  Both now read one stack, which draws SF Mono in the macOS app and Safari, and Menlo in
  Chrome and Arc unless you installed SF Mono.
  The cause also changed printing: once a document had been shown, a printout took
  KPress’s 0.7 in page margin instead of Metabrowser’s 0.65 in, which now always holds.
  Plugin authors: `--font-sans` and `--font-mono` keep the shell’s values after a KPress
  document renders, and the document’s code draws in the same stack as `--font-mono`.

- The macOS app’s window is no longer sent gzipped answers, and the application’s own
  scripts, stylesheets, and fonts are compressed once rather than on every request.
  Compressing cost the server time on every answer, on the thread every request waits
  for, to save bytes that never left the machine.
  Only the server the app starts stops compressing: `metab` on a loopback address with
  `--exit-on-eof`, outside an SSH session, a Codespace, or a Dev Container.
  It then answers a loopback client uncompressed, unless the request carries a proxy’s
  or a CDN’s forwarding header, and its banner says
  `Compression: off for loopback clients of this machine`. Any other program that starts
  `metab` that way, for the flag’s stop, gets the same.
  Every other server compresses as before, `metab ./notes` opening a browser and the
  server `--remote` starts included, so a remote host of any release still sends gzip
  through the tunnel, and nothing new is passed to it.
  An asset at the address the page names is kept in memory, up to 16 MiB, read and
  compressed once, and sent with a `Content-Length` where a streamed answer had none;
  its bytes and other headers are unchanged.

- `Server-Timing` counts the Git processes a request started, in its `git` entry’s
  description: `git;dur=41.2;desc="2 processes"`.

- A page of a commit or a comparison no longer shows some of its renamed files as
  unreadable when the whole patch is at most 256 KiB. When Git paired a page’s files
  differently on their own than in the whole comparison, as on the first page of a
  commit of more than 50 files, the page named them “could not be read from the produced
  diff”; their changes now show, as the file list describes them, in a commit’s page and
  in a pull request’s Files changed alike.
  Past 256 KiB of patch such files are still named unreadable.

- A folder whose Git configuration sets `color.diff` or `color.ui` to `always` now shows
  a commit’s changes. Git wrote color codes around every line of the patch, and every
  file was named “could not be read from the produced diff”.

- A Markdown file in a pull request’s Changes now reads in your reading font, serif
  unless you chose Sans, as the same file does in its Document view.
  It was always sans, because the rule that keeps the pull request’s description,
  comments, and reviews sans covered the whole page.
  Those messages stay sans under either reading font, as a commit message does.
  The Markdown text of a plugin’s view that renders into `md-body` without KPress also
  reads in the reading font now; it was always sans, and the rest of such a view stays
  sans. Plugin authors: put the new `chrome-prose` class on the element that holds a
  message, plain or Markdown, and never on a page.
  See [Serif Is for Documents](docs/design-system.md#serif-is-for-documents).

- A Markdown document’s title sits at the top of its card again, and an Obsidian link to
  a heading scrolls that heading to the top of the view.
  The anchors an Obsidian link such as `[[Note#Heading]]` or `[[Note#A#B]]` lands on
  were written on a line of their own before each heading, so a heading written with `#`
  usually had an empty paragraph in front of it: the title kept its 32 px top margin
  inside the card, and a link scrolled to that paragraph, as much as 20 px above the
  heading. The anchors now open the heading’s own text, so the title starts at the card’s
  top in both reading fonts and the space between later headings is unchanged.
  An image alone on the line above such a heading is a figure again, and a heading
  directly after a table no longer adds an empty row to it: each used to take in the
  anchors’ line. A setext heading (text over a line of `===` or `---`) also gets back its
  usual id, so a link such as `[Part](#part)` reaches it again: each anchor’s line break
  used to add a leading hyphen, as in `--part`. A list item, quote, definition, or table
  row that starts with `|`, directly above a `---`, is no longer mistaken for a heading,
  so it gets no heading anchor, and embedding a section through `![[Note#Heading]]` no
  longer stops at it.

- In a pull request’s rendered Markdown diff, a fold such as “6 unchanged blocks” is now
  a quiet line in the document instead of a bordered box, and opening it shows the
  blocks it held in place, set exactly like the unchanged blocks around them.
  It drew a box with space above and below it, and when open a rule under its label that
  pushed the rest of the document 1px further than the blocks it showed.
  The fold’s chevron now lines up with the text’s left edge, and its label brightens to
  the text colour under the pointer.
  A document’s own `<details>` sections look as before.

- The line under the Files, Commits, and Pulls toolbars — the totals, the commit tally,
  and the pull request count with how fresh it is — now looks the same on every tab.
  It was three styles: on Pulls it was smaller, gray, and hard against the filters with
  no space above it, so a notice such as “Run gh auth login --hostname github.com to
  connect” sat right under the toolbar’s rule.
  All three are now one component, `.nav-metadata`, with the same type, inset, space
  above and below, and spacing between items.
  While its text fits the pane, each keeps one height from the first paint through
  loading, counting, and refresh failures; a Pulls remedy longer than the pane, or the
  Files totals in a narrow pane, still wrap to a second line.
  The Commits tally’s loading placeholder now sits where the count will, as the Files
  one does. The Files totals read “N files (size)” while the index is still being
  counted, as they do once it finishes, instead of switching from blue figures to plain
  text.

- A size of a gigabyte or more now reads in gigabytes.
  The Files tree, the totals line under the Files toolbar, and the binary preview wrote
  10.1 billion bytes as “9632.1 MB”, and now write “9.4 GB”, as plugins already did.
  The shell had its own copy of the size formatter, which stopped at megabytes; it now
  uses the shared one, and smaller sizes read exactly as before.

- Command-R always reloads.
  In the macOS app, View > Reload Page was disabled while the window showed its status
  view, and did nothing in a tab still loading or reloading its page.
  It now reloads in every state.
  With no page it loads the page again; on “Starting…” it waits for the start under way,
  or starts a stopped server; after the server failed it restarts it, as Retry does.
  A dialog or panel the page opened is cancelled first; the app’s own sheets, such as
  the offer to restart after an upgrade or a download’s save panel, stay.
  In a browser and in the app, keys held with Command, Control, or Option are left to
  the browser everywhere but Control-N and Control-P, which walk a pull request’s stack:
  the tree map, the Files tab’s filters, the branch switcher, and a pull request’s stack
  menu no longer take Command-Up, Command-Left, or the like as a plain arrow, and a
  dialog’s focus trap no longer takes Command-Tab or Control-Tab.
  The Keyboard Shortcuts section of `docs/design-system.md` now documents Command-R.

- A heading that opens a pull request’s description, comment, or review no longer sits
  pressed under the card’s header.
  It had 8 px above it and 16 px below, so it read as part of the header rather than of
  its section; a text now has 16 px above and below it, as GitHub pads a comment.
  Headings inside a text keep the spacing they have in a Markdown file: 32 px above an
  h1 or h2 after a paragraph, list, code block, or quotation, and 16 px below.

- Reading Metabrowser’s private cache costs less on a busy server.
  Every read checks that no other user can read or replace what it reads, and it used to
  open each directory on the way again to check it.
  Each of those system calls waits for any busy thread in the server, so the Pulls tab’s
  background answers could take seconds.
  A directory that passed the check now stays open, and a later read checks it again,
  its mount included, without reopening it.
  The pull-request catalog and its three journal files are checked under one look at
  their directory instead of four.
  Every check is still made on every read, so a cache directory that becomes shared,
  linked, replaced, or foreign-owned is refused exactly as before.
  On a stand-in repository, one background preparation answer now makes 1,510 of these
  system calls instead of 2,204.

- Expanding a pull request’s files in the Pulls tab usually draws them at once, from the
  cache, instead of waiting a second or more on GitHub.
  The panel now asks Metabrowser to list, behind you, the changed files of the rows in
  view once they stay put, and of a row as soon as the pointer or focus rests on it.
  It asks nothing while you walk the list with a held key, while GitHub reads the rows’
  own details, or while less than a quarter of the account’s GitHub rate limit remains.
  `/api/plugin/github/pulls-prefetch` now reads a record and a file list in turn, so a
  newly started server’s missing records no longer hold back every list, and a cap stops
  only its own kind; it lists at most 100 pull requests’ files an hour, up from 20.

- The Commits tab loads in a large repository that keeps changing.
  Each change asked every open page to recount the whole tree for the tally above the
  Files tree, one request per change, and in the macOS app those requests took every
  connection, so Commits waited behind them: 7.6 s with one page open, more than 90 s
  with four. A page now asks one count at a time, waits longer between counts the longer
  the last one took, and asks none while it is hidden or while another tab is in front
  of Files. The count itself is about four times faster.
  A failed check for a repository is retried instead of leaving the page without a
  Commits tab, and no longer removes a Commits tab already shown.

- The pull requests you scroll to in the Pulls tab are prepared at once, even while the
  list is preparing others in the background.
  The server prepared one batch at a time per repository, so a batch you were looking at
  was refused as busy until the background batch’s GitHub read ended, and the list asked
  again 1 s, then 2 s, later.
  Now the batch you are looking at stops the background batch, unless that one is
  reading some of the same pull requests, and starts its own read.
  Measured with a simulated one-second GitHub read, your rows used to wait about a
  second to be admitted and two to be prepared; now they are admitted in about 10 ms and
  prepared in about one second.
  The stopped batch’s pull requests are asked for again later, no sooner than a minute
  after its read began, as for any batch whose read did not finish.

- A pull request page’s header no longer loses your keyboard focus when you switch tabs
  or a refresh repaints it.
  Every repaint built the whole header again, so a focused branch chip’s copy button, or
  any other header control, was replaced and focus went to the page.
  The header now keeps each part, from the title and badge to the branch chips, labels,
  and Refresh, and builds again only a part whose content changed.
  See [A Repaint Keeps Its Images](docs/design-system.md#a-repaint-keeps-its-images).

- A Markdown document’s images no longer blink when you come back to its file in the
  macOS app, images from other sites such as badges included.
  Opening another file and returning built the document again with lazy images, which
  WebKit fetched again before drawing them, so the images at the top were blank for a
  moment. An image already loaded in the page now loads at once from that copy; one you
  have not reached yet still waits until you scroll to it.
  See [A Repaint Keeps Its Images](docs/design-system.md#a-repaint-keeps-its-images).

- A replaced image in a Markdown document shows its new content when you come back to
  the document or reload it, in Chrome as in the macOS app; Chrome used to keep showing
  the old one. Each image of a served file is now addressed with a version of the file,
  which `/api/kpress/render` answers as `raw_versions`, so a replaced file has a new
  address, and a hidden file, a file behind a link, or one replaced with the same size
  and time is no exception.
  Editing the document no longer makes the macOS app fetch its images again.
  A PNG, JPEG, GIF, WebP, or AVIF image at its file’s current version is kept by the
  browser without asking, so a reload in Chrome asks for nothing; its sandbox no longer
  allows scripts, which an image never runs, so it is the same under `--untrusted`.
  Every other `/raw` answer, an SVG’s or an HTML document’s included, is revalidated as
  before, so no copy a browser keeps under the trusted profile answers, allowing
  scripts, after the folder is served `--untrusted` (see `SECURITY.md`). A link to an
  image that links to itself no longer fails the document’s render, or `/raw`, on Python
  3.12.

- Plugins can call `onInventoryChange(listener)` to hear each filesystem change the
  shell observes: the changed inventory paths with their ancestors, or `null` when
  anything may have changed, as on every reconnect.
  A reconnect whose snapshot equals the last one now tells listeners too, as one whose
  snapshot changed does, so folder rollups also refresh after it.
  See [the plugin guide](docs/plugin-sdk-reference.md).

- Shutting down no longer logs a file watcher traceback.
  A change the watcher picked up just as the server stopped used to be refused by the
  already-closed inventory, and the log showed an `InventoryClosedError` twice: as
  “exception in shielded future” and as “watcher failed while stopping”.
  That last change is now applied before the inventory closes, and a watcher that does
  fail while stopping is reported once.

- The Pulls tab’s lists have no limit.
  Open, Closed, and All keep loading as you scroll, a page at a time, through the oldest
  pull request, as Commits does.
  “Showing last N”, “Catalog paused · N cached”, and **Fetch more** are gone.
  While pages are still being read or fetched from GitHub, the file scan’s spinner shows
  below the last row with “~N pull requests fetched”.
  The background fetch of older pull requests now waits while GitHub’s GraphQL budget is
  below the quarter Metabrowser leaves to you, as other background work already did; the
  pages you scroll to are still fetched.
  See [Reviewing Pull Requests](docs/reference-plugin-github.md).

- The Pulls tab’s background preparation of pull requests keeps up on a busy server.
  Checking which pull requests in a batch of eight were already prepared opened the
  pull-request catalog once per pull request, 19 times for one answer.
  It now opens it 3 times.
  In a window serving a large repository, with other work running, these answers took
  seconds. That is longer than the 2 seconds the list waits for one, so the list gave up
  on each and asked again later.
  On a stand-in of 5,000 pull requests read by eight list windows at once, an answer now
  takes 460 ms instead of 1.25 s.

- No slow or failing batch stops the Pulls tab’s preparation of pull requests.
  The list now waits 10 s for a batch you are looking at and 30 s for one in the
  background, instead of 2 s for both, so a busy server’s slow answers are used.
  A batch that still goes unanswered twice is passed over and tried again after the rest
  of the list, no sooner than 30 s later; it used to be asked for again and again, every
  30 s, with nothing after it prepared.
  The rows you scroll to no longer wait for a background batch already on its way: it is
  abandoned, as one is when the tab is closed, hidden, or paused, and the server stops
  working on an abandoned batch at its next step, before it reads anything from GitHub.

- Chrome keeps its place.
  The top of the navigation is one toolbar row on every tab, wherever it fits on one
  line: the Files filters, the Commits tally of commits, or the Pulls filters, at one
  height, so what is under it starts at the same place on every tab.
  The Commits tab is drawn at first paint in a repository, in front at a commit’s
  address, every file has a view tab bar, and the tree and the preview keep a scrollbar
  gutter. A cold pull request page shows its header, at the one size it keeps, and its
  tab bar over a loading body until the record arrives.
  The Pulls tab’s status lines are always there, and its ages have a column of one
  width. A folder’s Overview paints once its first file-type rollup has answered,
  briefly.

- Less moves on its own.
  A document appears in its reading fonts instead of swapping them in after it is shown,
  the first after a cold start and the first to use a bold or italic face alike.
  A page that lands on a file deep in the tree paints with its folders already open and
  its row in view, when the path’s folders are small enough to send with the page (200
  entries each, 300 in all, 8 folders deep); a landing past that opens them after the
  first paint, as before.
  Navigation that opens folders to reveal a file opens them in place and shows the
  file’s row at once, while a folder you toggle still slides open.
  A held arrow key in the file tree moves the selection and the address on every repeat
  and opens only the file it stops on.
  In Quick Search, pull requests follow the file results as their own group, so their
  later arrival never moves a file row or the selection.

- A folder’s Overview keeps its section labels at one left edge at every window width.
  **File Overview**, **README**, and File Overview’s controls and **Details** toggle
  start under the Overview tab’s label.
  On a desktop-width window they used to sit 4 rem or 2.5 rem in from the section rule,
  depending on the width, and 0.75 rem on a narrow one.
  The README’s text keeps its own margins inside its card.
  See
  [Folder Overview Is a Panel Stack](docs/design-system.md#folder-overview-is-a-panel-stack).

- TypeScript is a saturated yellow, departing from GitHub’s colors on purpose.
  GitHub makes TypeScript and Python both blue, and wherever file types are colored —
  the tree’s file icons, the File Overview’s bars and legend, and the Treemap — the two
  were a shade apart, an Oklab delta-E of 0.032 on the light theme and 0.024 on the
  dark. TypeScript now paints `#CDA600` and `#FECF00`, lighter than JavaScript’s yellow
  and ten degrees warmer, at the most chroma sRGB holds there.
  Python keeps GitHub’s blue, and no other family’s color changes.
  The type registry gains `chroma_ratio`, the chroma counterpart of `lightness_rank`,
  which likewise requires a `deviation`, and the registry projection carries it.
  See [Declared deviations](docs/design-system.md#declared-deviations).

- The type registry’s schema version is now `5` and its projection is
  `file-type-registry-v5`, because `chroma_ratio` changes its structure.
  A version-4 registry is refused with `unsupported-schema-version` rather than read: a
  version-4 reader would ignore `chroma_ratio` and paint a different palette under the
  same number. `fileTypes.schemaVersion` and `registryIdentity.schemaVersion` in the
  plugin SDK are `5`, and every file rollup records registry schema version `5`.

- Branch and tag chips are slightly smaller than the text around them, wherever they
  appear. A chip is 0.9 of its text: 11.7px in a Git history row, where it was 10px;
  12.6px in a commit’s summary and a pull request’s header, where it was 12px; and
  10.8px in the branch selector, where it was 12px, as large as the text beside it.
  The chip’s height follows its text, so a pull request’s header chips are no longer
  20px tall. Which kind and form each place gives a chip is one documented system, in
  [Branch Chips](docs/design-system.md#branch-chips): the branch selector no longer
  draws the mirror’s default branch solid, the form the history uses for trunk (`main`
  or `master`), and says “default” beside it as before.
  The ring that marks the branch `HEAD` is on now shows in a history row, which clipped
  it, and on `main`, where it took the chip’s pale text color and all but vanished.

- The author’s avatar in a pull request’s header no longer flickers in the macOS app.
  Switching tabs, or a refresh while the page was open, blanked it for a moment, because
  each repaint built it again as a lazy image, which WebKit fetched again before drawing
  it. The header’s avatar, and a Pulls row’s, now load at once from the copy already
  loaded; a conversation’s avatars still load as you scroll to them.
  See [A Repaint Keeps Its Images](docs/design-system.md#a-repaint-keeps-its-images).

- Switching to the Commits tab selects the newest commit and shows its detail, every
  time, by a click, its shortcut, or Back onto the tab, even after you read an older
  commit there. It used to show “Select a commit to preview” on the first visit and
  return to the last commit you read after that.
  The shortcut, `H`, puts focus on the newest commit’s row, so `↓` reads the next one.
  A link or address that names a commit still opens that commit.
  The page you were reading stays on screen until the commit is ready, and a repository
  with no commits says “No commits yet.”

- A selected commit’s summary, and the tooltip over a history row, show the commit’s
  branches and tags, with the same kinds, trunk, and HEAD marks as its row.
  They showed none, because the commit’s detail named its refs in a short form the
  parser dropped. `/api/git/commit/<revision>` now carries the commit’s `refs`, and
  `/api/git/refs` marks trunk with `is_trunk` as the history does.

- A pull request’s **Conversation** shows its description, and the comments and reviews
  on its first screen, as Markdown from the first paint: the page waits up to 200 ms for
  them, out of sight, keeping the page it replaces on screen meanwhile, and shows plain
  text only past that wait.
  The first screen is the new page’s own top, wherever the page it replaces was
  scrolled. A page shown first as a description preview waits for its description alone.
  On a cold link or reload the pull request’s header shows as soon as its record is
  read, and its loading blocks, if they have appeared, stay where they are until the
  conversation shows, so the body is never empty in between.
  The tab keys, and Control-N and Control-P for the stack, work from the paint that
  shows the record’s header.
  A rendered text is kept for the rest of the session, so a revisit, Back, Forward, or a
  refresh that leaves a text unchanged shows it at once without asking again.
  When the full record replaces a description preview, the description stays where it is
  and only the sections below it change; ages in kept cards and commit rows still read
  as of each paint. Commits that arrive after the conversation has painted are added
  after everything shown, so nothing you are reading moves; a conversation painted with
  its commits already known, as when you return to it from another tab, places them
  among the comments and reviews in GitHub’s order.
  The state badge shows the fresher of the cached record and the repository’s list of
  pull requests, so a stale record of a merged pull request no longer shows Open first.

- A pull request’s **Changes** with rendered Markdown appears once the first screen’s
  Markdown files are drawn, waiting up to 200 ms, so the files below them no longer
  shift as rendered diffs arrive.

- In the Pulls tab, a pull request’s changed files open in one step at their full height
  when Metabrowser holds the list.
  Expanding a pull request whose list GitHub takes a while to return shows “Listing
  changed files…” until the files arrive, and then shows them; it no longer offers
  **Show N files** in their place.
  Once files are shown, a change to them that arrives while you are not interacting with
  the list waits for you: its later pages, and a refresh that changes it, are offered as
  **Show N more files** or **Show the updated list of N files**, on the tree’s line or
  floating over its top, so the rows you are reading never move.
  A refresh that leaves the same files is drawn at once, since it moves nothing, and the
  tree’s notices and **Retry** stay while something is offered.
  A refresh that finds no changed files is offered as **Show the updated list (no
  files)**; the files shown no longer stay, with nothing to press, under “No changed
  files.” A list Metabrowser no longer holds is offered as **Show the updated list (not
  listed)**, while the files shown stay as they were last listed and are not covered by
  “Listing changed files…”.

- For plugin authors: the diff view’s render context accepts `markdownHoldMs`, how long
  the first screen’s Markdown files wait for **Rendered**, and the mounted diff’s handle
  adds `firstScreen()`, a promise that settles once none of those files is still
  waiting. A page can keep the comparison out of sight until then.
  Each hold of the pull request page records a span with how long it held and why it
  ended (`githubPull:firstPaintHold`, `githubPull:changesHold`,
  `githubPulls:openingHold`, and `githubPulls:lateRowsHold`).

- Clicking a toggle no longer selects text, even on a double or triple click.
  A folder in the Files tree, a rendered Markdown diff’s “5 unchanged blocks”, a
  section’s chevron, a diff file’s bar, a log event, and every other control that shows
  or hides content leave their own label and the text beside them unselected, in Chrome
  and in the macOS app, and what they reveal stays selectable.
  In the macOS app, a diff’s or a Source view’s line numbers, tabs, chips, and tree rows
  are now kept out of a selection too, as they were in Chrome: WebKit had ignored every
  rule that did so. A plugin marks such a control with the host’s `disclosure-toggle`
  class; see
  [Disclosure Toggles Never Select Text](docs/design-system.md#disclosure-toggles-never-select-text).

- A merge between two branches reads source → target, left to right, everywhere it
  appears: a pull request’s header gives its branches as `wip → topic`, head first,
  instead of “wants to merge 1 commit into topic from wip”.
  The arrow is the size of the text around it, is named “merges into” for screen
  readers, stays left to right in a right-to-left page, and stays whole in a narrow
  pane, where the branch names shorten with an ellipsis.
  Plugins draw the same notation with the new SDK helper
  `mergeRefs(source, target, options)`; see
  [Merge Direction](docs/design-system.md#merge-direction).

- Branch chips are blue.
  A pull request’s base and head, a mirror’s branches, and the branch selector no longer
  share the purple of a merged pull request.
  A checkout’s own local branches, in its history, are a blue-green instead of blue, and
  the history line of the branch you are on stays blue.

- The word in a badge is centered in its box instead of sitting about a pixel high: a
  pull request’s Draft, Open, Merged, or Closed, its review and check states, and a file
  header’s badges such as Gzip.
  The badges keep their size.

- A source file’s **Load more** is faster in Safari and other WebKit browsers.
  The text it loads goes into the page in pieces of at most 64 KiB, the size WebKit’s
  own HTML parser makes, and on a 16 MiB file each click takes WebKit a quarter to two
  fifths of the time it did.
  In those browsers the line numbers after **Load more** are also right again: numbers
  left over from the opening window no longer repeat after the new ones, and a line
  anchor’s highlight stays on its line.

- `metab ROOT --exit-on-eof` stops serving when its stdin closes, so a program that
  starts the server and holds its stdin, such as the macOS app, leaves no server running
  when it exits, even by crashing.
  The watch begins before startup reads the disk or acquires a Git source, so a server
  still starting stops too.
  See
  [Stopping When the Parent Exits](docs/reference-cli.md#stopping-when-the-parent-exits).

- Stopping a server, by Ctrl-C, a hangup, or `--exit-on-eof`, no longer waits on a
  stderr that is full because nothing reads it: the stop notice is dropped and the
  process stops.

- Stopping a server by Ctrl-C, a hangup, or `--exit-on-eof` now also kills a fetch’s or
  clone’s Git, or a `gh`, whose start was under way at that moment, which used to keep
  running and could keep holding the store’s fetch lock; no new one starts once the stop
  has begun. The stop finds them from the system’s list of the server’s children, so it
  ends promptly even when the server’s event loop is stuck.

- The Pulls tab no longer stays stuck on “The metadata catalog could not be written”
  after a different Metabrowser build used the same cache.
  A list of pull requests this build cannot use, because it is damaged or from another
  schema, is rebuilt at the next refresh, and the server log says why.
  A list a newer Metabrowser wrote is left as it is for that build, and the refresh ends
  with the new outcome `newer_cache`, without asking GitHub for anything, and says to
  upgrade. A list whose versions cannot be read, such as a write-ahead-log database, is
  left as it is too, and the refresh ends with the new outcome `unknown_cache`. A cache
  that refuses a write still ends `cache_unwritable`, but the message of the list, a
  pull request’s record, its changed files, the previews, and stack metadata now says
  why and names the repository and the command that clears its GitHub cache.
  That command is the new `POST /api/plugin/github/cache-clear`:
  `echo '{}' | metab https://github.com/owner/repo --api /api/plugin/github/cache-clear --data -`,
  or `metab .` in a checkout.
  `--data -` reads a request body from standard input, and `--data` reads at most the
  largest body a route accepts, 96 MiB and 64 KiB by default, refusing a longer one.
  An unexpected error in a refresh of the list is reported as one, which the server log
  names, instead of as `cache_unwritable`.

- A folder’s File Overview is shorter.
  Under the Files, Ignored, and Total bars it shows a legend of the five largest file
  types, each a dot in its color with its name and share, plus **Other** for the rest,
  as GitHub’s Languages box does.
  The full table of groups, types, and **N more** rows is behind **Details**, which
  starts closed and stays as left while the folder is open.
  The “Share of Total” line is no longer shown; screen readers still hear it as the name
  of the legend and the table.
  `GET /api/rollup` adds `file_type_legend`, which names the legend’s families for each
  measure and population, so `metab --api` shows the same choice the page makes.

- Keyboard shortcuts follow one scheme, documented once in
  [Keyboard Shortcuts](docs/design-system.md#keyboard-shortcuts): letters for known
  meanings, which mean the same wherever they work; the numbers `1` to `9` for the links
  and actions a screen shows, in reading order; and no key for an ancillary action such
  as copying. The main tabs are in the order Files, Pulls, Commits, and answer to `F`,
  `P`, and `H` (commit History) instead of `1`, `3`, and `2`. `V` shows a file’s
  rendered view and `S` its source, whatever the tabs are called: Document, Preview,
  Tree, and Log moved from `D`, `P`, `R`, and `L` to `V`, and Raw JSON from `R` to `S`.
  A pull request’s Checks moved from `H` to `E`. The Files tab’s filters moved from `X`
  and `A` to their numbers, after Group by’s `1`: `2` for Modified within and `3` for
  File type. A pull request’s View on GitHub, Browse code, Refresh, and its other header
  actions take the numbers after them.
  Copying a path or a revision has no key any more: `Y` does nothing.
  Help lists the numbers once, as `1`–`9` under “On this screen”, and says they are not
  fixed. Holding Shift shows what each number reaches, and the keycaps now ease in on the
  design system’s reveal motion, `--motion-reveal`.

- The Pulls tab’s filters and its Reload answer to numbers: `1`, `2`, and `3` choose
  Open, Closed, and All and put focus on the chosen filter, and `4` is Reload, which
  does nothing while it waits, as a click does.
  The navigation pane’s numbers come first, so beside the Pulls tab a pull request
  page’s View on GitHub and the actions after it now start at `5`. Holding Shift shows
  each number. See [Keyboard Shortcuts](docs/design-system.md#keyboard-shortcuts).

- `L` switches a diff between Split and Unified, in a diff file, a commit, and a pull
  request’s Changes, exactly as its layout control does: where Split does not fit, `L`
  chooses it with its sideways scroll, and the choice is remembered.
  While Shift is held, the key shows on the layout it would choose.
  Help lists it under Controls.

- A pull request’s page answers to `C` for Conversation, `G` for Changes, and `E` for
  Checks, and shows those keys on its tabs while Shift is held.
  A key moves the address as a click on the tab does, so Back returns to the tab before.

- Plugin SDK: `metabrowser.shortcuts.attach(element, spec)` gives a control of a plugin
  view a letter key, listed in Help and badged while Shift is held, and returns a handle
  with `retarget()` and `detach()`; an `AbortSignal` in the spec detaches it too.
  A view may attach before the shell’s keyboard support loads.
  Malformed input throws an error starting with `shortcuts.attach:`; an attachment made
  before the keyboard support loads is checked when it loads, and a malformed one is
  logged to the console with that prefix instead.
  A letter the shell reserves, `F`, `P`, `H`, `T`, `J`, `K`, `U`, or `W`, is refused
  with one console warning, and a shell key or an earlier plugin’s key wins a letter two
  shown controls hold.
  With `numbered: true` instead of a letter, a situational control takes a number from
  its place on screen, beside the shell’s. `METABROWSER_SETTINGS` serves the reserved
  keys as `RESERVED_SHELL_KEYS`.

- Hold Shift outside a text field to see the keys: a keycap appears on each control a
  key reaches now, and the shortcut strip lists the common keys that are live.
  Releasing Shift, a click, or a scroll hides them, and `?`, capitals, Shift+click, and
  Shift+wheel never show them.
  A file’s view tabs answer to their letters, such as `V` and `S` for a Markdown file’s
  Document and Source, `O` and `M` for a folder’s Overview and Treemap; `U` opens the
  parent folder; the Files tab’s filters answer to their numbers; and `W` opens a pin’s
  branch and tag switcher.
  A key does nothing while its control is not on screen.
  `F`, `P`, and `H` also move focus to the panel’s rows.
  Help lists the new keys under View tabs, Controls, and On this screen, and ends with a
  note about Shift. The main pane’s view tabs are a tablist to assistive technology.

- The keys Shift reveals are drawn in the yellow that marks a newly arrived row.
  Each keycap sits over the end of its own tab, button, icon, or breadcrumb, never over
  the file name, note, or path after it, and is translucent, so the label under its edge
  still reads. The shortcut strip turns the same yellow and grows upward over the bottom
  of the navigation pane, so the tree does not move.
  Text on the yellow keeps at least 4.5:1 contrast in both themes.
  The keycaps ease in, fading and growing slightly, appear at once under reduced motion,
  go at once when Shift is released, and never print.

- Every keyboard shortcut but Control-N and Control-P is a single key, and Shift no
  longer changes what any of them does.
  `⌘1`, `⌘2`, and `⌘3` no longer open Files, Commits, and Pulls: the browser keeps
  Command and Ctrl with a digit for its own tabs.
  In the file tree, `⇧↑` and `⇧↓` move one row, as `↑` and `↓` do, and Home and End
  still jump to the first and last row.
  Shift with `T`, `J`, `K`, an arrow, or a number now acts as the key alone, even where
  Shift+`1` types `!`, and `/` opens Quick Search on layouts that type it with Shift.
  In a text field, Shift with an arrow still selects text.
  The removed keys shipped in 0.12.0 and have no aliases.

- A plugin manifest’s `[[view]]` may declare a one-letter `key` for its tab, and every
  view of a built-in kind with more than one view declares one: `V` for a rendered view,
  Markdown’s Document, structured data’s Tree, HTML’s Preview, and a log’s Log; `S` for
  a source view, Source and Raw JSON; an agent log’s Charts `C`; and a folder’s Overview
  `O` and Treemap `M`. `/api/file` serves it, lowercase, as `views[].key`, and
  `metab --show` and `metab --plugin NAME` print it.
  The manifest loader refuses a key that is not one letter or that the shell reserves:
  `F`, `P`, `H`, `T`, `J`, `K`, `U`, and `W`. When two views of one kind share a key,
  the first keeps it; the later view is served without a key, and `metab --doctor`
  reports it, naming the plugin that holds a shared key.
  A view left alone, as HTML’s Source is without active content, has no other tab to
  switch to and is served without its key.

- A pull request that is already shown no longer shows a spinner while it refreshes.
  Its page, the changed files under its row, and the Pulls list keep what they show and
  refresh in the background; the line that says when it was fetched, the folder and file
  names, and the list’s “Updated” line breathe gently until the refresh lands, and stop
  under reduced motion.
  A description preview shows gray blocks for the comments and checks still to come.
  Nothing says “may be out of date” any more: stale data is being refreshed, and a page
  left open refreshes again each time it goes stale.
  A view names a problem only when it cannot refresh: offline, GitHub’s rate limit with
  the time of the next check, or the last failure with **Refresh** or **Retry**.

- A cached pull request is checked against the repository’s list of pull requests, which
  says what changed on GitHub since: one that has not changed is current however long
  ago it was read, and one that has, or whose head moved, is refreshed at once.
  An open pull request’s checks, statuses, and mergeability, which that list does not
  track, are read again on their own once a minute while its page is shown.
  A pull request’s list of changed files stays current across comments and reviews and
  is read again when its head or base moves.
  `GET /api/plugin/github/pull` adds `verified_at`, `verified_by`, `head_moved`, and
  `checks_pending`; each row of `GET /api/plugin/github/pulls` adds `head_oid`; and
  `GET /api/plugin/github/pull-files` sets `head` for GitHub’s list and adds `base_ref`.
  A pull request’s page says `Checked just now · fetched 3 h ago` when the list vouched
  for a record read earlier, keeps that list scanned while it is shown, and says
  `New commits were pushed; updating.` over the diff it keeps when the head moved.
  `GET /api/plugin/github/pull` answers a poll with `304` across a scan, and carries the
  check in `x-metabrowser-verified` instead.

- The Pulls tab asks Metabrowser to prefetch the pull requests a reader is likely to
  open next, the rows around the one opened and the top of the list, and their changed
  files, through the new `/api/plugin/github/pulls-prefetch`. It runs behind everything
  the reader asks for, within hourly caps, and stops while less than a quarter of the
  account’s GitHub rate limit remains.

- A pull request’s header leaves out an updated age that reads the same as its opened,
  merged, or closed age, and keeps the exact updated time in that age’s tooltip.
  A check on **Checks** shows its name, then a link that says where its details open:
  **View action on GitHub**, **View on GitHub**, or **View details** on the check’s own
  site. The pull request’s **View on GitHub**, a check’s link to GitHub, and a
  conversation commit hash are muted, with a leading GitHub mark.

- Opening a pull request’s **Changes** tab fetches a missing comparison automatically.
  A served checkout reuses a healthy cached store or borrows Git objects without
  changing the checkout.
  If preparation fails, the tab reports the reason and offers a retry.

- Once a served checkout has a comparison store, its **Conversation** prepares a fresh
  pull request’s comparison in the background, fetching only that pull request’s head
  and base, and gives way to anything the reader asks for.
  Reading **Conversation** never creates a store or runs Git: only **Changes** does.

- A cold open of a repository another Metabrowser process is acquiring says that it is
  waiting, and then uses that process’s store.

- In a pull request’s **Changes**, each file offers one **View on branch**, which opens
  the file at the pull request’s head in the main view, with the file tree, tabs, and
  ref selector around it, as **Browse code** does for the whole tree.
  When the mirror serves another commit it first switches to the head, under the pull
  request’s own ref; beside a checkout it opens the working-tree file while the
  checkout’s `HEAD` is the head.
  A file with nowhere to open, such as a deleted one, has no control.
  Changes no longer offers **View at base**, because the merge base is on no branch.
  A tab whose served commit another tab switched turns its links into the switch back.
  A page drawn before the pull request moved on switches nothing and says that the head
  has moved, for **View on branch** and **Browse code** alike, rather than opening the
  earlier head as a bare commit.
  Rendered Markdown’s links to other files of the head open there only while the page
  shows the head, and its images load as before.

- On a repository opened by its URL, a Markdown file’s code blocks render as plain text
  without running a highlighter.
  They already looked plain there, since the page drops the highlighter’s colors, and
  now cost a fraction as much: one 1.6 KB `console` block took 11.6 s to highlight and
  4.9 ms plain.

- A commit’s diff offers one **View file**, at the commit, and no longer **View at
  parent**.

- **Browse code** and **Switch to the head** say why a switch did not happen in plain
  words, as a diff’s **View file** does, rather than with the server’s code.

- A pull request’s **Changes** shows Markdown files **Rendered** by default: changed
  blocks are shown as removed and added, with changed words marked, and a changed list
  item or quoted paragraph is shown on its own.
  **Source** remains one click away, and is used for files with raw HTML, task lists,
  footnotes, or more than 48 KiB of Markdown.
  A file that can only be shown as Source has no **Rendered** | **Source** chooser.
  The chooser is how to see a change that does not show in the rendered document, such
  as a link’s destination, an HTML comment, or a whitespace-only edit; Rendered does not
  mark one, and neither the file nor the block carries a note about it.
  A block whose link, comment, attribute, or fence language changed never folds away
  with the unchanged blocks around it; one whose only change is whitespace or line
  wrapping can stay inside a fold.
  A file whose rendering fails shows Source without a notice and keeps the chooser, so
  choosing **Rendered** tries again; the failure is logged to the browser console.
  The first screen is rendered in the background while you read **Conversation**. See
  [Rendered Markdown in Changes](docs/reference-plugin-github.md#rendered-markdown-in-changes).

- Each browser tab is titled by what it serves, so windows can be told apart: the
  folder’s name, or a cached mirror’s repository name (`tbd #123` on a pull request’s
  head), then `• Metabrowser`. `GET /api/identity` reports that title with a short name,
  a full name (the folder’s path with `~`, or the mirror’s origin and ref, such as
  `github.com/jlevy/tbd@main`), and whether it is a local folder or a cached mirror.

- The plugin SDK adds `metabrowser.whenIdle(callback, {timeout})`, the one way the shell
  and the built-in plugins schedule idle work.
  In an engine without `requestIdleCallback`, as the app’s WebKit is, it waits for the
  first view to settle and for input to pause instead of a fixed timer.
  Where Long Tasks are not observable, `metabrowser.perf.responsiveness()` reports
  `raf_frame_gaps`, animation-frame intervals over 50 ms, and leaves the Long Task
  fields as they were.
  `Server-Timing` names the phases a response spent before its headers (`read`,
  `render`, `git`, `encode`) beside `srv`, and the request log gives each request’s time
  to its first byte and its phases.

- A reload no longer asks the server again for scripts, stylesheets, and fonts it
  already holds. The shell’s `/static/<file>?v=<stamp>` addresses, and the plugin and
  KPress assets now addressed under a stamp of their contents
  (`/plugin-static/<name>/@<stamp>/…`, `/kpress-static/@<stamp>/v<version>/…`), are
  answered `immutable` while the stamp is current, and revalidated otherwise.
  A plugin’s relative imports, workers, and stylesheet references inherit the stamp; an
  absolute `/plugin-static/<name>/<file>` URL still works and is revalidated, but a
  module reached both that way and by a relative URL from a stamped module is two module
  instances, each with its own module-level state.
  A relative URL that climbs out of the plugin’s directory moved one level:
  `../other/x.js` now resolves inside the plugin’s own namespace and is not found, and a
  top-level directory named `@` and sixteen hexadecimal digits can no longer be
  addressed. `/raw` is never kept as fresh, since its headers belong to the trust profile
  that served it: it now answers a matching `If-None-Match` with `304` instead of
  sending the file again, under a tag that names the profile, so a copy stored while one
  profile served the folder is never reused by a new load under another (see
  `SECURITY.md`).

- A commit opened again in the Commits tab shows its diff without asking the server: the
  page keeps a comparison named by a full commit ID until Refresh.
  In a served folder, an edit to `.gitattributes` or Git configuration, or a new replace
  ref or graft, shows only after Refresh.
  `/api/git/refs`, `/api/git/summary`, and `/api/git/log` answer a repeat from memory
  while the repository’s refs, `HEAD`, and `packed-refs` have not changed, and a later
  log page no longer runs Git to prove its scope still holds.
  Each sends an ETag and answers `If-None-Match` with 304. `/api/git/summary?scope=all`
  now counts the commits the `scope=all` log walks, which leaves out the `HEAD` of
  another worktree of the repository.
  The repository’s identity, which used to be discovered again by the first Git request
  after five quiet seconds, is now kept while the same refs, `HEAD`, configuration, and
  `.git` entry are unchanged, so a hover or a first commit no longer waits for it.
  This applies only to a repository you own.
  In one, uninstalling or replacing Git, or editing your global or system Git
  configuration, can take about a minute to show in the Git tab, where it took five
  seconds. A repository someone else owns, opened through `safe.directory`, is still
  checked every five seconds.

## 0.12.0

- Configuration and repository-cache contract names use `metabrowser.config` and
  `metabrowser.cache`, independent of their hosting location.
  An unreadable config names its location and explains how to recreate it without
  discarding cached repositories.

- Plugin template rendering waits for its shared library before plugin code runs, so a
  directly opened custom view works before idle asset prefetch finishes.

- Treemap explains when a hidden folder or a path through a symbolic link is outside the
  file index, using the same message as File Overview without requesting totals.

- Cache validators accept Unicode paths and arbitrary content identities, including
  progress responses, while retaining build and source isolation and conditional reads.

- Expanded folders that failed to load while the server was unavailable retry when an
  authoritative inventory snapshot arrives after reconnection.

- **Breaking:** Cache and configuration now use separate XDG locations on macOS and
  Linux: `~/.cache/metabrowser` and `~/.config/metabrowser/config.yml`. Use
  `--cache-dir` / `METABROWSER_CACHE_DIR` and `--config-dir` / `METABROWSER_CONFIG_DIR`
  for exact overrides.
  `METABROWSER_HOME` and the old home layout are no longer read; existing files are left
  untouched. Cache initialization preserves configuration.

PR and Git navigation:

- Document and Source use the same outer gutter.
  Markdown card borders align with display tabs while retaining KPress’s normal padding
  inside the card.
- Files, Commits, and Pulls appear in that order and open with `⌘1`, `⌘2`, and `⌘3`.
  Help lists plain digits for browsers that reserve the Command chords.
- Pulls resumes incremental GitHub updates after reconnect and shows one connection
  status with a **Reload** action.
- Pulls loads older rows automatically as you approach the end of the list.
- Space on a focused pull request expands or collapses its changed files in place.
- Comparisons load nearby patches ahead of scrolling and show a notice for a failed
  patch or truncated result.
- Pull request check runs and status contexts have their own **Checks** tab with a
  direct link.
- **Quick Search** finds files and cached GitHub pull requests.
  Type `#` for recent PRs, then add digits or title words to narrow the PR completions.
- A visible direct PR link fetches and caches its record on the first visit.
- The PR page shows when GitHub CLI fetched the description or complete record.
- Treemap and its file totals load for folders in Git-backed repositories.
- Conversation interleaves clickable commit summaries with comments and reviews in
  GitHub’s order. Cached timelines are available offline.
- The PR diff tab is called **Changes**. A PR that already shows content uses the shared
  gray spinner for active refreshes and pending sections.
- Files, Commits, and Pulls each restore their own selection when switching tabs.
  The Open, Closed, and All filters show their exact totals from the Pulls catalog.
- The Pulls tab names the repository once in bold and uses a single spinner line for
  loading and refresh.
- Pull request metadata warms after idle startup in both checkouts and managed
  repositories. Visible rows take priority as the reader scrolls, and background
  preparation continues through the cached catalog.
  Lightweight descriptions persist locally across batches and server restarts.
  Selection takes priority; discussion, checks, and Git objects load when needed.
- PR stacks open from a compact position menu with titles, ordinals, and PR numbers.
  Use ⇧J toward the stack base and ⇧K toward its top.
- Usernames and repository names use bold normal text ink, with names inheriting their
  context’s font size.
  Branches share colored, copyable ref chips across navigation and page headers.
- PR author, action, and age share one metadata size and baseline.
  Commit descriptions share PR cards’ neutral surface and sans prose typography.
- A selected PR can show its verified header and description before discussion, checks
  and comparison preparation finish.
  Pending sections stay explicit, cached full records take precedence, and a superseded
  page stops its work while retaining inert content until the next page is ready.
- Git diffs mount in a connected hidden stage, so initial rendering can use the pane’s
  viewport. Hovering the currently displayed revision reuses its detail without fetching
  its comparison again.
- Once a selected PR shows its description, a waiting cache read can show the full
  Conversation as soon as the refresh settles, without waiting for the next poll.
- The pull envelope gains nullable `core_preview`; an explicit missing-record refresh
  may set `wait_core: true` to await that stage for up to two seconds.

Page lifecycle:

- A folder page kept for Back releases its inventory and live-log event streams,
  preventing repeated page loads from exhausting the browser’s connection limit.
  Restoring it reopens those streams once, preserves filter controls and their focus,
  and reconciles changed content without inserting unfiltered folder rows.
- Unchanged reconnect snapshots avoid parsing and repainting the tree, and catalog
  reconnects use explicit ETag validation.
  A live log deleted or truncated while the page was away stops showing as live on
  return.
- `GET /api/stream` asked to resume past the end of the file now ends the stream: it
  sends `event: closed` with `data: {"reason": "rotated"}` and stops.
  0.11.0 clamped the cursor to the file’s size and kept streaming, so a client saw
  `: heartbeat` and resumed at the wrong offset, although a cursor past the end means
  the file was rotated or truncated under the reader.
  This is the route’s side of the live-log entry above, which a plugin or script reading
  `/api/stream` directly sees.

Plugin SDK:

- **Breaking:** `PLUGIN_SDK_VERSION` is now `0.7`. The shared copy and Load more
  listeners act only on a control carrying the page’s owner mark, so a plugin that wrote
  the documented `data-mb-copy`, `data-mb-copy-text`, and `data-mb-copy-label` markup by
  hand now gets a button that silently does nothing (see Content trust below for why).
  A Load more button fails the same silent way in two cases: one a plugin wrote by hand
  as `button.metabrowser-load-more`, which carries no mark, and one whose
  `partialNoticeHtml` `action` string names the plugin’s own function.
  That string no longer becomes an inline handler, and the listener runs only an action
  the shell registered by name, which is its own text loader.
  Nothing is logged in any of these cases.
  To migrate, set `sdk_version = "0.7"` and stamp each copy control the plugin builds
  itself: `mb.ownDelegate(element)` on an element, or `mb.delegateOwnerAttribute()`
  spliced into markup.
  For a Load more that continues the plugin’s own content, pass `action: null` to
  `partialNoticeHtml` and wire the plugin’s own listener to its button.
  Controls from `wrapWithCopy` and `partialNoticeHtml` are stamped already and need no
  change. A manifest left at `0.6` is refused when it loads.

- `renderSourceView` renders a line-number gutter beside the code and wires line
  anchors, so every view that uses it gets both.
  The code is still the `<code>` inside `pre.code-block`, now beside a
  `span.source-line-numbers`; the copy button still copies only the code.
  The markup it writes has LF where the source has CRLF or a lone CR, so that the gutter
  counts the lines the browser shows.
  The text in the page and the text the copy button copies are what they were: the
  browser’s HTML parser already read both as LF when 0.11.0 assigned the markup.

- `ensureKindAssets(kind)` rejects when the SDK’s own view helpers cannot be fetched.
  Those helpers, `renderSourceView` among them, are no longer part of the shell’s
  startup scripts; the SDK has them in place before any plugin’s code runs, so a plugin
  calls them exactly as before.
  When they cannot be fetched no plugin code has run, and the next call tries again.
  While it waits for them it starts each plugin’s stylesheets and appends one
  `<link rel="modulepreload">` per plugin module to the document head, so the module is
  fetched early. Each module is still evaluated once, by the import that follows.

- `window.metabrowser.sourceKind()` reports whether the served tree is a filesystem root
  or a `git_revision` pin.
  Markdown link and wiki resolution use that kind instead of inferring GitPath encoding
  from `g1-` filenames, so a tracked file literally named `g1-notes.md` is a name rather
  than an identity to decode.
  Built-in views read the kind through this accessor rather than a page global.
  `sourceKind()` is an addition, and a plugin that never asks sees the filesystem answer
  it saw before.

- `mb.sizeHtml(undefined)` now renders nothing instead of a pending skeleton.
  `null` still means “this aggregate is still being computed” and keeps its skeleton
  cell; `undefined` means the subject has no such number at all, which is what a Git pin
  reports for a tree with no blob size, and a permanent skeleton would have read as a
  tally that never arrives.

- `metabrowser.plugin_api` exports the content-source boundary a hook needs to work on
  more than a served folder: `source_capabilities`, `require_source_capability`,
  `SourceCapabilities`, `UnsupportedSourceCapabilityError`, and `open_content`.
  `resolve_path`, `served_root`, and `open_content` are now explicitly filesystem-only
  and raise `UnsupportedSourceCapabilityError` on a Git pin, so a hook that assumed a
  host path fails where it is wrong rather than resolving against the wrong tree.

- A hook that only needs bytes reads them on either source kind through
  `resolve_content`, `resolve_content_container`, `stat_content`, and
  `read_content_window`, over an opaque `ContentRef` that carries the identity to echo
  back, the logical extension to dispatch on, a fingerprint that changes when the bytes
  do, and `stored_size`, the size the source stores: a file’s size on disk, which for a
  compressed artifact is its compressed size, and a blob’s length.
  Every read takes a required `max_bytes` and reports whether content continues past the
  window; there is no unbounded variant, and the bound is on bytes rather than on a
  decoded string. Failures are one catchable `ContentReadError` family carrying a stable
  `code` and the `http_status` Metabrowser’s own routes answer with, so a hook writes
  one error path for a missing object, an oversized blob, an unreadable compressed
  stream, and a timeout alike.
  The four built-in data hooks — binary bytes, structured parse, agent-log charts, and
  diff documents — now read this way and no longer branch on the source kind.
  These are additions to the Python helper surface; no manifest, kind, or
  `window.metabrowser` call changes.
  `content_source()`, added earlier in this unreleased series and never part of a
  release, is gone: it handed a hook the raw active source, which is what the content
  reader replaces.

Reviewing beside a checkout:

- A folder served from a GitHub checkout can show a pull request’s Files changed.
  Its explicit **Fetch changes** attaches a cached store, borrowing the checkout’s
  objects when one is needed.
  The folder and its Commits tab stay on the checkout; Git and writes run only in the
  managed store. Reading a cached comparison starts no network work.
  `POST /api/plugin/github/pull-refresh` accepts
  `{"number": n, "retry": true, "comparison": true}` for the same action, and the pull
  envelope names the comparison route to read after the job finishes.

- Files changed offers **Refresh** even for a current record.
  An explicit refresh can recover objects observed missing from the displayed
  comparison, then reload that same comparison and restore the reading position.
  A newer PR head remains an offer; a failed repair preserves the cached record and
  selection. Corrupt objects are refused, and the checkout is never modified to repair
  them.

- `--checkout <path>` serves a repository or pull-request URL by borrowing objects from
  a checkout you already have instead of cloning it: a 1.2 GB repository that took 185 s
  and 1.2 GB as a full mirror took 5 s and about 1 MB.

  The store is the same store, read and served the same way, and it is remembered from
  then on. Nothing is written to the checkout, and no Git runs in it.
  See [Beside a checkout](docs/reference-cli.md#beside-a-checkout).

- Only a checkout you name lends.
  `metab <url>` inside a checkout clones as before, and prints the `--checkout` command
  once.

- `/api/source/status` gains `borrows` and `shallow`, and `/api/cache/stores` and
  `/api/cache/source/<slug>` gain `mode` and `lender`, on every store.
  `store.yml` gains an optional `lender`, which a full store does not write.

- On a shallow store, a merge base is used only when it is provably right.
  Otherwise the record’s `unavailable.comparison` is the new `base_uncertain`, Files
  changed shows no diff, and the pull request’s refresh deepens the store from the
  origin. A comparison asked for with `base_policy=merge_base` on such a store is refused
  the same way.

- A checkout that moved is a typed refusal, `lender_missing`, with the recorded path and
  the command that repairs it; a store whose alternates file disagrees with its record
  is refused as `damaged`. The same refusal, with its own reason, answers a checkout
  that can no longer lend: one that has grown an `objects/info/alternates` of its own,
  whose objects can no longer be read, or whose directory holds another repository now.
  The checks that admitted a checkout run again on every open that uses it and before
  every fetch, so a mirror never follows a chain of alternates nothing recorded.
  A repair that stopped before its record was written is finished by the same
  `--checkout` command, and a repair takes the store’s fetch lock, so it never changes
  what a fetch in flight reads.
  A repair the disk refuses is an `Error:` line naming the reason, never a traceback,
  and the same command finishes it once the cache can be written.

- A refresh of a mirror that borrows offers the mirror’s own refs to the origin as well
  as the checkout’s, so it fetches only what the mirror lacks: on a replica, a branch of
  24 commits the checkout never fetched, moved by one commit, cost that one commit’s
  three objects per refresh rather than the branch’s 75 again each time.

- A mirror whose checkout cannot be read does not sweep its refs: a present but
  unreadable checkout answers `lender_missing` and the refs stay.
  A ref is swept only when the checkout shows its commit gone, so one loose object or
  one pack it cannot read now, or a checkout whose refs no file holds, as reftable keeps
  them, leaves every ref in place rather than deleting a live `refs/pull/<n>/head` or
  the default branch. A served `refs/pull/<n>/head` the sweep removed, because the
  checkout collected its commits, is unobserved in `/api/source/status`
  (`ref_on_origin: null`) rather than reported as removed by the origin, which keeps
  every pull-request head.
  A boundary the mirror owns is dropped once the checkout has no shallow file, so
  `shallow` turns `false` when the checkout is deepened or unshallowed.

- A comparison that needs a commit the mirror cannot read is `commits_unavailable` in
  the record’s `unavailable.comparison`, and `no_merge_base` is only Git’s own answer
  that the two commits share no history.

- A checkout whose remote is spelled as a path, as `git clone /x/origin.git` records it,
  is a checkout of the `file://` source of that path, so the documented commands work
  against a local origin; a `--checkout` refusal lists the checkout’s remotes with any
  credentials left out, whatever the URL’s scheme, the scp form included.

- Every read of a repository’s `.git` metadata, a folder’s included, now refuses
  anything but a regular file, so a FIFO planted in a `.git` directory cannot block it.

GitHub URLs and HTTPS:

- A GitHub URL copied from the browser opens the repository it names:
  `metab https://github.com/owner/repo` clones it into the cache and serves it, pinned
  and untrusted like any acquired source; `--no-serve` only clones it, and `--show` and
  `--api` inspect it in-process.
  Serving a `/blob/` or `/tree/` URL opens the browser at that file or folder, with the
  `#L10-L20` anchor kept in the address and those lines highlighted, and the banner
  names the ref, the selection, and a pull request’s number; `/api/source/status`
  reports that number as `pull_request`. `/tree/…`, `/blob/…` (with `#L10`, `#L10-L20`,
  or `#L10C5-L20C8` and `?plain=1`), `/commit/<id>`, `/pull/<n>/commits/<id>`, and
  `raw.githubusercontent.com` file URLs pin the commit they point at; the mirror decides
  where a branch name containing `/` ends, preferring a branch, then a tag, then a full
  or abbreviated commit ID. `--no-serve` prints the selection after the identity lines,
  and `--show` and `--api` print it on stderr.
  A `/pull/<n>` URL pins the pull request’s head; see below.
  Ref names match exactly, including letter case, and `HEAD` names the default branch;
  on a case-insensitive filesystem, a repository whose branch or tag names differ only
  in case is refused as `ref_case_collision` rather than risk pinning the wrong commit.
  Every spelling of a repository — one trailing `.git`, a trailing slash, `www.`, letter
  case, and `git@github.com:owner/repo.git` — is one source,
  `https://github.com/owner/repo`. Other github.com pages, `http://`, and GitHub’s own
  top-level pages are refused with a typed reason and a message that offers the
  repository URL; tracking parameters are dropped and never echoed.
  A URL pasted as an address bar shows it, with a raw space or a character outside ASCII
  such as `docs/雪.md` or `space name.md`, opens what its percent-encoded spelling opens:
  as a browser does, the space and the character are sent percent-encoded as UTF-8. A
  character a reader cannot see or tell from a space is refused with its code point and
  the encoded spelling to use: whitespace other than a space, format characters such as
  a right-to-left override, Unicode’s default-ignorable characters such as the Hangul
  filler U+3164, the blank braille pattern U+2800, and unassigned and private-use code
  points. A variation selector is default-ignorable too, but one attached to a visible
  base is part of an emoji or ideographic name, so `docs/❤️.md` (U+2764 U+FE0F) opens
  pasted raw; one with no base, such as `README<U+FE0F>.md` or a selector that begins a
  name, is refused. So are a trailing space, which a browser strips, control characters,
  named by code point, and a `%` that starts no percent escape, with the hint to write a
  literal `%` as `%25`. A C1 control character in a path, such as `%C2%9B`, is shown as
  U+FFFD like C0, so an error message cannot send a terminal an escape sequence, and so
  is a format character such as a right-to-left override (`%E2%80%AE`) or a zero-width
  space, and a character drawn as nothing or as a space, such as the Hangul filler
  U+3164 (`%E3%85%A4`), a variation selector with no base, the blank braille pattern
  U+2800, or a space other than the ASCII one, such as a no-break space (`%C2%A0`) or a
  hair space (`%E2%80%8A`), on the `path:` line, in errors, and in a pinned tree’s file
  names, so a name cannot pass for another.
  The line and paragraph separators U+2028 (`%E2%80%A8`) and U+2029 are shown as U+FFFD
  too, so a message stays on one line.
  Unassigned and private-use code points, which are refused raw in a URL, are displayed
  as they are: a font draws them as a glyph or a missing-glyph mark, and which code
  points are unassigned depends on the Python that is running.
  A ref, commit, or path the mirror does not have is reported by `--no-serve`, `--show`,
  and `--api` as `ref_not_found`, `commit_not_found`, or `path_not_found`; those modes
  read the mirror as it is and do not fetch.
  A server instead serves the default branch, fetches once in the background, and
  switches to the selection if the fetch brings it, like any pin switch; a page opened
  meanwhile then goes to the selection’s address, line anchor included, which status
  reports as `selection_href`. Until then the page’s freshness row says the address is
  still being fetched, is not on the origin, or could not be fetched, with a Retry.
  `/api/source/status` reports `selection_state` as `pending`, then `found` or
  `not_found`; `fetch_failed` when the fetch could not run, in which case the next
  refresh tries again; and `superseded` once a pin switch serves something else, which a
  waiting selection then never undoes.
  A mirror cloned by the same command has just been fetched, so there a missing
  selection is not found at once.
  One-shot `--api /api/source/refresh --data …` also waits for the refresh it asks for
  and reports the selection after it.
  In a server, `POST /api/source/pin` for a branch, tag, or commit the mirror lacks
  likewise answers `202` with `selection_pending` and fetches once; asked again after
  that fetch it switches, answers `404`, or answers `502` `selection_fetch_failed` when
  the fetch could not run.
  The pin route resolves as URL opening does: `HEAD` is the default branch, and a name
  that is not a commit, such as a tag of a tree, answers `409` `not_a_commit` at once
  rather than fetching.
  A commit ID in a URL or a pin request has 7 to 64 hexadecimal digits, and a trailing
  newline is not one. github.com links inside a rendered README of a served GitHub mirror
  open inside the pin, as they already did for a served checkout of the repository.

- A served page opened at `/commit/<id>` for a commit the mirror does not have now says
  what is known instead of “Could not load this commit.”
  When the mirror is older than the freshness window the page fetches in the background
  and shows “Fetching this commit…”, then opens the commit when the fetch brings it,
  says “Commit not found” when the fetch ran and the origin’s branches and tags do not
  reach it, or says “Commit not fetched” with the reason when the fetch could not run.
  On a mirror fetched inside the window the page fetches nothing by itself, because a
  link in a served page can lead to any commit’s address, and says the commit is not in
  the mirror as fetched; **Retry**, offered in each of these states, always fetches.
  The page claims a fetch of branches and tags only when one ran: a refresh of a served
  pull request’s record alone is waited for and not called one.
  `/api/git/commit/<id>` names the miss as `commit_not_found`, still with HTTP 404, and
  never fetches; in a served folder, which has no mirror to fetch into, the page says
  the commit is not in the repository.
  A request that fails for another reason, including one that fails when the commit is
  asked for again after the fetch, still reads “Could not load this commit.”
  `POST /api/source/refresh` takes `{"for": "commit"}` for that fetch: it fetches the
  mirror only outside the freshness window, joins a fetch that is running, and otherwise
  answers `fresh`; `"retry": true` always fetches, and any other key is refused as
  `invalid_request`.

- `https://` sources are acquired, anonymously for a public repository.
  When `gh` is installed it is Git’s credential helper for `https://github.com` only,
  after every configured helper is cleared, so `gh auth login` opens a private
  repository and no other host is offered a GitHub token.
  A failed https acquisition names its cause: `not_found_or_private`,
  `network_unreachable`, `connection_interrupted`, `tls_failed`, `timed_out`,
  `server_error`, `rate_limited`, `proxy_auth_required`, or `too_large`, the last when
  `gh` reports a repository over the first-clone size limit, which the refusal states
  along with how to go past it: `METABROWSER_MAX_FIRST_CLONE_KB`, for a network fast
  enough to finish within the acquisition deadline.
  A `not_found_or_private` message says the repository was not found, or is private and
  could not be read, and claims nothing about credentials: GitHub answers the same way
  for a repository that does not exist, one read anonymously, and one the account `gh`
  answered with cannot see.
  The size check asks github.com only, whatever host `GH_HOST` names.
  Git runs with `HOME=/dev/null` while it acquires, so curl reads no `~/.netrc`; `gh`
  alone is given the real home, without `GH_DEBUG`, `GH_HOST`, `GH_REPO`,
  `CLICOLOR_FORCE`, or `GH_FORCE_TTY`. A transfer slower than 1000 bytes per second for
  30 seconds is treated as stalled, and an origin that does not answer the first request
  within 30 seconds times out rather than waiting for curl’s five-minute connect
  timeout. A served mirror refreshes from the same URL with the same arguments, including
  the prune and single retry after a ref that cannot be locked, and a refresh’s outcome,
  in the status and in the store’s `state.yml`, carries the same names, plus
  `ref_case_collision` where a case-insensitive filesystem cannot hold two refs apart.
  Git does not always refuse that fetch: given `SAME` beside an unchanged `same`, it
  writes `SAME` into `same`’s file and succeeds, repointing `same`. A refresh on such a
  filesystem checks the store holds every ref the fetch wrote under its exact name, and
  otherwise puts every ref back and reports `ref_case_collision`, so no pin resolves to
  the twin’s commit.

- A first clone says where it goes and shows that it is running, in every mode that
  clones. A clone of a 740 MB repository used to print two lines and then nothing for 100
  seconds, and nothing at all when stderr was not a terminal, so it looked hung.
  Now stderr names the cache directory once (`cloning <url> into ~/.cache/metabrowser`),
  then reports Git’s own progress with the elapsed time
  (`receiving objects: 45%, 334.0 MiB at 9.5 MiB/s (40 s)`), and ends with
  `cloned <url> in 104 s (742.0 MiB)`, to which serve mode adds that the server starts
  next. On a terminal the progress is one status line redrawn in place, with the time
  counting through a stall; elsewhere it is a whole line at most every ten seconds, so a
  quick clone adds two lines to a log.
  The progress is read from `git fetch --progress` as numbers and printed in
  Metabrowser’s words: Git’s and the origin’s own text still never reaches the terminal,
  whatever control characters it carries.
  `--log-level debug` is how to read that text when a clone fails, and a log line that
  quotes it, here and in a server’s log, now writes every character that is not
  printable as its escape (`\x1b`, `\r`), so an origin’s escape sequence is read and not
  obeyed. Before, it was written to the terminal as it came.
  A source that is already cloned says so in one line in serve mode and `--no-serve`
  (`using the clone of <url> cached in ~/.cache/metabrowser, fetched 3 hours ago`), so a
  second run reads differently from a first; `--show`, `--api`, and `--check-api` stay
  silent on a cache hit.
  stdout is unchanged.

- A page served from a mirror is headed by the repository’s name, and says where the
  mirror is kept. Opening `https://github.com/jlevy/squares` used to head the main view
  with the full commit ID (`fe6399451f1c… / README.md`), and nothing on the page said
  the files came out of `~/.cache/metabrowser`. Now the navigation heading reads
  `squares main fe6399451f1c` and the main heading `squares / README.md`: the name a
  checkout of the repository would have, by one rule for every `https://` and `file://`
  origin and for a pull request, with the ref and the short commit beside it.
  A control after the short commit copies the full one.
  The main heading ends with `mirror in ~/.cache/metabrowser/repository-stores/…` when
  the pane has room for it, and the tooltip on the name, on that note, and on the
  navigation heading says what the directory is:
  `Mirror of <origin> at <commit>, stored in <location>: a bare Git repository, with no checked-out files.`
  Nothing is checked out, so the location is never shown as the start of a file’s
  address. The directory named is the store’s bare repository, where
  `git -C <location> log --all` works.
  `/api/source/status` reports the same as `name`, `origin`, and `location`, and `--api`
  prints them as answered.
  The location, and a `file://` origin, have your home directory as `~` when they are
  under it, so nothing spells the home directory out when it can be abbreviated.
  On a GitHub mirror the name is lowercase, as the mirror’s canonical address is.
  This is the one place a route’s answer names a path in the cache: file content,
  listings, errors, and every other envelope still name none, and repository content
  still cannot read it, since a mirror’s Markdown renders inert and `/raw` is a sandbox
  with no access to `/api`. A folder’s page is as it was.
  One thing a folder’s server answers differs: `/api/source/status` carries the three
  new fields, each `null`.

- The pull-request page and its routes are a new built-in plugin, `github`, and a
  built-in plugin loads whatever is served.
  So it is listed for a plain folder too: `metab --plugins` has a `github` row, the
  `Plugins:` line a server prints when it starts names it, and `metab --doctor` counts
  one plugin more than 0.11.0 did.
  On a folder it serves nothing: `/api/plugin/github/pull?number=<n>` answers
  `state: "absent"` with `reason: "not_github"`,
  `/api/plugin/github/pull-markdown?number=<n>&part=body` answers 409 `not_github`, and
  `--show /pull/<n>` reports that state.
  Without a valid `number` or `part`, each answers 400 on any source.

- Pull-request data:
  `metab https://github.com/owner/repo/pull/<n> --api '/api/plugin/github/pull?number=<n>'`
  reads the pull request with `gh api` (its description, labels, state, merge status,
  commit count, who merged it, conversation, reviews, review comments, check runs, and
  statuses), fetches its commits through GitHub’s `refs/pull/<n>/head`, a fork’s
  included, pins the head commit, and prints the record.
  The record is cached as one JSON file per pull request, so later `--show` and `--api`
  answer from the cache without running `gh` or reaching the network; `--no-serve`
  refreshes it, with conditional requests that GitHub does not count against the rate
  limit when nothing changed.
  The record names Files changed as two pinned commits, the merge base and the head, as
  GitHub computes it, and `/api/plugin/diff/comparison` now honors
  `base_policy=merge_base` for such a comparison.
  The route also validates the parameter, which 0.11.0 ignored: a value other than
  `direct` or `merge_base`, or one given with `revision`, answers 400 `diff_comparison`.
  Two commits that share no history have no merge base, and the route answers 404
  `diff_comparison` with a message that says so.
  Reading pull requests needs `gh` 2.81.0 or newer signed in to github.com, because
  `gh api` refuses unauthenticated requests.
  A pull request that cannot be read does not stop the command: with a cached record,
  the pin stays at its head and the report adds why the refresh failed; without one, a
  `/pull/<n>` URL pins the default branch and a `/pull/<n>/commits/<id>` URL the commit,
  as before pull-request data existed, and the `pull_request` line says why.
  Serving a pull-request URL serves its head and keeps the record fresh beside the
  mirror, in the same refresh jobs: a stale record makes the source `stale`, so it is
  refreshed when serving starts and when a stale page becomes visible, and
  `POST /api/plugin/github/pull-refresh` with `{"number": n}` starts or joins its
  refresh and returns at once.
  `/api/plugin/github/pull` adds `refreshing` and `last_refresh`, and answers `pending`
  while the first record is being read.
  Any server of a GitHub repository answers for any number, not only one its URL named.
  The pull and Markdown routes and the refresh body require an explicit pull-request
  number. Only `"retry": true`, a reader’s own action, can add a pull request to the
  cache: without it a number with no record answers `not_cached`, a record inside the
  window or before a rate limit lifts answers `not_due`, and neither starts anything.
  Past eight pull requests queued or running, a request is refused 429 `too_many`. The
  mirror’s fetch and the pull request whose head is served go ahead of that queue, and a
  list’s refresh does not wait for it.
  The served one may run one over the bound; past that, `/api/source/refresh` answers
  429 `too_many` too when that pull request is all it would refresh.
  A newer head is offered as the source’s `latest`, and `/api/source/pin` accepts
  `refs/pull/<n>/head` to take it.
  Only the stale one of the mirror and the record is refreshed, a pin the mirror lacks
  never runs `gh`, and how the last refresh ended is kept beside the record, so a later
  command reports it and does not ask `gh` again within the minute.
  A one-shot `--api /api/plugin/github/pull-refresh` waits for the refresh, prints the
  record after it, and exits 1 when it failed.
  A `/pull/<n>/commits/<id>` URL naming a commit newer than the cached record refreshes
  the pull request to reach it.
  Each cause is named: `gh_missing`, `gh_too_old`, `not_logged_in`, `rate_limited` with
  the reset time when GitHub gives one, `not_found_or_private`, `network_error`,
  `account_changed`, `head_mismatch`, `gh_failed` for an answer that cannot be read,
  `fetch_failed` and `git_failed` for Git, `record_too_large`, `cache_unwritable`, and
  `not_github`. Check runs or statuses GitHub refuses, and a comparison whose base
  cannot be fetched, leave the rest of the record standing and are listed in its
  `unavailable`; an item that cannot be read or is too large for one page is left out,
  an `http://` link is left empty, and the list is marked incomplete.
  Lists and text are bounded per pull request, and a cut is reported, never silent.
  A repository’s pull-request catalog fills incrementally in the background using
  lightweight GraphQL metadata pages, with exact counts and resumable backfill.
  `POST /api/plugin/github/pulls-refresh` starts or joins that work and accepts a
  display `target`; `/api/plugin/github/pulls` answers filtered windows from the cache
  alone, including offline.
  Descriptions, conversations, reviews, checks, and Git comparisons remain separate from
  catalog loading. A pull request’s changed files are new too:
  `POST /api/plugin/github/pull-files-refresh` with `{"number": n}` lists them from the
  mirror’s own comparison when the store holds both commits, with no network, and
  otherwise from GitHub’s list with `gh` and no Git, checking the active account before
  each progressive publication and before the complete list; an observed account change
  stops publication and marks previously checked prefixes stale;
  `/api/plugin/github/pull-files?number=<n>` answers what is held, offline too, while it
  fills, and says when GitHub stopped at 3,000 files.

- Pull-request refreshes distinguish changed-file replacements and edited Markdown even
  when their timestamps match.
  File-list generations preserve progressive appends; Markdown content revisions reject
  superseded replies and stylesheet completions while keeping unchanged text on a
  freshness-only refresh.
  A changed-file refresh that cannot admit its application cache reports its error and
  backs off automatic retries in bounded server memory, without contacting GitHub or
  writing the refused home.
  The newest refresh outcome remains visible while active provider deadlines still
  prevent premature network retries.

- Pulls tab: a GitHub repository opened from its URL has a **Pulls** tab beside Files
  and Commits, listing every pull request newest first, with GitHub’s icon for open,
  draft, merged, and closed, Open, Closed, and All filters (defaulting to Open), and
  what to do when `gh` cannot read them.
  It is in front whenever a pull request’s page is, and at the list’s own address,
  `/pulls`. Selecting a row reads the pull request in the same page, fetching it if it
  has no record; holding K, J, or an arrow walks the rows and opens the one it stops on,
  and one Back leaves the rows however many were passed.
  The status shows a bold numeric total and repository name.
  Initially up to 500 matching PRs are displayed; **Fetch more** expands that window
  while catalog metadata continues filling independently.
  Rows expand into a windowed changed-files tree with folder navigation and inline
  change counts. Selecting a file opens `/pull/<n>/files/<path>` and shows Changes in
  place; keyboard walks keep focus in the tree and replace one history entry when they
  stop. The selected file follows a reader’s diff scroll.
  Opening a GitHub repository now runs `gh` for its list of pull requests once the first
  file tree has painted, at most once a minute, whether or not the tab is opened; the
  request names the repository and carries `gh`’s own sign-in.

- The Conversation and Changes tabs align with the PR reading column on narrow and wide
  screens; the diff itself retains the full pane width.

- GitHub CLI setup messages provide installation and sign-in steps, with official
  download links when `gh` is missing or needs updating.
  The [installation guide](docs/guide-installation.md#git-and-github-setup) explains
  which features need Git or `gh`; local files and cached PR metadata remain readable
  without `gh`.

- Pull-request profiles include JSON decoding, rendering, and DOM-readiness stages
  through the existing performance recorder.
  Catalog jobs check the account once and validate the viewer returned with every page,
  avoiding repeated account-status requests during backfill.

- When the optional `gh stack` extension is installed, pull-request rows show their
  stack position. PR pages offer a matching position menu with the stack number and
  ordered member links.
  Stack metadata refreshes separately from PR content; unavailable tooling leaves the
  normal PR views usable.

- Moving between pull requests clears the previous file tree’s current-file highlight
  while retaining its expansion and keyboard position.
  Repeated route notifications preserve the active diff’s file selection.

- An uncached pull-request page shows pulsing gray loading blocks in the reading column.
  Cached content stays visible while it refreshes.
  PR numbers use dark text, usernames use bold normal text ink, and branch names use a
  smaller consistent treatment across the list and PR pages.

- External GitHub links show a shared destination icon in rendered text and application
  controls. Issue and PR links use neutral entity icons when state is unknown; matching
  PR metadata supplies the state icon.
  Localized file links remain internal, and decoration makes no additional API requests.
  Branch-copy controls also restore visible row focus before dragging a pane splitter.

- File change letters share muted semantic colors across Git, diffs and PR file trees:
  additions green, deletions red, modifications ochre and renames blue.
  Branch names share ref chips with hover/focus copy controls.
  GitHub authors have small lazy circular avatars.
  Full metadata uses relative ages such as “2h ago”, “just now”, or “in 2h”; compact
  navigation retains short labels.
  Split and unified diffs use the shared monospace block size and matching reserved row
  heights, fixing a root-font fallback that made code larger than other code views.

- Pull-request page: serving a pull-request URL now opens its page at `/pull/<n>`, the
  way github.com shows it: title, state (open, draft, merged, or closed), github.com’s
  header line (“author wants to merge 2 commits into base from head”, and once merged
  “merger merged 2 commits into base from head”, or “merged 2 commits into …” when the
  record names no merger; when the head is in a fork both sides carry their owner, as in
  “into cli:trunk from 00200200:fix/…”), times, labels, merge status (unknown until
  GitHub has computed it), the description, a conversation of comments and reviews in
  time order with review states, review comments with their file, line, and diff hunk,
  checks and statuses with links to their details, and notes for anything the record cut
  or could not read. The Checks summary counts each check run and commit status under one
  of: success; failure (a run that failed, timed out, needs action, or failed to start,
  and a status of failure or error); cancelled; skipped; stale; neutral; pending (a run
  not yet completed, whatever its status, and a pending status); and unknown (a
  completed run with no conclusion, or a conclusion or state GitHub does not document).
  `/pull/<n>/files` is its Files changed, the diff view over the record’s merge-base
  comparison, and a `…/pull/<n>/files` URL copied from GitHub opens there, with
  `tab: files` among the lines that report what the URL selected.
  The page reads only the cached record, so it opens instantly and offline; it says how
  old the record is and who read it, offers a refresh when it is stale, shows a quiet
  loading state while the first record is fetched, and updates the conversation and
  checks in place when a refresh brings a new record, while the diff stays on what it
  showed and offers a newer head.
  When the served code is not the head the record names, as when the pull request could
  not be opened at startup and serving fell back to the default branch, the page offers
  to switch to the head (`refs/pull/<n>/head`) and reloads on it.
  Descriptions and comments render as Markdown through KPress’s sanitized mode, one text
  at a time a screen before it scrolls into view, so a fast scroll does not show raw
  Markdown, never from GitHub’s own HTML, and are then reduced to an allowlist of plain
  markup, on the server and again in the page: paragraphs, headings, emphasis, code,
  quotes, lists, tables, and details, with no class, `id`, `data-*`, style, or event
  attribute. SVG, MathML, media, frames, forms, stylesheets, and scripts are removed with
  their content, and no KPress script or stylesheet is loaded for a comment, so a
  comment cannot load anything, restyle or cover the page, reach the application’s own
  handlers, or clobber a global.
  An image is a link to it rather than loaded, links open on GitHub in a new tab, only
  `http` and `https` ones kept, with the scheme in lower case in the Markdown route’s
  answer too, and code blocks show as plain text without highlighting.
  A text’s paragraphs, headings, lists, quotes, code, tables, and details have their own
  spacing and list indent inside the card, with none above the first block or below the
  last; a table wider than its text scrolls there, and a long word or URL breaks to fit.
  A review comment’s file opens at the served head, at its line, and it shows the end of
  its diff hunk, where it anchors: the last eight lines, back to the start of a
  multi-line comment’s range for up to 100 lines, with the earlier lines behind a
  disclosure and added and deleted lines tinted as in the diff.
  The freshness row links to the page, and back, forward, and reload keep its tab.
  They also return a reader to their place in either tab, by the comment or file they
  were in rather than by pixels, because what has rendered above it differs when the
  page loads again; a new entry starts at the top, and a fragment in the address or a
  reader who has started scrolling with a wheel, a finger, the scrollbar, or a key is
  never overridden. `/pull/<n>` opens any number on a server of its repository: with no
  record it offers **Fetch**, and an address alone fetches nothing.
  **Browse code** moves the pin to the pull request’s head first when something else is
  served, and View file serves a commit under the head of any pull request it is the tip
  of. `metab <url> --show /pull/<n>[/files]` reports the page’s kind and a summary of its
  record, and `/api/plugin/github/pull-markdown?number=<n>&part=…` answers the
  allowlisted HTML of the description (`body`) or one comment, review, or review
  comment, and nothing else of KPress’s render.
  `/api/plugin/github/pull` answers with an entity tag and a `304` when nothing changed.
  The description and every comment and review read in the interface sans at a Markdown
  file’s size and “Max text width”, whichever reading font is chosen, because serif is
  kept for committed documents.

- A terminal hangup or `SIGTERM` now cancels an acquisition the way Ctrl-C does: Git and
  every helper it started are stopped, staging is removed, and `metab` exits with status
  129 or 143. A hangup that was already ignored, as under `nohup`, stays ignored.
  A cancellation that arrives while Git is still starting also stops the helpers it
  already forked, rather than only `git` itself.
  While a Git source is served, a hangup stops the server as Ctrl-C does, killing a
  running refresh’s Git first, and exits 129.

Source views:

- A text or source file’s Source view shows line numbers, and a `/view/` address ending
  in `#L10`, `#L10-L20`, or `#L10C5-L20C8` highlights those lines and scrolls the first
  one into view, when the file opens and whenever the fragment changes; columns are kept
  but highlight whole lines.
  Clicking a line number anchors that line and shift-clicking extends the anchor to a
  range, replacing the address rather than adding a history entry, so a copied address
  keeps the anchor. This works the same in a served folder and on a pin.
  A large file’s anchor past the part loaded so far says so and names Load more; once
  Load more reaches the line, it is highlighted and scrolled to.
  An anchor past the end of the file says how many lines the file has.
- An address with a line anchor, or with GitHub’s `?plain=1`, opens the file in its
  Source view, and adding a line anchor to the address of the file already shown selects
  its Source tab; Load more keeps the tab it was used in.
  A GitHub `blob` URL for a Markdown file with `#L10` or `?plain=1` shows its source
  with those lines highlighted; a served `blob` URL keeps `?plain=1` in the address.
  The Markdown Source tab has line numbers and anchors, with front matter highlighted as
  YAML and the body as Markdown beside one column of numbers.
- The line numbers are reachable from the keyboard: Tab focuses them, the arrow keys,
  Page Up, Page Down, Home, and End move the anchor, and Shift extends it to a range.
  A screen reader announces the highlighted lines as the anchor moves and when an
  address sets it.
- Opening a Source tab for the first time scrolls to the address’s line anchor, as
  opening the file does.

Repository cache:

- `metab --doctor` also checks the packaged cache record schemas, so an installation
  whose schemas are missing or no longer match their models is reported there instead of
  at the first acquisition.
  A healthy result reads as before.
  The check costs time: `--doctor` takes about 250 ms longer than in 0.11.0, 385 ms to
  629 ms of wall time and 350 ms to 560 ms of CPU time on an Apple M1 Pro, and does
  1.78x the work in instructions retired.
  That is the median of 15 back-to-back pairs of installed wheels with compiled
  bytecode, taken on 2026-10-01 under a load average of 12 to 16.

- The cache validates the records it writes with SoftSchema, so `softschema==0.8.1` is a
  new runtime dependency and the minimum `frontmatter-format` rises from 0.3.0 to 0.4.0,
  which SoftSchema requires.

- Acquiring or refreshing a Git source requires Git 2.43.7 or, on a later release track,
  the patched release that carries the same security fixes, up to 2.50.1;
  `ACQUISITION_PATCHED_TRACKS` in `src/metabrowser/git/process.py` lists them.
  An older Git is refused with a message that names the version found and the version
  required, and a refused acquisition does not create the application home.
  With no `git` on `PATH`, the same refusal says that git was not found and which
  release to install. Reusing a store already in the cache and serving a folder on disk
  do not check the floor.

- New read-only routes `/api/cache/layout`, `/api/cache/sources`,
  `/api/cache/source/<slug>`, and `/api/cache/stores` report the cache’s layout and
  config formats, abandoned staging entries the next sweep removes, sources with their
  alias generation and publication state, and stores with the aliases that name them.
  Reach them with `metab <root> --api /api/cache/layout` like any other route.
  They resolve `METABROWSER_CACHE_DIR`, or `~/.cache/metabrowser`, on each request and
  change nothing: a missing home reports `absent` rather than being created, an entry
  other users can reach is reported as `not_private` rather than tightened, and a home
  other users can access, or one a newer release wrote, is refused with a typed error
  that names the fixed cache directory to fix and no path of yours.
  Sources and stores are paged with `limit` and `after`, 25 rows by default and 100 at
  most; no response reports a cache path, pack file, or Git internal.

- The CLI classifies `ROOT` as a string before any path is constructed.
  A bare local path is still served; `ssh` clone URLs stay closed.
  `file://` is the only way to ask for a local origin to be acquired — a bare
  `/path/to/repo` is never rewritten into one — and `ext::` remote-helper syntax is
  rejected. `metab file://… --no-serve` fetches into the cache and prints slug, store
  identity, and revision without starting a server.
  The application home and `CACHEDIR.TAG` are created by the first acquisition, of a
  `file://` or an `https://` source alike.
  A Git timeout, oversized output, missing executable, or failed command during that
  acquire is reported as its own error message without a traceback or a local path.
  `metab file://… --api /api/cache/…` acquires as a side effect, then inspects cache
  state against an empty throwaway root so cache inspection cannot expose origin objects
  through `/api/tree`. `metab file://… --show PATH` and non-cache `--api` acquire or
  reuse the store, pin the default revision, and inspect that `GitRevisionSubject`
  in-process, and `--check-api` runs its navigation scenario on that pin, where the live
  filter’s `unsupported_for_subject` answer is the pass.
  `--walk` refuses a Git source: the walker reads a filesystem, and a pin’s complete
  listing is `/api/tree`. None of these binds a port.
  ssh stays closed. Those pin modes report acquisition failures with the same messages as
  `--no-serve`, and a Git failure while opening the pin is also path-free.
  A pin’s `/api/tree` lists directories before files, as a folder listing does.
  A pinned blob larger than the 16 MiB whole-read limit is classified from a bounded
  window and paged in the text and byte views like a large file on disk, instead of
  answering 413; a text window starting past that budget answers 416. `/raw` still
  refuses such a blob.
  A pinned symlink resolves one path component at a time, as a checkout does.
  No store read fetches from the origin.
  A pin always runs under the untrusted profile: `METAB_ACTIVE_CONTENT=1` and
  `METAB_ALLOW_EDITS=1` do not lift it, and `--allow-edits` on a pin is an error.

- `--diff` does not open a URL or `file://` source.
  `metab file:///path/to/repo --diff A..B` is refused with a message that says so and
  names the modes that do open one.
  It compares revisions of a repository served as a folder, as before.

- Opening a URL or `file://` source needs a POSIX system.
  The clone is kept under the application home, which is verified as private to the
  current user with ownership and no-follow checks.
  Where a platform lacks them, as Windows does, such a source is refused: “The
  Metabrowser application home cannot be verified as private to the current user”, and
  nothing is stored. Serving a folder does not use the home and is unaffected, which is
  what the package’s `OS Independent` classifier still describes.

- An argument that names an existing path is that path, whatever it resembles.
  A folder called `file:notes`, `a::b`, `me@host:dir`, `https:x`, or `-dash` (after
  `--`) is served, a file is opened, and a symbolic link is followed, as in 0.11. Only
  an argument that names nothing on disk is read as an scp-like address or refused as a
  malformed URL or remote-helper syntax.
  The one exception is an argument that starts with `scheme://`, which is always a
  source: no path needs that spelling, so a pasted URL opens the same thing in every
  working directory and a local folder cannot stand in for the repository it names.
  `metab https://host/x` therefore no longer serves a folder at `https:/host/x`; write
  that path with one slash, or as `./https://host/x`. An scp-like address has no such
  exemption: `git@github.com:o/r` names a local folder of that name when the working
  directory has one, as in 0.11, and the GitHub repository only when it does not;
  `https://github.com/o/r` always opens the repository.
  A path that exists but that the process may not read is a usage error, as in 0.11
  (`Path 'x' is not readable.`, exit status 2), not a tree that walks or serves as
  empty. An empty argument, `metab ""`, is refused as `invalid ROOT (empty)`, where 0.11
  read it as the current directory.

- `metab file://…` serves the acquired source in the browser, pinned to the commit its
  default branch named at the store’s last fetch, until Ctrl-C. Every page reads from
  the store; only the background refresh below reaches the origin.
  The banner names the source and prints a `Revision:` line with the full commit and
  branch. `--path` deep-links a path within the pin, spelled as `--show` accepts it, and
  prints a directory’s address with a trailing slash.
  The branch name on the `Revision:` line is the origin’s, so it is shown as a path is:
  a control character in it, such as the one-character CSI U+009B, or an invisible
  character, is U+FFFD, there as on a GitHub URL’s `pin:` line.
  If the pin cannot be opened again when the server starts, the command prints the same
  path-free error as `--show` and exits 1 rather than a traceback.
  The tree, file views, Markdown and its images, JSON, images, history, commit detail,
  and diffs all read from the store.
  The navigation heading shows the branch and short commit; its tooltip and the file
  header show the full commit.
  A served pin always runs under the untrusted profile, exactly as `--show` and `--api`
  do, and HTML offers only its source.
  Its `/api/cache/…` routes answer `unsupported_for_subject`, so nothing about other
  cached sources is served beside acquired content.
  The `/raw/<path>` form answers the same way, because its only consumer is the HTML
  preview a pin never offers; Markdown images resolve within the pin through
  `/raw?path=`. A served `file://` pin has no `repository_context`.

- `metab ROOT` exits non-zero when the server’s startup fails, instead of reporting
  success for a server that never listened.

- New `GET /api/source/status` reports what the server serves: the subject kind, the
  session generation, and on a Git pin its full commit (`pin`), the store ref it was
  resolved from (`ref`), and that ref’s branch or tag name (`ref_name`). Reach it with
  `metab <root> --api /api/source/status`. On a served mirror it also reports freshness:
  the commit the pinned ref names in the mirror now (`latest`), `last_fetch_at`, the
  last operation and its typed outcome (`last_outcome`), `refreshing`, `stale`, and
  whether the origin still had the pinned ref at the last fetch (`ref_on_origin`), all
  from server memory so polling runs no Git.
  The outcome is recorded in the store by name, so a restarted server reports it too.
  It sends an ETag and answers an unchanged `If-None-Match` with 304.

- A served `file://` mirror refreshes in the background and never makes a page wait.
  `metab file://…` starts one refresh when the mirror’s last fetch is older than a
  minute. New `POST /api/source/refresh` starts a refresh, or joins the one running, and
  answers 202 at once.
  A refresh is one `git fetch --prune --atomic` of every branch and tag: every ref moves
  together or none does, a branch or tag deleted upstream leaves the mirror, and no
  object is removed, so a commit that was pinned stays readable after a force-push or a
  deleted branch. A branch replaced by a directory of branches (`side` then `side/x`), or
  renamed only in case on a case-insensitive file system, no longer wedges every later
  refresh: the stale ref is pruned on its own and the fetch runs again.
  A refresh another process is running is reported as `refreshing_elsewhere` instead of
  waited on, and a served page follows it until it ends.
  A fetch’s Git holds the store’s fetch lock for as long as it runs, so a server killed
  mid-fetch leaves no second writer in the store, and Ctrl-C stops the fetch before the
  server exits. Files a killed fetch left behind are removed before the next one, and a
  missing origin, a failed fetch, or a detached origin HEAD is a typed outcome in the
  status while the pinned revision keeps serving.
  Reach it with `metab file://… --api /api/source/refresh --data <file with {}>`; that
  one command waits up to one Git deadline for the refresh it asked for, prints the
  status after it, and exits 1 unless the fetch ran or another process’s refresh is
  running. No other one-shot command fetches.

- New `POST /api/source/pin` switches what a server serves to another branch, tag, or
  commit of the same mirror: `{"ref": "feature"}`, `{"ref": "v1"}`, or
  `{"oid": "<full or at least 7-digit commit ID>"}`. A name is tried as a branch, then a
  tag, then a commit ID, and is looked up in the mirror alone; revision syntax such as
  `:/text`, `@{…}`, and `^{/…}` is refused rather than evaluated.
  The old revision’s readers are released, the new one is served under a new session
  generation, and the answer carries the new status.
  Both new routes are POST routes with a JSON body behind the existing same-origin
  guard, so content in a served page cannot reach them with a link, an image, or a form;
  on a folder they answer `unsupported_for_subject`.

- A page on a served mirror shows when the mirror was last fetched at the foot of the
  navigation pane, polls quietly while it is visible, and asks for one refresh when it
  opens or becomes visible on a stale mirror.
  When a refresh moves the pinned branch it offers the commit the branch now names,
  usually a newer one, and accepting switches the pin and reloads the view.
  When another tab switched the pin, or the server restarted onto another commit, even
  before the page’s first poll, it offers a reload.
  The page’s data requests name the commit it shows and are refused with `pin_changed`
  rather than answered from another commit.
  Images and raw documents the page loads directly are not checked, so a stale page can
  still show one of those from the new pin until it reloads.
  A failed refresh reads as a warning there, not as an error in the page.
  The row repaints only when what it says changes, and announces its state and offer to
  a screen reader, not its age.

- A page on a served mirror has a branch and tag selector: a compact button under the
  navigation header names the served ref, and opening it lists the mirror’s branches,
  the default first, or its tags, newest first, with a filter box.
  Choosing one serves it and reloads the view on the same file or folder when the new
  revision has it, or at the root otherwise.
  The list comes from the new `GET /api/source/refs?kind=branch|tag&q=&limit=`, which
  reads the mirror alone, never the network: `q` is a case-insensitive name fragment,
  `limit` is clamped to 1–1000 (default 100), and `total` and `truncated` say how many
  matched. A tag is listed when it names a commit, directly or as an annotated tag of
  one; a tag of a tree, a blob, or another tag is not, on any Git version, and still
  pins by name. `POST /api/source/pin` also takes the page’s address as `"view"` and
  answers `view_href`, where that page goes on the new revision.
  The address is checked before the switch: one that is not percent-encoded ASCII is
  refused with nothing changed, and a query or fragment is dropped.

- On a served mirror, each file bar of a diff offers the changed file at either side of
  the change, as GitHub’s View file does, for a commit’s diff and for a pull request’s
  Files changed. **View file** opens the new side; **View at parent** (a commit’s diff)
  or **View at base** (Files changed, where the base is the merge base) opens the old
  side. A deleted file has only its old side, an added file only its new side, and a
  renamed file opens its old path at the old side.
  Only a regular file’s side is offered: a submodule has no file to show, and a symbolic
  link would open its target rather than the link text the diff shows.
  A side at the commit the page shows is a link to the file’s `/view/` address, so a new
  tab, a copied link, and back and forward work as for any link.
  A side at another commit is a button that switches the served pin to that commit with
  `POST /api/source/pin` and opens the file there; its tooltip names the commit, and a
  switch the server does not make, such as a commit the mirror lacks, is said under the
  file bar while the page stays as it was.
  There is no address for a file at a commit the server does not serve, so such a side
  has no link to copy or open in a new tab.
  A name that is not UTF-8 is addressed by its bytes.
  A diff in a served folder, and a patch file’s diff, have no such control: a folder has
  no file at a commit to open, only its working tree’s. The first diff on a pinned page
  requests `/plugin-static/diff/diff-view-file.js`, which decides the View file
  controls; a folder’s diff does not.

- `POST /api/source/pin` with `{"oid": …}` keeps the ref when the commit is its tip.
  A commit pinned by ID had no ref.
  It is now served under the ref the server last served, or the served pull request’s
  `refs/pull/<n>/head`, when it is that ref’s tip in the mirror, so going to another
  commit and back by ID, as View file does, ends on the branch or the pull request
  again: the selector names it and freshness follows it.
  A commit ID that is the tip of the ref already served answers `changed: false`. Any
  other commit pinned by ID still has no ref.

- Back and forward onto a page whose commit the server no longer serves now land on the
  commit it does serve.
  A browser brings a page back from its back/forward cache or its HTTP cache without
  asking the server, so after a pin switch (the selector’s, the freshness row’s, View
  file’s) Back showed a page naming the commit served before, with “Could not load
  files” and every data request refused as `pin_changed` until a reload.
  On such a landing the page now asks `/api/source/status` once and reloads itself, at
  most once, when another commit is served.
  A landing with nothing switched is untouched: it stays in the back/forward cache and
  keeps its scroll position.
  A page that stayed open while another tab switched still gets the reload offer rather
  than a reload.

- The Git panel no longer rebuilds a different history under the rows on screen when the
  refs its walk was fingerprinted by moved, as a refresh, a pin switched in another tab,
  or a commit in a served checkout does.
  It keeps the rows, stops paging, and says “History changed since this list loaded”
  with a Reload history action.
  An expired history session still rebuilds silently, because nothing changed.

- A timed-out or cancelled acquisition kills Git’s whole process group, including the
  helpers it forks, rather than only the `git` process.
  Git built by a distribution that backports the security fixes without raising the
  upstream version is still refused below the acquisition floor.

- A classified `file://` source can be fetched into an isolated worktree-free staging
  store using Git’s pack transport (`git fetch`, not `clone --local` hardlinks).
  The fetch is a full clone, every object reachable from the origin’s branches and tags,
  so a published store never needs its origin again.
  An origin that is itself a partial clone missing objects is refused with a message
  that says so. A later acquire of the same `file://` source publishes that staging entry
  into `repository-stores` and a source alias as the visibility commit, or reuses a
  store already published for that identity.
  The default branch is read only from the origin’s own `HEAD`, and an acquire whose
  fetched default branch does not resolve to the observed `HEAD` commit is refused
  before publication. Acquisition runs Git without any inherited `GIT_*` variable, so an
  ambient `GIT_ALLOW_PROTOCOL` or `GIT_DEFAULT_REF_FORMAT` cannot widen the protocol
  policy or change the published store’s ref format.
  It also stops repository discovery at its own staging directory, so a repository that
  encloses the application home, such as a dotfiles checkout, does not lend its
  `url.*.insteadOf` or other local configuration.
  A staging entry whose liveness lock is free is swept on the next cache open.
  Nothing deletes a published store: one that an interrupted acquisition left without
  its alias is reused by the next acquisition of that source.
  Read routes do not sweep.
  A cache that an earlier v0.12 development build wrote is not migrated: every `file://`
  mode refuses it with one message, without a traceback or a path, saying to move the
  cache directory aside or set `METABROWSER_CACHE_DIR` to a different directory.
  A `file://` acquire that the Git version floor refuses does not create the application
  home, including when that path already exists as an empty directory; a cache hit still
  reuses a published store without fetching, including against an application home the
  process cannot write.
  That hit does not open the cache or require the Git floor.
  A miss against that home fails instead of fetching.
  A future layout is still refused before any write.
  A successful acquire or cache hit may record `last_opened_at` on the source; a
  read-only home, full disk, or contended lock drops that write and still returns the
  published alias.

Content trust:

- Markdown from an untrusted source renders inert.
  With active content off — every served mirror, where a fork’s author controls the
  head’s Markdown, and a folder served with `--untrusted` — a document’s KPress render
  reaches the page only as an allowlist of plain markup, on the server and again in the
  page: paragraphs, headings, emphasis, code, quotes, lists, tables, details, links, and
  images inside the served tree, with no class, `name`, `data-*`, style, or event
  attribute, no `id` the document wrote, and no SVG, MathML, media, stylesheet, frame,
  form, or script. KPress kept such markup in its sanitized mode, so a README could load
  a stylesheet or images from anywhere, make the page load KPress’s video script and a
  YouTube frame, cover the page with the application’s own dialog styling, reach its
  document-wide handlers, or clobber a global.
  Repository images and relative links keep working inside the pin; an outside image
  becomes a link; code blocks show without highlighting; and no KPress script loads.
  Headings get the anchors github.com gives them, `user-content-` and the GitHub slug of
  the heading’s text, numbered on repeats, made by the allowlist and never taken from
  the document; a `#name` link becomes `#user-content-name`, and a GitHub address’s
  `#name` scrolls to that heading.
  The page draws the table of contents from KPress’s entries and runs it itself.
  `GET /api/kpress/render` answers such a render marked `inert`, with only stylesheets
  in its assets, KPress’s table of contents taken out of the HTML, `toc` saying whether
  KPress drew one, and `model.headings` pointing at the anchors.
  Trusted folders render as before.
  The pull-request page uses the same allowlist, now in core
  (`src/metabrowser/inert_html.py`, `static/inert-html.js`). The Markdown plugin has
  three more files for it, which `metab --plugin markdown` lists among its assets:
  `inert-render.js`, `inert-toc.js`, and `place-rendered.js`, which places a render and
  imports the other two on the first inert one.

- One more module is requested on every Markdown view, with nothing visible changing on
  a folder: `/plugin-static/markdown/place-rendered.js`, for the reason above.

- The comparison adapter resolves a revision with
  `git rev-parse --verify --end-of-options <rev>^{commit}`, so a revision that begins
  with `-` is an argument and not an option.
  A revision that names a commit resolves as before.

- With active content off the application page carries a Content-Security-Policy:
  scripts run only from the application’s `/static/` and `/plugin-static/` paths and the
  shell’s inline scripts by a per-response nonce, never from the browsed tree’s `/raw`
  files; stylesheets, fonts, images, requests, and the Markdown worker load from this
  server alone; the page frames nothing and nothing may frame it
  (`X-Frame-Options: DENY`); and no plugins, `<base>`, or form submission.
  `/raw` refuses a browsed file requested as a script, stylesheet, worker, or worklet,
  and sends JavaScript and CSS as `text/plain`. See SECURITY.md.
  The help for `--untrusted` and `--no-active-content` now says that they render
  Markdown inert and apply this policy, not only that `/raw` loses `allow-scripts`.

- **Changed for a folder on disk:** `--untrusted` and `--no-active-content`, and their
  `METAB_UNTRUSTED=1` and `METAB_ACTIVE_CONTENT=0` forms, now apply both entries above
  to a served folder, not only to an acquired source.
  In 0.11 they dropped `allow-scripts` from the `/raw` sandbox and omitted the HTML
  Preview tab, and Markdown rendered as it does in a trusted folder.
  Such a folder’s Markdown now renders inert, so code blocks lose their highlighting, an
  outside image becomes a link, and Obsidian wiki links and embeds show as plain text;
  and its page carries the Content-Security-Policy.
  It keeps KPress’s card and the reader’s measure, on the one inert path a mirrored
  file’s Markdown and a pull request’s text also take.
  A folder served with neither flag renders as before.

- In an inert render, a query alone and root-relative `/api`, `/_debug`, and `/raw`
  references lose their address, as does any link or image past the link enhancer’s
  limit; images resolve before the page loads them; and Obsidian wiki links and embeds
  show as plain text.

- The application writes no inline event handlers: the file header’s print button, the
  structured view’s copy button, an agent log’s event toggle, and the partial-content
  notice’s Load more use delegated listeners.
  A partial-content notice’s Load more runs only an action registered by name, only from
  the button the notice built: the shell’s text loader by default.
  `partialNoticeHtml`’s `action` string no longer becomes an inline handler; a view that
  continues its own content passes `action: null` and wires its own listener.

- The application’s document-wide handlers act only on controls the page created.
  A trusted folder’s Markdown keeps class, `id`, and `data-*`, so a document could write
  `data-mb-copy="text"` with its own `data-mb-copy-text` and replace the clipboard on a
  click, or spell an address crumb (`data-nav-dir`, `data-nav-file`), the print button,
  or a Load more button.
  The copy, Load more, crumb, parent-folder, and print handlers now require
  `data-mb-owner` with a value drawn when the page loads, which a document written
  earlier cannot carry, and the tooltip ignores a rendered document’s `data-tip-text`.
  The header’s print button no longer has an `id` (`print-view-btn`), so a label naming
  it could not click it with its mark; SECURITY.md lists what the mark does not cover.

- The warning that a `.env` or `.env.local` file’s names were ignored shows those names
  and the file’s path as visible escapes on one line.
  A browsed repository could otherwise colour or erase that line, or add a line of its
  own, with a name holding escape sequences or a line break.

Content source:

- The server now has one active repository subject per process.
  An attached local folder is `AttachedFilesystemSubject`. File, raw, tree, container,
  and event routes read through its `ContentSource`, and inventory open goes through
  `InventoryCoordinator.open_subject`. A Git pin is accepted there without opening a
  filesystem walker; Git routes own the complete-at-once index.
  `resolve_path` and `served_root` stay filesystem-only; a non-filesystem subject raises
  `UnsupportedSourceCapabilityError`. Recency, ignore, watcher, activity, and mutation
  each have a typed capability gate.
  Filesystem browsing is unchanged.
  A `GitRevisionSubject` can pin a full-OID tree over a worktree-free store: `GitPath`
  is a lossless byte-segment identity, `GitTreeSource` lists NUL-framed trees and reads
  size-gated blobs through exclusive `cat-file --batch-command` actors, and missing or
  oversized objects fail before an unbounded body read.
  `open_revision` pins a commit in a published store without a lock or a ref of its own:
  nothing runs `gc`, `prune`, or `repack` on a store, so a commit in it stays readable.
  Two processes can read different OIDs in one store, and a pin opens from a home the
  process cannot write.
  Batch `cat-file` actors are pooled per store, at most four in one process.
  `/api/git/repo`, refs, summary, log, and commit detail honor a `GitRevisionSubject`
  through `GitLocation` (a worktree path or a `RepositoryStoreTarget` plus pinned OID).
  Discovery reports a detached HEAD at that OID and never a cache path; the default
  history walk is the pin, not the store’s ambient HEAD. `/api/tree`, `/api/file`, and
  `/raw` honor `GitPath` wire identities on that subject: tree listings carry mode,
  kind, oid, symlink, gitlink, and `cat-file` blob sizes (trees and gitlinks stay
  unsized; no mtime or ignore); recency returns `unsupported_for_subject`; `min_size`
  filters blobs that have a size; blob reads are size-gated through the shared cat-file
  pool. `/api/plugin/diff/comparison` honors that pin through `GitLocation`: `HEAD` is
  the pinned object id, not the store’s ambient HEAD, and the document names Git object
  facts rather than a cache path.
  `GitDiffSource.content` on that pin reads the blob through the shared cat-file pool
  and the same size gate.
  `/api/kpress/render` reads the blob by `GitPath` and uses the object id as the render
  cache key instead of a filesystem mtime.
  A patch-file container inner is a `GitPath` `g1-` prefix plus a host inner path;
  `/api/file` returns that envelope, and the diff plugin’s document and children hooks
  read the patch blob through the shared cat-file pool.
  `/api/plugin/binary/chunk` reads a bounded window of one Git blob by `GitPath` and
  uses the object id as the cache key instead of a filesystem mtime.
  Git blobs classify by extension, basename, sniffed adapter, and bounded JSON, YAML,
  and Markdown-frontmatter mappings parsed from blob bytes (`classify_identity`).
  `path_glob` stays filesystem-only.
  `/api/plugin/structured/parsed` reads the blob by `GitPath` and uses the object id as
  the cache key instead of a filesystem mtime.
  Its `size` on a pin is the blob’s length; on a folder it is the file’s size on disk,
  as in 0.11.0. Neither is capped at the parse limit.
  `/api/file` for a Git `.jsonl` blob is a parsed JSONL envelope; adapter sniffing
  claims `agent-log` when the bytes match Claude, Gemini, or Pi.
  `/api/plugin/agent-log/charts` reads that blob by `GitPath`. `/api/rollup` on a pin
  answers from recursive blob names and sizes, omits mtime, and treats ignore as absent
  so unignored equals total.
  A missing blob size is `object_unavailable` rather than a partial sum.
  `/api/catalog` on a pin lists those blob names as Quick File rows (`p` GitPath wire,
  `e` display suffix, `n` display basename) and is complete at once; a truncated tree is
  an empty truncated snapshot rather than a partial list.
  `/api/index/progress`, `/api/index/meta`, and `/api/capabilities` report that same
  complete-at-once index without a watcher or invented mtime; events stay off.
  `/api/tree` carries whole-tree `extensions`, `canonical_extensions`, `type_families`,
  and `type_presets` rows (`[key, tracked, 0]`), `tally_cache_status`, and a `summary`
  (`files`, `size`, ignored 0/0) from that index so the type filter, truncation banner,
  and nav header counts do not wait on a filesystem walker.
  Incomplete blob sizes omit `summary` rather than inventing 0. `types` and `min_size`
  keep ancestor trees of matching blobs and emit subtree `filtered` totals; empty filter
  dirs are omitted. Git listings, catalog rows, and type filters use the same bounded
  compound-tail logical extension as filesystem inventory (`bundle.min.js` is
  `.min.js`), so a basename that merely ends in `md` is not a `.md` match.
  `include_ignored=0` on a pin is a no-op, because ignore is absent and unignored equals
  total; the SPA hides Show ignored.
  `/api/tree` `depth` nests SPA children the way filesystem listings do (default 2) and
  emits a lazy sentinel past the cap; `depth=0` returns chrome without a listing.
  The SPA hides Modified within: recency still has no honest mtime and remains
  `unsupported_for_subject`. Git SPA file nodes emit `ext` as that compound-tail
  extension; `logical_ext` is only the inner extension of a compressed name
  (`events.jsonl.gz` is `ext=.jsonl.gz` and `logical_ext=.jsonl`). Git `/api/file` blob
  envelopes include that same `ext` so plugin-sdk `langForPath` and `ctx.ext` do not
  fall back to a GitPath wire; they omit compressed identity because blobs are stored
  bytes with no gzip smudge.
  Git `/api/file` markdown envelopes include parsed YAML `frontmatter` and
  `frontmatter_error` the way filesystem envelopes do; KPress on a pin uses that parse
  rather than an empty mapping.
  Git text envelopes use the same first-window and highlight bound as filesystem
  listings (`bytes_read`, `content_preview_limit`, `content_max_preview_limit`,
  `highlight_disabled`) so Load more and `fetchText` can continue a truncated pin.
  `/api/file`, `/raw`, KPress, and plugin sidekicks follow in-tree relative symlink
  blobs to the target object; the requested GitPath stays the route identity.
  Kind checks (JSONL, structured, patch) use the leaf path.
  Listings still show the symlink.
  A Git image blob is SPA `image` chrome (`ext` from the compound tail, preview view, no
  inline content); `/raw` serves the stored bytes and the image plugin uses the display
  name as `alt`. Newline and invalid-UTF-8 GitPath names stay lossless on the wire;
  display chrome replaces C0 and undecodable bytes with U+FFFD. Absolute, dangling, and
  cyclic targets 404. `/api/stream` still returns `unsupported_for_subject` rather than
  the lifespan filesystem inventory.
  A Git LFS pointer blob is the stored pointer bytes, with no smudge filter.
  A blob the tree names but the store lacks is `object_unavailable` and does not contact
  the remote. `/view/` on a Git pin accepts a `GitPath` wire, optionally plus a
  patch-file container inner, and refuses a filesystem spelling; missing Git objects
  remain valid shell destinations.
  `/api/tree` on that pin keeps Git-native `entries` and also projects a SPA `tree`
  array (`dir` / `file` / `symlink`, `GitPath` wires, depth-bounded nested `children`
  with a lazy sentinel past the cap) with `cat-file` blob sizes on files and symlinks
  and recursive blob `total_files` / `total_size` on directories, without mtime or
  ignore facts. Gitlinks project as files, not directories.
  A Git tree `/api/file` envelope is SPA `folder` chrome (`git_kind` stays `tree`) with
  recursive blob `total_files` / `total_size` and no mtime or ignore.
  Markdown and wiki links on that pin encode authored segments as `GitPath` wires; the
  known-file catalog uses the tree node’s display `name` as the basename, and KPress
  `source_path` is the wire rather than a display path.
  A Git tree folder with a complete blob-size tally mounts Overview and treemap.
  A direct-child README blob sets `readme_path` to its GitPath wire.
  File Overview mounts when `dir` carries `total_size`. SPA path chrome and copy-path
  decode GitPath wires to display names; navigation identities stay wires.
  Omitted Git mtime still leaves age chrome empty rather than pulsing as a
  still-finalizing inventory walk.
  Blob listings carry `cat-file` info sizes so `min_size` can filter; trees and gitlinks
  stay unsized. Recursive `ls-tree -r` tallies fill directory `total_files` /
  `total_size` and the Git `/api/rollup` tree.
  Inventory open and archive containers are not switched yet.

- The content-trust profile applies to a Git pin.
  A pin runs under the untrusted profile on `--show` and `--api` as it does when it is
  served, and `GET /api/capabilities` on a pin carries the resolved block,
  `active_content: false` and `mutations: false`, so Preview is withdrawn there too.
  `--untrusted` and `--no-active-content` are accepted on a pin and change nothing;
  `--allow-edits` is refused.

- `/api/tree` on a Git pin nests at most 20,000 nodes below the listed directory.
  Direct children are always listed; a directory whose children no longer fit is the
  same lazy sentinel the depth cap emits.
  Whole-tree tallies, filter totals, index status, rollup, and the catalog are derived
  once per pin instead of on every request.

- Git failures on a pinned tree answer with a typed JSON envelope instead of a bare 500:
  `git_timeout` is 504, a tree the store lacks is `object_unavailable` 404 naming the
  missing object, and any other Git failure is `git_failed` 500. No envelope carries Git
  output, so none carries a local path.

- Every request-path read of a published store (tree listing, history, commit detail,
  diff) runs under one store-read policy: isolated configuration, no lazy fetch, and the
  15-second request deadline instead of the 15-minute acquisition deadline.
  A store target read without a named policy gets the same policy, and whole-tree blob
  sizes are read in chunks that each get the batch deadline.

Large pull requests:

- PR refresh prepares and retains the immutable comparison manifest, so opening Files
  changed on a fresh server can reuse it.
  The GitHub comparison route remains scoped to the PR’s published store, and missing or
  invalid cache entries heal on demand.

- `diff/comparison` no longer recomputes a comparison on every request.
  The patch is limited to the files being hydrated, and the manifest is computed once,
  in one Git run. On a store, a request naming two commit IDs keeps its manifest and
  answer in memory, sends an `ETag` naming the build and the store, and answers
  `If-None-Match` with 304; with `&build=` naming this build and `&store=` naming this
  store, which the page gets as `METABROWSER_SETTINGS.STORE_TAG`, it is also
  `immutable`, so a browser’s Back makes no request, and one store’s kept answer never
  stands for another’s or for a folder’s on the same origin.
  Its documents are unchanged, and a folder’s comparison keeps nothing and sends neither
  header. A store’s reads see none of the reader’s attributes files (`HOME`,
  `XDG_CONFIG_HOME` and the system file), so every reader gets the same answer, and no
  commit’s `.gitattributes`: Git 2.43 reads a bare repository’s from its default branch,
  so on that Git a store’s comparison of two fixed commits changed with a fetch that
  moved `HEAD`, and 2.50 reads none; a store read now names the store’s empty tree as
  its attributes source, and the same two commits answer the same bytes on every Git
  Metabrowser admits. A store’s own `info/attributes` is the one attributes input a store
  read honors; it is in the store’s token and in the key an answer is kept under, so an
  edit to it moves every address and is answered afresh by a running server.
  A folder’s comparison keeps honoring its working tree’s `.gitattributes`, its
  `.git/info/attributes`, and the reader’s own attributes files and configuration, as
  `git diff` in that folder does.

- A pull request’s Conversation prepares the initial Changes comparison when the browser
  is idle. Opening Changes reuses that payload when ready; nearby deferred patches still
  load as needed. A pull request’s page no longer fetches the repository’s file catalog
  until its search palette opens or the reader leaves for a file.

- A comparison’s 8 MiB bound applies per file, and only to the files a request asked
  for. One file past it says it is too large to show, a file that would take a request
  past it loads when the reader reaches it, and neither costs the rest of the
  comparison. A file past 8 MiB of the whole patch could not be loaded at all before.

- Deferred diff files use the shared delayed spinner while loading.
  Failed loads and truncated results have notices, in pull-request and commit
  comparisons alike.

- A pull request’s record refreshes with its five parts in flight together instead of
  one after another, and serving one with no record says “reading pull request N” after
  half a second, on the cadence of a clone’s progress, instead of saying nothing.

- A deferred file reserves an estimate of its height.
  The diff asks for one file at a time, prioritizing an explicit jump before visible and
  nearby files, and renders at most one per frame.
  What is at the top of the pane stays there as files fill in.
  This holds in a commit’s diff in a served folder as well.

Fixes:

- A commit at a shallow repository’s boundary is no longer shown as if it were a root
  commit. Git grafts such a commit into a root, so its diff was taken against the empty
  tree and every file read as added, with no warning, in the commit view, `--diff`, and
  `/api/plugin/diff/comparison?revision=`, on a served shallow checkout and on a mirror
  borrowing from one alike.
  The comparison now answers a typed refusal, `parent_unavailable`, that says the parent
  is beyond the history here, and `/api/git/commit/<id>` reports that commit’s `stats`
  as `null` counts with no files, which the panel shows as `?`. A real root commit is
  unchanged. `/api/git/log` still lists the commit with no parents, as Git’s own log does
  on a shallow clone; the status route says the history is shallow.

- A pull request or a `.patch` file that deletes an empty file now shows its changes.
  Git writes no hunks for that, nor for a deleted binary file, and the parser could not
  model the section, emptied the whole document, and left the comparison route answering
  `404 "file 'f1' not found in the produced diff"`, so such a pull request had no Files
  changed. A section that still cannot be modeled now keeps its row and is named in
  `resolved.warnings`, which the diff view shows above the files, and the rest of the
  comparison is kept. A section with no hunks whose path is quoted or holds ` b/` is read
  from its `diff --git` line rather than dropped.

- A file whose name Git quotes with `\a`, `\b`, `\f`, `\r` or `\v` now loads: the parser
  undid only `\n`, `\t`, `\"` and `\\`, so such a file was left out of every comparison
  and `.patch` file with a warning.
  A name that begins or ends with a space now loads alone from a comparison, where
  `file=` was stripped before it was matched.
  A tree entry Git refuses as a pathspec, such as `..` from a source that runs no fsck,
  no longer fails the whole page: the comparison runs unrestricted for it.

- A comparison’s patch runs are pinned to Git’s own `a/` and `b/` prefixes and to its
  internal diff, so a folder’s `diff.noprefix`, `diff.mnemonicPrefix` and
  `diff.external` no longer reach the parser, where `diff.noprefix` left a mode-only
  change unnamed and failed.
  `metab --diff` prints a document’s warnings above its files in text form, as the page
  shows them. A Git failure behind `diff/comparison` answers “git diff failed” or “git
  diff timed out” and logs the command; the body no longer spells every path asked for.

- A diff’s “N of M files loaded” note counts a file that could not be loaded apart from
  the loaded ones, a file that leaves the viewport after its answer arrived is rendered
  rather than asked for again, and one file’s render failing no longer stops the files
  after it from loading.
  A file whose render fails after the server answered says so where its lines would be
  and is counted the same way; before, it showed nothing and counted as loaded.

- `metab --diff` on a comparison whose whole patch is past 8 MiB answers every file,
  each file past what one run hydrates asked for alone, as the page does once a reader
  has reached every file; a file too large for one patch is listed as `too_large`, and
  `--diff-check` refuses such a comparison by name.
  Before, it answered `diff error: file 'fN' not found in the produced diff`.

- A diff draws the lines of the files on its first screen, and one screen more, when it
  opens, and each later file that came with it when the reader reaches it, from what the
  page already has, so nothing more is asked of the server.
  Every file’s bar is there at once and holds its own height, a file the reader is
  looking at stays where it is as others fill in, and a file looks the same once drawn.
  Before, a diff drew every file it was sent in one task the page waited on, at load, on
  Back, and on opening Files changed: on a 1,031-file pull request that was 114,609 page
  nodes and about 1.1 s, and it is now 23,451 nodes and a longest task of 114 to 330 ms,
  with the first line 1.4x to 2.0x sooner, measured in Chrome under load.
  A commit’s diff in a served folder and a `.patch` file’s view are the same view and
  draw the same way; a diff that fits on its first two screens is drawn whole at once,
  as before. The browser’s find in page now finds a line only in a file that has been
  drawn, as on GitHub; it still finds every file by its path, and going to the file
  draws its lines.

- Pull request messages follow the active system font when converting the reading-width
  preference to a text measure.
  Ordinary document widths are unchanged.

- A `.env` or `.env.local` that cannot be read as text no longer stops `metab` with a
  traceback in every mode.
  It is skipped with a warning naming the file, so a repository whose `.env` is not
  UTF-8 can still be browsed.

- A `.env` or `.env.local` can no longer hold `metab` before it starts.
  A FIFO, or a link to one or to a piped stdin, blocked the command, and a large file
  could take minutes to parse.
  One that is not a regular file or is larger than 64 KB is now skipped with a warning
  naming the file, and python-dotenv’s warning about a line it cannot parse is printed
  once for a file rather than once a line.
  **A value’s `${VAR}` is no longer expanded:** `METABROWSER_LOG_LEVEL=${MY_LEVEL}` now
  sets that literal text, which falls back to `INFO`, where 0.11.0 expanded it.
  Expansion is what made the parse quadratic in the file’s lines, and neither name a
  dotenv file may set needs it.

- `metab --api <route> --format json` or `--format yaml` prints the envelope alone, so
  stdout parses; a body that is not JSON is one string, and a refresh that waits prints
  only the status it ended with.
  An explicit format used to print the `api:` and `status:` lines above the envelope
  too. Without `--format`, the output is unchanged.

- Choosing with the keyboard works past the first key press.
  In Files / Bytes and Split / Unified, an arrow key changed the choice and left focus
  nowhere, so the next key did nothing.
  Focus now stays on the chosen segment.

- Controls that offer a choice answer every state the same way.
  An unselected segment of Files / Bytes or Split / Unified now raises the hover fill,
  as other chips and the menu’s segments do, and a theme or reading-font segment and a
  tab (Overview, Document, Files) show the shared focus ring under the keyboard.
  A selected theme or font segment showed no focus at all, and a tab the browser’s own.
  A commit diff’s fold controls show that focus ring too, where they showed the
  browser’s own. Nothing else on a plain-folder page changes at rest, apart from the next
  entry.

- The note that a folder’s file list is incomplete, in a folder over the file limit, is
  now the app’s warning notice, as other notes about partial content are: a
  warning-colored border on the ordinary surface, in place of the sidebar fill and
  bottom rule.

- The filter drawer’s toggle, a diff’s copy button, and a structured view’s copy button
  no longer show the browser’s tooltip beside the app’s. The drawer’s tooltip now
  follows its state, the structured view’s button has an accessible name, and Overview’s
  Show ignored has the tooltip it was written with.

- A diff in a narrow pane no longer hides its additions.
  Split needs 44 ems of width, and below that its right column was off-screen behind a
  sideways scroll, so an added line read as a blank gap.
  Such a diff now draws Unified, in a pull request’s Files changed and in a commit’s
  diff in a served folder alike, and goes back when there is room.
  The layout control shows what is drawn, and **Split** says why it is not selected.
  The remembered choice is not touched, and choosing **Split** in a narrow pane still
  draws it. A wide pane draws what it did.
  A pane opening within 20 px of the limit counts as narrow, because the pane’s
  scrollbar may not have arrived, so a reader sees one layout from the first paint.

- A served folder holding a filename with a backslash, which POSIX allows, no longer
  fails its whole index: the index progress route errored and the tree answered HTTP
  500\. The inventory now escapes the backslash as `%5C`, as it escapes a literal `%` as
  `%25`, so the file lists, opens, and has a `/view/` URL (`/view/a%5Cb.txt`); the tree
  shows its real name.
  A literal backslash in a `/view/` URL is refused, and Windows, where a backslash is a
  separator, is unchanged.

- In a trusted served folder, a Markdown link to a file whose POSIX name holds a
  backslash now opens it.
  Markdown writes the backslash escaped (`[notes](a\b.md)` links to `a%5Cb.md`, as on
  GitHub), and the link resolver and the published-route adapter now spell it `%5C`, as
  the inventory does, instead of refusing the link.
  In a Git pin such a link is still refused, and a literal backslash in a link’s
  address, which a browser reads as a separator, still is everywhere; under the
  untrusted profile the inert allowlist drops an escaped backslash from any reference.
  Wiki links refuse a backslash as before.

- `/api/plugin/structured/parsed` no longer answers with a path on the host.
  For a JSON or YAML file it could not open, such as one without read permission, 0.11.0
  answered 200 with
  `parse_error: "PermissionError: [Errno 13] Permission denied: '<the file's absolute path>'"`.
  It now answers 404 `content_unavailable` and names the served path.

- `/api/plugin/diff/document` and `/api/plugin/diff/children` no longer answer with a
  path on the host either.
  For a file they could not open, such as a patch without read permission, 0.11.0
  answered the degraded `plugin_error` envelope with
  `detail: "PermissionError: [Errno 13] Permission denied: '<the file's absolute path>'"`
  and logged a traceback.
  They now answer 404 `diff_document` or `diff_children` and name the served path.

- A compressed patch is read as the patch it holds.
  `change.patch.gz` is the `diff` kind, but 0.11.0 parsed its compressed bytes:
  `/api/plugin/diff/document` answered that it recognized no diff, and
  `/api/plugin/diff/children` and a virtual child `change.patch.gz/<path>` answered 404.
  The three now read the patch the file holds.
  A compressed file whose stream cannot be decoded within the first 8 MiB of decoded
  content, which is as far as they read, answers the same 404 as a file that cannot be
  opened. Damage past that is not reached: they answer the patch they read, marked
  truncated, as they do for an undamaged patch that long.
  `/api/file` shows a damaged file as bytes when the damage is in the first 512 KiB it
  reads. Damage past that is not seen there: an 8.5 MB patch whose gzip is cut at 80%
  still says `kind: diff`, and the Diff view shows “This file is not available.”, where
  0.11.0 showed an empty change set, as it did for every `.patch.gz`.

- A byte limit set below zero gives a typed, empty answer on every value.
  This applies to `STRUCTURED_PARSE_MAX_BYTES`, `METABROWSER_BINARY_PREVIEW_BYTES`,
  `METABROWSER_BINARY_PREVIEW_MAX_BYTES`, and
  `METABROWSER_BINARY_PREVIEW_MAX_CHUNK_BYTES`. 0.11.0 answered by accident of
  arithmetic: at -1 the binary route returned an empty chunk, at -2 it read the rest of
  the file with no bound, and at -3 or lower it answered the degraded `plugin_error`
  envelope; a compressed file answered `plugin_error` or a parse error that quoted the
  reader’s own bound check.
  Now a negative structured limit answers `truncated` for every file, a negative chunk
  size answers an empty chunk and says whether bytes remain, and a negative offset
  ceiling answers 404. Zero is unchanged for the binary settings and for a structured
  file that is not compressed, apart from a file that cannot be opened.
  At `STRUCTURED_PARSE_MAX_BYTES=0` a compressed structured file no longer answers that
  parse error, and answers as it does at any limit too small for it: `truncated` when
  the start of its stream decodes, whatever damage follows, a decompression parse error
  when it fails before that, and what an empty file answers when it holds nothing.
  A file that cannot be opened answers 404 `content_unavailable` at zero too, where
  0.11.0 answered `truncated` for an uncompressed one larger than the limit, without
  opening it.

- Load more on a large text file in a pin advances its notice and continues the text.
  A pin’s later window reported its own length as `bytes_read`, where the filesystem
  reports the cursor past the window, so after Load more the notice kept reading
  “Showing 2.0 MB of 15.2 MB” and the next Load more read from 2.0 MB again, repeating
  text. `/api/file` on a pin now reports the cursor, as a served folder does.

- In a pane too narrow for the Contents rail, the table-of-contents toggle now stays at
  the pane’s trailing edge as the document scrolls, so the drawer opens from any depth.
  It used to scroll away with the document, in a trusted folder and a mirror alike,
  because the scrolling preview pane was also the box its fixed position pinned to.
  The pane now scrolls inside a non-scrolling frame that holds the drawer, its toggle,
  and its backdrop, as KPress’s embedding contract asks.

- A tree row replaced during the tooltip’s 300 ms delay, as when its folder re-renders,
  no longer puts a tooltip at the window’s top-left corner until the next hover.
  The tooltip does not appear when its anchor has left the document, and one still up
  for another row is put away.

- A folder the inventory leaves out says why it has no totals.
  `/view/.github/` and a symbolic link to a folder keep their page and README, but File
  Overview said “Could not load file types.”
  and the header’s tally stayed pending forever.
  File Overview now says, for example, “Metabrowser does not index hidden folders, so
  this one has no file totals.”, and the header shows no tally.
  `/api/file` still answers 200 with the folder envelope, which gains `dir.not_indexed`
  (`hidden` or `symlink`) on such a folder and is unchanged on every other.

- File Overview and Treemap no longer keep a loading skeleton when the rollup cannot
  supply one. A failed or refused request, or an index that finished without the folder,
  now stops the totals’ skeleton and the Treemap’s, which says “Treemap unavailable.”;
  changing Files or Bytes or Show ignored after a failure keeps the failure’s message
  instead of bringing the skeleton back; and a refresh that fails while nothing has been
  counted says so and offers Retry where the request can be retried.
  A scan that is still running keeps its skeletons, and an answer that it is running
  brings them back after a failure.

- A JSONL log’s event rows answer the keyboard.
  Each row’s header is now a button with a tab stop and an expanded state, and Enter or
  Space opens and closes it as a click does.
  A keyboard could not reach a row in 0.11.0 either, and moving the rows off inline
  handlers in this release had also removed the clickable node the accessibility tree
  showed. A click on a row opens it as it did, and now also focuses it.

- Back or Forward onto a `/commit/` entry shows the commit.
  With a file opened in-page over a commit, Back changed the address and left the file
  showing, because the Git panel restored a commit only when the page loaded.

- A `/commit/` address with a short commit ID, or a ref name with no slash in it, now
  says it needs the full lowercase ID, in place of “Could not load this commit.”
  `/api/git/commit/<rev>` still refuses such a revision with 400, and its answer now
  carries the `revision_not_full` code.

- File Overview’s type distribution says which population it counts, in a caption such
  as “Share of Files (536 files)” or “Share of Total (8,533 files)”. The percentages
  match the Total row while Show ignored is on and the Files row while it is off, which
  a reader could otherwise tell only by comparing the numbers of two tables.
  The caption follows Show ignored and the measure, and is the table’s accessible
  caption.

- A tree that reaches the 500,000-file cap now says so.
  The file list shows “File list incomplete.”, File Overview says its summary is
  partial, and Treemap draws the indexed files under “Index capped at 500,000 files”;
  before, it stayed on its loading skeleton and nothing mentioned the cap.
  `/api/rollup` answered `index_status: "idle"` and `truncated: false` for such an
  index, and `/api/tree` and `/api/recent` answered `tally_cache_status: "idle"`, as
  0.11.0 did. They now answer `truncated`, as `/api/index/progress` and `--walk` already
  did.

- Switching between the Files and Git tabs no longer carries one list’s scroll offset
  into the other: the two share one scroller, and each now keeps its own place in it,
  where 0.11.0 carried the offset of the list last shown into the other.

## 0.11.0

Content trust:

- **A `.env` or `.env.local` file now contributes only `METABROWSER_LOG_LEVEL` and
  `METABROWSER_REQUEST_LOG`.** Every other name is read from the process environment or
  not at all.

  This closes arbitrary code execution through a browsed repository’s `.env`. The chain
  walks up from the working directory, so `cd cloned-repo && metab .` reaches that
  repository’s own file and the loader cannot tell it apart from one you wrote — and the
  environment decides which program runs.
  `BROWSER` is honored by the standard library’s browser launcher, which `metab` calls
  by default; `GIT_EXTERNAL_DIFF` is executed by the `git diff` the diff views spawn.
  Neither `--untrusted` nor any other flag helped, because the browser opens before any
  content is rendered.

  The two names that remain are the two whose values cannot do anything but what the
  knob means: one is checked against the known level names, the other is an equality
  test. That is the membership rule — a name belongs only if no value can make the
  program do something else.

  **If you keep configuration in a `.env`, move it to the environment.** Nothing else is
  read from a file any more, including the rendering budgets
  (`METABROWSER_HIGHLIGHT_MAX_BYTES` and the other `*_MAX_BYTES` names,
  `STRUCTURED_PARSE_MAX_BYTES`, `STRUCTURED_CACHE_SIZE`, `METABROWSER_SLOW_SERVER_MS`),
  `METABROWSER_PLUGINS_DIRS`, `METABROWSER_ALLOWED_HOSTS`, `METABROWSER_DEBUG`,
  `METABROWSER_INVENTORY_PROVIDER`, `METABROWSER_GCP_PROJECT`, and `HOME` — so
  `metab ~/notes` expands `~` from the process environment even when a `.env` names a
  different one. Metabrowser logs a warning naming any of its own variables it ignored,
  so a file that stops taking effect says so.

- `/raw` responses are sandboxed unconditionally.
  Every branch, including gzip passthrough, SVG, HTML, and error bodies, sends
  `Content-Security-Policy: sandbox allow-scripts allow-popups allow-forms allow-downloads`
  and `X-Content-Type-Options: nosniff`. Direct `/raw` links to HTML or SVG no longer
  execute with the application’s privileges.
  Nested iframes and framesets still load: the policy does not include
  `frame-ancestors`.

- `/api` routes require same-origin proof.
  The server accepts `Sec-Fetch-Site: same-origin`, `Sec-Fetch-Site: none` (a typed URL
  or a bookmark, which no document initiated), or a matching `Origin`; it refuses
  `Origin: null` and foreign origins, and still serves `curl` and `metab --api` (neither
  header). State-changing methods require `Content-Type: application/json`, so a
  cross-site form POST cannot reach `POST /api/kpress/export`. The guard derives the
  route the same way the router does, so it holds under an ASGI prefix mount as well as
  at the root.

- `GET /raw/{path}` serves the same bytes as `GET /raw?path=…`, so relative stylesheets,
  images, and sibling links in a browsed HTML file resolve under `/raw/`. The query form
  stays; it is the public API the image renderer uses.
  Both shapes share one resolver and the same sandbox headers.

- `--untrusted` (`METAB_UNTRUSTED=1`) is the conservative content-trust profile: it
  disables active content and keeps mutations off.
  `--no-active-content` (`METAB_ACTIVE_CONTENT=0`) drops `allow-scripts` from the `/raw`
  sandbox; it does not downgrade bodies to `text/plain`. `--allow-edits`
  (`METAB_ALLOW_EDITS=1`) publishes `mutations: true`; no write route consumes that flag
  yet. Individual flags override the profile.
  The resolved block is on `GET /api/capabilities` and
  `window.METABROWSER_SETTINGS.CAPABILITIES`.

- A flag on the command line outranks the environment in both directions: `--untrusted`
  stays conservative whatever `METAB_ACTIVE_CONTENT` or `METAB_ALLOW_EDITS` say, and
  only `--untrusted --allow-edits` lifts it.
  The `METAB_*` capability variables and `METABROWSER_ALLOWED_HOSTS` are read from the
  process environment only, so `cd cloned-repo && metab --untrusted .` cannot be talked
  out of the sandbox by that repository’s own `.env`. They are outside the dotenv
  allowlist described above, along with every other name the loader does not list.

- `.html` and `.htm` files are the `html` kind, with a sandboxed Preview tab and a
  Source tab. A 4 KiB sniff (doctype or `<html>` / `<head>` / `<body>` / `<frameset>`)
  chooses the default tab only.
  Preview uses path-shaped `/raw/{path}` and an iframe sandbox of
  `allow-scripts allow-popups allow-forms allow-downloads` with
  `referrerpolicy="no-referrer"` — never `allow-same-origin` or `allow-top-navigation`.
  `--untrusted` and `--no-active-content` omit Preview.

- Preview carries an **Open as full page** link to the same `/raw/{path}` document the
  frame is showing, so a page that wants the whole window gets it.
  It is a plain anchor, so middle-click and modifier-click behave natively, and it opens
  with `rel="noopener noreferrer"`. The tab is contained exactly as the frame is: the
  sandbox rides on the response headers, not on the iframe.

- A path carrying an embedded NUL — `/raw/a%00b`, or the same byte in a `?path=` value —
  is a 404 rather than a 500. No filesystem can hold that name, so it is a missing file
  like any other unresolvable path.

Performance:

- The catalog content identity is hashed one page at a time instead of four
  `digest.update` calls per record.
  At 300,000 rows the step drops from 62 ms to 41 ms.
  The digest is byte-identical — the same bytes in the same order — so nothing
  downstream of it changes.
  Hashing per page rather than per catalog keeps the transient bounded by the page.

## 0.10.0

Plugin SDK:

- The plugin SDK is now 0.6, a breaking change.
  A plugin manifest must declare `sdk_version = "0.6"`; manifests for 0.5 are refused at
  discovery and by `metab --doctor`.

- API paths are escaped inventory identities.
  Plugin readers, activity probes, Markdown links, browser URLs, and filename search now
  handle literal percent signs consistently.
  See [plugin path identity](docs/plugin-sdk-reference.md#path-identity) for the
  conversion helpers.

- `mb.builtins.markdown.analyzeGraph()` is removed with no replacement in this release.
  It parsed Markdown separately from KPress and could disagree with the rendered
  document; a future graph surface will be a server route backed by KPress’s own link
  analysis.

- `fileCatalog.snapshot()` now includes `truncated`, which is true when the inventory
  walk finished at its file cap.
  `complete` still means every file under the root is listed, and the two are never both
  true. A plugin waiting for a final catalog should stop on either flag.
  See [Data and Navigation](docs/plugin-sdk-reference.md#data-and-navigation).

Markdown fixes:

- An embedded note no longer times out before it starts loading.
  The 5-second transclusion allowance used to start when the first embed in a document
  resolved and was shared by every later embed, so a note whose link resolved after the
  file index finished could show “The embedded note timed out.”
  without being fetched.
  Each embed now has its own allowance from the moment it starts loading; the document,
  depth, source-size, and cycle limits remain shared.

- Wiki links in a task-list item followed by an ordinary link now convert.
  In `- [ ] Review [[Meeting Notes]] per [spec](https://example.com)`, the checkbox’s
  `[` was paired with the later link’s `](`, so the wiki link was left as literal text.
  Brackets now pair the way CommonMark pairs them, so checkboxes, shortcut references,
  and unmatched brackets no longer hide the wiki links that follow them.
  As in CommonMark, brackets that contain a link are plain text rather than a link, so
  the wiki links beside that inner link convert.

- Markdown links no longer say “Resolving link” forever in a tree larger than the
  inventory file cap. When the walk stopped at the cap, the file catalog never reached a
  final state, so basename wiki links, note embeds, and rooted extensionless links such
  as `/guide/` stayed pending, and every live file change re-ran their resolution.
  A capped walk is now a final catalog state: links that exact paths resolve still work,
  a wiki link with several indexed matches is reported as ambiguous, and links that need
  the unindexed files are disabled with the `catalog-truncated` reason in their title.
  Later changes do not re-run them unless a later walk completes, which resolves them.
  File search now says indexing stopped at the file limit instead of “Scanning
  continues.”

Features:

- J and K move down and up in the file tree (Files and Recent) and the Git history, as
  the arrow keys do. They repeat and open the row they land on, and Help lists them
  beside `↓` and `↑` for the file tree.
  They still type in text fields, do nothing with Shift, Ctrl, Alt, or Meta, and are not
  first-item or last-item shortcuts.
  Quick File, filter menus, and the folder treemap keep their current keys.

Inventory engine:

- Index progress requests that arrive while file-type tallies compute on a large tree
  answer sooner: about 40-70 ms on a 300,000-file tree, against 60-150 ms in 0.9.1. The
  tally pass and the activity tracker’s periodic scan of the index now pause every few
  milliseconds instead of holding the server until they finish.

- The directory tree’s first rows no longer wait for a scan of the whole repository.
  Metabrowser used to walk every visible directory looking for nested `.gitignore` files
  before indexing could start, so on a large repository the top-level tree appeared only
  after 10-30 s. Each directory’s `.gitignore` is now read the first time a path inside
  it is checked, and the first rows appear as soon as the root is listed.
  Nested `.gitignore` files now follow git’s rules: a pattern without a slash applies at
  any depth below its directory, an anchored pattern such as `/*` applies within that
  directory, a negation re-includes a path its parent file ignored, and nothing inside
  an ignored directory is re-included.

- Filesystem inventory now crosses one pluggable, provider-neutral contract.
  The current Python implementation remains the only shipped provider and preserves the
  existing routes and envelope shapes; the path identity change is documented below.
  Its module is named `python_inventory.py` to make ownership explicit before the fdu
  provider is added. Its public handle now exposes only the five provider operations;
  retained indexes, walking, watching, and projection helpers live behind that façade.
  Lifecycle state now distinguishes an open idle `ready` handle from one with a live
  filesystem observer.

- The shared provider conformance registry now covers coherent checkpoints, version
  pins, lossless paging, change resume and gap resets, verified refresh, lifecycle and
  session stability, and joined close against every registered backend.
  Rollup and navigation projections carry their named typed payloads instead of generic
  object mappings.

- Complete tree responses and initial browser snapshots now follow every bounded page at
  one engine version and sparse-overlay boundary.
  A connection is attached only after that snapshot, and changes already represented by
  it are suppressed, so a reconnect cannot apply an older ring-buffer delta after newer
  state. Page work is independently bounded from the much larger discovery file budget,
  and a bundled provider read has its own aggregate query bound.

- The inventory scope now applies its exact hidden-name allowlist to both walking and
  watching, distinguishes the regular-file budget from query row bounds, validates
  canonical relative paths, and reports an incompletely submitted watcher batch as a
  stale watcher gap instead of silently continuing.
  A required aggregate-repair failure likewise marks discovery failed instead of
  advertising incomplete rollups as done.
  Inert cache, traversal, symlink-following, and filesystem-boundary configuration
  fields are removed; fixed traversal and symlink semantics remain part of the contract.

- Root-summary polling now reuses the Python provider’s last coherent navigation read
  while discovery advances.
  Cache hits return that read’s original version and state and report zero entries
  visited; they never label older tallies as facts from the current engine version.

- Quick File catalog validators and retained bodies are checked with a constant-work
  provider checkpoint before catalog records are read.
  A cache miss scans the bounded Python inventory once, and catalog record flattening
  and JSON materialization stay off the request event loop.
  Catalog decorations are joined only for the activity tracker, the one consumer that
  reads them.

- Coordinator shutdown is joinable after cancellation, and stale concurrent refreshes
  cannot overwrite newer filesystem facts.
  Refreshes reject symlink ancestors under the same scope as the boot walk.
  Paginated reads retain a sparse overlay snapshot while allowing unrelated host updates
  and provider reads to proceed.

- Recent queries skip unused directory topology construction and compute their extension
  filter once. They return compact validated file records without building unused full
  entries or host decorations, and visit shared ignored ancestors only once.
  Inventory metadata counts the served root consistently with earlier releases, and
  JSON/YAML walk output honors the configured inventory provider.

- Generic JSONL views load their shared agent-log renderer through the SDK when opened.
  They no longer depend on another file kind having loaded first, and disposing a view
  cancels its pending mount.

- Filesystem changes invalidate affected lazy folder caches and stale in-flight reads.
  Already-mounted collapsed folders receive new rows, and reopening edited files
  revalidates cached previews, including deep files represented by ancestor updates.
  A superseded same-path response can no longer overwrite the newer selection’s cached
  payload or validator, and a path that changes from a file into a directory evicts its
  obsolete file payload instead of reviving it on the next open.
  Revalidation markers remain generation-owned until a response settles, so another
  same-path open cannot bypass an in-flight dirty cache and a newer filesystem event
  cannot be cleared by an older request.
  A fresh response without a validator also retires the previous validator.

- Inventory rollups now detect a concurrent topology change and retry from one coherent
  snapshot instead of mixing pre-change aggregates with post-change children.
  This prevents intermittent `/api/rollup` failures when filesystem discovery and
  summary reads overlap under free-threaded Python.
  The provider read boundary owns the retry, so one collision runs one optimistic
  attempt and one snapshot fallback and reports the discarded attempt in its work and
  timing metrics. CI now includes CPython 3.14’s free-threaded build so the shared-state
  discipline remains enforced.

- The filesystem observer is installed before initial discovery begins and stops
  cooperatively before its worker is joined.
  This closes the startup observation gap and prevents a `watchfiles` PyO3 borrow panic
  during free-threaded CLI teardown.
  Repeated shutdown requests continue joining the same Rust-backed consumer until it has
  finalized, including when the discovery budget and provider close race.
  HTTP readiness probes also close each response before its connection, eliminating
  unraisable response-finalizer errors on the same interpreter.

- Discovery-completion refreshes reconcile the standing keyed tree instead of replacing
  the complete Files region, preserving one whole-tree paint while partial inventory
  converges to its final rows.
  The startup walker also uses a timer-backed cooperative yield so provider reads can
  acquire the GIL promptly while discovery is active.

- Quick File catalog completion now also follows the lightweight index-progress poll.
  If bounded stream backpressure replaces a slow browser connection and drops the
  terminal capability event, the catalog performs one coalesced authoritative refetch
  instead of remaining incomplete until the reconnect backoff expires.
  Failed and idle providers remain incomplete; only a completed or capped walk can
  trigger that repair.

- Filesystem changes no longer emit an unconsumed `projection.invalidate` event for
  every changed path before emitting the authoritative `fs.change` batch.
  The duplicate per-path stream flooded bounded browser queues during discovery; the
  existing filesystem batch already invalidates file previews, directory projections,
  and SDK rollup watches from the same changed paths.

- The browser shell builds its two versioned KPress font URLs from locked distribution
  metadata without importing the document-rendering runtime.
  This keeps the font URLs identical while removing the renderer import from the cold
  HTML response and preserving the lazy boundary for CLI and API-only commands.

CLI and validation:

- Recent navigation filtering now applies age, type, filename, size, and ignored-file
  constraints through the provider before ranking and the response cap.
  The browser clusters complete matching leaves and never infers folder membership from
  descendants currently mounted in the DOM, so collapsed folders no longer disappear
  while the panel reports their files.
  The bounded live model now repairs itself after deep catalog changes, reconnects,
  expiry, and capped-page changes whose prior match is absent from the retained top N.
  While that repair is pending, its tally falls back to the retained-page lower bound;
  event bursts coalesce without retaining an unbounded operation log or starting one
  full provider scan per event.
  Deep file-to-directory and file-to-symlink replacements now preserve their prior-type
  transition through the inventory boundary, remove the exact Quick File candidate, and
  prune the bounded Recent overlay to a safe lower-bound tally before the same coalesced
  repair; routine directory aggregates remain absent from the catalog event and exact
  invalidations never scan descendants.
  The retained base now carries its committed request identity, so filesystem or expiry
  callbacks scheduled after a window or filter replacement cannot repaint the previous
  selection while the authoritative response is still loading or after it fails; a
  same-selection background repair still preserves and updates its owned rows.
  A nonempty API golden and a composed browserless navigation session pin the route,
  counts, clustering, bounded expansion, and repair decisions together.

- Quick File bulk snapshots remain cooperatively bounded when the inventory provider’s
  Unicode code-point order differs from the browser’s UTF-16 order.
  The browser stages naturally ordered runs and merges them within the existing work
  budget instead of repeatedly inserting near the front of a growing array; an
  adversarial 200,000-path browserless session pins the array work each slice may do.

- An authoritative inventory snapshot, including the one sent after a reconnect or a
  stream resync, retires only the Files rows it no longer contains and patches the rest
  in place, so expanded folders keep their loaded children.
  One production-module golden covers replacement, invalidation, and file-to-folder
  transitions without a browser.

- CLI parity now defines checked evidence for declared user-visible functional aspects
  as well as routes, kinds, and models.
  Data behavior must run through `metab`, browser-owned interaction behavior must have
  an executable production-module golden session, and only paint or platform behavior
  may be explicitly exempt.
  The first registry rows cover the release-critical Recent and Markdown compositions;
  migration of unchanged legacy UI behavior is tracked separately rather than presented
  as complete coverage.

- Image previews now use a manifest-owned, on-demand renderer and stylesheet through the
  shell’s generic preview compositor.
  Its browserless golden crosses asset resolution, registry lookup, mounting,
  replacement, cancellation, disposal, and accessible error handling in the exact
  production modules; the shell no longer carries a separate image rendering branch.

- Rendered Markdown keeps primary-document TOC links as fragments while preserving
  Metabrowser’s delegated navigation target, so KPress can bind headings and highlight
  the current section again.
  Embedded Markdown instead receives source-aware `/view/` fragment links, so Copy Link,
  modified clicks, and new tabs resolve against the embedded document.
  A scoped, frame-coalesced observer fallback preserves scrollspy in runtimes without
  `IntersectionObserver`, including long documents, and a browserless golden pins
  selection, the installed KPress expand-all control, native-runtime preservation, and
  disposal.

- Catalog-derived Markdown link results now reconcile through one root-scoped scheduler
  shared by the primary document and nested transclusions.
  Provisional exact hits and misses are reconsidered until the first complete immutable
  catalog revision, without mixing revisions or repeating work per nested mount.
  Ambiguities retain their exact candidate count with a deterministic 20-path preview;
  large basename and suffix lookups yield cooperatively, and replacement or disposal
  cancels queued work and releases the snapshot-owned index.
  A document with more links, media, and wiki references than one render enhances shows
  a diagnostic instead of leaving the rest unexplained.

- Obsidian wiki preprocessing and transclusion selection now run in one lazy Markdown
  Worker shared by every rendered document on the page, its nested transclusions, and
  folder README panels, instead of a Worker constructed and terminated per document.
  The worker client owns FIFO dispatch, per-request cancellation, fatal protocol errors,
  and disposal; the Worker ends with the last mounted document, a fatally failed Worker
  is replaced on the next request, and ordinary non-Markdown views never fetch the
  worker assets. Preprocessing uses source-wide monotone scans with deterministic work
  counters, and a transformed source that would exceed the KPress request limit is
  rejected atomically with an explicit diagnostic instead of returning a partial
  rewrite. If the worker cannot run, the document still renders from its authored source
  and reports that wiki processing was skipped.

- Inline and block code in KPress-backed documents now share one quiet solid border and
  square-by-default radius, while inline code uses compact padding.
  Explicit rules apply this to the pinned KPress 0.3.5 renderer; prose blockquotes and
  unrelated document surfaces keep their independent treatment.

- Rendered documents default to a **Max text width** of 102 characters.

- On-demand scripts validate their declared global before the loader retains or
  announces them. Partial and concurrent failures clear only the unsatisfied source
  latch, so the first retry resumes at the failed script without re-evaluating already
  successful modules.

- KPress render and export JSON bodies are streamed under fixed byte limits and parsed
  off the request event loop.
  Invalid UTF-8 and malformed JSON return structured 400 responses, oversized requests
  return 413, and export fields require their documented JSON types instead of coercing
  values or raising an internal error.

- `metab` gains two data modes that reach the server without a browser or a listening
  port. `--api <route>` issues any registered `/api/` route through the real application
  and prints the normalized envelope, in JSON or YAML, with `--data` for routes that
  take a POST body and a nonzero exit status when the route answers outside 2xx.
  `--show <path>` reports the four layers behind one selection: the route it resolves
  to, the kind it classifies as, the views it offers, and a summary of its model.
  It accepts browser addresses as well as paths, including `/view/<container>/<inner>`,
  `/commit/<rev>`, and `/commit/<rev>/<inner>`. Native and decoded browser paths are
  converted to the inventory identity before the API request, then converted back before
  route formatting, so literal-percent names and percent-looking siblings remain
  distinct. POSIX bytes that are not UTF-8 now retain their `%XX` route spelling through
  direct shell loads and `--show`, and a native command-line argument is rendered
  through the printable inventory identity rather than raising on its surrogateescaped
  byte. Slash-bearing Git refs are encoded as one revision segment and decoded without
  allowing slash, backslash, or NUL inside the selected inner path.
  See the [command-line guide](docs/reference-cli.md).
  The bundled `metabrowser` agent skill now points agents at both modes for reading view
  data without a browser.

- Every registered route the browser consumes and every built-in kind is reachable from
  `metab` and pinned by a golden transcript.
  `devtools/check_parity.py` fails the build when a route loses executable CLI evidence
  or a kind is absent from golden console output.
  Browser-owned file-selection, incremental-source, chart-request, and chart-lifecycle
  state machines now run the complete production modules in deterministic command-line
  sessions pinned by golden output.
  The table and the streaming exemptions are in
  [Views, Models, and Routes](docs/project/architecture/arch-views-models-routes.md).

Fixes:

- The preview pane shows a loading indicator while a file or folder loads, including the
  served folder’s first view, instead of “Select a file to preview.”
  That prompt now appears only when nothing is selected.
  Switching between the Files and Git tabs no longer abandons a selection that is still
  loading, and the shown file’s **Load more** keeps working after a tab switch.
  An empty folder opens to its Overview, which says it has no files to summarize.

- When the Metabrowser server has stopped, selecting a file or folder, in the tree or in
  Quick File, now says “Metabrowser is not reachable” and how to start it again, instead
  of “Could not open this file” with “Failed to fetch.”
  This includes a server that stops while a large file is still arriving.
  When the server is running again, the page retries that selection on its own, and
  Quick File clears the connection message.
  Missing files and other server errors keep their existing messages.

- Opening a file or folder again after it failed to load, from the tree or Quick File,
  now loads it again instead of leaving the error on screen.
  The same applies to a file a Git commit view has replaced.

- Text of two sizes on one line now sits on one baseline: a file tree row’s name, age,
  and size; a Git history row’s subject, author, and age; the file and folder header’s
  path, size, and summary; and a diff file bar’s path and its mode or binary note.
  The smaller text used to ride up to a pixel higher than the larger, by an amount that
  changed with zoom.

- Metabrowser installed into a virtual environment inside a Git repository, such as a
  project’s own `.venv/`, now reports its installed version.
  Since 0.7.0, `metab --version` and the `metab` server’s startup line, and since 0.7.1
  the version line in the browser menu, annotated such an install with the enclosing
  repository’s commit and uncommitted state, for example
  `metab 0.9.1 (+153 commits, 8d111f4a)` or `[dev build: …]`, even when that directory
  was gitignored. The annotation now appears only when Metabrowser runs from its own
  checkout’s tracked `src/metabrowser/`, as in an editable install; a copy committed
  into another project is not annotated either.
  In a checkout, reading that state no longer rewrites Git’s index under its lock, and a
  tag or path that is not UTF-8 no longer stops `metab` from starting.

Known limitations:

- Indexing a very large directory that holds hundreds of files per directory is slower
  than in 0.9.1. Metabrowser now delivers rows to the page while it walks, instead of
  finishing the walk and then drawing.
  On a repository-shaped tree that is a large win at every size measured: the first row
  appears in about a fifth of the time and the whole tree indexes in under half.
  On a flat tree of a few hundred thousand files in a few thousand directories, where
  that per-file delivery has no reader to benefit, the full index takes roughly 1.6x as
  long, the Quick File catalog request goes from well under a second to around two and a
  half, and the first row takes about a fifth longer to appear.
  Interaction latency and correctness are unchanged on both shapes.

## 0.9.1

Fixes:

- Inactive plugin tabs now mount their own renderer when first opened.
  The lazy callbacks shared one function-scoped binding, so every tab after the default
  invoked the last view’s renderer and left the selected panel blank.

- Folder file-type rollups accept the schema-4 registry identity shipped by the server
  and compare its complete schema, revision, and fingerprint with the browser runtime.
  The stale schema-3 check made every real folder overview fail before rendering.

## 0.9.0

File-type identity:

- The file tree takes its icon and colour from the rollup registry, so a family looks
  like itself everywhere it appears.
  There were two taxonomies: a hand-maintained table of sixteen matchers in `app.js`
  resolving to nine `ft-*` classes, and the registry’s 56 families each with a declared
  hue. Nothing kept them in step and they had drifted in both directions at once — `.js`
  and `.jsx` were one family in the registry and two different shapes in the tree, three
  of the four JavaScript extensions had no colour at all, while `.json`, `.toml` and
  `.yaml` were three families painted as one.
  The rows disagreed with the distribution bars beside them, from the same data.

- The registry declares an icon per group, which a family may override.
  That is the rule the old table already stated — the icon is the major type, the colour
  is the subtype — now enforced by where the data lives rather than by hand, which is
  what keeps 56 families down to six shapes plus a few deliberate exceptions.
  Icon names are checked against the shipped set, so a typo fails `make verify` instead
  of rendering a blank row.

- `FILE_TYPE_REGISTRY_SCHEMA` is `file-type-registry-v4`. Classification is not
  reimplemented for the tree: `MetabrowserFileTypeTaxonomy` already resolves compound
  extensions and family-to-group fallback, and a second implementation of that is the
  defect being removed.
  `window.MetabrowserFileTypes` keeps `classFor` and `iconFor` and gains `styleFor` and
  `familyFor`; `iconFor` now returns `style` beside `svg` and `cls`, because a family’s
  colour cannot travel in a class name when there are 56 of them.

Features:

- Rendered documents now read at a width the reader chooses, in characters, through
  **Max text width** in the Metabrowser menu (default 105). The setting is expressed in
  characters rather than pixels because that is the decision a reader has, and it is
  converted using each reading face’s measured average glyph advance — so switching
  between the serif and sans reading fonts holds the same characters per line rather
  than the same pixel width.
  The choice persists like the theme and font settings, and is applied before first
  paint so the column never renders at one width and reflows to another.

- Git history pages now come from a bounded server session that advances one ordered Git
  walk on demand and replays visited pages by indexed seek.
  Opaque page cursors replace progressively expensive skip offsets; ref movement,
  expiry, eviction, and storage exhaustion remain explicit recovery states rather than
  appearing as the end of history.

- The Git panel now stores decoded history pages in a bounded LRU and mounts only a
  fixed-height row window with measured overscan.
  Versioned server checkpoints make evicted pages independently replayable without
  retaining expanded rows or a complete ordinal map.
  Continuous paging reaches Git’s real end instead of stopping after 500 commits;
  spacers preserve logical scroll geometry, and long histories rebase before the browser
  height clamp while keeping selection and logical focus independent of row mounting.

- The Git tab opens with a header tally — the total commits in the panel’s scope and the
  age of the repository’s first commit, e.g. `142 commits begun 1mo ago`, the age value
  carrying the shared age hue and numerals exactly as commit rows do — styled like the
  file tree’s summary row and loaded the same way: off the render path, after the first
  page of history paints.

Fixes:

- The folder Overview’s README now renders at the same text width as the same file
  opened on its own, and follows the **Max text width** setting.
  The Overview sized its card from `--kpress-measure`, a token KPress declares on
  `:root` from a stylesheet loaded after the app’s, so host CSS read KPress’s default
  instead of the reader’s setting; the card geometry had also been written against
  KPress’s pre-0.3.4 column, which capped at the measure rather than the measure plus
  its inset. Both now derive from `--doc-measure`, the app’s own reading width.

- Loading states no longer announce themselves in words.
  The Git panel said “Loading history…” on first open, and pending tooltip cells, the
  recent-files list, and the byte preview each had a sentence of their own.
  Where the layout is known before the data, these now draw it as neutral blocks
  carrying the navigation tally’s slow pulse; the spinner is reserved for waits whose
  shape is genuinely unknown, and screen readers still get a name.
  Skeletons hold steady instead of pulsing under `prefers-reduced-motion`.

- Scrolling deep into Git history no longer nudges the view by a row.
  The virtualized window measures from the first history row, but the panel was handing
  it the shared scroller’s offset, which also includes the header tally above the graph.
  Row mounting absorbed the difference, so the visible symptom was confined to the
  jumps: a scroll position rewritten at a segment boundary, and restoring a commit from
  its URL or arrow-keying past the mounted range, each landing one row off target.

- A history row can no longer render with an invisible commit message.
  The subject used to absorb all of a row’s flex shrinkage and could collapse to zero
  width — most often on merge rows, whose converging lanes widen the graph gutter —
  reading as a commit with no message.
  The subject now keeps a readable floor and ref chips clip beyond it.

- The commit page’s abbreviated revision no longer reads larger than the author, age,
  and stat text beside it: monospace at body size renders optically larger than the sans
  text, so the hash now sits one step down the size ramp.

- A Git history page at the route’s maximum `limit` no longer fails with HTTP 500. The
  measured parser budget now scales with the requested page size instead of holding
  every page to the default page’s fixed budget.

- Keeping a repository’s history open in three or more tabs no longer makes the tabs
  evict each other’s live Git walks and thrash through expired-session recovery.
  The concurrent-walk bound now matches the eight-session registry bound.

- Recovering an idle-expired history session replays a bounded prefix — at most the
  page-cache depth — instead of one request per 250 rows back to the prior position, and
  a recovery interrupted by further ref movement no longer recurses without a depth
  bound.

- Scrolling back to a distant, previously visited part of a long history now replays
  each needed page in one request.
  The panel retains every visited page’s replay cursor, so reaching page 2,000 no longer
  steps through 2,000 intermediate requests whose results were evicted unseen.

- Leaving the Git panel restores the shared tree scroller’s focusability instead of
  leaving a stray `tabindex` on a node other panels keep using.

- One Ctrl-C stops the server, at any point in its life, and reports exit 130. It prints
  `Stopping Metabrowser.` so the press is visibly registered rather than reading as a
  hang, and it does not wait on in-flight requests: this is a local, single-user
  browser, and a reader who asks it to stop should not queue behind an open stream.
  A repeat press while the process exits used to land on Python’s default handler and
  print an `Exception ignored on threading shutdown` traceback, or kill the process
  outright for exit `-2`; it now stops the same way as the first.

  The press is no longer swallowed during startup.
  Serving brings up a filesystem watcher and worker threads, and the handler covering
  the interrupt was installed only around the server’s own run loop — so a Ctrl-C
  arriving before that, which on a large tree is the seconds spent walking the
  directory, either hit Python’s default path and blocked in interpreter shutdown
  joining those threads, or was discarded outright.
  Measured on a 150k-file tree, a press four tenths of a second after launch left the
  process alive and still serving.
  The handler now goes up at the top of serve mode, before the first thread starts.

  This extends the 0.8.0 interrupt work from startup and filesystem scans to the running
  server, and supersedes its note that a second Ctrl-C stays a forced exit.

- Serving a directory that is not a Git repository no longer repeats
  `git rev-parse --show-toplevel exited 128` every few seconds, and opening the Git tab
  no longer logs one line per history ref that does not resolve.
  These are questions the browser asks git by exit code, so they are DEBUG detail; git
  failures that are failures still log at WARNING, now including git’s own message.

- The inventory boot walk reports its summary only when the result is worth reading — a
  truncated index, or a walk slow enough to have been noticed.
  `--log-level debug` still shows every completion.

## 0.8.0

Features:

- Diff views now open in Split by default, retain a remembered Unified choice, and apply
  the same bounded syntax highlighting as ordinary Source views.
  Similar replacements emphasize changed words or characters; neighboring wholly changed
  lines join the refined hierarchy only when their contiguous run contains a meaningful
  partial replacement.
  Independent additions, deletions, paragraphs, and files retain the ordinary whole-line
  treatment.

- Large diffs keep collapsed content out of the DOM and materialize expanded rows in
  cancellable batches.
  The browser performance gate rejects hidden rows mounted beneath collapsed folds and
  attributes decode, model, projection, and attachment work separately.

- File and Git navigation retain the prior useful preview at full opacity until the
  selected renderer reaches painted readiness, then install the replacement atomically.
  File navigation joins or cancels matching row-intent prefetches.
  Git navigation keeps at most one pointer-intent comparison, cancels obsolete work,
  hydrates deferred file sections with bounded concurrency, and preserves exact row,
  route, and rendered-view convergence.

- Git history uses the file tree’s one-Tab-stop Arrow-key navigation contract.
  Commit details and pointer tooltips share subject, author, revision, refs, age, exact
  modified/added/deleted file totals, and line totals.
  Details preserve multiline commit descriptions as standard-size sans-serif prose,
  while pointer tooltips remain compact and pointer-only.

- Raw Source tabs highlight every extension backed by the shipped Highlight.js registry.
  Large syntax-known files retain highlighting for the measured prefix and fall back
  uniformly when the loaded content crosses the configured bound.

Fixes:

- File Overview no longer shows a passive “Show ignored” instruction when the selected
  scope contains only ignored files.
  The existing checkbox remains the action.

- Folders discovered while the Files panel is inactive retain their disclosure state
  when the reader returns from a Git comparison during an active inventory scan.

- Commit summaries keep the revision at the standard interface size and place file and
  line totals on dedicated rows with explicit units.

- Full navigation-tally passes yield often enough on slower hosts to preserve the
  deterministic 50 ms event-loop heartbeat guard.

Plugin API:

- A view handle may expose an optional `ready: Promise<void>` for its initial useful
  connected render. The shell waits for it before the atomic retained-navigation handoff;
  existing handles without `ready` retain their behavior.

- `metabrowser.highlightSyntax`, `metabrowser.renderSourceView`,
  `metabrowser.langForExtension`, and `metabrowser.langForPath` expose the shell’s
  bounded syntax and Source rendering contracts to plugins.
  `PLUGIN_SDK_VERSION` remains `0.5`.

Development:

- The performance loop now gates stateful navigation from trusted input through painted
  readiness, audits forced layout, checks blank-frame continuity and exact convergence,
  and fails on deferred-diff request fanout, obsolete successful requests, or multiple
  mounted comparisons.

Validation:

- Five interleaved backend pairs against v0.7.1 return identical ordered rows and
  tallies on an unchanged 148,581-file corpus; first-row, index-completion, and peak-RSS
  ranges overlap.

- All three visible-browser candidate profiles pass every hard correctness and
  responsiveness gate with no Long Task, blocking time, failed fetch, rendered error,
  page exception, or collapsed row mounted beneath a closed fold.
  One LCP tail remains in the record but does not separate the candidate interval from
  v0.7.1 or cross a hard release gate.

## 0.7.1

Fixes:

- Opening the first Git commit in a fresh browser session loads the diff plugin on
  demand before mounting the commit view, while a completed stale request cannot replace
  a newer selection.

- The gear trigger no longer shows a redundant native tooltip over the open menu, and
  the menu reports the exact running build from `metab --version`.

## 0.7.0

Performance and scale:

- Large-directory startup moved built-in plugin assets, search, keyboard Help, and Git
  controls off the eager path.
  Server-carried first rows paint before unrelated assets, while inventory and tally
  work yield in bounded groups.

- The browser performance loop gained reproducible installed-build selection, headed
  Chrome capture, and hard responsiveness, readiness, network, error, and exception
  gates.

Plugin API:

- `PLUGIN_SDK_VERSION` became `0.5` for selected-kind asset loading.
  Browser-console tools moved under `window.metabrowser`, and `/api/tree` separated row
  delivery from tally computation.

## 0.6.0

File-type colors:

- Every file-type family now has its own color, taken from GitHub where GitHub names
  one. There were twelve colors for fifty-six families, handed out by hashing a family
  name to a starting slot and probing forward for a free one, per folder — so CSS and
  Markdown came out nearly the same color, a family’s color depended on which other
  families happened to be visible beside it, and the same language could be two colors
  in two folders.

- The type registry declares a `hue` per family, with the `linguist` language and its
  upstream color recorded beside it.
  Thirty-five families carry GitHub’s hue exactly, including where two of GitHub’s own
  colors are close together; the twenty-one GitHub names no color for take a hue whose
  painted color clears every other family by a perceptual distance, in both themes.
  `devtools/check_file_type_colors.py` holds both rules and runs in `make lint`, and
  reports the collisions it keeps because they are GitHub’s own.

- Lightness and chroma are the theme’s, stated as a narrow band rather than as one pair,
  and a family’s place inside it is its rank among the upstream colors GitHub gave the
  other families. Hue alone could not carry fifty-six families: they average 6.4 degrees
  of spacing, at or under what the eye resolves at a fixed tone, and GitHub’s own colors
  are separated mostly by the two dimensions a fixed tone throws away.
  Html and svelte came out `#dd5230` against `#dd5232`, and ruby and yaml one step apart
  in blue. Taking all three attributes moves the closest pair in the palette from an
  Oklab delta-E of 0.0020 to 0.0156, and pairs too close to tell apart from 41 to 9. The
  band is +-0.06 of lightness, which is the cost side of the trade: a stacked-bar
  segment can now read slightly heavier than a same-size neighbour, where one flat tone
  guaranteed it could not.
  Widening it buys almost nothing, so it stays narrow.
  The server ships finished colors for both themes rather than hues composed in CSS,
  because a browser handed an out-of-gamut `oklch()` clips it — moving hue by as much as
  nine degrees, more than the separation the palette is built on, and because a family’s
  rank is only knowable where the whole registry is in hand.

- Markdown does not take GitHub’s placement.
  GitHub puts it at hue 261.42, inside a run of seven families between Python’s 246.50
  and PHP’s 272.03, where it read as Python’s blue — and Markdown is the family this app
  shows most. It moves to 276.0 and below the lightness band, painting `#4c50ca` against
  Python’s `#0385d6` rather than `#3370e3`. That takes the pair from an Oklab delta-E of
  0.0606 to 0.1348, and Markdown’s distance to its nearest neighbour of any kind from
  0.0149 to 0.0725.

- A family may now declare a deviation: prose recording why it does not paint where its
  upstream colour puts it, and optionally a `lightness_rank` of its own that may sit
  outside the band. `linguist` and `linguist_color` stay, so provenance survives, and a
  deviating family is held to the same perceptual floor a colour chosen from a free gap
  is. A `lightness_rank` without a `deviation` is refused — leaving the band is the one
  change that must never read as a typo.
  `devtools/check_file_type_colors.py` lists the deviations in its report.

- The registry schema version is now `3` and its projection is `file-type-registry-v3`,
  carrying `hue`, `linguist`, and `linguist_color` on each family.
  `linguist_color` is in the projection because it is no longer provenance alone: it is
  what a consumer reads a family’s tone rank off, so a consumer that only had `hue`
  could not reproduce the palette.
  `--mb-distribution-category-1` through `-12`, the `.mb-distribution-slot-*` classes,
  and `DISTRIBUTION_PALETTE_SLOTS` are gone; `.mb-distribution-mark` and
  `METABROWSER_SETTINGS.DISTRIBUTION_COLORS` replace them.
  The File Rollup Format rollup and conformance schemas no longer pin the registry
  schema version, which the format has always said versions independently.

Folder Overview:

- A README reads at the same measure in Overview as it does opened on its own, at every
  breakpoint. Three things were out of step, each enough on its own: Overview’s
  breakpoints were measured against its own host rather than the container KPress names,
  so the two crossed 75rem about 25px apart and the text jumped in between; the wide
  column was the reading measure rather than KPress’s content track, so the prose kept
  insets sized for a track it was no longer in and read at 43rem against 48rem; and the
  narrow inset did not match the article padding it replaced.

- The breakdown’s icon is on the **family** now, one per family and in that family’s
  colour, with its extensions listed bare beneath it.
  It used to be the other way round — an icon on every extension and none on the family
  — and those icons disagreed with each other, because they resolved through a separate
  extension table that knows nothing about families: `.js` matched an entry and `.mjs`,
  `.cjs` and `.jsx` did not.

- Segments of a tally bar are separated by a hairline of the page ground, so two
  families of similar hue read as two rather than as one wide band.
  It is drawn inside the segment rather than as a gap, because the widths are
  percentages that sum to 100 and anything occupying layout would push the last segment
  past the end of the track.

- **`PLUGIN_SDK_VERSION` is `0.4`.** An external plugin must set `sdk_version = "0.4"`
  and update its tooltip call sites: `mb.tooltip.show` takes the anchor element rather
  than a `MouseEvent`, and `mb.tooltip.move` is gone.
  `mb.fileTypes.schemaVersion` and `registryIdentity.schemaVersion` are `3`, and a
  plugin comparing a rollup’s registry identity against them needs no other change.

- Tooltips are placed relative to the element they annotate and hold still once shown.
  They used to follow the pointer, which jitters while you are trying to read one and —
  worse, in a stacked bar or a treemap where the annotated things are adjacent and small
  — says nothing about which one the tooltip is about.
  Moving onto a different element dismisses the old tooltip and opens a new one; moving
  within one changes nothing.
  `mb.tooltip.show` now takes the anchor element and `mb.tooltip.move` is gone.

- Hovering a segment of a tally bar now recedes the rest of the track, so the segment
  the tooltip describes is findable.
  The shared brightness filter was doing the whole job on a track eight pixels tall,
  where it read as nothing happening.

- Treemap puts Files/Bytes and Show ignored in one row above the bars, the way Overview
  does. They used to sit apart — the measure above the tally bars, the gitignore switch
  below them — so two choices about the same numbers were in two places.

- Files and File Breakdown are one **File Overview** section.
  They answer the same question at two resolutions, and splitting them meant collapsing
  or scrolling past the first to reach the second — and, worse, splitting one set of
  controls: the Files/Bytes measure sat in one section and Show ignored in the other, so
  each silently moved the other’s numbers.
  Both now sit together in one control row above both bodies.

- A **Total** row joins Files and Ignored.
  The type distribution counts against the whole directory whenever Show ignored is on,
  so without a Total track none of its percentages corresponded to any bar on screen.
  Now one of the three always does: Total while Show ignored is on, Files while it is
  off.

- Show ignored no longer reorders the tally tracks.
  It used to decide their shared segment order, so toggling it silently rearranged every
  track — including Ignored, whose contents the checkbox has nothing to do with.
  The order now comes from the combined population, and `buildFolderTotalsComposition`
  no longer accepts the flag at all, so the tally rows cannot respond to it.

Navigation and the file header:

- The Metabrowser wordmark moved out of the navigation column and became the title of
  the gear menu, so the gear reads as the product’s menu and the column’s scarcest
  resource — width — goes to the path instead of to a line that never changes.

- The navigation heading shows the folder’s **name**; the main view shows the whole
  address, as one control per component.
  Every segment navigates, including the last: on a file it re-opens what is already
  open, so a run of links has no dead segment in the middle of it.

- A served root under your home directory renders as `~/wrk/project` rather than
  spelling the home directory out in full on every page.
  Display only — the API still reports the absolute root — and it falls through to the
  absolute path where the substitution would be a guess rather than a fact.

- The dimmed root prefix truncates from the **start**, so `…/wrk/github/project` keeps
  the part nearest what you are looking at rather than the part that is identical on
  every page. It reads at the same weight as the rest of the address; grey already says
  “this is context”.

- The two headers either side of the divider are one structure: path row, hairline, tabs
  row, hairline, each row the same height as its opposite number.
  The navigation header had no bottom rule at all, and the rows differed by half a
  pixel, so the line stopped at the divider and picked up again on the other side.

Navigation filters:

- A filtered navigation tree now shows only folders that contain a match, and each
  folder’s count, size, and age are rolled up from the matches inside it.
  Filtering had been a pass over the rows the browser happened to have mounted, so every
  folder whose children had not loaded was kept — and then disappeared the moment
  expanding it proved there was nothing inside.
  `/api/tree` resolves the filter itself (`types`, `recency`, `min_size`,
  `include_ignored`) over the whole index and returns the pruned tree with filtered
  aggregates, plus a `filtered` envelope block carrying the true match count.
  The “N collapsed folders may contain additional matches” note is gone with the problem
  it described.

- Filtering is answerable from a terminal: `metab ROOT --walk --type .md`, `--age`,
  `--min-size`, and `--no-ignored` print which folders survive and what each one rolls
  up to, in every walk output format.
  `metab ROOT --check-api` gained a filtered step.

- A filter can exclude the folder you are standing in — reached from a breadcrumb, a
  link, or a pasted URL — and the tree then has no row to select.
  The panel names it (“docs/project is outside this filter.”) instead of going silently
  unselected. Deliberately a line rather than a pinned row: keeping the selection in a
  filtered tree means refetching as you navigate, and a refetch repaints the panel and
  collapses every folder you had open.

- Navigation rows span the full width of the panel at every depth.
  Indentation moved into the row’s own left padding, so the hover background, the
  selection background, and the accent bar are one constant shape instead of a box that
  narrowed and shifted right with each level of nesting.

Routing:

- Commits are addressable: selecting one in the Git panel puts it at `/commit/<rev>`,
  and opening that URL restores the panel and the commit.
  The browser URL grammar now states the whole rule — one route per address space, with
  a uniform `<container address>/<inner path>` shape after it — so a patch file
  (`/view/changes.patch/src/app.py`) and a commit (`/commit/abc123/src/app.py`) read
  identically. `/compare/<base>..<head>` is specified and not yet built.

Design system:

- Progress is a box, never prose: a diff whose file has not been fetched shows the
  standard delayed spinner and loads itself, instead of stating that it has not loaded.
  Loads that fail — or that overrun their expected time — always reach the console with
  full detail (what was requested, which hook, elapsed milliseconds, the error).

- **One tooltip, and it is Metabrowser’s own.** The navigation heading used to show two
  at once — the app’s, anchored and styled, and the browser’s, from a `title` attribute.
  Every tooltip the app owns now goes through its own pointer-hover controller; keyboard
  focus uses the control’s accessible name and dismisses tooltip presentation.
  `devtools/check_tooltips.py` fails the build on a `title` attribute anywhere the app
  owns the markup, because a rule with no check is how this one was lost.
  `aria-label` is untouched: it is the accessible name, not a tooltip.

- **A hover is drawn on the thing under the pointer, and on nothing else.** Hovering one
  segment of a bar used to dim every other segment, which picks one thing out by
  restyling fifty — and a dimmed neighbour reads as excluded, which a hover is not
  saying. The hovered segment now grows and lifts its own colour, and its neighbours do
  not change. It grows on the axis that carries no data: on a horizontal bar the width is
  the value, so the segment thickens instead, centred on the bar, on a curve that
  overshoots and settles.

- Every expand/collapse now travels with one standard, short motion: bodies animate
  height on the same 150ms the chevrons rotate with — tree folders, patch containers,
  diff file sections, fold expanders, and folder Overview panels alike — and collapsed
  content leaves the tab order.
  Reduced-motion keeps the state change and drops the travel.

- The green/red `+N −N` change stats are always bold, in the diff view and the commit
  view alike.

- Branch and tag chips are their own vocabulary: bold at their small size, square-ish
  corners so a ref never reads as a filter chip; the `HEAD` chip keeps a hairline ring.

- The commit graph is denser: lanes at a 9px pitch with smaller dots, so multi-branch
  history spends its width on subjects, not spacing.

Git history:

- **Metabrowser browses Git history.** Serving a repository root adds a Git panel beside
  the file tree: the commit graph with one lane per line of development, subjects,
  authors, ages, and branch and tag chips on the commits they point at.
  Selecting a commit opens it, and history pages as you reach the end of the loaded
  rows.

- A read-only Git API backs it — `/api/git/repo`, `/api/git/refs`, `/api/git/log`, and
  `/api/git/commit/<revision>`. Nothing in it writes, and every cost is bounded: each
  `git` subprocess has a timeout and an output cap (`GIT_SUBPROCESS_TIMEOUT_S`,
  `GIT_SUBPROCESS_MAX_BYTES`), history is cursor-paged with a bound on how far back a
  cursor may seek (`GIT_LOG_MAX_SKIP`), the panel retains a bounded number of rows
  (`GIT_HISTORY_MAX_ROWS`), and a commit touching more than `GIT_COMMIT_MAX_FILES` files
  reports itself truncated rather than being silently shortened.

- The panel appears only when the served folder is itself a repository root, and every
  other case is a stated answer rather than a broken tab: `git` missing from `PATH`, a
  folder that is not a repository, a repository Git refuses to read, and a discovery
  call that times out are distinct, and an unborn or detached `HEAD` is carried as its
  own state rather than as an error.

Diff rendering:

- Diffs use the same syntax foregrounds and Highlight.js grammars as regular source
  views while their context, addition, and deletion rows keep their own backgrounds.
  Old and new hunk streams are highlighted independently, so deleted text cannot alter
  the lexical state of added text; plain text remains the bounded fallback.
- An always-visible Unified/Split control reprojects the loaded comparison immediately
  and remembers the choice without fetching or highlighting again.
  Split view aligns changed runs by position, preserves side-specific line numbers and
  token state, keeps full-width hunk and fold controls, and scrolls horizontally when
  both practical code-column minimums do not fit.
- Plugin render contexts gain a `revision` field: a surface may ask a registered view
  for a Git comparison rather than a file, which is how the history view mounts the diff
  view. Plugin-visible via the SDK’s `MetabrowserRenderContext` type.
- **Long runs of changed lines fold behind an expander**, so one large rewrite cannot
  bury the changes around it.
  A contiguous run longer than 40 lines shows its first 20 and offers the rest behind a
  control stating exactly how many it holds; folding is per run, not per file, so
  ordinary edits beside a rewrite stay visible.
  Measured on this project’s own 65-file pull request: 42 runs fold and 83% of the
  changed lines start hidden, while most real changes are untouched.
  `DIFF_FOLD_THRESHOLD` sets the bound; 0 disables folding.
- **The Git history view shows real diffs.** Selecting a commit renders its first-parent
  comparison through the diff view — the same renderer, model, and validation a patch
  file uses — instead of a file list alone.
  The commit header keeps only what that view cannot show: files outside the served
  folder, and a statement when a very large commit’s diff is bounded.
- **Patch and diff files expand in the navigation tree.** A `.patch` or `.diff` file
  keeps its own row and views and gains a chevron: expanding lists the files it changes,
  each with its change indicator, and selecting one opens just that file’s diff at its
  own URL (`/view/changes.patch/src/app.py`). Keyboard navigation, filtering, and
  selection work exactly as they do for folders, because disclosure is now a capability
  any row can declare rather than something only directories have.
  Plugins declare it in one manifest line, so archives and pull-request mirrors get the
  same affordance without new tree machinery.
- `.patch` and `.diff` files now open as rendered diffs: a change summary, per-file
  sections with GitHub-style indicators (renames with the old path, mode changes, type
  changes such as file to symlink, binary), and numbered unified hunks.
  Each file sits under a sticky bar: the nav tree’s own chevron, the filename with its
  green/red `+N −N` stat pair right beside it, change notes, and the standard copy-path
  control revealed on hover.
  The bar is a row in the design-system sense — tree-row height, the shared hover color,
  one activation surface (clicking anywhere toggles), a single border when collapsed —
  and these agreements are now test-enforced.
  Sections start expanded, and collapsing keeps the rows mounted.
  Line totals stay exact when a change set contains binaries: binary changes contribute
  no lines (git’s own semantics), so a patch with images no longer shows
  `+? −? (estimated)`, and the change-set summary reads at regular UI size instead of
  small print. Every unavailable state is a labeled explanation rather than an empty box,
  and input that is not a diff says so instead of claiming no changes.
- New `metab --diff SPEC` mode: `BASE..TARGET`, a single revision (compared against its
  first parent), or a `.patch`/`.diff` file.
  `--format json` emits the full change-set document, `--diff-patch PATH` prints one
  file’s hunks, and `--diff-check` applies the change set to the base tree and verifies
  it reproduces the target tree exactly.
- Both are built on File Diff Format v1, a documented change-set model with a JSON
  Schema, a conformance corpus run by the Python and browser implementations alike, and
  an apply oracle that proves a produced document captures everything — verified
  byte-for-byte against git’s own trees, including renames, chmods, symlink type
  changes, binaries, and missing trailing newlines.

Large directories:

- Opening a large folder is now fast regardless of how large it is, and its detail fills
  in while the crawl runs instead of after it.
  Previously a folder Overview showed a loading box for the whole scan — about fifteen
  seconds on a 100,000-file tree — and then filled in at once.
  The counts were already available throughout; the browser discarded them until the
  index reported itself complete.
  A folder now shows what has been counted so far, labeled as still scanning, and
  refines as the crawl proceeds.

- Folder rollups no longer re-read the whole index on every request.
  Per-directory subtree aggregates and the parent/child index are kept up to date as
  entries arrive, so a rollup costs what changed rather than what is stored.
  On a 100,000-file tree with the Overview open, the median rollup fell from 610 ms to
  83 ms and the full scan from 52 s to 16.5 s. Past roughly a quarter-million files the
  old cost exceeded the browser’s own refresh interval, so each response arrived already
  stale and the view could stop converging.

- Expanding a folder in the navigation tree no longer scans the whole index first.
  Expansion now costs what the response contains instead of what the tree holds: on a
  100,000-file tree, expanding a small folder fell from 63 ms to 7 ms, and no longer
  depends on whether a scan is running.

- Several browser tabs open on the same folder no longer each pay for the same answer.
  A folder summary is now revalidated against the index revision, so a tab that already
  holds the current one is told so instead of being sent it again, and tabs that ask at
  the same moment share a single computation.
  On a settled 100,000-file tree, eight tabs cost what one used to.

- The crawl now visits directories in strict level order, so the layers the navigation
  tree shows are complete early.
  On a 100,000-file tree the first two levels are discovered 2 ms and 21 ms into a
  6.4-second walk. The scan previously followed one top-level directory to the bottom
  before looking at its siblings.

- Loading the navigation tree no longer re-counts the whole index every time.
  The counts behind the type and age filters cover every file, so they were rebuilt on
  each request for the root of the tree — 516 ms on a 100,000-file tree, for a 4 KB
  response, paid again by every browser tab.
  They are now computed once per change and reused, which brings that request to 4 ms
  and lets tabs opening together share one count.
  Expanding a folder was already unaffected; this was the request the page makes first.

- The type and age filter counts in the navigation sidebar no longer freeze partway
  through a scan. On a large tree the first page paint can land before the index can
  answer, which rendered a fallback summary row — and the refresh that would replace
  that row was gated on the row it installs, so it never ran again.
  The counts beside it kept updating, which made the stale ones easy to trust: on a
  400,000-file tree the menu offered “past day 198,998” for a tree the server already
  reported as 400,002. Reloading fixed it; nothing else did.

- A folder’s file count can no longer settle on a number that is too high and stay
  there. A folder reads its totals from two places, and while a scan is running both are
  partial, so the one reporting more files is the one further along.
  Once the scan finishes that reasoning stops holding: each source keeps its last
  reading, so if one stopped updating — a delta lost during heavy churn, say — its
  larger stale number won every comparison after that and nothing could displace it.
  Observed on a tree of 400,000 files, where a folder showed 400,019 and kept showing it
  across a reload. A finished count now comes from the server’s own answer rather than
  from whichever number is larger.

Page load:

- Chart.js no longer loads on every document.
  It and its two plugins are 297,531 bytes read by one view — the agent-log charts — and
  parse and evaluate were paid on every page whether or not that view was ever opened.
  They now load the first time a chart is asked for.
  Measured on this repository in Chromium 141, median of five cold loads of
  `/view/README.md`, the load event fell from 853 ms to 411 ms and transferred bytes
  from 823,391 to 732,836. First contentful paint did not move, at 76 ms either way: the
  chain never blocked paint, it competed with the tree render behind it.

- highlight.js, its TOML grammar, and Mustache now load on the first idle callback
  rather than the moment the document parses.
  They were fetched and evaluated in the same window as the first tree fetch, and the
  `load` event stayed open until the whole chain finished.
  Measured on a 100,000-file tree, median of three cold loads: `load` fell from 3,883 ms
  to 750 ms. Time to first tree row did not measurably change.
  A source view still highlights: the libraries arrive during idle and re-enhance what
  is already on screen, so nothing waits for them.

- **Opening a large folder is far faster to become usable.** On a 241,000-file working
  tree, the wait before any row could appear was about twenty seconds and the full scan
  took over four minutes with a browser watching; those are now about two seconds and
  fifty seconds. Three changes compound to get there.

- Loading the ignore rules walked the whole tree a second time before the real scan
  started, descending into vendored, built, and hidden directories to look for
  `.gitignore` files that cannot change any answer.
  It now skips those, and does not rebuild its pattern set on every file it finds.
  On that tree: 21.4 s to 2.2 s, with no change to which files count as ignored —
  checked against the old behavior for all 341,872 visible paths.

- The navigation counts no longer travel in the same response as the folder rows.
  They cost a pass over every file in the index and the rows do not, so a reader was
  waiting for the expensive half to see the cheap one: asking for rows during a scan
  cost about three quarters of a second, now six milliseconds.
  Those requests had also been taking processor time from the scan itself, so the scan
  finishes sooner as well.
  The counts now arrive a moment after the rows rather than holding them up, and while a
  scan runs they may lag it by one pass — the same beat the progress row already tells
  you they are provisional for.

- The file tree appears as soon as the page does, instead of after a round trip.
  The server already knows the top level when it renders the page, so it sends those
  rows with the page. Measured on a 300,000-file synthetic tree, median of three cold
  loads: the first row went from 1,604 ms to 242 ms, the same moment the rest of the
  page appears. The full tree still arrives a moment later and replaces what was shown;
  the difference is that there is something to look at in the meantime.

- Opening a large folder no longer downloads a megabyte of folders you cannot see.
  The browser warms collapsed folders in the background so expanding one is instant, but
  it was picking them in document order rather than by what is on screen — and on a
  large tree every folder it picked was inside a collapsed branch, at least two clicks
  away. Measured on a 300,000-file tree: 32 background requests and 1,566 KB on every
  cold load, now 0 and 517 KB. Expanding a folder still warms exactly the children it
  reveals, so the next click is still instant — measured at no request and 75 ms — and
  scrolling now warms what scrolls into view.

- Warming a folder you just opened no longer waits for the browser to declare itself
  idle. A browser may defer that indefinitely, and when it does, the folder you just
  opened is exactly the one that stays slow.
  Speculative warming — on first load, and while scrolling — still waits for idle, which
  is what idle is for.

- The page shifts much less under you while it loads.
  Two parts of the navigation pane were drawn before they had anything in them and grew
  once they did: the filter row, which the server sends empty for the browser to fill,
  and the counts row above the tree, which appears with the files and gets its numbers a
  moment later. Between them the whole tree slid down 67 pixels on every load and every
  reload; now it slides 23. Both rows hold a line of space from the start, so the filter
  chips appear in place.
  The counts row can still grow once, when its numbers are long enough to wrap onto a
  second line in a narrow pane.

Plugin SDK:

- `metabrowser.ensureAsset(name)` loads a vendored library that the shell keeps off the
  every-page path, and resolves once its globals are present.
  A loaded bundle resolves immediately and simultaneous callers share one load.

- A plugin announces a short hint with `data-tip-text="…"` on any element, which the
  host turns into its own tooltip, and rich content through `mb.tooltip.show` as before.
  A `title` attribute in plugin markup still works — the browser draws it — but it will
  be a second tooltip beside the host’s, which is what the rule above exists to prevent.

- `metabrowser.chart()` now requires the chart bundle:
  `await metabrowser.ensureAsset("chart")` before the first call, or it throws saying
  so. A plugin that renders charts adds that one await; nothing else in the SDK changed.

## 0.5.1

Folder views:

- The README embedded in a folder’s Overview is now main content: its card fills the
  same column as every other panel, with the same left and right edges.
  Three things had pushed it off that column — the panel body was the one body no width
  rule sized, KPress’s article frame reserved space per side for a table-of-contents
  control the Overview turns off, and the wide column was built as the text measure plus
  a gutter per side, so the card floated inside a column the other panels filled.
  The padding between the card’s border and its text is unchanged, and still varies with
  width exactly as it does when the same README is opened as a file.

## 0.5.0

Document navigation and URL scheme:

- Every selected file and folder now has a canonical, reloadable `/view/<path>` URL. A
  URL fragment identifies a location inside the selected document and never the file
  itself, so headings, browser history, new tabs, and copy-link all work from a real
  `href`. The previous `/#<file-path>` hash route is gone; it is not read, rewritten, or
  redirected.

- The bare origin `/` now redirects to `/view/`, and both the CLI startup banner and the
  header **Jump to root** link emit that canonical route.
  Previously the origin was a second spelling of the served root that rendered an empty
  preview pane.

- Standard Markdown links resolve exactly as they do on GitHub, from any nesting depth:
  relative, `./`, `../`, and leading-slash targets, reference-style links, sanitized raw
  HTML anchors, folders, queries, fragments, spaces, Unicode, and literal percent signs.
  Embedded images, audio, and video route through the bounded `/raw` endpoint.
  Missing targets keep an exact URL and fall through to the ordinary not-found state
  rather than being guessed at by basename.

- Obsidian wiki links work without configuration: `[[Note]]`, `[[Folder/Note]]`,
  `[[Note|Label]]`, heading and `#^block` targets, attachments, and media embeds, plus
  bounded whole-note, heading, and block transclusion.
  Ambiguous and missing notes stay visible and keyboard reachable instead of resolving
  by catalog order.

- A link written as an absolute GitHub URL now opens locally when repository identity
  proves it names the working tree currently being served: the origin remote, the
  checked out branch or the exact revision, and the served subdirectory must all match.
  Anything else — another repository, another branch, a stale revision, a
  non-`blob`/`tree` URL — stays an ordinary outbound link.

- In a repository that carries an MkDocs, Docusaurus, or Jekyll config at its root, a
  root-relative link written as a published-site route — `/guide/`, `/docs/setup` — now
  falls back to the source document behind it once exact lookup fails.
  A route that resolves exactly, or a repository with no such config, keeps ordinary
  Markdown behavior.

- Plugins gain `window.metabrowser.fileCatalog` (`snapshot`, `subscribe`),
  `window.metabrowser.repository` (verified GitHub identity for the served tree, or
  `null`), and the bounded source readers `fetchText` and `fetchCompleteText`.
  `mb.builtins.markdown.analyzeGraph()` returns a bounded immutable snapshot of Markdown
  nodes, resolved edges, unresolved destinations, backlinks, and diagnostics.

- Query strings on `/view/` URLs are carried verbatim and never interpreted, so a query
  an author wrote survives resolution unchanged.
  Metabrowser now reserves query keys beginning with `_mb_` for future presentation
  parameters such as a pinned view or line range; every other key belongs to the
  document. Plugin authors should not introduce `_mb_` keys of their own.
  See the browser URL grammar in `docs/metabrowser-architecture.md`.

Keyboard discovery and navigation:

- Press `?` or use the visible Help control to open a concise product description, the
  project link, and the complete shortcut list, all generated from the same binding
  registry that dispatches commands.
- The navigation footer keeps Help and Quick File hints visible above indexing progress.
  The strip names one preferred key per command and stops there — `? Help` and
  `T Quick File`. Tree arrows are the first thing anyone tries unprompted, so they stay
  in Help rather than spending a permanent line; `/` still opens Quick File and is still
  documented there.
- Jump-to-edge in the tree is now `Shift`+`↑` and `Shift`+`↓` as well as Home and End,
  which a Mac laptop keyboard does not have.
- The GitHub link in Help uses the accent color every other link uses, instead of the
  browser’s default blue.
- Every file-tree row is now reachable and operable from the keyboard.
  The tree carries the conventional ARIA roving-focus model — one tab stop,
  `aria-level`, `aria-posinset`, `aria-setsize`, and disclosure state — and focus
  survives filtering, live updates, lazy subtree loads, and pagination.
  The preview pane keeps native browser scrolling, so arrow, Page Up, Page Down, Home,
  End, and Space still scroll there.
- An expanded folder no longer flickers shut when navigation reaches something inside
  it. Revealing a path treated a folder as unloaded whenever any descendant still carried
  a lazy stub, so it refetched a folder whose rows were already on screen and swapped
  them for a loading placeholder before restoring them.
  The check now looks only at the folder’s own direct children.
- Selection follows focus in the tree: arrows, `Shift`+arrows, Home, and End open the
  row they land on, so skimming costs one keypress per row rather than two.
  Enter and Space are action keys rather than view keys — they expand or collapse a
  folder, or mount a deferred page, and no longer open a file.
  Skimming replaces the route instead of pushing it, so Back returns to wherever the
  reader entered the tree rather than replaying every row they passed.
  Clicking is unchanged: a pointer gets one gesture per row, so a click still opens and
  toggles together.
- Live inventory events now refresh deferred tree pages without mounting their rows
  early, so activating a pagination row cannot duplicate files and removals cannot
  resurrect a stale deferred entry.
  Type replacement also discards deferred pages owned by the removed subtree.
- Recursive folder expansion and collapse each batch tree synchronization once after the
  full operation instead of re-walking the visible tree for every descendant, and live
  inventory bursts coalesce into one pass instead of one per event.
- Help and Quick File now share the same modal, key-presentation, focus-restoration, and
  dismissal primitives for consistent pointer and keyboard behavior.
- Quick File result movement now wraps at both ends, and Home and End keep their normal
  meaning in the query box.

Plugin SDK:

- **Breaking:** `PLUGIN_SDK_VERSION` is now `0.2`. Plugins navigate through the
  documented `window.metabrowser.navigation` namespace (`href`, `open`, `current`),
  which replaces `metabrowser.openPath` and the `metabrowser:open-path` event; both are
  removed with no shim.
  An external plugin must update its call sites and set `sdk_version = "0.2"`. A
  manifest left at `0.1` — or one that omits `sdk_version`, which resolves to `0.1` — is
  now refused at load time with a message naming the required version, and
  `metab --doctor` reports it before it reaches a user.

- `fetchPluginData` accepts `options.signal` and rejects a non-ok response with an
  `Error` carrying `status` and the parsed `payload`, matching `fetchKpressRender`. A
  data hook can now explain a refusal in its body and have the caller read it.

Speed and loading states:

- Expandable folders are prefetched while the browser is idle, so opening one in the
  navigation tree renders instantly instead of fetching its contents on the click.
  An expansion that lands on a prefetch already in flight joins it rather than issuing a
  second request.
- Nothing announces loading inside the quiet period before a placeholder appears, at
  every grain rather than only for view- and panel-level placeholders.
  Lazy subtree placeholders no longer flash a spinner on expansions that resolve in a
  few milliseconds, and the window widens from 30ms to 50ms.
- Spinners no longer carry a redundant visible label such as **Loading folder…**; the
  label is now screen-reader-only.
  States a spinner cannot express on its own, such as a scan still running, keep their
  visible copy.

Documents:

- The README embedded in a folder’s Overview no longer renders its own table of
  contents. The panel stack around it is already the reader’s way through the folder, so
  a second navigation inside the embed competed with it.
  Opening the same README as a file is unchanged.
- Markdown documents need to be both sectioned and long before they get a table of
  contents, rather than sectioned alone, so a short note with a few headings no longer
  gets a sidebar listing sections already on screen (KPress 0.3.3).

Folder views:

- Treemap’s file tally is segmented by file type with the same structure, colors, and
  tooltips as the identical tally on Overview, instead of one flat neutral bar.
- Overview opens File Breakdown by default, alongside Files.
- A collapsed Overview section drops its rule and most of its trailing space, so a
  closed section no longer reads as an empty one.
  Expanded sections are unchanged.
- Hovering a distribution bar segment now visibly shifts the segment.
  The shared data-mark hover moves in the direction that gains contrast in each theme
  rather than brightening in both, which on the light palette was as likely to lose
  contrast as gain it.

Binary and source previews:

- Files classified `binary` now open in a new built-in **Bytes** view instead of showing
  “No preview is available”.
  Each byte renders as exactly one display unit: printable ASCII as itself, and every
  other byte as uppercase hex in guillemets such as `‹00›` or `‹FF›`. Nothing is
  decoded, so the bytes on screen are the bytes on disk.
  Literal text takes the full-strength text color and byte codes recede to the muted
  one; on content where the two alternate too often to mark apart, the view drops the
  distinction for the whole file and says so.
- Large previews load in far fewer steps.
  The source view opens at 2 MiB and doubles per click to 8 MiB, so a 4 MiB file opens
  in one click rather than 31 and a 16 MiB file in three rather than 127. Both views
  append each chunk instead of rebuilding the pane, so a click costs what it loaded
  rather than the running total.
- Loaded bytes stay real text in the DOM, so browser find-in-page, select-all, and print
  continue to cover everything loaded.
- Partially-loaded content now offers **Load more at both ends**, above and below what
  has loaded, and the notice carries the button itself rather than naming a control
  elsewhere. Reaching the end of a chunk no longer means scrolling back to the top to
  continue. Both appear and retire together.
- Binary files larger than the preview ceiling now open and load up to it, instead of
  refusing with “Preview unavailable”.
  The ceiling caps how much may be loaded, not which files may be opened; at the cap the
  notice says the limit was reached rather than silently looking like a finished file.
- Progress is stated once.
  Both views carried a second readout in their pane chrome saying the same thing as the
  notice directly below it.
- Message boxes are now one primitive.
  A **notice** — anything the app says about the content it is showing — always uses the
  ordinary surface as its fill, and carries its severity on the border alone.
  The KPress render error previously wore an informational blue fill under a warning
  border, so an error announced itself in the color of an aside beneath a border naming
  the wrong severity; it is now a plain surface with an error border.
- Every partial-content notice is now one style, in the source view and the Bytes view
  alike: the ordinary surface fill with a warning border, rather than an informational
  blue that meant something else elsewhere.
  The rule is documented in the design system and enforced by a test.

File typing:

- Files with no known text extension are classified by **looking at their content**
  rather than guessing from size.
  A small binary previously fell under a 512 KiB rule that read it as text with
  `errors="replace"`, so it rendered as a field of `�` and could never reach the Bytes
  view; a large extensionless text file was refused for the opposite reason.
  Both now resolve correctly, and a compressed artifact is judged by its decompressed
  content. The check is a single bounded read that runs only when the extension does not
  settle the question, so it stays off the path for almost every file.

## 0.4.2

Release automation:

- Post-publication smoke retries now refresh the package index on every attempt, so an
  initial negative lookup cannot remain cached while a new PyPI release propagates.

## 0.4.1

Folder views and navigation:

- Folder Overview now paints separate nonignored Files and Ignored totals immediately,
  with full-width composition bars segmented by semantic file family.
  The bars reuse the File Breakdown palette and navigation tooltip, including exact file
  and byte values, without another crawl or rollup request.
- Files, File Breakdown, and Treemap share one Files or Bytes choice.
  File Breakdown and Treemap also share the labelled Show ignored control.
  Detailed views wait for a complete rollup instead of briefly rendering partial or
  zero-valued data.
- File Breakdown sorts each section by the selected metric and bounds repeated rows to
  ten plus an exact, expandable **N more** row.
  Files opens by default; the complete breakdown starts collapsed.
- Treemap adds parent-folder navigation, full-cell pointer targets, consistent semantic
  colors and hover feedback, and removes redundant headings and footer status text.
- Overview sections align with the visible README card, including the responsive narrow
  layout. Recommended File-Type Registry revision 2 moves Log files under Other while
  retaining `.log`, `.jsonl`, and `.ndjson` membership and removes the misleading broad
  Other filter preset.
- File ages use centralized light and dark OKLCH tokens.
  Live and under-one-minute entries share one bold orange treatment, newer files remain
  vivid yellow, and age is conveyed by the text itself rather than an adjacent dot.

Plugin compatibility and maintenance:

- Plugin SDK versions are enforced at discovery and by `metab --doctor`, so a manifest
  targeting a different SDK fails with an actionable message instead of breaking inside
  a renderer. Existing Metabrowser 0.4.0 manifests that omit `sdk_version` remain
  compatible by targeting the original SDK `0.1`; omission does not follow future host
  versions.
- Removed unused file-rollup compatibility fields and aliases.
  Consume `file_type_breakdown`, `remaining_top`, `mb.fileTypes.groups`, and
  `groupForFile`. The old `type_tallies`, `type_top`, duplicate limit settings, taxonomy
  projection, `categories`, and `categoryForFile` surfaces had no known consumer.
- Removed unreleased treemap-preference migration code, an unreachable theme
  localStorage fallback, and an unused legacy treemap state sanitizer.
- Development guidance now requires a named consumer before adding an alias, fallback,
  shim, deprecation window, or duplicate transitional field.
  Repository-specific rules link to the shared compatibility guidance and replace
  drifting prose baselines with their real checks and tracked work.

## 0.4.0

Folder Overview and Treemap:

- Every directory now opens with an extensible Overview whose always-present Files
  summary appears above a rendered README when the folder contains one.
  Files and README share responsive alignment and independently collapsible section
  headings, while the README retains the ordinary Markdown document surface.
- The Files summary compares exact file counts and byte totals with percentages and
  independently normalized bars.
  A leading Total row and conditional Ignored row make the selected population explicit,
  including deliberate empty, pending, partial, incompatible, and unavailable states.
- Treemap is now a peer folder view with Bytes and Files sizing, a Show ignored
  checkbox, adaptive labels, and hierarchy-preserving hover.
  File icons and colors match Overview and navigation, folder labels end in `/`, and
  folder navigation keeps the Treemap active.

File types and folder summaries:

- One versioned File-Type Registry now drives folder Overview, navigation filters,
  Treemap colors, and the public browser SDK. Common extensions roll up into readable
  semantic families under Code, Documentation, Data, Logs, Archives, Media, and Other;
  singleton families remain expandable to their exact extension.
- The Files summary now explains extensionless and unknown populations.
  No extension expands to exact basenames and Other types expands to raw logical
  extensions; each list is capped at 20 and conserves omitted files and bytes in an
  exact Others row.
- Logical extensions are ASCII-case-insensitive, treat bare dotfiles as extensionless,
  and retain at most two trailing components.
  This keeps `.js.map` and `.tar.gz` useful without fragmenting reports into names such
  as `.umd.min.js.map`. This intentionally merges uppercase suffixes into their
  lowercase identities: `README.MD` joins `.md`, `photo.PNG` joins `.png`, and `.C`
  joins `.c` rather than retaining a case-distinct language bucket.
- Log files include `.log`, `.jsonl`, and `.ndjson`; archives and common image, video,
  audio, and font formats gain explicit families.
  JSON Lines retains its data-analysis identity and SVG retains its markup identity
  while using those display families.
- Registry, Breakdown v1, JSON Schemas, conformance cases, and a checked export tool now
  form a self-contained compatibility packet that `fdu` can adopt without a sibling
  checkout or network access.
  Packet export prunes stale destination content, verifies exact manifest membership and
  hashes before returning, and supports an independent `--verify` mode.

Navigation, plugins, and reliability:

- The file-type chooser uses the same registry-backed hierarchy as Overview: broad
  groups, semantic families, and exact canonical or raw extensions can be selected
  independently, with parent choices selecting their children.
- The public browser SDK adds immutable file-type definitions, bounded folder-rollup
  helpers, folder context, view-aware navigation, shared formatters and file identity,
  active-view state, and an extensible folder-panel registry.
- Folder rollups run off the event loop and reuse the inventory snapshot instead of
  crawling the filesystem again.
  Rapidly rebuilt directories are reconciled against the current filesystem so stale
  watcher deletes cannot leave an Overview blank, and brief local navigation no longer
  flashes loading chrome.

## 0.3.0

Filtering and file navigation:

- The Files pane gains one always-available filter bar for age, type, minimum size, and
  gitignored visibility, with Docs, Code, and Data presets and a one-click Clear action.
  The separate Recent tab is folded into this pane so every dimension composes in one
  place.
- Age filters query the complete inventory rather than only expanded folders.
  Each age row shows its cumulative index-wide file count, refreshed when the menu
  opens. Capped results prioritize tracked files over ignored dependency churn, report
  the shortfall, and continue to incorporate filesystem changes while the view is open.
- **Live** now has one general definition: every file modified in the past 90 seconds.
  The server owns that cutoff, and expired rows disappear even when no later filesystem
  event arrives. Agent-log activity remains a separate capability that supplies active
  badges and live tailing for supported logs.
- Filter controls are keyboard navigable, expose their state through ARIA, keep the
  active value visible when the drawer is closed, and share the documented design-system
  primitives with plugin views.
- Agent-log event-type filters use the same additive chips, including counts and a
  visible selected state for dynamically discovered record types.
- Filter selections are transient view state and reset on every page load instead of
  leaking through a host-wide browser preference.
  Durable appearance choices such as theme and typography remain shared across
  Metabrowser instances.
- Recency overlays no longer grow after returning to the full tree, compound extensions
  match consistently on streamed rows, and filtered tallies update under every
  dimension.

Quick File navigation:

- A new Quick File palette opens with `/` or `T` and jumps to any file by name or path
  fragment, the way go-to-file works on GitHub.
  Matching is fuzzy and deterministic, ranking whole-word, path-boundary, and camel-case
  hits above scattered letters, and the ranking contract is pinned by a fixture set.
- The palette searches every non-gitignored file under the root, not just the subtree
  the browser happens to have expanded.
  A one-shot `GET /api/catalog` endpoint serves a minimal gzipped payload with ETag
  revalidation, and `catalog.change` events on the existing stream keep it live.
- An open search converges as coverage grows: files that arrive after the query was
  typed join the visible results instead of waiting for another keystroke.
  The status line distinguishes complete coverage from a walk still in progress or
  stopped at the file cap.
- Results hold their previous contents until real ones replace them, so the list no
  longer flickers empty on each keystroke, and a row stays inert until the results it
  describes are the ones on screen.
  A result reads as one line of navigation: the filename at full contrast, the parent
  path beside it muted.
- Catalog upkeep costs the same whether the palette is open or closed, and a batched
  directory removal now costs an entry’s depth rather than the size of the removal
  batch. Removing 2,000 directories from a 100,000-entry catalog went from 1441ms to
  52ms, and stays flat as the batch grows.
- Quick File catalog recovery now closes the last reconnect gap: if a restarted server
  is still scanning, its terminal state triggers one authoritative membership fetch
  before stale paths can survive.
  This also repairs capped inventories while keeping their root coverage labeled
  incomplete.

Document rendering:

- KPress is upgraded through `0.3.2`. Version 0.3.1 adds the `toc_rail` option this
  repository’s host CSS had been standing in for.
  The host reimplementation is deleted, so the reading column holds one position whether
  or not a document earns a table of contents.
- Version 0.3.2 fixes the content-card breakpoint for a narrow preview pane inside a
  wider browser window and restores the intended lighter code size inside wide tables.
- KPress now owns the whole document size ramp.
  The host had collapsed graded size families onto single values, which rendered inline
  code inside a table larger than the cell around it; prose code is now 12.3px, table
  cells 14.25px, and code in a table cell 12.3px.
- Unscoped `.md-body` chrome rules no longer reach inside embedded documents.
  Twenty-six of them had been capping the reading column at 50em, overriding KPress’s
  list rhythm, and constraining blockquotes.
  `.md-body` remains the documented convention for plugins that render their own
  Markdown.
- Embedded documents are square.
  KPress’s own box radii are bridged to `--radius-document`, so code blocks, tables, and
  callouts no longer sit rounded inside square panes; pills and circles keep their
  shape.

Design system:

- Chrome icons draw at one `--icon-glyph` size inside a 16px alignment box, and
  icon-only controls collapse into a single `.icon-btn` primitive that raises a surface
  and hairline border only while hovered, focused, or holding a menu open.
- Keyboard keys get one `.kbd` component, and a chrome typography rule puts navigation
  text — file paths, parent paths, ancestor segments, and shortcut hints — in the same
  sans face as the rows they point at, leaving mono for the user’s own content.
  A contract test enforces the three named exceptions.

Reliability:

- Symbolic links now appear as explicit, non-expanded leaves with the standard link
  icon. They never contribute file counts or type tallies, never graft a target directory
  into the served tree, and report whether an unavailable target is missing, outside the
  served root, or otherwise unreadable.
- Live filesystem updates now replace an existing row when its path changes between a
  file, directory, and symbolic link, including removing a former directory’s rendered
  descendants before mounting the replacement.
- Ctrl-C during command startup or an in-progress filesystem scan now exits quietly with
  status 130 instead of printing a traceback or waiting on a background thread.
  A second Ctrl-C remains an immediate forced exit if another operation cannot finish
  cooperatively.
- Live updates remain correct when a large filesystem burst fills a bounded event queue.
  The server replaces the incomplete backlog with a resynchronization marker, and each
  affected browser reconnects with bounded exponential backoff for a fresh inventory
  snapshot instead of remaining open with stale state or reconnecting in a tight loop.
- Folder totals that remain pending now produce a bounded client/server diagnostic and
  recover through a fresh root tally.
  The tracked/ignored split stays pending until its inventory snapshot is complete,
  tally values and scan status stay aligned, and a filter change during recovery cannot
  restore a stale view.
- `metab ROOT --check-api` runs the application in-process and validates the initial,
  filtered, cleared, and completed navigation responses without opening a browser.
- Default server output no longer reports routine lifecycle events, expected concurrent
  inventory conflicts, protected directories, or sub-threshold helper timings.
  Slow requests, long inventory scans, plugin problems, and operational failures remain
  visible, while `--log-level debug` retains the detailed trace when needed.

Security documentation:

- SECURITY.md now states the content trust model: application surfaces (the shell,
  static assets, `/api`, and plugin assets) are first-party code, browsed content is
  not, and browsed content never executes inside the application page.
- Two boundaries are documented as **not yet enforced**, so the trusted-local guidance
  stays operative until they are: `/raw` serves in-root files on the application origin
  with no sandboxing, and `/api` routes take no proof that a request came from the
  application’s own pages.
  A tracked plan closes both with an opaque content origin, same-origin proof on `/api`,
  and an `--untrusted` profile.

Agent Skill:

- The skill now prefers a locally installed `metab` and falls back to
  `uvx metabrowser@latest`, instead of reaching for the runner first.
  The zero-install guarantee is unchanged; an agent that already has Metabrowser no
  longer pays a `uvx` resolve.
- The skill no longer carries a version pin, so an installed copy does not go stale
  between releases. Release cool-off is enforced by uv configuration instead
  (`exclude-newer`, or `UV_EXCLUDE_NEWER`), which is read from the environment the agent
  runs in rather than from this repository.
- The skill declares its `compatibility` requirement (a local `metab`, or uv with
  network access on first use).
- The skill states that serving blocks until the server is stopped, so an agent
  backgrounds it and reports the printed URL instead of hanging on the most common
  operation, and that passing a file selects it inside its parent directory.
- The release workflow no longer requires the skill to name the release version, and
  still keeps the worked pin examples in the README and installation guide current.
- The README leads with the skill: its install command now sits directly under the
  introduction instead of below the plugin documentation.

Contributor workflow:

- Repository-wide checks ask git for the file set instead of walking the filesystem and
  naming skipped trees by hand, so a newly ignored tree is excluded in one place.
  Read-only third-party checkouts under `attic/` and agent worktrees checked out inside
  the repository are excluded from doc lint, codespell, Biome, and the sdist.

## 0.2.0

Flat single-command CLI:

- Serving is now the default operation: `metab .` serves the current directory the way
  `open .` opens a folder on macOS. The `serve`, `walk`, `plugins`, and `remote`
  subcommands are removed and replaced by mode flags on one command: `--walk`,
  `--remote HOST`, `--plugins`, `--plugin NAME`, and `--doctor`.
- Exactly one mode applies per invocation.
  Options explicitly passed outside their mode are rejected as usage errors, and
  `--help` groups options by mode.
- This is a breaking change with no compatibility aliases: scripts that invoked a
  subcommand spelling must drop `serve` or switch to the matching mode flag.
  `metab --remote` starts the remote side with the flat syntax, so both hosts need
  Metabrowser 0.2.0 or newer.
- The Agent Skill, README, and installation guide pin `uvx metabrowser@0.2.0`, the first
  release with the flat CLI.

KPress embedding and visual consistency:

- KPress is upgraded to `0.3.0` and its declarative fragment architecture.
  Metabrowser owns one root theme attribute and one root type-size hook, fragments are
  theme-agnostic, the KPress asset manifest is authoritative, and host-side heading,
  bullet, theme-restamping, resolver-filtering, and numeric-table workarounds are
  removed.
- Embedded document prose is now 15px, down from 17px and one step above the 14px app
  body. KPress derives headings from that base, while proportional host tokens keep code
  and secondary text tied to it, so the document hierarchy stays stable when the browser
  root size changes.
- Embedded document navigation now matches KPress’s polished static-site treatment:
  compact hierarchy and active states in the narrow drawer, plus a borderless docked
  rail at the wide document breakpoint.
- Theme changes now keep embedded KPress content, full-file syntax highlighting, and
  plugin charts aligned with the Metabrowser chrome.
  The host owns the complete Highlight.js palette with WCAG AA contrast checks in both
  themes. Token-colored SDK and built-in canvas charts repaint when the resolved palette
  changes and release their theme subscriptions through the existing chart `destroy()`
  lifecycle.

Reliability and distribution:

- Pressing Ctrl-C twice now forces an immediate server exit without non-actionable
  Uvicorn cancellation tracebacks.
  Graceful shutdown keeps normal error reporting, and every exit path restores the
  process-global logger state for later in-process runs.
- Repository and package metadata now state AGPL-3.0-or-later explicitly, matching the
  license obligation that has always applied through the required KPress runtime.
  Vendored browser components remain under their own licenses in `NOTICE.md`, and built
  distributions verify the license expression and include both license files.
- The publish workflow refuses a release whose tag does not match the Agent Skill,
  README, and installation-guide version pins.
  After publishing, it smoke-tests the pinned Skill invocation with `--help` and
  `--doctor` directly from PyPI.

Contributor workflow:

- Golden console-output tests now pin the CLI surface (help, every mode, and the
  usage-error matrix) under `tests/golden/`, run with tryscript
  (github.com/jlevy/tryscript) via `make test` and regenerated with
  `make golden-update`.
- Repository automation is updated to tbd 0.4.2. Its exact fallback stays usable under
  the dependency cool-off policy, and release documentation incorporates the verified
  GitHub CLI workflow for proxied agent sessions.

## 0.1.1

Hardening, offline support, and UI refinement:

- Offline-first assets: every third-party browser library is vendored into the wheel
  from lockfile-verified npm packages with a hash manifest, license texts, and size
  caps. The served page references no external origins, so Metabrowser works without
  network access; unused elkjs was dropped.
- Host-header validation defends against DNS rebinding.
  Loopback names and a concrete `--host` value are permitted automatically; wildcard
  binds keep validation and use loopback for the printed URL and auto-open, and
  `METABROWSER_ALLOWED_HOSTS` extends the allowlist (see SECURITY.md).
- First-paint navigation expands folders within a visible-row budget instead of
  expanding every top-level folder; document and tab spacing tightened, prose sized
  relative to navigation, compact TOC rows, and Markdown tables right-align signed
  percentages and localized number formats.
- Server responsiveness: live-tail polling, watcher classification, active-file sweeps,
  and synchronous plugin data hooks no longer block the event loop, and the mtime cache
  no longer serializes reads behind slow filesystem stats.
- Browser resilience: superseded file loads abort, client caches are bounded, the
  inventory event stream reconnects with backoff after repeated failures, live tree
  updates handle filenames containing backslashes and quotes, and the SDK owns
  copy-button behavior end to end.
- Documentation: project design records reorganized under a dedicated records tree with
  maintained architecture documents and dated plans, plus a research brief on the
  planned diff viewer architecture.
- Licensing: Metabrowser is licensed under AGPL-3.0-or-later, aligned with its required
  KPress runtime. Vendored browser components remain under their own licenses listed in
  `NOTICE.md`.

## 0.1.0

Initial standalone release:

- Local file, log, Markdown, structured-data, image, and binary browsing.
- Primary `metab` command with a `metabrowser` compatibility alias.
- Concise zero-install and global-tool onboarding, plus a portable Agent Skill that
  delegates to the pinned `uvx metabrowser@0.1.0` runner.
- Trusted manifest-driven plugins with JavaScript views and Python data hooks.
- KPress-backed Markdown rendering through `kpress==0.2.2`.
- Gzip- and zlib-transparent previews, frontmatter classification, Markdown rendering,
  and KPress export with bounded input, output, and text windows.
- Background inventory indexing, live filesystem updates, and recent-file navigation.
- SSH and optional GCP remote tunnels.
- AGPL-3.0-or-later licensing, PyPI packaging, locked uv environments, and isolated
  wheel checks.
- Review hardening for bounded compressed reads, safe rendered labels, byte-accurate
  event streaming, renderer disposal, explicitly repository-configured development
  commands, and release builds without mutable dependency caches.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
