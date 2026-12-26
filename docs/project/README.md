# Project Design and Plans

For a first look at Metabrowser, start with
[Metabrowser Concepts](../metabrowser-concepts.md) or the
[guide to browsing files](../reference-files.md).
For a change to the implementation, use the
[architecture overview](../metabrowser-architecture.md) to find the layer that owns it.

| Question | Where to look |
| --- | --- |
| How does a subsystem work, and which code implements it? | [Architecture](#architecture) and the [file formats](#formats) |
| What is being built? | [Roadmap](../../TODO.md) and [active plans](#active-plans) |
| Where is earlier work recorded? | [Done](#done-plans), [paused](#paused-plans), and [superseded](#superseded-plans) plans, plus [research](#research) |
| What did reviewers or testers observe? | [Reviews](#reviews) and [QA runs](#qa-runs), dated to the code they examined |

## Architecture

The [architecture overview](../metabrowser-architecture.md) follows a request from a
target to a page. Each subsystem document below identifies the implementation and its
status.

- [CLI](architecture/arch-cli.md): subcommands, the serve lifecycle, in-process `api`
  dispatch, remote tunnels, output formats, and process exit
- [Server and content](architecture/arch-server-and-content.md): request flow, safe
  paths, validators, and the content-trust model
- [Threat model](architecture/arch-threat-model.md): assets, adversaries, trust
  boundaries, and each threat’s policy, evidence, and accepted risk
- [Views, models, and routes](architecture/arch-views-models-routes.md): kinds, views,
  formats, and the route index
- [Object data model, store, and views](architecture/arch-object-model.md): canonical
  object primitives, `mb.objects` store and projections, view-header frames, and the
  shared object list host
- [Parity registry](architecture/arch-parity-registry.md): the route and functional
  tables that `devtools/check_parity.py` reads
- [Inventory provider contract](architecture/arch-inventory-provider.md): the
  engine-independent queries, lifecycle, file cap, and change feeds
- [Python inventory engine](architecture/arch-inventory-engine-python.md): the walker,
  its concurrency, the watcher backend, and unit costs
- [Live delivery](architecture/arch-live-delivery.md): from the provider’s change feed
  to the browser’s stores, with events, recovery, and invariants
- [Git](architecture/arch-git.md): the process boundary, history sessions, graph
  checkpoints, and commit detail
- [Open modes](architecture/arch-open-modes.md): plain folder, repository folder, and
  mirror; how a target resolves to a root; the working tree and revision views; and what
  is never written
- [Source sessions and pins](architecture/arch-source-sessions-and-pins.md): subjects,
  capabilities, path projection, and the pin guard
- [Diff pipeline](architecture/arch-diff-pipeline.md): comparison sources, hydration,
  caches, and Markdown projection
- [Storage, caching, schemas, and data flow](architecture/arch-storage-and-data-flow.md):
  end-to-end map of the configuration, state, and cache roots, file formats, SQLite
  schemas, entity relationships, async refresh flows, locking layers, and rebuildability
  contracts
- [Repository cache](architecture/arch-repository-cache.md): layout, identity, record
  contracts, locks, and the sweep
- [Mirror acquisition and refresh](architecture/arch-mirror-acquisition-and-refresh.md):
  transports, credentials, the lending checkout, and refresh cadence
- [Plugin system](architecture/arch-plugin-system.md): manifests, discovery,
  classification, the SDK gate, containers, and how to add a file type
- [Browser shell](architecture/arch-browser-shell.md): shell modules, stores, lifecycle,
  and asset loading tiers
- [macOS app](architecture/arch-macos-app.md): server supervision, windows, restore, and
  WebKit differences
- [App contract](architecture/arch-app-contract.md): what the macOS app reads of
  `metab`, the one file that declares it, the golden that records it, and the checks
  that hold both sides to it
- [Recent targets](architecture/arch-recent-targets.md): the list of folders and
  repositories opened lately, what records an open, and the shells that read it

### Interface Implementation

- [Files](architecture/arch-interface-files.md) covers grouping, rollups, and the folder
  overview and treemap.
- [Git History](architecture/arch-interface-git-history.md) covers the history list,
  graph, and navigation.

### Built-In Plugin Architecture

- [Agents plugin](architecture/arch-plugin-agents.md) covers the session list and views
  of session records.
- [Diff plugin interface](architecture/arch-plugin-diff-interface.md) covers comparison
  modes, file cards, and rendered diffs.
- [GitHub plugin architecture](architecture/arch-plugin-github.md) covers records,
  catalogs, files, checks, stacks, and routes.
- [GitHub plugin interface](architecture/arch-plugin-github-interface.md) covers the PR
  page, Pulls tab, and stack interface.

### Formats

- [Collection format](architecture/arch-collection-format.md): ordered annotated items,
  what the format owns and what a carrier adds, with guided reviews as the first carrier
- [File Diff Format v1](architecture/file-diff-format/file-diff-format.md): the JSON
  change-set document, its schema, and its apply oracle
- [File Rollup Format v0.1](architecture/file-rollup-format/file-rollup-format.md):
  file-type classification and directory totals by type, with the
  [recommended type definitions](architecture/file-rollup-format/recommended-file-types.toml);
  [File Rollup Format in this repository](architecture/file-rollup-format/README.md)
  says how to change the definitions and export a packet

## Active Plans

Implementation, review, and measurement work currently tracked.

- [Cache format isolation and seamless refetch](specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md):
  plan (`mb-3wyd`; implementation `mb-9oao`, epic `mb-x0ay`) giving each GitHub provider
  format its own directory in a source, named by a format id the build derives from its
  persisted shapes, so builds sharing one cache stop answering `newer_cache`, carry what
  an older store on disk holds, and collect idle formats only under a kernel lock;
  Phases 1 and 2, the format-keyed paths and the carry at a store’s birth, are
  implemented, the lease, the inventory, and collection are not, and the open tentative
  decisions await review
- [GitHub issues browsing and pull request parity](specs/active/plan-2026-12-24-github-issues-and-pr-parity.md):
  approved plan in progress (`mb-07ky`, `mb-vwkd`, `mb-iny2`) to deliver read-only
  GitHub Issues (`Issues` `I` tab, `/issues`, `/issue/<n>`, unified WAL
  `issues`/`issues_fts` catalog, Quick Search, and Pulse integration), systematic
  GitHub.com parity upgrades for both Pull Requests and Issues (faceted filtering,
  sorting, density, shared `conversation-view.js`, 15 rem metadata rail, reactions, full
  timeline events, threaded review discussions, and bidirectional `#N` links), and a
  dedicated PR `Commits` (`M`) tab (`/pull/<n>/commits` and `/pull/<n>/commits/<sha>`)
  with cross-surface commit and mention visual vocabulary unification
- [Fast two-minute CI and release engineering overhaul](specs/active/plan-2026-12-23-fast-ci-and-release-engineering.md):
  approved plan (`mb-3mqe`; D1–D5 settled) establishing a four-tier verification and
  release cadence: ~1 to 2.5 minute path-aware PR CI with unified Python planning
  (`devtools/ci_gate.py`), pre-collection file sharding, shared warm headless Chrome per
  shard, and split outlier tests; ~3 minute non-queueing `main` pushes; a Nightly deep
  matrix including `make test-macos` on `macos-26`; and isolated, cache-free,
  rehearsable Python (`v*` tag-triggered, zero `contents: write`) and macOS release
  pipelines
- [Repository pulse, contributors, activity feed, issues, and comprehensive overviews](specs/active/plan-2026-12-14-repository-pulse-and-overview.md):
  in progress (`mb-6xlj`; `RP-1`–`RP-5` settled); Object Model Phase 1 (`mb-ihv9`) and
  Repository Pulse Phases 1–2 (`mb-8e71`, `mb-is25`, `CATALOG_SCHEMA = 8`) are merged on
  `main`, with Phase 3 (`mb-e54t`, advancing to `CATALOG_SCHEMA = 9`), Phase 3.5
  (`mb-8rd0`), and Phases 4–5 (`mb-07ky`, `mb-vwkd`) remaining
- [The demo video as a release artifact](specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md):
  a draft for leading the README with the scripted demo video of the macOS app’s window,
  a 60 fps animated WebP with a GIF fallback and a reduced-motion still, the MP4 linked
  below it, published through vidtk as content-addressed sets on a `demos` release and
  declared in the tree by digest, with no media committed
- [vidtk, one toolkit for terminal and GUI demos](specs/active/plan-2026-12-01-shared-demo-toolkit.md):
  a plan to move fdu’s cli-animate and Metabrowser’s GUI demo toolkit, with both
  repositories’ demo release paths, into one standalone toolkit that keeps demo media
  out of Git
- [Rebuild the swappable inventory backend on fdu](specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md):
  a draft for a second, native fdu provider built after fdu’s own fixes land, with no
  compatibility layers and no workarounds for fdu gaps; Phase 0, which aligns the
  contract on the Python provider, has started
- [Prefetch what each view shows first](specs/active/plan-2026-11-30-prefetch-visible-first.md):
  no loading after a click on a tab or a visible pull request, through idempotent keeps
  prefetched in order of what each view shows at its top
- [SoftSchema collection tables](specs/active/plan-2026-11-26-softschema-collection-tables.md):
  the built-in plugin opens linked tables in the working tree and at pinned Git
  revisions. Schema-first discovery and disk-backed paging remain open.
- [Shared Values, Tree, and Source views](specs/active/plan-2026-11-26-structured-data-views.md):
  the structured views for JSON, YAML, and Markdown frontmatter, with the plan for
  sharing navigation across excerpts, diffs, and collection values
- [Pull request merge readiness](specs/active/plan-2026-11-26-pull-request-merge-readiness.md):
  a readiness verdict for every open pull request in GitHub’s colors, on its page and in
  the Pulls tab, with operational status (checks, conflicts, reviews, the merge queue)
  modeled apart from the core record, after the background of GitHub’s own model
- [Guided reviews in the agent skill](specs/active/plan-2026-11-24-guided-reviews-skill.md):
  the skill section that writes, publishes, and refreshes a pull request’s guided
  review, now shipped, and a `metab` check of a draft guide, still to build
- [A structured event log](specs/active/plan-2026-11-19-structured-event-log.md): Phase
  1 foundations, event-loop (`loop`) spans, Phase 2 event-log views,
  `metab --event-log`, macOS **Help > Open Event Log**, Pulls operational status
  (`mb-fos2`), `Details` rollout, and truthful writer health shipped (see
  [status messages, error surfacing, and compatibility rigor](specs/done/plan-2026-12-23-status-errors-and-compatibility-rigor.md));
  remaining measurement and timeline follow-ups stay under `mb-i2i1`
- [Object data model, views, and view state](specs/active/plan-2026-11-14-object-data-model-and-views.md):
  in progress (`mb-g5d8`, `mb-aumr`); Phase 1 (`mb-ihv9`) is merged on `main`
  (`CATALOG_SCHEMA = 8` after Repository Pulse Phases 1–2), with Phases 2–4 (`mb-w4wu`,
  `mb-zdeq`, `mb-i2xz`) open and Host Mode decoupled under `mb-ycjx`
- [Operational views of Claude Code and Codex](specs/active/plan-2026-11-19-agent-operations-views.md):
  agent homes, sessions, logs, and charts shipped; later usage and latency views remain
  planned.
- [Native macOS app](specs/active/plan-2026-11-10-native-macos-app.md): folder identity,
  the icon and release pipeline, warm folder switching, host mode and the agent front
  door, and the app-managed runtime
- [Plugin sources, process isolation, and out-of-process plugin environments](specs/active/plan-2026-11-12-plugin-sources.md):
  registered directories and environments, and a repository’s own and its libraries’
  plugins picked up automatically once the repository is trusted; Python plugins in
  workers on their own interpreters, running a runtime package the host ships; one core
  isolation facility for every child process, extracted from the PDF preview’s sandbox,
  with a repository’s plugins confined by default; one plugin API version under a caret
  gate; and the macOS app’s plugin settings, with the key decisions awaiting the owner,
  tracked under epic `mb-xbw3`
- [Fast CI](specs/active/plan-2026-11-16-fast-ci.md): bringing a pull request’s CI from
  a long single run to measured unit, golden, and browser shards.
  Sharding and path checks shipped; runtime tuning and branch protection remain tracked.
- [Opening anything from the CLI and the app](specs/active/plan-2026-11-17-open-anything-from-cli-and-app.md):
  app and browser delivery through `metab TARGET --present`, the `open_in` preference,
  and the plan for GitHub sign-in checks and named UI commands
- [Publishing the macOS app](specs/active/plan-2026-11-16-macos-app-publishing.md):
  Developer ID signing, notarization, the DMG, provenance, a tag-driven release job, and
  the checks of a downloaded copy, with the owner-only steps
- [Post-load navigation and fetch performance](specs/active/plan-2026-11-26-post-load-performance.md):
  startup preparation, real HTTP timing of golden-backed API routes, and first-useful
  paint after repository load
- [Instant transitions and stable layout](specs/active/plan-2026-11-11-ui-apparent-performance.md):
  retained surfaces, fixed boxes at first paint, and prediction behind admission
  control, each a measured performance-loop round
- [Performance campaigns](specs/active/plan-2026-11-14-performance-campaigns.md): the
  order and evidence for measured performance work.
- [Paying down the flat-tree delivery cost](specs/active/plan-2026-09-15-flat-tree-delivery-cost.md):
  per-page catalog hashing is shipped; larger batches and attached-walk costs remain
- [Functional UI and CLI parity](specs/active/plan-2026-09-10-functional-ui-cli-parity.md):
  the parity boundary and checked registry are shipped; migrating the existing UI
  remains
- [Git status and working-tree diffs](specs/active/plan-2026-08-26-git-status-and-working-tree-diffs.md):
  a draft for read-only status groups and working-tree comparisons
- [End-to-end load time, from the CLI to first paint](specs/active/plan-2026-08-21-load-time-performance.md):
  on-demand assets and progressive inventory are shipped; broader load-time goals remain
- [General diff rendering](specs/active/plan-2026-08-17-general-diff-rendering.md): the
  comparison model, Git pipeline, and renderer are shipped; presets, context expansion,
  and multi-file review remain
- [Rich rendered comparisons and persistent change cues](specs/active/plan-2026-12-04-rendered-diff-parity.md):
  added-file rails, table fills that preserve change tints, rich objects, complete Full
  Documents, and commit rendering parity
- [Repository library and open from a Git URL](specs/active/plan-2026-08-11-open-repo-from-git-url.md):
  the cache and URL open shipped in 0.12.0; the catalog, chooser, and very large
  repositories remain
- [Quick Search](specs/active/plan-2026-07-17-scalable-file-search.md): the file finder
  and pull-request completions are shipped; full-text search remains

## Done Plans

- [Badge, chip, and icon system rigor](specs/done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md):
  merged across formal stack `#1197` (`mb-sxf3`), establishing optical alignment,
  compact and standard badge/chip size tiers, clickable pill corner semantics with
  solid-inverse `.git-ref` chips, the SoftSchema icon catalog and geometry gates,
  unified outer gutters, compact chooser chips with a single-line mode heading,
  padding-based inline link icon gaps, uniform 4-row Overview summaries with `Total`
  qualifiers and cleaner standing line, first-line multiline row icons, and lower
  Markdown TOC auto thresholds.

Delivered work. A plan can name separate follow-up beads.

- [Navigation history stack stabilization and macOS native polish](specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md):
  All four layers of formal stack #942 merged onto `main` (#930 at `113db55ee`, #940 at
  `5dae89531`, #941 at `101e65b6c`, #1209 at `aa5589531`; `mb-b4sq` closed; superseded
  draft #927 closed), shipping source-qualified `/tree/...` Git routes and isolated
  request readers, the 32 pt centered Source Sans 3 macOS title bar with inline Copy and
  unified right-aligned clickable URL + outward-arrow controls and pure AppKit tooltips,
  native AppKit trackpad swipe navigation with a rounded-square edge chevron and arrow
  pulse (`WebPane` unchanged), `⌘←`/`⌘→` equivalence outside text editing, and a subtle
  `#preview-pane`-only directional transition.
  Optional SoftSchema `pinned_index` closed-scope/cross-thread cleanup remains tracked
  under `mb-sysg`.

- [Status messages, error surfacing, and compatibility rigor](specs/done/plan-2026-12-23-status-errors-and-compatibility-rigor.md):
  Phases 1–3 merged to `main` in formal stacks #1159 (`8b29a1270`), #1176 (`07ba16f6a`),
  and #1180 (`bf2e9efbf`), closing `mb-wsly` and shipping the total outcome policy map,
  mandatory `Details` on the bumped `PLUGIN_SDK_VERSION`, paused retries, in-UI
  `Reset saved data`, truthful event-log writer health, `VersionedStore` compatibility
  checks in `metab doctor` and `metab cache list`, and macOS HTTP 409 handling.

- [Holistic redesign of the `metab` CLI](specs/done/plan-2026-12-23-metab-cli-redesign.md):
  Phases 1–3 merged to `main` in #1169, #1170, and #1182 (`mb-p573` and `mb-anv9`
  closed), replacing the 20-mode flat CLI with 17 lazy-loaded subcommands, unified
  `metab config`, lockstep macOS app contract cutover, systematic
  `--format text|json|yaml` (`--json`/`--yaml`), and compact colorized terminal tables.

- [Global CLI settings and inventory capacity](specs/done/plan-2026-11-30-global-cli-settings.md):
  Declarative `config.yml` settings registry and `inventory_max_files` shipped in #1056
  (`mb-ctmg` closed) and unified with `open_in` and `present_browser` under
  `metab config` in #1169 and #1170.

- [Automatic live updates by construction](specs/done/plan-2026-12-14-automatic-live-updates.md):
  shared SDK primitives, structural vocabulary guardrails, and automatic in-place
  updates across the PR changed-files tree, Stack Overview, Commits tab, and Live Data
  Table (`mb-595b` closed).

- [Local SQLite WAL and hybrid blob provider cache](specs/done/plan-2026-12-15-sqlite-wal-and-hybrid-blob-cache.md):
  Phases 1–3 merged to `main` in #1126, #1127, and #1129 (`mb-vzw0` closed,
  `CATALOG_SCHEMA = 6`), shipping `cache/local_sqlite.py`, Model 3 `ProviderBlobStore`,
  consolidated `pull_ops`/`repo_ops`, `pulls_fts`, warm RAM overlay, and post-backfill
  `VACUUM` with zero GitHub `source_alias_lock` or `PROCESS_HANDLES`; optional Phase 4
  (NFS `$HOME` auto-relocation and `~/.config` `DirLock`) remains tracked as `mb-9jfz`.

- [Documentation refactor](specs/done/plan-2026-12-02-documentation-refactor.md):
  reader-oriented manuals, installed help, and a single UI walkthrough.

- [In-app link resolution](specs/done/plan-2026-11-26-in-app-link-resolution.md):
  rendered links route in place across Metabrowser.

- [PDF preview and native open](specs/done/plan-2026-11-24-pdf-plugin-and-open-in-default-app.md):
  the PDF plugin, native open action, and link policy shipped; manual verification
  remains tracked.

- [Repository cache cleanup](specs/done/plan-2026-12-01-cache-cleanup-cli.md): The cache
  inventory, cleanup plan, and explicit apply landed in #1018 and shipped in CLI 0.16.0.

- [Setup, Doctor, and agent troubleshooting](specs/done/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md):
  Native Setup, actionable Doctor output, and log and plugin browsing landed in #1000
  and #1029, then qualified with CLI 0.16.0 in #1036. `mb-v3ll` retains the remaining
  manual troubleshooting walkthrough on a rebuilt app.

- [Directory content for plugins](specs/done/plan-2026-11-30-directory-content-for-plugins.md):
  Directory content for working trees and Git revisions shipped in #937.

- [Link preview tooltips](specs/done/plan-2026-11-26-link-preview-tooltips.md): The link
  preview card and its prefetch behavior shipped in #912.

- [Lean language support](specs/done/plan-2026-11-25-lean-language-support.md): Lean
  recognition, source and diff rendering, and the language recipe shipped in #860.

- [Diff presentation](specs/done/plan-2026-11-25-diff-presentation.md): The shared
  comparison and guided-review presentation shipped in #871.

- [Whole-stack review](specs/done/plan-2026-11-24-stack-review.md): The stack page,
  guide contract, and skill workflow landed in phases 0–3, including #838 and #848.

- [Guided review groups, rationale, rendered documents, and stack rollups](specs/done/plan-2026-11-24-guided-review-groups.md):
  Guide groups and rendered document steps shipped in #806 and #807.

- [The Diff | Current chooser](specs/done/plan-2026-11-23-diff-current-chooser.md): The
  current-file controls shipped in `6e0618a12` and `ea47ce06a`.

- [Treemap granularity: canvas cells and a denser rollup](specs/done/plan-2026-11-22-treemap-canvas-granularity.md):
  Canvas granularity and the denser rollup shipped.

- [Pull request update cadence and GitHub budget](specs/done/plan-2026-11-22-pull-request-update-cadence.md):
  The update cadence, budgeted refresh lanes, and store refresh are implemented,
  including #761.

- [Tabular data browsing and live SQLite](specs/done/plan-2026-11-19-tabular-data-and-live-sqlite.md):
  The shared grid, CSV/TSV and SQLite sources, record-list tables, and live table
  updates are on main.
  #617, #649, #678, and #805 record the implementation and refinement.

- [Switching folders in the macOS app](specs/done/plan-2026-11-18-macos-folder-switching.md):
  The core folder switcher shipped in #578.

- [The app’s command-line dependencies and a complete doctor](specs/done/plan-2026-11-18-cli-dependencies-and-doctor.md):
  The versioning, dependency checks, and Doctor phases shipped in #590 and #596.

- [View on branch](specs/done/plan-2026-11-17-view-on-branch.md): View on branch and its
  revision behavior shipped in #511.

- [Files grouping, a diff summary, pull stack groups, and the conversation timeline](specs/done/plan-2026-11-15-files-grouping-diff-summary-and-pull-stacks.md):
  the owner’s requests of 2026-11-15, as one stack of pull requests and three of their
  own on `main`, merged after 0.12.0

- [Documentation from first principles](specs/done/plan-2026-11-14-documentation-from-first-principles.md):
  The documentation reorganization and discipline checks shipped in #452. `mb-knrt` is
  closed.

- [Shift key reveal and a systematic keymap](specs/done/plan-2026-11-11-shift-key-reveal-and-keymap.md)

- [Event-based pull-request freshness and budgeted prefetch](specs/done/plan-2026-11-11-pr-freshness-and-prefetch.md):
  merged after 0.12.0

- [Watching GitHub pull requests](specs/done/plan-2026-11-06-pr-watch-and-reconnect.md)

- [Pull-request review from a mirror or an existing checkout](specs/done/plan-2026-11-02-pr-review-mirror-and-checkout.md):
  Overlay acquisition, checkout-backed pull-request comparisons, and bounded recovery
  are on main.

- [GitHub Pulls tab for mirrors and local checkouts](specs/done/plan-2026-10-01-github-pulls-tab.md)

- [v0.12 thin mirror for Git and GitHub browsing](specs/done/plan-2026-09-23-v012-thin-mirror.md)

- [v0.12 alpha testing and stack acceptance](specs/done/plan-2026-09-22-v012-alpha-testing.md)

- [CLI-first delivery: v0.10 parity and the v0.12 slice](specs/done/plan-2026-08-28-cli-first-delivery-map.md)

- [Unbounded logical Git history with bounded rendering](specs/done/plan-2026-08-25-unbounded-virtualized-git-history.md)

- [Git revision navigation performance](specs/done/plan-2026-08-25-git-revision-navigation-performance.md)

- [Diff syntax highlighting and layouts](specs/done/plan-2026-08-24-diff-syntax-highlighting-and-layouts.md)

- [Mermaid diagram rendering](specs/done/plan-2026-08-21-mermaid-diagram-rendering.md):
  The original Markdown and standalone Mermaid scope shipped in #597 and #616. #719 pins
  the released KPress runtime, and the Chrome tests cover trusted and untrusted folders.

- [One file-type source of truth](specs/done/plan-2026-08-21-file-type-source-of-truth.md)

- [CLI parity and golden coverage](specs/done/plan-2026-08-21-cli-parity-and-golden-coverage.md)

- [Shared file type taxonomy and bounded breakdowns](specs/done/plan-2026-08-13-shared-file-type-taxonomy-and-breakdowns.md)

- [Semantic file type families](specs/done/plan-2026-08-13-semantic-file-type-families.md)

- [GitHub and Obsidian Markdown navigation](specs/done/plan-2026-08-13-markdown-link-navigation.md)

- [Folder Overview panels and file-type summary](specs/done/plan-2026-08-12-directory-file-type-summary.md)

- [Contextual keyboard help and tree navigation](specs/done/plan-2026-08-12-contextual-keyboard-help-and-tree-navigation.md)

- [Bounded binary byte preview](specs/done/plan-2026-08-11-binary-byte-preview.md)

- [Filter controls and fine-grained navigation filtering](specs/done/plan-2026-08-09-nav-filter-controls.md)

- [Full-page HTML rendering and an explicit trust model](specs/done/plan-2026-08-06-html-rendering-and-trust-model.md)

- [Git graph nav panel and Git API](specs/done/plan-2026-08-06-git-graph-view.md)

- [Flat single-command `metab` CLI](specs/done/plan-2026-07-27-metab-flat-cli.md)

- [Metabrowser v0.1.0 standalone package](specs/done/plan-2026-07-14-metabrowser-v0.1.0-standalone-package.md)

## Paused Plans

Unfinished work set aside.
Its remaining scope and beads stay with the plan.

- [A machine-readable contract for the API envelopes](specs/paused/plan-2026-08-30-api-schema-and-contract.md):
  The internal-envelope decision is settled.
- [Markdown navigation extensions](specs/paused/plan-2026-08-13-markdown-navigation-extensions.md):
  Baseline link navigation and source-line fragments shipped.
- [Menu primitives and gated file actions](specs/paused/plan-2026-08-06-menu-primitives-and-file-actions.md):
  Shared overlay primitives and the startup edit gate are implemented.
- [Editor plugin editing contract](specs/paused/plan-2026-07-17-editor-plugin-editing-contract.md):
  The editor lifecycle and write contract remain unimplemented.
- [Opt-in trusted-local file editing](specs/paused/plan-2026-07-16-trusted-local-file-editing.md):
  The trusted-local startup gate is implemented.
- [Scanning state and recent directories](specs/paused/plan-2026-07-16-scanning-state-and-recent-directories.md):
  Scan progress, pending directory totals, and Recent file updates are implemented.

## Superseded Plans

Earlier designs kept with links to their successors.

- [Inventory provider refactor and fdu adoption](specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md):
  Superseded by the December 1 Swappable Inventory Backend plan.
- [Pluggable inventory engine](specs/archive/plan-2026-08-23-pluggable-inventory-engine.md):
  Superseded by the December 1 Swappable Inventory Backend plan.
- [Hosted review model and GitHub provider](specs/archive/plan-2026-08-27-github-provider-and-pull-requests.md):
  Superseded by the Thin Mirror plan.

## Research

A research record stays here while it informs open work, and moves to
[`research/archive/`](research/archive/) once its questions are answered.

- [Scripted demo videos of the Metabrowser GUI](research/research-2026-11-29-gui-demo-videos.md):
  how others film macOS and web GUIs, ten design questions answered, code sharing with
  fdu’s cli-animate, and a spike plan for one demo toolkit with terminal, web, and macOS
  backends

- [Tables over folders of SoftSchema records](research/research-2026-11-26-softschema-collection-tables.md):
  the SoftSchema format, how real knowledge bases lay out records and schemas, measured
  costs of reading and validating thousands of records, and which parts of Paraverse’s
  browser Metabrowser already has

- [Paraverse and Metabrowser tables](research/research-2026-11-26-paraverse-table-design.md):
  live view comparison and shared table, relationship, and record design

- [Annotated collections, with Guided PR as the first](research/research-2026-11-22-annotated-collections-and-guided-pr.md):
  the decision that made Guided PR’s guide the first form of one collection format,
  Collection/v1, with its phases; the format as built is
  [Collection Format](architecture/arch-collection-format.md)

- [Drawing dense, deep treemaps in the browser](research/research-2026-11-22-dense-treemap-rendering.md):
  how desktop disk-usage tools and web libraries draw treemaps down to single files, and
  measured canvas, DOM, and hit-testing costs in Chrome and WKWebView

- [Collection documents for dashboards, reading lists, and boards](research/research-2026-11-20-collection-documents.md):
  a brainstorm on a Markdown and YAML format whose link lists render as cards, tables,
  and boards through plugins: every design choice, its options, and their trade-offs

- [Prior art for plain-text collections and dashboards](research/research-2026-11-20-collection-formats-prior-art.md):
  the syntax and data models of Notion, Obsidian Bases and Kanban, Quarto, directive
  syntaxes, bookmark formats, and Kanban as text, and the patterns that recur

- [Design memo for collection documents](research/research-2026-11-20-collection-documents-design.md):
  authoring ergonomics, card anatomy, layouts, interaction, and a mockup

- [Collection documents: reading list](research/research-2026-11-20-collection-documents-reading-list.md):
  the collection-documents records as a collection document in one candidate syntax

- [Operational visibility into Claude Code and Codex](research/research-2026-11-19-agent-home-visibility.md):
  every file format under `~/.claude` and `~/.codex`, what Metabrowser shows of them
  today, and a proposed agents plugin built on the public plugin contract

- [Why CI takes twenty minutes](research/research-2026-11-16-ci-speed.md): where a CI
  run’s minutes go by job, step, and test, what flakes cost, and the options for the
  fast CI plan

- [What eager startup JavaScript costs](research/research-2026-11-12-eager-startup-script-cost.md):
  measured cost of the scripts a folder page loads before `DOMContentLoaded`

- [Loading plugins from any source](research/research-2026-11-12-plugin-sources.md): how
  a system-installed Metabrowser could use plugins from directories, environments, and
  packages without being reinstalled, with a 2026-11-26 addendum on confining a child
  process and on what identifies a clone

- [Setup flows for `metab` and the native macOS app](research/research-2026-11-11-uv-and-macos-app-install.md):
  the CLI-first and app-first install paths

- [Post-load performance survey](research/research-2026-11-26-post-load-performance.md):
  startup, golden-backed HTTP and Chrome diagnostics, and live GitHub observations

- [Apparent UI performance for the native app](research/research-2026-11-11-ui-apparent-performance.md):
  what makes the app feel instant, and the evidence behind the stable-layout plan

- [Native app server topology, lifecycle, and agent handoff](research/research-2026-11-10-native-app-server-topology.md):
  one server per folder, warm switching, and handing pages to agents

- [Native macOS app: shells, uv runtimes, and CLI layering](research/research-2026-11-08-macos-app-packaging.md):
  the AppKit shell over `metab` and how it finds a runtime

- [Git status and dirty working-tree browsing](research/research-2026-08-26-git-status-and-dirty-working-trees.md):
  input to the Git status plan

- [fdu and Metabrowser inventory-engine alignment](research/research-2026-08-23-fdu-metabrowser-inventory-engine.md):
  the provider contract the fdu engine will implement; its adoption plan is superseded
  by the fdu rebuild plan

- [Mermaid diagram support](research/research-2026-08-21-mermaid-diagram-support.md):
  input to the Mermaid plan

- [Markdown link navigation across repository browsers](research/research-2026-08-13-markdown-link-navigation.md):
  link dialects and resolution rules, input to the navigation extensions plan

- [Fuzzy file ranking](research/research-2026-07-31-fuzzy-file-ranking.md): the Quick
  Search matcher’s ranking contract and measurements

- [Browser contributor toolchain and distribution](research/research-2026-07-18-browser-contributor-toolchain.md):
  when to evaluate TypeScript, Vite, and Vitest for the raw-source browser build

### Archived Research

- [File patch formats](research/archive/research-2026-08-19-file-patch-formats.md): the
  compatibility survey behind File Diff Format v1
- [Desktop app packaging](research/archive/research-2026-08-16-desktop-app-packaging.md):
  the three-platform survey, superseded for macOS by the native app research
- [Repository cache and open from a Git URL](research/archive/research-2026-08-11-repo-cache-and-git-url-open.md):
  input to the repository library and thin-mirror plans
- [A high-performance file roll-up engine](research/archive/research-2026-08-06-file-rollup-engine.md):
  a pointer to the full research, which lives in the fdu repository
- [Diff view spike results](research/archive/research-2026-07-18-diff-view-spike-results.md):
  July 2026 prototype timings, kept for provenance
- [Web diff viewer architecture and intermediate representations](research/archive/research-2026-07-17-web-diff-viewer-architecture.md):
  the layered model that became File Diff Format v1
- [VS Code extension host](research/archive/research-2026-07-17-vscode-extension-host.md):
  a draft design that no plan adopted

## Reviews

- [Technical review of the collection documents brainstorm](reviews/review-2026-11-20-collection-documents-technical.md):
  where the brainstorm’s first draft failed against the object model plans and the code,
  and the smallest first step the reviewer would take
- [Bead and spec audit, 2026-11-14](reviews/review-2026-11-14-bead-and-spec-audit.md):
  every bead closed, updated, or held in the audit after 0.12.0, with its evidence
- [Changes to existing behavior in the v0.12 stack](reviews/review-2026-10-01-v012-changes-to-existing-behavior.md):
  each intended change to v0.11.0 behavior with its changelog entry, pull request, and
  check, and the unintended differences the landing gate found
- [Per-layer review ledger for the v0.12 stack](reviews/review-2026-10-01-v012-stack-review-ledger.md):
  the review each pull request had, its findings and their disposition, and CI on each
  head
- [Test-suite baseline for the v0.12 test review](reviews/review-2026-10-01-test-suite-baseline.md):
  suite size and CI time at three points, with the command behind each figure
- [Inventory stack merge readiness](reviews/review-2026-09-07-inventory-stack-merge-readiness.md):
  the final review of the inventory-engine stack, with serving measurements in
  [`reviews/evidence/`](reviews/evidence/)
- [The pluggable inventory engine](reviews/review-2026-08-31-pluggable-inventory-engine.md):
  defects found while merging the engine stack and a measured regression against `main`
- [Delivery order for Git status, the repository cache, and providers](reviews/review-2026-08-27-delivery-order-for-status-cache-and-providers.md):
  the plans checked against the stated priority order
- [Independent design review of the status, cache, and provider plans](reviews/review-2026-08-27-independent-design-review.md):
  a second opinion on the same material
- [Repository-library phasing and GitHub content model](reviews/review-2026-08-26-repository-library-and-github-model.md):
  separating generic Git caching from GitHub integration
- [Load-time performance and the distance still to cover](reviews/review-2026-08-22-load-time-performance.md):
  the six-round load-time work, its findings, and candidate hypotheses

## QA Runs

The first two are current checklists; the dated runs after them are records.

- [Manual browser checks](qa/qa-2026-11-14-manual-browser-checks.md): what only a person
  in a real browser can judge, run before each release on the public-safe manual corpus
- [macOS app hand checks](qa/qa-macos-app-hand-checks.md): what AppKit, WebKit, and
  macOS decide, checked against a built app after a change to the behavior they cover
- [Files totals layout, 2026-11-16](qa/qa-2026-11-16-files-totals-layout.md): the
  measurements behind the Files totals’ layout rule, before and after, in Chrome
- [WebKit measurement gate, 2026-11-11](qa/qa-2026-11-11-webkit-measurement-gate.md):
  the app’s WebKit run against Chrome’s large-content bounds, which failed, with every
  figure and the print and drop checks
- [0.12.0 release preparation](qa/qa-2026-11-07-v012-release-preparation.md): the
  integrated candidate, installation evidence, and release gates before the 0.12.0 tag
- [v0.12 alpha acceptance on the integrated stack](qa/qa-2026-09-24-v012-alpha-acceptance.md):
  an installed-wheel run of the manual matrix, with per-row results
- [v0.12 repository library and HTML trust](qa/qa-2026-09-19-v012-repository-library.md):
  the step-by-step acceptance procedure those runs followed

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
