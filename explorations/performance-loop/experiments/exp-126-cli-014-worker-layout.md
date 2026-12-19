---
title: CLI 0.14.0 Compact Treemap Worker Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-126
  title: CLI 0.14.0 Compact Treemap Worker Compared With 0.13.0
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6738dbaf, corpus shape 2
    corpus_files: 258480
    corpus_dirs: 13180
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1018-aws, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI v0.13.0 wheel, 51ca65a3ecf58bee890ad9c8ec724c8f15840267"
    candidate: "Installed CLI 0.14.0.dev1219+6ff83b3 wheel, 6ff83b3da744c01f9da1489d4db594a26b1cc341"
    bytecode: cached
    protocol:
      path: exp-126-protocol.txt
      sha256: e3facbbe0fc5612e146ada8470d743ae8772b81817449cc89d548d4287d95cb4
    record: "../results/runs.jsonl labels exp-126-cli-014-6ff83b3da744-v0130 and exp-126-cli-014-6ff83b3da744-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 160
      candidate_median: 148
      control_range: [147, 177]
      candidate_range: [146, 153]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 24
      candidate_median: 12
      control_range: [13, 26]
      candidate_range: [9, 19]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 120
      candidate_median: 76
      control_range: [104, 128]
      candidate_range: [64, 88]
      overlapping: false
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 24
      control_range: [16, 16]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 10
      candidate_median: 11
      control_range: [10, 65]
      candidate_range: [10, 12]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: 6ff83b3da744c01f9da1489d4db594a26b1cc341
    reason: >-
      Every candidate capture passed all absolute budgets, and TTFB and first paint
      improved in every complete pair. Interaction p95 exceeded 1.3 times the paired
      control in three of five pairs.
---
# CLI 0.14.0 Compact Treemap Worker Compared With 0.13.0

**Rejected for release.** The compact map uses the packed rollup and lays out its
geometry in a worker.
The exact candidate cleared every absolute budget.
First paint was earlier in every pair.
Interaction p95 still exceeded the paired tolerance in three of five.
The candidate median was 24 ms, compared with 32 ms in the
[previous experiment](exp-125-cli-014-polling-integration.md).
Each experiment had its own wheel and fresh corpus.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 160 (147–177) | 148 (146–153) | 0/5 |
| browser_ttfb_ms | 24 (13–26) | 12 (9–19) | 0/5 |
| browser_fcp_ms | 120 (104–128) | 76 (64–88) | 0/5 |
| browser_interaction_p95_ms | 16 (16–16) | 24 (16–32) | 3/5 |
| backend_first_row_ms | 10 (10–65) | 11 (10–12) | 0/5 |

The first control missed the trusted-input coverage requirement.
Its candidate capture remains in the ledger.
Pairs 2 through 6 supplied the comparison.
The backend returned the same ordered rows.
The expected Lean registry changes account for the two tally differences.
The stock comparator refused the different locked runtime environments.
These ratios describe the observed release wheels.
[Protocol](exp-126-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46205664736)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
