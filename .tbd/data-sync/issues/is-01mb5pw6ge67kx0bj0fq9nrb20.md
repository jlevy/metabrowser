---
type: is
id: is-01mb5pw6ge67kx0bj0fq9nrb20
title: "PR #1363 C1/D1: Skip _save() on idle warm no-op refreshes and avoid double/full-collection JSON serialization"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:40.205Z
updated_at: 2026-12-31T21:34:39.604Z
started_at: 2026-12-31T09:28:49.313Z
closed_at: 2026-12-31T21:34:39.604Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
High C1 (6572349020) & Med D1 (6572487607): indexer.py warm no-op refresh runs _save() every 3s; incremental edits serialize all N records twice.
