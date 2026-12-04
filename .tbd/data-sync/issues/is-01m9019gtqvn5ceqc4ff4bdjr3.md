---
type: is
id: is-01m9019gtqvn5ceqc4ff4bdjr3
title: Embed paged child transcripts at their parent Conversation event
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
    target: is-01m9019h8xrxvprgkt8159t8gv
parent_id: is-01m8ytevpx9qxv7ndgp4y1fvk7
hold: null
hold_until: null
review: null
created_at: 2026-12-04T08:03:52.278Z
updated_at: 2026-12-04T08:31:55.039Z
started_at: 2026-12-04T08:09:46.656Z
closed_at: 2026-12-04T08:31:55.039Z
close_reason: "Implemented in formal stack PR #1071 with typed provider paging, native inline branches, Back and pause/resume, and Astra accessibility and typography findings. Focused Chrome and CLI evidence passed."
resolution: null
duplicate_of: null
---
Render the child initially collapsed at its spawn row, with status, ages, source, and standalone link. Lazy-mount the same Conversation renderer inside the parent scroll area, with a separate cursor and nested branches. Later interactions link to the original entry. Add a catalog-backed Subagents disclosure for older spawn events.
