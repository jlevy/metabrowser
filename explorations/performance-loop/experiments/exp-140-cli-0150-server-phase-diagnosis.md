---
title: CLI 0.15.0 First-Navigation Server Phase Diagnosis
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-140
  title: CLI 0.15.0 First-Navigation Server Phase Diagnosis
  date: '2026-11-30'
  hypotheses:
  - H57
  subject:
    corpus: Synthetic public project-10, tree-6135c6fa, corpus shape 2
    corpus_files: 259320
    corpus_dirs: 13180
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 AWS-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: Installed published CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3
    candidate: Installed CLI 0.15.0.dev86+996b8c1 wheel, 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    bytecode: cached
    protocol:
      path: exp-140-protocol.txt
      sha256: 6e1e7692c87d007bf135937ccc9633abaa2ca5cfbc1cf036a7d98ed0dac94547
    record: ../results/runs.jsonl labels exp-140-cli-0150-996b8c10b062-v0140 and exp-140-cli-0150-996b8c10b062-candidate
  observations:
  - phase: browser_navigation
    scenario: first-navigation-shell-phases
    condition: control
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 15
  - phase: browser_navigation
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 17
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 10.512288
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: srv_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 13.069302
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: request_task_cpu_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 4.073707
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: request_task_cpu_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 4.049139
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 1.495954
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: encode_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 1.411679
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: metadata_dispatch_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.078673
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: metadata_dispatch_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.263432
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: metadata_worker_wall_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.394612
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: metadata_worker_wall_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.741066
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: metadata_worker_cpu_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.392664
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: metadata_worker_cpu_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.557819
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: control
    metric: inventory_child_handoffs_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 3.771062
  - phase: navigation_api
    scenario: first-navigation-shell-phases
    condition: candidate
    metric: inventory_child_handoffs_ms
    unit: ms
    statistic: median
    sample_count: 5
    value: 0.071034
  annotations:
  - kind: finding
    text: A matched first-byte slowdown is reproduced; metadata-worker non-CPU time, pre-worker delay and inventory
      task handoffs occupy different slow samples.
  - kind: limitation
    text: Exact wheel bytes were preserved, but runtime instrumentation and five matched pairs do not establish
      release acceptance or an operating-system cause.
  verdict:
    decision: diagnostic
    primary_metric: ttfb_ms
    commit: 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    reason: An earlier-sized wrong-way first-byte difference is reproduced. Phase clocks localize waiting intervals
      without proving filesystem, lock, GIL or scheduler cause. Hard budgets and backend equivalence pass, but one
      matched first-byte relative crossing remains and this instrumented diagnostic supplies no release waiver.
---
# CLI 0.15.0 First-Navigation Server Phase Diagnosis

An earlier-sized first-byte slowdown is reproduced in one of five complete pairs: 16 →
26 ms, with middleware time increasing 12.124 → 21.894 ms.
The candidate metadata worker spent 16.766 ms elapsed but only 0.558 ms on CPU. Other
slow samples locate time before worker execution or between inventory tasks.
These observations narrow the investigation; they do not identify an operating-system
cause or clear the release hold.

## Provenance and Admission

