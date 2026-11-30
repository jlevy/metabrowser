# fdu Inventory Engine: Where the Memory and the Read Time Go

Subject: fdu 0.6.0 (`v0.6.0` = `4450be7`) and the Metabrowser adapter at `7d8c0b3a8`
(4h), CPython 3.13, Linux, 4 CPUs.
Load average 0.6–5.9 during runs; times are medians of 5–9 repeats with CPU time beside
wall; causal claims rest on load-independent counts (allocations, callgrind
instructions, live heap bytes).
Saved by the orchestrator from the investigating agent’s hand-back (its file write was
refused). Evidence under `evidence/`.

## Verdict

Both suspicions are right, and neither is inherent to fdu’s design.

- Memory: fdu’s opened index costs 733 B heap/entry (221 MB at 301k) — about what
  CPython objects cost the Python engine (~780 B/entry) and 11–22× a first-principles
  floor. fdu’s own research targeted 25–60 B/entry and measured its detached layout at
  ~490; the opened serving indexes then added copies of every name and path, and 17% of
  the heap (`recent_files`) is maintained on every commit and read by nothing.
  The adapter’s mirror adds more than the whole fdu index again (+372 MiB RSS at 300k).
- Repeated catalog is 8–10× slower than Python (897 vs 91 ms at 50k), and fdu’s
  traversal is only 7% of it: 49% is fdu’s own Python layer re-validating the dicts its
  binding just built, 16% PyO3 building them, 16% the adapter, 13% holding every page.
  A columnar binding prototype returns identical records in 122 ms (5.5×). Python’s
  repeat is not cached; it is one pass over objects that already exist.
- fdu core has a per-row misdesign hitting every caller: reads build each candidate’s
  whole row (10.6 allocations) before testing the selection.
  Selecting first makes `Aggregate` 15–20× faster in a prototype (53 → 3.4 ms at 50k);
  the same pattern is the root cause of the 1.3–2.4 µs/entry of selected `Report` reads.

fdu can plausibly beat Python on both default-flip gates, but not as it stands.

## Strict Improvements for Every fdu Caller (Class a)

Paths under `crates/fdu-core/src` unless noted.

| # | Change | Gain | Evidence |
| --- | --- | --- | --- |
| A1 | Select before materializing in `Flat` and `Aggregate` | `Aggregate`+selection 53 → 3.4 ms at 50k (15×), allocations 548,461 → 10; `Flat` 63 → 48 ms | prototype, `evidence/p1_base_vs_p1_50k.txt` |
| A2 | Classification without per-row allocation | `Flat` 48 → 14 ms at 50k; 7.6 → 2 allocs/row | prototype bound, `evidence/p1b_fast_50k.txt` |
| A3 | Use or stop maintaining unread indexes (audit U5) | −125 B/entry, 17% of opened heap (37.6 MB at 300k) + commit work | `evidence/rust_probe_300000_unobserved.txt` |
| A4 | One shared string per name and per path | ~−110 to −160 B/entry | same |
| A5 | Slot diet: `u32` parent, `u32` revisions, boxed name | 136 → ~96 B/slot | same |
| A6 | Fit the arena when discovery completes | −101 B/entry at 300k (cap 524,288 for 301,105) | same |
| A7 | Selected `Report` walks (audit U7) | 6,400–19,300 instr/entry vs 120 for `ages`; expect ≥10× | callgrind, `evidence/callgrind/` |
| A8 | fdu-py rows as native objects / columns, no dict round trip | catalog 665 → 122 ms at 50k, identical records (5.5×); image rows 925 → 182 ms | prototype wheel, `evidence/columns_*.json` |
| A9 | Bounded or summarized journal polls | discovery follow costs 775 ms decode at 50k, 2.6 s at 300k (26 µs/change) | `evidence/changes_follow.jsonl` |

- **A1** (`opened/read.rs` `flat_projection`, `aggregate_projection`; `index.rs`
  `entry_value_of`): today every entry gets `path_of` (Vec + PathBuf), a re-escaped
  portable `String` (though the iterated key is that string), and `classify_name` (≤5
  Strings) before `admits`, which reads only key, kind, attrs, ignored.
  Build `Candidate` from key + retained facts, admit, then build rows only for admitted
  entries. ~40 lines in `prototypes/fdu-v0.6.0-perf-prototype.patch`. Low risk; `Work`
  counters and rows unchanged.

- **A2** (`classify.rs`): five `Option<String>` per row from immutable registry strings
  → shared (`Arc<str>`/ids), memoized per `ext_id`/exact name; one sized allocation for
  the native path. Bound measured at 0.28 µs/row.

- **A3** (`index.rs` `ServingIndexes`): `recent_files`, `semantic_by_directory`,
  `exact_name_by_directory` maintained per commit, read only by tests (fdu plan
  `fdu-a0cf` remainder).
  Serve `recent`/`types`/`families`/window counts from them (300–820 ms full passes at
  300k → limit-row reads), or stop maintaining them.

