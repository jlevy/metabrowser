---
title: Scalable SoftSchema Collections, Large Structured Values Views, and Guarded C-First YAML
description: First-principles plan with an immediately shippable Phase 0 (standalone YAML acceleration, lazy pretty_yaml, SoftSchema discovery/cache fixes, excerpt fix, and upstream softschema PRs) followed by Values Tier B, generic nested-array drill-down UX, and scalable SoftSchema storage and progressive validation.
date: 2027-01-01
status: Approved
---
# Feature: Scalable SoftSchema Collections, Large Structured Values Views, and Guarded C-First YAML

**Date:** 2027-01-01 (last updated 2027-01-01)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Approved

## Overview

Metabrowser’s standalone table platform and SoftSchema collection layer
([Standalone Table Platform and SoftSchema Layering Overhaul](plan-2026-12-30-table-and-softschema-overhaul.md))
work well on small, quiet folders of compact records, but break down on large, mixed,
and actively written dataset directories.

Empirical profiling against a live 100-entity mixed dataset on external USB HFS+ storage
(1,033 files, 175 MiB total: 900 entity SoftSchema records totaling 50.3 MiB, including
93 nested-fact YAML files of 256–501 KiB; 16 compiled `.schema.yaml` files totaling 78
KiB; 2 root SoftSchema documents totaling 20 KiB; and 114 non-SoftSchema derived outputs
totaling 123.1 MiB, including 100 plain JSON exports of 250–936 KiB each) isolated **six
concrete bottlenecks**:

1. **Non-SoftSchema files blow the 64 MiB scan budget and starve schema discovery.**
   `_LocalReader.list_files()` passes every `.md`, `.yaml`, `.yml`, and `.json` file
   under the collection root (`125.5 MiB`) to
   `softschema.collection.scan_collection_reader()` without prefix-sniff filtering.
   Alphabetical scanning reads 50.3 MiB of records and ~14 MiB of unrelated JSON
   exports, hits `_DEFAULT_MAX_TOTAL_BYTES` (`64 MiB`), and stops before reaching
   `schemas/` or late-sorting root files—emitting *“Some records may be missing because
   the scan reached its total size limit.”* and leaving every discovered record falsely
   `unbound`.
2. **Valid non-SoftSchema JSON files are tagged `unreadable · yaml_parse_error` (and hit
   a 4.7 s regex cliff).** `softschema.collection._read_record()` skips a file only when
   neither `"softschema"` nor `"\\"` appears in its text.
   Any plain JSON file containing escaped strings (`\"`, `\n`) is parsed as YAML, fails
   portable safe-integer checks (`> 2^53 - 1`), re-parses in `repair_yaml_text()`, and
   lands in `$problems` as `unreadable · yaml_parse_error`. Worse, 14 of 100 JSON
   exports contain `"-0"` inside a string value, triggering `_JSON_NEGATIVE_ZERO` in
   `softschema._portable` and running four pure-Python `ruamel` parses (**4.66 s CPU per
   file**).
3. **Core YAML readers force pure-Python `ruamel.yaml` and starve the GIL.**
   `src/metabrowser/frontmatter_yaml.py` and `src/metabrowser/structured_nodes.py`
   hardcode `YAML(typ="safe", pure=True)` even when `ruamel.yaml.clib` is installed, and
   stock `metab` installs omit the optional `yaml-accelerator` extra (running
   `softschema` in `pure` mode at 1.35–9.95 s per 501 KiB YAML file).
   Single-threaded pure-Python YAML parsing on `COLLECTION_WORKER` starves the CPython
   GIL enough to abort concurrent `/api/health` polls.
4. **Eager `pretty_yaml` serialization accounts for 99.6% of parse time on mid-sized
   JSON files.** `structured/parser.py` runs pure-Python `ruamel.yaml.YAML().dump()` on
   every `/api/plugin/structured/parsed` response with `<= 16,384` nodes solely for Tree
   view’s hidden “Copy as YAML” button.
   A 254 KiB JSON file (6,698 nodes) spends **338 ms CPU** (5.4 s wall under GIL load)
   serializing `pretty_yaml` vs.
   **1.1 ms** in `json.loads`, while a larger 903 KiB JSON file (22,986 nodes) skips it
   and finishes in **4.2 ms**.
5. **Single-file Values view reuses tiny two-sided diff caps, and YAML has a hidden 1
   MiB ceiling across all views.** `src/metabrowser/structured_nodes.py` caps Values at
   `128 KiB` for JSON (`STRUCTURED_DIFF_MAX_BYTES`) and `48 KiB` / `5,000` nodes for
   YAML (`SLOW_PARSE_MAX_BYTES`), refusing ordinary 250–900 KiB files that Tree and
   Table parse in milliseconds and hiding wrapped record tables (`RecordListSource`
   already finds 12 tables in 0.2 ms on a 903 KiB JSON export and
   `/financial_fact_set/facts` on a 501 KiB YAML file).
   Separately, `structured/parser.py` bounds native YAML loads with
   `FRONTMATTER_MAX_EXPANDED_SIZE` (`1 MiB`) and `65,536` composed nodes, blocking all
   views on YAML files over ~1 MiB.
6. **Heavy nested-array SoftSchema records fail SQLite caching, waste 1M nodes/page on
   grid previews, and dump 64 KiB raw JSON walls in Record Detail.** 93 of 100
   nested-fact records serialize to `350–491 KiB` of `values_json`, exceeding
   `SOFTSCHEMA_CELL_MAX_BYTES` (`256 KiB`), so `_save()` drops them into
   `oversized_paths` and writes `complete = 0`—disabling the warm stat-stamp fast path
   on every 3 s refresh.
   Grid pages walk up to `100 x 10,000 = 1,000,000` nodes to render 40 characters of
   minified JSON punctuation, Record Detail dumps a 64 KiB single-line raw JSON wall for
   arrays over `TABLE_RECORD_VALUE_BYTES`, and `structured-excerpt.js` drops root-array
   sub-table rendering for smaller arrays.

