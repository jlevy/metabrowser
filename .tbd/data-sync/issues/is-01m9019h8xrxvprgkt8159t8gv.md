---
type: is
id: is-01m9019h8xrxvprgkt8159t8gv
title: Preserve nested Conversation follow, focus, and cursor state
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m9019hpzj3xq1n0pwvda3gf2
parent_id: is-01m8ytevpx9qxv7ndgp4y1fvk7
created_at: 2026-12-04T08:03:52.732Z
updated_at: 2026-12-04T08:03:53.182Z
---
Use independent provider cursors and cancel branch work on collapse. Preserve paused position, expanded branches, source anchor, and invoking focus when returning from a child. Surface later arrivals and missing or unavailable history without moving the parent. Verify browserless navigation and stream disposal.
