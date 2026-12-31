---
type: is
id: is-01mb5pw5ytbvf3xhma6yhfkdnd
title: "PR #1363 A5/B4: Catch ValueError cache errors in _refresh() _save() fallback and _maybe_maintain_database()"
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
created_at: 2026-12-31T09:28:39.641Z
updated_at: 2026-12-31T09:28:48.905Z
started_at: 2026-12-31T09:28:48.904Z
---
High A5 (6572040007) & Med B4 (6572163655): indexer.py:1251-1262,1967-2000 must suppress/catch NotSqliteDatabaseError/EmptyDatabaseError/ValueError cleanly.