This plan starts with an **immediately shippable Phase 0** of small, standalone
performance and bug-fix PRs off `origin/main` (plus a parallel upstream `softschema`
track), followed by three focused refactor phases for Values Tier B, intuitive
nested-array drill-down UX, and scalable SoftSchema storage and progressive validation.

## Goals

- **Immediate Phase 0 relief across every Metabrowser user before larger refactors.**
  Ship default-on guarded C-first YAML acceleration on all 38 platforms (including
  free-threaded Python `3.14t` and `win_arm64` under `--no-build`), remove the eager
  `pretty_yaml` stall, eliminate all false `total_byte_limit`, `unbound`, and
  `unreadable` SoftSchema errors on mixed directories, fix root-array structured
  excerpts, and land matching upstream `softschema` fixes in parallel.
- **Default-on YAML acceleration with deterministic pure-Python parity.** Use PyYAML’s
  already-bundled libyaml `yaml._yaml.CParser` in `frontmatter_yaml.py` with full YAML
  1.2 scalar semantics and DoS bounds (no new dependencies, 6–78x faster than pure
  `ruamel`), pin `pure=True` on every YAML emitter so output stays deterministic when
  `ruamel.yaml.clib` is installed, verify `c-first` vs.
  `pure` parity in CI, and default CPython+GIL install recipes and macOS app setup to
  `metabrowser[yaml-accelerator]`.
- **Effortless single-file Values, Tree, and Table views up to
  `STRUCTURED_PARSE_MAX_BYTES` (`8 MiB`).** Serve Values pages lazily (`O(page)`) from
  the shared `structured/parser.py` cache for files above small-file byte-span
  thresholds, lift the hidden `1 MiB` YAML parse wall once `CParser` is active, and
  expose wrapped tables consistently across large JSON and YAML files.
- **Obvious, flexible nested-array drill-down across tables and records.** Introduce one
  generic, SoftSchema-agnostic `subtable_cell` envelope in `table_source.py`: 1-click
  `<N> rows` pill chips in grid cells (with zero-fetch scalar-column tooltips), clean
  inline `.data-grid` sub-tables in Record Detail (`<= 10` rows inline; `> 10` rows as a
  5-row scalar-first preview + `Open full table` button), and a sibling-table switcher
  in multi-array standalone files.
- **Scale SoftSchema collections past 100s of MiB and live writers.** Externalize heavy
  nested payloads (`values_external = 1`) in SQLite schema v2 while retaining `< 4 KiB`
  table projections, replace the `64 MiB` total-disk-bytes cliff with parallel
  bounded-memory streaming indexing (with a Stage 1 `CParser` fast-browse path so
  `3.14t` also gets C-speed indexing), publish browsable tables immediately while
  validating progressively in the background with cached verdicts, and debounce
  live-folder delta refreshes.
- **Preserve strict security, resource, and layer boundaries.** Keep `table` 100%
  SoftSchema-agnostic, keep all untrusted YAML alias/merge/depth/node bounds intact,
  record empirical measurements beside every constant, and maintain full CLI and golden
  parity (`devtools/check_parity.py`).

## Non-Goals

- **Making `ruamel.yaml.clib` an unconditional core dependency.** Verified empirically:
  all 11 PEP 508 environment markers are identical between CPython `3.14` and
  free-threaded `3.14t`, and `ruamel.yaml.clib==0.2.15` ships zero wheels for `cp314t`
  or `win_arm64`. Moving it into core `dependencies` breaks CI’s `3.14t` matrix and
  `--no-build`. `yaml._yaml.CParser` (from core `pyyaml==6.0.3`, 38 wheels including
  `cp314t` and `win_arm64`) delivers default-on C speed everywhere while
  `yaml-accelerator` remains an opt-in/recommended extra on CPython+GIL.
- **Replacing two-sided structured diff budgets.** `STRUCTURED_DIFF_MAX_BYTES`
  (`128 KiB`) and `SLOW_PARSE_MAX_BYTES` (`48 KiB`) still bound two-sided Myers
  alignment in `diff/structured_projection.py`.
- **Collection-wide flattened child tables in this plan.** Synthesizing cross-entity
  child tables (e.g., ~98,000 flattened rows across 100 entities) causes a 100x row
  blowup and contradicts `values_external = 1`. Tracked as a separate deferred
  exploration bead; cross-entity SQL queries remain well served by derived SQLite
  databases via the built-in `sqlite` plugin.
- **In-browser writes, Parquet table sources, or unreviewed third-party dependencies.**
  Metabrowser remains read-only, Parquet stays separate future work, and no new
  third-party packages are introduced (`pyyaml==6.0.3` and `ruamel.yaml.clib==0.2.15`
  are already reviewed in
  [SUPPLY-CHAIN-SECURITY.md](../../../../SUPPLY-CHAIN-SECURITY.md)).

## Background

### Empirical Benchmarks from the Live 175 MiB Corpus

All CPU timings measured with `time.process_time()` (Apple Silicon macOS, Python 3.14.7,
`pyyaml==6.0.3`, `ruamel.yaml==0.19.1`, `ruamel.yaml.clib==0.2.15`,
`softschema==0.11.0`, `jsonschema==4.26.0`):

