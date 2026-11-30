# Native fdu Layers 4k, 4l, 4n: Status at Stop

Date: 2026-11-30. Stopped on the orchestrator’s instruction (the stack is being rebuilt
from `main`). All work is committed and pushed; nothing is uncommitted.

## Branches

All three sit on 4h (`7d8c0b3a8`) and were never rebased onto 4j.

| Layer | Branch | Head | Bead |
| --- | --- | --- | --- |
| 4k | `claude/cool-edison-avg57h-4k-native-premise` | `bb09804fc` | mb-qcnk |
| 4l | `claude/cool-edison-avg57h-4l-native-recent` | `13d12fbdf` | mb-y9z6 |
| 4n | `claude/cool-edison-avg57h-4n-native-filtered-tree` | `28b3b7a44` | mb-tyss |

Probe scripts and raw measurement output are in `~/native-layers-probes/` (`m_cost.py`,
`m_churn.py`, `m_lock.py`, and `results/`). The corpora they ran on were hardlinked
copies of `~/fdu-perf/corpora/c50000` and `c300000`, with `.gitignore: top11/` added, in
a session scratchpad, which may already be gone.
Recreate them with `cp -al` plus that one-line `.gitignore`. The scripts append only to
files they create, so they never change the shared originals.

## What Works

### 4k: docs and decisions (no behavior change)

- The audit and the review are recorded as
  `docs/project/reviews/review-2026-11-30-fdu-report-projection-{audit,review}.md` and
  indexed in `docs/project/README.md`.
- D12 now says composition is a temporary bridge, the list of composed kinds only
  shrinks, and the target is the Phase 2 exit (no mirror).
  D7 is **Decided**: trees are complete-or-limit and do not page; the contract change is
  a layer of its own. D22 stays **Open**, with what is open spelled out: the rollup’s
  node budget (no fdu source short of the whole tree), the U4 tally level,
  `dominant_ext` (U10), and extensionless-name tallies.
- The research doc gains a dated correction under its per-kind table.
  It keeps what the research got right: it named `Report` for Recent and judged by cost,
  and F9 to F13 are report-view properties.
- The fdu engine doc gains Target Architecture, an ordered Upstream Dependencies table
  (U1 to U11 plus the review’s G1 work ceiling, G2 lock-held walk, and G3 budgeted
  rollup tree), and The Lock Hold.
- The default-flip gates now require U5 and U7 before a native kind serves outside the
  experimental lane, and add a Work ceiling gate.

### 4l: Recent native on fdu 0.6.0

The code is in `providers/fdu_inventory.py`:

- **Selection translation:** `_report_selection`, `_name_matches`, `_NameMatch`,
  `_prefix_patterns`, `_instant`.
- **Recent itself:** `_recent_reports`, `_native_recent`, `_ignored_ancestors`,
  `_ancestors_unchanged`.

How it answers:

- **One read.** Recent rides in the read’s first native call: one `recent` report with
  `ignored=exclude`, plus a second with `ignored=only` when ignored files are shown.
  There is no image.

