---
type: is
id: is-01mb5pwadnnc1jnn4xr4vtc3tb
title: "PR #1363 B3: Bound _load() row counts, total bytes, JSON depth/nodes, and catch RecursionError"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
review: null
created_at: 2026-12-31T09:28:44.212Z
updated_at: 2026-12-31T21:34:42.662Z
started_at: 2026-12-31T09:28:52.217Z
closed_at: 2026-12-31T21:34:42.662Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Med B3 (6572163655): indexer.py:1344-1567 uncaught RecursionError and unbounded JSON depth/rows/bytes in _load().
