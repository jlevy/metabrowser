---
title: CLI 0.15.0 Post-Overview Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-137
  title: CLI 0.15.0 Post-Overview Release Comparison
  date: '2026-11-30'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-6135c6fa, corpus shape 2
    corpus_files: 259320
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V45, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 8
    interleaved: true
    control: Installed CLI 0.14.0 wheel, b0c894fe71f927827b0a30ea9f366e3ad04f24d3
    candidate: Installed CLI 0.15.0.dev86+996b8c1 wheel, 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    bytecode: cached
    protocol:
      path: exp-137-protocol.txt
      sha256: 89c8516828d179f21d1dc9c6fe49abc6b319f5556230f1e2b9278d2d83505638
    record: ../results/runs.jsonl labels exp-137-cli-0150-996b8c10b062-v0140 and exp-137-cli-0150-996b8c10b062-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 11.5
    candidate_median: 12
    control_range:
    - 8
    - 29
    candidate_range:
    - 8
    - 18
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 84
    candidate_median: 78
    control_range:
    - 68
    - 428
    candidate_range:
    - 68
    - 88
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 120
    candidate_median: 120
    control_range:
    - 97
    - 579
    candidate_range:
    - 99
    - 132
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 32
    candidate_median: 20
    control_range:
    - 16
    - 64
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 14559.5
    candidate_median: 15131
    control_range:
    - 10903
    - 16764
    candidate_range:
    - 14482
    - 15784
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 12
    candidate_median: 12
    control_range:
    - 12
    - 12
    candidate_range:
    - 11
    - 12
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 2996
    candidate_median: 2999
    control_range:
    - 2903
    - 3065
    candidate_range:
    - 2977
    - 3110
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 7520
    candidate_median: 7538
    control_range:
    - 7388
    - 7671
    candidate_range:
    - 7411
    - 7700
    overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    reason: Candidate hard budgets and backend equivalence passed. Isolated walk, interaction and first-byte crossings cleared on their own same-order retries, but a different retry introduced a second first-byte crossing. Both first-byte crossings remain evidence, and the release hold remains until explained or explicitly accepted. No causal attribution or threshold waiver is established.
---
# CLI 0.15.0 Post-Overview Release Comparison

