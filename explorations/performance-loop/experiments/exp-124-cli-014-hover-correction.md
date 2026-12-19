---
title: CLI 0.14.0 Treemap Hover Correction Compared With 0.13.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-124
  title: CLI 0.14.0 Treemap Hover Correction Compared With 0.13.0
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
    candidate: "Installed CLI 0.14.0.dev1215+c13a58e wheel, c13a58edd69454fb242f7f8d87e95b1f05695f1c"
    bytecode: cached
    protocol:
      path: exp-124-protocol.txt
      sha256: 6ac1c74eeeac90664bbca4b762ac938b56772077339cea5290c949b50bf16803
    record: "../results/runs.jsonl labels exp-124-cli-014-c13a58edd694-v0130 and exp-124-cli-014-c13a58edd694-candidate"
  results:
    - metric: browser_first_row_ms
      control_median: 167
      candidate_median: 156
      control_range: [132, 195]
      candidate_range: [153, 173]
      overlapping: true
    - metric: browser_ttfb_ms
      control_median: 21
      candidate_median: 17
      control_range: [14, 27]
      candidate_range: [15, 19]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 128
      candidate_median: 92
      control_range: [108, 148]
      candidate_range: [88, 100]
      overlapping: false
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 16]
      candidate_range: [16, 32]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 14
      candidate_median: 15
      control_range: [13, 54]
      candidate_range: [13, 15]
      overlapping: true
  verdict:
    decision: rejected
    primary_metric: browser_first_row_ms
    commit: c13a58edd69454fb242f7f8d87e95b1f05695f1c
    reason: >-
      An admitted candidate had a 299 ms long task and a frame with 250 ms of blocking.
      Interaction p95 exceeded 1.3 times the paired control in three of five complete
      pairs. First paint and first rows stayed within the paired tolerance.
---
# CLI 0.14.0 Treemap Hover Correction Compared With 0.13.0

**Rejected for release.** The compact treemap passed the fractional-pixel hover
correctness check. In the release comparison, the first candidate capture recorded a 299
ms task and an animation frame with 250 ms of blocking.
The frame began after the compact map’s 915,639-byte rollup arrived.
The browser attributed the long callback to the SDK’s `Response.json` continuation.
That attribution covers both the response and the code it invokes.
Forced style and layout accounted for 6 ms of the frame.

The first control missed the trusted-input coverage requirement.
The candidate’s capture remains in the ledger and counts against the absolute gate.
Pairs 2 through 6 supplied the paired comparison.
Interaction p95 exceeded the tolerance in three of those pairs.
Every paired stylesheet request stayed within its server budget.

## Paired Measurements

Each timing is a median in milliseconds with the observed range in parentheses.
The last column counts pairs where the candidate exceeded 1.3 times its paired control.

| Metric | CLI 0.13.0 | Candidate | Above 1.3× |
| --- | ---: | ---: | ---: |
| browser_first_row_ms | 167 (132–195) | 156 (153–173) | 0/5 |
| browser_ttfb_ms | 21 (14–27) | 17 (15–19) | 1/5 |
| browser_fcp_ms | 128 (108–148) | 92 (88–100) | 0/5 |
| browser_interaction_p95_ms | 16 (16–16) | 32 (16–32) | 3/5 |
| backend_first_row_ms | 14 (13–54) | 15 (13–15) | 0/5 |

The backend returned the same ordered rows.
The expected Lean registry revision and fingerprint account for the two tally
differences. The stock comparator refused the different locked runtime dependencies.
The table records the paired release-wheel measurements.
[Protocol](exp-124-protocol.txt) · [Normalized browser ledger](../results/runs.jsonl) ·
[Hosted comparison and evidence](https://github.com/jlevy/metabrowser/actions/runs/46203506862)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
