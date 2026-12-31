# Roadmap

The [project index](docs/project/README.md) links active, done, paused, and superseded
plans. The plans hold the decisions and acceptance criteria.
Beads track the work.

## Release State

[CLI 0.19.0](https://github.com/jlevy/metabrowser/releases/tag/v0.19.0) and the
[macOS 0.2.0 alpha](https://github.com/jlevy/metabrowser/releases/tag/macos-v0.2.0) are
the current published pair.
The app on `main` needs the pending CLI 0.20.0 for background font downloads.
Publish and verify the CLI before qualifying the planned signed and notarized 0.3.0
image. Follow the
[publishing plan](docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md)
(epic `mb-i2tn`). See [CHANGELOG.md](CHANGELOG.md),
[the CLI release queue](changelog.d/README.md), and
[the native release queue](apps/macos/changelog.d/README.md) for merged changes that
have yet to ship.

## Active Work

| Workstream | Governing plans and tracking |
| --- | --- |
| Native macOS and delivery | [Native app](docs/project/specs/active/plan-2026-11-10-native-macos-app.md) (`mb-1apq`), [CLI and app handoff](docs/project/specs/active/plan-2026-11-17-open-anything-from-cli-and-app.md) (`mb-jl8o`), and [publishing](docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md) (`mb-i2tn`, `mb-r3gg`). Ad hoc signed alphas `macos-v0.1.0` and `macos-v0.2.0`, GitHub O5/O4 environment protections (`mb-o68b`), desktop handoff, Setup and Doctor, and cached mirror restore ship. CI signing credentials are configured (`mb-22t3`). The owner’s local signing rehearsal (`mb-6hsz`), notarized `macos-v0.3.0` (`mb-r3gg`), and registered-root reuse remain open. |
| Inventory and live files | [Swappable inventory backend on fdu](docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md) (`mb-14ro`). The Python provider ships, and Phase 0 steps 0.1 and 0.2 have landed. Remaining contract alignment, conformance, and vendoring stay open. |
| Performance | [Performance campaigns](docs/project/specs/active/plan-2026-11-14-performance-campaigns.md) (`mb-mpo0`), [load time](docs/project/specs/active/plan-2026-08-21-load-time-performance.md) (`mb-ww58`, `mb-48vd`), [apparent performance](docs/project/specs/active/plan-2026-11-11-ui-apparent-performance.md) (`mb-mpo0`), [post-load performance](docs/project/specs/active/plan-2026-11-26-post-load-performance.md) (`mb-ih4a`), [flat-tree costs](docs/project/specs/active/plan-2026-09-15-flat-tree-delivery-cost.md) (`mb-odrb`), and [visible-first prefetch](docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md) (`mb-fnfr`). |
| Repository library and cache | [Repository library and Git URLs](docs/project/specs/active/plan-2026-08-11-open-repo-from-git-url.md) (`mb-k7zy`, `mb-0ybg`) and [cache format isolation](docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md) (`mb-x0ay`, `mb-9oao`). Mirror acquisition, pinned reading, cache inventory, explicit cleanup, and format-keyed GitHub stores (Phases 1–2, #1236) ship. Format leases, idle collection, catalog refresh, SSH acquisition, and large repositories remain open. |
| Git history and comparisons | [General diff rendering](docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md) (`mb-ypme`), [rendered diff parity](docs/project/specs/active/plan-2026-12-04-rendered-diff-parity.md) (`mb-oj6w`), and [working-tree status and diffs](docs/project/specs/active/plan-2026-08-26-git-status-and-working-tree-diffs.md) (`mb-097x`). Commits, comparison views, and rendered diff Layers 1–3 ship. Complete Full Documents, commit rendering parity, working-tree groups, and `/compare/` remain open. |
| Pull requests and stacks | [Merge readiness](docs/project/specs/active/plan-2026-11-26-pull-request-merge-readiness.md) (`mb-u16j`) and [draft guide validation](docs/project/specs/active/plan-2026-11-24-guided-reviews-skill.md) (`mb-uqwl`). Stack Overview, guided reviews, readiness verdicts (including superseded cancelled-run filtering in #1259), and unified Pulls/Issues list chrome with flicker-free tab switching (#1265) ship. Workload tuning and checking a guide before publication remain open. |
| Quick Search | [File search](docs/project/specs/active/plan-2026-07-17-scalable-file-search.md) (`mb-qlsx`). File, pull-request, and issue completions ship. Server-side filename and full-text providers remain open. |
| Views and extension contracts | [Plugin sources and isolation](docs/project/specs/active/plan-2026-11-12-plugin-sources.md) (`mb-xbw3`), [object model](docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md) (`mb-g5d8`), [structured views](docs/project/specs/active/plan-2026-11-26-structured-data-views.md) (`mb-wb0x`), [SoftSchema collections](docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md) (`mb-zuiq`), and [standalone table and SoftSchema overhaul](docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md) (`mb-fys4`). Tables, structured views, and Object Model Phase 1 ship. Isolation, Phases 2–4 model adapters, standalone table fixes/formats, honest SoftSchema discovery/projection, and large-collection work remain active. |
| Agent and operational views | [Agent operations](docs/project/specs/active/plan-2026-11-19-agent-operations-views.md) (`mb-elct`) and [structured event logging](docs/project/specs/active/plan-2026-11-19-structured-event-log.md) (`mb-i2i1`). Catalogs, session views, event reports, Cloud Status MenuMeters popover with `/api/health` activity telemetry (#1242), provider-agnostic `API`/`Git Sync`/`Local` taxonomy, fixed-height request bricks, square fixed-width status badges, and layout-stable popover tabs (#1262, #1260), truthful writer health, in-UI reset, and Doctor compatibility checks ship. Measurement and timeline follow-ups remain open. |
| Verification and CI | [Functional UI parity](docs/project/specs/active/plan-2026-09-10-functional-ui-cli-parity.md) (`mb-n9xg`) and residual CI maintenance follow-ups (`mb-3mqe`, `mb-m4ct`) following the delivered [fast two-minute CI and release overhaul](docs/project/specs/done/plan-2026-12-23-fast-ci-and-release-engineering.md). Parity migration, runtime tuning, and owner branch protection stay open. |
| Demos | [Shared demo toolkit](docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md) (`mb-jg41`) and [README demo release artifact](docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md) (`mb-3fy1`). The demo is published on the `demos` release using locked `vidtk-cli`; `v0.15.0` test-asset cleanup, Safari verification, fdu migration, and release re-recording remain open. |

## Follow-Ups to Delivered Work

- [Instant navigation and smooth large-page scrolling](docs/project/specs/done/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md)
  and
  [Phase 2 surface retention architecture](docs/project/specs/done/plan-2026-12-29-phase2-surface-retention-architecture.md)
  have landed across all five performance-loop phases (#1302, Stack #1314, Stack #1321,
  #1331, Stack #1337, Stack #1346, and Stack #1350; `mb-5j51`, `mb-mbf4`, `mb-wki1`,
  `mb-mjc0`, `mb-y04k`, `mb-25nv`, and `mb-w4kd` closed).
  Quiet-desktop paired `wkprobe.mjs` and `click-audit.mjs --backend macos` captures
  remain tracked in `mb-fs7m`.
- [Design-system cleanup, consistent Issue and PR presentation, structured events model, and infinite-scrolling feed](docs/project/specs/done/plan-2026-12-29-events-model-and-activity-feed.md)
  has landed across #1296–#1299 and #1304–#1306 (`mb-o1k5` closed), with follow-up UI
  consistency fixes in #1303, #1308, and #1309. Next-phase inline tally formatting
  harmonization across tabs, choosers, chips, and summaries remains tracked separately
  in `mb-un65`.
- [Optical vertical alignment and View on GitHub button polish](docs/project/specs/done/plan-2026-12-28-optical-vertical-alignment-and-github-button.md)
  (`mb-fs7w`, `mb-pkkb`, `mb-ykf7` closed) and
  [Pulls and Issues overview page navigation and parity](docs/project/specs/done/plan-2026-12-28-pulls-and-issues-overview-pages.md)
  (`mb-g06n`, `mb-zyh8`, `mb-mfu6` closed) have landed.
- [Online performance and offline graceful handling](docs/project/specs/done/plan-2026-12-25-online-offline-graceful-handling.md)
  has landed in #1232, #1238, and #1240–#1244 (`mb-wh0i` closed), with post-merge
  concurrency, Cloud Status taxonomy/fixed-brick, and meter-stability follow-ups in
  #1264, #1262, and #1260. Two post-merge P3 follow-up bugs (`mb-gum4` and `mb-6hxi`)
  remain tracked independently.
- [GitHub issues browsing and pull request parity](docs/project/specs/done/plan-2026-12-24-github-issues-and-pr-parity.md)
  has landed across three stacks (#1200–#1204, #1212–#1216, and #1218–#1220; `mb-hbtv`
  closed), with unified Pulls/Issues empty-state and tally chrome plus flicker-free
  cross-tab switching in #1265 (`mb-anlr`, `mb-nzhc`, and `mb-vijg` closed).
  Three small follow-ups (`mb-14z0`, `mb-03dc`, and `mb-1w9n`) remain tracked
  independently.
- [Badge, chip, and icon system rigor](docs/project/specs/done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md)
  has landed in formal stack #1197 (`mb-sxf3`), followed by nav-header hover-border
  unification (#1260, `mb-uhj1`), square static status badges (#1262, `mb-8ywo`), and
  square chart and legend color swatches (#1263, `mb-mp9s`).
- [Navigation history stack stabilization and macOS native polish](docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md)
  has landed in formal stack #942 (#930, #940, #941, #1209; `mb-b4sq` closed; superseded
  draft #927 closed). Optional SoftSchema `pinned_index` closed-scope/cross-thread
  hardening stays in `mb-sysg`.
- [Fast two-minute CI and release engineering overhaul](docs/project/specs/done/plan-2026-12-23-fast-ci-and-release-engineering.md)
  has landed in #1151, #1157, #1165, #1166, and #1167, with both credential-free release
  rehearsals verified green.
  Owner-only branch protection (`mb-m4ct`) and residual CI maintenance follow-ups remain
  under `mb-3mqe`.
- [Status messages, error surfacing, and compatibility rigor](docs/project/specs/done/plan-2026-12-23-status-errors-and-compatibility-rigor.md)
  has landed in formal stacks #1159, #1176, and #1180 (`mb-wsly` closed; separate
  earlier follow-ups `mb-bgev` and `mb-y7x1` remain tracked independently).
- [Subcommand CLI redesign and systematic output formats](docs/project/specs/done/plan-2026-12-23-metab-cli-redesign.md)
  and
  [global CLI settings](docs/project/specs/done/plan-2026-11-30-global-cli-settings.md)
  have landed (`mb-p573`, `mb-anv9`, and `mb-ctmg` closed).
  The redesigned CLI shipped in 0.19.0 with macOS alpha 0.2.0.
- [Repository pulse, contributors, activity feed, issues, and comprehensive overviews](docs/project/specs/done/plan-2026-12-14-repository-pulse-and-overview.md)
  has landed across Phases 0–5 (`CATALOG_SCHEMA = 9`, `mb-6xlj` closed).
  CLI 0.19.0 shipped schema 9. Keep its identity and the
  [migration from released catalogs](docs/project/specs/active/plan-2026-12-25-cache-format-isolation-and-seamless-refetch.md#released-versions)
  when removing unused upgrade paths (`mb-6f7f`).
- [Cache cleanup](docs/project/specs/done/plan-2026-12-01-cache-cleanup-cli.md),
  [directory content for plugins](docs/project/specs/done/plan-2026-11-30-directory-content-for-plugins.md),
  and
  [Setup and Doctor](docs/project/specs/done/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md)
  have landed. The remaining manual Setup walkthrough stays in `mb-v3ll`.
- [Tabular data](docs/project/specs/done/plan-2026-11-19-tabular-data-and-live-sqlite.md)
  and
  [Mermaid rendering](docs/project/specs/done/plan-2026-08-21-mermaid-diagram-rendering.md)
  have landed. The plans link the remaining table work and Mermaid Full comparison
  follow-up.
- [Pull-request checkout support](docs/project/specs/done/plan-2026-11-02-pr-review-mirror-and-checkout.md)
  and [whole-stack review](docs/project/specs/done/plan-2026-11-24-stack-review.md) have
  landed. Store conversions, large-repository deepening, and stack measurements remain
  tracked. Hosted review anchors (`mb-rldc`), local timeline commits (`mb-g47g`), and
  GitLab (`mb-51uj`) are separate work.

## Paused Designs and Backlog

The [paused plans](docs/project/README.md#paused-plans) retain the earlier designs for
file editing, editor plugins, action menus, navigation extensions, Recent directory
items, and API schemas.
App and CLI Open Recent list previously opened roots.
The paused Recent plan concerns recently modified directories inside one root.

Other backlog items include native links for file-tree rows, a peer Files listing view,
multiplexed live tails, a generic writer event log, archive and container browsing, and
a VS Code host. Trusted-profile Content Security Policy remains tracked under `mb-gluj`.
The engineering ratchets cover the remaining scoped Python, JavaScript, and Biome
exceptions.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
