---
title: CLI 0.14.0 Cold Shell and Treemap Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-123
  title: CLI 0.14.0 Cold Shell and Treemap Compared With 0.13.0
  date: "2026-11-28"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6738dbaf, corpus shape 2
    corpus_files: 258480
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V74, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI v0.13.0 wheel, 51ca65a3ecf58bee890ad9c8ec724c8f15840267"
    candidate: "Installed CLI 0.14.0.dev1214+7b2b4e8 wheel, 7b2b4e8b52ce7ecc8a13dcb26e0ab7de58b73daf"
    bytecode: cached
    protocol:
      path: exp-123-protocol.txt
      sha256: 3f15e443f6b165dd11548fae4d6cc3143afe59b4ef7b0ed030e68951015d80f9
    record: "../results/runs.jsonl labels exp-123-cli-014-7b2b4e8b52ce-v0130 and exp-123-cli-014-7b2b4e8b52ce-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 184
      candidate_median: 163
      control_range: [163, 252]
      candidate_range: [149, 186]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 19
      candidate_median: 16
      control_range: [16, 22]
      candidate_range: [10, 25]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 132
      candidate_median: 92
      control_range: [128, 132]
      candidate_range: [72, 96]
      overlapping: false
    - metric: browser_interaction_p95_ms
      control_median: 24
      candidate_median: 16
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 14
      candidate_median: 14
      control_range: [12, 31]
      candidate_range: [13, 15]
      overlapping: true
  verdict:
    decision: superseded
    primary_metric: browser_first_row_ms
    commit: 7b2b4e8b52ce7ecc8a13dcb26e0ab7de58b73daf
    reason: >-
      All five candidate captures passed the absolute budgets. Time to the first HTTP
      response byte was 1.316 times control in one pair. The candidate was superseded by
      a fractional-pixel hover correction before the release verdict.
---
# CLI 0.14.0 Cold Shell and Treemap Compared With 0.13.0

This candidate prepared the fixed shell palette and stylesheet before serving and
removed redundant treemap work.
All five recorded candidate runs passed the absolute budgets.
First paint was earlier in every pair and no interaction p95 exceeded its paired
control. One pair crossed the 1.3× tolerance for the first HTTP response byte.
A separate Chrome correctness test found a fractional-pixel hover shift, so the next
comparison uses the corrected build.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 184 (163–252) | 163 (149–186) | 0/5 |
| browser_ttfb_ms | 19 (16–22) | 16 (10–25) | 1/5 |
| browser_fcp_ms | 132 (128–132) | 92 (72–96) | 0/5 |
| browser_interaction_p95_ms | 24 (16–32) | 16 (16–32) | 0/5 |
| backend_first_row_ms | 14 (12–31) | 14 (13–15) | 0/5 |

The slowest startup stylesheet server time was 16.6 ms in the candidate and 46.1 ms in
the control. Both builds saw the same corpus fingerprint within this run.
The backend returned the same ordered rows.
The Lean registry revision and fingerprint still account for the two tally differences.

The stock browser comparator refused the different locked runtime dependencies.
The table records the timings observed in the paired release wheels.
[Protocol](exp-123-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46203277694)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
