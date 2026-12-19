---
title: CLI 0.16.0 Interaction Endpoint Diagnosis
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-144
  title: CLI 0.16.0 Interaction Endpoint Diagnosis
  date: '2026-12-03'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-5314bfca, shape 2
    corpus_files: 260960
    corpus_dirs: 13180
    host_cpu: AMD EPYC 7763, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, Linux 7.0.0-1020-azure
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    interleaved: true
    control: Installed published CLI 0.15.0 in its locked dependency set
    candidate: Installed CLI 0.16.0.dev161+541f4dd in its locked dependency set
    bytecode: cached
    protocol:
      path: exp-144-protocol.txt
      sha256: e375a325b5007e325852ebe28ae3a22c0800c14ab89007fb0c9a44e9d441842d
    record: ../results/runs.jsonl experiment exp-144
  observations:
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: control
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: minimum
    sample_count: 2
    value: 30.894
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: control
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: maximum
    sample_count: 2
    value: 30.925
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: minimum
    sample_count: 2
    value: 29.467
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: maximum
    sample_count: 2
    value: 32.394
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate-a
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: minimum
    sample_count: 2
    value: 17.126
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate-a
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: maximum
    sample_count: 2
    value: 29.437
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate-b
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: minimum
    sample_count: 2
    value: 28.449
  - phase: browser_rendering
    scenario: startup-sentinel
    condition: candidate-b
    metric: exact_interaction_p95_ms
    unit: ms
    statistic: maximum
    sample_count: 2
    value: 30.898
  verdict:
    decision: diagnostic
    primary_metric: interaction_p95_ms
    commit: 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7
    reason: Both complete release-versus-candidate pairs tied at 32 ms rounded interaction p95. The exact
      direction reversed with run order. Identical candidate installations produced a 16 to 32 ms rounded
      change. These traced runs identify variation after handling but cannot assign the untraced experiment
      143 crossings to a cause.
---
# CLI 0.16.0 Interaction Endpoint Diagnosis

[Experiment 143](exp-143-cli-0160-installed-release-comparison.md) measured a 16 to 32
ms rise in startup interaction p95 twice, with the candidate first both times.
This trace campaign tested both run orders and repeated the same workload with identical
candidate installations.
Both complete release-versus-candidate pairs tied at 32 ms rounded p95. Comparing the
candidate with itself also produced a 16 to 32 ms change.
The unrounded durations varied too, principally after input handling in that same-wheel
pair.

## Conditions and admission

