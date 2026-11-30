# Review of the fdu Integration Audit

Date: 2026-11-30. Reviewed: `~/fdu-audit/AUDIT.md`, its probes and evidence.
Against: fdu `v0.6.0` (`4450be7`; `crates/` is identical on `main` `9d6dba3` apart from
`crates/fdu-py/pyproject.toml`) and Metabrowser `7d8c0b3a8`
(`claude/cool-edison-avg57h-4h-unreadable-dirs`), with the real fdu 0.6.0 wheel.

My probes are in `probes/` and their output in `evidence/`. They reuse the audit’s own
candidate mapping (`~/fdu-audit/probes/native.py`) as the thing under test, on corpora
the audit did not use:

- `corpus/big`: 4,289 entries, nesting to 15 levels, 50 extensions, two `.gitignore`
  files with negations, hidden files, nine symlinks (to files, to folders, dangling, in
  an ignored folder), empty folders, hard links, a FIFO, a sparse 64 MB file, Unicode
  and glob-metacharacter names, folders named like filter targets (`x.py/`, `notes/`),
  340 files sharing one mtime, and files at 0, ±1, ±123..789 and ±1000 ns around each
  window edge. The instant is not a whole microsecond, as `time.time_ns()` is not.
- The perf corpora at 51,105 and 301,105 entries, and a 500,521-entry root (rebuilt by
  `probes/r06a_build_520k.sh`; removed after the run).

All timings were taken on a shared machine at load 5 to 7 on 4 cores.
Read them as ratios, not absolutes.

Not tested: unreadable directories (the session runs as root, so no directory is
unreadable), macOS, Windows, and names that are not valid UTF-8.

## Summary of Verdicts

| # | Claim | Verdict |
| --- | --- | --- |
| 1 | `ReportProjection` answers the five kinds identically on consumed fields | Partly. Holds for `recent`, for `filtered_tree` under filters that reject symlinks, and for six navigation fields. The audit’s field list missed two consumed fields, and its rollup verdict covers node facts only |
| 2 | Nothing is (c) | Partly. Three things the list omits are not small: a hard work ceiling, reads that walk under the index lock, and the rollup’s budgeted node tree |
| 3 | Cost | Per-entry figure confirmed. The Python comparison is unfair in both directions, and the lock cost is missing |
| 4 | Churn | The structural argument is right. The experiment is void: its native writer committed nothing. Two listed kinds are not single-read on 0.6.0 |
| 5 | U1 to U11 | All real and absent from 0.6.0. U3, U4 and U9 are undersized, U10 is not optional, U10 and U11 are application-shaped, and three items are missing |
| 6 | Errors in earlier work | Quotes are accurate. Item 1 overstates what the research document omitted, and “breaks the Phase 2 exit” overstates D12 |
| 7 | Interim decisions | 4g, 4h, 4j follow. Dropping 4i follows. The 4k to 4u labels are optimistic for 4n, 4q and 4r |

## Claim 1: Per-Kind Results

### What consumers read, which the audit’s comparison left out

- **A file row’s `ext`.** `tree.py:706` writes `"ext": entry.ext` to the browser.
  The audit’s `consumed()` (`p03_filtered_tree_native.py`) does not compare it, and
  `native._entry_from_node` returns `ext=""` for every file.
  On the big corpus that is 11,433 file rows wrong across the cases.
  It is fixable on 0.6.0: `derive_ext(name)` reproduces it exactly (verified in `r01`
  with `ALIGN=1`, and in `r02` where fdu’s `logical_extension` equals the Python `ext`
  on every row).
- **`matching_leaves`.** `server.py:3423` and `server.py:3274` send it as
  `filtered.entries`. The audit prints it but excludes it from `IDENTICAL`. It differs
  wherever a symlink is kept.

### `recent`: confirmed

`evidence/r02_recent.txt`: 24 of 27 identical on every `RecentProjection` field,
including page-boundary ties among 340 equal mtimes, ignored ranked last at 3, 50, 2,000
and all rows, nested `.gitignore` negations, Unicode and space prefixes, and the count
cap. The three differences:

- `prefix` is a raw string prefix in the contract (`python_inventory.py:2830`,
  `entry.path.startswith(query.prefix)`), and the route passes the request’s string
  through. The audit maps it as a folder (`f"{prefix.rstrip('/')}/{g}"`), so `prefix="s"`
  returns 0 rows against 554 and `prefix="README"` returns 0 against 1. The mapping also
  does not escape glob characters in the prefix.
  Either fix the mapping or decide the prefix is a folder (d).
