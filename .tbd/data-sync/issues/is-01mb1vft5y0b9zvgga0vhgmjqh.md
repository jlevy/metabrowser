---
type: is
id: is-01mb1vft5y0b9zvgga0vhgmjqh
title: "Phase 3: Upgrade pull_prefetch.py to tiered concurrent queues with points-charged caps and replace polling loops with /api/events push"
kind: feature
status: in_progress
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
delegate: antigravity-82aa6aea@spud10.local
labels: []
dependencies: []
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
hold: null
hold_until: null
created_at: 2026-12-29T21:32:19.513Z
updated_at: 2026-12-30T20:00:39.137Z
started_at: 2026-12-30T20:00:39.137Z
---
Related: mb-fnfr, mb-3979. Tiered POST /pulls-prefetch with bounded GitHub concurrency (files before records per tier), hourly caps counted by GitHub points charged (304=0), and server-pushed refresh events over /api/events retiring the five GitHub plugin polling loops.
