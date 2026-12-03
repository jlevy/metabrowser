---
title: CLI 0.16.0 Installed Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-143
  title: CLI 0.16.0 Installed Release Comparison
  date: '2026-12-03'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-5314bfca, corpus shape 2
    corpus_files: 260960
    corpus_dirs: 13180
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 7
    interleaved: true
    control: Installed published CLI 0.15.0, 32575b57390ddebaa082075b5107aa966fba7f55
    candidate: Installed CLI 0.16.0.dev161+541f4dd, 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7
    bytecode: cached
    protocol:
      path: exp-143-protocol.txt
      sha256: 4999cd506ac1a5690fe1691a00d6ed9ba09ec58192f8feae36ad1e37121d48ec
    record: ../results/runs.jsonl labels exp-143-cli-0160-541f4ddb73fc-v0150 and exp-143-cli-0160-541f4ddb73fc-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 17
    candidate_median: 14
    control_range:
    - 8
    - 20
    candidate_range:
    - 9
    - 26
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 84
    candidate_median: 80
    control_range:
    - 72
    - 96
    candidate_range:
    - 76
    - 96
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 156
    candidate_median: 138
    control_range:
    - 131
    - 184
    candidate_range:
    - 120
    - 175
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 16
    candidate_median: 32
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 16707
    candidate_median: 16841
    control_range:
    - 16421
    - 17016
    candidate_range:
    - 16139
    - 17169
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 1784.0
    candidate_median: 1780.0
    control_range:
    - 1779.0
    - 1792.0
    candidate_range:
    - 1773.0
    - 1804.0
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 11.0
    candidate_median: 11.0
    control_range:
    - 11.0
    - 50.0
    candidate_range:
    - 10.0
    - 12.0
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 8835.0
    candidate_median: 8819.0
    control_range:
    - 8749.0
    - 8867.0
    candidate_range:
    - 8795.0
    - 8868.0
    overlapping: true
  - metric: backend_tally_overlap_tally_ms
    control_median: 756.0
    candidate_median: 760.8
    control_range:
    - 755.4
    - 779.4
    candidate_range:
    - 744.9
    - 766.0
    overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_interaction_p95_ms
    commit: 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7
    reason: Interaction p95 crossed from 16 to 32 ms on one original pair and its same-order retry. All
      admitted captures passed hard budgets, and backend rows and tallies matched. Release timing remains
      unresolved.
---
# CLI 0.16.0 Installed Release Comparison

Startup interaction p95 rose from 16 to 32 ms in pair 6 and again in its prescribed
same-order retry, pair 8. The other five complete pairs tied.
This leaves one repeated slowdown against the published CLI. All 15 admitted captures
passed the hard budgets.
The backend returned identical ordered rows and tallies in all five pairs.

## Method

[The hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/47016891963/job/143948472652)
ran the [frozen protocol](exp-143-protocol.txt) from driver
`5cba6fb0bb2e6643c0f50eb7d1edca12393b1558`. The published 0.15.0 wheel had SHA-256
`917f477a04feb03379ec100d89f0227a78e1aaef2d6f79913291925a7cc491c2`. The candidate wheel
had SHA-256 `8356bfc8d5f851df6b400ba99095afce2da935b7ba279a5275a2627eeea20575`. Both ran
as installed console scripts with compiled bytecode.

The wheels pin different versions of two runtime packages.
KPress changed from 0.3.11 to 0.3.12 and SoftSchema from 0.10.0 to 0.11.0. Each wheel
used its own checked dependency environment.
The ordinary browser comparator accordingly refused the runtime mismatch.
The matched results below compare the two complete installations on one runner and
corpus. They cannot isolate the effect of product code from dependencies.

The public project-10 inventory contained 260,960 visible files and 13,180 directories,
with fingerprint `ca92a5110d405fed703cb28bd76a403fa3d1a3ea2b08715044c614e8bd0a1bf3`.
Chrome ran headed on Xvfb at 1600 × 1040. Each capture started a fresh server, port and
browser profile after an initial warm-up traversal.

## Paired results

Shown are the median and range in milliseconds.
The final column counts candidate observations more than 1.3 times their paired control.
The browser includes five original pairs and two prescribed retries.
The five backend pairs alternated executable order.

| Metric | Published 0.15.0, ms | Candidate, ms | Pairs above 1.3× |
| --- | ---: | ---: | ---: |
| First byte | 17 (8–20) | 14 (9–26) | 1/7 |
| First contentful paint | 84 (72–96) | 80 (76–96) | 0/7 |
| First directory row | 156 (131–184) | 138 (120–175) | 0/7 |
| Interaction p95 | 16 (16–32) | 32 (16–32) | 2/7 |
| Browser inventory | 16,707 (16,421–17,016) | 16,841 (16,139–17,169) | 0/7 |
| CLI spawn to serving | 1,784 (1,779–1,792) | 1,780 (1,773–1,804) | 0/5 |
| Backend first row | 11 (11–50) | 11 (10–12) | 0/5 |
| Backend inventory | 8,835 (8,749–8,867) | 8,819 (8,795–8,868) | 0/5 |
| Tally under concurrent reads | 756 (755.4–779.4) | 760.8 (744.9–766) | 0/5 |

Pair 1’s control missed the recorder’s 80% input coverage requirement.
The unpaired candidate remains in the ledger and is excluded from these paired
summaries. Pairs 2–6 completed the five original browser pairs.
Pair 2’s first-byte time rose from 17 to 26 ms and cleared on retry 7 at 15 to 14 ms.
Pair 6’s interaction p95 rose from 16 to 32 ms and repeated on retry 8. Both ran the
candidate first. The control and candidate each had a 16 ms interaction median within
every admitted capture.

The startup probe dispatched trusted input to a fixed three-pixel target throughout
loading. A click changes the target’s background color.
The shipped profiler groups Event Timing entries by interaction ID, takes the longest
duration in each group, then reports the gesture percentile.
The standard record cannot assign the longer durations to input delay, handler work or
presentation.

All five stock backend comparisons returned valid results.
Ordered rows and tallies had zero differences and all required fields were present.
The candidate’s largest progress read while a competing tally was in flight was 40.5 ms.
No backend deciding metric crossed the paired limit.

## Retained evidence

The
[Actions artifact](https://github.com/jlevy/metabrowser/actions/runs/47016891963/artifacts/15677044497)
and its 112 member checksums were verified against the original service ZIP, SHA-256
`680eb8780c93a85c8e8f044869319523f48231258fc1ddaf3479ad36bf2d25ee`. The durable
repository-local archive is `.bench/cli-0160-control/actions/47016891963/`. It retains
raw attempts, normalized records, stock verdicts, environment manifests, and the
original and retry pair mappings.
The ledger appends all 15 admitted records verbatim, including the unpaired candidate.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
