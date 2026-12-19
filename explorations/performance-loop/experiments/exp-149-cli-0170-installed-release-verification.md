---
title: CLI 0.17.0 Installed Release Verification
softschema:
  contract: metabrowser.loadtime:Experiment/v1
  schema: experiment.schema.yaml
  envelope: experiment
  status: enforced
experiment:
  id: exp-149
  title: CLI 0.17.0 Installed Release Verification
  date: '2026-12-04'
  hypotheses:
    - H57
  subject:
    corpus: Public project-10, tree-0c2b796e, corpus shape 2
    corpus_files: 265870
    corpus_dirs: 13930
    host_cpu: AMD EPYC 7763, 4 vCPUs
    host_system: Ubuntu 24.04 GitHub-hosted image 20261129.29.1, CPython 3.13.14
    browser: Headed Google Chrome 158.0.8127.88 on Xvfb
    viewport: 1600x1040
    cold: true
  method:
    runs_per_condition: 5
    interleaved: true
    control: Installed published CLI 0.16.0, 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6
    candidate: Installed CLI 0.17.0.dev281+491b1ed, 491b1ed959a74c6b4c8f3934b5b4295bb6e31225
    bytecode: cached
    protocol:
      path: exp-149-protocol.txt
      sha256: 6b1e7e9a37a30ceee6ccd0c05e6ae9ba7927db4ee23ae45d120bdac2b427fad5
    analysis:
      - path: exp-149-pairs.py.txt
        sha256: 6aea84357a34a245ef6c3b0f6495ede9013645023bcf8561d06a2a8dcf60e6d6
    record: exp-149-paired-results.json.txt and ../results/runs.jsonl labels
      exp-149-cli-0170-491b1ed959a7-v0160 and exp-149-cli-0170-491b1ed959a7-candidate
  results:
    - metric: browser_ttfb_ms
      control_median: 27
      candidate_median: 58
      control_range: [14, 71]
      candidate_range: [16, 74]
      overlapping: true
    - metric: browser_fcp_ms
      control_median: 168
      candidate_median: 144
      control_range: [152, 176]
      candidate_range: [132, 172]
      overlapping: true
    - metric: browser_first_row_ms
      control_median: 263
      candidate_median: 241
      control_range: [251, 269]
      candidate_range: [231, 282]
      overlapping: true
    - metric: browser_interaction_p95_ms
      control_median: 16
      candidate_median: 32
      control_range: [16, 32]
      candidate_range: [16, 32]
      overlapping: true
    - metric: walk_elapsed_ms
      control_median: 25007
      candidate_median: 25217
      control_range: [24745, 25151]
      candidate_range: [24617, 25557]
      overlapping: true
    - metric: backend_spawn_to_serving_ms
      control_median: 3631
      candidate_median: 3648
      control_range: [3628, 3693]
      candidate_range: [3645, 3654]
      overlapping: true
    - metric: backend_first_row_ms
      control_median: 17
      candidate_median: 17
      control_range: [17, 54]
      candidate_range: [17, 22]
      overlapping: true
    - metric: backend_index_done_ms
      control_median: 13574
      candidate_median: 13522
      control_range: [13480, 13828]
      candidate_range: [13270, 13812]
      overlapping: true
    - metric: backend_tally_overlap_tally_ms
      control_median: 1078.6
      candidate_median: 1072.8
      control_range: [1068, 1099.4]
      candidate_range: [1063.3, 1351.5]
      overlapping: true
    - metric: backend_tally_overlap_progress_max_ms
      control_median: 54.9
      candidate_median: 54.6
      control_range: [53.9, 56.7]
      candidate_range: [47.6, 279.3]
      overlapping: true
  verdict:
    decision: unresolved
    primary_metric: browser_first_row_ms
    commit: 491b1ed959a74c6b4c8f3934b5b4295bb6e31225
    reason: Performance qualification is on hold. First-byte time crossed the registered
      1.3x tolerance in three of five original complete pairs and interaction p95 in two.
      Repeated original crossings authorize no retry. All admitted browser hard budgets
      passed, but backend pair 4 exceeded the progress hard limit under competing tally
      reads, 279.3 ms versus 200 ms. Backend pair 1 also has an unexplained recency tally
      difference beyond the two documented registry metadata differences. Raw refusals
      and the unmatched admitted candidate remain preserved.
