---
type: is
id: is-01mb52nxbt116th38ngyegdcv8
title: "PR #1352 A15/D4/C11: Optimize idle polling, pause when hidden, stamp short-circuit, relative prefix stack, close swapped DB"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-c8a71cd6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4yhtarbjvkee0scd6tw7rp
hold: null
hold_until: null
review: null
created_at: 2026-12-31T03:35:42.714Z
updated_at: 2026-12-31T05:52:51.457Z
started_at: 2026-12-31T03:36:08.362Z
closed_at: 2026-12-31T05:52:51.457Z
close_reason: "Fixed in PR #1352 commits c3a344940 and c58f1542e (all 25/25 CI checks green including CI/ci-ok and macOS Xcode build)"
resolution: null
duplicate_of: null
---
Review A A15 (Suggestion) + Review D D4 (High) + Review C C11(1) (Suggestion): indexer.py:291-306,360-377,422-423,483-501, softschema/index.js:1413-1417.