[Run 46396942012](https://github.com/jlevy/metabrowser/actions/runs/46396942012)
completed successfully under driver `45ac91a00c645624131b00b332baec5b2bd6d2e9`. The
[protocol](exp-140-protocol.txt) is the exact `.github/workflows/cli-shell-phases.yml`
from that commit, preserved without rewriting its commands.

Control was published CLI 0.14.0, source `b0c894fe71f927827b0a30ea9f366e3ad04f24d3`,
wheel SHA-256 `b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`.
Candidate was `0.15.0.dev86+996b8c1`, source `996b8c10b0627d6f9c9e6a03e1800900bec079c4`,
wheel SHA-256 `eb4e01ef0a25ac604c00cc330a5d76cb0e541fc6b7f188fcd7a3621c773abf00`. The
workflow requires those exact hashes.
Both browser conditions used one environment constrained by the candidate’s lock, with
compiled bytecode and installed-wheel attestation.

The synthetic public project-10 corpus had 259,320 inventory-visible files and 13,180
directories. Its fingerprint was
`430a09c1b3b0277b010e5f81f1ec37ef2725c4c019d022874910710810b24d59`; the backend
comparison reports it unchanged.
The raw generator marker reports 387,062 files and 37,501 directories.
The host and browser are identified in the frontmatter; Node was 24.18.0 and uv was
0.11.26.

Control capture 1 was refused because trusted input did not span the required loading
window. Its raw browser and phase captures remain.
Candidate capture 1 was admitted and remains as an unmatched candidate.
The admitted ledger has 11 records: five control and six candidate.
Only complete pairs 2–6 enter the paired summaries below; no admitted or refused capture
was removed.

All admitted candidates passed the hard responsiveness and validity checks, and every
phase trace passed its capture checks.
Backend rows and tallies had zero differences and no validation errors.
Those outcomes are separate from the matched relative first-byte comparison.

## Instrumentation and Clock Boundaries

The startup hook recorded read-only observations in process memory and exported them
after each browser capture.
It patched runtime callables while leaving installed wheel files and the console
launcher unchanged. The browser recorder added passive Navigation Timing fields.
Consequently, matching wheel bytes do not make this an uninstrumented release
comparison.

The probe SHA-256 was
`32b6cfdd9a9033a2fa9ef2f565eef408bd0af48c6b2c56cfff57cad6c09cfd30`; the startup import
hook was `7b9696cba01a11b29ae1333b7ae920e7d2767847b6543e53ea3d8aeb549935d0`. Metadata
and inventory worker spans record dispatch, worker entry, worker exit, awaiting-task
resumption, and worker thread CPU. Coroutine-step clocks record the request and its
inventory child tasks’ CPU, excluding unrelated work while those tasks await.
Existing `srv` and `encode` timing is retained.

A dispatch-to-worker interval includes enqueue/context overhead and scheduling; it is
not a pure executor-queue measurement.
Worker elapsed time minus worker CPU leaves a non-CPU interval whose filesystem, lock,
GIL, or scheduler cause is unobserved.
Worker-exit-to-resumption includes completion delivery and event-loop scheduling.
Coordinator/provider spans contain other spans and must not be added together.

The independent analysis uses all five complete pairs, verifies nonce alignment and
timing-header rounding against the raw traces, and partitions wrapper wall time into
disjoint intervals.
Its analysis script was written after the results were available; the
partition is retrospective diagnostic analysis, not a preregistered acceptance test.
Task CPU includes instrumentation and excludes callback-only CPU. No task-level
operating-system trace or syscall profile was captured.

## Matched Results

Times are milliseconds.
First byte uses the recorder’s rounded navigation-to-response-start value; the retained
Navigation Timing fields provide the unrounded request-start and response-start values.

| Pair | First byte, control → candidate | Middleware, control → candidate | Middleware change | Request-task CPU, control → candidate |
| --- | ---: | ---: | ---: | ---: |
| 2 | 14 → 17 | 6.390 → 13.601 | +7.211 | 3.828 → 3.835 |
| 3 | 10 → 10 | 6.163 → 7.887 | +1.723 | 4.120 → 4.049 |
| 4 | 16 → 26 | 12.124 → 21.894 | +9.770 | 4.074 → 4.249 |
| 5 | 15 → 17 | 10.512 → 13.069 | +2.557 | 3.783 → 4.253 |
| 6 | 21 → 9 | 16.833 → 5.117 | -11.716 | 4.289 → 3.848 |

Matched medians were 15 → 17 ms first byte, 10.512 → 13.069 ms middleware, 4.074 → 4.049
ms request-task CPU, and 1.496 → 1.412 ms encoding.
Metadata-worker CPU medians were 0.393 → 0.558 ms; this smaller CPU difference does not
account for the largest elapsed-time differences.
Ranges overlap, and five pairs do not establish the significance or cause of the
distribution.

- **Pair 2, before worker execution.** Metadata dispatch-to-worker increased 0.058 →
  7.575 ms. Middleware increased 7.211 ms, while the browser interval outside middleware
  fell 5.210 → 1.299 ms.
  Thus the unrounded navigation-to-first-byte increase was only 3.400 ms.
  Metadata-worker CPU was 0.322 → 0.528 ms.

- **Pair 3, inventory resumption.** Rounded first byte stayed at 10 ms despite 1.723 ms
  more middleware time.
  The provider-completion-to-parent gap increased 0.013 → 0.958 ms, and the provider
  task’s suspended interval increased 0.260 → 1.746 ms.
  Outside-middleware time offset the server increase.

- **Pair 4, within the metadata worker.** First byte increased 16 → 26 ms; unrounded
  response start increased 15.700 → 26.100 ms.
  Metadata-worker elapsed time increased 0.337 → 16.766 ms, CPU 0.327 → 0.558 ms, and
  non-CPU time 0.009 → 16.208 ms.
  Candidate dispatch-to-worker was only 0.263 ms.
  Longer control-side resumption and child-task handoffs partly offset that worker
  delay, leaving 9.770 ms more middleware time.
  Encoding decreased 1.484 → 1.412 ms.

- **Pair 5, a smaller net increase.** Candidate metadata-worker non-CPU time was 6.319
  ms, compared with 0.003 ms for control.
  Inventory child-task handoffs were longer in control, 3.999 → 0.071 ms, offsetting
  much of that interval.
  Middleware increased 2.557 ms and rounded first byte increased 2 ms.

- **Pair 6, the reverse direction.** First byte fell 21 → 9 ms and middleware fell
  16.833 → 5.117 ms. Control inventory dispatch-to-worker, worker-to-task resumption, and
  inventory child-task handoffs consumed 4.310, 1.862, and 4.091 ms respectively;
  candidate values were 0.051, 0.059, and 0.056 ms.
  These intervals describe distinct parts of the recorded timeline, not a single queue.

The instrumentation wrapper and middleware timer have different boundaries.
Candidate 6 had a 1.312 ms wrapper-minus-middleware interval, compared with 0.028 ms in
its control. The raw clocks and disjoint wrapper partition retain this difference; the
analysis does not force nested intervals or mismatched clocks to sum to `srv`.

## Technical and Release Meaning

Earlier first-byte directions are reproduced in scale.
In experiment 137, pair 2 was 13 → 18 ms and its same-order retry was 10 → 9 ms; an
independent extra pair was 8 → 14 ms, and another pair reversed 23 → 11 ms.
[Experiment 136](exp-136-cli-0150-interaction-phase-diagnosis.md) recorded increases of
8 → 23 ms and 9 → 27 ms.
[Experiment 135](exp-135-cli-0150-same-wheel-interaction-control.md) recorded both
directions with identical wheels.
Those older captures provide navigation and middleware envelopes, so this round cannot
retrospectively assign their individual waits.

This round establishes that the large observed interval can lie before worker execution,
within a worker without corresponding CPU, or between inventory tasks.
It does not establish that the candidate source change caused the distribution, nor that
the difference is harmless noise.
A dedicated executor is a falsifiable intervention for pre-worker waiting; these traces
do not prove it removes worker-internal non-CPU time or parent/child resumption gaps.

A separate full `make verify` on exact merged product
`996b8c10b0627d6f9c9e6a03e1800900bec079c4` passed in
[run 46389654602, job 141748615909](https://github.com/jlevy/metabrowser/actions/runs/46389654602/job/141748615909).
Its [post-merge main CI](https://github.com/jlevy/metabrowser/actions/runs/46389551806)
also passed. Those full checks are distinct from experiment 140’s successful diagnostic
workflow and its observed hard-budget/backend passes.

Pair 4 remains a matched relative first-byte crossing in this instrumented diagnostic,
without a same-order clearing retry in this series.
Preserve the unresolved significance and attribution.
The final product still needs the ordinary
[publishing gate](../../../docs/dev-publishing.md); no release waiver follows from this
record.

## Retained Evidence

Artifact `15369531832`, `cli-0150-exp-140-996b8c10b0627d6f9c9e6a03e1800900bec079c4`, has
ZIP SHA-256 `3c6eeb57dba77dafd8f211c4311e86b5c3dce85cb2aa9dc64e67654971d5ec1f`. All 102
original extracted artifact members were verified byte-identical to the ZIP. The durable
local release-comparison archive retains all 12 raw browser/phase attempts, 11 admitted
rows, the capture manifest, host/build metadata, backend results, and derived analysis.
Public records use portable labels and hashes rather than machine paths.

The retrospective analysis is retained alongside that artifact with these hashes:

| Analysis artifact | SHA-256 |
| --- | --- |
| `independent-phase-analysis.py` | `7526b3a5609a6cd8bcfd9996ec96d881edf71ad83df44e0da80a01968ceacc39` |
| `independent-phase-analysis.json` | `1a48ea0bccb6eaa3a65e4f7ff3adda410b7995cdc93ebfe1148f324eb50ca60b` |
| `independent-phase-analysis.txt` | `2156a915205ca7fbe5f4c078936605169e1d4c7d64b9ec0bd9580705c2341586` |

The admitted-ledger append payload is a byte-for-byte copy of the original artifact’s
ledger. It includes the unmatched candidate and excludes the refused control, preserving
the recorder’s admission decisions.
Paired statistics remain restricted to pairs 2–6.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
