---
type: is
id: is-01m91f2phsrkqt45sx63q3sk62
title: Slide in live chart time slots before revealing new token segments
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-19-agent-operations-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1091
    at: 2026-12-04T21:37:15.257Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m91ajs70sjj6zgbade90n23f
hold: null
hold_until: null
review: null
created_at: 2026-12-04T21:24:03.252Z
updated_at: 2026-12-04T21:42:48.141Z
started_at: 2026-12-04T21:26:10.993Z
closed_at: 2026-12-04T21:42:48.141Z
close_reason: "Implemented in stacked Metabrowser PR #1091 at cc7b96cf7. Real Codex browsing confirmed the independent ranges and visible six-hour indexing. The exact Chrome run verified retained geometry, labels for all model rows, staggered segment entry after slot slide, and both motion preferences. Browserless golden and the focused design checks passed. Hosted stack qualification remains tracked separately under mb-0vpi."
resolution: null
duplicate_of: null
---
When time advances, move existing bars left as the empty slot enters, then reveal only newly observed packet sub-bars on the latest slot. Honor reduced motion.
