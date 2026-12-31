---
type: is
id: is-01mb52p988rt66se5cw2qv1zan
title: "PR #1352 D5/D6/D9: Single collection-wide _Projection, accurate held_bytes, query.ref cached sorts, O(1) has_collection, count-level perf tests"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-c8a71cd6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4yhtarbjvkee0scd6tw7rp
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:35:54.886Z
updated_at: 2026-12-31T05:52:51.510Z
started_at: 2026-12-31T03:36:12.191Z
closed_at: 2026-12-31T05:52:51.510Z
close_reason: "Fixed in PR #1352 commits c3a344940 and c58f1542e (all 25/25 CI checks green including CI/ci-ok and macOS Xcode build)"
resolution: null
duplicate_of: null
---
Review D D5 (Medium) + D6 (Medium) + D9 (Suggestion): source.py:882-965,1328-1340,1379-1495,1702-1741, indexer.py:630-650, table/memory.py.