- `max_work=100`: Python answers the typed limit; the prototype hardcodes 1,000,000. See
  the ceiling under Claim 2.

Two caveats the audit states only in “What Was Not Verified”:

- With ignored included, `gitignored_directories` needs a second read pinned to the
  first. Under real churn that read never succeeded (Claim 4).
- The probe fills `ext` with one pinned `Lookup` per row.
  Use `derive_ext` instead.

### `navigation`: confirmed for six fields, with one edge

`evidence/r03_navigation.txt`. `summary`, `type_families`, `type_presets`,
`oldest_mtime_ns`, `newest_mtime_ns` are identical.
`recency_tallies` is identical at a whole-microsecond instant and wrong at a nanosecond
one (`[1][1]: 5 != 9`): the `1h` window gains the four files within 789 ns of the edge,
because `fdu-py` takes `datetime`. The audit names this gap but its probes only use
whole-second instants.
It is avoidable on 0.6.0 if the host cuts `as_of_ns` to a microsecond.

“The two extension lists differ only in extension level” is accurate and understates the
size.
On a corpus with `.min.js`, `.d.ts`, `.test.ts` and `.runbook.md`, 14 of 46 logical
rows differ, covering 747 of 3,791 files, and 5 of 41 canonical rows.
`extensions` is the list the type filter and the index metadata key on
(`events_route._read_index_meta`), so navigation is not usable natively before U4.

### `filtered_tree`: confirmed for symlink-rejecting filters

`evidence/r01_filtered_tree_aligned.txt`: 24 of 34 identical on every `InventoryEntry`
field, after filling `ext`, aligning the instant, and setting aside the folder fields
the audit declares accidental.
Sort order, level order, folders named like a filter value, hard links, ignored subtrees
and a missing path all agree.
The rest:

| Difference | Cases | Audit’s position |
| --- | --- | --- |
| Symlink leaves and folders holding only links | `noign-only`, three age bands | Named (U3), but see below |
| Extensions the logical level rejects (`.c++`, a 20-character extension) or that are unregistered and compound (`.v3.qqq`) | 251 matches against 67 | Named as (d); U1 fixes it exactly |
| `type_group` | 2 | Named (U2) |
| Paging: no `next_page`, silent `rows[:max_rows]` | 1 | Named (D7) |
| `max_work` | 1 | Not named: see the ceiling |
| `path` naming a file answers `matching_files=1` | 1 | Not named. The route 404s first, so it is harmless |
| A folder row’s `mtime_ns`, `unignored_files`, `unignored_size` | every folder row | Named as (d). Confirmed unread by `tree.py` |

**The symlink gap is wider than “2 of 12 cases”.** `TreeFilter.active`
(`tree_filter.py:36`) is true for `include_ignored=0` alone, and that filter rejects no
symlink (`python_inventory.py:2771`). So the commonest filter, hiding ignored files,
differs on any tree that has a symlink.
Layer 4n is labelled “fdu 0.6.0”; it needs U3 for that filter.

With U1 the extension match can be exact without the (d) change the audit proposes:
`EntrySelection` already has `logical_extensions`, `exact_names` and
`terminal_extensions` (`query_selection.rs:415-443`). A registered single-component
extension maps to `terminal_extensions`, anything else to `logical_extensions`.

### `grouped_tree`: age groups confirmed without symlinks only

`evidence/r04_grouped_rollup.txt`, with the production group sets from `groups_for`.
Age: 12 of 12 identical when the shared filter rejects symlinks, 0 of 6 with no shared
filter, differing only by symlinks and link-only folders.
Type: 18 of 18 unmappable.
So both production groupings wait on upstream, as the audit says.

### `rollup`: node facts confirmed; the kind is not

Node facts are identical on 6 of 6 cases, including subfolders, an ignored root and
depth 6 (4,213 nodes).
The seventh case (`ignored=exclude`) differs only because my probe filtered in fdu where
the contract filters at emission; it is not a finding.

What “identical except extension level and `dominant_ext`” leaves out:

- **The node budget.** `RollupQuery.max_nodes` bounds a tree expanded heaviest first
  with per-level demands (`inventory_rollup.py:425-470`, `entries_by_level`). fdu’s tree
  view has `depth`, `breadth`, `limit` and `min_share`, and no budget.
  To rebuild the policy the host needs the whole tree to the depth: 51,097 rows at depth
  4 on the 51k corpus, and `breadth=40` still returns 39,564
  (`evidence/r09_rollup_cost_50k.txt`). D22’s own row says the rollup “has since
  outgrown ranked children: it is a node tree expanded heaviest first under one node
  budget” and that F12 “still asks for the earlier shape”.
  The audit decides D22 “as written” and lists no upstream item for it.
