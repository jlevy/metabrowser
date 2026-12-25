---
type: is
id: is-01mana5mbvs96pngrkx57pcjrc
title: Align leading icons and disclosure toggles on multiline Activity and mountList rows to the first line
kind: task
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
review: null
created_at: 2026-12-25T00:38:46.901Z
updated_at: 2026-12-25T12:47:31.392Z
started_at: 2026-12-25T00:38:57.097Z
closed_at: 2026-12-25T12:47:31.392Z
close_reason: "Landed on main in formal Stack #1197 (#1195, #1196, #1198, #1199, #1206, #1207, #1208, #1210, #1211, #1224)"
resolution: null
duplicate_of: null
---
Move lead to row 1 only ("lead title trail" / ". meta trail") in .mb-object-row--wide-row and .mb-object-row--nav-row, pin .mb-object-slot-lead to align-self: start; min-height: 1lh, align .mb-object-disclosure to the first line, and pin the invariant in tests/dom/activity-chrome.mjs.
