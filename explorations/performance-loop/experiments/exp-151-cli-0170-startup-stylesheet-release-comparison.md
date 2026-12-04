---
title: CLI 0.17.0 Installed Comparison After Startup Stylesheet Preparation
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-151
  title: CLI 0.17.0 Installed Comparison After Startup Stylesheet Preparation
  date: '2026-12-04'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-d6d0b3fb, corpus shape 2
    corpus_files: 265870
    corpus_dirs: 13930
    host_cpu: AMD EPYC 9V74 80-Core Processor, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev302+3de43c9, 3de43c92c72bdee07e7ae52a1a3a46b286cb5790
    bytecode: cached
    protocol:
      path: exp-151-protocol.txt
      sha256: 3092ae2fd597418365a14e43256a31d13ab1c4bd8faa654cefa4f969dd88f07a
    analysis:
    - path: exp-151-pairs.py.txt
      sha256: 6aea84357a34a245ef6c3b0f6495ede9013645023bcf8561d06a2a8dcf60e6d6
    record: exp-151-paired-results.json.txt, exp-151-browser-timing.json.txt and ../results/runs.jsonl
      labels exp-151-cli-0170-3de43c92c72b-v0160 and exp-151-cli-0170-3de43c92c72b-candidate
  results:
  - metric: browser_ttfb_ms
    control_median: 25
    candidate_median: 14
    control_range:
    - 14
    - 58
    candidate_range:
    - 13
    - 19
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 128
    candidate_median: 128
    control_range:
    - 124
    - 156
    candidate_range:
    - 96
    - 132
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 207
    candidate_median: 210
    control_range:
    - 183
    - 223
    candidate_range:
    - 179
    - 243
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 32
    candidate_median: 16
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 25331
    candidate_median: 25039
    control_range:
    - 24034
    - 25593
    candidate_range:
    - 23639
    - 25300
    overlapping: true
  - metric: backend_spawn_to_serving_ms
    control_median: 3968.0
    candidate_median: 3962.0
    control_range:
    - 3933.0
    - 3980.0
    candidate_range:
    - 3914.0
    - 4022.0
    overlapping: true
  - metric: backend_first_row_ms
    control_median: 18.0
    candidate_median: 18.0
    control_range:
    - 17.0
    - 71.0
    candidate_range:
    - 16.0
    - 19.0
    overlapping: true
  - metric: backend_index_done_ms
    control_median: 13031.0
    candidate_median: 12963.0
    control_range:
    - 12544.0
    - 13129.0
    candidate_range:
    - 12654.0
    - 13060.0
    overlapping: true
  - metric: backend_tally_overlap_tally_ms
    control_median: 1089.5
    candidate_median: 1096.1
    control_range:
    - 1076.2
    - 1097.5
    candidate_range:
    - 1054.6
    - 1112.4
    overlapping: true
  - metric: backend_tally_overlap_progress_max_ms
    control_median: 60.1
    candidate_median: 61.3
    control_range:
    - 53.5
    - 67.3
    candidate_range:
    - 55.3
    - 65.5
    overlapping: true
  verdict:
    decision: accepted
    primary_metric: browser_ttfb_ms
    commit: 3de43c92c72bdee07e7ae52a1a3a46b286cb5790
    reason: 'The exact installed candidate passes browser and backend performance policy: every
      admitted browser hard budget passes, the sole interaction-p95 crossing clears its registered
      same-order retry, and no deciding metric has a repeated slowdown beyond 1.3x. Explicit
      response-change acceptance covers exactly the documented registry revision/fingerprint
      and inventory cap increase from 500000 to 1000000. Stock backend valid:false and workflow
      failure remain preserved.'
---
# CLI 0.17.0 Installed Comparison After Startup Stylesheet Preparation

**The exact installed candidate passes the release performance policy**, with explicit
acceptance of three intended response differences.
Every admitted browser hard budget passes.
The only original relative crossing, interaction p95, clears its registered retry.
Backend progress and recency checks pass in every pair.

