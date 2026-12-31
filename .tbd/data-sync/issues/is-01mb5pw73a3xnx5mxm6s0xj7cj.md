---
type: is
id: is-01mb5pw73a3xnx5mxm6s0xj7cj
title: "PR #1363 C2: Eliminate CollectionIndex.stop() vs _refresh() connection-reopen and ready-publish race"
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
created_at: 2026-12-31T09:28:40.809Z
updated_at: 2026-12-31T09:28:49.777Z
started_at: 2026-12-31T09:28:49.776Z
---
High C2 (6572349020): indexer.py:1057-1064,1105-1111,1251-1286 stop() vs _refresh() race leaks pooled SQLite connections and publishes ready after stop.
