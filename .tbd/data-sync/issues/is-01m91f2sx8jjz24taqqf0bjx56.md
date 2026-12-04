---
type: is
id: is-01m91f2sx8jjz24taqqf0bjx56
title: Show every model label in Agents bar charts
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T21:37:15.865Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m91as5msezteb0r2c4gdaz3z
hold: null
hold_until: null
review: null
created_at: 2026-12-04T21:24:06.688Z
updated_at: 2026-12-04T21:42:48.150Z
started_at: 2026-12-04T21:26:13.340Z
closed_at: 2026-12-04T21:42:48.150Z
close_reason: "Implemented in stacked Metabrowser PR #1091 at cc7b96cf7. Real Codex browsing confirmed the independent ranges and visible six-hour indexing. The exact Chrome run verified retained geometry, labels for all model rows, staggered segment entry after slot slide, and both motion preferences. Browserless golden and the focused design checks passed. Hosted stack qualification remains tracked separately under mb-0vpi."
resolution: null
duplicate_of: null
---
Ensure every horizontal model bar has a readable label and chart height to fit it. Preserve timeline tick spacing.
