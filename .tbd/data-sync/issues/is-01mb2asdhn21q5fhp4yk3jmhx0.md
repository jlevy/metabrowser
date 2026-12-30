---
type: is
id: is-01mb2asdhn21q5fhp4yk3jmhx0
title: Use standard body/nav type scale on Associated events disclosure toggles
kind: bug
status: closed
priority: 1
version: 3
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
review: null
created_at: 2026-12-30T01:59:42.899Z
updated_at: 2026-12-30T03:18:50.003Z
started_at: 2026-12-30T02:00:03.357Z
closed_at: 2026-12-30T03:18:50.003Z
close_reason: "Merged in PR #1309"
resolution: null
duplicate_of: null
---
The 'Associated events (N)' disclosure toggle renders inexplicably too small. Align .mb-object-disclosure / activity disclosure toggles with the standard design-system type scale (matching row body/secondary text size, never shrinking below --body-font-size / --nav-font-size on full-page activity/overview views) and audit sibling disclosure triggers.
