---
type: is
id: is-01mb4r1j4ew5ha7bgczwfbss9d
title: "PR #1342 C5: Hide and reject ordering filters (lt/le/gt/ge) on list=True columns"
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
created_at: 2026-12-31T00:29:50.093Z
updated_at: 2026-12-31T01:12:16.648Z
started_at: 2026-12-31T00:29:50.959Z
closed_at: 2026-12-31T01:12:16.648Z
close_reason: "Fixed in commit a132d9bb3 on PR #1342; all 25/25 CI checks green and marked disposition replies posted."
resolution: null
duplicate_of: null
---
Review C (C5 Medium). builtin_plugins/table/table-view.js:3179 and table_source.py:check_table_query.
