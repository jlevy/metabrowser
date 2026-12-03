---
type: is
id: is-01m8wsrfwj0jqghc30bxsf8zrx
title: Chrome shard hits its deadline after all tests pass
kind: bug
status: in_progress
priority: 2
version: 5
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47014204196/job/143939585928
    at: 2026-12-03T01:56:45.956Z
delegate: codex@spud10
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-03T01:54:30.929Z
updated_at: 2026-12-03T02:01:53.260Z
started_at: 2026-12-03T01:56:45.612Z
---
Main CI 47014204196 at fd1beafda5920f07019eb1f51512888a357b8e9d job 143939585928 was cancelled at its seven-minute job deadline. The cancelled log nevertheless recorded all 21 tests passed; pytest took 360.76 seconds after setup. Track as runner headroom, separate from the tooltip assertion mb-y7lw. Retry this failed shard once after the run completes, then measure a comparable Chrome shard p90 before any timeout or fixture change.

## Notes

Astra measured 16 prior successful identical Chrome shards, whole-job p90 397.5s, and the latest 9 p90 399.4s. The cancelled job spent 35s in checkout (usual 7–13s), with both caches hitting and Python setup at 1s. Its 372s Chrome step was within the recent successful 350–375s range, and all 21 tests passed. The seven-minute job was cancelled at 421s after post-checkout. Ten minutes fits the stated 1.5x p90 policy. Keep any measured workflow change independent of the CLI release cutoff, with no test suppression or cache workaround.

The two tests absent by exact node ID from devtools/shard_weights.json are test_stack_status_is_boxed_and_loading_has_accessible_progress_in_chrome and test_transition_recorder_in_chrome[readings-6]. Two observed runs spent 57–58s and 17.9–18.0s respectively. The scheduler uses median fallback for both. Sample same-interpreter steps took 259–325s on peer shards and 372s on this shard. Refresh weights through the existing CI tooling and measure the new balance before adding shards; make any deadline adjustment independently reviewable.
