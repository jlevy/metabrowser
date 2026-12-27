---
type: is
id: is-01m8p7epjgyjj2rxt7cvpxavdr
title: Browser shows when a served root has no live updates or unreadable parts
kind: feature
status: open
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-01-swappable-inventory-backend-on-fdu.md
labels: []
dependencies: []
parent_id: is-01m0r7eg6f4a4xee33ryv8sjfs
created_at: 2026-11-30T12:39:09.136Z
updated_at: 2026-12-27T15:42:42.867Z
---
From the 2026-11-30 end-to-end check: nothing in static/*.js reads the index envelopes' issues, so a root whose watcher failed (or with unreadable directories, which show as ordinary empty folders) looks healthy. Add a browser-visible indicator from /api/index/progress or /api/capabilities issues and events.stream, as a browser state machine with a golden session per AGENTS.md parity rules.
