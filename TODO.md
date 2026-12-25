# Roadmap

The [project index](docs/project/README.md) links active, done, paused, and superseded
plans. The plans hold the decisions and acceptance criteria.
Beads track the work.

## Release State

The published CLI is
[0.18.0](https://github.com/jlevy/metabrowser/releases/tag/v0.18.0). The native alpha
(`macos-v0.1.0`) was qualified against CLI 0.17.0. Signed macOS distribution has its own
[publishing plan](docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md).
See [CHANGELOG.md](CHANGELOG.md) and [the release queue](changelog.d/README.md) for
merged changes that have yet to ship.

## Active Work

| Workstream | Governing plans and tracking |
| --- | --- |
| Native macOS and delivery | [Native app](docs/project/specs/active/plan-2026-11-10-native-macos-app.md) (`mb-1apq`), [CLI and app handoff](docs/project/specs/active/plan-2026-11-17-open-anything-from-cli-and-app.md) (`mb-jl8o`), and [publishing](docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md) (`mb-1d8p`). The CLI can present to the app or browser. Registered-root reuse and signed distribution remain open. |
| Inventory and live files | [Swappable inventory backend on fdu](docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md) (`mb-14ro`). The Python provider ships. The replacement plan starts with the contract and conformance work. |
| Performance | [Performance campaigns](docs/project/specs/active/plan-2026-11-14-performance-campaigns.md), [load time](docs/project/specs/active/plan-2026-08-21-load-time-performance.md) (`mb-48vd`), [apparent performance](docs/project/specs/active/plan-2026-11-11-ui-apparent-performance.md) (`mb-mpo0`), [post-load performance](docs/project/specs/active/plan-2026-11-26-post-load-performance.md) (`mb-ih4a`), [flat-tree costs](docs/project/specs/active/plan-2026-09-15-flat-tree-delivery-cost.md) (`mb-odrb`), and [visible-first prefetch](docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md) (`mb-fnfr`). |
| Repository library | [Repository library and Git URLs](docs/project/specs/active/plan-2026-08-11-open-repo-from-git-url.md) (`mb-0ybg`). Mirror acquisition, pinned reading, cache inventory, and explicit cleanup ship. Catalog and generic refresh, repository switching, SSH acquisition, and large repositories remain tracked. |
| Git history and comparisons | [General diff rendering](docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md) (`mb-ypme`) and [working-tree status and diffs](docs/project/specs/active/plan-2026-08-26-git-status-and-working-tree-diffs.md) (`mb-097x`). Commits and comparison views ship. Working-tree groups and the general `/compare/` route remain planned. |
| Pull requests and stacks | [Merge readiness](docs/project/specs/active/plan-2026-11-26-pull-request-merge-readiness.md) (`mb-u16j`) and [draft guide validation](docs/project/specs/active/plan-2026-11-24-guided-reviews-skill.md) (`mb-uqwl`). Stack Overview, guided reviews, and readiness verdicts ship. Workload tuning and checking a guide before publication remain open. |
| Quick Search | [File search](docs/project/specs/active/plan-2026-07-17-scalable-file-search.md) (`mb-qlsx`). File and pull-request completions ship. Server-side filename and full-text providers remain open. |
| Views and extension contracts | [Plugin sources and isolation](docs/project/specs/active/plan-2026-11-12-plugin-sources.md) (`mb-xbw3`), [object model](docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md) (`mb-aumr`), [structured views](docs/project/specs/active/plan-2026-11-26-structured-data-views.md) (`mb-wb0x`), and [SoftSchema collections](docs/project/specs/active/plan-2026-11-26-softschema-collection-tables.md) (`mb-zuiq`). Tables and structured views ship. Isolation, model changes, and large-collection work remain active. |
| Agent and operational views | [Agent operations](docs/project/specs/active/plan-2026-11-19-agent-operations-views.md) (`mb-elct`) and [structured event logging](docs/project/specs/active/plan-2026-11-19-structured-event-log.md) (`mb-i2i1`). Catalogs, session views, event reports, Pulls operational status, `Details`, truthful writer health, in-UI reset, and Doctor compatibility checks ship. Measurement and timeline follow-ups remain open. |
| Verification and CI | [Functional UI parity](docs/project/specs/active/plan-2026-09-10-functional-ui-cli-parity.md) (`mb-n9xg`) and [Fast CI](docs/project/specs/active/plan-2026-11-16-fast-ci.md) (`mb-3mqe`). The parity gates and measured CI sharding ship. Remaining coverage, runtime costs, and branch protection stay open. |
| Demos | [Shared demo toolkit](docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md) (`mb-jg41`). The demo adapter runs against the vidtk preview. |

## Follow-Ups to Delivered Work

- [Badge, chip, and icon system rigor](docs/project/specs/done/plan-2026-12-24-badge-chip-and-icon-system-rigor.md)
  has landed in formal stack #1197 (`mb-sxf3`).
- [Navigation history stack stabilization and macOS native polish](docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md)
  has landed in formal stack #942 (#930, #940, #941, #1209; `mb-b4sq` closed; superseded
  draft #927 closed). Optional SoftSchema `pinned_index` closed-scope/cross-thread
  hardening stays in `mb-sysg`.
- [Status messages, error surfacing, and compatibility rigor](docs/project/specs/done/plan-2026-12-23-status-errors-and-compatibility-rigor.md)
  has landed in formal stacks #1159, #1176, and #1180 (`mb-wsly` closed; separate
  earlier follow-ups `mb-bgev` and `mb-y7x1` remain tracked independently).
- [Subcommand CLI redesign and systematic output formats](docs/project/specs/done/plan-2026-12-23-metab-cli-redesign.md)
  and
  [global CLI settings](docs/project/specs/done/plan-2026-11-30-global-cli-settings.md)
  have landed (`mb-p573`, `mb-anv9`, and `mb-ctmg` closed).
  Publish the next CLI minor release first, then qualify and ship the matching macOS app
  release.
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
  tracked. Hosted review anchors (`mb-rldc`), local timeline commits (`mb-g47g`), GitHub
  issues (`mb-9rrc`), and GitLab (`mb-51uj`) are separate work.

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
