---
type: is
id: is-01mb5pwc27xxz27c8wfpb7zh3h
title: "PR #1363 D3/D8: Preserve mounted DOM rows on scroll prefetches and avoid redundant keyIndex()/cut_utf8()"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-30-table-and-softschema-overhaul.md
delegate: antigravity-5135c51f@spud10
labels: []
dependencies: []
parent_id: is-01mb5h95f2kw35z6edwpndgxjm
hold: null
hold_until: null
created_at: 2026-12-31T09:28:45.895Z
updated_at: 2026-12-31T09:28:53.419Z
started_at: 2026-12-31T09:28:53.419Z
---
Med D3 & Low D8 (6572487607): table-view.js drawWindow(false/cursorShifted) & reuse keyIndex(); source.py avoid double cut_utf8().
