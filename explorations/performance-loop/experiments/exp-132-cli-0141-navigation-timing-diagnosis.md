---
title: CLI 0.14.1 Navigation Timing Diagnosis
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-132
  title: CLI 0.14.1 Navigation Timing Diagnosis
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
    runs_per_condition: 6
    interleaved: true
    control: "Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3"
    candidate: "Installed CLI 0.15.0.dev67+febffde wheel, febffde168a52582ddf418e707f86e3200b0465e"
    bytecode: cached
    protocol:
      path: exp-132-protocol.txt
      sha256: b51c986d79621a6198c31579fb7bb8d9a047506f2cab68ebc22f2e05e085bcdc
    record: "../results/runs.jsonl labels exp-132-cli-0141-febffde168a5-v0140 and exp-132-cli-0141-febffde168a5-candidate"
  results:
    - metric: browser_ttfb_ms
      control_median: 11
      candidate_median: 12
      control_range: [9, 20]
      candidate_range: [8, 21]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 82
      candidate_median: 76
      control_range: [68, 96]
      candidate_range: [72, 88]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 152
      candidate_median: 142.5
      control_range: [132, 163]
      candidate_range: [128, 165]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 32
      candidate_median: 20
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 16570.5
      candidate_median: 16598
      control_range: [16456, 16780]
      candidate_range: [16464, 17093]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 13
      candidate_median: 12
      control_range: [11, 51]
      candidate_range: [12, 12]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 1796
      candidate_median: 1796
      control_range: [1785, 1826]
      candidate_range: [1778, 1831]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 9064
      candidate_median: 9063
      control_range: [8902, 9225]
      candidate_range: [9039, 9134]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: febffde168a52582ddf418e707f86e3200b0465e
    reason: >-
      Candidate hard budgets and backend equivalence passed. One matched pair crossed
      the relative first-byte and interaction tolerances; its same-order retry passed.
      The first-byte outlier was mostly middleware wall time, outside encoding. This
      does not explain the repeated crossings in experiments 130 and 131 or clear the
      release hold.
---
# CLI 0.14.1 Navigation Timing Diagnosis

The instrumented comparison passed candidate hard budgets and preserved ordered rows and
tallies. Its only matched pair above the relative tolerance passed a same-order retry.
The earlier repeated result in [experiment 130](exp-130-cli-0141-release-comparison.md)
and [experiment 131](exp-131-cli-0141-release-timing-repeat.md) remains unexplained;
this round does not clear the release hold.

## Method and Admission

[Hosted run 46337563893](https://github.com/jlevy/metabrowser/actions/runs/46337563893)
completed both `make verify` and the release comparison.
The driver was committed as `331252aa66a8e9b23fde48be9624b776773e15b1` before the run.
The [protocol](exp-132-protocol.txt) is that commit’s exact workflow, including its
measurement-only probe augmentation.
Neither measured wheel changed.
The control wheel SHA-256 was
`b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`; the candidate was
`aa2cd3530fd1d7a4ec6952b3684c51967f916b82bb8d6b30bceae7c4f16a3df0`, as in the earlier
rounds.

The browser probe retained Navigation Timing and the response’s Server-Timing fields in
the raw capture. The driver removed only that diagnostic addition before passing the
capture through the standard recorder.
The normalized ledger therefore uses the same schema and hard gates as the earlier
rounds.

The protocol sought five admitted pairs and allowed replacement attempts when evidence
was refused.
The first control capture lacked the required trusted-input coverage and was
not admitted. Its candidate capture was admitted and is retained, but has no paired
control. Pairs 2 through 6 supplied five complete pairs.
Pair 5 alone crossed the relative tolerance, so pair 7 repeated its
control-then-candidate order.

The [browser ledger](../results/runs.jsonl) retains all 13 admitted records verbatim:
six control and seven candidate captures.
Every candidate capture passed the hard budgets.
The six matched pairs supply the browser statistics below, including the retry; the
unpaired candidate remains in the ledger and generated per-label summaries.
The backend comparison used five runs per condition and reported no row or tally
differences. These cardinalities are distinct: `runs_per_condition` describes the paired
browser comparison.

## Paired Results

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 11 (9–20) | 12 (8–21) | 1/6 |
| First contentful paint | 82 (68–96) | 76 (72–88) | 0/6 |
| Browser first row | 152 (132–163) | 142.5 (128–165) | 0/6 |
| Browser interaction p95 | 32 (16–32) | 20 (16–32) | 1/6 |
| Browser inventory elapsed | 16,570.5 (16,456–16,780) | 16,598 (16,464–17,093) | 0/6 |
| Backend first row | 13 (11–51) | 12 (12–12) | 0/5 |
| Backend time to serve | 1,796 (1,785–1,826) | 1,796 (1,778–1,831) | 0/5 |
| Backend inventory elapsed | 9,064 (8,902–9,225) | 9,063 (9,039–9,134) | 0/5 |

Pair 5’s first-byte time was 9→21 ms and interaction p95 was 16→24 ms.
The prescribed retry measured 11→14 ms and 32→32 ms, respectively, both within
tolerance. The overlapping ranges do not support a precise improvement claim.
The workflow’s successful exit establishes its hard checks; the relative decision also
requires this paired review.

## First-Byte Attribution

The raw Navigation Timing values separate time before the browser request from its wait
for the response. Server-Timing’s `srv` measures wall time from application middleware
entry to response start; `encode` is a phase within that interval.

| Pair 5 phase | 0.14.0, ms | Candidate, ms |
| --- | ---: | ---: |
| Before request start | 2.8 | 2.0 |
| Request start to response start | 6.4 | 18.8 |
| Middleware wall time (`srv`) | 5.7 | 17.9 |
| Encoding within middleware (`encode`) | 1.3 | 1.4 |

Most of this outlier’s added wait was inside middleware, outside encoding.
Browser pre-request delay decreased.
These clocks do not distinguish execution from filesystem waiting, executor queueing, or
scheduling, and they do not attribute the interaction p95 difference.
The retry’s passing result does not explain the repeated crossings in the earlier
experiments.

If the relative limit fails again, separate queue, worker wall time, worker CPU time,
and event-loop resumption around the shell metadata operation, and time the inline
inventory read. Any subsequent product changes need their own exact-candidate comparison
before release.

The raw captures, admission manifest, backend comparison, and diagnostic fields are
retained in hosted artifact `15340764316`,
`cli-0141-release-comparison-febffde168a52582ddf418e707f86e3200b0465e`, from the linked
run, with a durable local copy under the repository’s `.bench/` evidence directory.
The committed protocol, normalized ledger, and this record preserve the public results
without copying machine paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