The [hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/47408912017)
finished with **failure** because its stock backend comparator rejects those response
differences. Its raw verdict remains unchanged.
The [release checklist](../../../docs/dev-publishing.md#release-checklist) permits
explicit acceptance of changes confined to what the changelog describes; the disposition
below applies that rule field by field.

This qualification covers source `3de43c92c72bdee07e7ae52a1a3a46b286cb5790`, tree
`3091e973926b465dd6f6b09b8ce3e7b114750c06`. Later visual or rendering changes have no
qualification claim from this record.
The holds in [experiment 149](exp-149-cli-0170-installed-release-verification.md) and
[experiment 150](exp-150-cli-0170-inventory-lease-release-comparison.md) remain intact.

## Builds and Collection

The [registered protocol](exp-151-protocol.txt) ran at driver commit
`d6c62778f08fdf570927004775a4b62de28a0e4e`. The candidate includes
[startup stylesheet preparation](https://github.com/jlevy/metabrowser/pull/1082), the
[inventory lease fix](https://github.com/jlevy/metabrowser/pull/1078), and the
[comparator evidence fix](https://github.com/jlevy/metabrowser/pull/1077).

The control is the published, non-yanked CLI 0.16.0 wheel, source
`86902f246ac4d6b2ca93155d17d38fd1f3d42bb6`, SHA-256
`4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. The candidate wheel
is CLI 0.17.0.dev302+3de43c9, SHA-256
`8d976c21f3c9d7bd26b3343c5380c4fd643e3103d6a5482f283a03f244226ba6`. Both ran through
installed console scripts with compiled bytecode.
Browser arms switched only the attested wheel in one locked environment, identity
`environment:sha256:3ee4f4178f4495c071c614826716a22c6db9ff0480d77d98a07f0272461c5a76`.
Backend arms used separate environments with the same locked dependencies.

The four-vCPU AMD EPYC 9V74 host used Ubuntu image `20261129.29.1`, CPython 3.13.14,
Chrome 158.0.8127.88, Node 24.18.0 and uv 0.11.26. Each browser arm had a fresh server,
origin and visible Chrome profile at 1600 × 1040. Quiet-load admission and harness
version 23 were unchanged.

Both products consumed the same public project-10 corpus, shape 2: 265,870 visible files
and 13,930 directories, label `tree-d6d0b3fb`, fingerprint
`b809b2ab59646d892b7532bbdd64c51277be992ae420c6216db30af43915a39e`. The unfiltered
marker counts 393,812 files and 38,271 directories; the backend fingerprint also counts
the marker. No corpus or host observations were pooled with another campaign.

## Admission and Paired Results

Attempt 1’s control was refused because its trusted-input count differed from the
controlled CDP pulse count.
It produced no raw profile; its error log and post-profile timing sidecar remain in the
artifact. Its candidate was admitted and remains unmatched in the normalized ledger.
Attempts 2–6 supplied the five complete original pairs, using one of the allowed
refused-pair replacements.

Interaction p95 crossed 1.3× only in original pair 5: 16 ms control and 32 ms candidate.
The registered same-order retry, pair 7, measured 32 ms on both sides.
Both pairs ran control first.
No other browser deciding metric crossed, no backend deciding metric crossed, and the
paired analyzer’s repeated-wrong-way list is empty.
There were no backend retries.
The ledger preserves all 13 admitted rows: six control and seven candidate.

The table and front matter use only the five original complete browser pairs and five
backend pairs. The registered [paired analysis](exp-151-paired-results.json.txt) also
retains the retry. Every deciding metric’s original ranges overlap, so this record
establishes qualification rather than a general speedup.

| Metric | Control median (range), ms | Candidate median (range), ms | Original pairs over 1.3× |
| --- | ---: | ---: | --- |
| First byte | 25 (14–58) | 14 (13–19) | None |
| First contentful paint | 128 (124–156) | 128 (96–132) | None |
| First file row | 207 (183–223) | 210 (179–243) | None |
| Interaction p95 | 32 (16–32) | 16 (16–32) | 5; retry passed |
| Browser inventory completion | 25,331 (24,034–25,593) | 25,039 (23,639–25,300) | None |
| Backend spawn to serving | 3968 (3933–3980) | 3962 (3914–4022) | None |
| Backend first row | 18 (17–71) | 18 (16–19) | None |
| Backend inventory completion | 13,031 (12,544–13,129) | 12,963 (12,654–13,060) | None |
| Tally under concurrent reads | 1089.5 (1076.2–1097.5) | 1096.1 (1054.6–1112.4) | None |
| Progress maximum under concurrent tallies | 60.1 (53.5–67.3) | 61.3 (55.3–65.5) | Diagnostic |

## Hard Budgets and Backend Equivalence

All 13 admitted browser rows pass the validity checks and all 22 numeric hard gates,
including the unmatched candidate and the retry.
Across all seven admitted candidate runs, maxima were 32 ms for startup stylesheet
server work against 75 ms, 243 ms for first row against 350 ms, 48 ms for interaction
against 200 ms, 50 ms for a Long Task against 200 ms, 8 ms for inventory delivery
against 50 ms, and 3.6% for inventory delivery work against 5%. The stock browser
comparison passed. Its two open roadmap targets, one HTTP 4xx response and 680 px of
missing frame height, remain reported targets rather than hard failures.

All five backend reports have zero process errors, zero ordered-row differences, no
missing required fields, and an unchanged corpus.
Candidate progress maxima under concurrent tallies were 55.3, 59.4, 61.3, 65.5 and 63.1
ms, all below 200 ms.
Full retained tally payloads match except for exactly these three fields:

| Field | Observed change | Release disposition |
| --- | --- | --- |
| `file_type_registry.revision` | 5 → 6 | Accept the documented Markdown color change. Registry schema version remains 5; classifications are unchanged. |
| `file_type_registry.fingerprint` | Exact registry identities below | Accept the fingerprint of that same color/revision change. Both objects match experiment 150 exactly. |
| `tally_cache_max_files` | 500,000 → 1,000,000 | Accept the configurable inventory default increase in [pull request #1080](https://github.com/jlevy/metabrowser/pull/1080), documented by [its changelog fragment](../../../changelog.d/mb-6ai1.md). |

The registry fingerprints are
`526dd932ae6bbed9e2e5e4a2d134b3f4aeacf9abcb6a156a9f3b94724c16708c` for the control and
`543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6` for the candidate.
[Commit e00e6be](https://github.com/jlevy/metabrowser/commit/e00e6be1143299c16c21dcb8d5d44137c999746a)
and
[its fragment](https://github.com/jlevy/metabrowser/blob/e00e6be1143299c16c21dcb8d5d44137c999746a/changelog.d/mb-d4pz.md)
describe the intended Markdown icon color change.
[Commit 9e31aa0](https://github.com/jlevy/metabrowser/commit/9e31aa01194cf83aeb7eb721fcadaca74d1132c0)
changes the inventory default.
This corpus is below both caps; all browser inventories completed, and counts and every
recency bucket agree.

Each stock backend report therefore retains `valid: false` and
`tallies responses differ (3 found)`. The workflow’s `backend_status=1` fails its final
backend-status assertion after the paired analyzer passes.
The explicit release disposition accepts those three intended response changes only; it
does not rewrite any raw signature, sample, threshold or verdict.

The [age certificate](exp-151-age-certificate.json.txt) covers all ten final tally
requests. Its archived command replaces three absolute hosted-runner paths with
`<runner-temp>` and `<checkout>` placeholders; every measurement and command argument
otherwise remains unchanged.
The manifest retains the original certificate’s hash.
Its live-window wait was 39.5 seconds; the backend series took 212.0 seconds of the
fixed 900-second bound.
All three independently verified metadata digests match, every tally bracket lies inside
the phase, and no finite recency window expires in the guarded interval.

## Timing Attribution

All 14 post-profile sidecars are retained in
[the timing evidence](exp-151-browser-timing.json.txt), with each original member’s
hash. The 13 admitted sidecars match their raw profile hashes, navigation identities,
time origins and ledger labels; the refused control retains partial navigation without
manufacturing a raw profile.
Every sidecar reports no export error.

For original complete pairs 2–6, the KPress token stylesheet’s reported server phase is
16.5–20.1 ms for the control and 0.2–0.3 ms for the candidate.
Its browser response completion is 54.3–97.7 ms and 33.5–44.5 ms respectively.
These observations support the prepared stylesheet mechanism; the 32 ms maximum across
all candidate startup styles belongs to the separate hard-gate summary above.

Candidate navigation pre-request time is 2.5–4.2 ms, request wait 9.0–16.3 ms, and
reported server work 6.9–12.2 ms across those original pairs.
Control pair 4’s 58.3 ms first byte consists of 2.1 ms before request and 56.2 ms
waiting for response start, with 7.7 ms reported server work.
The remaining 48.5 ms is outside that server span; it does not distinguish transport
from operating-system scheduling.
The unchanged normal server logs are incomplete for fast requests, and Server-Timing
ends at response start.

## Evidence and Exact-Tree Verification

The
[comparison artifact](https://github.com/jlevy/metabrowser/actions/runs/47408912017/artifacts/15882686568)
is 34,070,822 bytes, SHA-256
`2f8ce861a522c60e22162b9f2ca6e803457d10f0191e2faaac9ebd123efa5a04`. All 156
[member hashes](exp-151-evidence-sha256.txt) matched and account for every file other
than the manifest, which is the 157th member.
The frozen protocol and seven registered driver fingerprints match.
The [registered analyzer](exp-151-pairs.py.txt), paired results, age certificate, timing
evidence and every [admitted normalized observation](../results/runs.jsonl) are
committed with this record.
The appended 13-row ledger member has SHA-256
`a51c05677b1861e41ef1a312b7339207f6b881e6214f3451d1d496f03a592897`.

[Full hosted verification](https://github.com/jlevy/metabrowser/actions/runs/47407123519)
completed preparation and `make verify` successfully.
Its
[artifact](https://github.com/jlevy/metabrowser/actions/runs/47407123519/artifacts/15885265444)
has SHA-256 `76c2875ae0ea6960c4bd1ee757cf0ffacde18b7a8abbb724eef8fc7b9b910f5e`. The
[retained identity](exp-151-full-gate.json.txt) names source
`22e530325e0b2beb3abf10535f89082239978bda` and driver
`0090d32154b11eda198e88093f35f54378b64dc4`; both its tested and verified trees equal the
measured candidate’s `3091e973926b465dd6f6b09b8ce3e7b114750c06`. Commit IDs differ, and
the verified product tree is identical.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