| Operation / Workload | Current (`origin/main`) | Accelerated / Fixed | Improvement |
| --- | ---: | ---: | --- |
| 4 KiB prefix sniff across all 1,033 files | N/A (scans all 125.5 MiB) | 1.09 s cold (`0 ms` warm via `files.kind = 'other'`) | Drops 75.1 MiB non-SoftSchema JSON before scanning |
| 100 non-SoftSchema derived JSONs in `softschema` | ~73 CPU s + 100 false `unreadable` (14 hit 4.66 s each) | 0.32 CPU s + 0 errors (upstream `json.loads` check) | **~230x faster**, zero false problems |
| `frontmatter_yaml` on 501 KiB `financials.yaml` | 1,008.2 ms (`pure`) / 146.7 ms (`clib`) | **43.5 ms** (`yaml._yaml.CParser` YAML 1.2) | **23.2x vs. pure / 3.4x vs. `clib`** |
| `frontmatter_yaml` on `#542` worst-case 256 KiB flow plateau | 13,582.7 ms (`pure`) / 802.4 ms (`clib`) | **173.8 ms** (`CParser`) | **78.2x vs. pure / 4.6x vs. `clib`** |
| `frontmatter_yaml` on synthetic 7.83 MiB YAML (268k values) | Refused (`> 1 MiB`) | **713.7 ms** (`CParser`) | Unlocks 1–8 MiB YAML |
| `parse_structured_bytes` on 254 KiB `sample-medium.json` (6,698 nodes) | 339.9 ms CPU (338.4 ms in `_pretty_yaml`; 5.4 s wall under load) | **1.5 ms** (`serialize=False` / on-demand YAML copy) | **226x faster**, response halved (`415 -> 203 KB`) |
| `parse_structured_bytes` on 903 KiB `sample-large.json` (22,986 nodes) | 4.2 ms (Tree/Table), **refused** on Values (`> 128 KiB`) | **4.2 ms** across Values, Tree, and Table + 12 wrapped tables (`0.2 ms`) | Eliminates Values parsing-limit dead end |
| Byte-span `_Value` AST on 6.3 MiB JSON (rejected Option B2) | 8,651.8 ms / 65.8 MiB RAM (evicted from 8 MiB cache) | **135.6 ms / 15.1 MiB** shared `_PAYLOAD_CACHE` (Tier B) | **64x faster / 4.4x less RAM** |
| `softschema._read_record` on 501 KiB `financials.yaml` | 1,351.7 ms (`pure`) / 221.9 ms (`c-first` double-parse) | **44–50 ms** (upstream single-pass event constructor) | **~4.5x vs. `c-first` / ~27x vs. `pure`** |
| `softschema.validate_structural_text` on 501 KiB `financials.yaml` | 117.1 ms warm (23,530 `evolve()` + 25,771 `Resource` allocs) | **~2–10 ms** (upstream fast-accept compiled validator) | **12–50x faster** (~5x end-to-end with parser fix) |

### Guarded C-First YAML Conventions

1. **Guarded C-first reading with explicit pure fallback:** Match `frontmatter-format`
   and `softschema`’s guarded `c-first` / `pure` contract, adding
   `METABROWSER_PURE_YAML=1` alongside `SOFTSCHEMA_PURE_YAML=1` and
   `FRONTMATTER_FORMAT_PURE_YAML=1`.
2. **Deterministic pure-Python YAML emitter guard:** Pin `YAML(typ=..., pure=True)` (or
   `yaml.Emitter = ruamel.yaml.emitter.Emitter`) on every dump handle—specifically
   adding `pure=True` to `structured/parser.py:308` (all other Metabrowser dump sites
   were audited and are already pure).
3. **Isolated C-accelerator CI parity lane:** Add `make test-yaml-accelerator` to verify
   identical results under `c-first` (`--extra yaml-accelerator`) and forced `pure` mode
   without forcing `ruamel.yaml.clib` onto `3.14t` or `win_arm64`.

## Design

### Approach

Deliver value in **four ordered phases** starting with **Phase 0**, where small,
independent PRs off `origin/main` immediately fix the broken experience and accelerate
YAML globally before larger architectural changes begin:

- **Phase 0 (Standalone Upfront PRs off `origin/main` + Parallel Upstream `softschema`
  Track):** Four small, independent Metabrowser PRs (`0a` YAML C-first acceleration,
  `0b` on-demand `pretty_yaml`, `0c` SoftSchema
  discovery/schemas-first/warm-cache/bounded preview fixes with zero SQLite schema bump,
  `0d` root-array excerpt fix) plus focused upstream `softschema` PRs 1–5 (Python +
  TypeScript parity).
- **Phase 1 (Unified Single-File Values View — Tier A + Tier B up to `8 MiB`):** Shared
  lazy node adapter over `structured/parser.py`’s `_PAYLOAD_CACHE` for large JSON and
  YAML files, plus lifting the `1 MiB` / `65,536`-node YAML ceiling on top of Phase 0a’s
  `CParser`.
- **Phase 2 (Generic `subtable_cell` Nested-Array Drill-Down UX):** SoftSchema-agnostic
  `subtable_cell(...)` protocol in `table_source.py`, `<N> rows` grid chips, Record
  Detail inline/preview sub-tables, multi-array sibling table switcher, and clean
  `history.state` return navigation.
- **Phase 3 (Externalized Heavy Payloads, Streaming/Parallel Indexing, Progressive
  Validation, and Live-Folder Delta Refresh):** SQLite
  `SOFTSCHEMA_CACHE_SCHEMA_VERSION = 2` with `values_external = 1` compact projections,
  parallel bounded-memory streaming indexing lifting the `64 MiB` total-disk-bytes cliff
  (with Stage 1 `CParser` fast-browse parse), two-stage browse-first publication +
  progressive background validation, and debounced live delta upserts.

### Phase 0 Components (Immediate Standalone PRs)

#### PR 0a: Guarded C-First YAML Acceleration (`frontmatter_yaml.py`, `structured/parser.py`, `Makefile`, CI, install/doctor)

