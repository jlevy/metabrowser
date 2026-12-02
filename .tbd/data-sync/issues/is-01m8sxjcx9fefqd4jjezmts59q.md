---
type: is
id: is-01m8sxjcx9fefqd4jjezmts59q
title: "PR #1003 A1: Phase 1's gate leaves out U4, but navigation is on the shell's startup path"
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
created_at: 2026-12-01T23:03:22.281Z
updated_at: 2026-12-01T23:15:17.349Z
started_at: 2026-12-01T23:03:35.610Z
closed_at: 2026-12-01T23:15:17.349Z
close_reason: "A1: fixed in `b506e5f46`: Phase 1's gate is now exactly fdu's must-land list (at `359e9474`) plus the four items of maintainer decision 1, U9, U4, G11, and U3's strict half, each listed with its bead, so navigation (U4) gates Phase 1; confirmed by the docs tests above."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A1, severity High. plan-2026-12-01-swappable-inventory-backend-on-fdu.md:336-341, :199, :136-137, :447-454; server.py:3326-3341; events_route.py:1049-1064, :1591. Fix: add U4 to Phase 1's gate (maintainer decision 1: gate = fdu's must-land list plus U9, U4, G11, U3's strict half).
