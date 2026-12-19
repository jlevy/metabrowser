---
title: CLI 0.17.0 Installed Comparison With Rendered Comparison Changes
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-152
  title: CLI 0.17.0 Installed Comparison With Rendered Comparison Changes
  date: '2026-12-04'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-719a7fba, corpus shape 2
    corpus_files: 265950
    host_cpu: Intel Xeon 6975P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev316+9a462db, 9a462dbf8d2407302185bd78c51c0beaaee5361c
    bytecode: cached
    protocol:
      path: exp-152-protocol.txt
      sha256: 53a0b85576bf964d84380f8ee9abc0a0a0cc438f2916b3eb96ff8d08b71e9e84
    analysis:
    - path: exp-152-pairs.py.txt
      sha256: 6aea84357a34a245ef6c3b0f6495ede9013645023bcf8561d06a2a8dcf60e6d6
    record: exp-152-paired-results.json.txt, exp-152-browser-timing.json.txt, exp-152-capture-manifest.tsv.txt
      and ../results/runs.jsonl labels exp-152-cli-0170-9a462dbf8d24-v0160 and exp-152-cli-0170-9a462dbf8d24-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 11
    candidate_median: 15
    control_range:
    - 8
    - 23
    candidate_range:
    - 10
    - 25
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 80
    candidate_median: 84
    control_range:
    - 72
    - 88
    candidate_range:
    - 72
    - 92
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 147
    candidate_median: 148
    control_range:
    - 137
    - 176
    candidate_range:
    - 144
    - 181
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 32
    candidate_median: 24
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 17110
    candidate_median: 16970
    control_range:
    - 16815
    - 17473
    candidate_range:
    - 16924
    - 17416
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 1820.0
    candidate_median: 1830.0
    control_range:
    - 1820.0
    - 1838.0
    candidate_range:
    - 1820.0
    - 1840.0
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 12.0
    candidate_median: 11.0
    control_range:
    - 11.0
    - 13.0
    candidate_range:
    - 11.0
    - 12.0
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 9272.0
    candidate_median: 9188.0
    control_range:
    - 9160.0
    - 9278.0
    candidate_range:
    - 9148.0
    - 9225.0
    overlapping: true
  - metric: backend_tally_overlap_tally_ms
    control_median: 789.5
    candidate_median: 792.2
    control_range:
    - 767.5
    - 793.2
    candidate_range:
    - 784.1
    - 801.0
    overlapping: true
  - metric: backend_tally_overlap_progress_max_ms
    control_median: 41.4
    candidate_median: 35.4
    control_range:
    - 38.3
    - 42.5
    candidate_range:
    - 31.9
    - 42.4
    overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: 9a462dbf8d2407302185bd78c51c0beaaee5361c
    reason: 'Release remains on hold: first-byte time crosses 1.3x in three original pairs
      and interaction p95 in two. The registered repeated-original-crossing rule permits no
      retry. All admitted hard budgets and backend performance checks pass; the three intended
      tally differences are exactly accounted for, but accepting them cannot clear the independent
      paired hold. Sidecars place most TTFB delta inside the navigation server span without
      establishing its cause.'
---
# CLI 0.17.0 Installed Comparison With Rendered Comparison Changes

**Release remains on hold.** First-byte time exceeds the registered 1.3× relative limit
in three original pairs, and interaction p95 does so in two.
The registered paired analyzer fails for both metrics.
Absolute hard budgets, backend performance, and age admission pass; they do not clear
the repeated-crossing hold.

The [hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/47417570076)
measured source `9a462dbf8d2407302185bd78c51c0beaaee5361c`, tree
`2548ea6de7f23b32aab96929f129cc94f979de7a`. Its
[raw paired verdict](exp-152-paired-results.json.txt) and
[workflow status](exp-152-status.txt) remain unchanged.
The passing qualification in
[experiment 151](exp-151-cli-0170-startup-stylesheet-release-comparison.md) covers a
prior product tree and does not qualify this candidate.

## Builds and Collection

The [frozen protocol](exp-152-protocol.txt) ran at driver commit
`369b511e6816ee64a7bca907aa4d767865906231`. It retains the startup stylesheet and
inventory corrections and adds the reviewed rendered comparison changes: Mermaid and
image rendering, chip alignment, the added-file rail and table colors.

