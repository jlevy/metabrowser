---
title: Standalone Table Platform and SoftSchema Layering Overhaul
description: Bottom-to-top technical audit and phased plan for Metabrowser's standalone tabular data platform and the SoftSchema collection layer built on top of it.
date: 2026-12-30
status: Implemented
---
# Feature: Standalone Table Platform and SoftSchema Layering Overhaul

**Date:** 2026-12-30 (last updated 2026-12-31)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Implemented across Phases 1–4 (consolidates and supersedes remaining
unshipped work across
[SoftSchema Collection Tables](plan-2026-11-26-softschema-collection-tables.md) under
`mb-zuiq` and table-adjacent items in
[Shared Values, Tree, and Source Views](plan-2026-11-26-structured-data-views.md) under
`mb-wb0x`)

## Overview

Metabrowser’s tabular browsing stack serves two distinct audiences that must stay
cleanly separated:

1. **Standalone tabular data users** who open CSV/TSV files, JSON/YAML record lists,
   JSONL/NDJSON streams, SQLite databases, and fSQLite stores without ever using
   SoftSchema.
2. **SoftSchema collection users** who maintain folders of hundreds to thousands of
   Markdown, YAML, and JSON artifacts bound to compiled schemas, with cross-table
   references, validation verdicts, and rich prose bodies.

A bottom-to-top review of the current stack—from file and folder discovery through
caching, table-source adapters, query execution, wire contracts, browser state, and
CSS—shows that the core plugin boundary (`table_source.py` + `builtin_plugins/table/`
underneath `delimited`, `structured`, `sqlite`, `fsqlite`, and `softschema`) is sound in
intent, but has accumulated critical correctness bugs, dishonest folder offers that
produce empty `"No SoftSchema records in this folder."` tabs, silent failures on
gitignored and sharded directories, schema-projection regressions, standalone tabular
coverage gaps, and subtle contract mismatches across adapters.

This plan fixes the **standalone Table platform first**, expands standalone format
coverage (JSONL/NDJSON and envelope-wrapped YAML/JSON record lists), and then rebuilds
the **SoftSchema layer cleanly on top** of the shared Table and Structured primitives
without leaking SoftSchema assumptions down into core table code.

## Goals

- **Clean two-layer architecture.** The `table` plugin and `table_source.py` protocol
  remain 100% SoftSchema-agnostic and independently valuable for CSV/TSV, JSON/YAML,
  JSONL/NDJSON, SQLite, and fSQLite.
  The `softschema` plugin layers purely on top via documented protocol and SDK extension
  points, and remains optional.
- **Honest folder offers by construction.** Never show a folder **Table** tab that opens
  to `"No SoftSchema records in this folder."`, and never omit the **Table** tab on a
  folder holding real SoftSchema records (including gitignored run folders and deeply
  sharded subdirectories).
- **Consistent, bug-free query and live-refresh semantics across every table source.**
  Align filtering, searching, sorting, null/absent handling, pagination cursors, live
  watches, Pause behavior, error recovery, and cache eviction across `delimited`,
  `structured`, `jsonl`, `sqlite`, `fsqlite`, and `softschema`.
- **First-class standalone tabular browsing.** Support `.jsonl`/`.ndjson` streams and
  envelope-wrapped YAML/JSON record lists (single- and multi-list documents) directly in
  the standalone table stack, alongside improved search, enum/boolean filters, clickable
  URLs, typed list chips, and copy/export ergonomics.
- **Readable, linked SoftSchema tables and records.** Preserve authored column order and
  schema semantics (`$defs`/`$ref` enums, scalar lists, schema titles, URL formats,
  non-`id` primary keys and nested/list cross-table references), auto-open single-table
  collections, deliver the Collection Overview and SoftSchema Record View on shared
  structured-data excerpts, and connect standalone SoftSchema files back to their
  collections.
- **Disciplined, demand-driven performance at every scale.**
  1. **Zero cross-format interference:** tabular data in a folder never delays or slows
     down opening or rendering Markdown, source code, diffs, Git history, or any other
     view in that folder or elsewhere.
  2. **Instant at small scale, predictable at large scale:** datasets under ~1,000
     records feel effectively instant, and collections of many thousands to 100,000+
     records scale smoothly with O(page) work per interaction.
  3. **Automatic, browsing-triggered work:** costly operations (indexing sibling
     folders, fetching pages, continuing deep filtered scans, building sort indexes,
     materializing full records and bodies) trigger automatically as the user opens a
     table, scrolls, sorts, or inspects a row—without manual pagination hoops.
  4. **Browser-side retention and clean cache invalidation:** loaded tables, catalogs,
     schemas, and surfaces stay warm in the browser when switching between tables or
     subfolders in the same collection, backed by Metabrowser’s server and disk caches
     with strict, auditable invalidation rules.
- **Full verification parity.** Close unit, golden, real-Chrome, benchmark, and
  documentation gaps across both standalone tables and SoftSchema collections.

## Non-Goals

- **In-browser editing or writing back repairs.** Metabrowser remains read-only for
  tables and SoftSchema collections; `softschema repair` and `softschema conform` remain
  CLI write tools.
- **Executing user Python or JavaScript models.** Collection validation continues to use
  compiled JSON Schema documents only.
- **Domain-specific styling or custom dashboards in core.** Contract-specific colors,
  charts, and domain cards belong in downstream plugins built on `window.metabrowser`.
- **SQL query editors or arbitrary cross-source joins.** Filtering, sorting, search, and
  declared/inferred foreign-key navigation cover browsing without turning the table view
  into a SQL workbench.
- **Merging the Annotated Collection Format (`metabrowser.collection:Collection/v1`).**
  Guided-review / curated-reference collections (`mb-2sft`) are a distinct document
  format tracked separately under
  [Collection Format](../../architecture/arch-collection-format.md).

## Background: Bottom-to-Top Audit Findings

Inspection of `src/metabrowser/table_source.py`, `src/metabrowser/file_watches.py`,
`src/metabrowser/server.py`,
`src/metabrowser/builtin_plugins/{table,delimited,structured,sqlite,fsqlite,softschema}/`,
and real-world repositories containing both standalone tabular data and
multi-thousand-record SoftSchema collections surfaced five classes of concrete problems.

### 1. Folder Offer Dishonesty and Discovery Failures (`softschema`)

Real-world repositories routinely trigger both **false-positive** offers (showing a
folder **Table** tab that says `"No SoftSchema records in this folder."`) and
**false-negative** offers (hiding the **Table** tab on folders with over a thousand
SoftSchema records):

- **Blind `schemas/` directory trigger (`softschema/offer.py`).** `_schema_folder()`
  returns true for any folder containing a child directory named `schemas` or
  `_schemas`, even when it holds plain JSON Schemas with no `x-softschema` metadata or
  compiled SoftSchema schemas with zero instance records in that subtree.
- **Substring marker collision (`softschema/offer.py`).** `has_schema_marker()` tests
  `b"softschema:" in prefix or b'"softschema"' in prefix` without excluding
  `*.schema.{yaml,yml,json}` files or matching key boundaries.
  Every compiled schema carrying `x-softschema:`—and any JSON/YAML fixture or package
  manifest mentioning `"softschema"` in prose or dependencies—triggers a false offer
  (reproducible even on Metabrowser’s own `src/metabrowser/data/cache-format/`
  directory).
- **Blanket descendant cache pollution (`softschema/indexer.py`).** `has_collection()`
  returns true for every directory under any previously indexed collection root
  (`folder.is_relative_to(root)`), lighting up the **Table** tab on unrelated sibling
  folders (`tests/`, `web/`, `docs/`, empty directories) that hold zero records.
- **Offer vs. scan `.gitignore` contradiction (`softschema/offer.py`, `indexer.py`).**
  `offers_collection()` does not consult `make_ignore_filter()`, while
  `collection_root()` and `CollectionIndex._refresh()` unconditionally filter
  `prefix / path` through `IgnoreMode.default`. When a user explicitly navigates into a
  gitignored output directory (such as local run snapshots holding 1,600+ valid
  SoftSchema records), the **Table** tab is offered, ancestor `_schemas/` resolution
  fails, and the scanner skips every file—displaying
  `"No SoftSchema records in this folder."` on a complete multi-table collection.
