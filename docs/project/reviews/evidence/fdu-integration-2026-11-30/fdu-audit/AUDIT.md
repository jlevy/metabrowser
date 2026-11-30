# Audit: How Metabrowser Uses fdu, and the Correct Integration

Date: 2026-11-30. Scope: fdu `v0.6.0` (`4450be7`; `main` `9d6dba3` has identical
`crates/`, so one answer covers both) and Metabrowser at
`claude/cool-edison-avg57h-4h-unreadable-dirs` (`7d8c0b3a8`).

Everything here was re-derived from source and from probes against the real fdu 0.6.0
wheel. Probes are in `probes/`, their output in `evidence/`; `probes/run_all.sh` re-runs
the correctness set from any Metabrowser worktree at 4h.

## Verdict

**The composition design rests on a false premise.** Five kinds were declared to have
“no fdu projection” and are answered by copying the whole index into Python and running
the Python engine over the copy.
fdu 0.6.0 already answers most of them from one coherent read, through a projection the
adapter never calls: `ReportProjection`, fdu’s own `Query` and view machinery run over
the retained index at one version.

Measured against the Python provider on a corpus built to separate the edge cases:

| Kind | Earlier verdict | Native today (fdu 0.6.0, no mirror) | Evidence |
| --- | --- | --- | --- |
| `recent` | composed, “missing” | **Identical, 10 of 10 cases**, every field | `p05` |
| `navigation` | composed, “missing” | **Identical on 6 of 8 fields**; the two extension lists differ only in extension *level* | `p06` |
| `filtered_tree` | composed, “missing” | **Identical, 10 of 10** cases whose filter rejects symlinks; 2 differ only by symlink leaves; `type_group` unmappable | `p03`, `p04` |
| `grouped_tree` | composed, “missing” | Age groups **identical, 10 of 10** without symlinks; type groups unmappable | `p10` |
| `rollup` | composed, “scalars only” | **Every emitted node’s facts identical** (totals, unignored totals, newest, ignored, child order); extension tallies differ only in level; no `dominant_ext` | `p07` |

No kind needs a substantial fdu feature.
What is missing is small and general: four selection and row-shape gaps, one tally-level
decision, and performance work fdu’s own plan already lists as open (`fdu-a0cf`): fdu
maintains a recency order and per-directory classification tallies on every commit, and
**no read uses them**.

Under churn the difference is structural, not a tuning matter.
With a writer committing as fast as fdu allows, native single-read answers returned 111
of 111 with no refusal; the 4g composing adapter returned 0 and refused 3, each after
its 5 s retry budget (`evidence/p11_churn.txt`).

One caveat on cost, so nobody over-reads this: **native today is correct but not yet
fast**. Any report with a selection walks the index in Rust at about 1.3 to 2.4 µs per
entry: 65 to 125 ms at 51k entries, 360 to 710 ms at 301k (`evidence/p09_*`). That is
Python-provider parity per read (40 to 117 ms at 51k, `evidence/p08_cost_50k.txt`), with
no image build (1.1 s at 51k, about 11 s at 300k), no mirror memory, and no churn
failure. Unfiltered views that read retained state already cost 0.05 to 20 ms at 301k.
Closing that gap is upstream items U5 and U7.

## Per-Kind Mapping

Verdicts: (a) natively answerable today; (b) native with a small general fdu addition;
(c) needs a substantial fdu feature; (d) a Metabrowser semantic that should change.

