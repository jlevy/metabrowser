---
type: is
id: is-01m8sxjgk5fhvjz8gfr4bnq2g1
title: "PR #1003 A9: Several map rows call strict, not-started items Decided"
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
created_at: 2026-12-01T23:03:26.053Z
updated_at: 2026-12-01T23:15:19.720Z
started_at: 2026-12-01T23:03:35.628Z
closed_at: 2026-12-01T23:15:19.719Z
close_reason: "A9: fixed in `b506e5f46`: the map's states are fdu's own item states: merged, approved, in progress, not started (with the Q decision where fdu records one), and parked. G1, U8, G16, the bounded polls, and `fdu-e5z2` read \"not started\", and the memory row says A4 to A6 in progress, A3 not started. The Background list is updated the same way."
resolution: null
duplicate_of: null
---
Review A on jlevy/metabrowser#1003 (https://github.com/jlevy/metabrowser/pull/1003#issuecomment-7325462255), A9, severity Low. plan:212-214, :219, :227, :239, :240, :246, :249. Fix: use fdu's item states.