- Implement a guarded fast path in `src/metabrowser/frontmatter_yaml.py` directly over
  PyYAML’s bundled `yaml._yaml.CParser` raw libyaml event stream (bypassing PyYAML’s
  YAML 1.1 resolver/constructor and intermediate `Node` allocations), serving
  `load_frontmatter_yaml`, `load_bounded_yaml`, `load_bounded_yaml_documents`, and
  `load_bounded_native_yaml_documents`.
- Enforce exact YAML 1.2 scalar semantics (keeping `yes`/`no`/`on`/`off` as `str`, `010`
  as `10`, matching ISO string vs.
  native `datetime`/`date` per entry point), duplicate-key rejection, `YAML_MAX_DEPTH`,
  `max_nodes`, and `max_expanded_size`.
- Borrow the guard discipline from `src/metabrowser/config_file.py:187-335` and
  `softschema._portable._needs_pure_parser`: fall back automatically to pure-Python
  `ruamel.yaml` on aliases, merge keys (`<<`), explicit tags, `%YAML` directives, tabs,
  embedded BOMs, complex keys, `METABROWSER_PURE_YAML=1`, or any C parser error so
  accepted values and error messages remain identical.
- Add explicit `pure=True` to `YAML(pure=True)` in
  `src/metabrowser/builtin_plugins/structured/parser.py:308`.
- Benchmark with `devtools/frontmatter_bound_benchmark.py` (including `#542` adversarial
  alias/merge/deep-flow shapes) and record measurements beside constants.
- Add `make test-yaml-accelerator` (and CI parity lane on CPython+GIL) testing
  `frontmatter_yaml`, `structured`, and `softschema` in both `c-first`
  (`--extra yaml-accelerator`) and forced `pure` modes (`METABROWSER_PURE_YAML=1`,
  `SOFTSCHEMA_PURE_YAML=1`, `FRONTMATTER_FORMAT_PURE_YAML=1`).
- Update `docs/guide-installation.md`, `apps/macos/Sources/.../SetupGuide.swift`,
  `apps/macos/packaging/metabrowser-app.rb.template`, and
  `src/metabrowser/cli/doctor.py` so CPython+GIL installs and macOS app setup default to
  recommending `metabrowser[yaml-accelerator]` while keeping `yaml-accelerator` optional
  in `pyproject.toml` so `3.14t` and `win_arm64` stay green under `--no-build`.

#### PR 0b: On-Demand Copy-as-YAML (`structured/parser.py`, `structured/__init__.py`, `structured/index.js`)

- Remove eager `_pretty_yaml` serialization from the default
  `GET /api/plugin/structured/parsed` path (`serialize=False` default), cutting 254 KiB
  JSON parse CPU from `339.9 ms` to `1.5 ms` and halving response payloads.
- Serve YAML serialization on demand (e.g., `?format=yaml` or `?copy=yaml` on
  `/api/plugin/structured/parsed` or via `nodes_route` root `copy=row`) when the user
  clicks “Copy as YAML” in Tree view, using a bounded pure-Python emitter
  (`YAML(pure=True)`).
- Update `tests/test_structured_plugin.py`, `tests/test_structured_e2e.py`, and Tree
  view DOM tests for on-demand YAML copy.

#### PR 0c: Honest SoftSchema Discovery, Schemas-First, Bounded Previews, and Warm Cache (`softschema/indexer.py`, `source.py`, `routes.py`)

- **Prefix-sniff pre-filter using existing `files.kind = 'other'` (zero SQLite schema
  bump):**
  - Check cached `(path, stamp)` in SQLite `files` before opening any data file; if
    previously recorded `kind = 'other'`, skip opening it completely.
  - Otherwise read up to `SNIFF_BYTES` (`4 KiB`) once and test `has_schema_marker()`.
    Non-matching files are persisted as `kind = 'other'` and never passed to
    `scan_collection_reader()`. Small matching files (`<= SNIFF_BYTES`) stay in
    `_prefetched` to avoid a second open/read on external drives.
  - Ignore transient atomic-write temp files (`*.tmp`, dot-temp files `.*.tmp`, `.#*`)
    during listing so active writers never trigger spurious `entry_unreadable` /
    `file_unreadable` problems.
- **Schemas-first scanning:** Partition listed SoftSchema candidates into `schema_files`
  and `record_files`, always scanning all schemas first under a dedicated schema pass so
  no data-volume bound can ever starve schema binding.
- **Resilient warm-cache fast path:** Remove the `not previous.problems` and
  `previous.complete` cliff at `indexer.py:1463` so unchanged folders (including folders
  with real invalid records) hit the O(stat walk) no-op fast path; never charge
  unchanged cached files against incremental read budgets.
- **Bounded `O(limit)` grid previews in `softschema/source.py`:** Replace the
  10,000-node `_json_value()` walk for 400-char grid previews with a bounded `O(limit)`
  serializer (matching `structured/records.py:_json_text`), eliminating 1,000,000-node
  grid-page walks.
- **Lift single-file Record read cap (`softschema/routes.py:59`):** Raise
  `_RECORD_READ_MAX_BYTES` from `512 KiB` to `STRUCTURED_PARSE_MAX_BYTES` (`8 MiB`) with
  measured bounds so 500 KiB+ records open cleanly in the standalone Record tab.

#### PR 0d: Root-Array Sub-Table Excerpt Fix (`static/structured-excerpt.js`, `static/structured-node-table.js`)

- Forward `openRecordTable` and `recordTableHref` from `mountStructuredExcerpt`
  (`structured-excerpt.js:224-235`) into `mountStructuredNodeTable`.
- Support `.structured-subtable` rendering when the excerpt’s root node itself is a
  homogeneous array of objects (`structured-node-table.js:609-679, 995-1007`), fixing
  array previews in Markdown frontmatter, fenced blocks, and SoftSchema record excerpts.

#### Parallel Track B: Focused Upstream `softschema` PRs (Python + TypeScript Parity)

