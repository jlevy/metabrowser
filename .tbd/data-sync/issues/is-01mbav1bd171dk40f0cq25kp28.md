---
type: is
id: is-01mbav1bd171dk40f0cq25kp28
title: Animate newly inserted API/CLI request rows in Cloud Menu Meters popover
kind: feature
status: closed
priority: 2
version: 3
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2027-01-02T09:17:35.520Z
updated_at: 2027-01-02T10:00:31.113Z
started_at: 2027-01-02T09:18:22.936Z
closed_at: 2027-01-02T10:00:31.113Z
close_reason: "Implemented, senior-reviewed locally before push, passed 24/24 CI on first run, and squash-merged in PR #1484: in-place keyed row reconciliation with 220ms directional FLIP slide-in, design-token arrival wash, 250ms meter-to-list live sync, GitHub-tab throttle/return sync, prefers-reduced-motion support, and Chrome + DOM tests."
resolution: null
duplicate_of: null
---
When a new request bar appears on the right of the Cloud Menu Meters, animate the corresponding new row smoothly sliding into the API calls / CLI commands list (rapid, crisp directional slide-in that makes insertion direction immediately clear, only for newly inserted requests, respecting prefers-reduced-motion).
