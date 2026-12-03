---
title: CLI 0.15.0 Interaction Endpoint Diagnosis
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-142
  title: CLI 0.15.0 Interaction Endpoint Diagnosis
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
    runs_per_condition: 2
    interleaved: true
    control: 'A/B: published CLI 0.14.0 at b0c894fe71f927827b0a30ea9f366e3ad04f24d3; A/A: candidate role A'
    candidate: CLI 0.15.0.dev86+996b8c1 at 996b8c10b0627d6f9c9e6a03e1800900bec079c4; same wheel for both A/A roles
    bytecode: cached
    protocol:
      path: exp-142-protocol.txt
      sha256: 50ceffa9e5ae79ea10e43d8aa192d5725cba2814a2bf8e66d557fcb53eb0a9d9
    record: '../results/runs.jsonl: experiment exp-142; use capture and pair manifests, not labels alone'
  observations:
  - phase: browser_rendering
    scenario: startup-endpoints-ab
    condition: control
    metric: interaction_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 32.0
  - phase: browser_rendering
    scenario: startup-endpoints-ab
    condition: control
    metric: exact_observer_group_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 30.606
  - phase: browser_navigation
    scenario: startup-endpoints-ab
    condition: control
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 11.0
  - phase: browser_rendering
    scenario: startup-endpoints-ab
    condition: candidate
    metric: interaction_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 16.0
  - phase: browser_rendering
    scenario: startup-endpoints-ab
    condition: candidate
    metric: exact_observer_group_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 16.119
  - phase: browser_navigation
    scenario: startup-endpoints-ab
    condition: candidate
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 18.5
  - phase: browser_rendering
    scenario: startup-endpoints-aa
    condition: candidate-a
    metric: interaction_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 28.0
  - phase: browser_rendering
    scenario: startup-endpoints-aa
    condition: candidate-a
    metric: exact_observer_group_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 26.8945
  - phase: browser_navigation
    scenario: startup-endpoints-aa
    condition: candidate-a
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 13.5
  - phase: browser_rendering
    scenario: startup-endpoints-aa
    condition: candidate-b
    metric: interaction_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 16.0
  - phase: browser_rendering
    scenario: startup-endpoints-aa
    condition: candidate-b
    metric: exact_observer_group_p95_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 16.1995
  - phase: browser_navigation
    scenario: startup-endpoints-aa
    condition: candidate-b
    metric: ttfb_ms
    unit: ms
    statistic: median
    sample_count: 2
    value: 16.0
  annotations:
  - kind: finding
    text: All ten captures reconstruct the standard profiler population and exact endpoints. Both A/B pairs have
      lower candidate p95; identical-wheel A/A roles also differ beyond public rounding.
  - kind: limitation
    text: Two A/B pairs and two A/A pairs with tracing cannot clear prior release holds. One A/B first-byte crossing
      remains; physical frame flow is unavailable.
  verdict:
    decision: diagnostic
    primary_metric: interaction_p95_ms
    commit: 996b8c10b0627d6f9c9e6a03e1800900bec079c4
    reason: Exact native endpoint durations reproduce the observed population and show time after handling rather
      than a public-rounding-only difference. Same-wheel variation does not establish its cause or excuse earlier
      misses. Retain formal release timing holds and require the ordinary gate on the final product.
---
# CLI 0.15.0 Interaction Endpoint Diagnosis

Exact native endpoints reconstruct the standard profiler’s interaction population in all
ten captures. Both complete A/B pairs measured 32 → 16 ms rounded p95, control →
candidate. Identical candidate wheels produced 32 → 16 ms and 24 → 16 ms in logical role
A → B. The differences persist in unrounded durations, principally after handling.
The earlier release timing holds remain.

## Provenance and Frozen Conditions