- **`dominant_ext` is consumed.** `treemap-layout.js:244,257,953` colours every folder
  by it. U10 is marked optional, and layer 4q says “optionally U10”.
- **`file_type_breakdown`.** The audit’s probe prints its keys and compares nothing.
  `no_extension.filenames` is a per-basename tally of every extensionless or
  logically-extensionless file (`f2.c++`, `README`, `notes`); fdu keeps exact-name
  tallies only for registry-declared names.
  The audit lists this as a (d) change with a visible effect.
  `remaining_types` is logical-level (U4).
- **Subtree scope.** For `deep/l0/l1` fdu returned 4,216 rows of the whole root to reach
  13 nodes. The audit names this (U6).

## Claim 2: “Nothing is (c)”

Three things the audit does not list, each needing fdu to change:

**1. A hard work ceiling that removes large roots.** A report is refused when its charge
exceeds `max_work` (`read.rs:298-299`), `max_work` cannot exceed
`MAX_PAGE_WORK = 1_000_000` (`engine_contract.rs:773`, enforced at `read.rs:339`), and
the charge is one pass per view plus one or two selection passes (`read.rs:376-401`).
Measured (`evidence/r06_limits.txt`):

| Mapping | Charge | Largest root answerable |
| --- | --- | --- |
| Filtered tree, recent, unfiltered navigation views | 2.00 × entries | 500,000 entries |
| Filtered tree with only `include_ignored=False`; `types ignored=exclude` | 3.00 × entries | 333,333 entries |
| The audit’s rollup shape (`tree+extensions`, `kinds=file,dir`) | above 3.3 × entries | Already `limit` at 301,105 |

The contract’s rule is `total_entries > query.max_work` (`python_inventory.py:1623`,
`2201`), so the Python provider answers up to 1,000,000 entries.
Metabrowser’s default budget is 500,000 files.
On a root stopped at that budget (500,521 entries) every native mapping answered
`limit`, and `max_work=1_000_001` raised `OpenedIndexLimitError`. The audit’s Bounds
note says a `LimitResult` “maps to `QueryLimitProjection`” and stops there.
This needs an upstream item: charge what is read, or lift the ceiling for reports.

**2. Reads that walk under the index lock.** The read runs inside one `RwLock` read
guard (`index.rs:1546-1549`). fdu’s own note on that lock assumes otherwise: “writes are
short (O(depth) applies) and reads are field lookups rather than queries that walk”
(`index.rs:29-30`). A selection report walks the index, so for its whole duration no
commit can land, and a waiting writer holds back every later reader.
Measured with one thread looping the audit’s navigation mapping
(`evidence/r07_blocking_*.txt`):

| Entries | Navigation read | One-file commit, median | `Lookup` from another thread, p95 |
| --- | --- | --- | --- |
| 51,105, no reader | n/a | 0.22 ms | 0.22 ms |
| 51,105 | 783 ms | 764 ms | 842 ms |
| 301,105, no reader | n/a | 0.36 ms | 0.27 ms |
| 301,105 | 6.8 s | 6.8 s | 6.8 s |

Under the composing adapter the same lock is held per 4,096-row page.
Going native on 0.6.0 trades churn refusals for stalls of the watcher, of discovery, and
of every other read.
U5 and U7 shrink the walk; they are therefore correctness-of-service items for the
interactive path, not only default-flip tuning.

**3. The rollup’s budgeted tree** (above).
Either fdu grows a budgeted ranked-children tree (the research document’s F12, amended),
or the treemap’s expansion policy changes, or the whole tree crosses the boundary on
every rollup.

U4 is the fourth candidate.
See Claim 5.

## Claim 3: Cost

**Per-entry cost: confirmed.** Native filtered trees took 49 to 118 ms at 51k and 340 to
700 ms at 301k, which is 1.0 to 2.3 µs per entry.

**“Navigation 455 ms against Python’s warm 0.8 ms” compares a recompute with a memo
hit.** The Python figure holds only while the index is unchanged.
After one file changes the Python provider recomputes (`evidence/r05b_nav_fresh.txt`,
with the fresh `newest_mtime_ns` proving the answer is new).
The fair table (`evidence/r05_cost_c50000.txt`, `r05_cost_c300000.txt`; medians, ms):

