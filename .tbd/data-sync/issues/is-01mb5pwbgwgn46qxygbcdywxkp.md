---
type: is
id: is-01mb5pwbgwgn46qxygbcdywxkp
title: "PR #1363 D2/D5/D6: Skip initial bulk-build VACUUM, drop ORDER BY path in _load(), use streaming _compute_generation in pinned_index"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
created_at: 2026-12-31T09:28:45.339Z
updated_at: 2026-12-31T09:28:53.015Z
started_at: 2026-12-31T09:28:53.014Z
---
Med D2 & Low D5/D6 (6572487607): indexer.py initial VACUUM & secondary-index ORDER BY; pinned_index.py streaming generation.