[Run 46402939033](https://github.com/jlevy/metabrowser/actions/runs/46402939033) used
driver `7e13d129aba361dd1cc87b711d481fc17b3d1055`. The [workflow](exp-142-protocol.txt)
and [endpoint protocol](exp-142-endpoint-protocol.txt) are exact source blobs from that
commit. The endpoint protocol’s SHA-256 is
`9a602f559dbe84350cf762a912f80f0b213be82155be87d57a532d358226e7f9`; the workflow hash is
in the frontmatter.

The installed control wheel was published CLI 0.14.0, source
`b0c894fe71f927827b0a30ea9f366e3ad04f24d3`, SHA-256
`b1906784ae60fd6de276af6d03c40399a2dc86f27c093225df9135471f1a18fb`. Candidate was
`0.15.0.dev86+996b8c1`, source `996b8c10b0627d6f9c9e6a03e1800900bec079c4`, SHA-256
`eb4e01ef0a25ac604c00cc330a5d76cb0e541fc6b7f188fcd7a3621c773abf00`. Both A/A roles used
that candidate wheel.
The workflow used one browser environment constrained by the candidate lock and changed
only the installed product wheel between arms, retaining the existing serve/record byte
attestation.

The synthetic public project-10 corpus had 259,320 inventory-visible files and 13,180
directories. The generator marker had 387,062 files and 37,501 directories.
All nine normalized records retain fingerprint
`532a9ace6e057d4d5ab1e80fc5d17f7ada427b525d43b4219c4620023120f59c`. Chrome revision was
`14d6f648e8cd7ad750a4044200ce94d3321be260`; Node was 24.18.0 and uv was 0.11.26.
Recorded one-minute load before warm-up and captures ranged 0.95–1.09 on the four-vCPU
host. These are traced, fresh-server, fresh-browser captures with a warmed corpus
traversal, not filesystem-cache-cold measurements.

The driver adds native tracing, a page observer, two clocks around the existing profiler
snapshot, and a sentinel identity read before removal.
These diagnostic changes can perturb scheduling.
Installed wheel identity does not make the runtime measurement uninstrumented.

## Failed Experiment 141 and Capture Admission

[Experiment 141’s run 46398929566](https://github.com/jlevy/metabrowser/actions/runs/46398929566)
used driver `b802d40a0763e3068eeb17ad84f79d3cf4a9189f`. Its four requested pairs each
exhausted their one replacement: all 16 standard profiles were recorded, but all 16
diagnostic sidecars were refused.
The normalized ledger is not evidence that those sidecars were valid.

The old hook queried the sentinel after the capture driver had removed it; every sidecar
retained the corresponding node-identity error.
In 11 captures the pre-navigation category list was empty, the resulting tracing
category configuration was empty, the raw event cap was reached, and clock alignment was
unavailable. The remaining five retained categories and avoided that cap, but still
lacked the sentinel identity.
Preserve all these failures and their raw captures.

Experiment 142 reads the sentinel identity after the final pulse settles and before
removal, explicitly requests the three registered categories, verifies native Event
Timing records, and adds observer-delivery and profiler-snapshot timestamps.
These repairs were committed before its measurements.
This is a replacement diagnostic campaign; it does not retroactively admit experiment
141\.

Experiment 142 retained ten attempted captures.
Block 1’s first A/B control failed the standard input-coverage check: 77.9% coverage
during its 3.419-second profile.
Its endpoint capture is reconstructable, but that does not override the standard
refusal. Its candidate was recorded and remains an unmatched candidate.
The whole pair was then repeated in the same order under the predeclared capture-refusal
rule. The replacement and the other three pairs were recorded, leaving nine ledger rows
and four complete pairs.
A timing miss did not trigger this replacement.

All nine admitted records pass the exact candidate’s validity and hard-budget functions,
independently rechecked against the frozen budget file.
All ten sidecars retained their complete bounded traces with aligned clocks and explicit
`dataLossOccurred: false`. This campaign did not rerun the backend rows/tallies
comparison and is not a substitute for the full release gate.

## Reconstructing the Population and Endpoint

All ten offline summaries match each retained observer event to its native identity and
processing interval.
The analyzer reconstructs the profiler population from unambiguous callbacks delivered
before the synchronous snapshot; interaction counts, retained counts, rounded p95 and
maximum agree in every capture.
No group is quarantined for a snapshot boundary, missing delivery, drain, or
rounded-start ambiguity.

Across all attempted captures, the summaries classify 1,176 observer events in 576
interaction groups. Every event has an explicit browser-presentation-feedback endpoint
and no fallback. This includes the refused control and unmatched candidate; the eight
captures of complete pairs contain 1,023 events in 502 groups.
Below-threshold native events remain a separate population and are not added to the
profiler percentile.

Each group’s duration is the maximum of its contributing native events.
The p95 uses the standard profiler’s ordered index on that same population.
Rounded p95 often has many tied contributors; the raw summaries retain all ties.
The stage table below describes the event selected by the exact, unrounded p95, not one
invented representative of all rounded ties.

Legacy JSON does not retain the full native frame-flow relationship.
A browser presentation-feedback endpoint is not proof of physical display scanout, and
the interval after processing is not exclusively compositor work.
Do not infer one or two physical frames from the duration bands.

## Matched Pairs and Direction

All times are milliseconds.
Metric columns use **control → candidate for A/B** and **candidate-a → candidate-b for
A/A**, regardless of chronological order.
The order column records what actually ran first.
The first A/B row is its second capture attempt; the other rows are first attempts.

| Block | Mode | Chronological order | Rounded p95, role order | Exact p95, role order | First byte, role order |
| --- | --- | --- | ---: | ---: | ---: |
| 1 | A/B | control → candidate | 32 → 16 | 30.541 → 16.307 | 9 → 24 |
| 1 | A/A | candidate-a → candidate-b | 32 → 16 | 31.589 → 16.390 | 10 → 19 |
| 2 | A/A | candidate-b → candidate-a | 24 → 16 | 22.200 → 16.009 | 17 → 13 |
| 2 | A/B | candidate → control | 32 → 16 | 30.671 → 15.931 | 13 → 13 |

- **Block 1 A/B:** candidate/control p95 ratios are 0.500 rounded and 0.534 exact.
  First byte is 2.667× control, with no subsequent same-order timing retry.
- **Block 2 A/B:** candidate/control p95 ratios are 0.500 rounded and 0.519 exact
  despite reversed capture order.
  First byte is unchanged at 13 ms.
- **Block 1 A/A:** identical wheels give exact p95 31.589 → 16.390 ms; first byte moves
  10 → 19 ms in the opposite direction.
- **Block 2 A/A:** B runs before A. Chronologically, rounded p95 increases 16 → 24 ms
  and exact p95 increases 16.009 → 22.200 ms, a 1.387× ratio.
  First byte increases 13 → 17 ms.
  The table preserves fixed logical A → B order.

The two A/B pairs have rounded p95 ranges of 32–32 ms for control and 16–16 ms for
candidate, with exact ranges of 30.541–30.671 ms and 15.931–16.307 ms.
The four identical-wheel A/A captures span rounded p95 16–32 ms and exact p95
16.009–31.589 ms, with increases and decreases in chronological order.

## Where the Exact p95 Event Spent Time

| Block and mode | Role | Exact p95 | Input delay | Processing | After processing |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 A/B | control | 30.541 | 0.890 | 0.026 | 29.625 |
| 1 A/B | candidate | 16.307 | 0.114 | 0.025 | 16.168 |
| 1 A/A | candidate-a | 31.589 | 0.121 | 0.026 | 31.442 |
| 1 A/A | candidate-b | 16.390 | 0.069 | 0.014 | 16.307 |
| 2 A/A | candidate-a | 22.200 | 0.416 | 0.025 | 21.759 |
| 2 A/A | candidate-b | 16.009 | 0.079 | 0.019 | 15.911 |
| 2 A/B | control | 30.671 | 0.089 | 0.024 | 30.558 |
| 2 A/B | candidate | 15.931 | 0.121 | 0.033 | 15.777 |

For both A/B pairs, most of the control-to-candidate p95 difference lies after
processing. The identical-wheel A/A pairs show the same kind of difference.
The unrounded durations therefore rule out public 8 ms quantization as the whole
explanation for these samples.
They do not distinguish delayed presentation scheduling, rendering, other browser work,
or host scheduling, and they do not explain server first-byte time.
Earlier captures without these exact population and endpoint fields cannot be assigned
these causes retrospectively.

## Release Disposition

Retain the prior interaction and first-byte holds.
These two traced A/B pairs do not reproduce the earlier candidate interaction-p95
increase, but the source of the endpoint variation remains unresolved.
The 9 → 24 ms A/B first-byte crossing has no same-order timing retry: the
capture-refusal replacement preceded that crossing, and block 2 is reversed-order
independent evidence.

The ordinary comparison still needs its required interleaved sample count, hard and
semantic gates, and the published disposition for each repeated relative miss.
Any acceptance of a known regression must be explicit under the
[publishing process](../../../docs/dev-publishing.md).

The exact product passed full `make verify` in
[run 46389654602, job 141748615909](https://github.com/jlevy/metabrowser/actions/runs/46389654602/job/141748615909)
and [post-merge main CI](https://github.com/jlevy/metabrowser/actions/runs/46389551806).
These technical checks and this campaign’s successful captures do not supply the missing
timing disposition.

## Retained Evidence and Ledger Scope

Experiment 142 artifact `15370268523` has ZIP SHA-256
`3ab4cfea49666337ed66f817957782f4df9325a2c7158dbb18bfb434be505f6d`. All 76 original
extracted members were verified byte-identical to that ZIP. Experiment 141 artifact
`15370161549` has ZIP SHA-256
`520e8d76b665eb6d2e77ee9e256b7d0218ff03cc3d7b4afce304616b875e7e4a`. Both original ZIPs,
manifests, normalized ledgers, profiles and raw traces remain in durable
release-comparison archives.

The experiment 142 capture driver hash is
`b4b5d2f7228216f43a727cd8c7b266dbef185e7f9da8cedfe61968be89edc2f7`; its trace hook is
`93d6698643ecadf37ad189e4be5efa1514b26a1e231e8cc564e99660f2d90e4d`. The snapshot-timed
probe is `90230bbbdea992b0450ef1caf1530ed8515155229f23ecd6a91407ac0e95fe3f`. The
retained offline adapter is
`4b20276db4f628dd4a4397ef38bae6d945fd511f78cfd4af2f90a6fbb319658e`, its membership
helper is `b809f15651b3f1c0c0247f3ab21b4aa93ebee61317275ceb6d702a9ede201142`, and its
endpoint rules are `1ca208792a9721c230ecc6603d63bc22b81d34d8966cdd0f1bf797147ee2d2f4`.
The adapter’s snapshot-membership refinement and the summary extraction were performed
offline; they are not additional product measurements or a newly preregistered release
rule.

The original normalized ledger append contains nine rows, byte-for-byte, including the
unmatched first-attempt candidate and excluding the refused control.
Both campaigns used labels beginning `frame-trace-996b8c10b062-`; labels alone must not
pool them. Select `experiment == exp-142` and then the exact manifest/nonces for this
record’s matched summaries.
Do not rename the historical rows or silently promote the failed experiment 141
sidecars.

All ten offline endpoint summaries are retained, including the refused control:

| Capture | Standard record | Groups | Rounded p95 | Exact p95 | Summary SHA-256 |
| --- | --- | ---: | ---: | ---: | --- |
| `b1-ab-control-attempt1` | refused | 10 | 16 | 16.026 | d377e2ecf0cab94d554d66df177e346f91b68a15c3340851ee2e6bc09a5f100d |
| `b1-ab-candidate-attempt1` | recorded | 64 | 16 | 18.689 | f34e41bf9bad73629158bb54df7cb2a77c566200a241c614c05b1c5b01881872 |
| `b1-ab-control-attempt2` | recorded | 66 | 32 | 30.541 | 7f326efa6cdef450046155564a8b15d44bc7fa812ea6ff99f244182c737e46f0 |
| `b1-ab-candidate-attempt2` | recorded | 61 | 16 | 16.307 | 0ae6741a2245c1ec89eaf0dc0deb5ca0754d0eb89631b411e6a1aa1449d1e7e0 |
| `b1-aa-candidate-a-attempt1` | recorded | 64 | 32 | 31.589 | 3a666f74c598fddaac850ce5c1c85f171bde205d5901ee4b2edee266f73fe95b |
| `b1-aa-candidate-b-attempt1` | recorded | 60 | 16 | 16.390 | bb6ced184503efff42cad70db65f082b2faa46b208f217bb4ededd67fddaebaf |
| `b2-aa-candidate-b-attempt1` | recorded | 63 | 16 | 16.009 | f27e5c6f9bcc706595168393a142a33b6c5a68e59dfec4d41d61f9fca5ce91cc |
| `b2-aa-candidate-a-attempt1` | recorded | 62 | 24 | 22.200 | c17bf0d939403a32dddf4669bf1ade99565cb4484e23097db53ddcce7b6c2f3c |
| `b2-ab-candidate-attempt1` | recorded | 64 | 16 | 15.931 | 7dbadf7712600f61ebd3d3eddd53ddad61c324db8adcd5a4e6c72e0c953c770c |
| `b2-ab-control-attempt1` | recorded | 62 | 32 | 30.671 | 4fecf0a34a045e84b2d62c85f362dd2d4a15b5e665175691faec525542088bd5 |

The companion evidence summary retains exact pair ratios, per-event stages, source
hashes and independent budget checks.
The experiment’s diagnostic observations enter the report without an accepted release
verdict.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
