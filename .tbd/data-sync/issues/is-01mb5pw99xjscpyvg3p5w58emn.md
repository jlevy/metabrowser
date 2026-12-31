---
type: is
id: is-01mb5pw99xjscpyvg3p5w58emn
title: "PR #1363 B1: Enforce SOFTSCHEMA_CELL_MAX_BYTES on envelope and all SQLite text columns in _save()"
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
created_at: 2026-12-31T09:28:43.068Z
updated_at: 2026-12-31T21:34:41.804Z
started_at: 2026-12-31T09:28:51.348Z
closed_at: 2026-12-31T21:34:41.804Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Med B1 (6572163655): indexer.py:1685-1695,1739-1746 oversized inferred envelope/text columns bypass _fits_cell and raise sqlite3.DataError.