- **A4**: `Entry.name`, `DirectoryChildren::Mutable`, `PortableChildren`,
  `portable_entries`, `RecentKey.portable_path`, `PortablePath(String)`: names ×3, paths
  ×2 = 486 of 733 B/entry.
  `PortablePath(Arc<str>)`; share names or key child maps by `EntryId`.

- **A5** (`Entry`, `Slot`, `EntryId`): `size_of::<Slot>()` 136; `Option<EntryId>` 24 B
  (no niche); `u64` revision/generation; 24-byte `OsString`. fdu’s own list
  (performance-frontier research, finding 6/H22). Detached index 82.5 MB at 300k, 71 MB
  slots.

- **A6**: `shrink_to` with headroom at `Coverage::Complete` and detached build return.

- **A7** (callgrind, 21,105 entries):

| Report | instr/entry | 50k | 300k | Where |
| --- | ---: | ---: | ---: | --- |
| `ages` (floor) | 120 | 1.4 ms | 16 ms | one pass over retained facts |
| `types` | 6,400 | 57 ms | 299 ms | 45% classify+flags, 38% path joins, 15% `controls_known_in` |
| `summary` + `since` | 8,000 | 80 ms | 450 ms | 94% `RootRead::new` (re-escape, String growth, controls) |
| `recent limit=50` | 4,900 | 44 ms | 359 ms | owned `FileRow` per entry + full stable sort |
| `tree` + `include` | 13,700 | 104 ms | 593 ms | 56% `Pattern::matches` allocating per call |
| `tree` + `ignored=exclude` | 15,700 | 115 ms | 721 ms | three passes |
| `types` + `ignored=exclude` | 19,300 | 187 ms | 820 ms | three passes + classification |

Root causes: `RootRead::new` rebuilds/re-escapes paths held sorted in
`portable_entries`; per-entry `controls_known_in` (a per-directory fact); `types`
classifies from path despite `ext_id`/tallies; `recent` materializes and sorts all
files; `ignored=exclude` adds passes instead of the maintained `unignored` partition;
`match_components` allocates a Vec.
U5 = A3 is (a); U7 = A7 is (a).

- **A8** (`fdu-py/src/opened_binding.rs`, `python/fdu/opened.py`): each row crosses four
  representations (3 dicts/22 keys → re-validated dataclasses + `pathlib.Path` → caller
  record). 50k rows: dicts ~140 ms, decode 437 ms (the largest single cost).
  Frozen `#[pyclass]` rows or lazy page objects, plus an additive columnar accessor.

| Shape, 50k rows | ms |
| --- | ---: |
| Stock | 665 |
| Skip dataclass decode | 298 |
| Columns + A1 | 122 |
| Columns + A1 + A2 | 102 |
| Native columns only (A1 / A1+A2) | 38 / 14 |

- **A9** (`engine_contract.rs` `ChangeRequest`): polls return every retained commit and
  change as dicts then dataclasses (10k–25k changes per poll).
  Adapter peak RSS before any read 180 MiB at 50k (112 settled), 387–445 at 300k (279).
  Additive `max_commits` and an impact-only detail level.

## Trade-Offs (b) and Metabrowser-Specific (c)

| # | Change | Class | Cost |
| --- | --- | --- | --- |
| B1 | Arena-packed entries, `u32` permutation orders (40–60 B/entry) | b | storage rewrite; O(n) inserts in huge dirs; decide after A3–A6 |
| B2 | Different global allocator for the wheel | b | glibc kept 150 MiB after a 133 MB transient; affects embedders |
| B3 | Smaller default journal | b | 4.6 MB constant; less replay for slow consumers |
| C1 | Adapter: delete the mirror; composed kinds from `Report` | c | −372 MiB at 300k; no 1.1–8.6 s build |
| C2 | Adapter: translate native pages as read | c | `_paged` holds all pages: ~410 MiB transient at 300k |
| C3 | Adapter: memoize catalog by fdu version | c | only if A8 does not land |
| C4 | Contract: cheaper `CatalogRecord` | c | 1.5 µs/record floor for both providers |
| C5 | Adapter: per-read fixed overhead | c | 0.3–0.6 ms vs 0.1–0.25 for entry/directory |

## Memory Evidence

fdu core alone (pure Rust, live-byte allocator, glibc-chunked):

| Component | 50k | 300k | B/entry at 300k |
| --- | ---: | ---: | ---: |
| Arena slots (136 B × capacity) | 8.9 MB | 71.3 MB | 237 (136 at fit) |
| Entry names | 2.9 MB | 16.9 MB | 56 |
| Per-directory child maps (2nd name copy) | 5.1 MB | 29.0 MB | 96 |
| `portable_children` (3rd name copy) | 5.2 MB | 29.1 MB | 97 |
| `portable_entries` (full path) | 5.8 MB | 33.8 MB | 112 |
| `recent_files` (full path again; unread) | 6.4 MB | 37.6 MB | 125 |
| Roll-ups and semantic tallies | 5.4 MB | 5.6 MB | ~5 KB/dir |
| Journal (4 MiB budget) | 3.2 MB | 4.6 MB | constant |
| **Total live heap, settled** | **41.7 MB** | **220.8 MB** | **733** |

