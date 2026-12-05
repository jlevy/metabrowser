---
type: is
id: is-01m94a4kev3pm21zwpe4rdx11c
title: Construct measured progress from factual counts in built-in views
kind: task
status: in_progress
priority: 1
version: 2
spec_path: docs/design-system.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pj9qqcwkrn3x003466cy0
hold: null
hold_until: null
created_at: 2026-12-05T23:55:26.041Z
updated_at: 2026-12-05T23:55:40.946Z
started_at: 2026-12-05T23:55:40.945Z
---
Add an additive consumer-agnostic typed measured-progress SDK helper; retain the released raw-message renderIndexProgress behavior. Migrate only Agents Home, GitHub Pulls, and folder distribution to factual counts and centralized formatting, and prohibit built-in raw-message calls through the existing structural guard. Preserve terminal/advisory separation and existing count/phase meaning. Excludes Agents Session/List, Files footers, and legacy app.js.