| Kind | Contract semantics | fdu-native mapping | Verdict | Evidence |
| --- | --- | --- | --- | --- |
| `entry` | One path: presence (three-valued), type, logical ext, size, mtime, ignored; a folder’s all and unignored totals, newest file mtime, `empty` | `Lookup`. Folder totals are `Entry.rollup` (`PartitionRollUpSummary`), maintained per commit. `empty` is not derivable: the rollup counts files, not symlinks, so the adapter probes with `Tree` pages | (a); `empty` is (b), U8 | `p00` (6 of 6 identical through the adapter) |
| `directory` | Breadth-first level order, folders first, name bytes; `max_depth`; `include_ignored=False` prunes subtrees; pages and continuation | `Tree{path, depth, include_ignored, page}` and `Continue`, from `portable_children`, maintained per commit. Same order by construction | (a); paging under churn is (b), U9 | `p00` |
| `catalog` | Regular files in canonical path order; terminal-suffix, ancestor-name, size, ignored predicates; exact-or-capped total; pages | `Flat(EntrySelection, COMPACT)` over `portable_entries`, plus `Aggregate` for the total | (a); cost belongs to the parallel perf report; churn is (b), U9 | `p00` |
| `filtered_tree` | Folders that hold a kept leaf to `max_depth`, each with totals over kept files; kept leaves; `matching_files/bytes/leaves`; filter by extension, filename, recency, age band, minimum size, ignored, type group | One `ReportProjection(view=tree)`: `Selection(include=globs, min_size, since, before, kinds, ignored, time=modified, size=apparent, depth, sort=name, min_share="0%")`. Node `files/bytes/newest_file_time_ns` are the selected totals; the root node is the `matching_*` totals. The adapter flattens the nested tree to level order, which is work bounded by the rows returned | (a) for the filters `/api/tree` sends without a group; (b) for `type_group` (U2), symlink leaves (U3), exact logical-extension matching (U1); (d) paging, and three dead or accidental fields | `p03`, `p04` |
| `grouped_tree` | Up to 8 filtered trees under one shared filter, one version | One read carrying one tree report per group (`MAX_READ_PROJECTIONS` is 16). `[since, before)` is half-open exactly as the age bands are | (a) for age groups over files; (b) U2 for type groups, U3 for symlinks; (d) paging | `p10` |
| `rollup` | `RollupResult` browser wire model: node tree expanded heaviest first under a node budget, `rest` buckets, `dominant_ext`, extension tallies, file-type breakdown, compact encoding | Facts: `view=tree, sort=size` gives each node’s bytes, files, ignored share, newest file time, with `omissions` as the remainder; `view=extensions` and `types` give the tallies. The *wire model* and the expansion policy are Metabrowser presentation | (a) for node facts; (b) U4 (tally level), U6 (subtree scope), U10 (`dominant_ext`); (d) D22: the provider returns facts and the host builds `RollupResult` | `p07` |
| `navigation` | Root summary (tracked and ignored files and bytes); top extensions at logical and canonical level; family tallies; preset tallies; recency-window counts; oldest and newest mtime | One read: `summary`; `types` twice (all, `ignored=exclude`), mapped kind → family → group through the registry the adapter already parsed; one `summary` with `since=` per window; `recent, reverse, limit=1` for the oldest | (a) for summary, families, presets, windows, oldest, newest; (b) U4 for both extension lists; (d) presets are the registry’s groups | `p06` |
| `recent` | Regular files; rank ignored last, then mtime descending, then path; return mtime descending then path; exact-or-capped total; ignored ancestor folders | `ReportProjection(view=recent, time=modified, limit=max_rows, kinds=file, ignored=exclude)`; with ignored included, a second report with `ignored=only` fills the remainder. `bound.total` is the count. Ties already break by path | (a) | `p05` |
| `diagnostics` | Provider identity, work, watch state, issues | `Diagnostics` plus `state()` | (a) | `p00` |

### Field-level notes

- **Counts and sizes.** `summary` and tree nodes carry `files`, `bytes` (apparent) and
  an `ignored` tally, so tracked = total − ignored.
  Both partitions are maintained (`InternedPartitionRollUp.all` and `.unignored`).
- **Ignored flags.** fdu’s `ignored` is the effective flag (an ignored folder’s
  descendants are ignored), which is what `include_ignored=False` means in the contract.
- **mtimes and bands.** `TimeBasis.MODIFIED` reads mtime.
  `TimeWindow` is `[since, before)`, identical to `mtime >= cutoff` and `mtime < floor`
  in `_CompiledInventoryFilter`. fdu-py takes `datetime` (microseconds) where the core
  takes nanoseconds: a tiny gap, folded into U1.
