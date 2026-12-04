---
title: CLI 0.16.0 Independent Installed Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-145
  title: CLI 0.16.0 Independent Installed Release Comparison
  date: '2026-12-03'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-5cfd72bc, corpus shape 2
    corpus_files: 260960
    corpus_dirs: 13180
    host_cpu: AMD EPYC 9V45 96-Core Processor, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261122.23.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.36 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 6
    interleaved: true
    control: Installed published CLI 0.15.0, 32575b57390ddebaa082075b5107aa966fba7f55
    candidate: Installed CLI 0.16.0.dev161+541f4dd, 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7
    bytecode: cached
    protocol:
      path: exp-145-protocol.txt
      sha256: 3eabdb6c3919c04ca8c7812c7e1c9963ef4eca7519d4fa924ac0b8fc60c32e68
    record: ../results/runs.jsonl labels exp-145-cli-0160-541f4ddb73fc-v0150 and exp-145-cli-0160-541f4ddb73fc-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 11.0
    candidate_median: 11.0
    control_range:
    - 9
    - 14
    candidate_range:
    - 8
    - 13
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 74.0
    candidate_median: 72.0
    control_range:
    - 64
    - 80
    candidate_range:
    - 60
    - 84
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 110.5
    candidate_median: 113.5
    control_range:
    - 91
    - 118
    candidate_range:
    - 93
    - 125
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 28.0
    candidate_median: 16.0
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 13845.5
    candidate_median: 13929.0
    control_range:
    - 13152
    - 14332
    candidate_range:
    - 13047
    - 14591
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 2755.0
    candidate_median: 2725.0
    control_range:
    - 2708.0
    - 2822.0
    candidate_range:
    - 2700.0
    - 2839.0
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 11.0
    candidate_median: 11.0
    control_range:
    - 10.0
    - 26.0
    candidate_range:
    - 10.0
    - 11.0
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 7072.0
    candidate_median: 7026.0
    control_range:
    - 7018.0
    - 7211.0
    candidate_range:
    - 6992.0
    - 7223.0
    overlapping: true
  - metric: backend_tally_overlap_tally_ms
    control_median: 640.2
    candidate_median: 635.5
    control_range:
    - 631.3
    - 651.4
    candidate_range:
    - 627.8
    - 676.0
    overlapping: true
  verdict:
    decision: accepted
    primary_metric: browser_interaction_p95_ms
    commit: 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7
    reason: 'This independent whole-release comparison passes its registered gate. Interaction p95 stayed
      within tolerance, and one first-byte crossing cleared its same-order retry. All admitted captures
      passed hard budgets, and five backend pairs matched ordered rows and tallies. The cause of
      experiment 143’s p95 crossings and the final release disposition remain open.'
---
# CLI 0.16.0 Independent Installed Release Comparison

The candidate passes this independent comparison’s registered 1.3× rough-cut gate.
Interaction p95 matched or improved on the paired control across all six complete
browser pairs. One first-byte crossing cleared its prescribed same-order retry.
All 13 admitted captures passed the hard budgets, and the five stock backend comparisons
reported identical ordered rows and tallies.
[Experiment 143](exp-143-cli-0160-installed-release-comparison.md) remains unresolved
and [experiment 144](exp-144-cli-0160-interaction-endpoint-diagnosis.md) remains
diagnostic. The source of experiment 143’s crossings remains open.

## Method

The single
[hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/47023777184/job/143971612382)
ran the [preregistered protocol](exp-145-protocol.txt) at diagnostic commit
`6a6a866c5844155cf84f40a9e8c3a88ee57387a3`. It was prompted by experiment 144’s two A/B
p95 ties and its reproduction of a 16 to 32 ms p95 change between identical candidate
installations. The driver retained experiment 143’s ordinary, untraced capture and
paired-decision machinery from `5cba6fb0bb2e6643c0f50eb7d1edca12393b1558`, with the
original budgets and timing instrumentation.

The published 0.15.0 control was source `32575b57390ddebaa082075b5107aa966fba7f55`,
wheel SHA-256 `917f477a04feb03379ec100d89f0227a78e1aaef2d6f79913291925a7cc491c2`. The
candidate was source `541f4ddb73fc014fc868f09ecffc21ec10d5b3e7`, version
`0.16.0.dev161+541f4dd`, wheel SHA-256
`8356bfc8d5f851df6b400ba99095afce2da935b7ba279a5275a2627eeea20575`. Both exact wheel
guards passed before capture.
Both ran as installed console scripts with compiled bytecode and their own checked
dependency environments.
KPress differs from 0.3.11 to 0.3.12 and SoftSchema from 0.10.0 to 0.11.0. The ordinary
comparator’s refusal, `external conditions do not share one runtime environment`, is
retained. The frozen pair analyzer compares the two complete installations, including
their dependency changes.