| Query | 51k Python warm | 51k Python after a change | 51k native | 301k Python after a change | 301k native |
| --- | --- | --- | --- | --- | --- |
| Navigation, root tree shape, 5 windows | 0.2 | 193 to 261 | 467 to 598 | 929 | 3,551 |
| Navigation, index metadata shape | 0.9 | 175 to 220 | 233 to 268 | 1,041 | 1,771 |
| Filtered tree, extensions, depth 2 | 102 to 112 | 96 to 122 | 103 to 118 | 607 | 699 |
| Filtered tree, 7 days, depth 2 | 40 to 52 | 53 to 64 | 61 to 76 | 281 | 432 |
| Grouped tree, 5 age groups | 48 to 103 | 50 to 104 | 190 to 271 | 296 | 1,460 |
| Recent 50 | 28 to 71 | 30 to 63 | 66 to 119 | 388 | 692 |
| Recent 50 with ignored | 25 to 63 | 28 to 77 | 97 to 131 | 325 | 1,227 |
| Rollup depth 4, native full tree | 53 to 73 | 55 to 134 | 1,002 to 1,432 | 408 | 13,226 |

So “Python-provider parity per read” holds for a single filtered tree and nowhere else:
recent is about 2 times Python, a grouped tree 2.5 to 5 times, navigation after a change
about 2.5 to 4 times, and a rollup 10 to 30 times.
The audit measured no grouped tree and no rollup.
Navigation has no warm path natively; the audit’s version-keyed memo (4p) restores it
only while the index is still, which is not the live-update case.

**Is native per-read cost acceptable for interactive use?** At about 50k entries, yes
for filtered trees and recent, and marginal for navigation (half a second per live
update, with the index locked for that long).
At 300k, no: 3.5 s for navigation, 1.5 s for a grouped tree, 0.7 to 1.2 s for recent,
each blocking commits and other reads throughout.
The audit’s caveat ("correct but not yet fast") is right in kind and too mild in degree,
and it omits the lock.

In native’s favour, and correctly stated by the audit: no image build, no mirror memory,
and open plus settle took 0.4 to 0.5 s against 1.9 to 3.3 s at 51k and 2.1 s against
13.2 s at 301k.

## Claim 4: Churn

**The structural claim is confirmed.** `opened::read::read` validates, then answers
every projection inside one `read_with` closure (`read.rs:33`), under one `RwLock` read
guard, at one `index.clock()`. `VersionUnavailable` arises only from `expected`
(`read.rs:41-48`). A read without `expected` cannot raise it.

**The experiment did not test it.** `p11_churn.py:40` drives the native writer with
`index.refresh([p])` where `p` is an absolute path.
fdu rejects it and commits nothing (`evidence/r08a_refresh_check.txt`: sequence 404 to
404; a root-relative path moves it 404 to 407). The “139,906 commits (23,318/s)” are
rejected calls. The composing-adapter side used the contract’s relative path and did
churn, so the two lines of `p11_churn.txt` compare no churn with real churn.

With a writer that commits (`evidence/r08_churn.txt`, 6 s, 20k entries):

| Reader | Answered | Refused | Writer calls per second |
| --- | --- | --- | --- |
| None | n/a | n/a | 3,292 |
| The audit’s single-report shapes | 15 | 0 | 329 |
| Recent with ignored, as `native.recent` answers it | 0 | 54 | 636 |
| Entry of a file-less folder: `Lookup`, then the pinned `Tree` probe | 19,174 | 230 | 2,644 |

So: zero refusals for true single reads, as claimed, but 15 answers rather than 111, and
the writer slowed tenfold by the lock.

**Two kinds in the “single-read” list are not, on 0.6.0:**

- `recent` with ignored included (the second pinned read).
  The audit says so itself under “What Was Not Verified”, which contradicts its churn
  section.
- `entry` for a file-less folder: the adapter probes `empty` in a second read with
  `expected=version` (`fdu_inventory.py:1443`). It stays that way until U8.

A bundle is one read only up to `MAX_READ_PROJECTIONS = 16`. The root tree request needs
10 (filtered tree, entry, 8 for navigation with 5 windows); a larger bundle splits.

## Claim 5: The Upstream List

Every item is real and absent from 0.6.0. I checked: `ReportRequest` holds a `Query`
with `Selection` while `Flat` and `Aggregate` take `EntrySelection`
(`engine_contract.rs:1065`, `query_selection.rs:415`); `Selection` has no classification
predicate; `recent_files` and `semantic_by_directory` are written at
`index.rs:4412-4578` and read only by tests; `RollUpSummary` counts `files` and `dirs`
only (`index.rs:210-224`); `kinds=(symlink,)` returns no tree child and zero files.

