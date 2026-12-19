---
title: CLI 0.17.0 Eight-Host Startup Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-153
  title: CLI 0.17.0 Eight-Host Startup Comparison
  date: '2026-12-05'
  hypotheses:
  - H57
  subject:
    corpus: Public project-10, tree-67136a73, corpus shape 2
    corpus_files: 265950
    corpus_dirs: 13930
    host_cpu: Eight four-vCPU Intel Xeon and AMD EPYC allocations
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 128
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev340+64f7afb, 64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3
    bytecode: cached
    protocol:
      path: exp-153-protocol.txt
      sha256: a7f400d8acedd22602f492171a47a86cfca123164b8e3fb0fe5e0028a0508447
    analysis:
    - path: exp-153-analysis/cli-0170-statistical-qualification-analysis/analyze.cjs
      sha256: f94b269e0aa3a6ed0ea2e3e2cf84f13c4853084b996726a99a384ab97dbb93b7
      registered_sha256: 6306a571f29cae4472579f58d8e73f7cc04efa61828341233daceb9c997172e0
      deviation: The committed replay follows repository lint rules and produces the archived output byte for byte.
    record: exp-153-outcomes.json.txt, exp-153-archives.json.txt, exp-153-admission-roster.json.txt, and ../results/runs.jsonl
      labels exp-153-
  results:
  - metric: browser_ttfb_ms
    control_median: 19
    candidate_median: 16.5
    control_range:
    - 7
    - 150
    candidate_range:
    - 7
    - 286
    overlapping: true
  - metric: browser_fcp_ms
    control_median: 88
    candidate_median: 84
    control_range:
    - 64
    - 240
    candidate_range:
    - 56
    - 532
    overlapping: true
  - metric: browser_first_row_ms
    control_median: 164.5
    candidate_median: 158
    control_range:
    - 120
    - 313
    candidate_range:
    - 116
    - 598
    overlapping: true
  - metric: browser_interaction_p95_ms
    control_median: 16
    candidate_median: 32
    control_range:
    - 16
    - 32
    candidate_range:
    - 16
    - 32
    overlapping: true
  - metric: walk_elapsed_ms
    control_median: 17397.5
    candidate_median: 17460
    control_range:
    - 16045
    - 27514
    candidate_range:
    - 15820
    - 26752
    overlapping: true
  - metric: browser_long_task_max_ms
    control_median: 0
    candidate_median: 0
    control_range:
    - 0
    - 127
    candidate_range:
    - 0
    - 54
    overlapping: true
  - metric: browser_interaction_max_ms
    control_median: 32
    candidate_median: 32
    control_range:
    - 16
    - 56
    candidate_range:
    - 16
    - 64
    overlapping: true
  - metric: browser_inventory_delivery_max_ms
    control_median: 5
    candidate_median: 5
    control_range:
    - 4
    - 10
    candidate_range:
    - 4
    - 10
    overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_first_row_ms
    commit: 64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3
    reason: All four preregistered first-byte and interaction endpoints fit the practical equivalence margin.
      One candidate capture rendered its first row at 598 ms against the 350 ms hard budget. The absolute
      gate blocks release.
---
# CLI 0.17.0 Eight-Host Startup Comparison

