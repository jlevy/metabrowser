---
type: is
id: is-01m91f2phsrkqt45sx63q3sk62
title: Slide in live chart time slots before revealing new token segments
kind: feature
status: in_progress
priority: 2
version: 3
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
created_at: 2026-12-04T21:24:03.252Z
updated_at: 2026-12-04T21:37:15.259Z
started_at: 2026-12-04T21:26:10.993Z
---
When time advances, move existing bars left as the empty slot enters, then reveal only newly observed packet sub-bars on the latest slot. Honor reduced motion.
