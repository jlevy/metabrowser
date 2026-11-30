# Review: Adversarial Review of the fdu Report Projection Audit, 2026-11-30

**Date:** 2026-11-30

**Status:** A dated record of an independent adversarial review of
[the fdu report projection audit](review-2026-11-30-fdu-report-projection-audit.md), run
the same day. Where the two disagree, this review holds.
Its corrections were applied in layers 4k to 4n of the earlier stack, which did not
merge. Its decisions are in
[the inventory provider contract](../architecture/arch-inventory-provider.md#decisions-for-a-second-provider),
the target architecture and the lock hold are in the
[fdu integration retrospective](review-2026-11-30-fdu-integration-retrospective.md#target-architecture),
and
[fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md)
orders the upstream list and plans the native Recent and filtered tree.
Line references describe fdu `v0.6.0` (`4450be7`) and Metabrowser layer 4h
(`7d8c0b3a8`).

## Scope and Method

The reviewer reused the audit’s own candidate mapping as the thing under test, on
corpora the audit did not use:

- A 4,289-entry corpus nesting to 15 levels, with 50 extensions, two `.gitignore` files
  with negations, hidden files, nine symlinks (to files, to folders, dangling, in an
  ignored folder), empty folders, hard links, a FIFO, a sparse 64 MB file, Unicode and
  glob-metacharacter names, folders named like filter targets, 340 files sharing one
  mtime, and files at 0, ±1, ±123 to 789, and ±1,000 ns around each window edge, at an
  instant that is not a whole microsecond.
- The 51,105- and 301,105-entry synthetic corpora, and a 500,521-entry root stopped at
  the default discovery budget.

Timings were taken on a shared four-processor machine at load 5 to 7, so they are
ratios, not absolutes.
Not tested: unreadable directories (the session ran as root), macOS, Windows, and names
that are not valid UTF-8.

## Verdicts

| # | Audit claim | Verdict |
| --- | --- | --- |
| 1 | `ReportProjection` answers the five kinds identically on consumed fields | Partly: holds for `recent`, for `filtered_tree` under filters that reject symlinks, and for six navigation fields; the audit missed two consumed fields, and its rollup verdict covers node facts only |
| 2 | Nothing is (c) | Partly: a hard work ceiling, reads that walk under the index lock, and the rollup’s budgeted node tree are not small |
| 3 | Cost | Per-entry figure confirmed; the Python comparison was unfair both ways, and the lock cost was missing |
| 4 | Churn | The structural argument holds; the experiment was void, and two listed kinds are not single reads on 0.6.0 |
| 5 | U1 to U11 | All real and absent from 0.6.0; U3, U4, and U9 undersized, U10 required, U10 and U11 application-shaped, three items missing |
| 6 | Errors in earlier work | Quotations accurate; item 1 overstates what the research omitted, and “breaks the Phase 2 exit” overstates D12 |
| 7 | Interim decisions | 4g, 4h, 4j, and dropping 4i follow; the layer labels are optimistic for 4n, 4q, and 4r |

## Per-Kind Results

**Consumed fields the audit did not compare.** A filtered tree’s file row carries `ext`
to the browser (`tree.py`), and the audit’s mapping returned it empty; `derive_ext` on
the name reproduces it exactly.
`matching_leaves` is sent as `filtered.entries` (`server.py`), and the audit excluded it
from its comparison; it differs wherever a symlink is kept.

**Recent: confirmed**, 24 of 27 cases identical on every field, including page-boundary
ties among 340 equal mtimes, ignored files ranked last, nested negations, and the count
cap. Two differences are the mapping’s: `RecentQuery.prefix` is a raw string prefix in
the contract (`entry.path.startswith(query.prefix)` in the Python provider), not a
folder, and the mapping did not escape glob characters in it; and `max_work` was
hardcoded rather than honoured.
With ignored files included, the ancestor flags behind `gitignored_directories` need a
second read pinned to the first, which never succeeded under real churn.

**Navigation: six fields confirmed.** `recency_tallies` is wrong at a nanosecond
instant, since the mapping passed fdu a `datetime`: the one-hour window gained the four
files within 789 ns of its edge.
The extension lists differ by level on 14 of 46 logical rows covering 747 of 3,791
files, so navigation is not usable natively before U4.

**Filtered tree: confirmed for filters that reject symlinks**, 24 of 34 cases identical
after filling `ext` and aligning the instant.
The symlink gap is wider than the audit’s two cases: `TreeFilter.active` is true for
`include_ignored=0` alone (`tree_filter.py`), the commonest filter, and that filter
keeps symlinks, so it differs on any tree holding one until U3. Extension filters that
the logical level rejects (`.c++`, a 20-character extension) or that are unregistered
and compound differ, 251 matches against 67.

**Grouped tree:** age groups 12 of 12 identical when the shared filter rejects symlinks,
none of 6 without one; type groups unmappable.

**Rollup:** node facts identical in 6 of 6 cases, but the kind is not: the node budget
(`RollupQuery.max_nodes`, expanded heaviest first with per-level demands) has no native
source short of the whole tree to the depth, 51,097 rows at depth 4 on the 51,105-entry
corpus; `dominant_ext` colours every folder in the treemap, so U10 is required; and
`file_type_breakdown` lists every extensionless basename, which fdu tallies only for
registry-declared names.

## Three Upstream Gaps the Audit Missed

**A hard work ceiling.** A report is refused when its charge exceeds its `max_work`,
which cannot exceed `MAX_PAGE_WORK` (1,000,000), and a report is charged one pass per
view plus one or two selection passes: 2.0 times its entries for a filtered tree,
Recent, or an unfiltered navigation view, 3.0 for `include_ignored=False` alone or
`types` with `ignored=exclude`, and above 3.3 for the rollup shape.
Native answers therefore end near 500,000 entries, 333,333, and before 301,105
respectively, where the Python provider answers up to the query’s own `max_work`; on the
500,521-entry root every native mapping answered `limit`.

**Reads that walk under the index lock.** A read runs inside one `RwLock` read guard,
and fdu’s note on that lock assumes reads are field lookups, not walks.
With one thread looping the navigation mapping, a one-file commit and a `Lookup` from
another thread each waited for the walk:

| Entries | Navigation read | Commit, median | `Lookup` from another thread, p95 |
| ---: | ---: | ---: | ---: |
| 51,105, no reader | n/a | 0.22 ms | 0.22 ms |
| 51,105 | 783 ms | 764 ms | 842 ms |
| 301,105, no reader | n/a | 0.36 ms | 0.27 ms |
| 301,105 | 6.8 s | 6.8 s | 6.8 s |

Going native on 0.6.0 trades churn refusals for stalls of the watcher, of discovery, and
of every other read, so U5 and U7 are correctness of service for the interactive path,
not only default-flip tuning.

**The rollup’s budgeted tree.** Either fdu grows a budgeted ranked-children tree (the
research’s F12, amended), or the treemap’s expansion policy changes, or the whole tree
crosses the boundary on every rollup.

## Cost

Per-entry cost confirmed: 1.0 to 2.3 µs per entry.
The audit compared native navigation with a Python memo hit; after one file changes the
Python provider recomputes.
Medians in ms:

| Query | 51k Python, after a change | 51k native | 301k Python, after a change | 301k native |
| --- | ---: | ---: | ---: | ---: |
| Navigation, root tree shape, 5 windows | 193 to 261 | 467 to 598 | 929 | 3,551 |
| Filtered tree, extensions, depth 2 | 96 to 122 | 103 to 118 | 607 | 699 |
| Filtered tree, 7 days, depth 2 | 53 to 64 | 61 to 76 | 281 | 432 |
| Grouped tree, 5 age groups | 50 to 104 | 190 to 271 | 296 | 1,460 |
| Recent 50 | 30 to 63 | 66 to 119 | 388 | 692 |
| Recent 50 with ignored | 28 to 77 | 97 to 131 | 325 | 1,227 |
| Rollup depth 4, full tree | 55 to 134 | 1,002 to 1,432 | 408 | 13,226 |

Parity per read holds for one filtered tree and nowhere else.
At about 50,000 entries native cost is acceptable for filtered trees and Recent; at
300,000 it is not, each read blocking commits and other reads throughout.
In native’s favour: no image build, no mirror memory, and open to settled in 0.4 to 0.5
s against 1.9 to 3.3 s at 51,105 entries.

## Churn

A read without `expected` cannot raise `VersionUnavailable`: fdu answers every
projection of one read inside one guard at one clock.
But the audit’s native writer called `refresh` with an absolute path, which fdu rejects
without committing (sequence 404 before and after; a root-relative path moved it to
407), so its line compared no churn with real churn.
With a writer that commits, for 6 s on a 20,000-entry corpus:

| Reader | Answered | Refused | Writer calls a second |
| --- | ---: | ---: | ---: |
| None | n/a | n/a | 3,292 |
| The audit’s single-report shapes | 15 | 0 | 329 |
| Recent with ignored files, report then pinned ancestor lookups | 0 | 54 | 636 |
| Entry of a file-less folder, `Lookup` then pinned `Tree` probe | 19,174 | 230 | 2,644 |

No refusal for true single reads, but 15 answers rather than 111, and the writer slowed
tenfold by the lock.
Recent with ignored files, and the entry of a file-less folder until U8, are two reads
on 0.6.0.

## Upstream List

| Item | Finding |
| --- | --- |
| U1 | Sound; with `EntrySelection`’s `logical_extensions`, `exact_names`, and `terminal_extensions` on reports, extension matching becomes exact without changing Metabrowser’s rule |
| U2 | Sound; “`other` takes every symlink” stays in the adapter |
| U3 | Undersized: with default kinds it changes every default tree holding a symlink, fdu’s main view, and needs the owner’s agreement |
| U4 | Undersized and the nearest thing to (c): a logical-extension key is unbounded per directory and is the new maintained structure fdu’s plan admits only with measurement; navigation, rollup tallies, the breakdown, and `dominant_ext` wait on it |
| U5 | Sound; the research’s F9 to F11 |
| U6 | Sound |
| U7 | Sound in aim; the cause was unprofiled by the audit |
| U8 | Sound |
| U9 | Contradicts fdu’s stated stale-continuation rule; opt-in keeps the default, but it is a design change |
| U10 | Application-specific, and required |
| U11 | Application-shaped; the general form needs no API: share one selection walk among a read’s report projections |
| Missing | The work ceiling, the walk under the lock, and the rollup’s budgeted tree |

## Earlier Work

The audit’s quotations are accurate.
It overstates two things.
The research’s Recent row reads “none (`Report` sorts everything and returns native
paths)”, the paragraph after it routes those views through fdu’s report and
selected-tree machinery (`fdu-a0cf`), and F9 to F13 are worded as properties of report
views once they read maintained state: the research judged by output-bounded cost and
called a walking answer missing, where the audit judged by correctness.
What the research got wrong is “none” for filtered and grouped trees, and never testing
the report for correctness.
And D12 as amended deferred the Phase 2 exit (“the list of composed kinds may only
shrink … until every kind is native”) rather than breaking it; that it shipped, as a
scaffold, the design the research eliminated is accurate.

## What Each Layer Needs

| Layer | Needs |
| --- | --- |
| 4l, `recent` | fdu 0.6.0, with `derive_ext`, an exact instant, the prefix rule, and the ancestor read for ignored rows made correct or avoided |
| 4m, D7 | Nothing upstream |
| 4n, `filtered_tree` | fdu 0.6.0 for filters that reject symlinks; `include_ignored=0` alone needs U3 |
| 4o, grouped | U1, U2, U3 |
| 4p, `navigation` | U4, and before U5 it costs 2.5 to 4 times Python per live update with the index locked |
| 4q, `rollup` | U4, U6, U10, the budgeted tree or a policy decision, and the filename-tally decision |
| 4r, delete the image | Every correctness item upstream, U4 included |
| Any native kind by default | U5, U7, and the work ceiling |

## Bottom Line

The central finding is sound: the “no fdu projection” premise is false, and that is
enough to stop investing in the image and restructure toward native answers.
It is not sound as scheduled: U4 is a new maintained structure with unbounded keys, the
rollup needs a budgeted tree no listed item provides, the work ceiling ends native
answers on large roots, and until U5 and U7 each native kind walks the index under the
lock every commit and every other read needs.
Land Recent and the symlink-rejecting part of the filtered tree on 0.6.0; take U4, the
ceiling, the lock-held walk, and the rollup tree to fdu as open design questions before
scheduling the rest; and treat U5 and U7 as prerequisites for native kinds outside the
experimental lane.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
