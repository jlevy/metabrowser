---
type: is
id: is-01m94a4kev3pm21zwpe4rdx11c
title: Construct measured progress from factual counts in built-in views
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/design-system.md
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m93pj9qqcwkrn3x003466cy0
hold: null
hold_until: null
created_at: 2026-12-05T23:55:26.041Z
updated_at: 2026-12-06T17:55:07.365Z
started_at: 2026-12-05T23:55:40.945Z
---
Add an additive consumer-agnostic typed measured-progress SDK helper; retain the released raw-message renderIndexProgress behavior. Migrate only Agents Home, GitHub Pulls, and folder distribution to factual counts and centralized formatting, and prohibit built-in raw-message calls through the existing structural guard. Preserve terminal/advisory separation and existing count/phase meaning. Excludes Agents Session/List, Files footers, and legacy app.js.

## Notes

Astra reviewed the typed measured API, all three callers, raw-message bypass rule, and docs with no concrete findings. Focused 5 checks and both goldens (10 commands) green. Distribution uses a dedicated measured slot so terminal notices do not inherit its quiet period or accessible name. Normal browser types and startup budget running before delivery.
