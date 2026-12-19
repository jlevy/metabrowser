---
title: CLI 0.15.0 Instrumented Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-133
  title: CLI 0.15.0 Instrumented Release Comparison
  date: "2026-11-30"
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-6135c6fa, corpus shape 2
    corpus_files: 259320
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
    candidate: "Installed CLI 0.15.0.dev82+2a1cb33 wheel, 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1"
    bytecode: cached
    protocol:
      path: exp-133-protocol.txt
      sha256: 586bccb8f25bcedc64f87e913b9a0e2909ffc0c0af8737928446a57487eead9e
    record: "../results/runs.jsonl labels exp-133-cli-0150-2a1cb338a9a5-v0140 and exp-133-cli-0150-2a1cb338a9a5-candidate"
  results:
    - metric: browser_ttfb_ms
      control_median: 18
      candidate_median: 10
      control_range: [15,22]
      candidate_range: [8,22]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 80
      candidate_median: 84
      control_range: [80,96]
      candidate_range: [72,96]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 161
      candidate_median: 154
      control_range: [141,167]
      candidate_range: [138,159]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16,32]
      candidate_range: [16,32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 16414
      candidate_median: 16625
      control_range: [16064,16790]
      candidate_range: [16323,16684]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 11
      candidate_median: 11
      control_range: [10,50]
      candidate_range: [11,12]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 1731
      candidate_median: 1725
      control_range: [1719,1736]
      candidate_range: [1722,1744]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 8622
      candidate_median: 8684
      control_range: [8612,8678]
      candidate_range: [8618,8801]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_interaction_p95_ms
    commit: 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1
    reason: >-
      Candidate hard budgets and backend equivalence passed. Interaction p95 crossed
      the rough-cut relative tolerance in two matched pairs, so the release remains
      blocked pending attribution or a fix. First-byte time did not cross the tolerance
      in this round; this does not establish the cause of the earlier first-byte misses.
---
# CLI 0.15.0 Instrumented Release Comparison

The candidate passed every hard budget and preserved ordered rows and tallies, but
interaction p95 crossed the rough-cut 1.3× tolerance in two matched pairs.
That repeated result blocks the release under the
[release comparison rules](../README.md#comparing-a-candidate-with-the-previous-release).
A successful workflow exit does not clear the paired relative gate.

## Provenance and Method

[Hosted run 46376113377](https://github.com/jlevy/metabrowser/actions/runs/46376113377)
measured the exact candidate `2a1cb338a9a53d22846932d7b0fdc00b3cf813b1` against
published 0.14.0 on 2026-11-30 UTC. The release-comparison job succeeded.
Its separate full-verification job is not part of this timing verdict.
The [immutable protocol](exp-133-protocol.txt) is the exact workflow from driver commit
`c434a69d51efe72677c6efaec8cd8918f633789a`, committed before measurement.

The installed control wheel SHA-256 was
`b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`; the candidate was
`487cb5ea08ef920186eaef0fc0239ee4c7d72b5dad1d849d759da6c0459b7e6e`. The backend
comparison used each wheel’s locked environment.
Browser comparisons switched the installed wheel in one environment constrained by the
candidate’s lock, with compiled bytecode, a fresh server and port for each capture, and
trusted input throughout inventory loading.
The driver checked HTTP readiness before navigation for both builds.

The public corpus fingerprint was
`fd29a9458d4a3fb8e3a91c7559bd9ffb0dca35e11bf1cdff9d3cce84312ab919`. Its measured
inventory contains 259,320 files and 13,180 directories.
This corpus differs from experiments 130–132; compare builds within this round rather
than treating their absolute timings as a continuous series.

As in [experiment 132](exp-132-cli-0141-navigation-timing-diagnosis.md), a temporary
probe retained Navigation Timing and Server-Timing in raw captures without modifying
either wheel. Only this diagnostic field was removed before standard recording.
The independent comparison in
[experiment 134](exp-134-cli-0150-independent-release-comparison.md) uses the unmodified
probe on a separate runner.

## Admission and Paired Results

The first control capture was refused because trusted input covered less than the
required portion of loading.
Its admitted candidate remains unpaired.
Pairs 2–6 supplied five complete pairs, in alternating order.
All 11 admitted records are retained verbatim: five control and six candidate.
Every candidate passed the hard budgets; the unpaired candidate participates only in the
generated per-label summary, not in the matched statistics below.
The backend comparison used five runs per build and reported zero row and tally
differences.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 18 (15–22) | 10 (8–22) | 0/5 |
| First contentful paint | 80 (80–96) | 84 (72–96) | 0/5 |
| Browser first row | 161 (141–167) | 154 (138–159) | 0/5 |
| Browser interaction p95 | 16 (16–32) | 32 (16–32) | 2/5 |
| Browser inventory elapsed | 16,414 (16,064–16,790) | 16,625 (16,323–16,684) | 0/5 |
| Backend first row | 11 (10–50) | 11 (11–12) | 0/5 |
| Backend time to serve | 1,731 (1,719–1,736) | 1,725 (1,722–1,744) | 0/5 |
| Backend inventory elapsed | 8,622 (8,612–8,678) | 8,684 (8,618–8,801) | 0/5 |

| Pair | Capture order | Interaction p95, control → candidate | Ratio |
| --- | --- | ---: | ---: |
| 2 | Candidate, control | 32 → 32 ms | 1.00× |
| 3 | Control, candidate | 16 → 32 ms | 2.00× |
| 4 | Candidate, control | 16 → 16 ms | 1.00× |
| 5 | Control, candidate | 24 → 16 ms | 0.67× |
| 6 | Candidate, control | 16 → 32 ms | 2.00× |

Because two pairs crossed, the protocol correctly did not request a single-pair retry.
Normalized records were joined to the capture manifest by measurement identity to review
all five browser metrics, including inventory elapsed time, and all three backend
metrics. The driver’s retry detector reads raw captures, which do not carry normalized
inventory elapsed time; its exit status alone cannot judge that metric.
No inventory pair crossed when reviewed from the normalized ledger.

## Attribution and Next Check

The two affected pairs retained 62–64 logical interactions per capture, covered about
98% of the loading window, and reported no Long Tasks or Long Animation Frames.
Their interaction medians were all 16 ms.
The profiler observes events at a 16 ms threshold and exports duration percentiles, but
these artifacts do not retain each event’s input queue, handler, and presentation
intervals. The absence of a Long Task does not explain a 16 ms increase in p95.

The next discriminating check is an exact-wheel comparison that additionally retains
each Event Timing entry’s start time, processing start, processing end, duration, and
interaction identity, alongside a browser trace of task and frame timing.
Separate input queueing, handler execution, and presentation delay before changing
product code or the threshold.
A same-wheel paired control can test whether the measurement setup alone produces these
low-latency percentile crossings.
It cannot retroactively turn this round into a pass.

The first-byte relative miss from
[experiment 130](exp-130-cli-0141-release-comparison.md) and
[experiment 131](exp-131-cli-0141-release-timing-repeat.md) did not recur here.
Its earlier cause remains unresolved; this round measures a newer product and corpus.

Raw captures, the admission manifest, backend results, and host metadata are preserved
in artifact `15356793625`, `cli-0150-exp-133-2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`,
and in the repository’s durable `.bench/` evidence directory.
The committed protocol, normalized ledger, and this record preserve the public evidence
without copying machine paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