Executed independently in the `softschema` repository off `origin/main` (`b999f83` /
`v0.11.0`), following `docs/development.md`’s golden-first parity process:

1. **Upstream change 1 (Py + TS):** Schemas-first ordering in `_scan_reader` /
   `scanReader` \+ independent `schemas_complete` passed to `_bind` / `bind` (matches
   `docs/softschema-collection-design.md`).
2. **Upstream change 2 (Py + TS):** Sound fast rejection of non-SoftSchema JSON
   (`json.loads`/`JSON.parse` top-level `"softschema"` key check) and non-key YAML
   escapes in `_read_record` / `readRecord`, skip `repair_yaml_text` when
   `exc.code in _NOT_REPAIRABLE`, and replace regex `_JSON_NEGATIVE_ZERO` with a
   `parse_int` hook in `_parse_json_subset` (gating `_JSON_SURROGATE_ESCAPE` on
   `"\\u" in text`).
3. **Upstream change 3 (Py):** Single-pass event-stream constructor inside `_parse_with`
   (eliminating the second `yaml.load()` parse, 33k `Node` allocations, and 53.8k
   `versioned_resolver` calls: **222 ms → ~50 ms `c-first`**, **1,352 ms → ~680 ms
   `pure`**) plus ASCII fast paths in `check_portable_text` (6x) and `_check_value`
   (7x).
4. **Upstream change 4 (Py + TS):** Fast-accept compiled structural validator in Python
   (falling back to `Draft202012Validator.iter_errors` on any error or unsupported
   keyword for 100% identical error payloads: **117 ms → ~2–10 ms**) and TypeScript
   `cachedValidator` cache-key fix (avoiding per-call `JSON.stringify` +
   `prepareSchemaGraph`).
5. **Upstream change 5 (Py packaging):** Add official `[project.optional-dependencies]`
   `fast = ["ruamel.yaml.clib>=0.2.15; platform_python_implementation == 'CPython'"]` so
   downstream consumers have a stable accelerator extra.

* * *

### Phase 1 Components: Unified Single-File Values View (Tier A + Tier B up to `8 MiB`)

- **Shared lazy node adapter in `src/metabrowser/structured_nodes.py` and
  `builtin_plugins/structured/nodes_route.py`:**
  - **Tier A (exact byte-span AST):** Preserved unchanged for all Markdown frontmatter
    and fenced excerpts (`FRONTMATTER_MAX_BYTES` / `MARKDOWN_DIFF_MAX_BYTES`) and
    standalone files within `projection_byte_limit` (`<= 128 KiB` JSON, `<= 48 KiB`
    YAML)—zero regressions on source spans, `source_text`, `source_start_line`, or
    excerpt goldens.
  - **Tier B (shared `_PAYLOAD_CACHE` lazy paging, up to `8 MiB`):** For standalone JSON
    and YAML files above Tier A up to `STRUCTURED_PARSE_MAX_BYTES` (`8 MiB`), call
    `load_structured_payload(ref, serialize=False)` and serve `projection=nodes` through
    one lightweight adapter sharing `_summary`, `_ValuesPreview`, `_inline_rows`, and
    `discover_wrapped_tables()` (`0.03–0.3 ms`!).
  - Paging inspects only `[offset : offset + limit]` (`PAGE_MAX = 100`) with
    `_PREVIEW_CHARS = 80` previews, keeping CPU, wire payload, and DOM strictly
    `O(page)` with zero duplicate tree allocation.
  - `copy=row` in Tier B serializes the addressed node canonically (JSON via
    `json.dumps`, YAML via pure-Python `YAML(pure=True)`), bounded by a copy byte cap.
  - Standalone JSON `> 128 KiB` inherits `json.loads` semantics (standard float
    formatting and last-key-wins on duplicate keys, matching Tree and Table views);
    `values_window=expanded` remains active only for files above `8 MiB` or when
    `METABROWSER_PURE_YAML=1` forces pure mode.
- **Lift the hidden `~1 MiB` YAML wall in `structured/parser.py:370-374`:**
  - Riding on Phase 0a’s `CParser`, raise `max_expanded_size` (to
    `4 * STRUCTURED_PARSE_MAX_BYTES` under C-first; keep `FRONTMATTER_MAX_EXPANDED_SIZE`
    under forced `pure`) and `STRUCTURED_NATIVE_YAML_MAX_NODES` (to a measured ceiling
    such as `600_000` under C-first—verified at `714 ms` for 7.83 MiB / ~530k composed
    nodes; keep `65_536` under forced `pure`).
  - Raise `WRAPPED_TABLE_MAX_DEPTH` from `2` to `3` in `records.py` and
    `structured_nodes.py` to catch `{response: {data: {items: [...]}}}` envelopes.
- **Above `8 MiB`:** Keep a clear `status: "too_large"` notice naming the `8 MiB`
  structured parsing limit with the “View Source” button (chunked 2 MiB reads).

* * *

### Phase 2 Components: Generic `subtable_cell` Nested-Array Drill-Down UX

- **SoftSchema-agnostic protocol extension (`src/metabrowser/table_source.py`):**
  - Add `subtable_cell(count, columns, target_path, target_table, preview_rows, label)`
    emitting `{"subtable": {"count", "columns", "target"?, "preview_rows"?, "label"?}}`
    with measured constants `SUBTABLE_INLINE_MAX_ROWS = 10`,
    `SUBTABLE_PREVIEW_ROWS = 5`, and `SUBTABLE_PREVIEW_COLS = 6`.
  - Reuse across `softschema`, `structured/records.py`, `unknown_jsonl/source.py`, and
    `sqlite` with zero SoftSchema concepts in `table`.
