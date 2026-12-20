---
type: is
id: is-01ma8vcanxqk0hg87sp4brzdv2
title: "Review A A6 (pull request #1134): Use committed_at (%ct) in first_parent_chain for _find_window_base"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:24.540Z
updated_at: 2026-12-20T04:46:58.372Z
started_at: 2026-12-20T04:36:47.429Z
closed_at: 2026-12-20T04:46:58.372Z
close_reason: "Fixed in 86bb5e488: recorded committed_at (%ct) on first_parent_chain and scanned [cutoff, now] in _find_window_base so rebased/cherry-picked commits measure landed net churn; verified by test_churn_window_base_handles_rebased_and_cherry_picked_author_dates."
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/git/pulse.py:1118, 1433-1458. Non-monotonic author dates on rebases/cherry-picks zero out net churn. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
