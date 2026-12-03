---
type: is
id: is-01m8p7epjgyjj2rxt7cvpxavdr
title: Browser shows when a served root has no live updates or unreadable parts
kind: feature
status: open
priority: 2
version: 2
spec_path: docs/project/specs/archive/plan-2026-08-23-inventory-provider-refactor-and-fdu-adoption.md
labels: []
dependencies: []
parent_id: is-01m0r8xt95921dabcddjjm7csf
created_at: 2026-11-30T12:39:09.136Z
updated_at: 2026-12-03T08:07:51.283Z
---
From the 2026-11-30 end-to-end check: nothing in static/*.js reads the index envelopes' issues, so a root whose watcher failed (or with unreadable directories, which show as ordinary empty folders) looks healthy. Add a browser-visible indicator from /api/index/progress or /api/capabilities issues and events.stream, as a browser state machine with a golden session per AGENTS.md parity rules.