- **Grid cell rendering (`table-model.js`, `table-view.js`, `table/styles.css`):**
  - `count === 0`: static muted `0` (`.table-cell-null`, tabular numerals,
    non-clickable).
  - Non-empty with `target`: clickable pill `<a class="table-subtable">` labeled
    `<N> rows` / `1 row` (styled identically to `.table-ref`, ~10–14 ch width instead of
    40 ch, zero-fetch tooltip `"Open 560 rows as table · metric, amount, currency, …"`).
  - Non-empty without `target` (e.g., `.md` frontmatter arrays, JSONL/SQLite JSON
    columns): compact chip linking to the row’s Record Detail where the inline sub-table
    renders immediately.
  - Promote populated object-array columns (`item_type == "object"`, non-null coverage
    `>= 50%`) into default-column ranking Step 3 in `softschema/source.py` so primary
    payload arrays (`facts`, `bars`, `filings`, `events`) stay visible by default.
- **Record Detail rendering (`table-view.js:drawRecord()`):**
  - `count === 0`: muted `Empty (0 rows)`.
  - `1 <= count <= 10`: render **all rows inline** as a clean
    `.data-grid.table-record-subtable` with compact `Open as table` link (when `target`
    exists) and optional raw toggle.
  - `count > 10`: render a **5-row x up-to-6-column scalar-first preview** (promoting
    scalar fields such as `metric`, `amount`, `currency`, `fiscal_year` ahead of nested
    sub-objects like `binding`/`clocks`, while full tables keep authored order) plus
    `Showing 5 of 560 rows` and a prominent `<a class="btn">Open full table</a>` button.
- **Multi-array standalone files & clean back navigation (`structured/index.js`,
  `table-view.js`):**
  - Pass `siblingTables` into `mountTable` for wrapped standalone files so multi-array
    files (such as 12-table JSON exports or 3-table `expectations.yaml`) show a compact
    toolbar switcher dropdown (`.chip-menu-trigger`).
  - Keep canonical URLs clean (`<file>?table=<json-pointer>`, zero `?return=` query
    params). Stash ephemeral `{label, path, query}` in
    `history.state.metabrowserTableReturn` on drill-down push so the toolbar `<-`
    control displays `<- FinancialFactSet` (running `history.back()` with
    `navigation.open` fallback), while cold/bookmarked loads show `<- Values`.
  - Preserve full roving-focus keyboard semantics (`Left`/`Right` focuses chip, `Enter`
    follows it, `Cmd+Click` opens new tab, `Escape` exits Record Detail).

* * *

### Phase 3 Components: Externalized Heavy Payloads, Streaming/Parallel Indexing, Progressive Validation, and Live Delta Refresh

- **SQLite schema v2 with `values_external = 1` (`softschema/indexer.py`,
  `source.py`):**
  - Bump `SOFTSCHEMA_CACHE_SCHEMA_VERSION` from `1` to `2` (clean self-healing
    replacement under `LocalSqlitePool.replace_database()`, zero legacy migration shims)
    and add `values_external INTEGER NOT NULL DEFAULT 0` to `records`.
  - For any record whose full `values_json` exceeds `SOFTSCHEMA_CELL_MAX_BYTES`
    (`256 KiB`) or `_CACHE_JSON_MAX_NODES`, store a compact **table projection**
    (`< 4 KiB` typical: top-level scalars, ref keys, and `{count, columns, pointer}`
    descriptors ~150 B per object-array) and set `values_external = 1`.
  - Grid queries build `subtable_cell` in `O(1)` from SQLite without touching disk.
    `CollectionSource.record()` reads and parses the single externalized file on demand
    from disk to populate full scalars and bounded `preview_rows` (~2–4 KiB),
    eliminating the `256 KiB` cache-eviction cliff and `64 KiB` raw-JSON record wall.
- **Parallel bounded-memory streaming indexing & Stage 1 `CParser` fast-browse path:**
  - Replace the monolithic `64 MiB` total-disk-bytes cutoff with batched streaming
    across a bounded worker pool (`min(4, os.cpu_count())`), projecting each record and
    discarding heavy nested dicts for `values_external` records before flushing batches
    to SQLite. Bound working-set memory and per-file size (`8 MiB`) rather than
    cumulative on-disk bytes so 250–500+ MiB genuine SoftSchema corpora index
    completely.
  - Use Phase 0a’s guarded `yaml._yaml.CParser` YAML 1.2 reader (or `softschema`’s
    upgraded `c-first` single-pass parser when available) in Stage 1 fast-browse parse,
    falling back to `softschema`’s full `ruamel.yaml` + repair path on parse errors—so
    even free-threaded Python `3.14t` gets C-speed collection indexing out of the box.
- **Two-stage publication (browse immediately, validate progressively):**
  - **Stage 1:** Publish schema-bound, sortable, filterable tables immediately
    (`phase = "validating"`, non-error `validating` status on pending records, exposed
    counts `validated_records` / `total_records`).
  - **Stage 2:** Validate records asynchronously in bounded batches using `softschema`’s
    cached validator, prioritizing the active table/visible rows first and persisting
    verdicts `(state, errors_json, execution_json, schema_digest)` in SQLite so
    unchanged files never re-validate across restarts.
- **Debounced live-folder delta refreshes:**
  - Coalesce bursty watcher events during active pipeline writes and apply true delta
    upserts (stat-diffing, re-parsing, and re-validating only changed files).

### API Changes

- **`GET /api/plugin/structured/parsed`:**
  - Default response omits eager `pretty_yaml` (Phase 0b); on-demand YAML copy endpoint
    or query parameter serves bounded pure-Python YAML when requested.
- **`GET /api/plugin/structured/parsed?projection=nodes`:**
  - Unchanged `structured_nodes` envelope; Tier B (Phase 1) omits `source_range` on
    large standalone files (matching existing `partial` nodes) while supplying full
    paginated `children`, `record_tables`, and canonical `copy_text`.
- **Shared `TableSource` wire cells (`table_source.py`):**
  - Adds generic `{"subtable": ...}` cell envelope (Phase 2).
