---
type: is
id: is-01m8m5rxd64657vk0cesy8j4wh
title: Validate uniform layouts in guided pull request and stack reviews
kind: task
status: in_progress
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2026-11-24-guided-review-groups.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8806zrnxn9jwj89hffd2yv7
hold: null
hold_until: null
created_at: 2026-11-29T17:31:17.794Z
updated_at: 2026-11-29T18:30:38.651Z
started_at: 2026-11-29T17:31:19.094Z
---
Keep published unmarked flat and mixed guides readable. Let authors opt in to a flat or fully grouped layout using collection schema validation in both fences. Align the format and skill examples, test both layouts and legacy compatibility, and demonstrate the layout on the existing Trade Runner review.

## Notes

2026-11-29: Independent review cleared 848bfab92355d4498a7571a0e5a0fbdf56beded0 on codex/guided-review-uniform-layouts. Parser, route, Chrome, skill, schema and type checks passed, plus dependency audits and wheel checks. Application polling mode fixed the external-volume watcher probe. The local pre-push retry lost /Volumes/spud-ext2 before publishing. macOS no longer lists the physical disk. Both Trading PR guides and stack #1317 were verified with the exact candidate. Resume when the scratch volume is writable, run the standard pre-push gate, open one PR against main, post the exact-head review, then merge only after GitHub and main CI gates pass.
