---
title: CLI 0.14.1 Release Timing Repeat
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-131
  title: CLI 0.14.1 Release Timing Repeat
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
      path: exp-131-protocol.txt
      sha256: 8e900485155893d95efe1c6cbd731290284e89a4fd76970b238bca83babaaa52
    record: "../results/runs.jsonl labels exp-131-cli-0141-febffde168a5-v0140 and exp-131-cli-0141-febffde168a5-candidate"
  results:
    - metric: browser_ttfb_ms
      control_median: 10
      candidate_median: 20
      control_range: [9, 16]
      candidate_range: [7, 23]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 84
      candidate_median: 84
      control_range: [68, 384]
      candidate_range: [80, 96]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 167
      candidate_median: 166
      control_range: [128, 381]
      candidate_range: [143, 175]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 24
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 16494
      candidate_median: 16755
      control_range: [8760, 16639]
      candidate_range: [16565, 17176]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 11
      candidate_median: 11
      control_range: [11, 14]
      candidate_range: [10, 12]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 1785
      candidate_median: 1787
      control_range: [1772, 1794]
      candidate_range: [1771, 1799]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 8844
      candidate_median: 8935
      control_range: [8743, 8938]
      candidate_range: [8788, 9021]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: febffde168a52582ddf418e707f86e3200b0465e
    reason: >-
      In a second run of the same wheels, browser first-byte and interaction latency
      exceeded the relative tolerance in multiple pairs. All candidate hard budgets
      passed and backend output matched. The release stays open for attribution.
---
# CLI 0.14.1 Release Timing Repeat

The independent run used the same corpus and wheel hashes as
[experiment 130](exp-130-cli-0141-release-comparison.md).
All five candidate captures passed the hard budgets and returned the same ordered rows
and tallies.
The relative first-byte issue repeated, and interaction p95 also crossed the
tolerance in two pairs.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 10 (9–16) | 20 (7–23) | 3/5 |
| First contentful paint | 84 (68–384) | 84 (80–96) | 0/5 |
| Browser first row | 167 (128–381) | 166 (143–175) | 0/5 |
| Browser interaction p95 | 16 (16–32) | 24 (16–32) | 2/5 |
| Browser inventory elapsed | 16,494 (8,760–16,639) | 16,755 (16,565–17,176) | 1/5 |
| Backend first row | 11 (11–14) | 11 (10–12) | 0/5 |
| Backend time to serve | 1,785 (1,772–1,794) | 1,787 (1,771–1,799) | 0/5 |
| Backend inventory elapsed | 8,844 (8,743–8,938) | 8,935 (8,788–9,021) | 0/5 |

The candidate ran second in the three pairs where first byte crossed tolerance.
That does not establish an order effect.
The first experiment’s two crossings included one pair in each order.
A separate local diagnostic on the exact wheels saw little pre-request delay and
variance both within and beyond the server’s measured handling.
Its macOS host and high background load do not match the hosted comparison conditions.

[Protocol](exp-131-protocol.txt) · [Browser ledger](../results/runs.jsonl) ·
[Hosted repeat](https://github.com/jlevy/metabrowser/actions/runs/46336272483)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