- **`GET /api/plugin/softschema/collection` and `describe`:**
  - Adds `phase = "validating"` plus `validated_records` and `total_records` (Phase 3).
  - Update [Parity Registry](../../architecture/arch-parity-registry.md) and
    [Views, Models, and Routes](../../architecture/arch-views-models-routes.md) in the
    same commits as any route/schema change.

## Implementation Plan

### Phase 0: Immediate Standalone Performance & Correctness PRs (off `origin/main`)

- [ ] **PR 0a — Guarded C-first YAML acceleration:** Implement guarded
  `yaml._yaml.CParser` YAML 1.2 composer in `frontmatter_yaml.py` with
  `METABROWSER_PURE_YAML=1` and pure `ruamel` fallback; add `pure=True` to
  `structured/parser.py:308`; benchmark with `devtools/frontmatter_bound_benchmark.py`;
  add `make test-yaml-accelerator` + CI parity lane (`c-first` vs.
  `pure`); update CPython+GIL install docs, `SetupGuide.swift`, Homebrew template, and
  `metab doctor` to recommend `metabrowser[yaml-accelerator]`.
- [ ] **PR 0b — On-demand Copy-as-YAML:** Remove eager `_pretty_yaml` from default
  `/api/plugin/structured/parsed` responses and serve bounded pure-Python YAML on demand
  when “Copy as YAML” is triggered; update structured tests.
- [ ] **PR 0c — Honest SoftSchema discovery, schemas-first, bounded previews, and warm
  cache:** Add SQLite `files.kind = 'other'` 4 KiB prefix-sniff pre-filter and transient
  `*.tmp` exclusion in `softschema/indexer.py`; enforce schemas-first ordering; fix warm
  fast-path cliff with non-empty `problems`; bound `_json_value` grid previews to
  `O(limit)` in `softschema/source.py`; lift `_RECORD_READ_MAX_BYTES` in
  `softschema/routes.py`; add regression tests for mixed directories and warm reuse.
- [ ] **PR 0d — Root-array sub-table excerpt fix:** Forward `openRecordTable` /
  `recordTableHref` in `static/structured-excerpt.js` and enable `.structured-subtable`
  for root-level arrays of objects in `static/structured-node-table.js`; add DOM session
  tests.
- [ ] **Parallel Track B — Upstream `softschema` PRs 1–5 (in `softschema` repo):** Land
  schemas-first + `schemas_complete` (Py+TS), fast non-SoftSchema JSON/YAML rejection +
  skip unrepairable `repair` + `_JSON_NEGATIVE_ZERO` fix (Py+TS), single-pass `ruamel`
  event constructor + ASCII fast paths (Py), fast-accept structural validator + TS
  `cachedValidator` fix (Py+TS), and official `fast` optional extra.

### Phase 1: Unified Single-File Values View (Tier A + Tier B up to `8 MiB`)

- [ ] Refactor `structured_nodes.py` into a unified lazy node adapter supporting both
  Tier A (`_Value` byte-span AST for small files and all Markdown excerpts) and Tier B
  (`structured/parser.py` shared `_PAYLOAD_CACHE` up to `8 MiB` for large standalone
  JSON/YAML) with bounded canonical `copy=row` and `discover_wrapped_tables()`.
- [ ] Lift `structured/parser.py:370-374`’s hidden `1 MiB` / `65,536`-node YAML ceiling
  under C-first parsing (with recorded benchmark measurements), raise
  `WRAPPED_TABLE_MAX_DEPTH` to `3`, and scope `values_window=expanded` cleanly.
- [ ] Add unit, DOM session, and tryscript golden tests for 128 KiB–8 MiB JSON and 48
  KiB–8 MiB YAML Values, Tree, Table, wrapped tables, and `copy=row`.

### Phase 2: Generic `subtable_cell` Nested-Array Drill-Down UX

- [ ] Add generic `subtable_cell(...)` envelope (`SUBTABLE_INLINE_MAX_ROWS = 10`,
  `SUBTABLE_PREVIEW_ROWS = 5`, `SUBTABLE_PREVIEW_COLS = 6`) to `table_source.py` and
  emit it from `softschema`, `structured/records.py`, and `unknown_jsonl`.
- [ ] Implement `<N> rows` pill chips (with zero-fetch scalar-column tooltips and
  compact column sizing) in `table-model.js` / `table-view.js`, promote populated
  object-array columns in `softschema/source.py`, and render clean inline/preview
  `.data-grid.table-record-subtable` blocks in Record Detail.
- [ ] Add sibling-table switcher dropdown for multi-array standalone files in
  `structured/index.js` / `table-view.js` and ephemeral `history.state` return
  navigation (`<- <ParentTable>`) keeping canonical permalinks clean.
- [ ] Add unit, browserless DOM session, real-Chrome, and golden parity tests.

### Phase 3: Externalized Heavy Payloads, Streaming/Parallel Indexing, Progressive Validation, and Live Delta Refresh

- [ ] Bump `SOFTSCHEMA_CACHE_SCHEMA_VERSION` to `2` with `values_external = 1` compact
  SQLite table projections (`< 4 KiB` typical) and on-demand full record materialization
  in `CollectionSource.record()`.
- [ ] Replace the `64 MiB` total-disk-bytes scan cliff with parallel bounded-memory
  streaming indexing (using Stage 1 guarded `CParser` fast-browse parse with
  `softschema` fallback so `3.14t` also runs at C speed).
- [ ] Implement two-stage publication (`phase = "validating"` browse-first tables +
  progressive background validation prioritizing active table/visible rows with SQLite
  verdict caching) and non-blocking progress UI in `softschema/index.js`.