- **File-type families and groups.** With the classification profile (D9), the `types`
  view’s kind ids map through the registry to exactly the Python provider’s family and
  preset rows, real `FILTER_TYPE_PRESETS` included.
- **Extension level.** fdu has three levels (raw, logical, canonical;
  `fdu-engine-architecture.md`, “Classification and Extension Levels”). Its maintained
  per-directory tally and its `extensions` view are **raw**. Metabrowser’s rollup and
  navigation are **logical** (and canonical).
  They agree on ordinary names and part on `release.v2.zip` (raw `.zip`, logical
  `.v2.zip`) and `file.c++` (raw `.c++`, no logical).
  This is the one real semantic gap, U4.
- **Paths.** A report row inside an opened read carries the native relative path; only
  its selection matches portable names.
  `canonical_inventory_path` is total, so the adapter maps it today.
  Rows should carry `portable_path` like every other opened row (U1).
- **Sort orders.** Level order is the adapter flattening a name-sorted nested tree,
  folders first: output-bounded.
  Recent’s two orders are reproduced exactly.
- **Bounds.** Each report takes `max_work` and answers a typed `LimitResult`, which maps
  to `QueryLimitProjection`. A report is complete-or-limit: it never pages.

### Semantics that should change (d)

| Semantic | Why it is accidental | Change | User-visible effect |
| --- | --- | --- | --- |
| Filtered and grouped trees page (`after`, `next_page`) | The host assembles every page before it answers (`tree_page_assembly.py`), so paging bounds nothing and forces pinned multi-read answers. D7 already says so and is open; fdu’s plan says the paging field “must be removed before the native provider lands” | Decide D7: complete-or-limit, no continuation | None, except that a filtered tree can no longer fail with `inventory_version_moved` |
| `RollupProjection` and `NavigationProjection` carry browser wire models | The treemap’s expansion policy and JSON shape are presentation. D22 already says so and is open | Decide D22: providers return facts; `inventory_rollup.py` builds `RollupResult` for every provider | None |
| `NavigationQuery.presets` as arbitrary `(id, values)` | The host only ever sends the registry’s own groups, and group membership reproduces the answer exactly (`p06`) | Presets are the registry’s display groups; drop the parameter | None |
| `InventoryFilter.type_families` | No caller sets it (`grep type_families= src/`) | Delete | None |
| A filtered folder row’s `mtime_ns` and `unignored_*` are the *unfiltered* values beside filtered `total_*` | `replace()` overwrote three fields and left the rest; a row can say 4 total files and 6 unignored | Filtered rows carry selected totals only; `tree.py` reads only `total_files`, `total_size`, `newest_mtime_ns`, `empty` | None |
| Extension filter matches the logical extension exactly, or by suffix only when the registry knows the suffix | A filter for `.qqq` rejects `model.v3.qqq`, while `.zip` accepts `release.v2.zip` | Match the terminal suffix, as `CatalogQuery` already does | A type filter on an unregistered extension also matches multi-dot names |
| Rollup lists every extensionless filename as its own tally | Unbounded cardinality per directory; fdu tallies only names the registry declares | List registry-declared names; lump the rest | The breakdown’s “no extension” list shows known names (`Makefile`, `LICENSE`) and one remainder row |
| `valid_until_ns` on two projections | “Unset by every provider and read by nothing” (contract comment) | Delete | None |

## Where Earlier Work Went Wrong

