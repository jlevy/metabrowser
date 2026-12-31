---
type: is
id: is-01mb5pw4vz0tvkydhnk4y856a2
title: "PR #1363 A3: Preserve _conform_text scalar repair on warm SQLite reload after schema edits"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
created_at: 2026-12-31T09:28:38.526Z
updated_at: 2026-12-31T09:28:48.103Z
started_at: 2026-12-31T09:28:48.102Z
---
High A3 (review 6572040007): indexer.py:508-532,1538-1545 drops record_yaml on warm reload, skipping _conform_text on schema edits/adds.