**The candidate remains on release hold.** All four preregistered confidence intervals
fit the practical equivalence margin.
One candidate capture missed the absolute first-row budget, at 598 ms against 350 ms.
That capture remains admissible and the hard gate applies.
[Completed campaign](https://github.com/jlevy/metabrowser/actions/runs/47485900963).

## Design and Admission

The [protocol and registration manifest](exp-153-protocol.txt) fixed eight separate host
allocations, 128 triplets, 32 same-build controls, and 448 scheduled captures.
The two reference wheels were published CLI 0.16.0 and the earlier 0.17.0 candidate from
[experiment 151](exp-151-cli-0170-startup-stylesheet-release-comparison.md).
The held role used the final candidate wheel at
`64f7afb88bd81d5b5eab77ba579d2e2f82ea1dd3`. The
[build and outcome receipts](exp-153-outcomes.json.txt) bind all three wheel digests and
source trees.

The study admitted 442 captures.
Six were refused because the trusted inputs did not match the controlled pulse count.
Each refusal was the first chronological capture on its host.
The fixed schedule completed without replacements.
The 30 usable same-build pairs satisfied the count requirement on every host.
Neither same-build endpoint showed a pseudo-role signal.
The [admission roster](exp-153-admission-roster.json.txt) retains every slot, including
the hard-budget miss.

The held role supplied 189 valid captures across the triplets and controls.
The revised browser shutdown code avoided the profile-removal race that disrupted the
previous campaign. The original admissions and
[experiment 152 verdict](exp-152-cli-0170-rendered-comparison-release-hold.md) remain
part of the record.

## Preregistered Browser Results

The estimates give each host equal weight on the log ratio.
Four individual 98.75% intervals give nominal simultaneous 95% coverage under the
analysis model. The prespecified practical margin was the reciprocal of 1.3 through 1.3.
The results are conditional on this startup workload and the eight fixed hosts.

| Reference | Metric | Pairs | Candidate/reference | Interval |
| --- | --- | ---: | ---: | ---: |
| Published 0.16.0 | Interaction p95 | 126 | 1.055× | 0.955–1.166× |
| Published 0.16.0 | Time to first byte | 126 | 0.891× | 0.776–1.023× |
| Earlier 0.17.0 | Interaction p95 | 125 | 0.976× | 0.868–1.097× |
| Earlier 0.17.0 | Time to first byte | 125 | 0.994× | 0.858–1.152× |

An independent computation rebuilt the pair roster from the schedule and raw records.
It used angular integration for its Student interval quantiles and matched the frozen
analyzer’s four estimates, intervals, and decisions.
The archive index carries the ZIP and analysis result digests.
[Independent evaluator](exp-153-analysis/independent/review.mjs),
[archive and checksum index](exp-153-archives.json.txt).

## Absolute First-Row Failure

The candidate’s single first-row miss was on host h08, triplet 4, arm 3. The first row
arrived at 598 ms. The same triplet measured 175 ms on the earlier candidate and 151 ms
on published 0.16.0. The recorder admitted the sample and returned failure for the 350
ms limit. The published reference also had one distinct failure, for startup stylesheet
server time on host h02.

The candidate’s navigation did not send its request until 270.4 ms.
Its document arrived at 289.3 ms and reported 15.1 ms of server time.
The row rendered in 4 ms, and the tree fetch took 12 ms.
The two startup CSS resources then took 156 ms and 168 ms between response headers and
completed delivery on loopback.
The slowest startup script returned at 581 ms, with 30.2 ms of reported server work.

The timing joins localize the measured delay to the pre-request and resource-delivery
intervals. They leave the cause open.
One published reference capture on the same host waited 121.8 ms before its request.
In the other 440 captures, the request started within 5.3 ms.
These descriptive observations do not alter the recorded admissions or the hard-budget
verdict. [Timing and gate details](exp-153-outcomes.json.txt).

## Other Release Checks

Exact main CI and `make verify` passed on the candidate.
The installed-wheels backend run passed all five pairwise limits.
First row remained 12 ms at the median, with no row differences.
Its three stock tally differences were the documented registry revision and fingerprint
and the configured inventory cap.
That backend run does not change the browser verdict.
[Main CI](https://github.com/jlevy/metabrowser/actions/runs/47484928889),
[full verification](https://github.com/jlevy/metabrowser/actions/runs/47484951351),
[backend archive](https://github.com/jlevy/metabrowser/actions/runs/47484951351/artifacts/15918272020).

The [browser ledger](../results/runs.jsonl) retains the admitted observations.
Labels identify the host, wheel role, and same-build controls.
All measured fields and measurement IDs are preserved, and the archived runs retain the
original labels.

## Replay Packaging Deviation

The committed replay scripts use the repository’s formatting and lint rules.
Frozen JSON inputs keep their original bytes under a `.json.txt` extension.
Both committed scripts reproduced their respective archived outputs byte for byte across
all eight host archives.
The registered protocol and its original analyzer hash are retained, and the changes
leave the analysis and verdict unchanged.

## Reproducing the Analysis

Verify each archived ZIP and its member checksums against the
[archive index](exp-153-archives.json.txt).
Lay out the extracted directories by host and set `archives` to their absolute parent
directory. Run both analyzers from the experiment directory.
The first command should produce the frozen JSON digest in the index, and the second
independently verifies the results.

The archive index records the GitHub Actions expiration times.
After expiration, replay uses a retained copy of the original ZIPs with those same
digests.

```shell
analysis=exp-153-analysis/cli-0170-statistical-qualification-analysis
node "$analysis/analyze.cjs" "$analysis/frozen-identities.json.txt" \
  "$archives"/h0{1,2,3,4,5,6,7,8}/members/campaign/campaign.json > statistical-report.json
node exp-153-analysis/independent/review.mjs --compare statistical-report.json \
  "$archives"/h0{1,2,3,4,5,6,7,8}/members/campaign/campaign.json
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
