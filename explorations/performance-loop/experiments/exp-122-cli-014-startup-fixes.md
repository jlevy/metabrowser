---
title: CLI 0.14.0 Startup Fixes Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-122
  title: CLI 0.14.0 Startup Fixes Compared With 0.13.0
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6738dbaf, corpus shape 2
    corpus_files: 258480
    corpus_dirs: 13180
    host_cpu: AMD EPYC 7763, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI v0.13.0 wheel, 51ca65a3ecf58bee890ad9c8ec724c8f15840267"
    candidate: "Installed CLI 0.14.0.dev1211+089c761 wheel, 089c76121d583c785d98de6b7ffbc94ddb0e5410"
    bytecode: cached
    protocol:
      path: exp-122-protocol.txt
      sha256: e9aa279e1a0c44c571559fb68c374b233d55178723410776ce5f0459692a805b
    record: "../results/runs.jsonl labels exp-122-cli-014-089c76121d58-v0130 and exp-122-cli-014-089c76121d58-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 270
      candidate_median: 280
      control_range: [258, 802]
      candidate_range: [240, 305]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 40
      candidate_median: 77
      control_range: [29, 58]
      candidate_range: [23, 86]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 192
      candidate_median: 212
      control_range: [168, 1072]
      candidate_range: [176, 224]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 16
      control_range: [16, 24]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 15
      candidate_median: 16
      control_range: [14, 16]
      candidate_range: [16, 17]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: 089c76121d583c785d98de6b7ffbc94ddb0e5410
    reason: >-
      One candidate stylesheet response missed its absolute time budget. Time to the first
      HTTP response byte crossed 1.3 times control in four of five pairs and p95 interaction
      latency crossed it in two. First paint and first rows passed the paired tolerance.
---
# CLI 0.14.0 Startup Fixes Compared With 0.13.0

**Rejected for release.** The candidate stylesheet response in pair 3 took 90.5 ms
against a 75 ms server budget.
Two control captures also missed hard budgets.
Across the five complete pairs, time to the first HTTP response byte exceeded the paired
tolerance in four, and p95 interaction latency exceeded it in two.
Browser first paint, browser first rows, and backend first rows stayed within tolerance.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 270 (258–802) | 280 (240–305) | 0/5 |
| browser_ttfb_ms | 40 (29–58) | 77 (23–86) | 4/5 |
| browser_fcp_ms | 192 (168–1,072) | 212 (176–224) | 0/5 |
| browser_interaction_p95_ms | 16 (16–24) | 16 (16–32) | 2/5 |
| backend_first_row_ms | 15 (14–16) | 16 (16–17) | 0/5 |

The candidate includes the checkout-origin and compact treemap startup fixes.
The workflow used the same corpus shape and comparison protocol as the
[early candidate](exp-121-cli-014-early-candidate.md).
This run used a different runner CPU and rebuilt the corpus.
Both wheels in each pair saw the same corpus fingerprint.
All ten browser captures met the input-coverage requirement and were admitted to the
ledger, including the three with hard misses.
[Protocol](exp-122-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl)

The backend again returned the same ordered rows.
The expected Lean registry revision and fingerprint changes accounted for the two tally
differences. The stock browser comparator refused the different locked runtime
dependencies. The table records the paired wheel observations without attributing the
differences to a single change.
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46200062749)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
