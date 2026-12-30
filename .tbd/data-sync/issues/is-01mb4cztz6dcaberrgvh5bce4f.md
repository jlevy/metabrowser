---
type: is
id: is-01mb4cztz6dcaberrgvh5bce4f
title: "PR #1332 B1: SQLite skipped count collapses to 0 with NULL sibling columns"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-94432f89@spud10.local
labels: []
dependencies: []
parent_id: is-01mb4czjr6jwk3d9c6t0jxb2kp
hold: null
hold_until: null
review: null
created_at: 2026-12-30T21:16:39.269Z
updated_at: 2026-12-30T22:10:23.965Z
started_at: 2026-12-30T21:16:40.208Z
closed_at: 2026-12-30T22:10:23.965Z
close_reason: "Fixed in d2d65bc on PR #1332; CI green (run 52848254865)"
resolution: null
duplicate_of: null
---
Severity: High. PR #1332. Location: src/metabrowser/builtin_plugins/sqlite/reader.py:762,773,795,1269-1276. Review: https://github.com/jlevy/metabrowser/pull/1332#pullrequestreview-6566285139