---
# CLI 0.17.0 Installed Release Verification

**Performance qualification is on hold.** The registered paired analyzer found
first-byte time above the 1.3× tolerance in three of five complete original pairs and
interaction p95 above it in two.
The retry planner recorded `skip_reason: repeated_original_crossing`, with zero retry
sources. Zero timing retries were authorized or run.

The admitted browser observations passed every hard browser budget.
Separately, backend pair 4 failed its progress-response hard limit during competing
tally reads: 279.3 ms against 200 ms.
Backend pair 1 also reported an unexplained recency tally difference.
The intentional file-type registry change accounts for the registry revision and
fingerprint differences only.
The ranges of all deciding timing metrics overlap.
The registered protocol holds qualification, and causal attribution remains unresolved.

The [hosted workflow](https://github.com/jlevy/metabrowser/actions/runs/47319009552)
finished with failure.
Its stock browser comparison passed.
Its backend report remained `valid: false`. Its paired analyzer reported
`Repeated slowdown beyond 1.3x: ttfb_ms, interaction_p95_ms`.

## Method and Identities

The [preregistered protocol](exp-149-protocol.txt) and driver were committed at
`a10f35c95154adb455c31e7bbe1959807cb9198a`, on `codex/cli-0170-exp-149-verification`.
The measured candidate is `491b1ed959a74c6b4c8f3934b5b4295bb6e31225`, tree
`b37f6a99ccdbc2f9323a8037f5b74bd40c0f6abf`. This candidate includes the shell asset
performance change measured in
[experiment 148](exp-148-shell-plugin-stylesheet-probes.md), and the pending Pulls
reveal recovery named in the protocol.
This is a new candidate comparison.
The hold in [experiment 147](exp-147-cli-0170-current-installed-release-comparison.md)
remains part of the record.

The protocol reuses experiment 147’s machinery, actions, budgets, alternating order,
complete-pair accounting and refusal caps.
The workflow SHA-256 is
`e7ba487ba3fd8a79e29ffa919e8f30a121eca3693d853afc67849104bfc327fa`. The backend helper
SHA-256 is `74b857d1bee5c3df9e249224097f4b083f876969716d92e0638dd3f0baee1b8e`. The
[exact registered pair analyzer](exp-149-pairs.py.txt) is retained byte for byte.
All three match the registered hashes.

The control was the published `metabrowser-0.16.0-py3-none-any.whl`, source
`86902f246ac4d6b2ca93155d17d38fd1f3d42bb6`, SHA-256
`4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795`. The driver checked
the official PyPI metadata and downloaded wheel against that digest.
The candidate was `metabrowser-0.17.0.dev281+491b1ed-py3-none-any.whl`, SHA-256
`10b975b919a0acdef2645420e5fd8477824979ee5ac5e4ea92eab4d833c0146a`. Both products ran
through installed console scripts with compiled bytecode and installed-wheel
attestation. Browser arms replaced only Metabrowser in a shared locked environment,
identity
`environment:sha256:f54471795f05a1c6565bd748599e36d852c9cf05a1a3c9adb59308d656ad5db0`.
Backend arms used separate locked environments.

The four-vCPU AMD EPYC 7763 host used Ubuntu image `20261129.29.1`, CPython 3.13.14,
Chrome 158.0.8127.88, Node 24.18.0 and uv 0.11.26. The harness version was 23. Each arm
used a fresh server, origin and visible headed Chrome profile at 1600 × 1040, after the
registered warm-up traversal and quiet-load precondition.
The method retained filesystem caches between arms.

The corpus was public project-10, shape 2, with 265,870 visible files and 13,930 visible
directories, label `tree-0c2b796e`, fingerprint
`a958c545e054d6311fa6b3db2e2e07948fe9dd2a15591a1cd602a2cb6709a580`. Its unfiltered
marker records 393,812 files and 38,271 directories.
The backend fingerprint counts the marker as an additional file.
The corpus stayed unchanged.
Both the host CPU and corpus identity differ from experiment 147. Each campaign’s
observations remain separate.

## Admission and Pair Accounting

Attempt 1’s control capture wrote a raw profile, then exited with `ENOTEMPTY` while
removing its Chrome profile directory.
The driver therefore skipped the recorder for that arm.
Its manifest retains `refused`, exit 1. Its raw profile and capture log remain in the
artifact. This arm has a capture cleanup refusal and no recorder verdict.
The raw profile itself includes 224 ms of attributed animation-frame blocking.
The admitted-browser pass applies to the 11 ledgered observations.

Attempt 1’s candidate was admitted, with first-byte time 74 ms, and remains unmatched in
the normalized ledger.
Attempts 2–6 supplied the five complete original browser pairs.
Attempt 6 replaced the incomplete first pair under the refusal allowance.
Candidate ran first on attempts 2, 4 and 6. Control ran first on attempts 3 and 5. One
refused-pair replacement was used.

The stock browser comparison and generated ledger include five control and six candidate
observations. All 11 admitted normalized rows are appended verbatim under the unique
labels in `method.record`, including the unmatched candidate.
The paired results and YAML frontmatter use only the five complete pairs.
Backend pairs 1–5 were complete and alternated control first, then candidate first.

## Paired Results

The table gives medians and ranges in milliseconds for the five complete pairs.
The last column counts candidate values strictly above their adjacent control by 1.3×.
The [raw paired summary](exp-149-paired-results.json.txt) preserves the exact values,
ratios, equivalence diagnostics and analyzer verdict.

| Metric | Published 0.16.0, ms | Candidate, ms | Pairs Above 1.3× |
| --- | ---: | ---: | ---: |
| First byte | 27 (14–71) | 58 (16–74) | 3/5 |
| First contentful paint | 168 (152–176) | 144 (132–172) | 0/5 |
| First directory row | 263 (251–269) | 241 (231–282) | 0/5 |
| Interaction p95 | 16 (16–32) | 32 (16–32) | 2/5 |
| Browser inventory | 25,007 (24,745–25,151) | 25,217 (24,617–25,557) | 0/5 |
| CLI spawn to serving | 3,631 (3,628–3,693) | 3,648 (3,645–3,654) | 0/5 |
| Backend first row | 17 (17–54) | 17 (17–22) | 0/5 |
| Backend inventory | 13,574 (13,480–13,828) | 13,522 (13,270–13,812) | 0/5 |
| Tally under concurrent reads | 1,078.6 (1,068–1,099.4) | 1,072.8 (1,063.3–1,351.5) | 0/5 |

Every range overlaps.
First-byte and interaction values by original browser attempt:

| Attempt | First Byte Control, ms | First Byte Candidate, ms | Candidate/Control | Interaction p95 Control, ms | Interaction p95 Candidate, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2 | 38 | 52 | 1.37× | 16 | 32 |
| 3 | 14 | 74 | 5.29× | 16 | 32 |
| 4 | 27 | 16 | 0.59× | 16 | 16 |
| 5 | 16 | 58 | 3.63× | 24 | 16 |
| 6 | 71 | 61 | 0.86× | 32 | 32 |

The paired analyzer’s `repeatable_wrong_way_metrics` contains `ttfb_ms` and
`interaction_p95_ms`. The repeated original crossings skip all timing retries.
Every backend deciding timing metric stayed within 1.3×. The largest ratio for tally
under concurrent reads was 1.261316× in pair 4. Pair 4 independently failed the backend
progress hard limit.

## Correctness and Hard Budgets

Each stock backend report has zero process errors, zero ordered-row differences, zero
missing required fields and an unchanged corpus.
All five retain `valid: false`. Pairs 2–5 report two tally differences:
`file_type_registry.revision` and `file_type_registry.fingerprint`. The revision is 5 in
the control and 6 in the candidate.
These are the intentional registry metadata changes documented in
[experiment 146](exp-146-cli-0170-installed-release-comparison.md).
The raw stock comparator still refuses exact tally equivalence.

**Pair 1 has a third difference:** `tallies.recency_tallies[0][2]: 174150 vs 0`, in
control-then-candidate order.
It is present in the stock report and retained paired summary, below the diagnostic
truncation cap. Its cause and equivalence remain unresolved.
Its raw `tallies responses differ (3 found)` refusal remains unchanged.
The documented intentional change accounts for registry metadata only.

**Pair 4 also failed a hard backend limit.** Its candidate progress response reached
279.3 ms during competing tally reads, above 200 ms.
The paired control reached 56.7 ms.
Across the backend runs, the control progress maximum was 56.7 ms and the candidate
maximum was 279.3 ms.
The hard limit applies to the maximum, with the failure retained alongside the
candidate’s 54.6 ms median.
The backend helper maps the candidate-first pair to the product identities before
validation. Its retained `candidate_validation_errors` includes
`candidate tally-overlap progress latency 279.3 ms exceeds 200 ms`. The stock raw report
retains its own two-field tally refusal.

The stock browser comparator reported admissible evidence and a pass for every hard
browser budget. Independent arithmetic checked 22 numeric browser gates against all 11
admitted rows and found no violation.
Across the six admitted candidate captures, maxima were 282 ms for first directory row,
64 ms for captured interaction, 55 ms for a long task, 6 ms for attributed
animation-frame blocking, 9 ms for inventory delivery callbacks and 3.5% for inventory
delivery work. The stock browser comparator also passed visibility, trusted-input
coverage, environment identity, settled fetches, catalog completeness and startup
checks. HTTP 4xx and missing frame height remain reported roadmap targets.

The driver’s `candidate_hard_failure=0` and `compare_status=0` describe the browser
stage. Its separate `backend_status=1` retains the backend failures.
The backend failures and registered paired hold remain unresolved.

## Retained Evidence and Disposition

[Artifact 15834146475](https://github.com/jlevy/metabrowser/actions/runs/47319009552/artifacts/15834146475)
contains 102 members.
The 128,460-byte service ZIP was verified against SHA-256
`1d3d5fa95ee2ccb374cc4a68d843ce4899426ff95cddf9d3e112ead87b4cb96b`. All 101 hashes in
its [member manifest](exp-149-evidence-sha256.txt) matched.
Protocol, workflow and helpers match their registered hashes.
The normalized ledger member SHA-256 is
`b12af9f9eae5a40ba1c2c6d4e36f6dda016ed34a73aadd05de11f893bca4dd4c`. The raw paired
summary SHA-256 is `8c1a19ca0cea19bfffeabfbca9ab08e009e630985565612eb28bac2d02a0505a`.

The artifact retains all raw browser attempts and capture logs, stock backend reports,
admission and retry manifests, source identities, dependency manifests, load readings,
corpus identity and raw statuses.
The committed ledger retains every admitted row.
Protocol, exact analyzer, whole-release JSON and manifest are preserved as text files
beside this record, outside the formatter’s Markdown input set.

Operator conclusion: the campaign completed its registered evidence collection and found
repeated browser timing crossings, a backend progress hard-limit failure, and an
unexplained additional tally difference.
Its failed exit is a qualification hold.
Artifact upload succeeded.
Qualification remains unresolved pending separate attribution and corrective work.
Every metric, admission, protocol and raw verdict retains its recorded classification.
Any additional campaign requires separate authorization.
Experiments 146–148 remain unchanged.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
