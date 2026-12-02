---
type: is
id: is-01m8t2yed58ehan7s0h3y5r20e
title: "PR #1006 A7: inventory_outcome returns InventoryOutcome | None"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8t2ybeg2s4q1rhbq61nap63
hold: null
hold_until: null
created_at: 2026-12-02T00:37:19.908Z
updated_at: 2026-12-02T01:10:06.665Z
started_at: 2026-12-02T00:37:24.650Z
closed_at: 2026-12-02T01:10:06.665Z
close_reason: "A7 fixed in 9b5c16f8: inventory_outcome returns InventoryOutcome | None; three except clauses simplified"
resolution: null
duplicate_of: null
---
Suggestion: the type checker then enforces the QueryWorkLimitError re-raise; simplify the three repeated except sites (events_route.py twice, walk_cli.py once). Severity: Suggestion. PR #1006, review A: https://github.com/jlevy/metabrowser/pull/1006#issuecomment-7330731870
