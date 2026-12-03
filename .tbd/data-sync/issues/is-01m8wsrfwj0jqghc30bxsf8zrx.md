---
type: is
id: is-01m8wsrfwj0jqghc30bxsf8zrx
title: Chrome shard hits its deadline after all tests pass
kind: bug
status: closed
priority: 2
version: 11
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47014204196/job/143939585928
    at: 2026-12-03T01:56:45.956Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1039
    at: 2026-12-03T06:43:47.656Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47052085963
    at: 2026-12-03T06:43:47.657Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47048312508/job/144053966549
    at: 2026-12-03T06:43:47.657Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47048312508/job/144064868640
    at: 2026-12-03T06:47:27.583Z
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-03T01:54:30.929Z
updated_at: 2026-12-03T06:58:32.693Z
started_at: 2026-12-03T01:56:45.612Z
closed_at: 2026-12-03T06:58:32.692Z
close_reason: "Merged focused Chrome job deadline repair in PR #1039 as 5f420c9a8712142c6b5591d951e6161940c9dabd. Exact-head full CI run 47052085963 passed, including all 20 Chrome jobs; ci-ok own log confirmed main-red run=47048312508 head=d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4 tested=yes. Prior whole-job p90 supports the synchronized 10-minute finite limit."
resolution: null
duplicate_of: null
---
Main CI 47014204196 at fd1beafda5920f07019eb1f51512888a357b8e9d job 143939585928 was cancelled at its seven-minute job deadline. The cancelled log nevertheless recorded all 21 tests passed; pytest took 360.76 seconds after setup. Track as runner headroom, separate from the tooltip assertion mb-y7lw. Retry this failed shard once after the run completes, then measure a comparable Chrome shard p90 before any timeout or fixture change.

## Notes

Astra measured 16 prior successful identical Chrome shards, whole-job p90 397.5s, and the latest 9 p90 399.4s. The cancelled job spent 35s in checkout (usual 7–13s), with both caches hitting and Python setup at 1s. Its 372s Chrome step was within the recent successful 350–375s range, and all 21 tests passed. The seven-minute job was cancelled at 421s after post-checkout. Ten minutes fits the stated 1.5x p90 policy. Keep any measured workflow change independent of the CLI release cutoff, with no test suppression or cache workaround.

The two tests absent by exact node ID from devtools/shard_weights.json are test_stack_status_is_boxed_and_loading_has_accessible_progress_in_chrome and test_transition_recorder_in_chrome[readings-6]. Two observed runs spent 57–58s and 17.9–18.0s respectively. The scheduler uses median fallback for both. Sample same-interpreter steps took 259–325s on peer shards and 372s on this shard. Refresh weights through the existing CI tooling and measure the new balance before adding shards; make any deadline adjustment independently reviewable.

2026-12-03 UTC: independent draft PR #1039, https://github.com/jlevy/metabrowser/pull/1039, head f4d31afa6fd969051a8d6ce8454b0246f8c54159 on main d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4. It changes only .github/workflows/ci.yml and nightly.yml: Chrome job timeout 7 to 10 minutes and the adjacent CI measurement comment. The existing whole-job p90 supports ceil(1.5 * 399.4 / 60) = 10. Latest original-main timeout evidence is run 47048312508, job 144053966549: 95% progress, 47.6-second Chrome warm-up, no assertion failure recorded before cancellation. The parent agent owns the one selective retry of that original run.

Validation: production devtools.check_ci passed; all 136 tests/test_check_ci.py tests passed in 7.99s. Parsed workflow maps differ only in the Chrome timeout, and git diff --check passed. Existing environment used with frozen/no-sync/offline; only small temporary fixtures, no local build or broad gate because external scratch is unavailable. Normal pre-commit hooks passed; only the quality pre-push hook was excluded for this push, preserving other hooks. Published production guide has 2 ready steps, all 4 exact range references ready, no warnings, and matching base/head pins. Its retained evidence is in the durable ignored chrome-job-headroom-evidence directory beside the isolated source worktree.

Hosted CI https://github.com/jlevy/metabrowser/actions/runs/47052085963 passed at exact head f4d31afa6fd969051a8d6ce8454b0246f8c54159: all 49 jobs completed, including all 20 Chrome jobs for Python 3.12, 3.13, 3.14, and 3.14t, each taking 276–400 seconds whole-job. Astra signed off the exact head and the parent posted source review. No source changes to tests, rules, matrices, runners, scheduling, per-test limits, shard weights, other PRs, or the active app.

ci-ok job 144072152250 passed. Its own log states: main-red run=47048312508 head=d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4 tested=yes. The plan job checked out merge 69c29f6caa23026d807cad4a82a0c9744ab61104; the GitHub commit API independently confirmed its parents are exact main d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4 and PR head f4d31afa6fd969051a8d6ce8454b0246f8c54159. The full Chrome interpreter matrix ran and passed, independently confirming tested=yes for this workflow-changing PR.

PR #1039 merged on 2026-12-03 at 06:56:50 UTC as 5f420c9a8712142c6b5591d951e6161940c9dabd after exact-main attempt 2 green, full PR CI green, and Astra review. Parent owns post-merge CI run 47053956703. The completed-CI guide note is being refreshed without moving its original comparison pins.

Original-main retry completed: exact main d0e2e37c36b9ac3e2ea2e3b436067a6daca074b4 run 47048312508 attempt 2 is green. The selective Chrome 3.12 shard 5/5 retry, https://github.com/jlevy/metabrowser/actions/runs/47048312508/job/144064868640, passed in 365 seconds whole-job, from 06:39:25 to 06:45:30 UTC. The timeout repair remains supported by the broader comparable-job p90 and the original cancellations.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
