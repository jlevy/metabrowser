---
type: is
id: is-01mb5ajqrm2e0bxkzr38y5ej80
title: "PR #1355 A3: Gate LocalSqlitePool.export_snapshot and _cold_read_connection(in_place=True) on non-local mounts"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-sqlite-architecture-and-nfs-safety.md
delegate: antigravity-3802ffa6@spud10.local
labels: []
dependencies: []
parent_id: is-01mb56qza14dwg2svv9r8v4k3v
hold: null
hold_until: null
review: null
created_at: 2026-12-31T05:53:47.281Z
updated_at: 2026-12-31T07:02:02.435Z
started_at: 2026-12-31T05:53:48.378Z
closed_at: 2026-12-31T07:02:02.435Z
close_reason: "Fixed in 45cc14194 (PR #1355 head 0602609ae); verified locally and in CI runs 52915724008 and 52915724171."
resolution: null
duplicate_of: null
---
Severity: High | PR #1355 | Review A: https://github.com/jlevy/metabrowser/pull/1355#pullrequestreview-6570514198
Locations: src/metabrowser/cache/local_sqlite.py:1873-1906, 2213-2266