- **BFS entry starvation on sharded directories (`softschema/offer.py`,
  `pinned_index.py`).** `_samples()` shares one flat `OFFER_ENTRY_LIMIT` across the
  opened folder and 1-level child directories.
  A folder sharded across more than `OFFER_ENTRY_LIMIT` entity subdirectories (for
  example, 120 entity folders holding 1,440 monthly records) spends its entire entry
  budget listing subdirectory names without opening a single file, so
  `offers_collection()` returns `False`.
- **Hidden schema pointers skipped (`softschema/offer.py`, `pinned_reader.py`, upstream
  `softschema.collection._walk`).** Records whose explicit `softschema.schema` points
  into a dot-directory (such as `.state/schemas/...`) fail schema discovery because
  directory walks skip all dot-prefixed entries, marking every record `unbound` and
  filling `$problems`.
- **Missing folder tab keyboard shortcut (`softschema/manifest.toml`).** Folder
  **Table** declares no `key`, unlike every other folder view (`o`, `m`, and so on).

### 2. Standalone Table Platform Bugs and Contract Drift (`table`, `delimited`, `structured`, `sqlite`, `fsqlite`)

Verified bugs affecting standalone table users regardless of SoftSchema:

- **Clearing filters on a back-reference-filtered table returns HTTP 400.**
  `withoutFilter(state)` in `table/table-model.js` clears `filters`, `q`, and `ref`, but
  leaves `state.via` set; `table_source.py` rejects `via` without `ref` with
  `400 bad_query`.
- **Dead live-busy error handling.** `sqlite/source.py` emits `code = "source_busy"` and
  `fsqlite/store.py` emits `code = "snapshot_moved"`, while `table-model.js`
  `liveFailure()` checks `code === "busy"`.
- **Live refresh on an open record wipes good data on transient failure and ignores
  Pause.** `table-view.js` fires `showRecord(..., again=true)` without awaiting it, uses
  the mount `abort.signal` instead of `liveLoading.signal`, and calls
  `recordPane.replaceChildren(...)` on error instead of keeping the last good record
  with a warning notice.
- **Structured `Copy record` permanently breaks with HTTP 409 after a live edit.**
  `structured/index.js` pins the initial `ctx.raw.mtime_hash` into
  `createStructuredPageReader()`; after `watchFile()` refreshes rows, `nodes_route.py`
  rejects every copy request against the stale revision.
- **Columns and rightmost header menus overflow offscreen and detach on horizontal
  scroll.** `showMenu()` in `table-view.js` sets `left` from `anchor.left` with no
  right-edge clamping even though `.table-columns-button` is flush-right, and
  `onScroll()` neither closes nor repositions an open menu.
- **Multi-filter URLs silently dropped; clickable cells ignore `filterable`.**
  `table_source.py` supports multiple `f.<field>` predicates (such as numeric/date
  ranges), whereas `table-model.js` deduplicates filters into a single `Map` entry per
  field. Conversely, `presentCell()` makes enum and boolean cells clickable without
  checking `field.filterable`, producing `400 bad_query` on non-filterable columns.
- **Pinned first column breaks row highlight.** `.table-pinned tbody tr > :first-child`
  in `table/styles.css` hard-codes `background: var(--bg)`, punching a hole through
  hover, focus, and selection row backgrounds.
- **Empty `contains:` matches `NULL` and absent cells in memory sources.**
  `table/memory.py` evaluates `"" in (text or "")` as true, contradicting SQLite’s
  `NULL` exclusion.
- **Delimited byte-cap cut inside quotes drops an extra valid row (or the header).**
  `delimited/source.py` `_read_records()` catches `csv.Error` when `has_more` is true
  and then still pops the last complete record.
  Separately, `record()` bounds `extra` values per element rather than across the list.
- **SQLite/fSQLite pagination, scan, and polling defects:**
  - `sqlite/reader.py` uses `LIMIT limit` instead of `LIMIT limit + 1`, triggering a
    spurious extra worker RPC on every exact-multiple page.
  - Filtered scans on exact `FILTER_SCAN_ROWS` tables falsely report `reason="budget"`;
    a positive `_count` with a 0-match scan displays contradictory status, warning, and
    empty messages simultaneously; search on tables with no text columns performs futile
    scans; `joinPage()` never upgrades `count_complete` on the final page and drops
    `next.skipped`; live positional drift returns `422 source_unreadable` instead of
    `generation_moved`.
  - `fsqlite/source.py` implements `generation()` through `open_store()`, which executes
    a full SQLite worker IPC (`fsqlite_identity`) and catalog query on every 1-second
    `file_watches.py` poll, violating `TableSource.generation()`’s stat-only contract.
- **Cache lifecycle and memory bounds:** `structured/parser.py` `_PAYLOAD_CACHE` has no
  byte cap and is never cleared on root switches; `RECORDS_CACHE`, `PARSE_CACHE`, and
  `softschema` `_PROJECTIONS` are never cleared on root switches; `table-view.js`
  `cards` cache has no eviction and is never invalidated on live SQLite/fSQLite updates;
  `memory.py` `sort_index()` holds `table.lock` across the entire key build and sort.
- **Container child presentation gaps.** SQLite/fSQLite child tables render with a
  generic `file` icon and `0 B` in `static/view-header.js`, show an empty icon slot in
  the nav tree, lack a `← Tables` parent link, and omit `renderJson` so JSON columns
  display as single-line strings in the record inspector.

### 3. Standalone Tabular Format and UX Gaps

Users working with ordinary data files outside SoftSchema hit clear limitations:

- **No standalone JSONL/NDJSON table view.** Plain `.jsonl`/`.ndjson` files of JSON
  objects have no `TableSource` adapter unless claimed by a specialized log plugin.
- **Envelope-wrapped YAML/JSON record lists cannot use the Table grid.** Real-world YAML
  and JSON files overwhelmingly wrap arrays of records inside a metadata object (for
  example `{format: ..., definitions: [...]}` or `{annual: [...], quarterly: [...]}`).
  `structured` currently delegates to `mountTable` only for bare top-level arrays,
  forcing wrapped arrays into repetitive vertical `[0]`/`[1]`/`[2]` key-value blocks in
  `Values`. Multi-document YAML streams also flip representation across
  `projection_byte_limit("yaml")`.
- **Search and filter ergonomics.** Quick search `q` in `table/memory.py` checks only
  `type == "text"` columns (silently missing dates, numbers, booleans, and lists) with
  no UI hint of which columns were searched; the header filter form shows a plain text
  box for enum/boolean columns, leaves the value input visible for
  `is null`/`is not null`, hides `contains` for `date`/`datetime`/`unknown`/`list`
  fields, and has no toolbar `Clear all` control when multiple chips are active.
- **Rich cell rendering and inspector ergonomics.** `TableField.format` (`url`/`uri`,
  `email`) is emitted on the wire but ignored by `table-model.js`; scalar lists
  serialize as raw JSON or comma-joined text; the record inspector has no Prev/Next row
  stepping, no Copy-field/Copy-record control, no blob truncation note, no narrow-pane
  single-column fallback, and no toolbar Copy/Export menu; keyboard navigation cannot
  reach position permalinks and lacks `/`, `Escape` (clear selection), and `Space`
  shortcuts.
- **Design-system and accessibility drift.** `.table-fit-note` mixes
  `--ui-small-font-size` next to `--body-font-size` `.table-status`;
  `--table-line-height` is hard-coded to `20px` instead of adapting to active fontsets;
  `.table-head-menu` uses raw `"▾"` instead of the shared toggle chevron; empty states
  diverge across `table-view.js`, `sqlite/tables-view.js`, and `softschema/index.js`;
  `softschema/index.js` marks error notices `role="status"` instead of `role="alert"`
  and stops polling permanently without a Retry control.

### 4. SoftSchema Projection, Schema Semantics, and Experience Gaps

Even on valid SoftSchema folders where discovery succeeds, the projection degrades
real-world usability:

- **Alphabetical column scramble and noisy `$state`.** Compiled JSON Schemas sort
  `properties` alphabetically; `softschema/source.py` reads schema properties before
  observed record key order and forces `("name", "title", "id", "$state")` first.
  On typical 20–35 field schemas whose keys are named `entity_id`, `term_id`, or
  `record_id` with labels like `label` or `short_name`, `$state` (identically `"valid"`
  on every row) occupies column 1 while sparse alphabetical fields fill columns 2–12 and
  core identity and headline columns are hidden past `_PAGE_COLUMNS`.