The control is published CLI 0.16.0, source `86902f246ac4d6b2ca93155d17d38fd1f3d42bb6`,
wheel SHA-256 `4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. The
candidate is CLI 0.17.0.dev316+9a462db, wheel SHA-256
`a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec`. Both ran installed
console scripts with compiled bytecode and the committed dependency locks.
Browser arms switched only the attested wheel in one environment, identity
`environment:sha256:0abd31671ae761e8b055f7016618184c3bf80ca0cccde2987aefddd6b1f39071`.
Backend arms used separate environments with the same locked dependencies.

The host was a four-vCPU Intel Xeon 6975P-C on Ubuntu image `20261129.29.1`, with
CPython 3.13.14, Chrome 158.0.8127.88, Node 24.18.0 and uv 0.11.26. Each browser arm had
a fresh server, origin and visible Chrome profile at 1600 × 1040. Harness version 23 and
quiet-load admission were unchanged.
Experiment 151 used an AMD EPYC host; these campaigns are not pooled, and their absolute
timings do not measure the cost of the intervening source changes.

Both arms consumed the public project-10 corpus, shape 2: 265,950 visible files, label
`tree-719a7fba`, fingerprint
`b6af71c0b8db70de5d8c93ed5ddfcd29058c392d5ec8f2bb8f111de6da75d2d7`. The constructor’s
unfiltered marker reports 393,892 files and 38,271 directories.
The conservative age manifest separately records 393,643 regular files and 38,261
directories, excluding 260 symlinks.
These count definitions remain distinct.

## Admission and the Release Hold

The [capture manifest](exp-152-capture-manifest.tsv.txt) retains all 12 attempts.
Attempt 1’s control was refused because its trusted-input count differed from the
controlled CDP pulse count.
It produced no raw profile; its log and partial timing sidecar remain in the artifact.
Its candidate was admitted and remains unmatched in the ledger.
Attempts 2–6 supply the five complete original pairs, using one of the registered
refused-pair replacements.

The [retry plan](exp-152-retry-plan.json.txt) records
`skip_reason: repeated_original_crossing` and no retry sources.
Repeated original crossings hold release without a retry.
No browser or backend retry ran, and no threshold or pairing changed after the results
were read.

| Original pair | Order | First byte, control → candidate | Candidate/control | Interaction p95, control → candidate | Candidate/control |
| --- | --- | ---: | ---: | ---: | ---: |
| 2 | Candidate first | 11 → 15 ms | **1.364×** | 32 → 16 ms | 0.5× |
| 3 | Control first | 9 → 18 ms | **2×** | 32 → 16 ms | 0.5× |
| 4 | Candidate first | 23 → 25 ms | 1.087× | 16 → 32 ms | **2×** |
| 5 | Control first | 12 → 10 ms | 0.833× | 16 → 32 ms | **2×** |
| 6 | Candidate first | 8 → 15 ms | **1.875×** | 32 → 24 ms | 0.75× |

The next table and front matter use only the five original complete browser pairs and
five backend pairs. The normalized ledger retains all 11 admitted rows: five control and
six candidate. The unmatched candidate contributes to the all-run hard checks, not to
paired ranges. Interaction p95’s candidate median is lower and all original ranges
overlap; neither observation overrides the registered pair rule.

| Metric | Control median (range), ms | Candidate median (range), ms |
| --- | ---: | ---: |
| First byte | 11 (8–23) | 15 (10–25) |
| First contentful paint | 80 (72–88) | 84 (72–92) |
| First file row | 147 (137–176) | 148 (144–181) |
| Interaction p95 | 32 (16–32) | 24 (16–32) |
| Browser inventory completion | 17,110 (16,815–17,473) | 16,970 (16,924–17,416) |
| Backend spawn to serving | 1820 (1820–1838) | 1830 (1820–1840) |
| Backend first row | 12 (11–13) | 11 (11–12) |
| Backend inventory completion | 9272 (9160–9278) | 9188 (9148–9225) |
| Tally under concurrent reads | 789.5 (767.5–793.2) | 792.2 (784.1–801.0) |

## Hard Budgets, Backend Equivalence and Age Admission

All 11 admitted browser rows pass validity and the 22 numeric hard gates.
Across all six candidate rows, maxima are 181 ms for first row against 350 ms, 48 ms for
interaction against 200 ms, zero Long Task time against 200 ms, 23.1 ms for startup
stylesheet server work against 75 ms, 8 ms for inventory delivery against 50 ms, and
4.4% for inventory delivery work against 5%. The stock browser comparison passes.
Its HTTP 4xx and missing-frame observations remain roadmap targets rather than hard
failures.

No backend deciding metric crosses 1.3×. Candidate progress maxima under concurrent
tallies are 41.8, 31.9, 35.4, 32.3 and 42.4 ms, all below 200 ms.
Every backend pair has zero process errors, zero ordered-row differences, no missing
required fields, and an unchanged corpus.
Full tally payloads agree except for these exact fields:

| Field | Control → candidate | Disposition |
| --- | --- | --- |
| `file_type_registry.revision` | 5 → 6 | The documented Markdown icon color change; registry schema version remains 5 and classification is unchanged. |
| `file_type_registry.fingerprint` | Exact identities below | The fingerprint of that same registry change; both identities match experiment 151. |
| `tally_cache_max_files` | 500,000 → 1,000,000 | The documented configurable inventory default increase in [pull request #1080](https://github.com/jlevy/metabrowser/pull/1080) and the [0.17.0 changelog](../../../CHANGELOG.md#0170). |

The control registry fingerprint is
`526dd932ae6bbed9e2e5e4a2d134b3f4aeacf9abcb6a156a9f3b94724c16708c`; the candidate’s is
`543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6`.
[Commit e00e6be](https://github.com/jlevy/metabrowser/commit/e00e6be1143299c16c21dcb8d5d44137c999746a)
and
[its original fragment](https://github.com/jlevy/metabrowser/blob/e00e6be1143299c16c21dcb8d5d44137c999746a/changelog.d/mb-d4pz.md)
document the color change.
[Commit 9e31aa0](https://github.com/jlevy/metabrowser/commit/9e31aa01194cf83aeb7eb721fcadaca74d1132c0)
changes the inventory default.
This corpus is below both caps; counts, completion and every recency bucket agree.

The [release checklist](../../../docs/dev-publishing.md#release-checklist) permits
explicit acceptance of those documented response changes.
This record accounts for them but does not accept the release: the independent
repeated-crossing hold remains.
Each stock backend report preserves `valid: false` and
`tallies responses differ (3 found)`. The workflow reaches its paired analyzer, which
fails on first byte and interaction p95 before the final backend-status assertion.
Its failure is not explained by the three tally differences alone.

The [age certificate](exp-152-age-certificate.json.txt) covers all ten final tally
requests. Its live-window wait was 30.174 seconds, and the backend phase lasted 137.899
seconds within the fixed 900-second bound.
All three decompressed metadata manifests match their recorded digest, metadata is
unchanged, clock drift stays within the registered margin, every raw tally bracket lies
inside the phase, and no finite recency window expires inside the protected interval.
The archived command replaces three absolute hosted-runner paths with `<runner-temp>`
and `<checkout>`; all other values are unchanged and the manifest retains the original
hash.

## Timing Attribution and Its Limits

All 12 [post-profile sidecars](exp-152-browser-timing.json.txt) report no export error.
The 11 admitted sidecars match their raw profile hashes, time origins and navigation
identities. The refused control retains partial timing without a raw profile.

In the three first-byte crossings, the reported navigation server span accounts for most
of the additional elapsed time:

| Pair | Pre-request, control → candidate | Server `srv`, control → candidate | Request wait outside `srv`, control → candidate |
| --- | ---: | ---: | ---: |
| 2 | 2.5 → 2.4 ms | 6.7 → 10.6 ms | 1.3 → 2.2 ms |
| 3 | 2.5 → 2.9 ms | 5.6 → 14.0 ms | 1.0 → 0.8 ms |
| 6 | 2.2 → 1.7 ms | 5.7 → 11.1 ms | 0.5 → 1.7 ms |

These spans locate elapsed time; they do not establish which server operation caused it.
The sidecars also do not explain the interaction-p95 crossings.
The candidate’s decoded navigation HTML is 72,986 bytes in every admitted run, the same
as experiment 151’s candidate.
The intervening rendered comparison changes add no production timing instrumentation.
Neither fact rules out runtime variation or identifies a cause for the observed hold.

The KPress token stylesheet correction remains visible: across original pairs 2–6, its
server phase is 8.0–15.6 ms for control and 0.2 ms for candidate; browser response
completion is 35.5–49.4 ms and 30.0–42.4 ms respectively.
This supports the prepared stylesheet mechanism, while the separate navigation and
interaction holds remain.
Server-Timing ends at response start and normal server logs may omit fast requests; the
unreported remainder does not distinguish transport from scheduling.

## Evidence and Verification

The
[artifact](https://github.com/jlevy/metabrowser/actions/runs/47417570076/artifacts/15886431807)
is 33,433,511 bytes, SHA-256
`32cf02368a41b480c3b3fd7da1184ba63e88c6fe77526bf503526561a807f554`. All 142
[member hashes](exp-152-evidence-sha256.txt) match, with complete coverage of the
143-file artifact including the manifest.
The frozen protocol and seven registered driver fingerprints match.
The [registered analyzer](exp-152-pairs.py.txt), paired results, retry plan, capture
manifest, stock status, age certificate, timing sidecars and all
[admitted normalized observations](../results/runs.jsonl) are committed with this
record. The appended 11-row ledger member has SHA-256
`cdb2a9858f936046d1eaa60213bbbd48ca1419e1aa8e4552497cfbea36a6912a`.

[Full hosted verification](https://github.com/jlevy/metabrowser/actions/runs/47417365733)
completed preparation and `make verify` successfully.
The
[full-gate artifact](https://github.com/jlevy/metabrowser/actions/runs/47417365733/artifacts/15889592824)
has ZIP SHA-256 `f5dbb7fbf041b3dcaff4cc9b378779eed28eb53b61e93cd8b33ec93972e5c0e7`; all
four verification-member hashes match.
Its tested and verified trees both equal the measured product tree
`2548ea6de7f23b32aab96929f129cc94f979de7a`. This pass cannot clear the independent
performance hold.

## Browser Timing Follow-up

The instrumented follow-up captured eight server lifetimes and 16 headed Chrome profiles
on one four-vCPU Intel runner.
It used the same installed wheels, locked dependencies, and project-10 corpus shape as
the release comparison.
The corpus fingerprint stayed unchanged.
Each server had one startup capture and one settled capture with a fresh browser
profile. Two pairs compared different wheels in opposite orders.
Two pairs compared identical candidate installations.
[Protocol](https://github.com/jlevy/metabrowser/blob/466e430c2527f18a89786c30176660a096836652/.github/browser-diagnostic/PROTOCOL.md)
and [hosted run](https://github.com/jlevy/metabrowser/actions/runs/47443952084).

| Startup metric | Control ran first, control → candidate | Candidate ran first, control → candidate |
| --- | ---: | ---: |
| Navigation first byte | 19.5 → 9.8 ms | 13.0 → 20.2 ms |
| Reported interaction p95 | 16 → 24 ms | 16 → 32 ms |
| Native p95 across all trusted clicks | 17.206 → 25.021 ms | 16.909 → 31.224 ms |
| Native p95 of the first 24 trusted clicks | 15.844 → 16.181 ms | 15.398 → 15.790 ms |

First-byte time changed direction.
The identical-wheel startup captures ranged from 7.7 to 29.9 ms.
Every shell projection visited 11 rows, and startup provider CPU ranged from 0.121 to
0.207 ms. In the 29.9 ms same-wheel capture, the shell metadata operation waited 20.9 ms
for its worker and used 0.8 ms of worker CPU. The four settled A/B first-byte values
ranged from 6.3 to 7.1 ms.
This localizes a large source of variation to worker dispatch and wall time, with no
consistent extra candidate server work observed in this trace.

Both A/B comparisons reproduced a higher full-window candidate input p95. The selected
native events spent 24.815 and 31.130 ms after handling on the candidate, compared with
17.016 and 16.749 ms on the control.
Handling took at most 0.040 ms for these four events.
The candidate p95 clicks were near the end of their captures, at ordinals 66 of 69 and
75 of 75. The first overlapped the final root totals request.
The second followed its response by about 386 ms.
Same-wheel candidate fixed-window startup p95 ranged from 15.808 to 34.658 ms, and the
settled A/B native full-window p95 ranged from 16.193 to 18.299 ms.
The two A/B reproductions support a startup-tail effect in this diagnostic.
They leave its cause unresolved.

The last few events often arrived about 266.7 ms apart, close to 16 nominal 60 Hz frame
periods. Groups of consecutive events took around 30 ms on both wheels.
This exploratory pattern makes the scripted input cadence a candidate explanation for
part of the tail. A follow-up that varies the input phase while preserving the number of
clicks and matching indexing progress would test that explanation.
The original comparison and release hold remain in force.

The
[hosted artifact](https://github.com/jlevy/metabrowser/actions/runs/47443952084/artifacts/15898539041)
has ZIP SHA-256 `667f87b999cd9e9d851eaf9a192e00b58e5b48b1ca28ba3a785a48f8426ce76b`. All
501 listed member checksums passed.
The [derived summary](exp-152-browser-attribution-summary.json.txt) contains both
regimes and all 16 captures.
The [replay script](exp-152-browser-attribution-derive.cjs.txt) checks capture nonces,
joins navigation requests by response ID, and recomputes both native input populations
from the retained receipts.

## Click Cadence Follow-up

The follow-up held the late click count and total scheduled wait fixed while varying the
gaps between clicks.
It was meant to test whether the scripted clicks repeatedly reached the same phase of
Chrome’s frame schedule.
The analysis derives the phase from each native click’s timestamp and measures latency
separately using the longest constituent event.
[Protocol](https://github.com/jlevy/metabrowser/blob/28f355ae3fde4d6477132f5de9dab7ef0c945011/.github/browser-diagnostic/PROTOCOL.md).

The first attempt stopped before starting a browser or server.
It compared filesystem fingerprints from different runners, although those fingerprints
include timestamps and inode identities.
The corrected attempt verified the same generator, dependency locks, corpus shape, and
visible counts. It checked the regenerated corpus at each launch and verified the full
fingerprint again at the end.
[Preflight artifact](https://github.com/jlevy/metabrowser/actions/runs/47454775653/artifacts/15903223427).

The corrected attempt retained four complete captures.
The fifth wrote its browser and server evidence before Chrome’s temporary profile
cleanup failed with `ENOTEMPTY`. The campaign stopped as planned.
Replay recovered the fifth trace for inspection.
The final three arms have no observations, so the two-block comparison is incomplete.
[Corrected run](https://github.com/jlevy/metabrowser/actions/runs/47455875992).

| Arm | CLI | Click gaps | Late median | Late maximum | Phase concentration |
| --- | --- | --- | ---: | ---: | --- |
| 1 | Control | Fixed | 16.313 ms | 32.454 ms | 0.980 |
| 2 | Candidate | Varied | 16.341 ms | 32.884 ms | 0.965 |
| 3 | Candidate | Fixed | 15.442 ms | 31.197 ms | 0.931 |
| 4 | Control | Varied | 15.717 ms | 16.797 ms | Frame fit refused |
| 5, recovered | Control | Varied | 15.597 ms | 16.778 ms | Frame fit refused |

Concentration near one means that clicks arrived at similar phases.
The candidate’s varied gaps left 16 of 17 clicks in the same phase quartile.
Both varied-gap control captures exceeded the protocol’s frame-fit residual limit.
The run therefore provides no matched comparison in which the intervention changed the
measured phase as intended.
The results leave the cause of the earlier interaction gap unresolved and preserve the
exp-152 release hold.

An exploratory replay of arm 2 found that the driver started sending input at varying
phases, with concentration 0.237. Native mouse-move handling concentrated at 0.993 and
the ensuing clicks at 0.965. The driver waits for Chrome to acknowledge each mouse move
before sending the press and release.
The trace suggests that the click resumed at a similar point in the frame cycle after
that wait.
The driver recorded only the whole command group’s timing, so the trace cannot
attribute this to an individual acknowledgement or explain the release comparison.
A synthetic calibration would place the variable delay after the move acknowledgement
and record each command separately.
[Dispatch timings](exp-152-browser-cadence-dispatch.json.txt) and
[dispatch replay](exp-152-browser-cadence-dispatch-replay.cjs.txt).

All 294 listed member checksums passed for the
[corrected artifact](https://github.com/jlevy/metabrowser/actions/runs/47455875992/artifacts/15903934401).
Its ZIP SHA-256 is `a02b01c317786dea2cefafeb6f06c890a94e7aea5c5e550735eb6f404dd8e05e`.
The [replay summary](exp-152-browser-cadence-summary.json.txt) keeps the recovered arm
distinct and records the fixed click populations.
To reproduce it, copy the fifth arm’s raw files to a separate directory and run the
artifact’s `replay_receipts.py`, `replay_observer.py`, and `analyze.cjs` on the copied
capture stem. Run the [summary replay](exp-152-browser-cadence-replay.cjs.txt) as
`node - "$members" "$recovered" < "$replay"`, where `members` is the extracted artifact
root, `recovered` is the directory containing the fifth arm replay, and `replay` is the
summary replay file.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
