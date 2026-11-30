---
title: CLI 0.14.0 Compact Viewport Compositing Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-128
  title: CLI 0.14.0 Compact Viewport Compositing Compared With 0.13.0
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6738dbaf, corpus shape 2
    corpus_files: 258480
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V45, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI v0.13.0 wheel, 51ca65a3ecf58bee890ad9c8ec724c8f15840267"
    candidate: "Installed CLI 0.14.0.dev1229+62340bb wheel, 62340bb757119ca3dbcd98cba552dc4aa174f7c9"
    bytecode: cached
    protocol:
      path: exp-128-protocol.txt
      sha256: 1271ed980cc479ceb180a93dc8572ce41956774c27fc5d0a1b4051a3fdbfaf95
    record: "../results/runs.jsonl labels exp-128-cli-014-62340bb75711-v0130 and exp-128-cli-014-62340bb75711-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 116
      candidate_median: 114
      control_range: [95, 125]
      candidate_range: [100, 127]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 13
      candidate_median: 8
      control_range: [12, 26]
      candidate_range: [7, 12]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 100
      candidate_median: 76
      control_range: [84, 104]
      candidate_range: [60, 84]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 10
      candidate_median: 11
      control_range: [10, 22]
      candidate_range: [11, 12]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: 62340bb757119ca3dbcd98cba552dc4aa174f7c9
    reason: >-
      All candidate captures passed the absolute budgets. Interaction p95 still exceeded
      1.3 times the paired control in two of five pairs. The paired startup and
      inventory timings stayed within tolerance.
---
# CLI 0.14.0 Compact Viewport Compositing Compared With 0.13.0

**Rejected for release.** The compact viewport uses paint containment and has its own
compositing layer. All candidate captures passed the absolute budgets.
Interaction p95 exceeded the paired tolerance in two of five pairs, down from four in
the [previous candidate](exp-127-cli-014-refresh-settlement.md).
The candidate still recorded 32 ms in four pairs.
Two of the corresponding control runs also recorded 32 ms, accounting for the smaller
count of paired misses.
The separate same-wheel attribution measured less time between paint and presentation
with viewport isolation.
[Compositor attribution](https://github.com/jlevy/metabrowser/actions/runs/46208160997)

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 116 (95–125) | 114 (100–127) | 0/5 |
| browser_ttfb_ms | 13 (12–26) | 8 (7–12) | 0/5 |
| browser_fcp_ms | 100 (84–104) | 76 (60–84) | 0/5 |
| browser_interaction_p95_ms | 16 (16–32) | 32 (16–32) | 2/5 |
| backend_first_row_ms | 10 (10–22) | 11 (11–12) | 0/5 |

The first control missed the trusted-input coverage requirement.
Its candidate capture remains in the ledger.
Pairs 2 through 6 supplied the comparison.
The backend returned the same ordered rows.
The expected Lean registry revision and fingerprint differences account for the tally
mismatch. The stock browser comparator refused the differing locked dependencies.
The table records the paired release-wheel observations.
[Protocol](exp-128-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46209306621)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
