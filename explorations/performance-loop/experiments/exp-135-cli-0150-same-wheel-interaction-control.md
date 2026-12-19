---
title: CLI 0.15.0 Same-Wheel Interaction Control
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-135
  title: CLI 0.15.0 Same-Wheel Interaction Control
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
    runs_per_condition: 6
    interleaved: true
    control: "Installed CLI 0.15.0.dev82+2a1cb33 wheel, candidate A"
    candidate: "The identical installed wheel, candidate B"
    bytecode: cached
    protocol:
      path: exp-135-protocol.txt
      sha256: b1613608f5de92030276b5549266e57e5e3493a8f6224e677f61dbc184d6347c
    record: "../results/runs.jsonl labels exp-135-cli-0150-2a1cb338a9a5-candidate-a and exp-135-cli-0150-2a1cb338a9a5-candidate-b"
  observations:
    - phase: browser_rendering
      scenario: same-wheel-startup
      condition: candidate-a
      metric: per_capture_interaction_p95_ms
      unit: ms
      statistic: median
      sample_count: 6
      value: 32
    - phase: browser_rendering
      scenario: same-wheel-startup
      condition: candidate-b
      metric: per_capture_interaction_p95_ms
      unit: ms
      statistic: median
      sample_count: 6
      value: 16
    - phase: browser_rendering
      scenario: same-wheel-startup
      condition: candidate-a
      metric: catalog_apply_total_ms
      unit: ms
      statistic: median
      sample_count: 6
      value: 570
    - phase: browser_rendering
      scenario: same-wheel-startup
      condition: candidate-b
      metric: catalog_apply_total_ms
      unit: ms
      statistic: median
      sample_count: 6
      value: 547.5
    - phase: browser_rendering
      scenario: same-wheel-startup
      condition: paired
      metric: reversed_twofold_interaction_pairs
      unit: count
      statistic: sample
      sample_count: 1
      value: 4
  verdict:
    decision: diagnostic
    primary_metric: browser_interaction_p95_ms
    commit: 2a1cb338a9a53d22846932d7b0fdc00b3cf813b1
    reason: >-
      Identical wheels produced four reversed twofold interaction-p95 differences and one reversed 1.33-fold difference. The standard backend and browser comparators refused identical builds, as designed. This diagnostic establishes same-code variation; it is not a release gate or a waiver.
---
# CLI 0.15.0 Same-Wheel Interaction Control

Identical wheels produced interaction p95 of 32→16 ms in four matched pairs, the reverse
of the release comparisons’ repeated misses.
This establishes variation without a product change; it does not explain its mechanism
or clear the release hold.
The standard comparison tools correctly refused to treat the two identical builds as a
release comparison.

## Provenance and Admission

[Run 46378221570](https://github.com/jlevy/metabrowser/actions/runs/46378221570), job
`141710735146`, measured both conditions from exact source
`2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`. Both installed wheels were
`0.15.0.dev82+2a1cb33` with SHA-256
`487cb5ea08ef920186eaef0fc0239ee4c7d72b5dad1d849d759da6c0459b7e6e`. The ledger’s labels
distinguish candidate A and candidate B; neither is 0.14.0. The
[protocol](exp-135-protocol.txt) preserves the exact workflow from preregistered driver
commit `35d2dd67a5e33434fda5113f2771a6a3658adee7`.

Both conditions used the same browser environment, fresh servers and ports, compiled
bytecode, and trusted input during loading.
The public project-10 corpus had 259,320 inventory files, 13,180 directories, and
fingerprint `b2cf4d269b1739db77eb78facde0a7ca381ec934782b559decf409f445b88f49`. The host
used the AWS Linux kernel, Node 24.18.0, and uv 0.11.26; its image and browser are
identified in the frontmatter.
The probe retained extra Navigation Timing fields and removed only those fields before
standard recording.

The first A capture was refused for insufficient trusted-input coverage; its admitted B
capture remains unpaired.
All 13 admitted records are retained verbatim: six A and seven B, each passing its
per-capture hard checks.
Pairs 2–6 provided the initial five pairs.
Pair 7 repeated pair 4’s order because of a single first-byte crossing.
The paired figures below include that retry; the generated per-label summary also
includes the unpaired B capture.

## Same-Wheel Differences

| Pair | Order | Interaction p95, A → B | B/A ratio |
| --- | --- | ---: | ---: |
| 2 | B, A | 32 → 16 ms | 0.50× |
| 3 | A, B | 32 → 16 ms | 0.50× |
| 4 | B, A | 32 → 16 ms | 0.50× |
| 5 | A, B | 16 → 16 ms | 1.00× |
| 6 | B, A | 32 → 16 ms | 0.50× |
| 7, retry of 4 | B, A | 32 → 24 ms | 0.75× |

No B-over-A interaction ratio exceeded 1.3×. In the reverse direction, four pairs were
2× and the retry was 1.33×. These differences span both capture orders, so first versus
second position alone is not an explanation.
The per-capture p95 median was 32 ms for A and 16 ms for B; this is not an improvement
claim because the code and wheel were identical.

The only B-over-A crossing among the five browser metrics was first byte in pair 4,
11→18 ms. Its same-order retry was 18→7 ms.
Inventory elapsed time was checked from normalized records, not from the raw capture
field that the protocol’s retry detector attempts to read.

Catalog processing totals overlapped.
For `knownFileCatalog:applyCatalogChange`, the median total was 570 ms for A versus
547.5 ms for B, with ranges 536–594 and 540–591 ms.
The maximum individual slice per capture ranged from 3–7 ms for A and 3–5 ms for B.
These aggregates do not identify which work preceded an individual delayed paint.

## Failed Job and Interpretation

The job failed with `backend_status=2` and `compare_status=1`. The backend tool reported
that both builds had the same version and produced no backend comparison.
The browser comparator refused conditions with the same artifact identity.
Both refusals preserve the tools’ intended release semantics; they are not backend
equivalence failures, but neither is there a backend equivalence result.
The candidate hard-failure flag was zero.

The interaction differences occurred with the same bytes, so a twofold ratio near these
short durations is not sufficient on its own to attribute a product regression.
It does not follow that the release comparisons’ misses are harmless or explained.
Keep [experiment 133](exp-133-cli-0150-instrumented-release-comparison.md) and
[experiment 134](exp-134-cli-0150-independent-release-comparison.md) unchanged, and use
[experiment 136](exp-136-cli-0150-interaction-phase-diagnosis.md) to separate event
queueing, handling, and the remaining interval.
No threshold or release verdict changes on this evidence.

Artifact `15357388952`, `cli-0150-exp-135-2a1cb338a9a53d22846932d7b0fdc00b3cf813b1`,
preserves the raw captures, manifest, host metadata, and failed-comparator logs.
The repository’s durable `.bench/` evidence directory also retains the downloaded
artifact and reproducible analysis.
The committed protocol and normalized ledger preserve the public record.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