The four-vCPU AMD EPYC 9V45 runner differs from experiment 143’s Intel runner and
experiment 144’s AMD EPYC 7763 runner.
The Ubuntu image was `20261122.23.1`, with CPython 3.13.14, Chrome 158.0.8127.36, Node
24.18.0 and uv 0.11.26, matching experiment 143’s recorded tool versions.
The fresh stock project-10 inventory contained 260,960 visible files and 13,180
directories, shape 2, with fingerprint
`144edca3c3cf848f06c3e00d461512f37e3db91a51e89a476bf2e9e0d0c22f24`. Each headed Xvfb
capture used 1600 × 1040, a fresh server, port and browser profile after the initial
warm-up traversal. Compare each campaign’s timings within its own host and corpus.

## Paired Results

The table shows median and range in milliseconds across complete pairs only.
The final column counts candidate observations strictly above 1.3 times their adjacent
control, following the frozen analyzer.
Browser pairs 2–6 supplied the five original pairs and pair 7 the one prescribed retry.
The five backend pairs alternated executable order.

| Metric | Published 0.15.0, ms | Candidate, ms | Pairs Above 1.3× |
| --- | ---: | ---: | ---: |
| First byte | 11 (9–14) | 11 (8–13) | 1/6 |
| First contentful paint | 74 (64–80) | 72 (60–84) | 0/6 |
| First directory row | 110.5 (91–118) | 113.5 (93–125) | 0/6 |
| Interaction p95 | 28 (16–32) | 16 (16–32) | 0/6 |
| Browser inventory | 13,845.5 (13,152–14,332) | 13,929 (13,047–14,591) | 0/6 |
| CLI spawn to serving | 2,755 (2,708–2,822) | 2,725 (2,700–2,839) | 0/5 |
| Backend first row | 11 (10–26) | 11 (10–11) | 0/5 |
| Backend inventory | 7,072 (7,018–7,211) | 7,026 (6,992–7,223) | 0/5 |
| Tally under concurrent reads | 640.2 (631.3–651.4) | 635.5 (627.8–676) | 0/5 |

Pair 1’s control missed the recorder’s 80% trusted-input coverage requirement and was
refused. Its raw attempt remains in the archive.
The admitted, unpaired candidate remains verbatim in the ledger and is excluded from the
paired summaries. Pair 3’s first byte rose from 9 to 12 ms (1.333×); its control-first
retry, pair 7, cleared at 11 to 8 ms (0.727×). Pair 6’s first-byte values, 10 to 13 ms,
are exactly at the 1.3× boundary.
Every other browser deciding metric stayed within tolerance.

| Complete Pair | First Role | Control → Candidate Interaction p95, ms |
| --- | --- | ---: |
| 2 | Candidate | 16 → 16 |
| 3 | Control | 16 → 16 |
| 4 | Candidate | 32 → 16 |
| 5 | Control | 24 → 16 |
| 6 | Candidate | 32 → 16 |
| 7, retry of 3 | Control | 32 → 32 |

The ranges overlap. These observations support hard-budget compliance and absence of a
repeatable wrong-way result in this rough cut, without a precise speedup claim.

## Absolute Budgets and Correctness

All 13 admitted normalized records passed independent revalidation of the validity and
hard-budget gates. Across both installations, the worst captured interaction was 48 ms
against the 200 ms gate, the largest inventory-delivery callback was 13 ms against 50
ms, and inventory-delivery work was at most 4% against 5%. The latest first directory
row was 125 ms against 350 ms.
The long-task, page exception, network, HTTP, catalog completeness, and delivery
attribution gates passed.
All remaining hard gates passed, including startup script transfer at its rounded 220 kB
ceiling. The exact limits are defined in
`explorations/performance-loop/performance-budgets.toml`.

All five stock backend reports were valid, with zero ordered-row or tally differences
and no missing required fields.
The candidate’s largest progress read under competing tally work was 32.3 ms, below the
stock validator’s 200 ms boundary.
All backend deciding metrics fell within 1.3×. The archive retains the stock equivalence
verdicts and timings.
The stock reports record equivalence after comparing the response bodies.

## Retained Evidence and Disposition

[Artifact 15680889196](https://github.com/jlevy/metabrowser/actions/runs/47023777184/artifacts/15680889196)
was verified against the service ZIP SHA-256
`776cfc1194e4a5b39febceba4e13a198bc522bd32b041b79b22a7b0d63f0b116` and all 104 member
hashes. Its protocol bytes match the preregistration, SHA-256
`3eabdb6c3919c04ca8c7812c7e1c9963ef4eca7519d4fa924ac0b8fc60c32e68`. The durable
repository-local archive is `.bench/cli-0160-release/exp-145/`. It preserves original
artifacts, logs, raw captures, normalized records, the refused attempt, the unmatched
admitted arm, pair and retry mappings, environment manifests, and independent integrity
and gate arithmetic.
The committed ledger appends all 13 admitted records verbatim.
The generated report summarizes all seven admitted candidate arms and six control arms.
The paired table above uses the six matched pairs.

This registered independent validation passes its own whole-release gate.
Experiment 143 retains its unresolved verdict for the repeated p95 crossing, and
experiment 144 retains its diagnostic status.
The cause of the earlier crossing remains open.
The release owner must account for all three records before approving the exact release
inputs.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
