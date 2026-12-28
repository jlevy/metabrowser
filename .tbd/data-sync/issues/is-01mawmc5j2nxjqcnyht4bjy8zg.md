---
type: is
id: is-01mawmc5j2nxjqcnyht4bjy8zg
title: Drop vertical slice gaps on compact header activity ticker and pixel-snap glide to remove aliasing
kind: bug
status: closed
priority: 2
version: 4
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies: []
parent_id: is-01mawm2y49w5rrh15qsnqde0dj
hold: null
hold_until: null
review: null
created_at: 2026-12-27T20:51:47.905Z
updated_at: 2026-12-28T04:25:20.463Z
started_at: 2026-12-27T20:54:48.840Z
closed_at: 2026-12-28T04:25:20.463Z
close_reason: "Merged to main via Stack #1270 (PR #1267 + PR #1269, commit 122b0a7)."
resolution: null
duplicate_of: null
---

## Notes

Canonical bottom-to-top bar order updated to Git Sync -> API -> Errors -> Local (heavier/darker slices at bottom, lighter gray Local on top), uniform bricks with zero 1 px overflow slivers, monotonic 12->16->20->24 popover max-stack.