- **Lost `$defs`/`$ref` metadata.** `softschema/source.py` calls
  `iter_fields(include_refs=False)`, which skips `$ref: "#/$defs/..."` resolution in
  `SchemaView`. Every enum compiled from a shared model loses `enum`, `json_type`,
  `title`, and `description`.
- **Scalar arrays flattened to unfilterable `"json"`.** `TableField.list` is never set
  even though `SchemaView` already extracts `item_type`, `item_format`, and
  `item_pattern`, forcing schema authors to maintain duplicate `*_csv` shadow fields
  just to display or filter lists.
- **Cross-table references restricted to literal `"id"` and top-level scalars.**
  `_locations()` indexes only `row.values.get("id")`. Multi-table collections using
  `entity_id`, `term_id`, `record_id`, or `source_id` resolve zero links and zero
  back-references. Array-of-IDs and nested references are unindexed; `schema.key` and
  `schema.referenced_by` are always empty; `record()` scans all rows of all tables
  linearly on every click; and backlink UI lines print raw contract IDs instead of table
  labels.
- **Protocol and numeric edge bugs in `softschema/source.py`.** `NaN` corrupts sort
  order; `±Infinity` breaks page-2 cursors; all-null or mixed integer/real unbound
  fields become `"json"` (unfilterable, monospaced, demoted); truncated nested values
  drop their `{json}` wrapper; `root == served_root` builds `"./..."` paths in
  `source_wire`; sort indexes are omitted from `_Projection.held_bytes` and never trim
  `_PROJECTIONS`.
- **`$problems` ranking and `unbound` noise.** `"$problems"` sorts before contract IDs,
  placing **Problems** first in the catalog even when the only issue is a valid record
  whose schema lives in a sibling package.
- **Dual polling bypasses Pause.** `softschema/index.js` polls every `REFRESH_POLL_MS`
  and calls `mounted.refresh()` independently of `table-view.js`’s `watchFile()` loop,
  so pausing the Live pill still overwrites the table.
- **Unfinished UX promised in the 2026-11-26 spec.** Single-table folders force an extra
  click through a 1-row catalog (`?table=` empty-value hack also conflicts with API
  validation, and `?table=unknown` falls back silently); the rich Collection Overview
  (`mb-75do`), SoftSchema Record View with Markdown body, per-field errors/repairs,
  `$defs` sub-tables, and shared `mountStructuredExcerpt` (`mb-tb49`), and single-file
  SoftSchema awareness (for standalone `.md`, `.yaml`, and `.schema.yaml` files) remain
  unbuilt.

### 5. Scale, Caching, Tests, and Documentation Drift

- **Silent disk-cache failure past `_SNAPSHOT_VALUE_MAX_BYTES`.**
  `softschema/indexer.py` serializes the whole `CollectionScan` into one SQLite TEXT
  cell capped at `_SNAPSHOT_VALUE_MAX_BYTES`. Medium-large collections (~5,000 records,
  ~46 MiB serialized) silently fail `_save()`, set `cache_available = False`, and
  re-scan cold on every restart.
- **Cold-start latency, progress blindness, and lock hazards.** Pure-Python YAML cold
  scans take tens of seconds on 1,600–5,000 files while `paths_checked` stays frozen
  after discovery (and is always `0` on Git pins, `mb-odgs`, `mb-9qud`);
  `CollectionIndex.stop()` runs under module `_LOCK` (`mb-33l2`); `pinned_index.py` has
  closed-scope/cross-thread teardown hazards (`mb-sysg`).
- **Unbounded browser row retention (`mb-gvew`).** `table-model.js` appends every
  fetched page without eviction, risking heap growth and browser scroll-height limits on
  large SQLite and future staged SoftSchema tables.
- **Test and doc gaps.** There is zero real-Chrome coverage of SoftSchema folder tables,
  only four unit tests in `tests/test_softschema_table_source.py`, no diagnostic fixture
  (`mb-vz0s`), and stale/contradictory docs across `arch-plugin-system.md`,
  `arch-views-models-routes.md` (duplicate `sqlite` row),
  `docs/plugin-sdk-reference.md`, `arch-parity-registry.md`, and
  `plan-2026-11-26-softschema-collection-tables.md`.

## Design

