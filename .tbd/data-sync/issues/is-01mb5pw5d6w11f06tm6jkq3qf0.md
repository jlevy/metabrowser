---
type: is
id: is-01mb5pw5d6w11f06tm6jkq3qf0
title: "PR #1363 A4/C4/C7: Fix readSegment viewport-protection moreFailed, budget pause/stale reason, and joinToBase blanking"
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
created_at: 2026-12-31T09:28:39.077Z
updated_at: 2026-12-31T09:28:48.509Z
started_at: 2026-12-31T09:28:48.509Z
---
High A4 (6572040007), High C4 & Med C7 (6572349020): table-view.js readSegment() viewport-protection no-op, empty budget page deadlock, stale reason, short-page joinToBase viewport blanking.