The exact post-Overview candidate passed its hard budgets and backend equivalence
checks. Its isolated walk and interaction misses cleared on their prescribed same-order
retries. First-byte time remains unresolved: the original 13→18 ms miss cleared on its
own retry, but another source pair’s retry crossed at 8→14 ms.
Preserve both crossings and the release hold under the
[comparison rules](../README.md#comparing-a-candidate-with-the-previous-release) until
the difference is explained or explicitly accepted.

## Provenance and Method

[Hosted comparison job 141748616186](https://github.com/jlevy/metabrowser/actions/runs/46389654602/job/141748616186)
completed successfully on 2026-11-30 UTC under exact driver
`f50f615812d7c10cfdae148d00dcc3e0747385b9`. The [protocol](exp-137-protocol.txt) is that
driver’s exact committed release-validation workflow, preserved without rewriting.
This records the comparison job, not a verdict on the separate verification job in the
same run.

Control was published `0.14.0`, source `b0c894fe71f927827b0a30ea9f366e3ad04f24d3`, wheel
SHA-256 `b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`. Candidate
was `0.15.0.dev86+996b8c1`, source `996b8c10b0627d6f9c9e6a03e1800900bec079c4`, wheel
SHA-256 `eb4e01ef0a25ac604c00cc330a5d76cb0e541fc6b7f188fcd7a3621c773abf00`. Neither
installed wheel was modified.
Backend runs used each build’s locked environment; browser captures switched wheels in
one environment constrained by the candidate’s lock, with compiled bytecode.

The public project-10 corpus had 259,320 inventory files, 13,180 directories, and
fingerprint `e450d0f567ed53419c472317bad85fd8a13e77a7822fd0548e339dc0ea767fcb`. The
Azure runner used Linux `7.0.0-1020-azure`, Node 24.18.0 and uv 0.11.26, with CPU,
image, and browser identified in the frontmatter.
Judge pairs within this corpus and host; do not pool absolute times with earlier rounds’
distinct fingerprints.

Each capture used a fresh server and port, checked HTTP readiness before navigation, and
exercised trusted input during loading.
As in experiment 133, the measurement-only probe retained Navigation Timing and
Server-Timing in raw evidence, then stripped the diagnostic addition before passing the
capture to the standard recorder.
The product and standard admission schema were unchanged.

The driver requested five original complete pairs, alternating capture order.
It joined raw measurement identities to admitted normalized records to include inventory
elapsed time, identified each metric’s isolated original crossing at the unchanged 1.3×
rough-cut tolerance, and retried each unique violating source pair once in the same
order.
Distinct metrics named original pairs 1, 2 and 5; retries 6, 7 and 8 retained that
mapping. The protocol bounds attempts to replace refused captures and preserves the
no-retry outcome if an original metric crosses repeatedly.
There were no refused captures here.

## Admission and Paired Results

All 16 captures were admitted verbatim, giving eight complete browser pairs: five
original and three retries.
Every candidate passed the hard budgets.
Control pair 1 remained admitted evidence despite its first-row hard-budget miss, 579 ms
against a 350 ms budget; its recorder exit status was 1. No capture was discarded or
relabeled to clear a result.
The backend used five pairs, passed validation, retained the same corpus, and reported
zero ordered-row or tally differences and no missing fields.

The frontmatter and table below summarize all eight browser pairs, including retries,
and all five backend pairs.
These overlapping distributions provide context; the release decision also retains each
matched crossing and its retry history.

| Metric | 0.14.0 median (range), ms | Candidate median (range), ms | Above 1.3× |
| --- | ---: | ---: | ---: |
| Browser first byte | 11.5 (8–29) | 12 (8–18) | 2/8 |
| First contentful paint | 84 (68–428) | 78 (68–88) | 0/8 |
| Browser first row | 120 (97–579) | 120 (99–132) | 0/8 |
| Browser interaction p95 | 32 (16–64) | 20 (16–32) | 1/8 |
| Browser inventory elapsed | 14,559.5 (10,903–16,764) | 15,131 (14,482–15,784) | 1/8 |
| Backend first row | 12 (12–12) | 12 (11–12) | 0/5 |
| Backend time to serve | 2,996 (2,903–3,065) | 2,999 (2,977–3,110) | 0/5 |
| Backend inventory elapsed | 7,520 (7,388–7,671) | 7,538 (7,411–7,700) | 0/5 |

| Pair | Source and capture order | First byte, control → candidate | Interaction p95 | Inventory elapsed |
| --- | --- | ---: | ---: | ---: |
| 1 | Original; control, candidate | 29 → 14 ms | 64 → 16 ms | 10,903 → 14,707 ms |
| 2 | Original; candidate, control | 13 → 18 ms | 32 → 32 ms | 14,114 → 14,482 ms |
| 3 | Original; control, candidate | 9 → 8 ms | 32 → 32 ms | 13,917 → 14,636 ms |
| 4 | Original; candidate, control | 9 → 8 ms | 16 → 16 ms | 15,272 → 15,246 ms |
| 5 | Original; control, candidate | 23 → 11 ms | 16 → 32 ms | 16,764 → 15,620 ms |
| 6 | Retry of 1; control, candidate | 16 → 13 ms | 32 → 16 ms | 15,081 → 15,604 ms |
| 7 | Retry of 2; candidate, control | 10 → 9 ms | 16 → 16 ms | 15,005 → 15,784 ms |
| 8 | Retry of 5; control, candidate | 8 → 14 ms | 32 → 24 ms | 14,050 → 15,016 ms |

Original walk pair 1 crossed at 1.349×; its own retry 6 was 1.035×. Original interaction
pair 5 crossed at 2.00×; its own retry 8 was 0.75×. The original first-byte crossing in
pair 2 was 1.385×; its own retry 7 was 0.90×. These own-retry outcomes clear the
isolated original misses under the protocol.
They do not erase the new first-byte crossing in retry 8, 1.75×, which came from source
pair 5 rather than source pair 2.

Counting crossings above the same 1.3× threshold in both directions, first byte had two
candidate increases (pairs 2 and 8) and two decreases (pairs 1 and 5). Interaction had
one increase (pair 5) and three decreases (pairs 1, 6 and 8).

The reverse-direction examples also remain: first byte fell 29→14 ms in pair 1 and 23→11
ms in pair 5; interaction p95 fell 64→16 ms in pair 1 and 32→24 ms in pair 8. This
variation is evidence about this round, not proof that no product regression exists.
No additional retry was requested after seeing the new crossing.

## First-Byte Attribution and Release Hold

The raw navigation clocks retain both first-byte crossings and the original crossing’s
own retry:

| Pair | First byte, control → candidate | Request start | Middleware wall time, `srv` | Encoding within middleware, `encode` |
| --- | ---: | ---: | ---: | ---: |
| 2 | 13 → 18 ms | 2.2 → 1.6 ms | 10.0 → 14.8 ms | 1.3 → 1.3 ms |
| 7, retry of 2 | 10 → 9 ms | 2.1 → 2.5 ms | 6.9 → 6.0 ms | 1.5 → 1.3 ms |
| 8, retry of 5 | 8 → 14 ms | 2.7 → 2.2 ms | 4.9 → 11.4 ms | 1.3 → 1.3 ms |

The added wait in the crossed pairs is largely within `srv`, outside its nested encoding
interval. Encoding stayed at 1.3 ms in both crossed pairs, and request-start timing did
not account for the increase.
These wall clocks do not separate middleware execution, filesystem waits, executor
queueing or scheduling.
They do not establish that the Overview change caused or resolved this separate timing
difference.

The retained paired review counts two first-byte crossings and marks that metric’s hold
true.
The retry review distinguishes the cleared original from the new crossing; it marks
the walk and interaction holds false for this round.
Successful workflow and standard comparator exits do not override this paired review.
The candidate remains unresolved until the repeated first-byte evidence is explained or
explicitly accepted with a recorded rationale.
This record grants no threshold waiver and makes no general frame-quantization claim.

[Experiments 133](exp-133-cli-0150-instrumented-release-comparison.md),
[134](exp-134-cli-0150-independent-release-comparison.md),
[135](exp-135-cli-0150-same-wheel-interaction-control.md), and
[136](exp-136-cli-0150-interaction-phase-diagnosis.md) remain intact.
This is the first hosted previous-release comparison of the exact post-Overview
candidate; its prescribed interaction retry cleared in this round.
It neither rewrites those earlier unresolved or diagnostic results nor substitutes for
an independent subsequent comparison.

## Retained Evidence

Artifact `15363997241`, `cli-0150-exp-137-996b8c10b0627d6f9c9e6a03e1800900bec079c4`,
preserves the hosted raw captures, admission manifest, retry plan and original-to-retry
mapping, backend results, host metadata, and installed-wheel hashes.
The downloaded service ZIP was 118,047 bytes with SHA-256
`a4e0ebb9e8086df76faa24159bb039f3b044e115aac5b2172de42e4b16a0082c`.

The repository’s durable
`.bench/release-comparisons/v0.14.0-to-v0.15.0-996b8c10b0627d6f9c9e6a03e1800900bec079c4-exp137`
directory retains that evidence and the locally added paired and retry verification
summaries. Those added summaries are not part of the service ZIP digest.
The committed ledger appends all 16 admitted records byte for byte, with prior records
unchanged; the exact protocol and this record retain the public provenance without
copying machine paths from raw captures.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