1. **“Only three of nine kinds map natively” (research, 2026-11-17).** The table equated
   “no dedicated projection variant” with “no native answer”.
   It omitted `ReportProjection`, which is item 4 of fdu’s projection vocabulary, and
   which fdu’s own plan maps to filtered tree, rollup, navigation, and recent
   (`plan-2026-08-25-fdu-opened-root-inventory-engine.md`, “Coherent reads”). Specific
   claims that do not hold:
   - Recent “none (`Report` sorts everything and returns native paths)”. The sort is
     Rust work inside `max_work`, and the native path maps through the total escape.
     Ten of ten cases are identical.
   - Filtered tree and grouped tree “none”.
     The selected-tree report exists.
   - Navigation “none”. `summary`, `types`, `extensions`, and windowed summaries exist.
   - Rollup “scalars only”.
     The tree view returns the bounded node tree with ignored shares and omissions.

   The costs it measured for “fallbacks” (8 to 100 times Python) were for `Flat`-image
   fallbacks, and were attributed to the kinds rather than to that method.
   **It led to** F9 to F13 being filed as missing features sized M to L, and to every
   later step treating five kinds as unanswerable.

2. **D12 as amended on 2026-11-30.** It replaced “answer natively or answer a typed
   unsupported result” with composition from a whole-index image in `src/`. That is the
   option the same research document eliminated ("Ship the Fallback Adapter as the
   Backend"), it breaks the plan’s Phase 2 exit ("the fdu adapter retains no mirror
   state"), and it is what fdu’s surface architecture forbids an adapter to be ("it does
   not walk the filesystem, retain an entry replica, rebuild roll-ups"). Its stated
   reason, that an explicit choice of fdu should answer every route, is met natively.

3. **The composition design.** Beyond cost and churn, it has a quieter flaw: the five
   composed kinds are answered by the Python engine’s code.
   For those kinds the fdu lane, the conformance registry, and the digest differential
   compare Python with Python, so a green fdu lane says nothing about fdu for more than
   half the algebra.

4. **The 4i premise.** “The image is necessary, so make it incremental from the
   journal.” That builds a second incremental engine in Python beside the one fdu already
   is. Its findings about the journal are correct and reusable; the problem it solves is
   self-inflicted.

5. **Sequencing.** fdu’s plan orders `fdu-a0cf` (bounded projections from maintained
   state) before `fdu-2xfp` (the adapter) and says why: “Settle the engine’s contract
   before aligning the other side against it.”
   The adapter was built first and the gap was filled in Python.

6. **fdu-side gaps that fed the confusion** (upstream’s to fix, and fair to name):
   - `ServingIndexes` (`recent_files`, `semantic_by_directory`,
     `exact_name_by_directory`) is updated on every commit, at 1.225 times a detached
     commit by fdu’s own probe, and read by no projection.
   - A report with any selection walks the index 50 to 100 times slower than an
     unfiltered view, and `types` and `recent` walk even unfiltered.
   - The plan says canonical-extension, family, and group rows “derive from bounded type
     and raw-extension tally maps”.
     The logical extension does not derive from either.
   - The tree view silently omits symlinks, and `kinds=(symlink,)` selects nothing.
   - `Report` takes `Selection` while `Flat` and `Aggregate` take `EntrySelection`: two
     selection vocabularies on one root.

### Decisions that remain right

- The neutral contract, the conformance registry, the lanes, and the strict
  expected-difference list.
  They are the oracle every native kind must pass.
- The research document’s recommendation (thin adapter, no shipped fallback, no retained
  versions) and its items F1, F3, F5, F6, F7, F14, F15, F18, F24, F26.
- D7, D13, and D22 as written.
  They are open, and should now be decided as written.
- D9. The classification profile reproduces families and presets exactly.
- D1, D3, D5, D8, D14, D17, D19, and the total canonical path.
- The native mappings of `entry`, `directory`, `catalog`, and `diagnostics`.
- “The list of composed kinds may only shrink.”

## Target Architecture

The adapter is a translation table.
Each contract query becomes fdu projections bundled into **one** `read()`, which fdu
answers under one index guard at one version; the adapter then shapes rows, with work
bounded by the rows it returns.

```
ReadRequest(queries) ──► one fdu read(projections…, expected=pin)
   entry        Lookup
   directory    Tree / Continue
   catalog      Flat + Aggregate
   filtered     Report(tree, selection)
   grouped      Report(tree, selection) × groups
   recent       Report(recent, selection) [+ ignored=only]
   navigation   Report(summary, extensions, types) + windowed summaries
   rollup       Report(tree by size, extensions, types, under=path)
   diagnostics  Diagnostics
◄── ReadResponse(version, state, results, work) ──► contract projections
```

What the adapter may hold: the native handle, the continuation ledger, and at most a
memo of an *answer* keyed by fdu version (the navigation payload, a few kilobytes).
What it may not hold: entries, images, aggregates, or the Python engine.
A test should assert that `providers/fdu_inventory.py` does not import
`providers/python_inventory.py`.

Everything incremental stays where it already is: fdu’s per-commit rollups, partitions,
classification tallies, recency order, child maps, and journal.

## Ordered Upstream fdu Changes

Each is a strict improvement for any fdu caller and follows fdu-core first, then the
command line and Python.
Sizes: XS under a day, S a small pull request, M several days.

| # | Change | API shape | Why any caller gains | Size | Retained and updated how |
| --- | --- | --- | --- | --- | --- |
| U1 | One selection and one row identity for every opened projection | Core: `ReportRequest` takes `EntrySelection` (which already composes `Selection`), and report file rows and tree nodes carry `portable_path` and, for files, `NameClassification`. Python: `ReportProjection(selection=EntrySelection)`; `Selection.since/before` accept integer nanoseconds. CLI: none; one-shot reports keep native names | One root has one filter vocabulary ("Model Every Key Concept Explicitly, in One Place"); a path from a report row passes back into `Lookup` or a filter unchanged | S | Nothing retained; a pure reader |
| U2 | Select by classification | Core: `EntrySelection.kind_ids`, `family_ids`, `group_ids`. CLI: `--type`, `--family`. Python: the same fields | “Show me the Python files” is the natural selection beside the `types` view, which today can report types and cannot select by one | S | Evaluated from the entry’s interned classification; nothing new retained |
| U3 | The tree view accounts for symlinks | Core: a tree node lists symlink leaves when `kinds` admits them and counts them in its omissions otherwise. CLI goldens change only where a symlink is selected | “Truncate Freely; Never Truncate Silently”: today a folder holding only links renders childless with no omission, and `kinds=(symlink,)` selects nothing | S to M | Nothing new retained |
| U4 | Tallies at the registry’s own level | Core: key the opened root’s per-directory semantic tally by classifier key (kind id plus logical extension) instead of kind id; `extensions` view gains `level: raw \| logical \| canonical`, raw staying the default. CLI: `--extension-level`. Python: the same field | Logical and canonical are the levels the File Rollup Format defines; kind, family, group, canonical, and logical rows then all derive from one map and the immutable registry | M | The existing `semantic_by_directory` path: merge on insert, unmerge on remove, move on reclassification, per ancestor, in the same commit. Larger key cardinality, to be measured as the plan requires |
| U5 | Serve views from retained state (`fdu-a0cf` remainder) | No API change. `types`, `families`, groups read the semantic tally; `recent` reads `recent_files` for `limit` rows; `ages` and `since/before` counts read a range of it; `ignored=exclude\|only` reads the partition instead of walking | Removes a full pass from the most common reports; `Work` then shows maintained work, not rows visited | M | Already retained and already updated per commit. This is the work that makes the existing cost pay |
| U6 | Subtree scope | Core: `EntrySelection.under: PortablePath`. `Flat`, `Aggregate`, and `recent` seek the range in `portable_entries`; `summary`, `extensions`, `types` read that directory’s maintained tallies. Python: the field. CLI: none needed (`fdu <path>` already scopes) | A report on a subfolder of an opened root costs its output, not the root | S to M | Already retained per directory |
| U7 | A selection walk that costs what `ages` costs | No API change. Walk `portable_entries` once instead of rebuilding each entry’s path and portable spelling and collecting per-directory values in a `BTreeMap` | Every `--include`, `--since`, `--min-size` report, command line included: 1.3 to 2.4 µs per entry today against 0.02 to 0.07 for `ages`. The cause was read from `query_subtrees.rs`, not profiled | M | Nothing new retained |
| U8 | Leaf counts in `RollUpSummary` | Core: `links` and `others` beside `files` and `dirs`, per partition. Python: two fields. CLI: available to the summary | “Is this folder empty” without a page probe; the research document’s F6 | M | The same ancestor merge as `files` |
| U9 | Continuations that resume by position | Core: `Continue{…, on_moved: fail \| resume}`, default `fail`; a resumed page reports the version it read. Tree and flat positions are already structural keys | A long listing completes on a changing tree without retaining history; the research document’s F26 | M | Nothing retained beyond today’s bounded continuation table |
| U10 | Optional: a directory row’s dominant classifier key | Core: `Entry.rollup` gains the top key by bytes on request (`RowShape`) | “What is this folder mostly made of” in one row | S | Read from U4’s tally |
| U11 | Optional: several selections in one tree pass | Core: a report takes up to eight selections | One pass for a grouped tree instead of one per group | M | Nothing retained |

U1 to U3 complete correctness for filtered and grouped trees.
U4 completes navigation and rollup.
U5 to U7 are the performance that the default-flip gates need.
U8 and U9 remove the two remaining adapter workarounds.
The cheap row path (F14) stays with the parallel performance investigation.

## Metabrowser Change List

Stacked on the existing stack (#682), after 4j.

| Layer | Change | Needs |
| --- | --- | --- |
| 4j | Vendor fdu at `vendor/fdu`, pinned to `4450be7`, and build the lane’s wheel from it. No behavior change | — |
| 4k | Record this audit: correct D12’s reason and the research table, state that composition is a scaffold, decide D7 and D22 as written | — |
| 4l | `recent` native through `ReportProjection`. Remove it from `COMPOSED_QUERY_TYPES`. The logical extension comes from `derive_ext(name)`, as `InventoryEntry.for_observed_file` already derives it | fdu 0.6.0 |
| 4m | D7 in the contract: filtered and grouped trees are complete-or-limit. Delete `_FilteredTreePageMemo`, the grouped continuation path, and `grouped_tree_admission`. Delete `type_families` and `valid_until_ns` | — |
| 4n | `filtered_tree` native for filters without a group | fdu 0.6.0; exact extension matching with U1 |
| 4o | `grouped_tree` native, and `filtered_tree` with group fields | U1, U2, U3 |
| 4p | `navigation` native, presets as registry groups, with a version-keyed memo of the payload | U4 for the extension lists |
| 4q | D22: `RollupProjection` carries facts; `inventory_rollup.py` builds `RollupResult` for both providers; `rollup` native | U4, U6, optionally U10 |
| 4r | Delete `ImageProjector`, `_ImageStore`, `COMPOSED_QUERY_TYPES`, `_materialize`, `_build_image`, `_image_of`, `_compose`, the compose pool, and the composition counters. Add the import-ownership test | 4l to 4q |
| 4s | `empty` from leaf counts; delete the `Tree` probes | U8 |
| 4t | D13 with resumable continuations for `directory` and `catalog` | U9 |
| 4u | Bump to the fdu release carrying U5 and U7; run the default-flip measurements | U5, U7 |

Each fdu pull request lands with a submodule bump in the Metabrowser layer that uses it,
so both sides are proven together, and each native kind is checked against the composed
answer it replaces before the composed path for that kind is removed.

## Interim Decision

- **4g (#985): ship as is**, experimental and off by default.
  Do not rework it in place.
  It carries the provider selection, the fdu lane, the digest differential, and the
  conformance oracle that every native kind is checked against, and its composed path is
  the reference each replacement is compared with.
  Reworking a reviewed pull request under a stacked one buys nothing the next layers do
  not deliver. Its documentation claim that fdu “has no projection for” five kinds is
  wrong and is corrected in 4k. Invest nothing further in the image.
- **4h (#986): ship as is.** It is about unreadable directories and observation and does
  not depend on composition.
- **4i: drop.** It optimizes the scaffold that is being deleted, adds a version-range
  ledger and memory to do it, and its premise is false.
  Keep `~/4i-design` as reference: its journal findings inform U9 and D13, and its
  catalog finding (pinned `Flat` chains fail at 5 appends a second) is the case for U9.
- **4j: keep and finish first.** A vendored fdu is what lets an fdu change and the
  adapter change that uses it land together, ahead of a release.
  Keep it free of behavior change, pinned to the 0.6.0 commit.

## Churn and Pinned Versions

- **Single-read kinds need no pin.** `entry`, `filtered_tree`, `grouped_tree`, `rollup`,
  `navigation`, `recent`, and `diagnostics` are each one fdu read under one guard.
  They cannot observe two versions, so `VersionUnavailableError` cannot arise for them,
  at any churn rate. A bundle of them in one `ReadRequest` is still one read.
- **`at_version` stays an optimistic check.** `expected=` answers the read or fails; it
  is how a caller says “only if nothing moved”.
  It is not a lease, as the contract already says.
- **Multi-page kinds are the whole remaining problem.** `directory` and `catalog` page
  because fdu caps a page at 4,096 rows to bound the GIL hold, and a continuation is
  pinned to its version.
  Under churn the chain fails.
  The answer is D13 with U9: a continuation names a position in a total order, a resumed
  page reports the version it read, and the coordinator re-reads what the journal names
  as dirty between the first and last page.
  Most catalog reads never get there: the activity tracker’s suffix filter matches far
  fewer than one page.
- **fdu’s tip-only retention should not change.** Retained versions were needed only to
  let a multi-read image finish.
  Native answers remove the image, and resumable positions cover the pages.
  This also keeps fdu’s stated non-goal of holding no historical index image.
- **`VersionUnavailableError` then means one thing:** a caller’s own `expected=` pin, or
  a continuation used with `on_moved=fail`, met a moved index.
  The adapter’s retry loop and its three worker pools shrink to one.

## What Was Not Verified

- Names that are not valid UTF-8, and the POSIX backslash (D10), through report rows.
  The mapping should hold because the escape is total, and no probe covers it.
- macOS and Windows. All probes ran on Linux with CPython 3.13.
- Extension filters through globs differ from the Python provider on the edge case noted
  under (d); U1 makes the match exact.
- `recent` with ignored entries included needs each returned row’s ancestor flags, read
  in a second pinned read of at most a few `Lookup`s. Under churn that read can fail and
  be retried; U1’s row shape removes it.
- The 36-entry corpus proves mappings, not scale.
  Costs come from the perf corpora at 51k and 301k entries, measured warm, in process,
  on a shared machine.
- The parallel performance report (`~/fdu-perf/REPORT.md`) did not exist when this was
  written. Catalog and row-conversion cost are left to it.

## Evidence Index

| File | Shows |
| --- | --- |
| `evidence/p00_baseline.txt` | Python provider and the 4g adapter agree on 24 of 24 data queries on the corpus |
| `evidence/p01_reference.json` | The Python provider’s reference answers |
| `evidence/p02_report_explore.txt` | What each fdu report view returns inside an opened read |
| `evidence/p03_filtered_tree_native.txt` | Filtered tree: 10 identical, 2 symlink-only differences, 1 unmappable |
| `evidence/p04_tree_symlinks.txt` | fdu’s tree view lists no symlink under any `kinds` |
| `evidence/p05_recent_native.txt` | Recent: 10 of 10 identical |
| `evidence/p06_navigation_native.txt` | Navigation: 6 fields identical, 2 differ by extension level |
| `evidence/p07_rollup_native.txt` | Rollup: node facts identical, tallies differ by level |
| `evidence/p08_cost_50k.txt` | Python, 4g first and warm, and native, per query at 51k |
| `evidence/p09_report_cost_50k.txt`, `…_300k.txt` | Per-view cost, and which views read retained state |
| `evidence/p10_grouped_age_native.txt` | Grouped tree by age: 10 of 10 identical |
| `evidence/p11_churn.txt` | Native 111 answers and 0 refusals; 4g 0 answers and 3 refusals |
| `probes/native.py` | The candidate mappings, each gap marked `GAP` |

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
