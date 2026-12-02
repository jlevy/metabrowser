---
type: is
id: is-01m8sxje888bwya1yj4yv63y4s
title: "PR #1003 A4: The seam misses two consumers, and contract bounds and prioritize semantics are not reconciled with fdu's"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:23.656Z
updated_at: 2026-12-01T23:15:18.213Z
started_at: 2026-12-01T23:03:35.616Z
closed_at: 2026-12-01T23:15:18.213Z
close_reason: "A4: fixed in `b506e5f46` and `1982203a1`: the Consumer Mapping gains `/api/diagnostics/pending-tallies`, the shell page's first tree, `metab --walk`, and `/_debug/inventory`, and the plan's seam is derived from it. New step 0.5 (`mb-ta8h`) adopts fdu's behaviour for both providers. A read holds its entry queries as one lookup (G1), and at most a contract constant of projections sourced from `MAX_READ_PROJECTIONS`, counted as fdu counts them. The pending-tally sample shrinks to fit one read. `PriorityRequest` is bounded by a constant sourced from `MAX_PRIORITY_PATHS`, and each `prioritize` call replaces the set (#230's rule). Phase 1's job holds each constant equal to its fdu source."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A4, severity Medium. events_route.py:1210-1224; server.py:2144-2158; contract.py:102, :1706-1716; python_inventory.py:1283-1292. Fix: add /api/diagnostics/pending-tallies and the shell's inline tree read; adopt fdu's per-read projection bound and 64-path replacing prioritize.
