---
type: is
id: is-01mb6bwz42sgyb4xhpnp13eppg
title: Audit and fix Complexity Contours glyph shapes and file role visibility
kind: bug
status: in_progress
priority: 2
version: 4
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:05.505Z
updated_at: 2026-12-31T17:28:46.353Z
started_at: 2026-12-31T16:43:54.691Z
---
In Complexity Contours on real repos, nodes appear almost exclusively as circles despite test files, wrappers, monoliths, and docs. Audit role classification, graph truncation/inclusion, glyph size/contrast, and legend honesty.

## Notes

Implemented on Draft PR #1379 (Layer 5 of Stack #1375): https://github.com/jlevy/metabrowser/pull/1379 — CI/ci-ok green, awaiting UX review.
