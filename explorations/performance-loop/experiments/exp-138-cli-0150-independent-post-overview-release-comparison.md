---
title: CLI 0.15.0 Independent Post-Overview Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-138
  title: CLI 0.15.0 Independent Post-Overview Release Comparison
  date: '2026-11-30'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-6135c6fa, corpus shape 2
    corpus_files: 259320
    corpus_dirs: 13180
    host_cpu: AMD EPYC 7763, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 7
    interleaved: true
    control: Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3
    candidate: Installed CLI 0.15.0.dev86+996b8c1 wheel, 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    bytecode: cached
    protocol:
      path: exp-138-protocol.txt
      sha256: 41a8e0a0003e7966b5d66de080070022832108298c4a4b4ba2628875e071756f
    record: ../results/runs.jsonl labels exp-138-cli-0150-996b8c10b062-v0140 and exp-138-cli-0150-996b8c10b062-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 22
    candidate_median: 21
    control_range:
    - 14
    - 78
    candidate_range:
    - 14
    - 25
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 164
    candidate_median: 132
    control_range:
    - 108
    - 184
    candidate_range:
    - 124
    - 164
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 251
    candidate_median: 233
    control_range:
    - 195
    - 307
    candidate_range:
    - 218
    - 276
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 16
    candidate_median: 16
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 25040
    candidate_median: 25135
    control_range:
    - 24684
    - 26125
    candidate_range:
    - 24736
    - 25217
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 17
    candidate_median: 17
    control_range:
    - 16
    - 19
    candidate_range:
    - 16
    - 19
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 3633
    candidate_median: 3644
    control_range:
    - 3619
    - 3689
    candidate_range:
    - 3617
    - 3655
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 13554
    candidate_median: 13545
    control_range:
    - 13510
    - 13606
    candidate_range:
    - 13202
    - 13657
    overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_interaction_p95_ms
    commit: 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    reason: Candidate hard budgets and backend equivalence passed. The isolated first-byte and interaction crossings cleared on their own same-order retries, but the first-byte retry introduced another interaction crossing. Interaction p95 crossed twice despite equal medians and ranges; that release hold remains until explained or explicitly accepted. No event-phase or frame attribution is established.
---
# CLI 0.15.0 Independent Post-Overview Release Comparison

