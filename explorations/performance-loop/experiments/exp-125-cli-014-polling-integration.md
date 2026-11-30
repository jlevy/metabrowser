---
title: CLI 0.14.0 Candidate With Polling Opt-In Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-125
  title: CLI 0.14.0 Candidate With Polling Opt-In Compared With 0.13.0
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
    candidate: "Installed CLI 0.14.0.dev1217+85f758d wheel, 85f758d34d863749c26abd4f5830a772534fb293"
    bytecode: cached
    protocol:
      path: exp-125-protocol.txt
      sha256: 8312c9fb1880ce8a730d36f697e3a806a87ac2ba6c8eab6ce239679c2cba1cef
    record: "../results/runs.jsonl labels exp-125-cli-014-85f758d34d86-v0130 and exp-125-cli-014-85f758d34d86-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 152
      candidate_median: 140
      control_range: [124, 153]
      candidate_range: [130, 152]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 22
      candidate_median: 15
      control_range: [19, 26]
      candidate_range: [11, 19]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 116
      candidate_median: 76
      control_range: [108, 132]
      candidate_range: [72, 88]
      overlapping: false
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 16]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 10
      candidate_median: 11
      control_range: [9, 45]
      candidate_range: [10, 12]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: 85f758d34d863749c26abd4f5830a772534fb293
    reason: >-
      All candidate captures passed the absolute budgets. Interaction p95 exceeded 1.3
      times the paired control in four of five complete pairs. Startup and first-row
      timings stayed within the paired tolerance.
---
# CLI 0.14.0 Candidate With Polling Opt-In Compared With 0.13.0

**Rejected for release.** The candidate adds the APFS polling opt-in to the
[previous candidate](exp-124-cli-014-hover-correction.md).
This comparison used the default watcher selection.
Every candidate capture passed the absolute budgets.
Each paired browser received its first HTTP byte and painted sooner.
Interaction p95 still exceeded the paired tolerance in four of five pairs.
Chrome recorded no Long Tasks in the candidate captures, so the interaction gap also
occurs on runs without the long callback seen in the previous comparison.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 152 (124–153) | 140 (130–152) | 0/5 |
| browser_ttfb_ms | 22 (19–26) | 15 (11–19) | 0/5 |
| browser_fcp_ms | 116 (108–132) | 76 (72–88) | 0/5 |
| browser_interaction_p95_ms | 16 (16–16) | 32 (16–32) | 4/5 |
| backend_first_row_ms | 10 (9–45) | 11 (10–12) | 0/5 |

The first control missed the trusted-input coverage requirement.
Its candidate capture remains in the ledger.
Pairs 2 through 6 supplied the comparison.
The backend returned the same ordered rows, with two expected differences in the Lean
registry revision and fingerprint.
The stock browser comparator refused the different locked runtime dependencies.
The table records the paired wheel timings.
[Protocol](exp-125-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46204214407)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
