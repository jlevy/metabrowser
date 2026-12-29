---
type: is
id: is-01mb1vfd2ny2pasdzmp80vwpee
title: "Phase 1: Eliminate duplicate Markdown POST uploads, add render caching, and warm renders on hover"
kind: task
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mb1vfk8456sq9pe2s2bekc9w
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
review: null
created_at: 2026-12-29T21:32:06.097Z
updated_at: 2026-12-29T23:49:35.123Z
started_at: 2026-12-29T21:36:06.590Z
closed_at: 2026-12-29T23:49:35.123Z
close_reason: "Implemented and verified in PR #1302 (25/25 CI checks green including Chrome, goldens, admitted-git, lint, demo, and macOS Xcode/WebKit)."
resolution: null
duplicate_of: null
---
Related: mb-mbf4 (H113). Add bounded client render-payload cache keyed by path/ETag/view/profile, add ETag/304 and parent-side completed-render LRU to /api/kpress/render, avoid full-source POST uploads when only standard heading anchors ran, and warm Markdown renders and kind assets on tree hover/focus.