- [ ] Add debounced delta watcher refreshes for actively written directories.
- [ ] Benchmark cold/warm load, refresh latency, and peak RSS on 100-entity and
  synthetic 500-entity / 250 MiB corpora; update
  [SQLite Architecture](../../architecture/arch-sqlite.md),
  [Large Content Rendering](../../../arch-large-content-rendering.md), and
  [Parity Registry](../../architecture/arch-parity-registry.md); pass full `make verify`
  and `make test-yaml-accelerator`.

## Testing Strategy

- **YAML C-first vs. pure parity (Phase 0a):** Every `frontmatter_yaml`, `structured`,
  and `softschema` test runs identically under `c-first` (`--extra yaml-accelerator`),
  `CParser` default, and forced `pure` mode (`METABROWSER_PURE_YAML=1`,
  `SOFTSCHEMA_PURE_YAML=1`, `FRONTMATTER_FORMAT_PURE_YAML=1`), including YAML 1.2
  scalars (`on`/`off`/`yes`/`no`, ISO dates), duplicate keys, and `#542`
  alias/merge/deep flow DoS vectors.
- **Mixed-directory & warm-cache invariants (Phase 0c):** 100+ non-SoftSchema JSON files
  with backslash escapes and `> 2^53` integers produce zero `$problems`, zero
  `total_byte_limit` errors, and 100% schema binding when `schemas/` sorts after data;
  transient `*.tmp` files are ignored; second scan of an unchanged mixed or
  problem-bearing folder opens zero unchanged files.
- **Large-file Values & wrapped-table invariants (Phase 1):** JSON and YAML files from
  `128 KiB` to `8 MiB` render in Values with `O(page)` paging, canonical `copy=row`, and
  wrapped-table discovery sharing one `_PAYLOAD_CACHE` parse with Tree and Table.
- **Nested-array drill-down invariants (Phase 2):** Grid chips, Record Detail inline
  (`<= 10` rows) vs. 5-row scalar-first preview (`> 10` rows), multi-array sibling
  switcher, roving keyboard focus, and Back/return state pass browserless DOM sessions,
  real headless Chrome checks, and tryscript goldens.
- **Externalized-payload & two-stage validation invariants (Phase 3):** Records with
  `values_json > 256 KiB` persist cleanly (`complete = 1`, `values_external = 1`),
  sort/filter/search from cache, materialize full nested fields on row open, and
  converge to identical `valid`/`invalid`/`repaired` verdicts without re-validating
  unchanged records across restarts.
- **Release gate:** Every PR passes `make verify` and `make test-yaml-accelerator` with
  measured timings recorded beside every new or updated constant per
  [Performance Architecture](../../../arch-performance.md).

## Rollout Plan

- **Phase 0 PRs (0a, 0b, 0c, 0d)** ship independently off `origin/main` in parallel
  where file sets are disjoint (`0a`, `0c`, `0d` in parallel; `0b` cleanly layered on
  `0a`’s `structured/parser.py` touch), giving immediate speedups and error elimination
  on the next `main` build.
- **Parallel Track B (`softschema` PRs 1–5)** ships in the upstream `softschema`
  repository (with explicit merge approval per `softschema`’s policy grants) and is
  adopted in Metabrowser on the next reviewed `softschema` release.
- **Phases 1, 2, and 3** ship sequentially (or as a clean formal stack) on top of Phase
  0; bumping `SOFTSCHEMA_CACHE_SCHEMA_VERSION` in Phase 3 cleanly replaces older local
  SQLite caches via `LocalSqlitePool.replace_database()` with zero compatibility shims.

## Decisions

1. **YAML acceleration is on by default across all platforms via `yaml._yaml.CParser` in
   `frontmatter_yaml.py` (core `pyyaml==6.0.3`), plus `metabrowser[yaml-accelerator]`
   recommended by default on CPython+GIL installs.** Keeps `3.14t`, `win_arm64`, and
   `--no-build` 100% green while making YAML parsing 6–78x faster everywhere.
2. **Ship Phase 0 as focused standalone PRs off `origin/main` before larger refactors.**
   Isolates security-critical YAML parser changes from UI and SQLite schema v2 work and
   delivers immediate relief on live large directories.
3. **On-demand Copy-as-YAML (remove eager `pretty_yaml` from `/parsed`).** Eliminates
   the 99.6% mid-sized JSON parse stall and halves JSON response sizes.
4. **Per-record nested-array drill-down (`<= 10` rows inline, `> 10` rows 5-row
   scalar-first preview + `Open full table`, `<N> rows` grid chips, sibling table
   switcher); defer cross-entity flattened child tables to a separate backlog bead.**
   Matches `values_external = 1` memory bounds and stays 100% SoftSchema-agnostic.
5. **Fix collection bugs and hot paths upstream in `softschema` (PRs 1–5, Py+TS parity)
   alongside Metabrowser’s immediate Phase 0c protection.** Prevents any `softschema`
   consumer from hitting false `unreadable` JSON records or schema starvation.

## References

- [Standalone Table Platform and SoftSchema Layering Overhaul](plan-2026-12-30-table-and-softschema-overhaul.md)
- [Unified SQLite Architecture, NFS Safety, and Cache Parity](plan-2026-12-30-sqlite-architecture-and-nfs-safety.md)
- [SoftSchema Collection Tables](plan-2026-11-26-softschema-collection-tables.md)
- [Shared Values, Tree, and Source Views](plan-2026-11-26-structured-data-views.md)
- [SQLite Architecture](../../architecture/arch-sqlite.md)
- [Plugin System Architecture](../../architecture/arch-plugin-system.md)
- [Parity Registry](../../architecture/arch-parity-registry.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Performance Architecture](../../../arch-performance.md)
- [Large Content Rendering](../../../arch-large-content-rendering.md)
- [Caching Architecture](../../../arch-caching.md)
- [Supply-Chain Security](../../../../SUPPLY-CHAIN-SECURITY.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
