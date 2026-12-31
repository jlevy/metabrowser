---
type: is
id: is-01mb5pwc27xxz27c8wfpb7zh3h
title: "PR #1363 D3/D8: Preserve mounted DOM rows on scroll prefetches and avoid redundant keyIndex()/cut_utf8()"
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
created_at: 2026-12-31T09:28:45.895Z
updated_at: 2026-12-31T21:34:43.991Z
started_at: 2026-12-31T09:28:53.419Z
closed_at: 2026-12-31T21:34:43.991Z
close_reason: "Fixed in 71e0dc822 (PR #1363 head 53c8bbade; CI run 53041071024 24/24 green)"
resolution: null
duplicate_of: null
---
Med D3 & Low D8 (6572487607): table-view.js drawWindow(false/cursorShifted) & reuse keyIndex(); source.py avoid double cut_utf8().
