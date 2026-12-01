---
type: is
id: is-01m8sxje888bwya1yj4yv63y4s
title: "PR #1003 A4: The seam misses two consumers, and contract bounds and prioritize semantics are not reconciled with fdu's"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
delegate: claude-code@vm
labels: []
dependencies: []
parent_id: is-01m8sxhr5ft5gebey891236zc0
hold: null
hold_until: null
created_at: 2026-12-01T23:03:23.656Z
updated_at: 2026-12-01T23:03:35.616Z
started_at: 2026-12-01T23:03:35.616Z
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A4, severity Medium. events_route.py:1210-1224; server.py:2144-2158; contract.py:102, :1706-1716; python_inventory.py:1283-1292. Fix: add /api/diagnostics/pending-tallies and the shell's inline tree read; adopt fdu's per-read projection bound and 64-path replacing prioritize.
