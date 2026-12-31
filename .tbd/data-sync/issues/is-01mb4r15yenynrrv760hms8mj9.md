---
type: is
id: is-01mb4r15yenynrrv760hms8mj9
title: "PR #1342 A9, D5: Fix Compact table row position on Show items + More and depth=1 continuations"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-ed1da461@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4jkqggrj65wf9k6z8nsaqq
hold: null
hold_until: null
review: null
created_at: 2026-12-31T00:29:37.610Z
updated_at: 2026-12-31T01:12:16.532Z
started_at: 2026-12-31T00:29:38.943Z
closed_at: 2026-12-31T01:12:16.532Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A9 Medium) and Review D (D5 Low). static/structured-node-table.js:543-582, 759-771: place Compact table above drawChildren so More... appends contiguously, and compute continuation depth dynamically.
