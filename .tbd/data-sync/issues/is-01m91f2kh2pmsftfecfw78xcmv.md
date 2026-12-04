---
type: is
id: is-01m91f2kh2pmsftfecfw78xcmv
title: Show the requested range while Agents charts load
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-04-view-widths.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T21:37:14.674Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m914awqme74ftn1qbvvvpzm9
hold: null
hold_until: null
review: null
created_at: 2026-12-04T21:24:00.157Z
updated_at: 2026-12-04T21:42:48.125Z
started_at: 2026-12-04T21:26:08.392Z
closed_at: 2026-12-04T21:42:48.123Z
close_reason: "Implemented in stacked Metabrowser PR #1091 at cc7b96cf7. Real Codex browsing confirmed the independent ranges and visible six-hour indexing. The exact Chrome run verified retained geometry, labels for all model rows, staggered segment entry after slot slide, and both motion preferences. Browserless golden and the focused design checks passed. Hosted stack qualification remains tracked separately under mb-0vpi."
resolution: null
duplicate_of: null
---
Live bar interval and model history change before a delayed repaint. Show the pending selection and distinguish it from displayed data.