Whole process through Metabrowser (RSS MiB; 36 imports baseline):

| State | fdu 50k | Python 50k | fdu 300k | Python 300k |
| --- | ---: | ---: | ---: | ---: |
| Settled, before reads | 111 | 82 | 279 | 269 |
| Peak before reads | 180 | 82 | 387–445 | 269 |
| After full catalog, no mirror | 121 | 88 | 281 | 285 |
| After composed reads (mirror) | 179 | 101 | 685 | 333 |

Attribution of 685 MiB at 300k: imports 36; fdu core 234; adapter mirror 372; allocator
free lists 40–60; binding at rest ~0. With no mirror: tie at 300k; fdu 20–35% worse at
50k (constants).
Floor ~33–65 B/entry; fdu opened 733, detached 295, Python ~780. A1–A6 →
~350 B/entry; B1 → ~100.

## Repeated Catalog (50,000 rows)

| Layer | ms | Share |
| --- | ---: | ---: |
| fdu core traversal, selection, rows | 63 | 7% |
| PyO3: three dicts per row | 140 | 16% |
| fdu Python layer: dicts → dataclasses | 437 | 49% |
| Adapter: → `CatalogRecord` | 140 | 16% |
| Other: page accumulation, collector, thread hop | 118 | 13% |
| **fdu total** | **897** |  |
| **Python provider** | **91** |  |

Same split at 20k (315 vs 34) and 300k (6,522 vs 1,007). Columns take fdu to ~1.3×
Python; beating Python needs C3/C4 or host-serialized native rows (14–38 ms).

## Other Gaps

- Filtered tree first read (1,149 vs 72 ms at 50k) is the mirror build only; with no
  mirror, `Report(tree, selection)` is 104–115 ms today, near 0.6 ms after A7.
- Directory repeat: engine answers in 5 µs; rest is per-row conversion (A8) + ~0.25–0.3
  ms fixed per read (thread hop, whole-state + Diagnostics decode, `empty` probes; C5).
- Open to settled is fdu’s win (1.4–1.6 vs 2.2–2.4 s at 50k; 3.3–6.4 vs 12.7–13.2 s at
  300k); 2–3.7 s of fdu’s is A9.

## Gates 6 and 7

Gate 7 (settled memory ≤ Python): fails 2× today; tie at 300k with C1; passes at 300k
with C1+A3+A6; with A4/A5/A9 roughly 175 vs 269 MiB at 300k, ~80 vs 82 at 50k
(estimates). Never while the mirror exists.

| Read, 50k | fdu today | Python | Passes with |
| --- | ---: | ---: | --- |
| Open to settled | 1.4–1.6 s | 2.2–2.4 s | passes |
| Entry | 0.31 ms | 0.16–0.22 ms | C5 |
| Directory page | 0.5–1.0 ms | 0.2–0.4 ms | A8, C5 |
| Catalog repeat | 740–900 ms | 91–115 ms | A8 (1.3×) + C3/C4/native rows |
| Composed first | 1,040–1,150 ms | 58–72 ms | C1, then A7 |
| Composed repeat | 59–68 ms | 65–77 ms | via mirror; after C1 needs A7, A3 |
| Rollup / navigation repeat | 11–16 / 1.2–1.6 ms | 0.4 / 0.9–1.0 ms | A3 or an answer memo |

Minimum set for both gates: C1, C2, A1, A3, A6, A7, A8.

## Prioritized Lists

Upstream fdu: A1; A8; A3/U5; A7/U7; A2; A6, A5, A4; A9; B2/B1 only after measuring.

Adapter: C1; C2; adopt A8 columns when released (C3 until then); C5; until A9, do not
decode discovery commits the host answers with `all_dirty`.

## Limits

One synthetic corpus with short names (A4 understated); no `perf`/`py-spy` (callgrind +
stage timers); A4–A7 sized from components, not prototyped; ~10% of native heap at 300k
unattributed; Rust timings moved up to 2× under load (counts did not).

## Artifacts

`scripts/`, `prototypes/fdu-v0.6.0-perf-prototype.patch` (A1, A2 bound toggle
`FDU_PERF_FAST`, `read_flat_columns`, memory scaffolding, `examples/mb_probe.rs`),
`fdu-src/` (worktree of ~/fdu at v0.6.0 with the patch), `target/`, `wheels/`,
`proto-site/`, `evidence/`, `corpora/` (2.3 GB). Rerun Python probes from a 4h checkout:
`PYTHONPATH=. uv --config-file uv.toml run --frozen --extra fdu python ~/fdu-perf/scripts/probe_engine.py <corpus> <python|fdu>`.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