The independent standard probe retained two matched interaction crossings despite equal
16 ms medians and identical 16–32 ms ranges.
The original 16→32 ms miss cleared on its own same-order retry, but the first-byte retry
introduced a 16→24 ms miss.
Candidate hard budgets and backend equivalence passed; this interaction evidence
preserves the release hold under the
[comparison rules](../README.md#comparing-a-candidate-with-the-previous-release) until
explained or explicitly accepted.

## Provenance and Method

[Hosted comparison job 141748616021](https://github.com/jlevy/metabrowser/actions/runs/46389654604/job/141748616021)
completed successfully on 2026-11-30 UTC under exact driver
`f50f615812d7c10cfdae148d00dcc3e0747385b9`. The [protocol](exp-138-protocol.txt) is that
driver’s exact committed independent release-validation workflow, preserved without
rewriting.

Control was published `0.14.0`, source `b0c894fe71f927827b0a30ea9f366e3ad04f24d3`, wheel
SHA-256 `b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`. Candidate
was `0.15.0.dev86+996b8c1`, source `996b8c10b0627d6f9c9e6a03e1800900bec079c4`, wheel
SHA-256 `eb4e01ef0a25ac604c00cc330a5d76cb0e541fc6b7f188fcd7a3621c773abf00`. Both wheels
match [experiment 137](exp-137-cli-0150-post-overview-release-comparison.md) byte for
byte. Neither installed wheel was modified.
Backend runs used each build’s locked environment; browser captures switched wheels in
one environment constrained by the candidate’s lock, with compiled bytecode.

The public project-10 corpus had 259,320 inventory files, 13,180 directories, and
fingerprint `0c2a70ab8095c44eec082b2c953169221d91e027c9b9f5b7290f23e0401e5827`. This
independently built corpus and AMD EPYC 7763 runner differ from experiment 137. The
Azure Linux kernel `7.0.0-1020-azure`, Ubuntu image, headed Chrome, Node 24.18.0, and uv
0.11.26 were recorded.
Compare matched pairs within each round, rather than pooling absolute times across these
hosts and fingerprints.

Each capture used a fresh server and port, checked HTTP readiness before navigation, and
exercised trusted input during loading.
This runner passed the unmodified standard probe directly to the standard recorder.
It installed neither experiment 137’s navigation diagnostic nor an event-phase observer.
The interaction observations are the standard profiler’s rounded Event Timing
measurements, without the raw event phases or a browser frame trace needed for causal
attribution.

The driver requested five original complete pairs with alternating capture order.
It joined raw measurement identities to admitted normalized records, including inventory
elapsed time, and used the unchanged 1.3× rough-cut tolerance.
Each metric had at most one original crossing, so the two distinct source pairs received
one same-order retry each: 4→7 and 5→8. The protocol bounds replacement attempts for
refusals and retains the no-retry rule for repeated original crossings.

## Admission and Paired Results

Control capture 1 wrote raw output but exited with `ENOTEMPTY` while removing its Chrome
profile directory. The workflow marked it refused and never sent it to the recorder; it
was not a trusted-input coverage refusal.
Its admitted candidate remains unpaired and retained.
Pairs 2–6 provide the five original complete pairs, and pairs 7–8 provide the prescribed
retries.

All 15 admitted records remain verbatim: seven control and eight candidate.
Every admitted capture passed the hard budgets.
The generated per-label summary includes the unpaired candidate; the frontmatter and
paired tables below exclude it and summarize the seven complete pairs.
The backend used five pairs, passed validation, retained the same corpus, and reported
zero ordered-row and tally differences and no missing fields.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 22 (14–78) | 21 (14–25) | 1/7 |
| First contentful paint | 164 (108–184) | 132 (124–164) | 0/7 |
| Browser first row | 251 (195–307) | 233 (218–276) | 0/7 |
| Browser interaction p95 | 16 (16–32) | 16 (16–32) | 2/7 |
| Browser inventory elapsed | 25,040 (24,684–26,125) | 25,135 (24,736–25,217) | 0/7 |
| Backend first row | 17 (16–19) | 17 (16–19) | 0/5 |
| Backend time to serve | 3,633 (3,619–3,689) | 3,644 (3,617–3,655) | 0/5 |
| Backend inventory elapsed | 13,554 (13,510–13,606) | 13,545 (13,202–13,657) | 0/5 |

| Pair | Source and capture order | First byte, control → candidate | Interaction p95 | Inventory elapsed |
| --- | --- | ---: | ---: | ---: |
| 2 | Original; candidate, control | 21 → 18 ms | 32 → 16 ms | 26,125 → 25,135 ms |
| 3 | Original; control, candidate | 26 → 21 ms | 32 → 16 ms | 25,418 → 25,195 ms |
| 4 | Original; candidate, control | 14 → 25 ms | 32 → 24 ms | 24,684 → 24,889 ms |
| 5 | Original; control, candidate | 22 → 24 ms | 16 → 32 ms | 24,788 → 24,736 ms |
| 6 | Original; candidate, control | 78 → 18 ms | 16 → 16 ms | 25,096 → 24,862 ms |
| 7 | Retry of 4; candidate, control | 59 → 25 ms | 16 → 24 ms | 24,896 → 25,217 ms |
| 8 | Retry of 5; control, candidate | 20 → 14 ms | 16 → 16 ms | 25,040 → 25,141 ms |

The original first-byte crossing was 1.786× in pair 4; its own retry 7 was 0.424×. The
original interaction crossing was 2.00× in pair 5; its own retry 8 was 1.00×. Both
isolated originals therefore cleared on their own retries.
However, retry 7, requested for source pair 4’s first-byte result, introduced an
interaction crossing at 1.50×. It is a second interaction crossing, not a recurrence on
source pair 5’s own retry.

Counting crossings above the same 1.3× threshold in both directions, interaction had two
candidate increases (pairs 5 and 7) and three decreases (pairs 2, 3 and 4). First byte
had one increase (pair 4) and three decreases (pairs 6, 7 and 8).

Reverse-direction observations also remain.
Interaction p95 fell 32→16 ms in pairs 2 and 3, and 32→24 ms in pair 4; first byte fell
78→18 ms in pair 6 and 59→25 ms in pair 7. Neither those reversals nor equal interaction
medians and ranges erase the two matched increases.
The prescribed retry set ended after pair 8; no new retry was requested after seeing
pair 7’s interaction result.

## Interpretation and Release Hold

The retained retry review marks the original first-byte miss cleared and its hold false
for this round. It marks interaction’s hold true because the original 16→32 ms crossing
and new 16→24 ms retry crossing both remain evidence.
The other browser and backend metrics had no crossings.
Successful workflow and standard comparator exits do not override this paired review.

These independent standard-probe results establish variation in the rounded interaction
observation on the exact post-Overview candidate.
They do not establish frame quantization as the cause, identify the input queue, handler
or presentation stage, or demonstrate absence of a product regression.
This artifact has no navigation phase observer, raw event-phase reconstruction, or
compositor presentation evidence.
The existing diagnostic results in
[experiment 135](exp-135-cli-0150-same-wheel-interaction-control.md) and
[experiment 136](exp-136-cli-0150-interaction-phase-diagnosis.md) remain separate
evidence and do not supply the missing clocks for this runner.

Preserve this interaction hold and experiment 137’s first-byte hold together.
The first-byte own retry clearing here does not resolve experiment 137’s two crossings,
just as experiment 137’s interaction retry clearing does not resolve this round’s two
interaction crossings.
The exact candidate remains unresolved until the relevant differences are explained or
explicitly accepted with a recorded rationale.
No threshold waiver or release approval is granted by this record.

## Retained Evidence

Artifact `15364437889`, `cli-0150-exp-138-996b8c10b0627d6f9c9e6a03e1800900bec079c4`,
preserves the raw captures, refusal log, admission manifest, retry plan and
original-to-retry mapping, backend results, host metadata, and wheel hashes.
The verified service ZIP was 116,714 bytes with SHA-256
`585917d38f4912bb5c0d60e36e02a034249cd43a66e0ccbcc3dd0b4991ec87c5`.

The repository’s durable
`.bench/release-comparisons/v0.14.0-to-v0.15.0-996b8c10b0627d6f9c9e6a03e1800900bec079c4-exp138`
directory retains the original ZIP and archived metadata, plus locally added paired and
retry verification summaries.
Those added summaries are not part of the service ZIP digest.
The committed ledger appends all 15 admitted records byte for byte after experiment 137,
including the unpaired candidate, while preserving all prior bytes.
The exact protocol and this record retain public provenance without copying machine
paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
