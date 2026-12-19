---
title: CLI 0.14.1 Compared With 0.14.0
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-130
  title: CLI 0.14.1 Compared With 0.14.0
  date: "2026-11-29"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-adac1033, corpus shape 2
    corpus_files: 259120
    corpus_dirs: 13180
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3"
    candidate: "Installed CLI 0.15.0.dev67+febffde wheel, febffde168a52582ddf418e707f86e3200b0465e"
    bytecode: cached
    protocol:
      path: exp-130-protocol.txt
      sha256: 5054c3f00c14fd83516c4fda124133b040c7ebfb5aa9b046c933bde7a7e195c9
    record: "../results/runs.jsonl labels exp-130-cli-0141-febffde168a5-v0140 and exp-130-cli-0141-febffde168a5-candidate"
  results:
    - metric: browser_ttfb_ms
      control_median: 12
      candidate_median: 13
      control_range: [9, 25]
      candidate_range: [9, 26]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 88
      candidate_median: 76
      control_range: [88, 240]
      candidate_range: [72, 104]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 150
      candidate_median: 158
      control_range: [146, 274]
      candidate_range: [157, 170]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 16
      control_range: [16, 32]
      candidate_range: [16, 16]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 16461
      candidate_median: 16577
      control_range: [14253, 16554]
      candidate_range: [15970, 16925]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 12
      candidate_median: 12
      control_range: [10, 50]
      candidate_range: [11, 12]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 1808
      candidate_median: 1801
      control_range: [1798, 1836]
      candidate_range: [1790, 1824]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 8974
      candidate_median: 8994
      control_range: [8949, 9126]
      candidate_range: [8854, 9139]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: febffde168a52582ddf418e707f86e3200b0465e
    reason: >-
      All five candidate runs passed the hard budgets, and ordered rows and tallies
      matched. Browser time to first byte exceeded relative tolerance in two pairs.
      Resolve the timing difference before approving the release.
---
# CLI 0.14.1 Compared With 0.14.0

All five candidate captures passed the hard budgets.
The backend returned the same ordered rows and tallies as 0.14.0. Browser time to first
byte crossed the relative tolerance in pairs 2 and 3, so the release decision remains
open.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 12 (9–25) | 13 (9–26) | 2/5 |
| First contentful paint | 88 (88–240) | 76 (72–104) | 0/5 |
| Browser first row | 150 (146–274) | 158 (157–170) | 0/5 |
| Browser interaction p95 | 16 (16–32) | 16 (16–16) | 0/5 |
| Browser inventory elapsed | 16,461 (14,253–16,554) | 16,577 (15,970–16,925) | 0/5 |
| Backend first row | 12 (10–50) | 12 (11–12) | 0/5 |
| Backend time to serve | 1,808 (1,798–1,836) | 1,801 (1,790–1,824) | 0/5 |
| Backend inventory elapsed | 8,974 (8,949–9,126) | 8,994 (8,854–9,139) | 0/5 |

The five first-byte pairs were 12→9, 9→20, 10→26, 25→13, and 25→10 ms.
Pairs 2 and 3 ran in opposite orders.
The probe against `/api/routes` at server readiness remained within 11 ms of the control
in those pairs. That probe measures a different route from the browser navigation and
cannot resolve the cause by itself.

[Protocol](exp-130-protocol.txt) · [Browser ledger](../results/runs.jsonl) ·
[Hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/46332457159)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
