---
type: is
id: is-01m9019hpzj3xq1n0pwvda3gf2
title: Qualify native child conversations with provider and browser fixtures
kind: task
status: in_progress
priority: 2
version: 5
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - streaming
dependencies: []
parent_id: is-01m8ytevpx9qxv7ndgp4y1fvk7
child_order_hints:
  - is-01m93vzqzt68kxhh13tfkr5vva
  - is-01m96gk91xkchx00n9xp941z3a
hold: null
hold_until: null
created_at: 2026-12-04T08:03:53.182Z
updated_at: 2026-12-06T20:26:47.227Z
started_at: 2026-12-04T08:14:30.992Z
---
Pin nested and multi-receiver cases, older or missing spawn records, partial and indexed history, repaired generations, pause, focus, and coverage. Verify Codex independently and gate Claude on its provider evidence in mb-rqu7. Measure branch fan-out, viewport behavior, open subscriptions, and family usage deduplication.

## Notes

Synthetic nested Codex and Claude, live Claude pause/resume, source JSON, history cursor, and Back focus are proven in draft PR #1071. Broader multi-segment, archived or missing provider coverage and family usage deduplication remain open.
