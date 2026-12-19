---
title: Current CLI 0.17.0 Installed Release Comparison
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-147
  title: Current CLI 0.17.0 Installed Release Comparison
  date: '2026-12-04'
  hypotheses:
    - H57
  subject:
    corpus: Public project-10, tree-7e1bf878, corpus shape 2
    corpus_files: 262680
    corpus_dirs: 13260
    host_cpu: Intel Xeon 6973P-C, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev252+65ea80c, 65ea80cf3373a70337046cc2d6d02d1064650d2f
    bytecode: cached
    protocol:
      path: exp-147-protocol.txt
      sha256: 6a5ac32c513f0a02887e2ab815393d3d8566cd32b70c0463d9eb262d18f87850
    analysis:
      - path: exp-147-pairs.py.txt
        sha256: 6aea84357a34a245ef6c3b0f6495ede9013645023bcf8561d06a2a8dcf60e6d6
    record: exp-147-paired-results.json.txt; ../results/runs.jsonl labels
      exp-147-cli-0170-65ea80cf3373-v0160 and exp-147-cli-0170-65ea80cf3373-candidate
  results:
    - metric: browser_ttfb_ms
      control_median: 10
      candidate_median: 13
      control_range: [9, 21]
      candidate_range: [11, 21]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 84
      candidate_median: 88
      control_range: [72, 96]
      candidate_range: [84, 128]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 159
      candidate_median: 152
      control_range: [154, 169]
      candidate_range: [143, 163]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 32
      candidate_median: 16
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 16807
      candidate_median: 16725
      control_range: [16652, 17305]
      candidate_range: [16523, 17464]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 1846
      candidate_median: 1812
      control_range: [1792, 1943]
      candidate_range: [1806, 1875]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 11
      candidate_median: 11
      control_range: [11, 37]
      candidate_range: [10, 12]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 8549
      candidate_median: 8434
      control_range: [8404, 8578]
      candidate_range: [8325, 8857]
      overlapping: true
    - metric: backend_tally_overlap_tally_ms
      control_median: 766.7
      candidate_median: 834.8
      control_range: [745.6, 846.3]
      candidate_range: [759.1, 851.2]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_first_row_ms
    commit: 65ea80cf3373a70337046cc2d6d02d1064650d2f
    reason: Performance qualification is on hold because first-byte time crossed the registered
      1.3x tolerance in two original pairs. The protocol requires investigation and skips retries
      after a repeated original crossing. All hard browser budgets passed. The separate stock
      backend refusal is limited to the documented registry revision and fingerprint change.
      Raw failures, the refused capture and the unmatched admitted arm remain preserved.
---
# Current CLI 0.17.0 Installed Release Comparison

**Performance qualification is on hold.** First-byte time crossed the preregistered 1.3×
tolerance in two of the five complete original browser pairs: 10 to 19 ms and 12 to 21
ms. The protocol requires investigation after repeated original crossings.
It did not authorize another retry, and none was run.
The ranges overlap, so this record does not claim a proven causal slowdown.

