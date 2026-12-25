---
type: is
id: is-01mana5mbvs96pngrkx57pcjrc
title: Align leading icons and disclosure toggles on multiline Activity and mountList rows to the first line
kind: task
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-24-badge-chip-and-icon-system-rigor.md
delegate: antigravity-d2790870@spud10.local
labels: []
dependencies: []
parent_id: is-01mamgmbhqa5xfnzv6vg1n9yhs
hold: null
hold_until: null
created_at: 2026-12-25T00:38:46.901Z
updated_at: 2026-12-25T00:38:57.098Z
started_at: 2026-12-25T00:38:57.097Z
---
Move lead to row 1 only ("lead title trail" / ". meta trail") in .mb-object-row--wide-row and .mb-object-row--nav-row, pin .mb-object-slot-lead to align-self: start; min-height: 1lh, align .mb-object-disclosure to the first line, and pin the invariant in tests/dom/activity-chrome.mjs.