[The hosted job](https://github.com/jlevy/metabrowser/actions/runs/47020390652/job/143960300044)
followed the [registered protocol](exp-144-protocol.txt) in
[driver `c68f81865`](https://github.com/jlevy/metabrowser/tree/c68f81865fbc6f3a49e6c58b27a11932cae2edcd/.github/release-diagnostics/interaction-endpoints).
It verified both experiment 143 wheel digests before collecting any trace.
The control was source `32575b57390ddebaa082075b5107aa966fba7f55`, wheel SHA-256
`917f477a04feb03379ec100d89f0227a78e1aaef2d6f79913291925a7cc491c2`. The candidate was
source `541f4ddb73fc014fc868f09ecffc21ec10d5b3e7`, wheel SHA-256
`8356bfc8d5f851df6b400ba99095afce2da935b7ba279a5275a2627eeea20575`. Each used its own
locked runtime. Both same-wheel roles used the same candidate executable and dependency
environment.

The four-vCPU AMD runner differs from experiment 143’s Intel runner.
The fresh project-10 corpus had the same 260,960 inventory files and 13,180 directories,
with fingerprint `d50fb81bab815358638170d1bb86d70bf4caa14ec906b01dd3f98f2d7c69dbb5`. A
fresh server, port and browser profile were used for each arm after the initial warm-up
traversal.
Both campaigns used the same Chrome version, viewport and trusted-input pulse.
Tracing and the extra observer can change scheduling.
Interpret absolute durations within each campaign’s host and instrumentation.

The recorder retained all ten captures.
The first control produced its first directory row at 652 ms, exceeding the 350 ms hard
budget. That pair was refused even though both timing records and sidecars exist.
It was replaced once in the same order per protocol.
The remaining nine recorded captures passed the hard budgets, including all eight arms
in the four complete pairs.

## Matched measurements

Within each A/B pair the columns show the published release then the candidate.
For A/A they show candidate-a then candidate-b. Chronological order is shown separately.
All times are milliseconds.

| Block | Mode | First role | Rounded p95 | Exact p90 | Exact p95 | First byte |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | A/B | Control | 32 → 32 | 16.378 → 30.925 | 30.925 → 32.394 | 15 → 70 |
| 2 | A/B | Candidate | 32 → 32 | 28.180 → 15.660 | 30.894 → 29.467 | 47 → 16 |
| 1 | A/A | A | 16 → 32 | 15.900 → 15.591 | 17.126 → 28.449 | 53 → 33 |
| 2 | A/A | B | 32 → 32 | 16.065 → 18.954 | 29.437 → 30.898 | 14 → 55 |

The two A/B exact p95 ratios were 1.048 and 0.954. The larger A/B p90 belonged to the
second chronological arm in both blocks.
In block 1 the identical candidate arms differed by 1.661× on exact p95. The same-wheel
p95 stages there went from 1.169 ms waiting for dispatch, 0.145 ms handling and 15.812
ms after handling to 1.256, 0.052 and 27.141 ms.
These measurements locate the extra time for those two ranked gestures.

## Native intervals

Each row describes the gesture ranked at the capture’s exact p95. It is the longest
contributing event in that gesture.
The three stage durations partition the native Event Timing interval through the
browser-reported endpoint.
The last columns describe the standard long-animation-frame observer over the entire
capture.

| Complete capture, in chronological order | Input wait | Handling | After handling | Exact p95 | Long frames | Longest frame, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `b1-ab-control-attempt2` | 19.542 | 0.183 | 11.200 | 30.925 | 2 | 82 |
| `b1-ab-candidate-attempt2` | 0.914 | 0.051 | 31.429 | 32.394 | 2 | 62 |
| `b1-aa-candidate-a-attempt1` | 1.169 | 0.145 | 15.812 | 17.126 | 1 | 54 |
| `b1-aa-candidate-b-attempt1` | 1.256 | 0.052 | 27.141 | 28.449 | 1 | 56 |
| `b2-aa-candidate-b-attempt1` | 0.135 | 0.025 | 30.738 | 30.898 | 1 | 56 |
| `b2-aa-candidate-a-attempt1` | 0.123 | 0.039 | 29.275 | 29.437 | 1 | 83 |
| `b2-ab-candidate-attempt1` | 0.737 | 0.044 | 28.686 | 29.467 | 2 | 87 |
| `b2-ab-control-attempt1` | 0.103 | 0.024 | 30.767 | 30.894 | 2 | 60 |

The A/B candidate’s selected p95 gestures overlapped existing catalog-change callbacks
for 0.421 and 0.363 ms respectively.
Their corresponding post-handling intervals were 31.429 and 28.686 ms.
The selected candidate intervals contained zero index-progress responses.
Among all 17 above-16-ms gestures in each side’s complete A/B captures, eight candidate
gestures and six control gestures overlapped an inventory callback after input handling.
Presentation feedback marks the browser timing endpoint.
Time after processing can include browser and application work.
Physical scanout remains unmeasured.

The folder Overview’s settled dimensions were 1290 × 918 CSS pixels with a 16-pixel root
font in all ten captures.
The Overview contained zero links, file marks and wrapped icons.
The settled page had zero mounted table-of-contents elements.
The snapshot measures the Overview’s own width after the timing window.

## Replay and limitations

The [offline replay](exp-144-offline-replay.txt) joins trusted observer entries to the
exact top frame, sentinel node, interaction ID, event type, processing start and native
timing endpoint. It verifies the synchronous snapshot boundary, Chrome’s
eight-millisecond rounding, and the shipped profiler’s interaction count, p50, p95 and
maximum. The same replay reproduced all ten historical group counts, rounded p95s and
exact p95s in [experiment 142](exp-142-cli-0150-interaction-endpoint-diagnosis.md).

One block 2 candidate pointer-down event lasting 44.702 ms had a typed processing-end
marker 92 microseconds earlier than its Event Timing data field.
The replay flags the disagreement and retains the verified start and endpoint duration.
Stage attribution excludes that event.
Each selected exact p90 and p95 event in the four complete pairs passed the independent
processing-end check.
Two events in the initially refused control used fallback endpoints.
Every event in the four complete pairs had explicit browser presentation feedback.

The uninstrumented release comparison remains the acceptance evidence.
The two A/B p95 ratios point in opposite directions, and one same-wheel pair spans both
observed timing bands.
The reason for experiment 143’s two crossings remains open.

## Evidence

[Artifact 15680470391](https://github.com/jlevy/metabrowser/actions/runs/47020390652/artifacts/15680470391)
was verified against all 78 member hashes and the service ZIP SHA-256
`8e6e0549ad1d40920f30fc2253ffb2de2bfd1498b2937275f8bab6a4ca22269d`. The repository-local
archive at `.bench/cli-0160-release/exp-144/actions/47020390652/` retains the original
ZIP, log archive and the per-event replay, including unrounded p90 and p95 with their
frame and callback overlaps.
The offline replay source hash is
`4c8b43af7087129db2924878a9df08412e3ac51970ad66c6abe18b44f0e2b5a1`. The committed ledger
appends all ten normalized records verbatim, including both arms of the first, refused
pair.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
