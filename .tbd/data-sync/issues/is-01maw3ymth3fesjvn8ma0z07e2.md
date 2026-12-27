---
type: is
id: is-01maw3ymth3fesjvn8ma0z07e2
title: "MenuMeters bars: render subtle background-colored 1px separators between individual requests so request count is visible per bar"
kind: task
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/active/plan-2026-11-19-structured-event-log.md
labels: []
dependencies: []
parent_id: is-01m7wysap12x9d1xp4zz3m4sds
child_order_hints:
  - is-01mawcxry2yv4jwymq7jkbbksz
review: null
created_at: 2026-12-27T16:04:47.567Z
updated_at: 2026-12-27T21:43:50.028Z
closed_at: 2026-12-27T21:43:50.028Z
close_reason: "Merged PR #1262 into main"
resolution: null
duplicate_of: null
---
Inside each stacked category segment of the MenuMeters bars (popover and ticker), render crisp 1px background-colored dividing lines between individual requests (with graceful density capping on large bursts so segments never collapse to pure border) so users can visually count requests per 5s bar.
