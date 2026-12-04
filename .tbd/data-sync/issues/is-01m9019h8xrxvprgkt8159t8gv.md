---
type: is
id: is-01m9019h8xrxvprgkt8159t8gv
title: Preserve nested Conversation follow, focus, and cursor state
kind: task
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
delegate: codex@spud10
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m9019hpzj3xq1n0pwvda3gf2
parent_id: is-01m8ytevpx9qxv7ndgp4y1fvk7
hold: null
hold_until: null
review: null
created_at: 2026-12-04T08:03:52.732Z
updated_at: 2026-12-04T08:31:55.051Z
started_at: 2026-12-04T08:09:47.029Z
closed_at: 2026-12-04T08:31:55.051Z
close_reason: "Implemented in formal stack PR #1071 with typed provider paging, native inline branches, Back and pause/resume, and Astra accessibility and typography findings. Focused Chrome and CLI evidence passed."
resolution: null
duplicate_of: null
---
Use independent provider cursors and cancel branch work on collapse. Preserve paused position, expanded branches, source anchor, and invoking focus when returning from a child. Surface later arrivals and missing or unavailable history without moving the parent. Verify browserless navigation and stream disposal.
