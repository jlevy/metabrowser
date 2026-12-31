---
type: is
id: is-01mb6bwydz51qmabkv540t9qez
title: Promote Cycle Inspector to a dedicated Code Cycles section with dropdown cycle selector
kind: feature
status: in_progress
priority: 1
version: 4
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:04.798Z
updated_at: 2026-12-31T17:28:45.486Z
started_at: 2026-12-31T16:43:54.086Z
---
Clicking the top 'N code cycles' button appeared to do nothing because cycleHost rendered far below the fold with no scroll/focus feedback, and a horizontal pill strip does not scale to many cycles. Promote Code Cycles to its own dedicated section with a compact mb.filterControls dropdown chooser for the cycle selector and clear jump/scroll behavior from the top badge and Spatial Review Notes.

## Notes

Implemented on Draft PR #1379 (Layer 5 of Stack #1375): https://github.com/jlevy/metabrowser/pull/1379 — CI/ci-ok green, awaiting UX review.
