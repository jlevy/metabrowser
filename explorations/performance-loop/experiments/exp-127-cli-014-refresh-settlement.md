---
title: CLI 0.14.0 Treemap Refresh Candidate Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-127
  title: CLI 0.14.0 Treemap Refresh Candidate Compared With 0.13.0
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
    candidate: "Installed CLI 0.14.0.dev1221+08c8aad wheel, 08c8aadba597c4c51073591bd46fb904a8935823"
    bytecode: cached
    protocol:
      path: exp-127-protocol.txt
      sha256: 70009b410183c8d9c7779bcc26137e4baf1e2f8242eb20cf4d6b526772d714c4
    record: "../results/runs.jsonl labels exp-127-cli-014-08c8aadba597-v0130 and exp-127-cli-014-08c8aadba597-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 145
      candidate_median: 114
      control_range: [98, 155]
      candidate_range: [108, 121]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 18
      candidate_median: 13
      control_range: [13, 19]
      candidate_range: [9, 14]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 104
      candidate_median: 80
      control_range: [84, 124]
      candidate_range: [72, 92]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 16]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 11
      candidate_median: 12
      control_range: [10, 24]
      candidate_range: [11, 13]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: 08c8aadba597c4c51073591bd46fb904a8935823
    reason: >-
      Every candidate capture passed the absolute budgets. Interaction p95 exceeded
      1.3 times the paired control in four of five complete pairs. First paint and
      first rows stayed within paired tolerance.
---
# CLI 0.14.0 Treemap Refresh Candidate Compared With 0.13.0

**Rejected for release.** This candidate preserves Overview refresh completion when the
worker’s layout is replaced.
The absolute budgets passed in every capture and first paint improved in all five
complete pairs. Interaction p95 exceeded the paired tolerance in four.
The same symptom appeared in the
[previous worker experiment](exp-126-cli-014-worker-layout.md) on a different host CPU.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 145 (98–155) | 114 (108–121) | 0/5 |
| browser_ttfb_ms | 18 (13–19) | 13 (9–14) | 0/5 |
| browser_fcp_ms | 104 (84–124) | 80 (72–92) | 0/5 |
| browser_interaction_p95_ms | 16 (16–16) | 32 (16–32) | 4/5 |
| backend_first_row_ms | 11 (10–24) | 12 (11–13) | 0/5 |

The first control missed the trusted-input coverage requirement.
Its candidate capture remains in the ledger.
Pairs 2 through 6 supplied the comparison.
The backend returned the same ordered rows.
Two expected Lean registry differences account for the tally mismatch, and the stock
comparator refused the different locked runtime environments.
The table reports the observed release-wheel timings.
[Protocol](exp-127-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46205852230)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
