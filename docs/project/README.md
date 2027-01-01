# Project Design and Plans

For a first look at Metabrowser, start with
[Metabrowser Concepts](../metabrowser-concepts.md) or the
[guide to browsing files](../reference-files.md).
For a change to the implementation, use the
[architecture overview](../metabrowser-architecture.md) to find the layer that owns it.

| Question | Where to look |
| --- | --- |
| How does a subsystem work, and which code implements it? | [Architecture](#architecture) and the [file formats](#formats) |
| What is being built or tracked right now? | `tbd list --specs` and [`specs/active/`](specs/active/) |
| Where is earlier work recorded? | [Project records](#project-records) (`specs/done/`, `specs/paused/`, `specs/archive/`, `research/`) |
| What manual checks apply before a release? | [Current QA checklists](#current-qa-checklists) |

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
- [SQLite architecture](architecture/arch-sqlite.md): taxonomy of external read-only
  SQLite readers and internal `LOCAL_SQLITE_POOL` WAL caches, separate-database rules,
  hardened WAL and schema admission contracts, `DirLock` recovery, large-payload
  separation, and network-filesystem safety
- [Repository stores and cache layout](architecture/arch-repository-stores.md): layout,
  identity, record contracts, locks, and the sweep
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

## Current QA Checklists

- [Manual browser checks](qa/qa-2026-11-14-manual-browser-checks.md): what only a person
  in a real browser can judge, run before each release on the public-safe manual corpus
- [macOS app hand checks](qa/qa-macos-app-hand-checks.md): what AppKit, WebKit, and
  macOS decide, checked against a built app after a change to the behavior they cover

## Project Records

Dated specifications, research briefs, reviews, and historical QA runs live in the
directories below. Each file states its own status in its `**Status:**` header, and
`tbd list --specs` reports active plans alongside their tracking beads, so this index
does not duplicate per-record summaries.

- **Active plans:** [`specs/active/`](specs/active/)
- **Completed plans:** [`specs/done/`](specs/done/)
- **Paused plans:** [`specs/paused/`](specs/paused/)
- **Superseded plans:** [`specs/archive/`](specs/archive/)
- **Research briefs:** [`research/`](research/) and
  [`research/archive/`](research/archive/)
- **Reviews and evidence:** [`reviews/`](reviews/) and
  [`reviews/evidence/`](reviews/evidence/)
- **Historical QA runs:** [`qa/`](qa/)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
