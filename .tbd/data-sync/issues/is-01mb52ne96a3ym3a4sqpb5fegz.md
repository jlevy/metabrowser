---
type: is
id: is-01mb52ne96a3ym3a4sqpb5fegz
title: "PR #1352 B2: Fix schema_meta._unwrap_node O(2^N) hang and linear-chain RecursionError"
kind: bug
status: closed
priority: 0
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-c8a71cd6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4yhtarbjvkee0scd6tw7rp
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:35:27.270Z
updated_at: 2026-12-31T05:52:51.377Z
started_at: 2026-12-31T03:35:59.905Z
closed_at: 2026-12-31T05:52:51.377Z
close_reason: "Fixed in PR #1352 commits c3a344940 and c58f1542e (all 25/25 CI checks green including CI/ci-ok and macOS Xcode build)"
resolution: null
duplicate_of: null
---
Review B B2 (Blocker): schema_meta.py:150-198 reached via routes.py:89 and source.py:663,1029.
