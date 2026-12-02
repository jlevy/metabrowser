---
type: is
id: is-01m8t2hw5pah3x7vff1k1v6cjr
title: Pulls tab reads its rows' change lines ahead while hidden
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-11-30-prefetch-visible-first.md
delegate: claude-code@spud10.local
labels: []
dependencies: []
parent_id: is-01m8qhaytkwcm6k9jdrtvh3ddq
child_order_hints:
  - is-01m8t5ysbprkf4rtex2vac49dh
  - is-01m8t5ytzfpxf2585pgw03dqtn
hold: null
hold_until: null
review: null
created_at: 2026-12-02T00:30:28.020Z
updated_at: 2026-12-02T04:00:29.476Z
started_at: 2026-12-02T00:30:34.367Z
closed_at: 2026-12-02T04:00:29.475Z
close_reason: "Merged in #1007"
resolution: null
duplicate_of: null
---
A switch to Pulls showed pending change-line placeholders for the rows and stacks it drew first: a hidden Pulls panel read no row or stack line, readiness either, so each was read only once the tab was shown, and a stack's first read (331 ms at load 36) passed the quiet period and showed pending through the demo take's hold. The hidden panel now reads the lines of the window it keeps.
