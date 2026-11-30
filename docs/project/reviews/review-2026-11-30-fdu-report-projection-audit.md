# Review: fdu Report Projection Audit, 2026-11-30

**Date:** 2026-11-30

**Status:** A dated record of an audit of how Metabrowser uses fdu, and of the
integration it proposes in place of composition.
An independent adversarial review the same day corrects it in several places; where the
two disagree, [the review](review-2026-11-30-fdu-report-projection-review.md) holds.
The decisions taken from both are in
[the inventory provider contract](../architecture/arch-inventory-provider.md#decisions-for-a-second-provider)
(D7, D12, D22). The target architecture is in the
[fdu integration retrospective](review-2026-11-30-fdu-integration-retrospective.md#target-architecture),
and
[fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md)
orders the upstream list as its Phases 2 and 3. Line references describe fdu `v0.6.0`
(`4450be7`; `main` at `9d6dba3` has the same `crates/` sources) and Metabrowser at the
top of the groundwork stack, layer 4h (`7d8c0b3a8`).

## Scope and Method

The audit re-derived every claim from source and from probes against the published fdu
0.6.0 wheel on Linux with CPython 3.13. It mapped each of the nine contract query kinds
onto fdu’s opened-root projections, wrote a candidate native mapping for each, and
compared it field by field with the Python provider on a 36-entry corpus built to
separate the edge cases: compound and unregistered extensions, an ignored folder and an
ignored file pattern, symlinks to a file and to a folder, a folder holding only a link,
and equal mtimes. Costs came from the 51,105- and 301,105-entry synthetic corpora of a
parallel performance investigation the same day, measured warm and in process.
Probes and their output were kept outside the repository; the numbers below are copied
from them.

## Verdict

The composition design rests on a false premise.
Five kinds were declared to have no fdu projection and are answered by copying the whole
index into Python and running the Python engine over the copy.
fdu 0.6.0 answers most of them from one coherent read through a projection the adapter
never calls: `ReportProjection`, fdu’s own query and view machinery run over the
retained index at one version.

| Kind | Before | Native on fdu 0.6.0, no mirror |
| --- | --- | --- |
| `recent` | Composed | Identical in 10 of 10 cases, every field |
| `navigation` | Composed | Identical on 6 of 8 fields; the two extension lists differ in extension level only |
| `filtered_tree` | Composed | Identical in 10 of 10 cases whose filter rejects symlinks; 2 differ by symlink leaves; a type group is unmappable |
| `grouped_tree` | Composed | Age groups identical in 10 of 10 without symlinks; type groups unmappable |
| `rollup` | Composed | Every emitted node’s facts identical; extension tallies differ in level; no `dominant_ext` |

The audit judged that no kind needs a substantial fdu feature: four selection and row
shape gaps, one tally-level decision, and the performance work fdu’s own plan lists as
open (`fdu-a0cf`), since fdu maintains a recency order and per-directory classification
tallies on every commit and no read uses them.

Under churn, it reported 111 native single-read answers and no refusal against none and
three refusals for the composing adapter.
The review found that experiment void (its native writer committed nothing) and reran
it; see [Churn](review-2026-11-30-fdu-report-projection-review.md#churn).

On cost: a report with any selection walks the index in Rust at about 1.3 to 2.4 µs per
entry, 65 to 125 ms at 51,105 entries and 360 to 710 ms at 301,105, with no image build
(1.1 s at 51,105, about 11 s at 300,000) and no mirror memory.

## Per-Kind Mapping

Verdicts: (a) answerable natively today; (b) native with a small general fdu addition;
(c) needs a substantial fdu feature; (d) a Metabrowser semantic that should change.

| Kind | fdu-native mapping | Verdict |
| --- | --- | --- |
| `entry` | `Lookup`; folder totals from the maintained `PartitionRollUpSummary`; `empty` by `Tree` probe | (a); `empty` (b), U8 |
| `directory` | `Tree` and `Continue`, the same order by construction | (a); paging under churn (b), U9 |
| `catalog` | `Flat` over `portable_entries`, `Aggregate` for the count | (a); churn (b), U9 |
| `filtered_tree` | One tree report with the filter as its selection; node totals are the selected totals, the root node the `matching_*` totals | (a) for the filters `/api/tree` sends without a group; (b) for `type_group` (U2), symlink leaves (U3), exact extension matching (U1); (d) paging |
| `grouped_tree` | One read carrying a tree report per group | (a) for age groups over files; (b) U2, U3; (d) paging |
| `rollup` | A tree report sorted by size for node facts, `extensions` and `types` reports for tallies | (a) for node facts; (b) U4, U6, U10; (d) D22, the host builds `RollupResult` |
| `navigation` | `summary`, `types` twice, a windowed `summary` per recency window, and `recent` reversed for the oldest file, in one read | (a) but the extension lists, which need U4; (d) presets are the registry’s groups |
| `recent` | A `recent` report with `ignored=exclude`, and with ignored files included a second with `ignored=only` for the remainder; the section bound is the count | (a) |
| `diagnostics` | `Diagnostics` and `state()` | (a) |

Semantics the audit proposed to change (d): filtered and grouped trees stop paging (D7);
providers return rollup and navigation facts and the host shapes the wire models (D22);
navigation presets become the registry’s groups; the unused
`InventoryFilter.type_families` and `valid_until_ns` go; a filtered folder row stops
carrying unfiltered `mtime_ns` and `unignored_*` beside filtered totals, which no
consumer reads; extension filters match the terminal suffix; and rollup lists only
registry-declared extensionless names.

## Where It Found Earlier Work Wrong

1. The revisited research’s per-kind table, “only three of nine kinds map natively”,
   equated no dedicated projection with no native answer.
   The review narrows this finding; see
   [Claim 6](review-2026-11-30-fdu-report-projection-review.md#earlier-work).
2. D12 as amended earlier on 2026-11-30 put composition from a whole-index image in
   `src/`: the option the research eliminated (“Ship the Fallback Adapter as the
   Backend”), and what fdu’s surface architecture forbids an adapter to be (“it does not
   walk the filesystem, retain an entry replica, rebuild roll-ups”).
3. The five composed kinds run the Python engine’s code, so for those kinds the fdu
   lane, the conformance registry, and the digest differential compared Python with
   Python. The review calls this the strongest point.
4. 4i made the image incremental from the journal: a second incremental engine in Python
   beside the one fdu already is.
5. The adapter was built before fdu’s bounded projections from maintained state, the
   order fdu’s plan rejects (“settle the engine’s contract before aligning the other
   side against it”).

## Target Architecture and Upstream List

The adapter is a translation table: each contract query becomes fdu projections bundled
into one `read()`, answered under one index guard at one version, and the adapter shapes
rows with work bounded by the rows it returns.
It may hold the native handle, the continuation ledger, and at most a memo of an answer;
never entries, images, aggregates, or the Python engine.

The audit listed eleven upstream changes, U1 to U11, sized XS to M; the review corrects
four of them and adds three it missed.
[fdu Integration Groundwork](../specs/active/plan-2026-11-30-fdu-integration-groundwork.md#phase-2-fdu-core-improvements)
orders the corrected list.

## Interim Decisions

- 4g, the composing adapter: ship as is, experimental and off by default, as the oracle
  and selection machinery every native kind is checked against.
- 4h, unreadable directories: ship as is.
- 4i, the journal-patched image: drop.
- 4j, fdu vendored as a submodule pinned at `4450be7`: keep and finish first, free of
  behavior change.

## Not Verified by the Audit

Names that are not valid UTF-8 and the POSIX backslash through report rows; macOS and
Windows; Recent with ignored files included, which needs each returned row’s ancestor
flags from a second read; scale (the corpus proved mappings, not cost).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