| Item | Finding |
| --- | --- |
| U1 | Sound and general. It also removes the need for the audit’s (d) change to extension matching |
| U2 | Sound and general. The “`other` takes every symlink” rule stays in the adapter |
| U3 | Undersized, and its golden claim is inconsistent. With default `kinds` (all), “lists symlink leaves when `kinds` admits them” changes every default tree that has a symlink, not “only where a symlink is selected”. It changes fdu’s main view and needs the owner’s agreement |
| U4 | Undersized. fdu’s architecture says the per-directory tallies are raw “so detached and command-line answers stay the ones fdu gave before registries existed”, and the research document records that a logical-extension key “is a new maintained structure, which fdu’s plan admits only with new measurement and a plan amendment”. A logical extension is two free components (`frame.0001.png` is `.0001.png`), so the key is unbounded per directory and per ancestor. Navigation, rollup tallies, the breakdown and `dominant_ext` all wait on it. This is the nearest thing to a (c) |
| U5 | Sound; it is `fdu-a0cf`’s remainder, and the research document’s F9 to F11 |
| U6 | Sound and general |
| U7 | Sound in aim. The cause is unprofiled by the audit’s own statement, so the size is a guess; fdu’s principle is “Claim Only What the Benchmarks Have Shown” |
| U8 | Sound and general |
| U9 | Contradicts a stated rule of fdu’s plan ("a later page fails with a typed stale-version result if the index has changed"). Opt-in keeps the default, but it is a design change, not a size-M addition |
| U10 | Application-specific (one row’s top key for a treemap colour), and required, not optional |
| U11 | Application-shaped: eight is `MAX_TREE_GROUPS`. The general form needs no API: share one selection walk among the report projections of one read |
| Missing | The work ceiling and charging; the walk under the lock; the rollup’s budgeted tree |

U1 and U6 give `EntrySelection` fields no command-line spelling.
That matches today’s opened-only projections, but fdu’s rule is “a capability that
exists in one surface and not the others is unfinished”, so expect the question.

## Claim 6: “Where Earlier Work Went Wrong”

The quotations are accurate:

- fdu surface architecture, “Interactive Client Boundary”: the adapter “may not become
  another inventory engine: it does not walk the filesystem, retain an entry replica,
  rebuild roll-ups, or invent fingerprint and paging semantics.”
- Metabrowser plan, line 609: “**Phase 2 exit:** both providers pass the same contract
  and product suites; the fdu adapter retains no mirror state”.
- Research document, line 955: “Eliminated: Ship the Fallback Adapter as the Backend”.
- fdu plan: “Settle the engine’s contract before aligning the other side against it”,
  and the filtered-tree paging field “must be removed before the native provider lands”.
- fdu plan, “Coherent reads”, maps filtered tree, roll-up, navigation and recent to the
  report.

Where the section is unfair or overstated:

- **Item 1, “It omitted `ReportProjection`”.** The table’s recent row reads “none
  (`Report` sorts everything and returns native paths)”, and the next paragraph says
  “fdu’s plan routes those views through its existing report and selected-tree machinery
  rather than new projection variants (`fdu-a0cf`), and the proposal below follows it.”
  F9 to F13 are worded as properties of the report views “once [they read] the
  maintained recency order”.
  The research document judged by output-bounded cost and called a walking answer
  “Missing”; the audit judges by correctness and calls it “(a)”. The audit’s U4, U5, U7
  and U11 are F10, F9, F11 and F13 again, at the same sizes.
  What the research document did get wrong: “none” for filtered and grouped trees, and
  never testing the report for correctness.
- **Item 2, “it breaks the plan’s Phase 2 exit”.** D12 as amended keeps the exit: “the
  list of composed kinds may only shrink, and the provider stays experimental … until
  every kind is native”.
  It defers the exit; it does not break it.
  That D12 ships, as a scaffold, the design the research document eliminated and the
  surface rule forbids, is accurate.
- **Item 3** (the fdu lane compares Python with Python for composed kinds) is correct
  and is the strongest point in the section.
- **Item 6**: “`types` and `recent` walk even unfiltered” is confirmed.
  “50 to 100 times slower than an unfiltered view” holds against `tree depth=2` and not
  against `types`.

## Claim 7: Interim Decisions and the Sequence

