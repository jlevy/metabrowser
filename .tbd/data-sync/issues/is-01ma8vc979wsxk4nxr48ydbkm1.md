---
type: is
id: is-01ma8vc979wsxk4nxr48ydbkm1
title: "Review A A3 (pull request #1134): Validate refs/replace, info/grafts, and non-None shallow_boundary on _prior_default reuse"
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
created_at: 2026-12-20T04:29:23.049Z
updated_at: 2026-12-20T04:46:57.286Z
started_at: 2026-12-20T04:36:46.292Z
closed_at: 2026-12-20T04:46:57.286Z
close_reason: "Fixed in 86bb5e488: required graph_clean (non-None shallow_boundary, no info/grafts, no refs/replace/*) via _can_reuse_prior across all prior-default reuse and churn-cache paths; verified by test_prior_default_invalidated_by_replace_grafts_and_unreadable_shallow."
resolution: null
duplicate_of: null
---
High. src/metabrowser/git/pulse.py:2330-2336, 2385-2394, 2693-2700. _prior_default ignores replace refs, grafts, and failed-closed None == None shallow boundary. (Review: https://github.com/jlevy/metabrowser/pull/1134#pullrequestreview-6428299139)