- **`prefix`:** treated as a raw string prefix of the canonical path.
  It becomes anchored globs over fdu’s portable spelling:
  - A prefix ending inside an escape is spelled every way it can continue (`%` becomes
    `%` or `\`, and `%5`becomes`\`).
  - A name rule is intersected with the last component, including overlaps such as `a.p`
    with `.py`.

- **`max_work`:** the limit falls where the Python provider’s does (entries >
  `max_work`). When fdu’s own report ceiling refuses but the contract would answer, the
  read is composed at the same version and counted (`recent_ceiling_fallbacks`).

- **Window edges are nanosecond-exact,** through fdu’s `@seconds.nanoseconds` string
  grammar.

- **Extensions and filenames** become name globs only where a glob is provably exact:
  - suffix-matched extensions (`?*.ext`, case-folded);
  - any two-component extension;
  - filenames without `%` or `\`.

  These are composed instead: one-component extensions the registry matches only whole
  (such as `.qqq` and `.o`), malformed tokens, type groups, and time edges outside
  64-bit range.

- **`gitignored_directories`:** the ignored rows’ ancestors are fetched with unpinned
  follow-up `Lookup`s. If the version moved, fdu’s journal (`changes(v1, timeout=0)`)
  must show no insert or remove of those folders and no reclassify, invalidate, or
  control change. Otherwise the read starts over.

- **Shared helpers both providers now read:** `InventoryFilter.recency_cutoff_ns`,
  `band_cutoff_ns`, `floor_ns`, `extension_matches_by_suffix`, `bounded_count`, and
  `fs_paths.is_logical_extension_component`.

- **Proofs** in `tests/test_fdu_native.py`:
  - Recent is compared with the Python provider while the image projector raises.
  - A prefix-space test runs every prefix of every path; it found and fixed a real bug,
    where a prefix starting with `/` matched everything.
  - The commit-between-reads and rule-change-between-reads cases are deterministic.
  - The ceiling-fallback case is covered.
  - Every conformance case that reads Recent is re-run with composing a Recent
    forbidden.
  - The digest records each route’s composition-counter delta, and `test_fdu_digest`
    fails if a route fdu answers itself composes anything.

### 4n: filtered tree native where the filter drops every symlink

The code is `_filtered_reports`, `_native_filtered`, `_filtered_folder`, and
`_filtered_file`, plus the `under=` and `tree=` arguments to `_report_selection`.

- **Dispatch, correct by construction:** it reads `InventoryFilter.rejects_symlinks`,
  now the single rule the Python provider’s filter also reads.
  A filter that keeps links, `include_ignored=0` alone included, can never reach fdu’s
  tree view. A test over all 128 combinations of filter fields shows the answer equals
  Python’s, is native exactly where the rule holds with no type group, and is composed
  wherever Python kept a link.
- **Contract change (d), in both providers:** a kept folder row describes the selection
  only. Its `mtime_ns` is the newest kept file’s and `unignored_*` is `None`; consumers
  read neither.
- **Paging:** the native answer pages through the Python provider’s own helper
  (`first_filtered_page`, shared with its `_first_tree_page`) until D7.
- **Digest:** gains `/api/tree?depth=3&types=.md,.c,.log,makefile` (native) and
  `&include_ignored=0` (composed).
  The type-filter route differs from Python on the directory-glob corpus, the known
  `**/gen/**` D2 difference; native equals composed there, which I checked.
- **Counter rename:** `composed_continuations` is now `retained_pages`, since a retained
  page reads nothing.

## Verification at Stop

Known container baselines, as given in the brief:

- `test_checkout_store` (37 failures; the cause is the Git 2.43.0 version gate).
- A `test_check_parity` worker crash.
- Goldens: counterpart, events-watch, pin-frontmatter, and cli-doctor.

| Layer | format | lint-check | test-neutral | test-fdu |
| --- | --- | --- | --- | --- |
| 4k | clean | pass | pass (941) | not run |
| 4l | clean | pass | pass (941) | conformance stage passed (221). Product suites: 38 failures, all baseline. Goldens run separately: baseline 4 plus 2 load flakes (`cli-api-diff-view-file` and `cli-api-source` both passed on rerun, on 4k and 4l). Digest: pass |
| 4n | clean | pass | 1 failure, `test_catalog_live_add_ignore_and_remove_deltas`; it passed 3 of 3 alone, so a load flake | product suites: 39 failures, 38 baseline and **1 real** (below). Goldens and digest were stopped mid-run. The digest passed earlier, alone, on the final 4n code |

`make -k verify` was not run on any layer.

**Open item on 4n:**
`tests/test_browser_inventory_api.py::test_api_tree_group_by_reads_every_group_in_one_pass`
fails under fdu with `(2, 14) != (2, 23)`.

- The test asserts that a grouped tree and a `types=.md` filtered tree cost the same
  work. Under fdu the filtered tree is now native and charged fdu’s report work (about
  twice the entries), while the grouped tree is still composed (one pass).
- Proposed fix: an fdu expected difference in `tests/provider_differences.py` under
  mb-tyss, until grouped trees are native too (U1 to U3, or the review’s
  one-selection-walk form of U11). The alternative is to compare read counts only under
  fdu.

## Measured Costs

Per read, medians in ms, on a shared 4-CPU machine at load 8 to 16. Read the ratios, not
the times. Every native answer equalled the Python provider’s.

Columns:

- Py: the Python provider, warm.
- Py chg: the Python provider after one file changed.
- Nat and Nat chg: native, warm and after a change.
- Comp 1st: the composed path forced, first read after a change, which includes building
  the image.
- Comp rpt: the composed path repeated at that version.

**Recent at 50k:**

| Query | Py | Py chg | Nat | Nat chg | Comp 1st | Comp rpt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent 50, ignored hidden | 34 | 26 | 139 | 233 | 2,177 | 49 |
| Recent 50, ignored shown | 31 | 35 | 147 | 220 | 2,065 | 49 |
| Recent 50, 24 h, shown | 48 | 28 | 203 | 134 | 1,831 | 33 |
| Recent 500 under the ignored folder | 11 | 14 | 106 | 131 | 1,533 | 16 |

**Recent at 300k:**

| Query | Py | Py chg | Nat | Nat chg | Comp 1st | Comp rpt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Recent 50, ignored hidden | 262 | 245 | 706 | 674 | 12,986 | 329 |
| Recent 50, ignored shown | 558 | 371 | 1,246 | 1,100 | 14,822 | 300 |
| Recent 50, 24 h, shown | 281 | 283 | 965 | 845 | 13,014 | 313 |
| Recent 500 under the ignored folder | 106 | 125 | 535 | 493 | 11,390 | 177 |

**Filtered tree at 50k:**

| Query | Py | Py chg | Nat | Nat chg | Comp 1st | Comp rpt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `.py,.md` depth 2 | 222 | 139 | 162 | 141 | 2,502 | 305 |
| 7 days depth 2 | 72 | 103 | 136 | 135 | 2,124 | 94 |
| min_size depth 1 | 52 | 63 | 76 | 92 | 1,902 | 48 |
| `.py` ignored hidden depth 3 | 188 | 156 | 167 | 129 | 2,005 | 160 |

**Filtered tree at 300k:**

| Query | Py | Py chg | Nat | Nat chg | Comp 1st | Comp rpt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `.py,.md` depth 2 | 927 | 677 | 449 | 465 | 10,202 | 573 |
| 7 days depth 2 | 259 | 238 | 395 | 385 | 13,477 | 317 |
| min_size depth 1 | 205 | 204 | 339 | 364 | 10,167 | 210 |
| `.py` ignored hidden depth 3 | 661 | 584 | 343 | 366 | 10,058 | 527 |

What these show:

- Native Recent costs 2 to 5 times Python per read, and 10 to 20 times less than a
  composed read after any change.
- A native filtered tree costs about the same as Python: faster under extension filters,
  up to 1.5 times slower under recency or size filters.
- fdu charges about twice the root’s entries per report: 102,211 rows at 50,001 entries
  for one report, and 204,421 for Recent’s two.

## Lock Hold

One thread loops the native read; another times a one-file commit every 20 ms; a third
times a `Lookup` every 5 ms.
With no reader, a commit takes about 0.15 ms and a `Lookup` about 0.11 ms at both sizes.

| Read looping | Entries | Read | Commit, median and p95 | `Lookup`, p95 |
| --- | ---: | ---: | ---: | ---: |
| Recent 50, ignored shown | 50k | 141 | 121 and 199 | 148 |
| Recent 50, ignored shown | 300k | 1,130 | 1,095 and 1,427 | 1,195 |
| Filtered `.py` depth 2 | 50k | 46 | 25 and 51 | 30 |
| Filtered `.py` depth 2 | 300k | 257 | 236 and 313 | 256 |

A commit waits out the walk in progress.
A `Lookup` stalls only when it queues behind a waiting commit, as a writer-preferring
lock does.

## Churn

The writer really commits: it appends to its own file and calls `refresh` with the
root-relative path, and the sequence was checked to move.
Each reader ran for 8 s on the 50k corpus, every read through the adapter.
“Refused” means `VersionUnavailableError` after `RETRY_BUDGET_S`.

| Reader | Answered | Refused | Writer calls/s |
| --- | ---: | ---: | ---: |
| None, Recent run | n/a | n/a | 8,939 |
| Native Recent 50, ignored hidden | 64 | 0 | 387 |
| Native Recent 50, ignored shown | 40 | 0 | 386 |
| Native Recent of ignored rows (folder reads plus journal check) | 45 | 0, and all 44 journal checks passed | 709 |
| Composed Recent (4g path) | 0 | 2, after 33 retries | 6,468 |
| None, filtered run | n/a | n/a | 14,631 |
| Native filtered `.py` depth 2 | 126 | 0 | 1,471 |
| Native filtered 7 days depth 2 | 111 | 0 | 961 |
| Composed filtered `.py` (4g path) | 0 | 2, after 40 retries | 10,316 |
| Composed filtered, ignored hidden alone (keeps symlinks) | 0 | 2, after 38 retries | 10,641 |

Native reads never refuse.
The cost is the lock: the writer slows 10 to 23 times while reads loop.

## Where AUDIT.md or REVIEW.md Was Wrong or Incomplete

1. **Nanosecond instants (both documents).** fdu-py’s `Selection.since` and `before`
   accept `datetime | str`. The string goes to the core’s `parse_when`, which takes
   `@seconds.nanoseconds` exactly, negative values included, so 0.6.0 is
   nanosecond-exact today.
   The audit’s U1 item “accept integer nanoseconds” asks for nothing new.
   The review’s advice that the host must cut `as_of_ns` to a microsecond until U1 is
   not needed.
2. **“U1’s row shape removes [Recent’s second read]” (audit).** This is false.
   U1 adds `portable_path` and `NameClassification` to report rows, not the ancestors’
   ignored flags, so the ancestor read survives U1. What would remove it is a report row
   naming its ignored ancestors, which I added beside U1 in the upstream list.
3. **“Recent with ignored included needs a second read pinned to the first, which never
   succeeded under churn” (review).** This holds only for a pinned follow-up.
   Unpinned follow-ups, validated against fdu’s journal, answered 45 of 45 with 0
   refusals under a committing writer.
   The journal reports `reclassified` (with previous and current ignored flags),
   `control_updated`, and every removed entry, so the check is sound.
4. **“With U1 the extension match can be exact” (review), and the audit’s (d) change to
   terminal-suffix matching.** On 0.6.0, globs are already exact for every extension the
   registry matches by suffix, and for any two-component extension.
   The reason is that `?*.ext` matches exactly the names whose `derive_ext` ends with
   `.ext`, and this holds across canonical and portable spellings.
   Only one-component extensions matched whole (`.qqq`, `.o`) need U1’s
   `logical_extensions`. No Metabrowser semantic change is needed.
5. **Prefix (audit wrong, review right).** The review was right that the prefix is a raw
   string prefix. It is fully expressible on 0.6.0 with anchored globs, including escapes
   and partial escapes; a leading `/` anchors a single component (verified).
6. **The work ceiling (review).** It is real, but each report has its own ceiling:
   Recent with ignored shown is two reports at about 2× each, not one at 4×. I measured
   2.04× per report for Recent and filtered trees.
   A refused report can be composed at the same version rather than answering a wrong
   limit; that is what 4l and 4n do, counted.
7. **Filtered-tree parity (review).** Confirmed, and better at 300k under extension
   filters: native took 449 ms where Python took 927 ms warm and 677 ms after a change.
8. **The filtered folder fields.** The audit’s (d) claim held up: the fields are unread
   by `tree.py`, `walk.py`, and the grouped payload, so 4n made the change in both
   providers.
9. **The audit’s churn premise.** The review correctly found the audit’s experiment
   void. My rerun matches the review’s direction, and shows it now holds for the native
   follow-up read as well.

## Reuse Notes for the Rebuilt Layer

- Everything above lives in `fdu_inventory.py` on 4n (`28b3b7a44`), along with
  `tests/test_fdu_native.py`, the digest changes, and the contract helpers.
  The selection translation functions are pure and independent of the composition
  machinery.
- **Paging dependency:** 4n’s paging depends on `ImageProjector.first_filtered_page`, a
  Python-provider helper.
  Once D7 lands, paging goes and so does that dependency.
- **Executor:** native walks use the compose pool; `_WHOLE_INDEX_KINDS` routes them
  there.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