- **4g ship as is: follows.** It is the oracle and the selection machinery.
- **4h ship as is: follows.** Its two commits (`a233f1aa7`, `7d8c0b3a8`) do not touch
  `providers/fdu_inventory.py`.
- **4i drop: follows**, on the audit’s verified facts: recent and filtered trees are
  answerable without the image, so an incremental image has a shrinking client.
- **4j first: follows.**
- **4k “decide D7 and D22 as written”:** both are recorded “Open, pending fdu
  (jlevy/fdu#215)”. D7 can be decided alone.
  D22 as written does not cover the node budget, so deciding it “as written” leaves 4q
  undefined.

What each layer really needs:

| Layer | Audit says | Verified |
| --- | --- | --- |
| 4l `recent` | 0.6.0 | 0.6.0, with `derive_ext`, a whole-microsecond instant, the prefix rule decided, and the second pinned read for ignored rows accepted or avoided |
| 4m D7 | none | None |
| 4n `filtered_tree` without a group | 0.6.0 | 0.6.0 for filters with types, recency or size. `include_ignored=0` alone needs U3 |
| 4o grouped | U1, U2, U3 | Agreed |
| 4p `navigation` | U4 | U4; and before U5 it is 2.5 to 4 times Python per live update with the index locked |
| 4q `rollup` | U4, U6, optionally U10 | U4, U6, U10, the budgeted tree or a policy decision, and the filename-tally decision |
| 4r delete the image | 4l to 4q | So it waits on every correctness item upstream, U4 included |
| Any native kind as default | U5, U7 | Also the work ceiling: past 333k to 500k entries native answers `limit` |

The sequence front-loads the right two kinds (recent, filtered tree) but not the right
upstream work. U4 gates three layers and the image’s deletion and is the item fdu’s plan
makes conditional; it should be opened with fdu first, with the ceiling and the rollup
tree, before 4n to 4q are scheduled around it.
U5 and U7 should not sit last: without them each native kind that lands makes live
updates stall behind reads.

## New Problems the Audit Missed

1. The churn probe’s native writer commits nothing (`p11_churn.py:40`).
2. Report reads hold the index read lock for the whole walk: commits and other reads
   stall for 0.8 s at 51k and 6.8 s at 301k.
3. `MAX_PAGE_WORK` and the 2 to 3 times charging: native answers `limit` on roots the
   Python provider answers, starting at 333k entries and at 301k for the rollup shape.
4. The rollup’s node budget has no native source short of the whole tree: 1.0 to 1.4 s
   at 51k and 13 s at 301k, against 55 to 134 ms and 0.4 s.
5. `ext` on tree file rows and `matching_leaves` are consumed and were not compared.
6. `include_ignored=0` alone keeps symlinks, so 4n is not complete on 0.6.0.
7. `dominant_ext` is consumed by the treemap; U10 is required.
8. `RecentQuery.prefix` is a string prefix, not a folder.
9. `entry` (file-less folders) and `recent` (with ignored) are two reads on 0.6.0.
10. Nanosecond instants shift window edges by up to 999 ns through `datetime`; the host
    must cut `as_of_ns` to a microsecond until U1.
11. The Python navigation figure used for comparison is a memo hit; after a change it is
    175 to 260 ms at 51k and about 1 s at 301k.

## Bottom Line

The central finding is sound: the “no fdu projection” premise is false.
On corpora 100 times larger and far more varied than the audit’s, fdu 0.6.0’s report
answers `recent`, symlink-rejecting filtered trees, age-grouped trees without symlinks,
six of eight navigation fields and every rollup node fact identically to the Python
provider, from one read at one version.
That is enough to stop investing in the image (drop 4i) and to restructure toward native
answers.

It is not sound as scheduled.
“Plus small general fdu additions” understates what stands between 0.6.0 and deleting
the image:

- U4 is a new maintained structure with unbounded keys that fdu’s plan gates on
  measurement, and three of the five kinds wait on it.
- The rollup needs a budgeted tree that no listed item provides.
- The work ceiling makes native answers unavailable on large roots.
- Until U5 and U7, each native kind walks the index under the lock that every commit and
  every other read needs.

Restructure around it with these corrections: land 4l and the symlink-rejecting part of
4n on 0.6.0 as planned; before scheduling 4n’s remainder and 4o to 4r, take U4, the
ceiling, the lock-held walk and the rollup tree to fdu as the four open design questions
and size them there; treat U5 and U7 as prerequisites for running native kinds outside
the experimental lane, not as the last layer; and rerun the churn comparison with a
writer that commits.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
