---
type: is
id: is-01mb5pwadnnc1jnn4xr4vtc3tb
title: "PR #1363 B3: Bound _load() row counts, total bytes, JSON depth/nodes, and catch RecursionError"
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
created_at: 2026-12-31T09:28:44.212Z
updated_at: 2026-12-31T09:28:52.218Z
started_at: 2026-12-31T09:28:52.217Z
---
Med B3 (6572163655): indexer.py:1344-1567 uncaught RecursionError and unbounded JSON depth/rows/bytes in _load().
