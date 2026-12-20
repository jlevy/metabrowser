---
type: is
id: is-01ma8vc9peym83wq07kxf5gwgh
title: "Review A A4 (pull request #1134): Clamp _build_all_cadence_grid bucket boundaries against _MAX_UTC_EPOCH and epoch 0"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-0d950d62@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma8vc7ehe8fvc8a6w9z25c80
hold: null
hold_until: null
review: null
created_at: 2026-12-20T04:29:23.533Z
updated_at: 2026-12-20T04:46:57.641Z
started_at: 2026-12-20T04:36:46.693Z
closed_at: 2026-12-20T04:46:57.641Z
close_reason: "Fixed in 86bb5e488: clamped _build_all_cadence_grid weekly starts >= 0 and weekly/monthly ends <= _MAX_UTC_EPOCH (9999-12-31T23:59:59Z); verified by test_window_all_clamps_epoch_zero_and_far_future_timestamps."
resolution: null
duplicate_of: null
---
High. src/metabrowser/git/pulse.py:657-659, 755-778. Far-future timestamps near 9999-12-31 crash window=all with ValueError year 10000. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
