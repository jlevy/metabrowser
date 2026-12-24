---
type: is
id: is-01mah8gfyg4282nk65eg84t82e
title: Add clear X-axis increment labels and bucket-unit cues to all timelines
kind: feature
status: closed
priority: 1
version: 6
spec_path: docs/project/specs/active/plan-2026-12-14-repository-pulse-and-overview.md
delegate: antigravity-f9c9953b@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mah8gf2wy0czttvn6qerrn9j
  - type: blocks
    target: is-01mah8ggtjfnjwm7xhtakrx6ng
parent_id: is-01mah9d3t8r92ayak3g76vmp4z
hold: null
hold_until: null
review: null
created_at: 2026-12-23T10:52:47.951Z
updated_at: 2026-12-24T21:53:04.296Z
started_at: 2026-12-23T18:56:41.895Z
closed_at: 2026-12-24T21:53:04.296Z
close_reason: "Merged to main via Formal Stack #1147 PR #1161 (92429214d)"
resolution: null
duplicate_of: null
---
Build shared pulse-timeline-chart.js with clear, legible X-axis increment ticks and explicit bucket-unit captions ('Commits per hour · Last 24h (UTC)', 'per day', 'per week', 'per month', 'per 2 months'/'per quarter') across Overview Pulse, Activity cadence & weekday charts, and Contributors aggregate + per-row sparklines. Fix backend git/pulse.py:1304-1318 to emit bucket_step when >52 months fold into multi-month buckets, fix activity-model.js:1451 24h missing hours, fix contributors-model.js 30d same-month duplicate labels, add responsive pickAxisTicks (narrow 3 / medium 4-5 / wide 6-8 ticks), and draw subtle aligned vertical guide ticks on Contributors per-row sparklines.