The
[hosted workflow](https://github.com/jlevy/metabrowser/actions/runs/47265994106/job/144816614985)
finished with failure after its paired analyzer reported
`Repeated slowdown beyond 1.3x: ttfb_ms`. The ordinary browser comparator passed every
hard responsiveness budget.
All five stock backend comparisons retain `valid: false` for the same two intentional
registry metadata differences documented in
[experiment 146](exp-146-cli-0170-installed-release-comparison.md).
Accounting for those fields does not resolve the first-byte hold.

## Method and Identities

The [preregistered protocol](exp-147-protocol.txt) was committed before measurement at
diagnostic commit `5c690909ca0d3591203d5349e9f87beea3760ec7`, on
`codex/cli-0170-current-performance-protocol`. Its parent is the exact measured
candidate, `65ea80cf3373a70337046cc2d6d02d1064650d2f`, tree
`bb187a5d0fe50cfb6980d75890aad96c4333d7c2`.

The workflow is the experiment 146 driver at `d59e91c58e2d68fc9246c628c3d88eac6a5f62ed`,
changed only in its experiment, branch and candidate identities.
Its SHA-256 is `26ade5cede76eed6759714659136413df41773e7a479159985c23642adaeb729`. Both
helpers are unchanged byte for byte; the
[registered pair analyzer](exp-147-pairs.py.txt) is retained beside this record.
Action and tool pins, headed capture, budgets, complete-pair accounting, alternating
order, retry rules and the safety cap remain unchanged.
YAML and all four Bash steps passed syntax checks before publication; the hosted
interpreter compiled both helpers before timed runs.

The control was the published `metabrowser-0.16.0-py3-none-any.whl`, source
`86902f246ac4d6b2ca93155d17d38fd1f3d42bb6`, SHA-256
`4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. Official PyPI
metadata and downloaded bytes matched that digest.
The candidate was built once, without build isolation, from its clean locked source:
`metabrowser-0.17.0.dev252+65ea80c-py3-none-any.whl`, SHA-256
`6debce514234baf553d8f92ca777e75a34a09ccc2a1ae239547d6261c7bcb3d3`. Both ran as
installed console scripts with compiled bytecode, checked versions and installed-wheel
attestation at serve and record time.

The source locks `uv.lock` and `uv.toml` are identical.
Browser arms shared one fresh locked dependency environment, replacing only Metabrowser;
its recorded identity is
`environment:sha256:251dd46768c73e38ac2e0c8eb597cbfea7ef18c59d4b40ee0eda082913b077a7`.
Backend arms used separate environments from their own source locks.
The measurement harness and budgets are unchanged from experiment 146.

The corpus was built once from the current candidate: project-10, shape 2, 262,680
visible files and 13,260 visible directories, label `tree-7e1bf878`, fingerprint
`89dd3fdfe16ba5c942c0f960ee06ddfe604905e08e68901ed232a85db6f73bf6`. Its unfiltered
marker records 390,612 files and 37,601 directories; the backend fingerprint counts the
marker as one additional file.
The corpus stayed unchanged.

The four-vCPU Intel Xeon 6973P-C host used Ubuntu image `20261129.29.1`, CPython
3.13.14, Chrome 158.0.8127.88, Node 24.18.0 and uv 0.11.26. The CPU differs from
experiment 146’s AMD EPYC host; the listed software versions match.
The corpus has a new identity, so no numbers were pooled across campaigns.
Each arm used a fresh server, origin and visible headed Chrome profile at 1600 × 1040
after the unchanged warm-up traversal and quiet-load precondition.
The filesystem cache was not flushed; this is a fresh-server and browser-cache
comparison, not a cold-disk measurement.

## Admission and Pair Accounting

Attempt 1’s control capture was refused because trusted input did not span the required
fraction of its loading window.
Its candidate capture was admitted and remains in the normalized ledger, with first-byte
time 29 ms. The raw refused capture and its reason remain in the artifact.

Attempts 2–6 supplied the five complete original pairs.
Attempt 6 is a replacement for the incomplete first pair, not a timing retry.
The order remained alternating: candidate first on attempts 2, 4 and 6; control first on
attempts 3 and 5. One refused-pair replacement was used within the registered allowance.

The stock browser comparison and generated ledger include all admitted observations:
five control and six candidate captures.
The paired results below and the YAML results use only the five complete pairs.
All 11 admitted records are appended verbatim, including the unmatched candidate.
Nothing was removed from the evidence to improve a timing result.

## Paired Results

The table gives medians and ranges in milliseconds for five complete pairs.
The final column counts candidate values strictly above their adjacent control by 1.3×.
The [raw paired summary](exp-147-paired-results.json.txt) retains the original values
and stock analyzer verdict.

| Metric | Published 0.16.0, ms | Candidate, ms | Pairs Above 1.3× |
| --- | ---: | ---: | ---: |
| First byte | 10 (9–21) | 13 (11–21) | 2/5 |
| First contentful paint | 84 (72–96) | 88 (84–128) | 1/5 |
| First directory row | 159 (154–169) | 152 (143–163) | 0/5 |
| Interaction p95 | 32 (16–32) | 16 (16–32) | 1/5 |
| Browser inventory | 16,807 (16,652–17,305) | 16,725 (16,523–17,464) | 0/5 |
| CLI spawn to serving | 1,846 (1,792–1,943) | 1,812 (1,806–1,875) | 0/5 |
| Backend first row | 11 (11–37) | 11 (10–12) | 0/5 |
| Backend inventory | 8,549 (8,404–8,578) | 8,434 (8,325–8,857) | 0/5 |
| Tally under concurrent reads | 766.7 (745.6–846.3) | 834.8 (759.1–851.2) | 0/5 |

Every range overlaps.
The first-byte values were:

| Original Attempt | Control, ms | Candidate, ms | Candidate/Control |
| --- | ---: | ---: | ---: |
| 2 | 10 | 13 | 1.30× |
| 3 | 9 | 11 | 1.22× |
| 4 | 21 | 11 | 0.52× |
| 5 | 10 | 19 | 1.90× |
| 6 | 12 | 21 | 1.75× |

Attempt 2 is exactly at the boundary and is not a crossing.
Attempt 3 also crossed for FCP, 84 to 128 ms, and interaction p95, 16 to 32 ms.
The registered retry planner found repeated original first-byte crossings and recorded
`skip_reason: repeated_original_crossing` with no retry sources.
The single FCP and interaction crossings therefore received no retry.
The paired analyzer’s `repeatable_wrong_way_metrics` contains only `ttfb_ms`.

No backend deciding metric crossed the tolerance.
The largest ratios were 1.041667× for spawn to serving, 1.090909× for first row,
1.053903× for inventory, and 1.122659× for tally under concurrent reads.
No backend timing retry was due.

## Correctness and Hard Budgets

All five stock backend reports have no process errors, no ordered-row differences, no
missing required fields and an unchanged corpus.
Each tally comparison reports exactly two differences: `file_type_registry.revision` and
`file_type_registry.fingerprint`. The revision is 5 in the control and 6 in the
candidate; the fingerprints are
`526dd932ae6bbed9e2e5e4a2d134b3f4aeacf9abcb6a156a9f3b94724c16708c` and
`543bdc2b720f4c582a4e6df8c815fb0408a6fa39b9e52629fa18db2d8b3513c6`.

The candidate registry is byte-for-byte identical to experiment 146’s candidate.
Its documented Markdown color change accounts for these fields under the
[release checklist](../../../docs/dev-publishing.md#release-checklist).
The raw comparator still refuses exact tally equivalence, and its five `valid: false`
results remain unchanged.
The diagnostics contain only two differences, below the stock truncation cap; no
unrelated difference was hidden.
The largest progress response during competing tally work was 42.0 ms in the control and
43.4 ms in the candidate.

The ordinary browser comparator reported that evidence was admissible and every hard
responsiveness budget passed.
Independent arithmetic checked every numeric hard budget in the pinned candidate’s
budget file against all 11 admitted records and found no violation.
Across the six admitted candidate captures, maxima were 178 ms for first directory row,
32 ms for captured interaction, 6 ms for inventory delivery callbacks and 4.0% for
inventory delivery work.
Every admitted long-task maximum was zero.
The stock comparator also passed visibility, trusted-input coverage, environment
identity, settled fetches, catalog completeness and startup checks.
HTTP 4xx and missing frame height remain reported roadmap targets.

Passing the absolute budgets does not override the registered paired tolerance.
The first-byte hold remains unresolved.

## Retained Evidence and Disposition

[Artifact 15808818196](https://github.com/jlevy/metabrowser/actions/runs/47265994106/artifacts/15808818196)
contains 102 members.
The 128,119-byte service ZIP was verified against SHA-256
`75889460a69a9537ae8a776e8258c6c08d3031bccebf23ae168f624fb69b6df2`, and all 101 hashes
in its [member manifest](exp-147-evidence-sha256.txt) matched.
Protocol, workflow and helper hashes match their preregistered identities.
The normalized ledger member SHA-256 is
`9776d36efad2d363dc8997d3c0e212693092cb52176ee7aaed006625c6e4d200`; the raw
paired-summary SHA-256 is
`312ba2bdeeee58430685f481de430226af7ab10a42db10de530c7202be40838e`.

The archive retains all browser attempts, stock backend reports, admission and retry
manifests, source identities, dependency manifests, load readings, corpus identity and
raw failure statuses.
The committed ledger preserves the 11 admitted records.
The paired summary and analyzer are preserved as text files beside this record so
formatting cannot change their bytes.

Operator conclusion: the campaign produced complete evidence and a repeated first-byte
crossing under its registered rules.
Its failed exit is a measurement hold, not a build or artifact-upload failure.
Coordinator disposition: leave qualification unresolved pending a separate attribution
investigation. No timing metric, gate, raw verdict or protocol is changed, and no
additional campaign is run to obtain a passing result.
Experiment 146 remains immutable.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
