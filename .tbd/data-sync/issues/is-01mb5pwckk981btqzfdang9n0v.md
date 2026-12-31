---
type: is
id: is-01mb5pwckk981btqzfdang9n0v
title: "PR #1363 A8/A9/D7: Bound records_processed <= files_total, pass tracker to pinned_index._scan, record SESSION_TIMEOUT_S measurement"
kind: bug
status: in_progress
priority: 3
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
created_at: 2026-12-31T09:28:46.450Z
updated_at: 2026-12-31T09:28:53.813Z
started_at: 2026-12-31T09:28:53.812Z
---
Low A8/A9 (6572040007) & Low D7 (6572487607): indexer.py progress bound, pinned_index.py direct tracker param, test_table_view_chrome.py measured timeout.
