---
type: is
id: is-01mb6bwxkyt9bcn6vtqf00ce7g
title: Eliminate Code Analysis loading flicker and initial directory crawl reload storm
kind: bug
status: in_progress
priority: 1
version: 4
delegate: antigravity-c7a72ff5@spud10
labels: []
dependencies: []
parent_id: is-01mb5nec4ej3fzd10vf15dgbnk
hold: null
hold_until: null
created_at: 2026-12-31T15:36:03.964Z
updated_at: 2026-12-31T17:28:44.657Z
started_at: 2026-12-31T16:43:53.442Z
---
During initial directory walk on a fresh server, mb.onInventoryChange fires every ~1-2s and triggers fetchData({ fresh: true }) -> retireAll(), blanking the entire Code tab and spawning 22+ concurrent fdu/git scans. Also keep rendered content in place during same-scope refreshes and avoid Code River flipping axes mid-hydration.

## Notes

Implemented on Draft PR #1379 (Layer 5 of Stack #1375): https://github.com/jlevy/metabrowser/pull/1379 — CI/ci-ok green, awaiting UX review.
