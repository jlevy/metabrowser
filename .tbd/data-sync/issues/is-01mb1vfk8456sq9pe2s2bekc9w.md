---
type: is
id: is-01mb1vfk8456sq9pe2s2bekc9w
title: "Phase 1: Add continuous scroll-jank benchmark harness and run Phase 1 performance loop"
kind: task
status: open
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-12-29-instant-navigation-and-smooth-scrolling.md
labels: []
dependencies:
  - type: blocks
    target: is-01mb1vfve1bjkx7a8nzc6nqhvy
  - type: blocks
    target: is-01mb1vfwcj1bpqnhz3n5a7kr4q
parent_id: is-01mb1ve2mh2m14a9sqgbnsmtps
created_at: 2026-12-29T21:32:12.419Z
updated_at: 2026-12-29T21:33:02.323Z
---
Promote a reusable CDP wheel-scroll harness under explorations/performance-loop/ measuring frame p50/p95/max, dropped frames, LoAFs, and visible unhydrated diff cards, and run Phase 1 before/after loop on transitions.mjs and the scroll harness.