### Architecture: Strict Two-Layer Separation

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ Layer B: SoftSchema Plugin (optional, built-in `softschema`)            │
│   requires = ["structured", "table"]                                    │
│   • Honest folder discovery & collection root (ignore-aware, sharded)   │
│   • Staged/durable collection index & incremental refresh               │
│   • Schema projection ($defs/$ref, column order, lists, multi-key refs) │
│   • Collection Overview, SoftSchema Record detail (body/errors/repairs) │
│   • Single-file SoftSchema record & schema affordances                  │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ uses only documented TableSource protocol,
                                │ TableField/TableRecord wire fields, and
                                │ table + structured JS SDK exports
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ Layer A: Standalone Table Platform (SoftSchema-agnostic)                │
│   Core protocol: `src/metabrowser/table_source.py`                      │
│   Shared UI & routes: `builtin_plugins/table/`                          │
│     • Routes: /api/plugin/table/{tables,schema,rows,record,card}        │
│     • Shared query engine (`memory.py`), pure model (`table-model.js`), │
│       grid + toolbar + inspector (`table-view.js`), `table-catalog.js`  │
│   Standalone format adapters (zero dependency on `softschema`):         │
│     • `delimited`  (.csv, .tsv, .psv)                                   │
│     • `structured` (.json, .yaml, .yml — bare & envelope record lists)  │
│     • `jsonl`      (.jsonl, .ndjson — generic record streams)           │
│     • `sqlite`     (.sqlite, .sqlite3, .db, ...)                        │
│     • `fsqlite`    (fsqlite.json snapshot stores)                       │
└─────────────────────────────────────────────────────────────────────────┘
```

**Layering invariants:**

1. **`table_source.py` and `builtin_plugins/table/` never import or mention
   SoftSchema.** Every new protocol capability (for example `TableRecord.body_markdown`,
   `TableField.format` rendering, `TableField.list` chips, multi-filter predicates,
   `BackrefCount.table_label`, or optional record-panel section hooks in `mountTable`)
   is generic and usable by any built-in or external table plugin.
2. **Omitting `builtin_plugins/softschema/` leaves every standalone tabular workflow
   intact.** `tests/test_plugin_public_api.py` continues to enforce both zero eager
   `softschema` imports and full standalone functionality without the plugin.
3. **One folder-source dispatch path.** Retire the legacy sync `offer` branch in
   `table_source.py` once all folder sources use `directory_offer` (`DirectoryRef`), and
   give `mountTable()` a generic multi-table scope contract (`tableId`,
   `catalogAddress`, `openTableAddress`, `liveSource`) shared cleanly by container
   sources (SQLite/fSQLite, multi-list YAML/JSON) and folder sources (SoftSchema, future
   folder-tabular sources).

### Performance Architecture, Demand-Driven Loading, and Cache Invalidation

Performance is designed by construction around four explicit invariants—each paired with
a concrete mechanism and a repeatable benchmark gate rather than post-hoc tuning.

#### Principle 1: Zero Cross-Format Interference

Tabular data in a folder must never add measurable latency, startup cost, CPU
starvation, or memory bloat to Markdown, source code, diffs, treemaps, or Git views:

- **Sub-millisecond folder offers on `/api/file`.** `_views_for_directory()` runs
  `offers_directory()` on every folder open before returning the folder envelope.
  The offer predicate stays strictly bounded (small fixed cap on `scandir` and `open`
  syscalls measured before committing constants, reading at most `SNIFF_BYTES` per
  sampled file), **never** imports `softschema`, `jsonschema`, or `ruamel.yaml`,
  **never** touches SQLite, and **never** starts a background index.
- **Strictly lazy activation and on-demand assets.** `table`, `delimited`, `sqlite`,
  `fsqlite`, and `softschema` JS/CSS remain strictly in the on-demand asset tier
  ([asset loading tiers](../../architecture/arch-browser-shell.md#asset-loading-tiers)),
  keeping zero bytes on the eager startup path (`devtools/check_startup_scripts.py`). A
  SoftSchema collection scan begins only when a user opens the **Table** tab or hits a
  table/collection API route.
- **Server CPU and GIL isolation.** Heavy background indexing must not starve concurrent
  `/api/file`, Markdown, or Git requests:
  - Make C-first YAML parsing the safe default (`mb-j39d`, releasing the GIL during C
    parsing and delivering a measured 4–7× speedup over pure-Python `ruamel.yaml`), and
    fast-path `.json` artifacts through stdlib `json.loads`.
  - Release locks before I/O and sorting (`memory.py` per-column sort-index build
    outside `table.lock`, `softschema/indexer.py` `CollectionIndex.stop()` outside
    `_LOCK`, `mb-33l2`).
  - Cancel or deprioritize in-flight cold scans when the user leaves the folder or
    switches roots. If profiling on 5,000+ record corpora still shows GIL contention on
    concurrent `/api/file` latency, isolate large collection builds in a bounded worker
    subprocess following `src/metabrowser/sqlite_readers.py`.
- **Stat-only live watches and root-switch memory release.** `TableSource.generation()`
  performs only stat/header checks (`fsqlite` no longer runs SQLite worker IPC every
  second), and every server table cache (`PARSE_CACHE`, `RECORDS_CACHE`,
  `_PAYLOAD_CACHE`, `_NODES_PARSE_CACHE`, `_PROJECTIONS`) enforces measured byte caps
  and clears cleanly via `register_root_callback`.

#### Principle 2: Predictable Scaling Tiers (Instant Small Data, Smooth Multi-Thousand+ Scale)

| Scale tier | Typical workload | Latency & memory design |
| --- | --- | --- |
| **Small (<1,000 records)** | CSV/TSV/JSONL/JSON files, small SQLite tables, typical SoftSchema subfolders (`glossary/`, `companies/`, experiment logs) | **Effectively instant:** cold scan of opened folder completes in well under a few hundred milliseconds (C-first YAML / fast JSON, focused-folder-first); warm revisits paint in <1–2 frames from browser retention or <20 ms from server/SQLite cache; grids up to `WHOLE_TABLE_MAX_ROWS` draw whole with zero layout thrash. |
| **Medium (1,000–10,000 records)** | Multi-table SoftSchema knowledge bases (`1,600–5,000+` files across sibling folders), multi-megabyte CSV/JSONL/SQLite files | **Immediate opened-folder first page, background completion:** opened folder publishes its first usable rows first while sibling-folder validation and collection-wide link indexing finish in the background; normalized SQLite cache handles arbitrary collection sizes without hitting `_SNAPSHOT_VALUE_MAX_BYTES`; warm stat walk + SQLite read serves first page with zero artifact content reads; single-file edits update only the affected row and edges. |
| **Large (10,000–1,000,000+ records)** | Large SQLite/fSQLite databases, wide delimited/JSONL streams, future large SoftSchema trees | **O(page) work and bounded memory end to end:** schema-first catalog + disk-backed indexed SQLite queries on the server; windowed DOM rendering with bounded decoded-page eviction and scroll-segment rebasing in `table-model.js` (`mb-gvew`, following `static/git-history-window.js`) so heap and frame time stay flat regardless of scroll depth. |

#### Principle 3: Demand-Driven Automatic Loading Triggered by Browsing

Costly work runs **automatically when user navigation demands it**—never eagerly before
it is needed, and never gated behind manual pagination buttons (consistent with Design
System Principle 6, [No manual pagination](../../../design-system.md#principles)):

- **Opened-folder-first cold indexing.** When a user opens **Table** on a subfolder
  inside a multi-folder collection (for example a 38-record or 120-record subfolder
  inside a 5,000-record collection root), scan and publish the opened folder’s files
  first so rows appear immediately while sibling folders index and resolve cross-table
  links in the background, smoothly upgrading counts and references as generations
  publish.
- **Scroll-driven streaming and eviction.** Scrolling down any windowed table
  automatically fetches the next page ahead of the viewport (`READ_AHEAD_ROWS`) and
  evicts distant pages past the retained-row budget while keeping page-cursor anchors so
  scrolling back up refetches seamlessly without losing place.
- **Automatic bounded search continuation (retiring manual `"Continue search"` loops).**
  When a deep filtered scan on SQLite or a large source hits its per-request scan slice
  without filling a page yet, automatically continue issuing bounded follow-up slices
  while the tab is visible and active—showing live progress (for example
  `"Searching… 24,576 rows checked"`) and a **Stop** control—rather than halting after
  each slice and making the user repeatedly click `"Continue search"`.
- **Lazy per-column indexes, on-demand detail, and intent-driven prefetch.**
  - Sort indexes build only for the column the user actually sorts, never upfront for
    every column.
  - Full record payloads, Markdown bodies, and large nested values materialize on demand
    when a row is opened (never held uncompressed for thousands of unread rows in the
    grid projection).
  - Reference hover cards load on pointer/focus intent (`CARD_DELAY_MS`) and cache by
    `generation`.
  - Nested structured `Values` and inline sub-tables expand lazily as branches open or
    scroll into view.

#### Principle 4: Browser Retention and Three-Tier Cache Invalidation

Navigating among tables in the same folder (`Table A` ↔ `← Tables` ↔ `Table B`), among
sibling subfolders in one collection (`companies/` ↔ `company-months/` ↔ `glossary/`),
or from a table row to its source file and Back should paint immediately without
redundant re-fetches or DOM teardown—while never serving stale data.

- **Browser-side retention (`MetabrowserSurfaceStore` + per-collection table cache):**
  - Integrate folder and file table surfaces cleanly with
    [`surface-store.js`](../../../../src/metabrowser/static/surface-store.js)
    ([Phase 2 surface retention architecture](../done/plan-2026-12-29-phase2-surface-retention-architecture.md)),
    verifying `suspend()`/`resume()` keeps the live grid, scroll offset, active filters,
    and selection intact when switching to a source file or sibling view tab and
    returning.
  - Inside `softschema/index.js`, replace unconditional `mounted?.dispose()` on every
    table switch with a **bounded per-collection mounted-table LRU** (retaining a small
    measured number of recently visited tables’ suspended hosts, or their decoded schema
    + first-page query cache, keyed by `(path, table, generation)`). Switching between
      tables in the same folder or following a cross-table link and pressing Back
      resumes on the next frame with zero network round-trips when `generation` matches.
  - Key browser-cached schemas, catalogs, and hover `cards` by
    `(sourceIdentity, tableId, generation)` under strict LRU bounds.

- **Explicit three-tier cache invalidation matrix:**

| Tier | Cache & location | Cache key | Invalidation / refresh triggers |
| --- | --- | --- | --- |
| **Tier 0 (Browser)** | `MetabrowserSurfaceStore` hosts, per-collection table LRU, `cards` / schema cache (`table-view.js`, `softschema/index.js`) | `(subjectIdentity, path, tableId, generation, query)` | SSE `file.changed` / inventory change / collection `generation` advance (paints retained view immediately on `resume()`, then validates generation via lightweight check / ETag `304` and live-merges changes via `liveMerge` + row flash); `head_moved` / ref switch; manual Refresh; root switch / `goHome()`. Theme/fontset changes invalidate layout metrics (`chPx`, `rowHeight`) only—not cached data. |
| **Tier 1 (Server RAM)** | `PARSE_CACHE`, `RECORDS_CACHE`, `_PAYLOAD_CACHE`, `_NODES_PARSE_CACHE`, `_PROJECTIONS` | `(subjectIdentity, path, storage_tag / content_generation / collection_generation, policy)` | O(1) `(dev, ino, size, mtime_ns)` stat or Git blob OID mismatch on every request; `register_root_callback` full clear on root switch; `CacheUseScope` / storage-lease release (`409 source_changed`) on Git pins; strict per-cache entry + measured byte LRU eviction. |
| **Tier 2 (Durable Disk)** | Normalized SQLite plugin cache in `plugins/softschema/<key>.sqlite` via `LOCAL_SQLITE_POOL` | `(cache_schema_version, softschema_version, served_root, collection_root, ignore_policy_id)` | **Per-file stat diff:** each file row records `(path, dev, ino, size, mtime_ns, ctime_ns, schema_digest, bound_contract)`; watcher events and coalesced stat walks re-read only changed files and remove deletions only after a complete scope listing. **Reverse schema index:** editing a schema revalidates only records bound to that schema plus fallback-unbound records for its contract. **Atomic generation commit:** one SQLite transaction bumps `published_generation` so `tables`, `schema`, `rows`, `record`, `card`, and `referenced_by` always agree. **Maintenance & recovery:** version/policy mismatch, corruption, `metab cache clean`, or in-UI `Reset saved data` (`cli/cache_maintenance.py`) drops and rebuilds cleanly without failing requests. Pinned Git revisions stay immutable by `(source_identity, commit/tree OID)` under LRU caps. |

### Component Designs

#### 1. Standalone Table Core and Query Semantics (Layer A)

- **Multi-filter state and query parity.** Replace `Map<field, filter>` in
  `table-model.js` with an ordered list of `{field, op, value}` predicates (preserving
  repeated `f.<field>` query params in `rowsParams` as arrays so range filters like
  `f.revenue=ge:1000&f.revenue=lt:5000` round-trip through URLs and chips).
  Fix `withoutFilter(state)` to clear `via: undefined`, add a toolbar `Clear all`
  control when two or more filters/search are active, and gate clickable cell filters
  strictly on `field.filterable`.
- **Consistent search (`q`) and `contains` semantics.**
  - Extend `table/memory.py` `_search_test()` and `sqlite/source.py` search to inspect
    all searchable scalar and list fields (`text`, `date`, `datetime`, `integer`,
    `real`, `boolean`, `unknown`, and scalar `list`), reporting `searched` fields
    clearly and surfacing searched-column context in the search input tooltip and empty
    state.
  - Fix empty `contains:` in `memory.py` to exclude `NULL` and absent cells (matching
    SQLite). Enable `contains` in `filterForm` for `text`, `date`, `datetime`, `unknown`,
    and `list` fields; omit `<`/`≤`/`>`/`≥` for `boolean` and `json`; render `<select>`
    for `boolean` and `enum` fields; and hide/disable the value input when `null` or
    `notnull` is selected.
- **Live updates, Pause, and error resilience.**
  - Align error codes: `table-model.js` `liveFailure()` handles `"source_busy"`,
    `"snapshot_moved"`, `"not_found"`, and `"table_not_found"`.
  - Await `showRecord(..., again=true)` inside `liveRefresh()`, wire it to
    `liveLoading.signal` so Pause cancels it immediately, and keep the last rendered
    record visible with a warning banner on transient live refresh errors.
  - Invalidate `cards` when `page.generation` changes (and bound `cards` with a small
    LRU cap).
  - Allow `mountTable()` callers with their own refresh coordinator (such as
    SoftSchema’s folder index) to pass an explicit `liveMode` / `watchPath` option so
    only **one** refresh loop runs and Pause cleanly gates every refresh path.
  - Fix `fsqlite/source.py` `generation()` to compute `store_generation()` from bounded
    filesystem reads of the marker and `current` pointer alone (no worker RPC or catalog
    query).
- **SQLite, Delimited, and Memory Engine fixes.**
  - `sqlite/reader.py`: fetch `LIMIT limit + 1` to compute `more` exactly; fix exact
    `FILTER_SCAN_ROWS` boundary so complete scans do not emit `reason="budget"`;
    short-circuit empty-search-column queries without scanning; emit `generation_moved`
    cleanly when a positional row drifts; reconcile `joinPage()` to update
    `count_complete` when `next_after` becomes `null` and accumulate `skipped`.
  - `delimited/source.py`: distinguish `csv.Error` at a byte-cap truncation from an
    unpopped partial row so complete rows (and headers) are never dropped; cap total
    `extra` bytes in `record()`; claim `.psv` (pipe-delimited) alongside `.csv`/`.tsv`
    to match `recommended-file-types.toml` (or align the taxonomy).
  - `table/memory.py`: build sort keys outside `table.lock` (using per-column
    single-flight events) so concurrent requests reading other columns never stall.
  - Register `register_root_callback` cleanup for `PARSE_CACHE`, `RECORDS_CACHE`,
    `_PAYLOAD_CACHE`, and `_PROJECTIONS`, and add a measured byte bound to
    `structured/parser.py` `_PAYLOAD_CACHE` (plus fix `mb-1sbb` and `mb-hs06`).
- **Grid, Cell Rendering, Menus, Inspector, and Design System.**
  - **Rich cells:** Render `field.format` in `{"url", "uri"}` as safe clickable links
    (scheme-allowlisted `http:`/`https:`, opening externally with `rel="noopener"`),
    `TableField.list = true` scalar arrays as compact inline chips/tags (with chip-click
    `contains` filter when filterable), and `json` cells with compact structured
    previews in the grid and shared `mountStructuredExcerpt` in the record inspector
    (including for SQLite and fSQLite!).
  - **Menus and layout:** Clamp `showMenu()` horizontally and vertically within
    `.table-view` (flipping left-aligned from the right edge for flush-right buttons
    like Columns), close header menus on horizontal scroll, add a quick filter input
    inside the Columns menu when a table has many fields, sync checkboxes when the last
    column unchecks back to defaults, fix `.table-pinned` hover/focus/selection cell
    background layering, measure `--table-line-height` dynamically from the active
    fontset (invalidating `chPx` and `rowHeightMeasured` on fontset/resize changes), and
    avoid permanently locking column widths from a narrow initial filtered view.
  - **Inspector and navigation:** Add Prev/Next row stepping, Copy field and Copy record
    controls (fixing `structured` Copy-record revision drift by reading the current live
    generation), blob truncation notes, responsive single-column `<dl>` on narrow panes,
    a toolbar Copy/Export menu (TSV/CSV/JSON of visible/filtered rows), keyboard
    shortcuts (`Escape` clears selection, `Space` toggles row selection, position link
    reachable in roving focus—leaving global `/` and `T` reserved for Quick Search), and
    proper container-child header icons, `← Tables` parent links, and omitted `0 B` size
    on SQLite/fSQLite child tables.
  - **Design-system alignment:** Unify empty states across `table`, `sqlite`, and
    `softschema`; align `.table-fit-note` font size with `.table-status`; replace
    hard-coded SVGs/glyphs (`REMOVE_GLYPH`, `"▾"`) with shared icon catalog entries;
    ensure `role="alert"` and `Retry` actions on errors.

#### 2. Standalone Tabular Formats: JSONL/NDJSON and Envelope-Wrapped Record Lists (Layer A)

- **Generic JSONL/NDJSON TableSource (`jsonl` or `delimited`/`structured` extension):**
  - Claim generic `.jsonl` and `.ndjson` files at priority 0 (so higher-priority
    event-log adapters such as Claude/Codex agent logs keep precedence) when leading
    non-blank lines parse as JSON objects.
  - Stream-parse within measured byte/row/cell bounds (matching `delimited` and
    `structured` bounds), infer column types across `RECORDS_TYPE_SAMPLE_ROWS`, preserve
    malformed lines honestly (as diagnostic rows or bounded unreadable count), and serve
    the standard **Table** (`v`) + **Source** (`s`) views through `mountTable()`.
- **Envelope-wrapped YAML/JSON record lists (`structured`):**
  - Detect homogeneous arrays of mappings nested 1–2 levels inside a top-level mapping
    (for example `{metadata..., items: [{...}, ...]}` or
    `{softschema: ..., roster: {..., companies: [{...}, ...]}}`) in
    `structured_nodes.py`.
  - In `Values`, render an expanded array of homogeneous mappings with a compact
    sub-table preview AND an **“Open as table”** action that mounts `mountTable()`
    scoped to that array path (addressable via `?table=<json-pointer>`).
  - For a file whose primary payload is one wrapped record list (or several named record
    lists), expose those lists through `RecordListSource.tables()` so
    `metab api /api/plugin/table/tables?path=<file>` and the browser share one canonical
    multi-table model—matching SQLite and SoftSchema by construction.
  - Unify multi-document YAML mapping stream handling across `structured_nodes.py` and
    `structured/offer.py` so representation never flips across `projection_byte_limit`.

#### 3. Honest SoftSchema Discovery, Clean Projection, and Views (Layer B)

- **Offer and discovery rules (`softschema/offer.py`, `pinned_index.py`,
  `indexer.py`):**
  1. **Exclude schema definitions from record sniffing.** Reject
     `*.schema.{yaml,yml,json}` filenames before sniffing, and require a real top-level
     `softschema:` YAML key or JSON `"softschema"` key (never substring-matching
     `x-softschema:` or prose).
  2. **Retire blind `_schema_folder()` offers.** A directory named `schemas/` or
     `_schemas/` is a *schema-root hint* during `collection_root()` resolution,
     **never** an independent trigger to offer the **Table** tab when no records exist.
  3. **Make `has_collection()` scope-honest.** Check whether the already-indexed
     collection’s published snapshot actually contains at least one table/record under
     `folder` before returning true—never returning true for every descendant of a root.
  4. **Fix BFS starvation on sharded directories.** Replace the single flat entry
     counter with a bounded two-tier probe: scan direct files first, then sample bounded
     child directories (up to a small depth and per-child file cap, e.g., 2 levels × a
     handful of files per sampled directory, bounded by total stat/read caps measured in
     a benchmark) so a folder with 120 ticker/entity subdirectories discovers records in
     milliseconds without scanning the whole tree.
  5. **Resolve the `.gitignore` contradiction.** Define ignore filtering **relative to
     whether the opened directory itself is already ignored**: when a user explicitly
     opens a directory inside a gitignored subtree (such as `runs/...`), apply
     `.gitignore` rules only for patterns nested *below* that root (plus always-skip
     noise like `.git`, `node_modules`, `__pycache__`, `.venv`), and use the exact same
     policy in `offers_collection()`, `collection_root()`, and `scan_collection()`.
  6. **Support explicit hidden schema pointers.** When a sampled or scanned record
     declares an explicit relative `softschema.schema` inside a dot-directory (such as
     `.state/schemas/foo.schema.yaml`), load that verified in-root schema path directly
     without opening general dot-directory traversal.
  7. **Give folder `Table` a keyboard shortcut.** Assign `key = "v"` in
     `softschema/manifest.toml` (matching `delimited`, `sqlite`, and `fsqlite` **Table**
     and conflict-free with every folder view and global shell key, verified by
     `tests/test_keymap.py` and documented in `docs/reference-keyboard-shortcuts.md`).
- **Schema projection, column ordering, and cross-table references
  (`softschema/source.py`):**
  - **Resolve `$defs`/`$ref` per top-level field.** Resolve each top-level property’s
    `$ref` (including nullable `anyOf: [{$ref: ...}, {type: null}]`) via `SchemaView`
    without flattening nested objects into top-level columns, recovering every enum,
    type, format, title, and description.
  - **First-class scalar lists.** Map JSON Schema `array` with scalar `item_type` onto
    `TableField(type=item_type, list=True, filterable=True, sortable=False)` so list
    columns render as chips and filter via `contains` natively.
  - **Authored-order + smart default columns.** Derive field order from:
    1. Identity and label fields first (`id` or contract-primary `*_id`, then
       `name`/`title`/`label`/`short_name`),
    2. Authored record key order (the first-seen order across records, weighted by
       schema `required` and `x-softschema` tier/group metadata when present) rather
       than compiled-schema alphabetical order,
    3. Non-null coverage weighting so predominantly-populated columns precede
       mostly-null optional columns within `_PAGE_COLUMNS`,
    4. `$state` automatically omitted from default columns when 100% of rows in the
       table are `valid` (still available in the Columns menu and surfaced first
       whenever any row is `repaired`, `invalid`, or `unbound`).
  - **Generalized cross-table references and O(1) backlinks.**
    - Identify each table’s key field(s): explicit `x-softschema` key annotation if
      present, else literal `"id"`, else a single unique non-null `*_id` field shared
      across all rows of the contract (populating `TableSchema.key` and `TableField.key`
      honestly!).
    - Index scalar, scalar-list (`related_term_ids`), and nested object references into
      an in-memory (and Phase 4 SQLite) adjacency map during projection build, so
      `TableSchema.referenced_by`, `record().referenced_by`, and `ref=` queries run in
      O(matching rows) instead of scanning every row of every table.
    - Prefer schema `title` for `_table_label()` when concise and unambiguous, and
      attach human `table_label` to `BackrefCount` so backlink sections never display
      raw contract URIs.
  - **Honest `$problems` and unbound-record handling.** Sort `$problems` after contract
    tables, separate genuine errors (`invalid`, `malformed`, `unreadable`,
    `duplicate_id`, `schema_invalid`) from informational `unbound` records (so a valid
    contract-only document whose schema lives in another package does not dominate a
    folder with a spurious `#1 Problems` table), and support an optional served-root
    schema-catalog lookup when a record has no `schema:` pointer.
  - **Fix numeric/wire edge cases.** Map `NaN` to `NULL_KEY`, decode `±Infinity` via
    `memory.cursor_number`, infer all-null/mixed unbound fields as `text`/`unknown`
    (never `"json"`), keep bounded structured previews for large nested values,
    normalize root-level `source_wire` paths (`root == served_root`), and include
    `memory.index_bytes()` in `_Projection.held_bytes` with `_PROJECTIONS.trim()`.
