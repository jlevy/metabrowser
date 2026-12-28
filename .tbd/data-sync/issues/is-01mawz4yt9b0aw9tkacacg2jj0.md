---
type: is
id: is-01mawz4yt9b0aw9tkacacg2jj0
title: Unify Cloud Status top category chooser for chart and logs, default Local off, and keep header icon remote-only
kind: feature
status: closed
priority: 2
version: 5
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01mawm2y49w5rrh15qsnqde0dj
hold: null
hold_until: null
review: null
created_at: 2026-12-28T00:00:05.959Z
updated_at: 2026-12-28T04:25:23.059Z
started_at: 2026-12-28T00:21:38.616Z
closed_at: 2026-12-28T04:25:23.059Z
close_reason: "Merged to main via Stack #1270 (PR #1267 + PR #1269, commit 122b0a7)."
resolution: null
duplicate_of: null
---
Move API/Git Sync/Local category choosers into the Cloud Status popover top header legend so toggling any category instantly updates both the full-size activity chart and all Event Log tabs; default Local off; keep the compact top-bar Cloud icon focused on remote Git Sync, API, and Errors (skipping Local).

## Notes

Updated in d3f02f633 (PR #1267): Review C C1-C6 fixes (1a33f80a8) + consistent upload (↑) before download (↓) ordering across rolling totals, live speeds, bandwidth tooltip, and bar tooltips.
