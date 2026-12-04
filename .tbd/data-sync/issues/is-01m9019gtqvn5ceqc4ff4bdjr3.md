---
type: is
id: is-01m9019gtqvn5ceqc4ff4bdjr3
title: Embed paged child transcripts at their parent Conversation event
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-12-03-live-agent-sessions.md
labels:
  - streaming
dependencies:
  - type: blocks
    target: is-01m9019h8xrxvprgkt8159t8gv
parent_id: is-01m8ytevpx9qxv7ndgp4y1fvk7
created_at: 2026-12-04T08:03:52.278Z
updated_at: 2026-12-04T08:03:52.732Z
---
Render the child initially collapsed at its spawn row, with status, ages, source, and standalone link. Lazy-mount the same Conversation renderer inside the parent scroll area, with a separate cursor and nested branches. Later interactions link to the original entry. Add a catalog-backed Subagents disclosure for older spawn events.
