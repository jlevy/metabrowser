---
title: CLI 0.15.0 Independent Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-134
  title: CLI 0.15.0 Independent Release Comparison
  date: "2026-11-30"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6135c6fa, corpus shape 2
    corpus_files: 259320
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V74, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: "Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3"
    candidate: "Installed CLI 0.15.0.dev82+2a1cb33 wheel, 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1"
    bytecode: cached
    protocol:
      path: exp-134-protocol.txt
      sha256: 45e60a0e9c9121b142e8a8e86844168467fa4ef068e6d06fa6cf37e2392aba3f
    record: "../results/runs.jsonl labels exp-134-cli-0150-2a1cb338a9a5-v0140 and exp-134-cli-0150-2a1cb338a9a5-candidate"
  results:
    - metric: browser_ttfb_ms
      control_median: 14
      candidate_median: 17
      control_range: [10,26]
      candidate_range: [10,24]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 92
      candidate_median: 104
      control_range: [88,112]
      candidate_range: [84,120]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 164
      candidate_median: 180
      control_range: [144,190]
      candidate_range: [151,212]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16,32]
      candidate_range: [16,32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 18846
      candidate_median: 19152
      control_range: [18249,18961]
      candidate_range: [18849,19230]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 15
      candidate_median: 15
      control_range: [13,19]
      candidate_range: [14,16]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 3073
      candidate_median: 3108
      control_range: [3055,3216]
      candidate_range: [3078,3302]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 9482
      candidate_median: 9459
      control_range: [9418,9713]
      candidate_range: [9327,9977]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_interaction_p95_ms
    commit: 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1
    reason: >-
      Candidate hard budgets and backend equivalence passed. Interaction p95 exceeded
      the rough-cut relative tolerance in four matched pairs on an independent runner
      with the standard probe, confirming the release hold from experiment 133.
      Isolated first-byte, first-paint, and first-row crossings were not retried and
      also remain unresolved. No cause or threshold waiver is established.
---
# CLI 0.15.0 Independent Release Comparison

The unmodified browser probe independently reproduced the interaction p95 regression:
four of five matched pairs rose from 16 to 32 ms.
Hard budgets and ordered-row and tally equivalence passed, but the repeated relative
miss blocks release under the
[comparison rules](../README.md#comparing-a-candidate-with-the-previous-release).
This confirms the hold in
[experiment 133](exp-133-cli-0150-instrumented-release-comparison.md) without its added
navigation diagnostics.

## Provenance and Method

[Hosted run 46376113398](https://github.com/jlevy/metabrowser/actions/runs/46376113398)
completed successfully on 2026-11-30 UTC. It measured exact candidate
`2a1cb338a9a53d22846932d7b0fdc00b3cf813b1` against published 0.14.0. The
[immutable protocol](exp-134-protocol.txt) is the exact independent workflow from driver
commit `c434a69d51efe72677c6efaec8cd8918f633789a`, committed before measurement.

The control wheel SHA-256 was
`b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`; the candidate was
`487cb5ea08ef920186eaef0fc0239ee4c7d72b5dad1d849d759da6c0459b7e6e`. Both wheels match
experiment 133 byte for byte.
Each backend used its locked environment; browser captures switched the wheels in one
environment constrained by the candidate’s lock, with compiled bytecode.
Each capture used a fresh server and port, checked HTTP readiness before navigation, and
exercised trusted input throughout loading.
The standard probe was passed directly to the standard recorder without diagnostic
fields or transformations.

This runner used an AMD EPYC processor and the Azure Linux kernel, whereas experiment
133 used an Intel Xeon processor and the AWS Linux kernel.
The Ubuntu image, Chrome, Node, and uv versions matched.
Both corpora used the public project-10 construction and contained 259,320 inventory
files and 13,180 directories.
This independently built corpus had fingerprint
`3f7785218b105f7b250cd93eb77ea580bd1931c906282c2284caefbee2a4237e`, distinct from
experiment 133. Judge the matched pairs within each round; do not pool their absolute
timings across hosts or fingerprints.

## Admission and Paired Results

The first control capture lacked sufficient trusted-input coverage and was refused.
Its admitted candidate remains unpaired.
Pairs 2–6 provide five complete pairs with alternating capture order.
All 11 admitted records are preserved verbatim: five control and six candidate; every
candidate passed the hard budgets.
The generated per-label summaries include the unpaired candidate, while the matched
statistics below exclude it.
The backend comparison used five runs per build and reported zero ordered-row and tally
differences.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 14 (10–26) | 17 (10–24) | 1/5 |
| First contentful paint | 92 (88–112) | 104 (84–120) | 1/5 |
| Browser first row | 164 (144–190) | 180 (151–212) | 1/5 |
| Browser interaction p95 | 16 (16–32) | 32 (16–32) | 4/5 |
| Browser inventory elapsed | 18,846 (18,249–18,961) | 19,152 (18,849–19,230) | 0/5 |
| Backend first row | 15 (13–19) | 15 (14–16) | 0/5 |
| Backend time to serve | 3,073 (3,055–3,216) | 3,108 (3,078–3,302) | 0/5 |
| Backend inventory elapsed | 9,482 (9,418–9,713) | 9,459 (9,327–9,977) | 0/5 |

| Pair | Capture order | Interaction p95, control → candidate | Ratio |
| --- | --- | ---: | ---: |
| 2 | Candidate, control | 16 → 32 ms | 2.00× |
| 3 | Control, candidate | 16 → 32 ms | 2.00× |
| 4 | Candidate, control | 16 → 32 ms | 2.00× |
| 5 | Control, candidate | 16 → 32 ms | 2.00× |
| 6 | Candidate, control | 32 → 16 ms | 0.50× |

There were also three isolated metric crossings: first byte in pair 4 was 10→24 ms;
first paint in pair 6 was 92→120 ms; first row in pair 6 was 144→212 ms.
The protocol did not request a single-pair retry because interaction already crossed
repeatedly. These isolated results have not passed their prescribed retry and remain
unresolved. A workflow success does not judge them away.

As in experiment 133, the independent analysis joined admitted captures to normalized
records by measurement identity and reviewed all five browser and three backend metrics.
This includes normalized inventory elapsed time, which the driver’s raw retry detector
does not read successfully.

## Attribution and Next Check

The four affected pairs each retained 69–74 logical interactions per capture, with about
98% input coverage and p50 of 16 ms.
None reported a Long Task.
Those facts establish a repeated difference near the profiler’s observation threshold;
they do not identify whether queueing, handler work, or presentation caused it.
The independent host and unmodified probe rule out the added navigation diagnostic as
the sole explanation, but do not separate a product cost from a measurement effect.

Follow the event-level timing and same-wheel control proposed in
[experiment 133](exp-133-cli-0150-instrumented-release-comparison.md#attribution-and-next-check).
Preserve the current thresholds and both rounds while attributing the increase.
A subsequent product fix needs its own exact-candidate comparison; repeating a batch
until it passes is not evidence that the repeated miss was resolved.

Raw captures, the admission manifest, backend comparison, and host metadata are
preserved in artifact `15358000526`,
`cli-0150-exp-134-2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`, and in the repository’s
durable `.bench/` evidence directory.
The committed protocol, normalized ledger, and this record retain the public results
without copying machine paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
