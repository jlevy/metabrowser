---
type: is
id: is-01mb4r1474w9nk3sdevyme38q1
title: "PR #1342 A8: Avoid rendering unloaded sub-table fields as absent in structured-node-table.js"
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
created_at: 2026-12-31T00:29:35.842Z
updated_at: 2026-12-31T01:12:16.518Z
started_at: 2026-12-31T00:29:37.382Z
closed_at: 2026-12-31T01:12:16.518Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review A (A8 Medium). static/structured-node-table.js:168-173, 491-494, 600-620: require complete preview row fields for usableInitial and render ellipsis for unloaded fields on trimmed wide rows.
