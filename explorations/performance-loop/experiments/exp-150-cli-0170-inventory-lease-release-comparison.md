---
title: CLI 0.17.0 Installed Comparison After the Inventory Lease Fix
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-150
  title: CLI 0.17.0 Installed Comparison After the Inventory Lease Fix
  date: '2026-12-04'
  hypotheses: [H57]
  subject:
    corpus: Public project-10, tree-44cf2cd9, corpus shape 2
    corpus_files: 265870
    corpus_dirs: 13930
    host_cpu: AMD EPYC 7763, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 8
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev291+c28b4a0, c28b4a061aedfe261b8632843956265df4a4bf74
    bytecode: cached
    protocol:
      path: exp-150-protocol.txt
      sha256: 9261fe33141044e575ff561c1760e745449454ab251ac01b1fadb78f32f614b0
    analysis:
      - path: exp-150-pairs.py.txt
        sha256: 6aea84357a34a245ef6c3b0f6495ede9013645023bcf8561d06a2a8dcf60e6d6
    record: exp-150-paired-results.json.txt and ../results/runs.jsonl labels
      exp-150-cli-0170-c28b4a061aed-v0160 and exp-150-cli-0170-c28b4a061aed-candidate
  results:
    - metric: browser_ttfb_ms
      control_median: 32
      candidate_median: 20
      control_range: [11, 49]
      candidate_range: [12, 70]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 140
      candidate_median: 134
      control_range: [100, 1056]
      candidate_range: [104, 172]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 245.5
      candidate_median: 261
      control_range: [201, 682]
      candidate_range: [215, 282]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 32
      candidate_median: 20
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 26356.5
      candidate_median: 26425.5
      control_range: [24090, 27339]
      candidate_range: [25158, 27067]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 3767
      candidate_median: 3765
      control_range: [3745, 3785]
      candidate_range: [3756, 3805]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 18
      candidate_median: 18
      control_range: [17, 19]
      candidate_range: [17, 18]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 14749
      candidate_median: 14608
      control_range: [14436, 14785]
      candidate_range: [14162, 14771]
      overlapping: true
    - metric: backend_tally_overlap_tally_ms
      control_median: 1409.6
      candidate_median: 1377.3
      control_range: [1112.9, 1417.8]
      candidate_range: [1110.1, 1448.6]
      overlapping: true
    - metric: backend_tally_overlap_progress_max_ms
      control_median: 66.3
      candidate_median: 59.9
      control_range: [60.9, 83.8]
      candidate_range: [55.5, 65.2]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_ttfb_ms
    commit: c28b4a061aedfe261b8632843956265df4a4bf74
    reason: Candidate stylesheet server time exceeded its hard budget, 77.3 ms versus 75 ms.
      First-byte time crossed 1.3x in original pair 3 and its same-order retry, pair 6.
      Backend progress passed all five hard limits. Ordered rows and live tallies matched,
      with only the documented registry metadata differences.
---
# CLI 0.17.0 Installed Comparison After the Inventory Lease Fix

**Release qualification remains on hold.** The installed candidate missed the startup
stylesheet hard budget and exceeded the relative first-byte limit again on the
registered retry. Backend progress under concurrent tallies stayed below 200 ms in all
five pairs, and the live tally discrepancy from
[experiment 149](exp-149-cli-0170-installed-release-verification.md) did not recur.

## Builds and Collection

