---
type: is
id: is-01mawz4yt9b0aw9tkacacg2jj0
title: Unify Cloud Status top category chooser for chart and logs, default Local off, and keep header icon remote-only
kind: feature
status: in_progress
priority: 2
version: 3
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01mawm2y49w5rrh15qsnqde0dj
hold: null
hold_until: null
created_at: 2026-12-28T00:00:05.959Z
updated_at: 2026-12-28T00:25:31.797Z
started_at: 2026-12-28T00:21:38.616Z
---
Move API/Git Sync/Local category choosers into the Cloud Status popover top header legend so toggling any category instantly updates both the full-size activity chart and all Event Log tabs; default Local off; keep the compact top-bar Cloud icon focused on remote Git Sync, API, and Errors (skipping Local).

## Notes

Implemented & verified in e0fc470dc / fc40ffb74 (PR #1267): hidden healthy summary while online, [Idle]/[N active] moved to upper right of status row, unified filterControls category chooser above chart (Local off by default, updating chart + 2m summary + all Event Log tabs together, showFilterToggle: false removing duplicate bar), remote-only compact header Cloud icon, lighter cool gray Local (light+dark sRGB-in-gamut & WCAG AA), and canonical bottom-to-top Git Sync -> API -> Errors -> Local rollover.
