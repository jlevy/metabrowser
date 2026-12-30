---
type: is
id: is-01mb4cztz6dcaberrgvh5bce4f
title: "PR #1332 B1: SQLite skipped count collapses to 0 with NULL sibling columns"
kind: bug
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-94432f89@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4czjr6jwk3d9c6t0jxb2kp
hold: null
hold_until: null
created_at: 2026-12-30T21:16:39.269Z
updated_at: 2026-12-30T21:16:40.209Z
started_at: 2026-12-30T21:16:40.208Z
---
Severity: High. PR #1332. Location: src/metabrowser/builtin_plugins/sqlite/reader.py:762,773,795,1269-1276. Review: https://github.com/jlevy/metabrowser/pull/1332#pullrequestreview-6566285139