- **SoftSchema Views and Single-File Integration (`softschema/index.js`, `markdown/`,
  `structured/`):**
  - **Single-table auto-open and clean URLs.** When a folder exposes exactly one table
    (ignoring empty `$problems`), open that table directly instead of a 1-row catalog;
    replace the invalid `?table=` empty-query trick with the standard `#table` folder
    view fragment already supported by `preferredView()` in `plugin-sdk-views.js`
    (#1323); display a clear not-found notice with a link to the catalog when
    `?table=<unknown>` names no table.
  - **Collection Overview (`GET /api/plugin/softschema/describe` + catalog enhancement,
    `mb-75do`).** For multi-table folders (or when clicking `← Tables`), show collection
    root, build/cache status, contract tables with row counts, validation-state pills,
    bound schema paths, and a dedicated Problems section when issues exist.
  - **SoftSchema Record View (`mb-75do`, `mb-tb49`).** Layer over `table-view.js`’s
    record panel via generic record-view hooks: render nested values with shared
    `mountStructuredExcerpt` (Values/Tree/Source, marking repaired/conformed
    provenance), show inline per-field validation errors and a collapsible Repairs
    summary, render object-list fields as compact sub-tables, and render Markdown
    frontmatter records’ document body below the fields using the shared Markdown
    renderer.
  - **Single-file SoftSchema awareness.** When a standalone `.md` or `.yaml`/`.json`
    SoftSchema record is opened directly in the Files tree, show a subtle metadata strip
    identifying its contract, validation verdict, and a one-click **“Open in table”**
    link to its folder’s Table view at `?table=<contract>&record=<key>`. When a
    `*.schema.{yaml,yml,json}` file with `x-softschema` is opened, offer a compact
    schema field summary alongside Values/Tree/Source.

#### 4. Durable Scale, Indexing, Parity, and Docs (Layers A + B)

- **Replace the single-cell snapshot cache (`softschema/indexer.py`).** Store indexed
  files, schemas, projected rows, and reference edges in normalized SQLite tables inside
  `plugins/softschema/<root-hash>.sqlite` (retiring `_SNAPSHOT_VALUE_MAX_BYTES` for the
  whole scan while keeping per-row SQLite value limits bounded).
  This eliminates silent cache loss on 5,000-record collections immediately and forms
  the exact durable storage foundation for incremental single-file refresh (`mb-h7t1`,
  `mb-wst8`, `mb-phci`, `mb-oxds`).
- **Progress and concurrency hygiene.** Report parse/validation progress during cold
  scans on both local and pinned readers (`mb-odgs`, `mb-9qud`), move
  `CollectionIndex.stop()` outside `_LOCK` (`mb-33l2`), and harden `pinned_index.py`
  teardown (`mb-sysg`).
- **Bounded browser page eviction (`table-model.js`, `mb-gvew`).** Adopt a measured
  retained-row budget with cursor anchors and scroll-segment rebasing (following
  `static/git-history-window.js`) in the shared `table` plugin so SQLite, delimited,
  JSONL, and SoftSchema tables all scroll continuously across 100,000 to millions of
  rows within bounded browser heap.

### API Changes

All changes are internal contracts updated together in lockstep commits (with
`PLUGIN_SDK_VERSION` bumped if any `window.metabrowser` export signature changes):

- **`TableField` / `table_source.py`:** No breaking removals.
  `format` (already emitted) is now honored by `table-model.js`; `BackrefCount` gains
  optional `table_label: str | None`; `TableRecord` gains optional
  `body_markdown: str | None` and per-field
  `field_diagnostics: Mapping[str, tuple[str, ...]]` (or served via the optional
  `softschema/describe` hook—see Open Questions).
- **`/api/plugin/table/*`:** Existing 5 routes stay unchanged; repeated `f.<field>`
  query parameters (already parsed by `parse_table_query`) are now emitted and preserved
  by `table-model.js`; `structured` multi-table files support `?table=<pointer>` via the
  same parameter grammar used by folder sources (or container child paths—see Open
  Questions).
- **`/api/plugin/softschema/describe`:** New read-only hook returning bound schema field
  metadata, `$defs` descriptions, validation state summaries, and schema bindings for
  the Collection Overview and SoftSchema Record View (with matching `metab api` golden
  and parity row in `arch-parity-registry.md`).
- **Folder Table view URL:** Use the standard `#table` folder-view fragment already
  supported by `preferredView()` in `plugin-sdk-views.js` (#1323) for the catalog view,
  retiring the invalid empty `?table=` parameter.

## Implementation Plan

Work is organized into four minimal, independently shippable phases—each a focused PR or
small stack, keeping standalone Table improvements completely decoupled from SoftSchema.

### Phase 1: Standalone Table Platform Correctness, Query Semantics, and UX Polish

Zero SoftSchema dependency; improves CSV/TSV, JSON/YAML record lists, SQLite, and
fSQLite immediately.

- [x] **Fix protocol, state, and live-refresh bugs:** `withoutFilter` `via` cleanup;
  multi-filter `parseState`/`rowsParams` parity; `field.filterable` check on clickable
  cells; `liveFailure` for `source_busy`/`snapshot_moved`; awaited/cancellable live
  record refresh preserving last-good content; generation-keyed LRU `cards` and schema
  cache; structured `Copy record` live-revision fix; `fsqlite` stat-only `generation()`;
  `register_root_callback` cache cleanup and `_PAYLOAD_CACHE` byte cap; `memory.py`
  per-column sort-index locking outside `table.lock`.
- [x] **Fix adapter edge cases and demand-driven search continuation:** empty
  `contains:` NULL exclusion in `memory.py`; delimited quoted byte-cap truncation and
  total `extra` record byte cap; SQLite `LIMIT + 1`, exact-`FILTER_SCAN_ROWS` boundary,
  contradictory 0-match/`_count` messaging, no-text search short-circuit, `joinPage`
  `count_complete` and `skipped`, positional `generation_moved`; replace manual
  `"Continue search"` pauses in `table-view.js` with automatic bounded continuation
  showing live progress and a **Stop** control while the tab is visible.
- [x] **Upgrade standalone Table UI and design-system compliance:** right-edge menu
  clamping and horizontal-scroll close; Columns-menu search filter and checkbox reset
  sync; `.table-pinned` row highlight fix; fontset-responsive `--table-line-height` and
  metric invalidation; search across all scalar/list types with UI hint; enum/boolean
  filter selectors, hidden value input for valueless ops, `contains` on
  dates/lists/unknown, and toolbar `Clear all`; clickable `url`/`uri` cells, typed
  `list` chips, and SQLite/fSQLite `renderJson` with child-table header icon,
  `← Tables`, and no `0 B`; record Prev/Next, Copy field/record, blob truncation note,
  responsive narrow layout, toolbar Copy/Export; keyboard shortcuts (`Escape`, `Space`,
  position link focus); unified empty states, shared icons, and `role="alert"` with
  Retry.

### Phase 2: Standalone Tabular Format Expansion (JSONL/NDJSON and Envelope-Wrapped Record Lists)

Broadens standalone tabular browsing for non-SoftSchema repositories.

- [x] **Add standalone JSONL/NDJSON `TableSource` adapter:** priority-0
  `.jsonl`/`.ndjson` recognition (yielding to specialized event-log plugins), bounded
  streaming parse, column type inference, honest malformed-line reporting, shared
  **Table** and **Source** views, and CLI/parity goldens.
- [x] **Support envelope-wrapped YAML/JSON record lists in `structured`:** detect
  homogeneous record arrays inside metadata envelopes, render compact sub-tables with
  one-click **“Open as table”** in `Values`, expose multi-list documents via
  `RecordListSource.tables()`, unify multi-doc YAML behavior across
  `projection_byte_limit`, and resolve open `structured/parser.py` security/type bugs
  (`mb-1sbb`, `mb-hs06`, `mb-87vw`).

### Phase 3: Honest SoftSchema Discovery, Clean Projection, and Layered Views

Rebuilds `builtin_plugins/softschema/` cleanly on top of Phase 1’s Table platform and
`structured` SDK primitives.

- [x] **Make folder offers and discovery honest and zero-interference by construction:**
  retire blind `_schema_folder()` offers; exclude `*.schema.*` and fix key-boundary
  sniffing; make `has_collection()` check actual scoped records; replace flat BFS with
  measured sub-millisecond bounded sharded-directory sampling (zero `softschema` imports
  during offer); unify ignore policy so explicitly opened gitignored subtrees scan
  cleanly; support explicit hidden schema pointers (`.state/schemas/...`); add folder
  `Table` keyboard shortcut; eliminate dual polling so Pause works; auto-open
  single-table folders and handle unknown `?table=` honestly.
- [x] **Add focused-folder-first fast indexing and browser retention across tables:**
  enable safe C-first YAML parsing by default (`mb-j39d`) with a stdlib JSON fast path;
  scan and publish the opened folder first so <1,000-record folders paint immediately
  while sibling folders and cross-table references finish in the background; replace
  unconditional `mounted?.dispose()` in `softschema/index.js` with a bounded
  per-collection mounted-table LRU keyed by `(path, table, generation)` and verify
  `MetabrowserSurfaceStore` `suspend()`/`resume()` coherence so switching between tables
  or returning from a source file paints on the next frame with zero re-fetch when
  fresh.
- [x] **Fix SoftSchema schema projection and cross-table references:** resolve
  `$defs`/`$ref` enums/types/titles/descriptions; map scalar arrays to
  `TableField(list=True)`; replace alphabetical schema order with authored-order,
  identity/label, and coverage column ordering and hide all-valid `$state` by default;
  generalize primary-key and scalar/list/nested reference indexing with O(1) backlinks
  and human `table_label`s; sort `$problems` after contract tables and separate genuine
  errors from informational `unbound` records; fix `NaN`/`±Infinity`, unbound
  all-null/mixed inference, large nested cells, root `source_wire`, and sort-index
  memory accounting.
- [x] **Deliver Collection Overview, SoftSchema Record View, and single-file
  awareness:** add `/api/plugin/softschema/describe` (`mb-75do`), rich multi-table
  Overview, layered SoftSchema Record View with `mountStructuredExcerpt` (`mb-tb49`),
  per-field errors, repairs, `$defs` sub-tables, and rendered Markdown body, plus subtle
  single-file SoftSchema record ("Open in table") and `.schema.yaml` field-summary
  affordances.

### Phase 4: Durable Scale, Verification Parity, and Documentation Alignment

Closes large-collection scaling, test coverage, and documentation drift.

- [x] **Durable staged SQLite collection index, clean invalidation, and bounded client
  paging:** replace the single-cell snapshot cache (fixing silent cache loss past
  `_SNAPSHOT_VALUE_MAX_BYTES`) with normalized per-table SQLite storage under
  `LOCAL_SQLITE_POOL` following [SQLite Architecture](../../architecture/arch-sqlite.md)
  and
  [Unified SQLite Architecture, NFS Safety, and Cache Parity](plan-2026-12-30-sqlite-architecture-and-nfs-safety.md)
  (plugin-private format-hashed isolation under `plugins/softschema/<hash>.sqlite`
  rather than core `VERSIONED_STORES` in `src/metabrowser/cache/compatibility.py`,
  `PRAGMA user_version`, 100-byte header, and exact `sqlite_schema` admission with zero
  triggers, `LOCAL_SQLITE_POOL.replace_database(...)` corruption recovery under
  `DirLock`, `passive_checkpoint` and bounded `VACUUM`, bounded per-cell payloads
  keeping large Markdown bodies on disk, single-file incremental updates,
  reverse-schema-digest revalidation, atomic generation publication, and
  `metab cache clean` / `Reset saved data` integration: `mb-h7t1`, `mb-wst8`, `mb-phci`,
  `mb-oxds`, `mb-2xxh`, `mb-jv7n`); add cold parse/validation progress on local and
  pinned scans (`mb-odgs`, `mb-9qud`); fix `indexer.py` `_LOCK` contention (`mb-33l2`)
  and `pinned_index.py` teardown (`mb-sysg`); isolate large collection builds in a
  worker subprocess if concurrent `/api/file` profiling shows GIL interference; and add
  bounded page eviction and scroll-segment rebasing to `table-model.js` (`mb-gvew`).
- [x] **Close test, golden, and documentation gaps:** add committed diagnostic fixture
  `tests/fixtures/softschema-collection/` (`mb-vz0s`), comprehensive backend unit tests
  (all record states, Markdown/YAML/JSON, ignore-mode edge cases, sharded subdirs,
  snapshots past `_SNAPSHOT_VALUE_MAX_BYTES`, `via` grammar, folder manifests),
  real-Chrome SoftSchema coverage in `tests/dom/table-view-chrome.mjs`, and repair stale
  docs (`arch-plugin-system.md`, `arch-views-models-routes.md` duplicate `sqlite` row,
  `docs/plugin-sdk-reference.md`, `arch-parity-registry.md`, and
  `plan-2026-11-26-softschema-collection-tables.md`).

## Testing Strategy

- **Unit and invariant tests (Python):** Extend `tests/test_table_source.py`,
  `tests/test_delimited_source.py`, `tests/test_record_list_source.py`,
  `tests/test_sqlite_table_source.py`, and `tests/test_softschema_table_source.py` (plus
  new JSONL tests) to pin invariants rather than source restatements:
  - Offer honesty invariant: every directory for which `offers_directory` returns true
    produces at least one record/table (or an explicit bounded-scan diagnostic), and
    known false-positive shapes (plain `schemas/`, `*.schema.yaml` with `x-softschema`,
    sibling folders under an indexed root) return false.
  - Ignore-scope invariant: opening a gitignored collection directory yields identical
    records and schema bindings whether opened as a standalone root or navigated into
    from an ancestor repo.
  - Sharded-folder invariant: a directory with 100+ subdirectories holding records in
    leaf files offers **Table** within its bounded stat budget.
  - Cross-source query parity invariants: empty `contains:`, multi-filter ranges,
    `NaN`/`±Infinity` sorting and cursors, `LIMIT + 1` exact-multiple pagination, and
    `withoutFilter` clearing `via` behave identically across memory and SQLite sources.
  - Layer-isolation invariant: `tests/test_plugin_public_api.py` verifies standalone
    `table`, `delimited`, `structured`, `jsonl`, `sqlite`, and `fsqlite` operate with
    `builtin_plugins/softschema` absent and zero eager `softschema` imports.
- **Browserless JS interaction sessions:** Extend `tests/dom/table-view-session.js` and
  `tests/dom/softschema-collection-session.js` (pinned by
  `cli-ui-table-view.tryscript.md`) covering multi-filter ranges, Pause under SoftSchema
  refresh, live record error retention, single-table auto-open, unknown `?table=`,
  `suspend()`/`resume()`, and bounded page eviction.
- **Real headless Chrome checks:** Extend `tests/dom/table-view-chrome.mjs` and
  `tests/test_table_view_chrome.py` to test right-edge menu clamping, pinned-column
  hover/selection background, fontset line-height responsiveness, and an end-to-end
  SoftSchema folder collection (catalog, auto-open single table, cross-table ref chip
  and hover card, record Markdown body, `$problems`).
- **CLI and parity goldens:** Update `tests/golden/cli-api-table.tryscript.md` and
  `tests/golden/cli-api-softschema-collection.tryscript.md`, add JSONL and `describe`
  goldens, and verify `devtools/check_parity.py` and `make verify` pass cleanly.
- **Performance, non-interference, and cache-invalidation gates:**
  - *Zero-interference gate:* benchmark `/api/file` on ordinary folders, sharded
    folders, and large collections with `softschema` enabled vs.
    disabled, asserting sub-ms median offer cost, zero `softschema`/`jsonschema` imports
    on non-table paths, and no p95 regression on concurrent Markdown/Source requests
    during an active background scan.
  - *Scale-tier benchmarks:* measure and record (beside every committed bound) cold and
    warm first-page latency, scroll frame time, and peak server + browser memory across
    small (<1,000 rows), medium (5,000 rows), and large (100,000+ rows) fixtures for
    CSV, JSONL, SQLite, and SoftSchema.
  - *Cache-invalidation invariants:* test single-file edit, file add/delete/rename,
    schema-only edit, ignore-mode switch, root switch, Git pin release, corrupt SQLite
    recovery, `metab cache clean`, and browser `suspend()`/`resume()` across table
    switches—verifying warm hits issue zero redundant reads and every mutation advances
    `generation` with zero stale rows, cards, or backlinks.

## Rollout Plan

- **Phase 1** ships standalone as clean bug fixes and UX improvements for every tabular
  user (with CLI changelog fragments for user-visible fixes).
- **Phase 2** ships standalone format additions (`jsonl` and envelope-wrapped YAML/JSON
  record lists) independently of SoftSchema.
- **Phase 3** ships the SoftSchema discovery, projection, and view overhaul on top of
  Phase 1, retiring empty **Table** tabs immediately.
- **Phase 4** ships durable staged indexing, client page eviction, and complete test and
  documentation alignment, then retires or updates the older
  `plan-2026-11-26-softschema-collection-tables.md` status and links.

## Decisions

1. **Folder `Table` tab stays scoped to multi-file record collections (`softschema`).**
   Standalone `.csv`/`.tsv`/`.psv`/`.jsonl`/`.yaml`/`.json` files open directly from the
   **Files** tree so ordinary folders pay zero extra discovery cost and do not duplicate
   the file list.
2. **Collection-root schema binding; `unbound` is informational, not a `$problems`
   error.** Binding stays scoped to the collection root (plus explicit in-root pointers
   such as `.state/schemas/...`), avoiding whole-repo scans on folder open.
   Contract-only records whose schemas live in another package stay `unbound` quietly
   while `$problems` surfaces genuine failures (`invalid`, `malformed`, `unreadable`,
   `duplicate_id`, `schema_invalid`).
3. **Envelope-wrapped YAML/JSON record lists use `?table=<json-pointer>`.** Addressing
   nested record arrays via `?table=` on the file’s own URL matches folder sources and
   keeps the Files nav tree free of synthetic child nodes.
4. **Folder `Table` uses `key = "v"`.** `T` and `/` are globally reserved for Quick
   Search (`docs/reference-keyboard-shortcuts.md`); `v` is free on `folder` and matches
   **Table** on `delimited`, `sqlite`, and `fsqlite`.
5. **Generic optional slots on `TableRecord` (`body_markdown`, `field_diagnostics`) and
   `BackrefCount` (`table_label`).** Extending the shared protocol with generic optional
   fields lets `table-view.js` render prose bodies, per-field notes, and readable
   backlink labels for any table source while keeping `table` 100% SoftSchema-agnostic;
   `/api/plugin/softschema/describe` supplies collection-overview and `$defs` schema
   detail.
6. **Add `.psv` (pipe-delimited) support to `delimited`.** Keeps `delimited` aligned
   with `recommended-file-types.toml` and `file-rollup-conformance.json`.

## Open Questions

- Should a future phase add an opt-in workspace-level schema registry setting for
  monorepos whose schemas live in a separate package outside the collection root?
- Should two versions of the same SoftSchema contract (`Foo/v1` and `Foo/v2`) ever merge
  into one view, or remain distinct tables?

## References

- [SQLite Architecture](../../architecture/arch-sqlite.md)
- [Unified SQLite Architecture, NFS Safety, and Cache Parity](plan-2026-12-30-sqlite-architecture-and-nfs-safety.md)
- [SoftSchema Collection Tables (original plan)](plan-2026-11-26-softschema-collection-tables.md)
  (`mb-zuiq`, `mb-ibo7`)
- [Shared Values, Tree, and Source Views](plan-2026-11-26-structured-data-views.md)
  (`mb-wb0x`)
- [Tabular Data Browsing and Live SQLite](../done/plan-2026-11-19-tabular-data-and-live-sqlite.md)
- [Directory Content for Plugins](../done/plan-2026-11-30-directory-content-for-plugins.md)
- [Design System — Data Tables](../../../design-system.md#data-tables)
- [Plugin System Architecture](../../architecture/arch-plugin-system.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Plugin SDK Reference](../../../plugin-sdk-reference.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
