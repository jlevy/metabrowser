---
type: is
id: is-01ma8vca5ykm5yqey6axg5tw4t
title: "Review A A5 (pull request #1134): Apply ts <= now upper bound on bounded windows and handle now < duration_s"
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
created_at: 2026-12-20T04:29:24.029Z
updated_at: 2026-12-20T04:46:58.004Z
started_at: 2026-12-20T04:36:47.059Z
closed_at: 2026-12-20T04:46:58.004Z
close_reason: "Fixed in 86bb5e488: added ts <= now upper bound for bounded windows and capped bucket grids at now when now < duration_s; verified by test_bounded_windows_exclude_future_commits_and_cap_small_now."
resolution: null
duplicate_of: null
---
Medium. src/metabrowser/git/pulse.py:1571-1619. Future commits inflate bounded windows; now < duration_s produces buckets extending past now. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