The [hosted comparison](https://github.com/jlevy/metabrowser/actions/runs/47391479144)
ran the [registered protocol](exp-150-protocol.txt) at driver commit
`21704e2f5940112514d99f1204198eaf2559e2d2`. It compared source
`c28b4a061aedfe261b8632843956265df4a4bf74`, tree
`c1ece97a6ff556d1682f7f64dd35c9863655d0b0`, with the published CLI 0.16.0 wheel.
The candidate includes the
[inventory lease change](https://github.com/jlevy/metabrowser/pull/1078) and the
[comparator evidence fix](https://github.com/jlevy/metabrowser/pull/1077). The control
wheel SHA-256 is `4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. The
candidate wheel SHA-256 is
`72256563ca17a649cf5253a683a7a8cc8c068c53a746fc82a1326e32a12086eb`.

The browser arms used the same locked environment, with a fresh server and visible
Chrome profile per run.
The public project-10 corpus counted 265,870 visible files and 13,930 directories.
Its fingerprint was `7bf3bef552fd039f9a283d84f36c96a73b7c01ab03e20c9ec745e823d64564ee`.
The backend corpus fingerprint counted 393,813 files and 38,271 directories.

## Browser Results

The driver retained five original pairs and three same-order retries.
Pair 3 first byte, pair 4 first row, and pair 5 interaction p95 each crossed 1.3× and
qualified for one retry.
First byte crossed again on pair 6, from 29 to 70 ms, after 15 to 33 ms in pair 3. First
row in pair 7 and interaction p95 in pair 8 passed their relative checks.
The overall first-byte median was 20 ms for the candidate and 32 ms for the control.
The pair and its retry determine the relative verdict.

The candidate in pair 8 reported 77.3 ms of server time for KPress’s fingerprinted
`style-tokens.css` against a 75 ms hard budget.
The same run recorded 12.3 ms on Metabrowser’s `styles.css` and 15 ms to first byte.
The control in pair 1 missed the first-row budget at 682 ms.
Both hard misses remain in the 16-row ledger.

The hosted workflow stopped after the standard browser comparison reported the
stylesheet miss. Applying the byte-identical [registered analyzer](exp-150-pairs.py.txt)
offline to those same archived observations produced the first-byte verdict.
This analysis collected no new timings.
The raw capture retains navigation response start and stylesheet server timing.
Request start for the navigation and the server’s per-request log are absent, so the
first-byte gap cannot be attributed from this run alone.

| Metric | Control median (range), ms | Candidate median (range), ms | Pairs over 1.3× |
| --- | ---: | ---: | --- |
| Time to first byte | 32 (11–49) | 20 (12–70) | 3, 6 |
| First contentful paint | 140 (100–1056) | 134 (104–172) | None |
| First file row | 245.5 (201–682) | 261 (215–282) | 4 |
| Interaction p95 | 32 (16–32) | 20 (16–32) | 5 |
| Browser inventory completion | 26356.5 (24090–27339) | 26425.5 (25158–27067) | None |
| Backend spawn to serving | 3767 (3745–3785) | 3765 (3756–3805) | None |
| Backend first row | 18 (17–19) | 18 (17–18) | None |
| Backend inventory completion | 14749 (14436–14785) | 14608 (14162–14771) | None |
| Tally under concurrent reads | 1409.6 (1112.9–1417.8) | 1377.3 (1110.1–1448.6) | None |
| Progress maximum under concurrent tallies | 66.3 (60.9–83.8) | 59.9 (55.5–65.2) | None |

## Backend Results

All five candidate progress maxima were below 200 ms and below their matched controls.
The candidate range was 55.5–65.2 ms.
No deciding backend metric crossed 1.3×. Ordered rows, counts, and recency buckets
matched in all five pairs.
The only stock backend differences were the documented file-type registry revision and
fingerprint.

The [age certificate](exp-150-age-certificate.json.txt) covers all ten final tally
requests. The wait for the live window was 54.3 seconds, and the backend series took
228.4 seconds of its 900-second bound.
All three metadata digests matched.
No finite recency window expired in the guarded interval.
The backend gate passes for this candidate with the documented registry changes.
The cause of the historic exp-149 outlier remains unresolved.

## Evidence

The
[raw artifact](https://github.com/jlevy/metabrowser/actions/runs/47391479144/artifacts/15873456325)
has SHA-256 `77c6b9a6f16215b6fc51b6a18e2cd0dc347e0dcb5e8182a4ba3e9d7626871ba7`. All 132
[member hashes](exp-150-evidence-sha256.txt) and the frozen protocol and helpers
matched. The [paired analysis](exp-150-paired-results.json.txt) and the
[admitted browser observations](../results/runs.jsonl) are retained with this record.
The [exact main CI](https://github.com/jlevy/metabrowser/actions/runs/47391392941) and
[full verification](https://github.com/jlevy/metabrowser/actions/runs/47388836185)
passed on the measured tree.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
